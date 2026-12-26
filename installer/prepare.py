"""Makes the icon and collects the licences of the bundled libraries. Called by build.ps1."""
import sys
from importlib import metadata
from pathlib import Path

root = Path(__file__).parents[1]
sys.path.insert(0, str(root))
from lumadesk.app import tray_icon

out = root / "build"
out.mkdir(exist_ok=True)
tray_icon(256).save(out / "LumaDesk.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

BUNDLED = ("numpy", "pyserial", "pillow", "pystray", "soundcard", "cffi", "pycparser", "six", "pyinstaller")
PYSERIAL = """Copyright (c) 2001-2020 Chris Liechti <cliechti@gmx.net>
All Rights Reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

  * Redistributions of source code must retain the above copyright
    notice, this list of conditions and the following disclaimer.

  * Redistributions in binary form must reproduce the above
    copyright notice, this list of conditions and the following
    disclaimer in the documentation and/or other materials provided
    with the distribution.

  * Neither the name of the copyright holder nor the names of its
    contributors may be used to endorse or promote products derived
    from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""                                                  # its package leaves the text out
text = ["LumaDesk is under the MIT licence (LICENSE.txt). It includes the software below, under its own licences.",
        "pystray is under the LGPL. To use a changed version, rebuild LumaDesk from its source:",
        "https://github.com/Vinay25sep/LumaDesk (installer/build.ps1)."]
missing = []
for name in BUNDLED:
    dist = metadata.distribution(name)
    m = dist.metadata
    text.append(f"\n{'=' * 78}\n{m['Name']} {dist.version}\n{m.get('Home-page') or m.get('Project-URL') or ''}\n"
                f"Licence: {m.get('License-Expression') or (m.get('License') or 'see below').splitlines()[0]}\n")
    found = [f for f in dist.files or () if any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE")) and f.suffix != ".py"]
    if name == "pyserial" and not found:
        text.append(PYSERIAL)
    elif not found:
        missing.append(name)
    for f in found:
        text.append(f"--- {f}\n" + Path(dist.locate_file(f)).read_text("utf-8", "replace"))
python = Path(sys.base_prefix) / "LICENSE.txt"
text.append(f"\n{'=' * 78}\nPython {sys.version.split()[0]}\nhttps://www.python.org\n" + python.read_text("utf-8", "replace"))
(out / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(text), "utf-8")
if missing:
    sys.exit("No licence text found for: " + ", ".join(missing))
