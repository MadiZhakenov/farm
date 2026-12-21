"""ESSENHERB 1764 · «Tips I wish I knew sooner» — карусель 7 слайдов 3:4 (1080×1440), реф @camizawina/photo/7331259325622553874.

Сборка на видеокарте (core/carousel_gpu.py), шрифт/обводка — как 1741. Тексты — ТЗ дословно, переносы по смыслу.
Порядок слайдов фиксированный. Уникализация не включена (по умолчанию её нет, юзер 24.11) — разнообразие бесплатное:
хук (3 варианта) × кадр s1 (2) + кадрирование/место текста.
s7: строка «i grabbed the Hydra Routine bundle on TikTok Shop, search ESSENHERB» убрана (правка клиента 23.11 —
никаких отсылок к TikTok Shop у ESSENHERB).

  python build_essenherb_1764.py --test 3
  python build_essenherb_1764.py --batch 200 --seed 17640
"""
from __future__ import annotations

import argparse
import hashlib
import random
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "essenherb_1764" / "photo_pool"
WORK = ROOT / "output" / "_work" / "essenherb_1764"
IDENT = "1764"
W, H = 1080, 1440
SLOTS = ("s1", "s2", "s3", "s4", "s5", "s6", "s7")

HOOKS = [["i'm 65 and this is the skin advice", "i'd give my 20 y/o self 🥹"],
         ["i'm 65, and these 6 habits", "are why my skin looks like this"],
         ["I'm 65. Here's what I wish", "someone had told me about", "skincare when I was 20."]]
TEXT = {
    "s2": ["SPF. every. single. day.", "", "rain, snow, cloudy, doesn't matter.", "if i could only give you",
           "ONE tip, it's this one"],
    "s3": ["never sleep in makeup 🙅‍♀️", "", "even when you're tired.", "especially when you're tired."],
    "s4": ["don't dry your face completely", "", "pat it, leave it a little damp,", "then moisturize.",
           "even if you have oily skin"],
    "s5": ["4. don't forget", "your neck and hands", "", "they tell your age first.", "give them the same love",
           "as your face 🤍"],
    "s6": ["5. thin, watery layers", "> one heavy cream", "", "my granddaughter showed me the", "essence step and honestly",
           "i wish i had known it at 30"],
    "s7": ["6. the one i use is the", "bubble essence from ESSENHERB 🫧"],
}
# low — под лицом (низ блока у 78 % высоты), top — сверху (предметы / крупное лицо: текст на волосах, не на лице)
POS = {"s1": "low", "s2": "top", "s3": "low", "s4": "top", "s5": "low", "s6": "top", "s7": "top"}
PX = 46
CROP_Y = {"s1": 0.35, "s3": 0.35, "s4": 0.4, "s5": 0.4}


def pool(slot: str) -> list[Path]:
    return sorted(p for p in (D / slot).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


_PLANS: dict = {}


def plans(total: int, seed: int) -> list[list[tuple[str, list[str], Path]]]:
    """Юзер 26.11: только комбинации кадров (без зума/цвета — уникализирует сам). Все сочетания
    хук × s1 × s2 × … × s7 без повторов; берём total штук так, чтобы каждый кадр/хук встречался поровну."""
    key = (total, seed)
    if key not in _PLANS:
        import itertools
        pools = [pool(s) for s in SLOTS]
        combos = list(itertools.product(range(len(HOOKS)), *[range(len(p)) for p in pools]))
        rng = random.Random(seed)
        rng.shuffle(combos)
        use = [dict() for _ in range(len(SLOTS) + 1)]
        picked = []
        while len(picked) < total:                       # жадно: следующее сочетание — с самыми редкими кадрами
            best = min(combos[:400], key=lambda c: sum(use[i].get(v, 0) for i, v in enumerate(c)))
            combos.remove(best)
            picked.append(best)
            for i, v in enumerate(best):
                use[i][v] = use[i].get(v, 0) + 1
        _PLANS[key] = [[("s1", HOOKS[c[0]], pools[0][c[1]])] + [(s, TEXT[s], pools[k][c[k + 1]])
                                                               for k, s in enumerate(SLOTS) if k > 0]
                       for c in picked]
    return _PLANS[key]


def plan(n: int, seed: int, total: int = 500) -> list[tuple[str, list[str], Path]]:
    return plans(total, seed)[n - 1]


class Builder:
    def __init__(self):
        import build_essenherb as E
        from core.carousel_gpu import Slides
        from core.text_shadow import add_shadow
        self.E = E
        self.S = Slides(W, H, text_layer=E.text_layer, add_shadow=add_shadow)

    def preload(self):
        self.S.preload([p for s in SLOTS for p in pool(s)])

    def slide(self, n: int, seed: int, k: int, slot: str, lines: list[str], path: Path, nudge: int = 0):
        rng = random.Random(f"{seed}-{n}-{k}" + (f"-d{nudge}" if nudge else ""))
        t = self.S.photo(path, cy=CROP_Y.get(slot, 0.5), uniq=None, rng=rng, zoom=(1.0, 1.0))   # без зума
        px = 42 if slot == "s5" else PX                       # s5: шея — главный объект, текст ниже и мельче
        adv = round(px * 1.18)
        low_end = 1120 if slot == "s5" else 1080
        top = low_end - len(lines) * adv if POS[slot] == "low" else 118
        self.S.text(t, lines, px, W // 2, top, shift=0, rng=random.Random(f"{seed}-{n}-{k}-t"))
        return t

    def render(self, n: int, seed: int, out: Path, total: int = 500):
        out.mkdir(parents=True, exist_ok=True)
        for k, (slot, lines, path) in enumerate(plan(n, seed, total), 1):
            t = self.slide(n, seed, k, slot, lines, path)
            self.S.save(t, out / f"sort_{k}_{n}_{IDENT}.jpg", quality=94, grain=0.0,
                        seed=zlib.crc32(f"{seed}-{n}-{k}".encode()))


def out_dir(total: int) -> Path:
    return ROOT / "output" / f"essenherb_{IDENT}_{total}"


def batch(total: int, seed: int) -> int:
    from core.farm_node import Progress
    prog = Progress("build_essenherb_1764.py")
    B = Builder()
    B.preload()
    for n in range(1, total + 1):
        B.render(n, seed, out_dir(total), total)
        if n % 10 == 0:
            prog("ESSENHERB 1764: карусели на видеокарте", n, total)
    prog.close()
    from strip_jpeg_meta import strip
    seen, dup = {}, 0
    for f in sorted(out_dir(total).glob("*.jpg")):
        h = hashlib.md5(strip(f.read_bytes())).hexdigest()
        dup += h in seen
        seen[h] = f
    print(f"{out_dir(total)}: файлов {len(seen) + dup}, дублей {dup}")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--seed", type=int, default=17640)
    a = ap.parse_args()
    if empty := [s for s in SLOTS if not pool(s)]:
        raise SystemExit(f"нет кадров: {empty}")
    if a.batch:
        return batch(a.batch, a.seed)
    from PIL import Image
    n_test = a.test or 3
    out = WORK / "test"
    B = Builder()
    B.preload()
    for n in range(1, n_test + 1):
        B.render(n, a.seed, out, 500)
    S = Image.new("RGB", (270 * 7, 360 * n_test), "white")
    for r in range(n_test):
        for k in range(7):
            S.paste(Image.open(out / f"sort_{k + 1}_{r + 1}_{IDENT}.jpg").convert("RGB").resize((270, 360)), (270 * k, 360 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(f"тест {n_test} → {out}; лист {WORK / '_test.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
