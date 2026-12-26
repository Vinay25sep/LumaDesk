# LumaDesk

Ambient lighting control for Adalight LED strips (Arduino Nano and similar) on Windows.

## Install

Download the setup file from the [latest release](https://github.com/Vinay25sep/LumaDesk/releases/latest) and run it. It includes everything, so Python is not needed. Windows 10 (1809) or newer, 64-bit.

The setup checks the USB driver of your light controller (CH340, CP210x, FTDI or Arduino). If it is missing, **Install driver** gets it from Windows Update, so no drivers are bundled. The same check is in the app: click the label at the top of its window.

The setup file is not code-signed, so Windows SmartScreen may warn about it.

## Run from source

Double-click `Start LumaDesk.bat`. Needs Python 3.12 or newer; the first run downloads its libraries into `.venv`.

LumaDesk stays by the clock when you close its window. Quit it from the tray icon, or from Settings, General.
Only one program can use the strip at a time, so close GlowSync or Prismatik first (LumaDesk offers to do this for you).

## Match it to your screen

Move the LumaDesk window to the monitor with the strip, then open these from Screen mode or Settings:

- **Align lights** moves each corner of the strip, one light at a time, until it meets the real corner.
- **Calibrate colours** fixes colour order, white balance and shades by comparing the screen with the glow.

![Align lights](docs/renders/7%20Align%20lights.png)

## Automatic looks and shortcuts

Settings, Automatic: a full-screen game gets the Game look and a full-screen video or browser gets Cinema. Your own look comes back afterwards.
You can add other programs. The lights also go off when the PC locks, sleeps or turns its screens off.

Settings, Shortcuts: these work in every program and can be changed.

| Keys | Action |
|---|---|
| Ctrl+Alt+F8 | Lights on or off |
| Ctrl+Alt+F9, F10 | Dimmer, brighter |
| Ctrl+Alt+F11 | Next scene |

## Try it without a strip

    .venv\Scripts\python run.pyw --demo --port 47399 --data demo-data

Then open http://127.0.0.1:47399

## Code map

| File | Job |
|---|---|
| `lumadesk/app.py` | Start-up, window, tray icon |
| `lumadesk/engine.py` | The frame loop: mode, fades, brightness, power limit, timers |
| `lumadesk/device.py` | USB serial (Adalight), reconnecting, connection states |
| `lumadesk/capture.py`, `audio.py` | Screen sampling, PC sound analysis |
| `lumadesk/effects.py`, `layout.py` | Patterns, and where each light sits |
| `lumadesk/desktop.py` | Program in front, lock and sleep, keyboard shortcuts |
| `lumadesk/drivers.py`, `drivers.ps1` | Controller driver check, and install from Windows Update |
| `installer/` | Builds the setup file: `powershell -ExecutionPolicy Bypass -File installer\build.ps1` |
| `lumadesk/store.py` | Settings, validation, GlowSync import |
| `lumadesk/server.py`, `web/` | Interface, served to this PC only |

Tests: `.venv\Scripts\python tests\test_lumadesk.py`

Settings: `%APPDATA%\LumaDesk\settings.json`. Log: `%LOCALAPPDATA%\LumaDesk\log.txt`.

## Licence

[MIT](LICENSE). The libraries in `requirements.txt` are downloaded separately and keep their own licences.
