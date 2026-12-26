"""Local web server for the interface. Listens on this PC only."""
import base64
import json
import subprocess
import sys
import time
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, capture
from .desktop import open_apps
from .device import RIVALS, ports
from .engine import TESTS
from .layout import CORNERS
from .store import HEX

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".png": "image/png"}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart(enable=None):
    if enable is None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, "LumaDesk")
            return True
        except OSError:
            return False
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enable:
            if getattr(sys, "frozen", False):            # the installed version is one program
                start = f'"{sys.executable}"'
            else:
                start = f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).parents[1] / "run.pyw"}"'
            winreg.SetValueEx(k, "LumaDesk", 0, winreg.REG_SZ, start + " --background")
        else:
            try:
                winreg.DeleteValue(k, "LumaDesk")
            except FileNotFoundError:
                pass


def make_server(engine, port, quit_, show, desktop=None):
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def command(m):
        c = m.get("cmd")
        if c == "set":
            engine.apply(m["patch"])
        elif c == "undo":
            engine.undo()
        elif c == "scene.save":
            engine.scene_save(m.get("name", ""))
        elif c == "scene.apply":
            engine.scene_apply(m["id"])
        elif c == "scene.delete":
            engine.scene_delete(m["id"])
        elif c == "test":
            focus, hex_ = m.get("focus"), m.get("hex", "#FFFFFF")
            if m.get("kind") in TESTS and focus in (None, *CORNERS) and HEX.match(hex_):
                engine.run_test(m["kind"], focus, hex_)
            else:
                engine.end_test()
        elif c == "nudge":
            if m["corner"] not in CORNERS:
                raise ValueError("unknown corner")
            engine.nudge(m["corner"], int(m["step"]))
        elif c == "auto.skip":
            engine.auto_skip()
        elif c == "keys.pause":
            if desktop:
                desktop.pause(bool(m["on"]))
        elif c == "sleep":
            engine.sleep(m.get("minutes"))
        elif c == "reconnect":
            engine.device.retry.set()
        elif c == "driver.install":
            engine.device.install_driver()
        elif c == "autostart":
            autostart(bool(m["on"]))
            engine.version += 1
        elif c == "close_blocker":
            # Only programs on the known list, and only after the user confirmed in the interface.
            blocker = engine.device.blocker
            if blocker and blocker[0] in RIVALS:
                subprocess.run(["taskkill", "/F", "/IM", blocker[0]], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
                time.sleep(0.5)
                engine.device.retry.set()
        elif c == "show":
            show()
        elif c == "quit":
            quit_()
        else:
            raise ValueError("unknown command")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _ours(self):
            if self.headers.get("Host") in allowed:
                return True
            self._send(403, b"{}")
            return False

        def do_GET(self):
            if not self._ours():
                return
            path = self.path.split("?")[0]
            if path == "/api/live":
                return self._live()
            if path == "/api/info":
                info = {"app": "LumaDesk", "version": __version__, "ports": ports(), "autostart": autostart(),
                        "monitors": capture.labels(), "imported": engine.imported,
                        "demo": engine.demo}
                return self._send(200, json.dumps(info).encode())
            if path == "/api/apps":
                return self._send(200, json.dumps(open_apps()).encode())
            file = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if WEB.resolve() not in file.parents or not file.is_file():
                return self._send(404, b"{}")
            self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(size) if size <= 200_000 else b""
            if not self._ours():
                return
            # Other websites can't add this header without permission, so they can't drive the lights.
            if self.path != "/api/do" or self.headers.get("X-LumaDesk") != "1":
                return self._send(403, b"{}")
            try:
                command(json.loads(body))
                self._send(200, b'{"ok":true}')
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                self._send(400, json.dumps({"error": str(e)}).encode())
            except OSError as e:
                self._send(500, json.dumps({"error": str(e)}).encode())

        def _live(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            seen, health_at = 0, 0
            try:
                while not engine.stop.is_set():
                    msg = {"f": base64.b64encode(engine.preview).decode()}
                    thumb = engine.thumb()
                    if thumb:
                        msg["t"] = base64.b64encode(thumb).decode()
                    now = time.monotonic()
                    if engine.version != seen:
                        with engine.lock:
                            seen, msg["s"], msg["xy"] = engine.version, engine.s, engine.xy.round(4).tolist()
                        health_at = 0
                    if now - health_at > 0.5:
                        health_at, msg["h"] = now, engine.health()
                    self.wfile.write(b"data: " + json.dumps(msg).encode() + b"\n\n")
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                pass
            self.close_connection = True

    class Server(ThreadingHTTPServer):
        daemon_threads, allow_reuse_address = True, False

    return Server(("127.0.0.1", port), Handler)
