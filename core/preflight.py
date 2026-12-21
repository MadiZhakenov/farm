"""Проверка правил ДО запуска партии и на готовых файлах — «чтобы за раз делалось всё идеально» (юзер 24.11).
Все правила, на которых уже были переделки, проверяются автоматически; партия не стартует, пока список проблем не пуст.

  from core.preflight import check_plans, check_folder, check_files
  probs = check_plans(plans, zoom_key="z") + check_folder("1693_vibecity_VRAUUU_TT_200", code="VRAUUU")
  probs += check_files(tests, dur=(11.9, 12.1))
  if probs: raise SystemExit("\\n".join(probs))

Правила (откуда):
  - зум куска видео ≤ 1,35 (1,4 — общий план), карусели ≤ 1,6 — 1761, 23.11 «1.75 слишком сильный»;
  - промокод в имени папки <ID>_<продукт>_<КОД>_<TT|YT>_<N> — 23.11 «промо в названии нету»; 24.11 1693 (VRAUUU);
  - метаданные удалены (нет encoder/Lavf/дат/названий) — 02.11 «МЕТАДАННЫЕ БУДЕМ УДАЛЯТЬ ВСЕГДА»;
  - 1080×1920, 30 к/с, звук 44,1/48 кГц (не 96 кГц), громкость −17…−12 LUFS, длительность по ТЗ.
"""
from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ZMAX_VIDEO, ZMAX_WIDE, ZMAX_CAROUSEL = 1.35, 1.4, 1.6


def check_plans(plans, zoom_key: str = "z", wide_key: str | None = "wide", carousel: bool = False) -> list[str]:
    """plans: список планов (dict) или dict имя→план; зум ищется рекурсивно по ключу zoom_key во всех кусках."""
    out = []
    items = plans.items() if isinstance(plans, dict) else enumerate(plans)

    def walk(o, path, name):
        if isinstance(o, dict):
            z = o.get(zoom_key)
            if isinstance(z, (int, float)):
                lim = ZMAX_CAROUSEL if carousel else (ZMAX_WIDE if wide_key and o.get(wide_key) else ZMAX_VIDEO)
                if z > lim + 1e-6:
                    out.append(f"{name}: зум {z:.3f} > {lim} ({path})")
            for k, v in o.items():
                walk(v, f"{path}.{k}", name)
        elif isinstance(o, (list, tuple)):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]", name)
    for name, pl in items:
        walk(pl, "", name)
    return out


def check_folder(name: str, code: str | None) -> list[str]:
    out = []
    if not re.match(r"^\d{4}_[A-Za-z0-9_]+_(TT|YT|INSTA)_\d+$", name):
        out.append(f"папка {name}: не по шаблону <ID>_<продукт>[_<КОД>]_<TT|YT>_<N>")
    if code and f"_{code}_" not in name:
        out.append(f"папка {name}: нет промокода {code} в имени")
    return out


def _probe(f: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(f)],
                       capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


def _lufs(f: Path) -> float | None:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?\d+\.\d) LUFS", r.stderr)
    return float(m[-1]) if m else None


def check_files(files, dur: tuple[float, float] | None = None, size=(1080, 1920), fps: float = 30.0,
                lufs: tuple[float, float] = (-17.0, -12.0), loud_sample: int = 6, threads: int = 8) -> list[str]:
    """Готовые ролики: размер, частота, длительность, звук 44,1/48 кГц, метаданные, громкость (выборочно)."""
    files = [Path(f) for f in files]
    out: list[str] = []

    def one(f: Path) -> list[str]:
        p, bad = _probe(f), []
        v = [s for s in p.get("streams", []) if s.get("codec_type") == "video"]
        a = [s for s in p.get("streams", []) if s.get("codec_type") == "audio"]
        if not v:
            return [f"{f.name}: нет видео"]
        v = v[0]
        if (v.get("width"), v.get("height")) != tuple(size):
            bad.append(f"{f.name}: размер {v.get('width')}×{v.get('height')}")
        num, den = (v.get("r_frame_rate") or "0/1").split("/")
        if abs(float(num) / float(den or 1) - fps) > 0.01:
            bad.append(f"{f.name}: {v.get('r_frame_rate')} к/с")
        d = float(p.get("format", {}).get("duration", 0))
        if dur and not dur[0] <= d <= dur[1]:
            bad.append(f"{f.name}: длительность {d:.2f} с")
        if not a:
            bad.append(f"{f.name}: нет звука")
        elif a[0].get("sample_rate") not in ("44100", "48000"):
            bad.append(f"{f.name}: звук {a[0].get('sample_rate')} Гц")
        tags = {k.lower(): v for k, v in (p.get("format", {}).get("tags") or {}).items()}
        for k in ("encoder", "creation_time", "title", "comment", "artist", "date"):
            if k in tags:
                bad.append(f"{f.name}: метаданные {k}={tags[k]}")
        for s in p.get("streams", []):
            t = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
            if "encoder" in t or "creation_time" in t:
                bad.append(f"{f.name}: метаданные потока {t}")
        return bad
    with ThreadPoolExecutor(threads) as ex:
        for b in ex.map(one, files):
            out += b
    step = max(1, len(files) // max(1, loud_sample))
    pick = files[::step][:loud_sample]
    with ThreadPoolExecutor(threads) as ex:                     # громкость — параллельно (все файлы = минуты, не десятки)
        for f, lv in zip(pick, ex.map(_lufs, pick)):
            if lv is None or not lufs[0] <= lv <= lufs[1]:
                out.append(f"{f.name}: громкость {lv} LUFS (нужно {lufs[0]}…{lufs[1]})")
    return out
