"""Listens to Windows: which program is in front, lock and sleep, and keyboard shortcuts.

Only the program's file name and window size are looked at. Nothing is logged or saved, except rules the user adds.
Shortcuts use RegisterHotKey, so Windows reports only the chosen combinations and no other typing is seen.
"""
import ctypes
import re
import threading
import time
import traceback
import uuid
import winreg
from ctypes import wintypes as w
from pathlib import PureWindowsPath

from . import capture

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
PLAYERS = {"vlc.exe", "mpc-hc64.exe", "mpc-hc.exe", "mpc-be64.exe", "mpc-be.exe", "mpv.exe", "mpvnet.exe", "potplayermini64.exe",
           "potplayermini.exe", "potplayer64.exe", "wmplayer.exe", "microsoft.media.player.exe", "video.ui.exe",
           "kodi.exe", "plex.exe", "stremio.exe", "netflix.exe", "kmplayer64.exe", "kmplayer.exe"}
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\xboxgames\\", "\\gog games\\",
                "\\gog galaxy\\games\\", "\\ea games\\", "\\ubisoft game launcher\\games\\")
SHELL = {"explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe",
         "textinputhost.exe"}

# ---- shortcuts as text, such as "Ctrl+Alt+F8" -------------------------------------------

MODS = {"Ctrl": 2, "Alt": 1, "Shift": 4, "Win": 8}
VK = {**{c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"},
      **{f"F{i}": 0x6F + i for i in range(1, 25) if i != 12},           # Windows keeps F12 for itself
      "Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24,
      "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D}
REPEATS = ("up", "down")                                                # holding these keeps going


def parse_keys(text):
    """(modifiers, key code), or None. Ctrl or Alt is required so normal typing can't trigger one."""
    *mods, key = str(text).split("+")
    if key not in VK or len(set(mods)) != len(mods) or any(m not in MODS for m in mods) or not {"Ctrl", "Alt"} & set(mods):
        return None
    return sum(MODS[m] for m in mods), VK[key]


# ---- deciding what a window is -----------------------------------------------------------

def classify(exe, path, full, games=(), rules=()):
    """'rule', 'video', 'game' or None. A user's own rule comes first and works in any window size."""
    exe, path = exe.lower(), path.lower()
    if any(r["exe"] == exe for r in rules):
        return "rule"
    if not full or exe in SHELL:
        return None
    if exe in BROWSERS or exe in PLAYERS:
        return "video"
    if path in games or any(f in path for f in GAME_FOLDERS):
        return "game"
    return None


def known_games():
    """Programs Windows itself has recognised as games."""
    found, root = set(), r"System\GameConfigStore\Children"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as top:
            for i in range(winreg.QueryInfoKey(top)[0]):
                try:
                    with winreg.OpenKey(top, winreg.EnumKey(top, i)) as k:
                        found.add(str(winreg.QueryValueEx(k, "MatchedExeFullPath")[0]).lower())
                except OSError:
                    pass
    except OSError:
        pass
    return found


# ---- Windows calls -----------------------------------------------------------------------

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("extra", ctypes.c_int), ("wextra", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class PowerSetting(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_byte * 16), ("size", w.DWORD), ("data", w.DWORD)]


user32, kernel32, wts = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "kernel32", "wtsapi32"))
for fn, res, args in (
    (user32.DefWindowProcW, LRESULT, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
    (user32.RegisterClassW, w.ATOM, [ctypes.POINTER(WNDCLASS)]),
    (user32.CreateWindowExW, w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4
     + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]),
    (user32.GetMessageW, ctypes.c_int, [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]),
    (user32.DispatchMessageW, LRESULT, [ctypes.POINTER(w.MSG)]),
    (user32.PostMessageW, w.BOOL, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
    (user32.SetTimer, ctypes.c_size_t, [w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID]),
    (user32.RegisterHotKey, w.BOOL, [w.HWND, ctypes.c_int, w.UINT, w.UINT]),
    (user32.UnregisterHotKey, w.BOOL, [w.HWND, ctypes.c_int]),
    (user32.RegisterPowerSettingNotification, w.HANDLE, [w.HANDLE, w.LPVOID, w.DWORD]),
    (user32.RegisterSuspendResumeNotification, w.HANDLE, [w.HANDLE, w.DWORD]),
    (user32.GetForegroundWindow, w.HWND, []), (user32.IsWindow, w.BOOL, [w.HWND]),
    (user32.IsWindowVisible, w.BOOL, [w.HWND]), (user32.IsIconic, w.BOOL, [w.HWND]), (user32.IsZoomed, w.BOOL, [w.HWND]),
    (user32.GetWindowRect, w.BOOL, [w.HWND, ctypes.POINTER(w.RECT)]),
    (user32.GetWindowLongW, w.LONG, [w.HWND, ctypes.c_int]),
    (user32.GetWindowTextW, ctypes.c_int, [w.HWND, w.LPWSTR, ctypes.c_int]),
    (user32.GetWindowThreadProcessId, w.DWORD, [w.HWND, ctypes.POINTER(w.DWORD)]),
    (user32.EnumWindows, w.BOOL, [ENUMPROC, w.LPARAM]), (user32.EnumChildWindows, w.BOOL, [w.HWND, ENUMPROC, w.LPARAM]),
    (kernel32.GetModuleHandleW, w.HMODULE, [w.LPCWSTR]), (kernel32.OpenProcess, w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]),
    (kernel32.CloseHandle, w.BOOL, [w.HANDLE]),
    (kernel32.QueryFullProcessImageNameW, w.BOOL, [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]),
    (wts.WTSRegisterSessionNotification, w.BOOL, [w.HWND, w.DWORD]),
):
    fn.restype, fn.argtypes = res, args


def _path_of(hwnd):
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)                  # may only ask for its name
    if not h:
        return ""
    try:
        size, buf = w.DWORD(1024), ctypes.create_unicode_buffer(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(h)


def _title(hwnd):
    buf = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(hwnd, buf, 200)
    return buf.value


def inspect(hwnd):
    """What a window is: program, whether it fills its monitor, and which monitor. None if it can't be read."""
    path, r = _path_of(hwnd), w.RECT()
    if not path or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    if path.lower().endswith("\\applicationframehost.exe"):             # Store apps live inside a shared frame
        inner = []

        def child(c, _):
            p = _path_of(c)
            if p and p != path:
                inner.append(p)
            return not inner
        user32.EnumChildWindows(hwnd, ENUMPROC(child), 0)
        path = inner[0] if inner else path
    exe = PureWindowsPath(path).name.lower()
    screens, cx, cy = capture.monitors(), (r.left + r.right) // 2, (r.top + r.bottom) // 2
    at = next((i for i, (x, y, mw, mh) in enumerate(screens) if x <= cx < x + mw and y <= cy < y + mh), None)
    full = False
    if at is not None and not (user32.IsZoomed(hwnd) and user32.GetWindowLongW(hwnd, -16) & 0xC00000 == 0xC00000):
        x, y, mw, mh = screens[at]
        full = r.left <= x and r.top <= y and r.right >= x + mw and r.bottom >= y + mh
    return {"hwnd": hwnd, "exe": exe, "path": path, "full": full, "monitor": at, "screens": len(screens),
            "own": exe in BROWSERS and _title(hwnd).startswith("LumaDesk")}


def open_apps():
    """File names of programs with an open window, for the 'add a program' list."""
    found = set()

    def add(hwnd, _):
        if user32.IsWindowVisible(hwnd) and _title(hwnd):
            info = inspect(hwnd)
            if info and not info["own"] and info["exe"] not in SHELL | {"applicationframehost.exe"}:
                found.add(info["exe"])
        return True
    user32.EnumWindows(ENUMPROC(add), 0)
    return sorted(found)


# ---- the listener ------------------------------------------------------------------------

DISPLAY_STATE = uuid.UUID("6fe69556-704a-47a0-8f24-c28d936fda47").bytes_le


class Desktop(threading.Thread):
    def __init__(self, engine, actions):
        super().__init__(daemon=True, name="desktop")
        self.engine, self.actions = engine, actions
        self.hwnd, self.bound, self.wanted, self.paused, self.retry_at = None, {}, None, 0.0, 0.0
        self.now, self.next, self.next_at = None, None, 0.0             # current match, and one waiting to settle
        self.games, self.games_at = set(), -999.0

    # Shortcuts ------------------------------------------------------------------

    def pause(self, on):
        """Let go of the shortcuts while the user is choosing a new one."""
        self.paused = time.monotonic() + 15 if on else 0.0
        if self.hwnd:
            user32.PostMessageW(self.hwnd, 0x0113, 1, 0)

    def _shortcuts(self):
        s, want = self.engine.s, []
        if s["keys"]["on"] and time.monotonic() >= self.paused:
            want = [(k, v) for k, v in s["keys"].items() if k != "on" and v]
            want += [("scene:" + x["id"], x["key"]) for x in s["scenes"] if x.get("key")]
        if want == self.wanted and not (self.engine.keys_failed and time.monotonic() > self.retry_at):
            return
        self.wanted, self.retry_at = want, time.monotonic() + 5       # another program may let go of a combination
        for i in self.bound:
            user32.UnregisterHotKey(self.hwnd, i)
        self.bound, failed = {}, []
        for i, (action, text) in enumerate(want, 1):
            mods, vk = parse_keys(text)
            if user32.RegisterHotKey(self.hwnd, i, mods | (0 if action in REPEATS else 0x4000), vk):
                self.bound[i] = action
            else:
                failed.append(action)
        self.engine.keys_failed = failed

    def _pressed(self, i):
        action = self.bound.get(i, "")
        if action.startswith("scene:"):
            self.engine.scene_apply(action[6:])
        elif action in self.actions:
            self.actions[action]()

    # Programs -------------------------------------------------------------------

    def _match(self, info, cfg):
        if not info or info["own"]:
            return None
        here = min(self.engine.s["screen"]["monitor"], info["screens"] - 1)
        if cfg["here"] and info["monitor"] != here:
            return None
        kind = classify(info["exe"], info["path"], info["full"], self.games, cfg["rules"])
        if not kind:
            return None
        use = next(r["look"] for r in cfg["rules"] if r["exe"] == info["exe"]) if kind == "rule" else cfg[kind]
        return {"hwnd": info["hwnd"], "exe": info["exe"], "use": use, "monitor": info["monitor"]}

    def _find(self, cfg):
        front = user32.GetForegroundWindow()
        info = inspect(front) if front else None
        hit = self._match(info, cfg)
        if hit or not self.now:
            return hit
        # Clicking on another monitor, or on LumaDesk itself, doesn't end a film that is still showing.
        if info and not info["own"] and info["monitor"] == self.now["monitor"]:
            return None
        old = self.now["hwnd"]
        return self._match(inspect(old), cfg) if user32.IsWindowVisible(old) and not user32.IsIconic(old) else None

    def _programs(self):
        cfg, now = self.engine.s["auto"], time.monotonic()
        if now - self.games_at > 60:
            self.games, self.games_at = known_games(), now
        skipped = self.engine.skipped
        if skipped and not (user32.IsWindow(skipped) and (user32.IsIconic(skipped) or self._match(inspect(skipped), cfg))):
            self.engine.skipped = None
        hit = self._find(cfg) if cfg["apps"] else None
        same = (hit and hit["hwnd"]) == (self.now and self.now["hwnd"])
        if not same:                                                    # wait a moment, so quick switches don't flicker
            if (hit and hit["hwnd"]) != (self.next and self.next["hwnd"]) or not self.next_at:
                self.next, self.next_at = hit, now
            if cfg["apps"] and now - self.next_at < (1 if hit else 2):
                return
        self.now, self.next, self.next_at = hit, None, 0.0
        self.engine.auto_app(hit)

    # Windows messages -----------------------------------------------------------

    def _message(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x0113:                                           # timer
                self._shortcuts()
                self._programs()
                return 0
            if msg == 0x0312:                                           # shortcut
                self._pressed(wp)
                return 0
            if msg == 0x02B1 and wp in (7, 8):                          # locked, unlocked
                self.engine.set_away("locked", wp == 7)
            elif msg == 0x0218:                                         # power
                if wp == 4:                                             # going to sleep: send dark frames first
                    if self.engine.set_away("asleep", True):
                        time.sleep(0.9)
                elif wp in (7, 18):
                    self.engine.set_away("asleep", False)
                elif wp == 0x8013 and lp:
                    p = ctypes.cast(lp, ctypes.POINTER(PowerSetting)).contents
                    if bytes(p.guid) == DISPLAY_STATE:
                        self.engine.set_away("screens off", p.data == 0)
                return 1
        except Exception:
            traceback.print_exc()
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def run(self):
        inst, name = kernel32.GetModuleHandleW(None), "LumaDeskListener"
        self._proc = WNDPROC(self._message)                             # keep a reference, Windows calls it later
        user32.RegisterClassW(ctypes.byref(WNDCLASS(proc=self._proc, instance=inst, name=name)))
        hwnd = user32.CreateWindowExW(0, name, name, 0, 0, 0, 0, 0, None, None, inst, None)
        if not hwnd:
            print("Automatic switching and shortcuts are unavailable:", ctypes.WinError(ctypes.get_last_error()))
            return
        self.hwnd = hwnd
        wts.WTSRegisterSessionNotification(hwnd, 0)
        user32.RegisterSuspendResumeNotification(hwnd, 0)
        user32.RegisterPowerSettingNotification(hwnd, ctypes.create_string_buffer(DISPLAY_STATE, 16), 0)
        user32.SetTimer(hwnd, 1, 500, None)
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(msg))


def valid_exe(name):
    return isinstance(name, str) and re.fullmatch(r"[^\\/:*?\"<>|]{1,80}\.exe", name.lower()) is not None
