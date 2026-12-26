"""Обёртка для ноутбука (farm_jobs берёт скрипты только из корня): output/_work/2607/fix_music.py."""
import runpy
import sys
from pathlib import Path

sys.argv = [str(Path(__file__).resolve().parent / "output/_work/2607/fix_music.py")] + sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
