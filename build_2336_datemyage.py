#!/usr/bin/env python3
"""POST-2336 DateMyAge — повтор ТЗ 2172 («500 каруселей с разными визуалами, сейчас много банов за неориг; текста для
уника тоже можно видоизменять»). Юзер 14.12: «дублируем тз… можно просто новые 500 комбинации дать и всё».

Сборщик 2172 как есть (24 кадра Flow = 4 сцены × 6 слайдов, тексты A/B/C, шрифт, зеркало, кроп ≤ 1,15, цвет, сдвиг
текста, экран сайта на ноутбуке), но:
  - 500 НОВЫХ сочетаний сцен: ни одно не совпадает с 500 сданными в 2172 (4^6 = 4096 сочетаний, минус 500);
  - свой сид → другие версии текста, шрифты, кропы, цвет у каждой карусели;
  - потом pub_booster.py → output/2336_datemyage_carousel_500 (одна папка, карусели на NAS не делим).

  python build_2336_datemyage.py --carousels 500
"""
from __future__ import annotations

import argparse
import itertools
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2172_datemyage as M  # noqa: E402

M.ID = "2336"                     # имена файлов sort_{слайд}_{карусель}_2336.jpg (исходники — downloads/2172)
SEED = 23360


def combos_new(total: int, seed: int) -> list[list[Path]]:
    """Как M.combos (поровну по сценам), но без сочетаний, уже сданных в 2172 (M.combos(500, 21720))."""
    pools = [M.pool(k) for k in range(1, 7)]
    used = {tuple(map(str, c)) for c in M.combos(500, 21720)}
    allc = [c for c in itertools.product(*[range(len(p)) for p in pools])
            if tuple(str(pools[i][v]) for i, v in enumerate(c)) not in used]
    rng = random.Random(seed)
    rng.shuffle(allc)
    use = [dict() for _ in pools]
    out = []
    while len(out) < total:
        best = min(allc[:400] or allc, key=lambda c: sum(use[i].get(v, 0) for i, v in enumerate(c)))
        allc.remove(best)
        out.append(best)
        for i, v in enumerate(best):
            use[i][v] = use[i].get(v, 0) + 1
    return [[pools[i][v] for i, v in enumerate(c)] for c in out]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--carousels", type=int, default=500)
    a = ap.parse_args()
    print("кадров по слайдам:", [len(M.pool(k)) for k in range(1, 7)], flush=True)
    raw = ROOT / "output" / "_work" / "2336" / f"raw_{a.carousels}"
    raw.mkdir(parents=True, exist_ok=True)
    sites = sorted(p for p in M.SITE.glob("*") if p.suffix.lower() in M.IMG)
    cs = combos_new(a.carousels, SEED)
    old = {tuple(map(str, c)) for c in M.combos(500, 21720)}
    assert not old & {tuple(map(str, c)) for c in cs}, "совпало сочетание с 2172"
    assert len({tuple(map(str, c)) for c in cs}) == len(cs), "повтор сочетания внутри партии"
    args = [(n, cs[n - 1], sites[n % len(sites)] if sites else None, raw, SEED) for n in range(1, a.carousels + 1)]
    with ProcessPoolExecutor(14) as ex:
        list(ex.map(M.one, args))
    print("карусели:", raw, len(list(raw.glob("*.jpg"))), flush=True)
    dest = ROOT / "output" / f"2336_datemyage_carousel_{a.carousels}"
    subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
    print("PUB:", dest, len(list(dest.glob("*.jpg"))), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
