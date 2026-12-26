"""Checks the USB driver of the light controller, and gets a missing one from Windows Update.

No drivers are bundled. Windows Update only offers drivers that Microsoft has checked and signed.
"""
import ctypes
import re
import subprocess
from ctypes import wintypes as w
from pathlib import Path

ID = re.compile(r"VID_([0-9A-F]{4})[&+]PID_([0-9A-F]{4})", re.I)
CH340, CP210X, FTDI = "CH340", "CP210x", "FTDI"
BOARDS = {**{("1A86", p): CH340 for p in ("7522", "7523", "5523", "55D2", "55D3", "55D4", "55D8")},
          **{("10C4", p): CP210X for p in ("EA60", "EA61", "EA63", "EA70", "EA71", "EA80")},
          **{("0403", p): FTDI for p in ("6001", "6010", "6011", "6014", "6015")}}
ARDUINO = ("2341", "2A03")
LINKS = {CH340: "https://www.wch-ic.com/downloads/CH341SER_EXE.html", FTDI: "https://ftdichip.com/drivers/vcp-drivers/",
         CP210X: "https://www.silabs.com/developer-tools/usb-to-uart-bridge-vcp-drivers", "Arduino": "https://support.arduino.cc/"}
NO_DRIVER = {1, 18, 28, 31, 37, 39, 52}                 # Device Manager codes that a new driver fixes
RESULTS = {0: "The driver is installed.", 2: "Windows Update has no driver for this controller. Use the maker's page instead.",
           3: "Windows Update could not install the driver. Check your internet connection and try again.",
           4: "The driver is installed. Restart the PC to finish.", 5: "Nothing was changed, because permission was not given."}


# ---- what Windows knows about plugged-in devices ----------------------------------------

class _Info(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("guid", ctypes.c_byte * 16), ("node", w.DWORD), ("reserved", ctypes.c_size_t)]


setup, cfg = ctypes.WinDLL("setupapi", use_last_error=True), ctypes.WinDLL("cfgmgr32")
for fn, res, args in (
    (setup.SetupDiGetClassDevsW, w.HANDLE, [w.LPVOID, w.LPCWSTR, w.HWND, w.DWORD]),
    (setup.SetupDiEnumDeviceInfo, w.BOOL, [w.HANDLE, w.DWORD, ctypes.POINTER(_Info)]),
    (setup.SetupDiGetDeviceRegistryPropertyW, w.BOOL, [w.HANDLE, ctypes.POINTER(_Info), w.DWORD, w.LPVOID, w.LPVOID, w.DWORD, w.LPVOID]),
    (setup.SetupDiDestroyDeviceInfoList, w.BOOL, [w.HANDLE]),
    (cfg.CM_Get_DevNode_Status, w.DWORD, [ctypes.POINTER(w.ULONG), ctypes.POINTER(w.ULONG), w.DWORD, w.ULONG]),
):
    fn.restype, fn.argtypes = res, args


def devices(kinds=("USB", "FTDIBUS")):
    """Every plugged-in device of these kinds: hardware ids and Device Manager's problem code (0 is healthy)."""
    found = []
    for kind in kinds:
        h = setup.SetupDiGetClassDevsW(None, kind, None, 2 | 4)          # present, any class
        if h in (None, w.HANDLE(-1).value):
            continue
        try:
            i, info, buf = 0, _Info(size=ctypes.sizeof(_Info)), ctypes.create_unicode_buffer(4096)
            while setup.SetupDiEnumDeviceInfo(h, i, ctypes.byref(info)):
                i += 1
                ids = []
                if setup.SetupDiGetDeviceRegistryPropertyW(h, ctypes.byref(info), 1, None, buf, ctypes.sizeof(buf), None):
                    ids = [x for x in buf[:].split("\0\0")[0].split("\0") if x]
                status, problem = w.ULONG(), w.ULONG()
                gone = cfg.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), info.node, 0)
                if ids and not gone:
                    found.append({"ids": ids, "problem": problem.value if status.value & 0x400 else 0})
        finally:
            setup.SetupDiDestroyDeviceInfoList(h)
    return found


def chip_of(ids):
    m = next((m for m in map(ID.search, ids) if m), None)
    if not m:
        return None
    vid, pid = m[1].upper(), m[2].upper()
    return "Arduino" if vid in ARDUINO else BOARDS.get((vid, pid))


def judge(found, ports):
    """Turn the device list into one plain answer. State: ok, none, driver, disabled, restart, fault or waiting."""
    boards = [{**d, "chip": chip_of(d["ids"])} for d in found]
    boards = [b for b in boards if b["chip"]]
    bad = next((b for b in boards if b["problem"]), None)
    good = next((p for p in ports if p["chip"]), None)
    out = lambda state, text, b=None: {"state": state, "text": text, "chip": b["chip"] if b else None,
                                       "ids": b["ids"] if b else [], "link": LINKS[b["chip"]] if b else None}
    if good:
        return out("ok", f"The driver is working. Your controller is on {good['port']}.")
    if not boards:
        return out("none", "No light controller was found. Plug in its USB cable. Some cables only charge, so try another one if nothing changes.")
    if not bad:
        return out("waiting", "The controller is plugged in and Windows is still setting it up.", boards[0])
    code, name = bad["problem"], bad["chip"]
    if code in NO_DRIVER:
        return out("driver", f"Your controller is plugged in ({name}), but its driver is missing or broken.", bad)
    if code == 22:
        return out("disabled", f"Your controller ({name}) is turned off in Device Manager. Turn it on there.", bad)
    if code in (14, 21, 38):
        return out("restart", "Restart the PC to finish setting up the controller.", bad)
    return out("fault", f"Windows reports a problem with the controller ({name}, code {code}). Unplug it and try another USB port.", bad)


def check():
    from .device import ports
    return judge(devices(), ports())


# ---- getting a driver ---------------------------------------------------------------------

class _Execute(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("mask", w.ULONG), ("hwnd", w.HWND), ("verb", w.LPCWSTR), ("file", w.LPCWSTR),
                ("params", w.LPCWSTR), ("dir", w.LPCWSTR), ("show", ctypes.c_int), ("inst", w.HINSTANCE), ("idlist", w.LPVOID),
                ("cls", w.LPCWSTR), ("key", w.HKEY), ("hotkey", w.DWORD), ("icon", w.HANDLE), ("process", w.HANDLE)]


def _run_as_admin(exe, params):
    """Run through the Windows permission prompt and wait. Returns the exit code, or 5 if the user said no."""
    shell, kernel = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32")
    shell.ShellExecuteExW.argtypes, shell.ShellExecuteExW.restype = [ctypes.POINTER(_Execute)], w.BOOL
    x = _Execute(size=ctypes.sizeof(_Execute), mask=0x40, verb="runas", file=exe, params=params, show=0)
    if not shell.ShellExecuteExW(ctypes.byref(x)) or not x.process:
        return 5 if ctypes.get_last_error() == 1223 else 3
    code = w.DWORD(3)
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.GetExitCodeProcess.argtypes, kernel.CloseHandle.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)], [w.HANDLE]
    kernel.WaitForSingleObject(x.process, 0xFFFFFFFF)
    kernel.GetExitCodeProcess(x.process, ctypes.byref(code))
    kernel.CloseHandle(x.process)
    return code.value


def install(ids):
    """Ask Windows Update for a driver for these hardware ids. Returns a key of RESULTS."""
    safe = [i for i in ids if re.fullmatch(r"[\w&\\+.\-]{4,120}", i) and ID.search(i)]
    if not safe:
        return 2
    exe = str(Path(_system_folder()) / r"WindowsPowerShell\v1.0\powershell.exe")
    script = str(Path(__file__).with_name("drivers.ps1"))
    args = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, "-Ids", "|".join(safe)]
    if ctypes.windll.shell32.IsUserAnAdmin():
        code = subprocess.run([exe, *args], creationflags=subprocess.CREATE_NO_WINDOW).returncode
    else:
        code = _run_as_admin(exe, subprocess.list2cmdline(args[:-1]) + f' "{args[-1]}"')
    return code if code in RESULTS else 3


def _system_folder():
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(buf, 260)
    return buf.value
