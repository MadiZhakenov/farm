"""POST-2517 — плашка ONESTATE13 на готовые ролики: обёртка в корне (farm_jobs запускает на ноутбуке только скрипты из корня).
Код — output/_work/2517/plate.py."""
import runpy
import sys
from pathlib import Path

sys.argv[0] = str(Path(__file__).resolve().parent / "output/_work/2517/plate.py")
runpy.run_path(sys.argv[0], run_name="__main__")
