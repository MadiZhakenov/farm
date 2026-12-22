"""Обёртка для farm_jobs (скрипт должен лежать в корне): output/_work/2550/fix_audio.py <аргументы>."""
import runpy
import sys
from pathlib import Path

sys.argv = ["fix_audio.py"] + sys.argv[1:]
runpy.run_path(str(Path(__file__).resolve().parent / "output/_work/2550/fix_audio.py"), run_name="__main__")
