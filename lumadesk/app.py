"""Entry point: starts the light engine, the local interface and the tray icon."""
import argparse
import ctypes
import json
import os
import subprocess
import sys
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


def driver_command(a):
    """For the installer: put the answer in a small file, and a number in the exit code."""
    from . import drivers
    found = drivers.check()
    if a.driver_check:
        out, lines = a.driver_check, [found["text"], found["link"] or ""]
        code = {"ok": 0, "none": 10, "driver": 11}.get(found["state"], 12)
    else:
        out, code = a.driver_install, drivers.install(found["ids"]) if found["state"] == "driver" else 0
        lines = [drivers.RESULTS[code], found["link"] or ""]
    Path(out).write_text("\n".join(lines), "utf-8-sig")
    sys.exit(code)


def tray_icon(size=64):
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(img)
    for box, c in (((2, 6, 34, 34), "#19E3B1"), ((30, 6, 62, 34), "#6B5BFF"), ((2, 28, 34, 56), "#FFB46B"), ((30, 28, 62, 56), "#FF4D6D")):
        d.ellipse(box, fill=c)
    img = img.filter(ImageFilter.GaussianBlur(4))
    ImageDraw.Draw(img).rounded_rectangle((12, 16, 52, 46), 5, fill="#17181D", outline="#ECEAE4", width=3)
    return img if size == 64 else img.resize((size, size), Image.LANCZOS)


def main():
    p = argparse.ArgumentParser(prog="LumaDesk")
    p.add_argument("--background", action="store_true", help="start in the tray without a window")
    p.add_argument("--demo", action="store_true", help="simulated strip, picture and sound; no hardware needed")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--data", help="settings folder")
    p.add_argument("--autostart", choices=("on", "off"), help="start with Windows, then exit")
    p.add_argument("--driver-check", metavar="FILE", help="write the state of the controller's driver to a file, then exit")
    p.add_argument("--driver-install", metavar="FILE", help="get a missing driver from Windows Update, then exit")
    a = p.parse_args()
    if a.autostart:
        from .server import autostart
        return autostart(a.autostart == "on")
    if a.driver_check or a.driver_install:
        return driver_command(a)
    if already_running(a.port):
        return None if a.background else open_window(a.port)
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass

    from .desktop import Desktop
    from .engine import Engine
    from .server import make_server
    from .store import Store
    engine, done = Engine(Store(a.data), a.demo), threading.Event()
    show = lambda: open_window(a.port)
    desktop = None if a.demo else Desktop(engine, {
        "toggle": engine.toggle, "up": lambda: engine.brighten(10), "down": lambda: engine.brighten(-10),
        "next": engine.scene_next, "show": show})
    server = make_server(engine, a.port, done.set, show, desktop)
    engine.start()
    if desktop:
        desktop.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()

    icon = None
    if not a.demo:
        import pystray
        from pystray import Menu, MenuItem as Item
        mode = lambda m: Item(m[1], lambda: engine.apply({"mode": m[0], "on": True}),
                              checked=lambda _: engine.s["mode"] == m[0], radio=True)
        icon = pystray.Icon("LumaDesk", tray_icon(), "LumaDesk", Menu(
            Item("Open LumaDesk", lambda: open_window(a.port), default=True),
            Item("Lights on", lambda: engine.toggle(), checked=lambda _: engine.view()["on"]),
            Item("Automatic looks", lambda: engine.apply({"auto": {"apps": not engine.s["auto"]["apps"]}}),
                 checked=lambda _: engine.s["auto"]["apps"]),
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
