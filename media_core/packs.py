from datetime import datetime
import json
import ntpath
import os
import posixpath
import re
import shutil
import stat
import zipfile

from .config import (
    backups_dir,
    config_path,
    is_autostart_enabled,
    load_config,
    packs_dir,
    sanitize_config,
    save_config,
)
from .media import list_folder_images

FORMAT_VERSION = 1
PACK_CONFIG_KEYS = (
    "displays",
    "default_fit_mode",
    "default_corner_radius",
    "default_interval_minutes",
    "default_interval_seconds",
    "pause_when_obscured",
)


class PackError(Exception):
    pass


def pack_slug(name):
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").strip().lower()).strip("-")
    return slug or "latster-pack"


def _safe_id(raw_id, fallback="display"):
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw_id or "")).strip("_")
    return cleaned[:32] or fallback


def _normalize_rel_zip_path(name, err_label):
    if not name or "\x00" in name:
        raise PackError(f"{err_label}: {name!r}")
    drive, _ = ntpath.splitdrive(name)
    if drive or name.startswith(("/", "\\")):
        raise PackError(f"{err_label}: {name!r}")
    fwd = name.replace("\\", "/")
    parts = [part for part in fwd.split("/") if part]
    if any(part == ".." for part in parts):
        raise PackError(f"Path traversal detected in archive: {name!r}")
    norm = posixpath.normpath(fwd)
    if norm in ("", ".") or norm.startswith("..") or norm.startswith("/"):
        raise PackError(f"{err_label}: {name!r}")
    return norm


def _validate_member_name(name):
    return _normalize_rel_zip_path(name, "Unsafe archive path")


def _validate_archive_members(zf):
    by_norm = {}
    for info in zf.infolist():
        if stat.S_ISLNK(info.external_attr >> 16):
            raise PackError(f"Symbolic links are not allowed in packs: {info.filename!r}")
        orig_name = getattr(info, "orig_filename", info.filename)
        _validate_member_name(orig_name)
        norm = _validate_member_name(info.filename)
        if not info.is_dir():
            by_norm[norm] = info
    return by_norm


def _read_json_member(zf, member_name, by_norm=None):
    target = by_norm.get(member_name, member_name) if by_norm is not None else member_name
    try:
        raw = zf.read(target)
    except KeyError:
        raise PackError(f"Missing required archive entry: {member_name}")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise PackError(f"Invalid JSON in {member_name}: {exc}")
    if not isinstance(data, dict):
        raise PackError(f"Expected JSON object in {member_name}")
    return data


def _resolve_pack_asset_path(pack_root, rel_path):
    if not isinstance(rel_path, str) or not rel_path.strip():
        return ""
    norm = _normalize_rel_zip_path(rel_path, "Invalid relative media path in pack config")
    if norm == "assets" or norm.startswith("assets/"):
        candidate = os.path.join(pack_root, "media_displayer", *norm.split("/"))
    elif norm.startswith("media_displayer/"):
        candidate = os.path.join(pack_root, *norm.split("/"))
    else:
        candidate = os.path.join(pack_root, "media_displayer", *norm.split("/"))
    real_root = os.path.realpath(pack_root)
    real_cand = os.path.realpath(candidate)
    if os.path.commonpath([real_root, real_cand]) != real_root:
        raise PackError(f"Media path escapes pack directory: {rel_path!r}")
    return real_cand


def list_backups():
    bdir = backups_dir()
    if not os.path.isdir(bdir):
        return []
    files = []
    try:
        for name in sorted(os.listdir(bdir)):
            if name.startswith("config-") and name.endswith(".json"):
                full = os.path.join(bdir, name)
                if os.path.isfile(full):
                    files.append(full)
    except OSError:
        return []
    return files


def latest_backup_path():
    files = list_backups()
    return files[-1] if files else None


def has_backup():
    return latest_backup_path() is not None


def backup_current_config(current_cfg=None):
    cfg = sanitize_config(current_cfg if current_cfg is not None else load_config())
    if os.path.isfile(config_path()):
        try:
            with open(config_path(), encoding="utf-8") as f:
                raw = json.load(f)
            cfg = sanitize_config(raw)
        except (OSError, ValueError):
            pass
    bdir = backups_dir()
    os.makedirs(bdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = os.path.join(bdir, f"config-{stamp}.json")
    counter = 1
    while os.path.exists(dest):
        dest = os.path.join(bdir, f"config-{stamp}-{counter}.json")
        counter += 1
    tmp = dest + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.replace(tmp, dest)
    return dest


def _referenced_source_paths(cfg):
    paths = []
    if not isinstance(cfg, dict):
        return paths
    for d in cfg.get("displays", []):
        if isinstance(d, dict) and d.get("source_type") in ("file", "folder") and d.get("source_path"):
            paths.append(os.path.realpath(d["source_path"]))
    return paths


def cleanup_unused_packs(active_cfg=None):
    pdir = packs_dir()
    if not os.path.isdir(pdir):
        return
    refs = list(_referenced_source_paths(active_cfg if active_cfg is not None else load_config()))
    for bpath in list_backups():
        try:
            with open(bpath, encoding="utf-8") as f:
                refs.extend(_referenced_source_paths(json.load(f)))
        except (OSError, ValueError):
            pass
    try:
        entries = list(os.listdir(pdir))
    except OSError:
        return
    for name in entries:
        if name.startswith("."):
            continue
        full = os.path.join(pdir, name)
        if not os.path.isdir(full):
            continue
        real_full = os.path.realpath(full)
        in_use = False
        for ref in refs:
            try:
                if os.path.commonpath([real_full, ref]) == real_full:
                    in_use = True
                    break
            except ValueError:
                continue
        if not in_use:
            shutil.rmtree(full, ignore_errors=True)


def revert_last_pack(current_cfg=None):
    bpath = latest_backup_path()
    if not bpath:
        raise PackError("No config backup available to revert.")
    try:
        with open(bpath, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError) as exc:
        raise PackError(f"Could not read backup file: {exc}")
    base = sanitize_config(current_cfg if current_cfg is not None else load_config())
    restored = sanitize_config(raw)
    restored["autostart"] = base["autostart"] or is_autostart_enabled()
    restored["hotkey"] = base["hotkey"]
    if not save_config(restored):
        raise PackError("Failed to save reverted configuration.")
    try:
        os.remove(bpath)
    except OSError:
        pass
    cleanup_unused_packs(restored)
    return restored


def export_pack(cfg, out_path, pack_name, author=""):
    clean_name = str(pack_name or "").strip()
    if not clean_name:
        raise PackError("Pack name cannot be empty.")
    clean_author = str(author or "").strip()
    clean_cfg = sanitize_config(cfg)

    exported_displays = []
    warnings = []
    files_to_write = []
    used_arcnames = set()

    for idx, disp in enumerate(clean_cfg.get("displays", []), start=1):
        d = dict(disp)
        sid = _safe_id(d.get("id"), f"display_{idx}")
        src_type = d.get("source_type", "none")
        src_path = d.get("source_path", "")

        if src_type == "file" and src_path:
            if os.path.isfile(src_path):
                fname = os.path.basename(src_path)
                arc = f"media_displayer/assets/{sid}/{fname}"
                while arc in used_arcnames:
                    stem, ext = os.path.splitext(fname)
                    fname = f"{stem}_dup{ext}"
                    arc = f"media_displayer/assets/{sid}/{fname}"
                used_arcnames.add(arc)
                files_to_write.append((src_path, arc))
                d["source_path"] = arc
            else:
                warnings.append(f"{d.get('name', sid)}: missing file {src_path}")
                d["source_type"] = "none"
                d["source_path"] = ""
        elif src_type == "folder" and src_path:
            folder_files = list_folder_images(src_path)
            if folder_files:
                for fpath in folder_files:
                    arc = f"media_displayer/assets/{sid}/{os.path.basename(fpath)}"
                    if arc not in used_arcnames:
                        used_arcnames.add(arc)
                        files_to_write.append((fpath, arc))
                d["source_path"] = f"media_displayer/assets/{sid}"
            else:
                warnings.append(f"{d.get('name', sid)}: missing or empty folder {src_path}")
                d["source_type"] = "none"
                d["source_path"] = ""
        else:
            d["source_type"] = "none"
            d["source_path"] = ""

        exported_displays.append(d)

    pack_config = {k: clean_cfg[k] for k in PACK_CONFIG_KEYS if k != "displays"}
    pack_config["displays"] = exported_displays

    manifest = {
        "format_version": FORMAT_VERSION,
        "pack_name": clean_name,
        "author": clean_author,
        "apps": ["media_displayer"],
    }

    parent_dir = os.path.dirname(os.path.abspath(out_path))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    tmp_path = out_path + ".tmp"
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
            zf.writestr("media_displayer/config.json", json.dumps(pack_config, indent=2) + "\n")
            for src, arc in files_to_write:
                zf.write(src, arcname=arc)
        os.replace(tmp_path, out_path)
    except OSError as exc:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise PackError(f"Could not write pack archive: {exc}")

    return out_path, warnings


def import_pack(pack_path, current_cfg=None):
    if not pack_path or not os.path.isfile(pack_path):
        raise PackError(f"Pack file not found: {pack_path}")

    try:
        with zipfile.ZipFile(pack_path, "r") as zf:
            by_norm = _validate_archive_members(zf)
            manifest = _read_json_member(zf, "manifest.json", by_norm)

            fv = manifest.get("format_version")
            if isinstance(fv, bool) or not isinstance(fv, int) or fv != FORMAT_VERSION:
                raise PackError(f"Unsupported format_version in manifest.json: {fv!r}")

            pname = manifest.get("pack_name")
            if not isinstance(pname, str) or not pname.strip():
                raise PackError("Missing or invalid pack_name in manifest.json")

            apps = manifest.get("apps")
            if apps is not None and not isinstance(apps, list):
                raise PackError("Invalid apps field in manifest.json")

            pack_cfg_raw = _read_json_member(zf, "media_displayer/config.json", by_norm)

            slug = pack_slug(pname)
            target_root = os.path.join(packs_dir(), slug)
            os.makedirs(packs_dir(), exist_ok=True)
            staging_root = os.path.join(packs_dir(), f".{slug}.staging")
            if os.path.exists(staging_root):
                shutil.rmtree(staging_root, ignore_errors=True)
            os.makedirs(staging_root, exist_ok=True)

            try:
                real_staging = os.path.realpath(staging_root)
                for info in zf.infolist():
                    norm = _validate_member_name(info.filename)
                    if info.is_dir():
                        continue
                    if not norm.startswith("media_displayer/assets/"):
                        continue
                    dest = os.path.join(staging_root, *norm.split("/"))
                    real_dest = os.path.realpath(dest)
                    if os.path.commonpath([real_staging, real_dest]) != real_staging:
                        raise PackError(f"Extraction path escaped target directory: {info.filename!r}")
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open(info, "r") as src_f, open(dest, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)

                if os.path.exists(target_root):
                    shutil.rmtree(target_root)
                os.replace(staging_root, target_root)
            except Exception:
                if os.path.exists(staging_root):
                    shutil.rmtree(staging_root, ignore_errors=True)
                raise
    except zipfile.BadZipFile as exc:
        raise PackError(f"Invalid .latster archive: {exc}")
    except OSError as exc:
        raise PackError(f"Failed to read pack archive: {exc}")

    base = sanitize_config(current_cfg if current_cfg is not None else load_config())
    merged_raw = {
        "autostart": base["autostart"] or is_autostart_enabled(),
        "hotkey": base["hotkey"],
    }
    for key in PACK_CONFIG_KEYS:
        if key in pack_cfg_raw:
            merged_raw[key] = pack_cfg_raw[key]
        else:
            merged_raw[key] = base[key]

    resolved_displays = []
    for item in merged_raw.get("displays", []) if isinstance(merged_raw.get("displays"), list) else []:
        if not isinstance(item, dict):
            continue
        d = dict(item)
        st = d.get("source_type", "none")
        sp = d.get("source_path", "")
        if st in ("file", "folder") and isinstance(sp, str) and sp.strip():
            resolved = _resolve_pack_asset_path(target_root, sp)
            if (st == "file" and os.path.isfile(resolved)) or (st == "folder" and os.path.isdir(resolved)):
                d["source_path"] = resolved
            else:
                d["source_type"] = "none"
                d["source_path"] = ""
        else:
            d["source_type"] = "none"
            d["source_path"] = ""
        resolved_displays.append(d)
    merged_raw["displays"] = resolved_displays

    backup_path = backup_current_config(base)
    new_cfg = sanitize_config(merged_raw)
    if not save_config(new_cfg):
        raise PackError("Failed to save imported configuration.")
    cleanup_unused_packs(new_cfg)

    return {
        "manifest": manifest,
        "config": new_cfg,
        "pack_dir": target_root,
        "backup_path": backup_path,
    }
