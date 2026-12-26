"""Screen sampling through Windows GDI. Frames are shrunk straight away and never stored."""
import ctypes
import threading
import time
from ctypes import wintypes as w

import numpy as np

W, H = 160, 90
user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
for fn, res, args in (
    (user32.GetDC, w.HDC, [w.HWND]), (user32.ReleaseDC, ctypes.c_int, [w.HWND, w.HDC]),
    (gdi32.CreateCompatibleDC, w.HDC, [w.HDC]), (gdi32.DeleteDC, w.BOOL, [w.HDC]),
    (gdi32.CreateCompatibleBitmap, w.HBITMAP, [w.HDC, ctypes.c_int, ctypes.c_int]),
    (gdi32.SelectObject, w.HGDIOBJ, [w.HDC, w.HGDIOBJ]), (gdi32.DeleteObject, w.BOOL, [w.HGDIOBJ]),
    (gdi32.SetStretchBltMode, ctypes.c_int, [w.HDC, ctypes.c_int]),
    (gdi32.StretchBlt, w.BOOL, [w.HDC] + [ctypes.c_int] * 4 + [w.HDC] + [ctypes.c_int] * 4 + [w.DWORD]),
    (gdi32.GetDIBits, ctypes.c_int, [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]),
):
    fn.restype, fn.argtypes = res, args
MONITORENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
user32.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.c_void_p, MONITORENUM, w.LPARAM]


def monitors():
    found = []

    def add(_m, _dc, r, _p):
        r = r.contents
        found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUM(add), 0)
    return sorted(found, key=lambda m: (m[:2] != (0, 0), m))  # main display first


def labels():
    """Names people can match to their desk, such as 'Left of main (1920 x 1080)'."""
    found, out = monitors(), []
    for i, (x, y, mw, mh) in enumerate(found):
        main = found[0]
        if i == 0:
            side = "Main display"
        elif x + mw <= main[0]:
            side = "Left of main"
        elif x >= main[0] + main[2]:
            side = "Right of main"
        else:
            side = "Above main" if y < main[1] else "Below main"
        out.append(f"{side} ({mw} × {mh})")
    return out


class _Header(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("used", w.DWORD), ("important", w.DWORD), ("mask", w.DWORD * 3)]


def grab(monitor):
    x, y, mw, mh = monitor
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, W, H)
    old = gdi32.SelectObject(mem, bmp)
    try:
        gdi32.SetStretchBltMode(mem, 4)  # HALFTONE averages pixels
        if not gdi32.StretchBlt(mem, 0, 0, W, H, screen, x, y, mw, mh, 0x00CC0020):
            raise OSError("Windows refused the screen capture")
        gdi32.SelectObject(mem, old)
        head = _Header(size=40, width=W, height=-H, planes=1, bits=32)
        buf = np.empty((H, W, 4), np.uint8)
        gdi32.GetDIBits(mem, bmp, 0, H, buf.ctypes.data, ctypes.byref(head), 0)
        return buf[:, :, 2::-1].astype(np.float32) / 255
    finally:
        gdi32.DeleteDC(mem)
        gdi32.DeleteObject(bmp)
        user32.ReleaseDC(None, screen)


def demo_picture(t):
    """A sunset over the sea, for demo mode and screenshots."""
    y, x = np.mgrid[0:H, 0:W] / np.array([H, W])[:, None, None]
    sky = np.stack([np.interp(y, [0, .3, .52, .62], c) for c in
                    ([.13, .55, .98, 1.0], [.10, .18, .42, .72], [.38, .46, .30, .34])], -1)
    sun = np.exp(-(((x - .68 - .03 * np.sin(t * .2)) * 1.78) ** 2 + (y - .5) ** 2) * 38)[..., None]
    sky = np.clip(sky + sun * [.6, .5, .3], 0, 1)
    glint = np.exp(-((x - .68) * 6) ** 2) * (0.5 + 0.5 * np.sin(y * 160 + t * 2.4 + 5 * np.sin(x * 14)))
    sea = np.stack([.03 + .75 * glint, .20 + .32 * glint + .1 * (y - .6), .36 + .1 * glint], -1)
    return np.where((y > .6)[..., None], sea, sky).astype(np.float32)


def black_bars(img, threshold=0.03):
    """Width of matching black bars as (x, y) pixels, at most a quarter of the picture each."""
    def bar(profile):
        lit = np.flatnonzero(profile > threshold)
        if not len(lit):
            return 0
        a, b = int(lit[0]), len(profile) - 1 - int(lit[-1])
        return min(a, b) if abs(a - b) <= 2 and min(a, b) <= len(profile) // 4 else 0
    peak = img.max(2)
    return bar(np.percentile(peak, 98, axis=0)), bar(np.percentile(peak, 98, axis=1))


def average(img, rects):
    """Mean colour of each rectangle, using a summed-area table."""
    s = np.zeros((img.shape[0] + 1, img.shape[1] + 1, 3))
    s[1:, 1:] = img.cumsum(0, dtype=float).cumsum(1)
    x0, y0, x1, y1 = np.asarray(rects).T
    return (s[y1, x1] - s[y0, x1] - s[y1, x0] + s[y0, x0]) / ((x1 - x0) * (y1 - y0))[:, None]


class Screen(threading.Thread):
    """Samples the chosen monitor only while screen mode needs it."""

    def __init__(self, demo=False):
        super().__init__(daemon=True, name="capture")
        self.demo, self.monitor, self.frame, self.error = demo, 0, None, None
        self.wanted = threading.Event()

    def run(self):
        while True:
            self.wanted.wait()
            begun = time.perf_counter()
            try:
                if self.demo:
                    self.frame = demo_picture(begun)
                else:
                    all_ = monitors()
                    self.frame = grab(all_[min(self.monitor, len(all_) - 1)])
                self.error = None
            except Exception as e:  # locked desktop, display change: keep trying
                self.error = str(e) or "Screen capture is unavailable"
                time.sleep(1)
            time.sleep(max(0.004, 0.036 - (time.perf_counter() - begun)))
