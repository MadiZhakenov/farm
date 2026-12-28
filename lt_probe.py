import importlib, sys, os, platform
from pathlib import Path
out = []
for m in ("numpy", "scipy", "soundfile", "PIL", "cv2", "torch"):
    try:
        mod = importlib.import_module(m); out.append(f"{m} {getattr(mod, '__version__', '?')}")
    except Exception as e:
        out.append(f"{m} НЕТ {e}")
out.append(f"{sys.executable} {platform.node()} {os.cpu_count()}")
Path(__file__).resolve().parent.joinpath("output/_work/lt_probe.txt").write_text("\n".join(out), encoding="utf-8")
