"""Entry point: starts the light engine, the local interface and the tray icon."""
import argparse
import ctypes
import json
import os
import subprocess
import threading
import urllib.request
import webbrowser
from pathlib import Path

PORT = 47321


def open_window(port):
    url = f"http://127.0.0.1:{port}/"
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        edge = Path(base or "") / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            profile = Path(os.environ["LOCALAPPDATA"]) / "LumaDesk" / "window"
            subprocess.Popen([str(edge), f"--app={url}", f"--user-data-dir={profile}", "--window-size=1320,860",
                              "--no-first-run", "--no-default-browser-check", "--disable-sync"])
            return
    webbrowser.open(url)


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=2) as r:
            return json.load(r).get("app") == "LumaDesk"
    except (OSError, ValueError):
        return False


def tray_icon():
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(img)
    for box, c in (((2, 6, 34, 34), "#19E3B1"), ((30, 6, 62, 34), "#6B5BFF"), ((2, 28, 34, 56), "#FFB46B"), ((30, 28, 62, 56), "#FF4D6D")):
        d.ellipse(box, fill=c)
    img = img.filter(ImageFilter.GaussianBlur(4))
    ImageDraw.Draw(img).rounded_rectangle((12, 16, 52, 46), 5, fill="#17181D", outline="#ECEAE4", width=3)
    return img


def main():
    p = argparse.ArgumentParser(prog="LumaDesk")
    p.add_argument("--background", action="store_true", help="start in the tray without a window")
    p.add_argument("--demo", action="store_true", help="simulated strip, picture and sound; no hardware needed")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--data", help="settings folder")
    a = p.parse_args()
    if already_running(a.port):
        return None if a.background else open_window(a.port)
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass

    from .engine import Engine
    from .server import make_server
    from .store import Store
    engine, done = Engine(Store(a.data), a.demo), threading.Event()
    server = make_server(engine, a.port, done.set, lambda: open_window(a.port))
    engine.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()

    icon = None
    if not a.demo:
        import pystray
        from pystray import Menu, MenuItem as Item
        mode = lambda m: Item(m[1], lambda: engine.apply({"mode": m[0], "on": True}),
                              checked=lambda _: engine.s["mode"] == m[0], radio=True)
        icon = pystray.Icon("LumaDesk", tray_icon(), "LumaDesk", Menu(
            Item("Open LumaDesk", lambda: open_window(a.port), default=True),
            Item("Lights on", lambda: engine.apply({"on": not engine.s["on"]}), checked=lambda _: engine.s["on"]),
            Menu.SEPARATOR,
            *map(mode, (("screen", "Screen"), ("color", "Colour"), ("effect", "Effects"), ("music", "Music"), ("paint", "Paint"))),
            Menu.SEPARATOR, Item("Quit and turn off lights", done.set)))
        icon.run_detached()
    if not (a.background or a.demo):
        open_window(a.port)
    try:
        while not done.wait(1):
            pass
    except KeyboardInterrupt:
        pass
    if icon:
        icon.stop()
    engine.close()
    server.shutdown()


if __name__ == "__main__":
    main()
