import os
import sys
import webbrowser

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from media_core.config import FIT_MODES, RANGES
from media_core.packs import PackError, has_backup, pack_slug

FIT_OPTIONS = [
    ("cover", "Cover (fill display, crop excess)"),
    ("contain", "Contain (fit full image inside)"),
    ("stretch", "Stretch (fill width & height)"),
    ("center", "Center (original size)"),
]

WAYLAND = os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
WAYLAND_NOTE = (
    "Wayland: the built-in shortcut only fires while an X11 window has focus. "
    "Bind `latster-media-displayer.py toggle` in your desktop keyboard settings to use it everywhere."
)
MODIFIER_KEYS = {
    "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R",
    "Meta_L", "Meta_R", "Hyper_L", "Hyper_R", "ISO_Level3_Shift", "Caps_Lock", "Num_Lock",
}

_ROOT_DIR = os.path.dirname(os.path.realpath(__file__))


def logo_path():
    for rel in (os.path.join("assets", "latster_logo.png"), "latster_logo.png"):
        candidate = os.path.join(_ROOT_DIR, rel)
        if os.path.isfile(candidate):
            return candidate
    return None


def load_logo_pixbuf(size=24):
    path = logo_path()
    if not path:
        return None
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        if pb.get_width() == size and pb.get_height() == size:
            return pb
        return pb.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST)
    except Exception:
        return None


def _rgba(hex_str, alpha):
    h = hex_str.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha:.3f})"


def settings_css():
    a, b = "#e03131", "#991b1b"
    on = "#ffffff"
    bg = "#11141c"
    sidebar_bg = "#0c0f15"
    surface = "rgba(255, 255, 255, 0.05)"
    t = "#eef2f7"
    return f"""
.latster-settings {{ background: {bg}; color: {t}; }}
.latster-settings headerbar {{
    background: {sidebar_bg};
    border-bottom: 1px solid {_rgba(t, 0.08)};
    box-shadow: none;
    color: {t};
}}
.latster-settings .sidebar-pane {{
    background: {sidebar_bg};
    border-right: 1px solid {_rgba(t, 0.08)};
    min-width: 155px;
}}
.latster-settings stacksidebar {{ background: transparent; border: none; }}
.latster-settings stacksidebar list {{ background: transparent; padding: 10px 8px; }}
.latster-settings stacksidebar row {{
    border-radius: 10px;
    padding: 10px 12px;
    margin: 2px 0;
    color: {_rgba(t, 0.65)};
    font-weight: 600;
}}
.latster-settings stacksidebar row:selected {{
    background-image: linear-gradient(135deg, {_rgba(a, 0.22)}, {_rgba(b, 0.14)});
    color: {t};
}}
.latster-settings label.dim-label {{ color: {_rgba(t, 0.52)}; font-size: 11px; }}
.latster-settings label.about-body {{ color: {_rgba(t, 0.76)}; font-size: 13px; }}
.latster-settings label.group-title {{
    color: {a};
    font-weight: 700;
    font-size: 11px;
    letter-spacing: 0.6px;
    margin-top: 6px;
}}
.latster-settings label.wayland-note {{
    background: rgba(255, 196, 70, 0.10);
    border: 1px solid rgba(255, 196, 70, 0.28);
    border-radius: 10px;
    padding: 8px 12px;
    color: #ffe08a;
    font-size: 12px;
}}
.latster-settings button {{
    background: {surface};
    border: 1px solid {_rgba(t, 0.12)};
    border-radius: 10px;
    padding: 6px 12px;
    min-height: 0;
    color: {t};
    transition: all 150ms ease;
}}
.latster-settings button:hover {{ background: {_rgba(t, 0.11)}; border-color: {_rgba(a, 0.50)}; }}
.latster-settings button.suggested-action {{
    background-image: linear-gradient(135deg, {a}, {b});
    border: none;
    color: {on};
    font-weight: 700;
}}
.latster-settings button.danger-btn:hover {{
    background: rgba(224, 49, 49, 0.20);
    border-color: rgba(224, 49, 49, 0.65);
    color: #ff8787;
}}
.latster-settings entry, .latster-settings spinbutton {{
    background: {surface};
    border: 1px solid {_rgba(t, 0.12)};
    border-radius: 10px;
    box-shadow: none;
    color: {t};
    min-height: 28px;
}}
.latster-settings entry:focus, .latster-settings spinbutton:focus {{ border-color: {a}; }}
.latster-settings switch {{
    background: {_rgba(t, 0.16)};
    border: none;
    border-radius: 14px;
    box-shadow: none;
    min-height: 26px;
    min-width: 48px;
}}
.latster-settings switch:checked {{ background-image: linear-gradient(135deg, {a}, {b}); }}
.latster-settings switch slider {{
    background: #ffffff;
    border: none;
    border-radius: 50%;
    min-width: 22px;
    min-height: 22px;
    margin: 2px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
}}
"""


class SettingsWindow(Gtk.Window):
    def __init__(self, app, selected_id=None):
        super().__init__(title="Latster Media Displayer")
        self.app = app
        self.selected_id = selected_id
        self._syncing = False
        self._capturing_hotkey = False

        self.set_default_size(680, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_wmclass("latster-media-displayer", "Latster Media Displayer")
        win_icon = load_logo_pixbuf(48)
        if win_icon is not None:
            self.set_icon(win_icon)
            Gtk.Window.set_default_icon(win_icon)
        self.get_style_context().add_class("latster-settings")

        hb = Gtk.HeaderBar(show_close_button=True)
        hb.set_custom_title(Gtk.Box())
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_box.set_margin_start(6)
        hdr_logo = load_logo_pixbuf(24)
        if hdr_logo is not None:
            title_box.pack_start(Gtk.Image.new_from_pixbuf(hdr_logo), False, False, 0)
        title_lbl = Gtk.Label()
        title_lbl.set_markup("<span weight='bold'>Latster Media Displayer</span>")
        title_box.pack_start(title_lbl, False, False, 0)
        hb.pack_start(title_box)

        new_btn = Gtk.Button(label="New Display")
        new_btn.get_style_context().add_class("suggested-action")
        new_btn.connect("clicked", lambda *_: self.app.start_new_display_overlay())
        hb.pack_end(new_btn)
        self.set_titlebar(hb)

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._refresh_style()

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.SLIDE_UP_DOWN)
        stack.set_transition_duration(180)
        stack.add_titled(self._displays_page(), "displays", "Displays")
        stack.add_titled(self._settings_page(), "settings", "Settings")
        stack.add_titled(self._about_page(), "about", "About Latster")

        side_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        side_box.get_style_context().add_class("sidebar-pane")
        sidebar = Gtk.StackSidebar()
        sidebar.set_stack(stack)
        side_box.pack_start(sidebar, True, True, 0)

        tips = Gtk.Label(
            label="New Display to drag & click\nDrag edges to resize\nRight-click display for menu",
            xalign=0,
        )
        tips.get_style_context().add_class("dim-label")
        tips.set_margin_start(14)
        tips.set_margin_end(12)
        tips.set_margin_bottom(14)
        side_box.pack_end(tips, False, False, 0)

        root.pack_start(side_box, False, False, 0)
        root.pack_start(stack, True, True, 0)
        self.add(root)

        self.sync_from_config(selected_id)
        self.show_all()

    def _refresh_style(self):
        try:
            self.css.load_from_data(settings_css().encode())
        except GLib.Error as e:
            print(f"latster-media-displayer: settings CSS error: {e.message}", file=sys.stderr)

    def _page(self, rows):
        grid = Gtk.Grid(column_spacing=16, row_spacing=11, border_width=20)
        for r, entry in enumerate(rows):
            if isinstance(entry, str):
                hdr = Gtk.Label(label=entry.upper(), xalign=0)
                hdr.get_style_context().add_class("group-title")
                grid.attach(hdr, 0, r, 2, 1)
                continue
            title, widget = entry[0], entry[1]
            note = entry[2] if len(entry) > 2 else None
            if title is None:
                grid.attach(widget, 0, r, 2, 1)
                continue
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.set_hexpand(True)
            box.set_valign(Gtk.Align.CENTER)
            lbl = Gtk.Label(label=title, xalign=0)
            box.pack_start(lbl, False, False, 0)
            if note:
                sub = Gtk.Label(label=note, xalign=0)
                sub.set_line_wrap(True)
                sub.get_style_context().add_class("dim-label")
                box.pack_start(sub, False, False, 0)
            widget.set_halign(Gtk.Align.END)
            widget.set_valign(Gtk.Align.CENTER)
            grid.attach(box, 0, r, 1, 1)
            grid.attach(widget, 1, r, 1, 1)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(grid)
        return scroll

    def _displays_page(self):
        sel_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.disp_combo = Gtk.ComboBoxText()
        self.disp_combo.set_size_request(180, -1)
        self.disp_combo.connect("changed", self._on_display_selected)
        self.btn_del_disp = Gtk.Button(label="Delete")
        self.btn_del_disp.get_style_context().add_class("danger-btn")
        self.btn_del_disp.connect("clicked", self._on_delete_display)
        sel_row.pack_start(self.disp_combo, False, False, 0)
        sel_row.pack_start(self.btn_del_disp, False, False, 0)

        self.entry_name = Gtk.Entry()
        self.entry_name.set_width_chars(20)
        self.entry_name.connect("activate", self._on_name_commit)
        self.entry_name.connect("focus-out-event", lambda *_: self._on_name_commit() or False)

        self.lbl_source = Gtk.Label(label="None", xalign=1)
        self.lbl_source.set_ellipsize(3)
        self.lbl_source.set_max_width_chars(26)
        self.lbl_source.get_style_context().add_class("dim-label")

        src_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_pick_file = Gtk.Button(label="Attach Image / GIF…")
        self.btn_pick_file.get_style_context().add_class("suggested-action")
        self.btn_pick_file.connect("clicked", self._on_pick_file)
        self.btn_pick_folder = Gtk.Button(label="Attach Folder…")
        self.btn_pick_folder.connect("clicked", self._on_pick_folder)
        self.btn_clear_media = Gtk.Button(label="Clear")
        self.btn_clear_media.connect("clicked", self._on_clear_media)
        src_btns.pack_start(self.btn_pick_file, False, False, 0)
        src_btns.pack_start(self.btn_pick_folder, False, False, 0)
        src_btns.pack_start(self.btn_clear_media, False, False, 0)

        self.combo_fit = Gtk.ComboBoxText()
        for ident, label in FIT_OPTIONS:
            self.combo_fit.append(ident, label)
        self.combo_fit.connect("changed", self._on_fit_changed)

        self.spin_radius = self._spin_for_display("corner_radius", 1)

        rate_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.spin_mins = Gtk.SpinButton.new_with_range(*RANGES["interval_minutes"], 1)
        self.spin_mins.set_numeric(True)
        self.spin_mins.connect("value-changed", self._on_rate_changed)
        self.spin_secs = Gtk.SpinButton.new_with_range(*RANGES["interval_seconds"], 1)
        self.spin_secs.set_numeric(True)
        self.spin_secs.connect("value-changed", self._on_rate_changed)
        rate_box.pack_start(self.spin_mins, False, False, 0)
        rate_box.pack_start(Gtk.Label(label="min"), False, False, 0)
        rate_box.pack_start(self.spin_secs, False, False, 0)
        rate_box.pack_start(Gtk.Label(label="sec"), False, False, 0)
        self.rate_box = rate_box

        self.spin_w = self._spin_for_display("width", 10)
        self.spin_h = self._spin_for_display("height", 10)

        self.sw_locked = Gtk.Switch()
        self.sw_locked.connect("notify::active", lambda sw, _p: self._push_disp("locked", sw.get_active()))
        self.sw_visible = Gtk.Switch()
        self.sw_visible.connect("notify::active", lambda sw, _p: self._push_disp("visible", sw.get_active()))

        self._disp_controls = [
            self.btn_del_disp,
            self.entry_name,
            self.btn_pick_file,
            self.btn_pick_folder,
            self.btn_clear_media,
            self.combo_fit,
            self.spin_radius,
            self.spin_w,
            self.spin_h,
            self.sw_locked,
            self.sw_visible,
        ]

        self.empty_banner = Gtk.Label(
            label="No displays yet. Click 'New Display' above to drag and create one on your desktop.",
            xalign=0,
        )
        self.empty_banner.set_line_wrap(True)
        self.empty_banner.get_style_context().add_class("dim-label")

        return self._page([
            (None, self.empty_banner),
            "Active Display",
            ("Select display", sel_row),
            ("Display name", self.entry_name),
            "Attached Media",
            ("Current source", self.lbl_source),
            ("Choose media", src_btns),
            ("Folder change rate", self.rate_box, "Cycles first to last in folder (minutes + seconds)"),
            "Shape & Approach",
            ("Image fit mode", self.combo_fit),
            ("Corner radius (px)", self.spin_radius, "Rounds edges while keeping a 4-sided shape"),
            "Size & Behavior",
            ("Width (px)", self.spin_w),
            ("Height (px)", self.spin_h),
            ("Lock position & size", self.sw_locked),
            ("Visible", self.sw_visible),
        ])

    def _settings_page(self):
        self.sw_autostart = Gtk.Switch()
        self.sw_autostart.connect("notify::active", self._on_autostart_toggled)

        self.sw_pause_obscured = Gtk.Switch()
        self.sw_pause_obscured.connect(
            "notify::active", lambda sw, _p: self._push_global("pause_when_obscured", sw.get_active())
        )

        self.combo_def_fit = Gtk.ComboBoxText()
        for ident, label in FIT_OPTIONS:
            self.combo_def_fit.append(ident, label)
        self.combo_def_fit.connect(
            "changed",
            lambda c: self._push_global("default_fit_mode", c.get_active_id()) if c.get_active_id() else None,
        )

        self.spin_def_radius = Gtk.SpinButton.new_with_range(*RANGES["corner_radius"], 1)
        self.spin_def_radius.set_numeric(True)
        self.spin_def_radius.connect(
            "value-changed", lambda sp: self._push_global("default_corner_radius", sp.get_value_as_int())
        )

        def_rate_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.spin_def_mins = Gtk.SpinButton.new_with_range(*RANGES["interval_minutes"], 1)
        self.spin_def_mins.set_numeric(True)
        self.spin_def_mins.connect("value-changed", self._on_def_rate_changed)
        self.spin_def_secs = Gtk.SpinButton.new_with_range(*RANGES["interval_seconds"], 1)
        self.spin_def_secs.set_numeric(True)
        self.spin_def_secs.connect("value-changed", self._on_def_rate_changed)
        def_rate_box.pack_start(self.spin_def_mins, False, False, 0)
        def_rate_box.pack_start(Gtk.Label(label="min"), False, False, 0)
        def_rate_box.pack_start(self.spin_def_secs, False, False, 0)
        def_rate_box.pack_start(Gtk.Label(label="sec"), False, False, 0)

        pack_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_export_pack = Gtk.Button(label="Export .latster Pack…")
        self.btn_export_pack.get_style_context().add_class("suggested-action")
        self.btn_export_pack.connect("clicked", self._on_export_pack)
        self.btn_import_pack = Gtk.Button(label="Import .latster Pack…")
        self.btn_import_pack.connect("clicked", self._on_import_pack)
        self.btn_revert_pack = Gtk.Button(label="Revert Last Pack")
        self.btn_revert_pack.connect("clicked", self._on_revert_pack)
        pack_box.pack_start(self.btn_export_pack, False, False, 0)
        pack_box.pack_start(self.btn_import_pack, False, False, 0)
        pack_box.pack_start(self.btn_revert_pack, False, False, 0)

        return self._page([
            "Startup & Performance",
            ("Start on desktop startup", self.sw_autostart, "Automatically restore displays when you log in"),
            ("Pause GIFs when covered", self.sw_pause_obscured, "Reduces CPU usage when windows cover a display"),
            "Defaults for New Displays",
            ("Default fit mode", self.combo_def_fit),
            ("Default corner radius (px)", self.spin_def_radius),
            ("Default folder rate", def_rate_box),
            "Theme Packs",
            ("Share or apply .latster packs", pack_box, "Export displays and media, or import a shared pack"),
            "Shortcut",
            ("Global shortcut", self._hotkey_row(), "Show / hide all displays"),
            (None, self.hotkey_note),
            *([(None, self.wayland_note)] if WAYLAND else []),
        ])

    def _about_page(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, border_width=28)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_halign(Gtk.Align.CENTER)

        about_pb = load_logo_pixbuf(84)
        if about_pb is not None:
            logo = Gtk.Image.new_from_pixbuf(about_pb)
            logo.set_halign(Gtk.Align.CENTER)
            outer.pack_start(logo, False, False, 0)

        title = Gtk.Label()
        title.set_markup("<span size='x-large' weight='bold'>Latster Desktop Series</span>")
        title.set_halign(Gtk.Align.CENTER)

        body = Gtk.Label(
            label=(
                "The Latster Desktop Series is a collection of customization apps "
                "built by someone who got tired of trying to find good ones."
            )
        )
        body.set_justify(Gtk.Justification.CENTER)
        body.set_line_wrap(True)
        body.set_max_width_chars(44)
        body.get_style_context().add_class("about-body")

        outer.pack_start(title, False, False, 0)
        outer.pack_start(body, False, False, 0)

        more_lbl = Gtk.Label(label="MORE FROM LATSTER")
        more_lbl.get_style_context().add_class("group-title")
        more_lbl.set_halign(Gtk.Align.CENTER)
        more_lbl.set_margin_top(10)

        link_btn = Gtk.Button(label="Latster Music Widget on GitHub →")
        link_btn.set_halign(Gtk.Align.CENTER)
        link_btn.set_tooltip_text("https://github.com/Latster/latster-music-widget")
        link_btn.connect(
            "clicked",
            lambda *_: self._open_url("https://github.com/Latster/latster-music-widget"),
        )

        outer.pack_start(more_lbl, False, False, 0)
        outer.pack_start(link_btn, False, False, 0)
        return outer

    def _open_url(self, url):
        try:
            Gtk.show_uri_on_window(self, url, Gdk.CURRENT_TIME)
        except Exception:
            webbrowser.open(url)

    def _spin_for_display(self, key, step=1):
        lo, hi = RANGES[key]
        w = Gtk.SpinButton.new_with_range(lo, hi, step)
        w.set_numeric(True)
        w.connect("value-changed", lambda sp: self._push_disp(key, sp.get_value_as_int()))
        return w

    def _current_display(self):
        displays = self.app.cfg.get("displays", [])
        if not displays:
            return None
        for d in displays:
            if d["id"] == self.selected_id:
                return d
        return displays[0]

    def _push_disp(self, key, value):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        self.app.update_display(d["id"], {key: value})

    def _push_global(self, key, value):
        if self._syncing:
            return
        self.app.update_global({key: value})

    def _on_display_selected(self, combo):
        if self._syncing:
            return
        ident = combo.get_active_id()
        if ident:
            self.selected_id = ident
            self.sync_from_config(ident)

    def _on_delete_display(self, *_):
        d = self._current_display()
        if d is not None:
            self.app.remove_display(d["id"])

    def _on_name_commit(self, *_):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        txt = self.entry_name.get_text().strip()
        if txt:
            self.app.update_display(d["id"], {"name": txt})

    def _on_pick_file(self, *_):
        d = self._current_display()
        if d is not None:
            self.app.pick_file_for_display(d["id"], parent=self)

    def _on_pick_folder(self, *_):
        d = self._current_display()
        if d is not None:
            self.app.pick_folder_for_display(d["id"], parent=self)

    def _on_clear_media(self, *_):
        d = self._current_display()
        if d is not None:
            self.app.update_display(d["id"], {"source_type": "none", "source_path": ""}, reload_media_needed=True)

    def _on_fit_changed(self, combo):
        if self._syncing:
            return
        ident = combo.get_active_id()
        if ident in FIT_MODES:
            self._push_disp("fit_mode", ident)

    def _on_rate_changed(self, *_):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        mins = self.spin_mins.get_value_as_int()
        secs = self.spin_secs.get_value_as_int()
        if mins == 0 and secs == 0:
            secs = 5
            self._syncing = True
            self.spin_secs.set_value(secs)
            self._syncing = False
        self.app.update_display(d["id"], {"interval_minutes": mins, "interval_seconds": secs})

    def _on_def_rate_changed(self, *_):
        if self._syncing:
            return
        mins = self.spin_def_mins.get_value_as_int()
        secs = self.spin_def_secs.get_value_as_int()
        if mins == 0 and secs == 0:
            secs = 5
            self._syncing = True
            self.spin_def_secs.set_value(secs)
            self._syncing = False
        self.app.update_global({"default_interval_minutes": mins, "default_interval_seconds": secs})

    def _show_message(self, title, body, msg_type=Gtk.MessageType.INFO):
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=msg_type,
            buttons=Gtk.ButtonsType.OK,
            text=title,
        )
        dlg.format_secondary_text(body)
        dlg.run()
        dlg.destroy()

    def _on_export_pack(self, *_):
        dlg = Gtk.Dialog(title="Export .latster Pack", transient_for=self, flags=Gtk.DialogFlags.MODAL)
        dlg.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            "Choose Save File…", Gtk.ResponseType.OK,
        )
        dlg.set_default_response(Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_border_width(14)
        box.set_spacing(10)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        lbl_name = Gtk.Label(label="Pack name", xalign=0)
        entry_name = Gtk.Entry()
        entry_name.set_text("Latster Media Pack")
        entry_name.set_activates_default(True)

        lbl_author = Gtk.Label(label="Author", xalign=0)
        entry_author = Gtk.Entry()
        entry_author.set_text(os.environ.get("USER", ""))
        entry_author.set_activates_default(True)

        grid.attach(lbl_name, 0, 0, 1, 1)
        grid.attach(entry_name, 1, 0, 1, 1)
        grid.attach(lbl_author, 0, 1, 1, 1)
        grid.attach(entry_author, 1, 1, 1, 1)
        box.add(grid)
        dlg.show_all()

        resp = dlg.run()
        pack_name = entry_name.get_text().strip()
        author = entry_author.get_text().strip()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return
        if not pack_name:
            self._show_message("Export failed", "Pack name cannot be empty.", Gtk.MessageType.ERROR)
            return

        chooser = Gtk.FileChooserDialog(
            title="Save .latster Pack",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        chooser.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_SAVE, Gtk.ResponseType.OK,
        )
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(f"{pack_slug(pack_name)}.latster")
        flt = Gtk.FileFilter()
        flt.set_name("Latster Theme Packs (*.latster)")
        flt.add_pattern("*.latster")
        chooser.add_filter(flt)

        cresp = chooser.run()
        save_path = chooser.get_filename() if cresp == Gtk.ResponseType.OK else None
        chooser.destroy()
        if not save_path:
            return
        if not save_path.lower().endswith(".latster"):
            save_path += ".latster"

        try:
            written, warnings = self.app.export_pack(save_path, pack_name, author)
        except PackError as exc:
            self._show_message("Export failed", str(exc), Gtk.MessageType.ERROR)
            return

        msg = f"Saved pack to:\n{written}"
        if warnings:
            msg += "\n\nSkipped missing media:\n" + "\n".join(f"- {w}" for w in warnings)
        self._show_message("Pack exported", msg)

    def _on_import_pack(self, *_):
        chooser = Gtk.FileChooserDialog(
            title="Import .latster Pack",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        pack_flt = Gtk.FileFilter()
        pack_flt.set_name("Latster Theme Packs (*.latster, *.zip)")
        pack_flt.add_pattern("*.latster")
        pack_flt.add_pattern("*.zip")
        chooser.add_filter(pack_flt)
        all_flt = Gtk.FileFilter()
        all_flt.set_name("All Files")
        all_flt.add_pattern("*")
        chooser.add_filter(all_flt)

        resp = chooser.run()
        chosen = chooser.get_filename() if resp == Gtk.ResponseType.OK else None
        chooser.destroy()
        if not chosen:
            return

        try:
            res = self.app.import_pack(chosen)
        except PackError as exc:
            self._show_message("Import failed", str(exc), Gtk.MessageType.ERROR)
            return

        manifest = res["manifest"]
        pname = manifest.get("pack_name", "Pack")
        author = manifest.get("author", "")
        by_txt = f" by {author}" if author else ""
        self._show_message("Pack imported", f"Applied '{pname}'{by_txt}.")

    def _on_revert_pack(self, *_):
        try:
            self.app.revert_last_pack()
        except PackError as exc:
            self._show_message("Revert failed", str(exc), Gtk.MessageType.ERROR)
            return
        self._show_message("Pack reverted", "Restored the previous display configuration.")

    def _on_autostart_toggled(self, sw, _p):
        if self._syncing:
            return
        self.app.set_autostart_enabled(sw.get_active())

    def _hotkey_row(self):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.hotkey_btn = Gtk.Button(label="Click to set…")
        self.hotkey_btn.set_size_request(170, -1)
        self.hotkey_btn.connect("clicked", self.begin_hotkey_capture)
        self.hotkey_btn.connect("key-press-event", self.on_hotkey_key)
        self.hotkey_btn.connect("focus-out-event", lambda *_: self.end_hotkey_capture() or False)
        clear = Gtk.Button(label="Clear")
        clear.connect("clicked", self.on_clear_hotkey)
        box.pack_start(self.hotkey_btn, False, False, 0)
        box.pack_start(clear, False, False, 0)
        self.hotkey_note = Gtk.Label(xalign=0, hexpand=True)
        self.hotkey_note.set_line_wrap(True)
        self.hotkey_note.get_style_context().add_class("dim-label")
        self.wayland_note = Gtk.Label(xalign=0, hexpand=True)
        self.wayland_note.set_line_wrap(True)
        self.wayland_note.get_style_context().add_class("wayland-note")
        self.wayland_note.set_text(WAYLAND_NOTE)
        return box

    def begin_hotkey_capture(self, *_):
        if self._capturing_hotkey:
            return
        self._capturing_hotkey = True
        self.app.suspend_hotkey()
        self.hotkey_btn.set_label("Press keys… (Esc cancels)")
        self.hotkey_btn.get_style_context().add_class("suggested-action")
        self.hotkey_btn.grab_focus()

    def end_hotkey_capture(self, restore_binding=True):
        if not self._capturing_hotkey:
            return
        self._capturing_hotkey = False
        self.hotkey_btn.get_style_context().remove_class("suggested-action")
        if restore_binding:
            self.app.apply_hotkey()
        self.refresh_hotkey_ui()

    def on_hotkey_key(self, _w, event):
        if not self._capturing_hotkey:
            return False
        name = Gdk.keyval_name(event.keyval)
        if not name or name in MODIFIER_KEYS:
            return True
        if name == "Escape":
            self.end_hotkey_capture()
            return True
        if name == "BackSpace" and not (event.state & Gdk.ModifierType.MODIFIER_MASK):
            self.on_clear_hotkey()
            return True
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        accel = Gtk.accelerator_name(event.keyval, mods)
        self._capturing_hotkey = False
        self.hotkey_btn.get_style_context().remove_class("suggested-action")
        self.app.update_global({"hotkey": accel})
        self.app.apply_hotkey()
        self.refresh_hotkey_ui()
        return True

    def on_clear_hotkey(self, *_):
        self._capturing_hotkey = False
        self.hotkey_btn.get_style_context().remove_class("suggested-action")
        self.app.update_global({"hotkey": ""})
        self.app.apply_hotkey()
        self.refresh_hotkey_ui()

    def refresh_hotkey_ui(self):
        if self._capturing_hotkey:
            return
        key = self.app.cfg.get("hotkey", "")
        if key:
            keyval, mods = Gtk.accelerator_parse(key)
            label = Gtk.accelerator_get_label(keyval, mods) if keyval else key
        else:
            label = "Off (click to set)"
        self.hotkey_btn.set_label(label)
        notes = {
            "off": "Click and press a shortcut (for example Ctrl+Alt+D). Backspace clears it.",
            "ok": "Active: press this combination anytime to show or hide all displays.",
            "failed": "Could not register that shortcut (another app probably uses it).",
            "missing": "Install gir1.2-keybinder-3.0 for built-in shortcuts, then restart.",
        }
        self.hotkey_note.set_text(notes.get(self.app.hotkey_status, ""))

    def sync_from_config(self, focus_id=None):
        if focus_id:
            self.selected_id = focus_id
        self._syncing = True
        try:
            displays = self.app.cfg.get("displays", [])
            self.disp_combo.remove_all()
            for d in displays:
                self.disp_combo.append(d["id"], f"{d['name']} ({d['width']}×{d['height']})")

            has_disp = len(displays) > 0
            self.empty_banner.set_visible(not has_disp)
            for w in self._disp_controls:
                w.set_sensitive(has_disp)

            cur = self._current_display()
            if cur is not None:
                self.selected_id = cur["id"]
                self.disp_combo.set_active_id(cur["id"])
                self.entry_name.set_text(cur["name"])
                if cur["source_type"] == "none" or not cur["source_path"]:
                    self.lbl_source.set_text("None attached")
                    self.lbl_source.set_tooltip_text("")
                else:
                    tag = "Folder" if cur["source_type"] == "folder" else "File"
                    self.lbl_source.set_text(f"{tag}: {os.path.basename(cur['source_path'])}")
                    self.lbl_source.set_tooltip_text(cur["source_path"])
                self.combo_fit.set_active_id(cur["fit_mode"])
                self.spin_radius.set_value(cur["corner_radius"])
                self.spin_mins.set_value(cur["interval_minutes"])
                self.spin_secs.set_value(cur["interval_seconds"])
                is_folder = cur["source_type"] == "folder"
                self.spin_mins.set_sensitive(is_folder)
                self.spin_secs.set_sensitive(is_folder)
                self.spin_w.set_value(cur["width"])
                self.spin_h.set_value(cur["height"])
                self.sw_locked.set_active(bool(cur["locked"]))
                self.sw_visible.set_active(bool(cur["visible"]))
                self.btn_clear_media.set_sensitive(cur["source_type"] != "none")
            else:
                self.entry_name.set_text("")
                self.lbl_source.set_text("None")
                self.spin_mins.set_sensitive(False)
                self.spin_secs.set_sensitive(False)

            self.sw_autostart.set_active(bool(self.app.cfg.get("autostart", False)))
            self.sw_pause_obscured.set_active(bool(self.app.cfg.get("pause_when_obscured", True)))
            self.combo_def_fit.set_active_id(self.app.cfg.get("default_fit_mode", "cover"))
            self.spin_def_radius.set_value(self.app.cfg.get("default_corner_radius", 16))
            self.spin_def_mins.set_value(self.app.cfg.get("default_interval_minutes", 1))
            self.spin_def_secs.set_value(self.app.cfg.get("default_interval_seconds", 0))
            self.btn_revert_pack.set_sensitive(has_backup())
            self.refresh_hotkey_ui()
        finally:
            self._syncing = False
