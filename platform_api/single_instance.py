import json
import os
import secrets
import socket
import threading

from .paths import APP_NAME, IS_LINUX, legacy_pid_file_path, lock_file_path


def _read_lock_info(app_name=APP_NAME):
    path = lock_file_path(app_name)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        port = int(data.get("port", 0))
        token = str(data.get("token", ""))
        pid = int(data.get("pid", 0))
        if port <= 0 or not token:
            return None
        return {"port": port, "token": token, "pid": pid, "path": path}
    except (OSError, ValueError, TypeError):
        return None


def _remove_if_stale(path, expected_pid):
    try:
        cur = _read_lock_info_at(path)
        if cur is None or cur.get("pid") == expected_pid:
            os.remove(path)
    except OSError:
        pass


def _read_lock_info_at(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def send_command(command, app_name=APP_NAME, timeout=1.0):
    info = _read_lock_info(app_name)
    if info is None:
        return False
    if info["pid"] == os.getpid():
        return False
    payload = (json.dumps({"token": info["token"], "cmd": str(command)}) + "\n").encode("utf-8")
    try:
        with socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(payload)
            reply = sock.recv(64).decode("utf-8", errors="ignore").strip()
            return reply == "ok"
    except OSError:
        _remove_if_stale(info["path"], info["pid"])
        return False


class SingleInstanceServer:
    def __init__(self, app_name=APP_NAME, on_command=None, dispatch=None):
        self.app_name = app_name
        self.on_command = on_command
        self.dispatch = dispatch
        self.lock_path = lock_file_path(app_name)
        self.pid_path = legacy_pid_file_path(app_name)
        self.token = secrets.token_hex(16)
        self.sock = None
        self.port = 0
        self._stop_event = threading.Event()
        self._thread = None

    def start(self):
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        srv.settimeout(0.25)
        self.sock = srv
        self.port = srv.getsockname()[1]

        tmp_lock = self.lock_path + ".tmp"
        payload = json.dumps({"port": self.port, "token": self.token, "pid": os.getpid()})
        with open(tmp_lock, "w", encoding="utf-8") as f:
            f.write(payload)
        if not os.name == "nt":
            try:
                os.chmod(tmp_lock, 0o600)
            except OSError:
                pass
        os.replace(tmp_lock, self.lock_path)

        if IS_LINUX:
            try:
                with open(self.pid_path, "w", encoding="utf-8") as f:
                    f.write(str(os.getpid()))
            except OSError:
                pass

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self.port

    def _serve(self):
        while not self._stop_event.is_set() and self.sock is not None:
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    conn.settimeout(1.0)
                    raw = b""
                    while not raw.endswith(b"\n") and len(raw) < 4096:
                        chunk = conn.recv(1024)
                        if not chunk:
                            break
                        raw += chunk
                    msg = json.loads(raw.decode("utf-8", errors="ignore").strip() or "{}")
                    if msg.get("token") != self.token:
                        conn.sendall(b"err\n")
                        continue
                    cmd = str(msg.get("cmd", "")).strip()
                    if not cmd:
                        conn.sendall(b"err\n")
                        continue
                    if self.on_command is not None:
                        if self.dispatch is not None:
                            self.dispatch(lambda c=cmd: self.on_command(c) and False)
                        else:
                            self.on_command(cmd)
                    conn.sendall(b"ok\n")
                except (OSError, ValueError, TypeError):
                    try:
                        conn.sendall(b"err\n")
                    except OSError:
                        pass

    def stop(self):
        self._stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.6)
        self._thread = None
        _remove_if_stale(self.lock_path, os.getpid())
        if IS_LINUX:
            try:
                with open(self.pid_path, encoding="utf-8") as f:
                    if int(f.read().strip()) == os.getpid():
                        os.remove(self.pid_path)
            except (OSError, ValueError):
                pass
