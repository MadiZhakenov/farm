"""ESSENHERB 1808 · «Glow inside & out» (обмен в Корее) — карусель 9 слайдов 3:4, реф @britsguthealth/photo/7584121169243163918.

Тексты — ТЗ дословно (с опечатками клиента: «kiddding», «DELICIOUSSS», без закрывающей кавычки в s4), хуки ×4.
CTA нет. Только комбинации кадров (без зума/цвета) → pub_booster.py → NAS одной папкой. Сборка — как 1812.

  python build_essenherb_1808.py --test 2
  python build_essenherb_1808.py --batch 500
"""
from __future__ import annotations

import argparse
import hashlib
import random
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "essenherb_1808" / "photo_pool"
WORK = ROOT / "output" / "_work" / "essenherb_1808"
IDENT = "1808"
W, H = 1080, 1440
SLOTS = ("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9")

HOOKS = [["i did an exchange in korea and", "realized we've been doing", "skincare backwards 🫠"],
         ["my korean roommate watched me", "wash my face once and said", "\"why are you doing THAT", "to your skin???\" 💀"],
         ["4 months in seoul and my korean", "friends asked me one question", "about my skin routine", "that changed everything…."],
         ["i got skin culture shock in seoul 😭", "(here's what i changed in 4 months)"]]
TEXT = {
    "s2": ["credentials 💅", "", "me on arrival → me 4 months later"],
    "s3": ["they drink barley tea like water", "", "boricha is literally on every table,", "hot or iced",
           "i swapped my daily soda for it", "and honestly didn't miss it haha"],
    "s4": ["fermented stuff with EVERY meal", "no kiddding", "", "kimchi, doenjang soup,", "ALL OF IT DELICIOUSSS",
           "as my host mom once said", "\"good skin starts in the kitchen 🫦"],
    "s5": ["seaweed soup (miyeokguk)", "", "it's a breakfast staple", "AND a birthday tradition",
           "light, warm, so simple,", "i make it at home now 😳"],
    "s6": ["they don't scrub they L A Y E R 💅"],
    "s7": ["SPF every single day", "", "it's the one thing every Korean girl", "i met never skipped"],
    "s8": ["the hydrating essence step, always", "", "a thin, watery layer right after cleansing",
           "the one i kept using after i came back", "is essenherb bubble essence 🫧"],
    "s9": ["korean glow: inside & out ✨", "what's the first thing you'd try?"],
}
# s6: лицо по центру — заголовок сверху над лицом, остальное снизу под подбородком, мельче
BOTTOM = {"s6": ["thin watery layers, pat it in,", "skin still a lil damp", "it's the opposite of how",
                 "i was treating my face", "(harsh scrubs, hot water,", "everything at once) 😭😭"]}
POS = {"s1": "low", "s2": "low", "s3": "top", "s4": "top", "s5": "top", "s6": "top", "s7": "top", "s8": "top", "s9": "top"}
PX = 44
CROP_Y = {"s1": 0.4, "s2": 0.4, "s6": 0.4}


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
        while len(picked) < total and combos:                       # жадно: следующее сочетание — с самыми редкими кадрами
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
        px = PX                       # s5: шея — главный объект, текст ниже и мельче
        adv = round(px * 1.18)
        low_end = 1110
        top = low_end - len(lines) * adv if POS[slot] == "low" else 118
        self.S.text(t, lines, px, W // 2, top, shift=0, rng=random.Random(f"{seed}-{n}-{k}-t"))
        if slot in BOTTOM:
            b, bpx = BOTTOM[slot], 36
            self.S.text(t, b, bpx, W // 2, 1110 - len(b) * round(bpx * 1.18), shift=0,
                        rng=random.Random(f"{seed}-{n}-{k}-b"))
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
    prog = Progress("build_essenherb_1808.py")
    B = Builder()
    B.preload()
    for n in range(1, total + 1):
        B.render(n, seed, out_dir(total), total)
        if n % 10 == 0:
            prog("ESSENHERB 1808: карусели на видеокарте", n, total)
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
    ap.add_argument("--seed", type=int, default=18080)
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
    S = Image.new("RGB", (270 * len(SLOTS), 360 * n_test), "white")
    for r in range(n_test):
        for k in range(len(SLOTS)):
            S.paste(Image.open(out / f"sort_{k + 1}_{r + 1}_{IDENT}.jpg").convert("RGB").resize((270, 360)), (270 * k, 360 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(f"тест {n_test} → {out}; лист {WORK / '_test.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
