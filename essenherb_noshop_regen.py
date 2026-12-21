"""Обёртка для ноутбука (farm_jobs берёт скрипты только из корня): output/_work/essenherb_noshop/regen.py.
regen импортируется как модуль — чтобы процессы пула (spawn) находили его функции и не запускали main заново."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "output" / "_work" / "essenherb_noshop"))
import regen  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(regen.main())
