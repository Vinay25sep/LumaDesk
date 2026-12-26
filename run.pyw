import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
if sys.stdout is None:  # pythonw has no console; keep a small log instead
    folder = Path(os.environ["LOCALAPPDATA"]) / "LumaDesk"
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "log.txt"
    keep = "a" if log.exists() and log.stat().st_size < 500_000 else "w"
    sys.stdout = sys.stderr = open(log, keep, encoding="utf-8", buffering=1)
try:
    from lumadesk.app import main
    main()
except Exception:
    traceback.print_exc()
    raise
