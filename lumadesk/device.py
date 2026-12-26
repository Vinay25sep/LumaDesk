"""Talks Adalight over USB serial, and explains in plain words what is wrong when it can't."""
import subprocess
import threading
import time

import serial
from serial.tools import list_ports

from . import drivers

CHIPS = {0x0403: "FTDI", 0x1A86: "CH340", 0x10C4: "CP210x", 0x2341: "Arduino", 0x2A03: "Arduino"}
RIVALS = {"glowsync.exe": "GlowSync", "prismatik.exe": "Prismatik", "arduino.exe": "Arduino IDE",
          "arduino ide.exe": "Arduino IDE"}


def header(count):
    hi, lo = (count - 1) >> 8 & 255, (count - 1) & 255
    return bytes([65, 100, 97, hi, lo, hi ^ lo ^ 0x55])


def frame_period(count, baud):
    """Shortest safe gap between frames: wire time, LED refresh (interrupts are off then), and a margin."""
    return (6 + 3 * count) * 10 / baud + count * 30e-6 + 0.004


def ports():
    return [{"port": p.device, "chip": CHIPS.get(p.vid, ""), "name": p.description or p.device}
            for p in sorted(list_ports.comports(), key=lambda p: (p.vid not in CHIPS, p.device))]


def rivals():
    """Running programs known to hold the strip's port."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=8,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return []
    return [(exe, name) for exe, name in RIVALS.items() if f'"{exe}"' in out]


class Device(threading.Thread):
    """States: searching, waking, live, quiet (sending but board never said hello), busy, missing, virtual."""

    def __init__(self, port="auto", baud=115200, virtual=False):
        super().__init__(daemon=True, name="device")
        self.port, self.baud, self.virtual = port, baud, virtual
        self.state, self.active, self.blocker, self.fps = "searching", None, None, 0.0
        self.payload, self.count = b"", 1
        self.driver, self.driver_job = None, None       # what the driver check says, and the progress of an install
        self.stop, self.retry, self.fresh = threading.Event(), threading.Event(), threading.Event()

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, new):
        if new != getattr(self, "_state", None):         # a short history, to explain a strip that comes and goes
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "strip:", new, flush=True)
        self._state = new

    def configure(self, port, baud, virtual):
        if (port, baud, virtual) != (self.port, self.baud, self.virtual):
            self.port, self.baud, self.virtual = port, baud, virtual
            self.retry.set()

    def install_driver(self):
        """Runs beside the lights. Windows asks for permission first."""
        found = self.driver
        if not found or found["state"] != "driver" or self.driver_job == "busy":
            return
        self.driver_job = "busy"

        def work():
            try:
                self.driver_job = drivers.RESULTS[drivers.install(found["ids"])]
            except OSError as e:
                self.driver_job = f"The driver could not be installed: {e}"
            print("Driver:", self.driver_job, flush=True)
            self.retry.set()
        threading.Thread(target=work, daemon=True, name="driver").start()

    def show(self, rgb_bytes):
        self.payload, self.count = rgb_bytes, len(rgb_bytes) // 3
        self.fresh.set()

    def _choose(self):
        found = ports()
        names = [p["port"] for p in found]
        if self.port != "auto" and self.port in names:
            return self.port
        likely = [p["port"] for p in found if p["chip"]]
        return likely[0] if likely else None

    def run(self):
        while not self.stop.is_set():
            self.retry.clear()
            if self.virtual:
                self.state, self.active = "virtual", None
                self._pump(None)
                continue
            port = self._choose()
            if not port:
                try:
                    self.driver = drivers.check()
                except OSError as e:
                    print("Driver check failed:", e, flush=True)
                self.state, self.active, self.fps = "missing", None, 0
                self.retry.wait(2)
                continue
            self.active, self.driver, self.driver_job = port, None, None
            link = None
            try:
                link = serial.Serial(port, self.baud, timeout=0.1, write_timeout=2)
                self.state, self.blocker = "waking", None
                self._pump(link) if self._hello(link) is not None else None
            except serial.SerialException as e:
                denied = "PermissionError" in str(e) and link is None
                if self.state not in ("busy", "missing"):
                    print("Connection problem:", e, flush=True)
                self.state, self.fps = ("busy" if denied else "missing"), 0
                self.blocker = next(iter(rivals()), None) if denied else None
            finally:
                if link:
                    try:
                        link.close()
                    except serial.SerialException:
                        pass
            if not self.stop.is_set():
                self.retry.wait(2)

    def _hello(self, link):
        """Opening the port restarts the board. It runs its own colour test, then says 'Ada'."""
        heard, until = b"", time.monotonic() + 6
        while time.monotonic() < until:
            if self.stop.is_set() or self.retry.is_set():
                return None
            heard += link.read(16)
            if b"Ada" in heard:
                self.state = "live"
                return True
        self.state = "quiet"
        return False

    def _pump(self, link):
        sent, since = 0, time.perf_counter()
        while not (self.stop.is_set() or self.retry.is_set()):
            begun = time.perf_counter()
            self.fresh.wait(0.5)            # repeat the last frame if nothing new arrives
            self.fresh.clear()
            if link and self.payload:
                link.write(header(self.count) + self.payload)
                link.reset_input_buffer()
            sent += 1
            now = time.perf_counter()
            if now - since >= 1:
                self.fps, sent, since = sent / (now - since), 0, now
            time.sleep(max(0.001, frame_period(self.count, self.baud) - (now - begun)))
        if link and self.payload:           # leave the strip dark, not frozen
            for _ in range(2):
                link.write(header(self.count) + bytes(3 * self.count))
                time.sleep(frame_period(self.count, self.baud) + 0.01)

    def close(self):
        self.stop.set()
        self.retry.set()
        self.fresh.set()
        self.join(3)
