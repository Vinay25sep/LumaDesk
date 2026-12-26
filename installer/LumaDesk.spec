# PyInstaller recipe: one folder with LumaDesk.exe and everything it needs, so users don't need Python.
import re
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                 VarStruct, VSVersionInfo)

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "([\d.]+)"', (root / "lumadesk/__init__.py").read_text("utf-8"))[1]
nums = tuple(map(int, version.split("."))) + (0,)
about = {"CompanyName": "Vinay25sep", "FileDescription": "LumaDesk", "FileVersion": version, "InternalName": "LumaDesk",
         "LegalCopyright": "Copyright (c) 2026 Vinay25sep. MIT License.", "OriginalFilename": "LumaDesk.exe",
         "ProductName": "LumaDesk", "ProductVersion": version}
info = VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[
    StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in about.items()])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])])

a = Analysis([str(root / "run.pyw")], pathex=[str(root)],
             datas=[(str(root / "lumadesk/web"), "lumadesk/web"), (str(root / "lumadesk/drivers.ps1"), "lumadesk"),
                    *collect_data_files("soundcard")],
             hiddenimports=["pystray._win32"],
             excludes=["tkinter", "unittest", "pydoc", "test", "setuptools", "pip"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="LumaDesk", console=False, upx=False,
          icon=str(root / "build/LumaDesk.ico"), version=info)
COLLECT(exe, a.binaries, a.datas, name="LumaDesk", upx=False)
