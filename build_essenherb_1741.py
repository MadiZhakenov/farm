"""ESSENHERB 1741 · Before & After — карусель 7 слайдов 3:4 (1080×1440), реф @emma_teatips/photo/7574828345460919607.

Сборка на ВИДЕОКАРТЕ (core/carousel_gpu.py, юзер 22.11 «используй всю мощность»): фото, уником, зерно, JPEG — torch.
Тексты — ТЗ дословно (с опечатками клиента: «hydro budle», «more that», «abt»), переносы — по смыслу.
  1 — хук (4 варианта)  ·  2 — «после», текст в паре с хуком (1→1, 2→2, 3–4 → «to this..»), не миксуем
  3–5 — в любом порядке: наволочка (s3a) ИЛИ массаж у зеркала (s3b) · вода (s4) · тонкий слой (s5)
  6 — пена на ладони + флакон 97ml (s6)  ·  (7 — скрин TikTok Shop — убран 23.11 по правке клиента)
Кадры: downloads/essenherb_1741/photo_pool/<s1|s2|s3a|s3b|s4|s5|s6|s7>/*.jpg|png.
Если у кадров s1/s2/s3b есть префикс героини «g1_…», «g2_…» — слайды одной карусели берутся с одной героиней.
200 каруселей = 48 сочетаний (хук × вариант слайда 3 × порядок 3–5) по кругу + разные кадры/кадрирование.

  python build_essenherb_1741.py --test 4                    # лист output/_work/essenherb_1741/_test.jpg
  python build_essenherb_1741.py --batch 200 --seed 17410    # ноутбук: farm_jobs … --reverse
  python build_essenherb_1741.py --verify 200                # счёт, дубли md5, битые
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import zlib
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "essenherb_1741" / "photo_pool"
WORK = ROOT / "output" / "_work" / "essenherb_1741"
IDENT = "1741"
W, H = 1080, 1440
LEVELS = ("orig", "uniq_min", "uniq_max")

HOOKS = {
    1: ["my skin before i fixed", "my prep routine…"],
    2: ["my makeup used to look SO bad", "because of my skin prep…"],
    3: ["your makeup routine starts", "BEFORE foundation btw", "", "trust me i went from this…"],
    4: ["my pre-makeup routine", "took my skin from this…"],
}
AFTER = {1: ["and this is me now 💅"], 2: ["this is me now and i only", "added a few extra steps"],
         3: ["to this.."], 4: ["to this.."]}
TEXT = {
    "s3a": ["swap your pillowcase", "", "i do it every 2-3 days now.", "sounds extra but my skin", "is so much calmer"],
    "s3b": ["2 min face massage", "", "upward strokes, light pressure.", "my face looks way less puffy",
            "in the morning"],
    "s4": ["water > another serum", "", "drinking water has improved", "my skin more that any", "product has tbh 😳"],
    "s5": ["layer thin, not thick", "", "skincare in thin watery layers", "sits so much better under makeup",
           "than one heavy cream.", "korean girls were right abt this 🥲"],
    "s6": ["add a hydrating essence", "before moisturizer", "", "I've been using ESSENHERB",
           "Quick and Deep Bubble Essence", "lately"],
    "s7": ["found the whole hydro budle", "on tiktok shop, just search", "essenherb hydra routine 🫧"],
}
# где текст: low — под лицом (как в рефе, низ блока ~1040), top — сверху (как в рефе на предметных слайдах)
POS = {"s1": "low", "s2": "low", "s3a": "top", "s3b": "low", "s4": "low", "s5": "top", "s6": "top", "s7": "top"}
PX = 48                                                  # строки ≤ 712 px (рамка 184–896) без уменьшения блока
PX_SLOT = {"s5": 46}                                     # самая длинная строка «korean girls were right abt this 🥲»
CROP_Y = {"s1": 0.35, "s2": 0.35, "s3b": 0.35}          # лица — кадрирование чуть выше центра


def pool(slot: str) -> list[Path]:
    return sorted(p for p in (D / slot).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


def girl(p: Path) -> str | None:
    return p.name.split("_")[0] if p.name[:1] == "g" and "_" in p.name else None


COMBOS = [(h, v, o) for h in (1, 2, 3, 4) for v in ("s3a", "s3b") for o in itertools.permutations((0, 1, 2))]


def plan(n: int, seed: int) -> list[tuple[str, list[str], Path]]:
    """Карусель n: [(слот, строки, кадр)] × 7. Сочетания идут по кругу (перемешаны по seed), кадры — rng карусели."""
    order = COMBOS[:]
    random.Random(seed).shuffle(order)
    hook, v3, perm = order[(n - 1) % len(order)]
    rng = random.Random(seed * 100003 + n)
    s1 = rng.choice(pool("s1"))
    g = girl(s1)
    same = lambda slot: [p for p in pool(slot) if girl(p) == g] or pool(slot)   # noqa: E731
    mid = [(v3, TEXT[v3], rng.choice(same(v3))), ("s4", TEXT["s4"], rng.choice(pool("s4"))),
           ("s5", TEXT["s5"], rng.choice(pool("s5")))]
    return ([("s1", HOOKS[hook], s1), ("s2", AFTER[hook], rng.choice(same("s2")))] + [mid[i] for i in perm]
            + [("s6", TEXT["s6"], rng.choice(pool("s6")))])      # 23.11 клиент: слайда 7 (скрин TikTok Shop) больше нет


class Builder:
    def __init__(self):
        import build_essenherb as E                       # шрифт/обводка/эмодзи — те же, что у 1577/1740
        from core.carousel_gpu import Slides
        from core.text_shadow import add_shadow
        self.E = E
        self.S = Slides(W, H, text_layer=E.text_layer, add_shadow=add_shadow)

    def preload(self):
        self.S.preload([p for s in POS for p in pool(s)])

    def slide(self, n: int, seed: int, k: int, slot: str, lines: list[str], path: Path, lv: str, nudge: int = 0):
        rng = random.Random(f"{seed}-{n}-{k}" + (f"-d{nudge}" if nudge else ""))             # кадрирование и место текста — общие для 3 версий
        p = None if lv == "orig" else self.E.UNIQ_LEVELS[lv.split("_")[1]]
        u = None if p is None else dict(p, rng=random.Random(f"{seed}-{n}-{k}-{lv}"))
        if u is not None and slot == "s7":
            u["rot"] = 0.0                                 # скрин магазина — без наклона
        t = self.S.photo(path, cy=CROP_Y.get(slot, 0.5), uniq=u, rng=rng,
                         zoom=(1.0, 1.015) if slot == "s7" else (1.0, 1.04))
        px = PX_SLOT.get(slot, PX)
        adv = round(px * 1.18)
        if POS[slot] == "low":
            top = rng.randint(1015, 1050) - len(lines) * adv
        else:
            top = rng.randint(108, 128)
        self.S.text(t, lines, px, W // 2 + rng.randint(-10, 10), top, shift=(p or {}).get("shift", 0),
                    rng=random.Random(f"{seed}-{n}-{k}-{lv}-t"))
        q = 94 if p is None else random.Random(f"{seed}-{n}-{k}-{lv}-q").randint(*p["q"])
        return t, q, (p or {}).get("grain", 0.0)

    def render(self, n: int, seed: int, total: int, dirs: dict[str, Path] | None = None):
        dirs = dirs or out_dirs(total)
        for lv, d in dirs.items():
            d.mkdir(parents=True, exist_ok=True)
            for k, (slot, lines, path) in enumerate(plan(n, seed), 1):
                t, q, gr = self.slide(n, seed, k, slot, lines, path, lv)
                self.S.save(t, d / f"sort_{k}_{n}_{IDENT}.jpg", quality=q, grain=gr, seed=zlib.crc32(f"{seed}-{n}-{k}-{lv}".encode()))


def out_dirs(total: int) -> dict[str, Path]:
    return {lv: ROOT / "output" / f"essenherb_{IDENT}_{lv}_{total}" for lv in LEVELS}


def batch(total: int, seed: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / f"{IDENT}_{total}_{seed}")
    prog = Progress("build_essenherb_1741.py")
    B = Builder()
    prog("ESSENHERB 1741: фото пулов → видеокарта", 0, total)
    B.preload()
    made = 0
    for n in (range(total, 0, -1) if reverse else range(1, total + 1)):
        if not cl.take(f"c{n}"):
            continue
        try:
            B.render(n, seed, total)
        except BaseException:
            cl.drop(f"c{n}")
            raise
        cl.done(f"c{n}")
        made += 1
        if made % 5 == 0:
            prog("ESSENHERB 1741: карусели на видеокарте (оригинал + 2 уником)", len(list(cl.d.glob("*.done"))), total)
    prog.close()
    return made


def verify(total: int) -> int:
    from PIL import Image
    from strip_jpeg_meta import strip
    bad = 0
    for lv, d in out_dirs(total).items():
        fs = sorted(d.glob("*.jpg"))
        seen, dup, broken = {}, 0, 0
        for f in fs:
            b = f.read_bytes()
            h = hashlib.md5(strip(b)).hexdigest()
            dup += h in seen
            seen[h] = f
            try:
                with Image.open(f) as im:
                    im.verify()
            except Exception:
                broken += 1
        print(f"{d.name}: файлов {len(fs)} (нужно {total * 6}), дублей {dup}, битых {broken}")
        bad += (len(fs) != total * 6) + dup + broken
    return 1 if bad else 0


def dedupe(total: int, seed: int) -> int:
    """Слайды-дубли (md5 после очистки метаданных) пересобрать с другим кадрированием/местом текста."""
    from strip_jpeg_meta import strip
    B = Builder()
    redone = 0
    for lv, d in out_dirs(total).items():
        seen = {}
        for f in sorted(d.glob("*.jpg"), key=lambda f: (int(f.name.split("_")[2]), int(f.name.split("_")[1]))):
            h = hashlib.md5(strip(f.read_bytes())).hexdigest()
            if h not in seen:
                seen[h] = f
                continue
            k, n = int(f.name.split("_")[1]), int(f.name.split("_")[2])
            slot, lines, path = plan(n, seed)[k - 1]
            for nudge in range(1, 20):
                t, q, gr = B.slide(n, seed, k, slot, lines, path, lv, nudge)
                B.S.save(t, f, quality=q, grain=gr, seed=zlib.crc32(f"{seed}-{n}-{k}-{lv}-{nudge}".encode()))
                h = hashlib.md5(strip(f.read_bytes())).hexdigest()
                if h not in seen:
                    seen[h] = f
                    redone += 1
                    break
    print(f"пересобрано дублей: {redone}")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--verify", type=int, default=0)
    ap.add_argument("--dedupe", type=int, default=0)
    ap.add_argument("--seed", type=int, default=17410)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    empty = [s for s in POS if not pool(s) and s not in ("s3a", "s3b")] + (["s3a+s3b"] if not pool("s3a") and not pool("s3b") else [])
    if a.verify:
        return verify(a.verify)
    if a.dedupe:
        return dedupe(a.dedupe, a.seed)
    if empty:
        raise SystemExit(f"нет кадров: {', '.join(empty)} (photo_pool/<слот>)")
    for v in ("s3a", "s3b"):                               # нет кадров одного варианта — только другой
        if not pool(v):
            COMBOS[:] = [c for c in COMBOS if c[1] != v]
    if a.batch:
        made = batch(a.batch, a.seed, a.reverse)
        print(f"эта машина собрала {made}; папки: " + ", ".join(str(d) for d in out_dirs(a.batch).values()))
        return 0
    from PIL import Image
    n_test = a.test or 4
    out = WORK / "test"
    B = Builder()
    B.preload()
    rows = []
    for n in range(1, n_test + 1):
        B.render(n, a.seed, n_test, {"orig": out})
        rows.append([out / f"sort_{k}_{n}_{IDENT}.jpg" for k in range(1, 7)])
    S = Image.new("RGB", (270 * 6, 360 * len(rows)), "white")
    for r, fs in enumerate(rows):
        for k, f in enumerate(fs):
            S.paste(Image.open(f).convert("RGB").resize((270, 360)), (270 * k, 360 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(f"тест {n_test} → {out}; лист {WORK / '_test.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
