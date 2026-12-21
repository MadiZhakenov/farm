"""ESSENHERB 1743 · "I'm not rich, but…" — карусель 4 слайда 3:4 (1080×1440), 200 штук (юзер 22.11: «только 200»).
Реф @melissadomi0/photo/7566662326770797846: белый тонкий текст с засечками (Garamond) с мягкой тенью, по центру.
Сборка на видеокарте (core/carousel_gpu.py). Тексты — ТЗ дословно, переносы по смыслу.
  1 — селфи + «i'm not rich…» и хук (4 варианта по кругу)   2 — столик с наборомв деле
  3 — рука с пустой эссенцией (+ новая в плёнке)            4 — новый набор на кровати
Кадры: downloads/essenherb_1743/photo_pool/<s1|s2|s3|s4>/*.jpg.

  python build_essenherb_1743.py --test 4
  python build_essenherb_1743.py --batch 200 --seed 17430
  python build_essenherb_1743.py --verify 200 / --dedupe 200
"""
from __future__ import annotations

import argparse
import hashlib
import random
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "essenherb_1743" / "photo_pool"
WORK = ROOT / "output" / "_work" / "essenherb_1743"
FONT = ROOT / "assets" / "fonts" / "CormorantGaramond-VF.ttf"
IDENT = "1743"
W, H = 1080, 1440
SLOTS = ("s1", "s2", "s3", "s4")

HOOKS = {
    1: ["but my skin looks like", "i have an esthetician 💅"],
    2: ["but my skin acts like it 💕"],
    3: ["just really good at finding", "skincare deals 😎"],
    4: ["but my skin is thriving 💅"],
}
# блоки текста: (строки, где) — top: сверху; bottom: снизу (низ блока у края безопасной зоны)
TEXT = {
    "s2": [(['my "not rich" skincare rule:', "", "spend on the steps that", "actually do something,",
             "skip the rest", "", "empties from this year = proof 🥲"], "top")],
    # s3: флаконы занимают 33–78 % высоты (логотипы внизу) — весь текст сверху, над помпой
    "s3": [(["black friday = stock up on", "the stuff you KEEP finishing", "girllll 😭😭",
             "for me that's the essence step.", "it's the one i never run out of fr"], "top")],  # 23.11 клиент: без TikTok Shop / «где купить»
    "s4": [(["got mine on sale", "for black friday 🫧"], "top")],  # 23.11 клиент: без TikTok Shop / «где купить»
}
PX = 60
PX_SLOT = {"s3": 47}
TOP_Y = 100
BOTTOM_Y = 1110                                          # низ нижнего блока (рамка до 78 % = 1123)


def pool(slot: str) -> list[Path]:
    return sorted(p for p in (D / slot).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


def blocks(slot: str, hook: int):
    if slot == "s1":
        return [(["i'm not rich…"] + HOOKS[hook], "top")]
    return TEXT[slot]


_fonts: dict = {}


def font(px: int) -> ImageFont.FreeTypeFont:
    if px not in _fonts:
        f = ImageFont.truetype(str(FONT), px)
        f.set_variation_by_axes([560])                    # между Medium и SemiBold — читается на светлом фоне
        _fonts[px] = f
    return _fonts[px]


def text_layer(lines: list[str], px: int, cx: int, top: int) -> Image.Image:
    """Белый текст с засечками без обводки (как в рефе), строки по центру, эмодзи Apple."""
    import assemble_ugc_reels as A
    f = font(px)
    asc, _ = f.getmetrics()
    adv = round(px * 1.12)
    e_px = round(px * 0.9)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = top
    for ln in lines:
        if not ln:
            y += round(adv * 0.55)
            continue
        runs = [(k, c) for k, c in A._tokenize_runs(ln) if c]
        lw = sum(e_px * 1.08 if k == "emoji" else f.getlength(c) for k, c in runs)
        x, base = cx - lw / 2, y + asc
        for k, c in runs:
            if k == "emoji":
                e = A._apple_emoji_rgba(c, e_px)
                if e is not None:
                    img.alpha_composite(e, (int(x + e_px * 0.04), int(base - e_px * 0.82)))
                x += e_px * 1.08
            else:
                d.text((x, base), c, font=f, anchor="ls", fill=(255, 255, 255, 255))
                x += f.getlength(c)
        y += adv
    return img


def block_height(lines: list[str], px: int) -> int:
    adv = round(px * 1.12)
    return sum(round(adv * 0.55) if not ln else adv for ln in lines)


def shadow(lay, **_):
    from core.text_shadow import add_shadow
    return add_shadow(lay, blur=7, opacity=0.75, offset=(0, 2), grow=3, pad=0)   # сильнее рефа: светлые кадры


def plan(n: int, seed: int):
    rng = random.Random(seed * 100003 + n)
    hook = (n - 1) % 4 + 1
    return hook, [(s, rng.choice(pool(s))) for s in SLOTS]


class Builder:
    def __init__(self):
        from core.carousel_gpu import Slides
        self.S = Slides(W, H, text_layer=text_layer, add_shadow=shadow)

    def preload(self):
        self.S.preload([p for s in SLOTS for p in pool(s)])

    def slide(self, n, seed, k, slot, path, hook, nudge=0, lv="orig"):
        import build_essenherb as E
        rng = random.Random(f"{seed}-{n}-{k}" + (f"-d{nudge}" if nudge else ""))
        p = None if lv == "orig" else E.UNIQ_LEVELS[lv.split("_")[1]]
        u = None if p is None else dict(p, rng=random.Random(f"{seed}-{n}-{k}-{lv}" + (f"-d{nudge}" if nudge else "")))
        t = self.S.photo(path, cy=0.45, uniq=u, rng=rng, zoom=(1.0, 1.05))
        sh = (p or {}).get("shift", 0)
        trng = random.Random(f"{seed}-{n}-{k}-{lv}-t")
        for lines, where in blocks(slot, hook):
            top = (TOP_Y - (8 if slot == "s3" else 0)) + rng.randint(-8, 10) if where == "top" else BOTTOM_Y - block_height(lines, PX_SLOT.get(slot, PX)) + rng.randint(-14, 4)
            self.S.text(t, lines, PX_SLOT.get(slot, PX), W // 2 + rng.randint(-10, 10), top, shift=sh, rng=trng)
        q = 94 if p is None else random.Random(f"{seed}-{n}-{k}-{lv}-q").randint(*p["q"])
        return t, q, (p or {}).get("grain", 0.0)

    def render(self, n, seed, out: Path, lv="orig"):
        out.mkdir(parents=True, exist_ok=True)
        hook, sl = plan(n, seed)
        for k, (slot, path) in enumerate(sl, 1):
            t, q, gr = self.slide(n, seed, k, slot, path, hook, lv=lv)
            self.S.save(t, out / f"sort_{k}_{n}_{IDENT}.jpg", quality=q, grain=gr,
                        seed=zlib.crc32(f"{seed}-{n}-{k}-{lv}".encode()))


LEVEL = "orig"                                           # --level: orig | uniq_min | uniq_max


def out_dir(total: int) -> Path:
    return ROOT / "output" / (f"essenherb_{IDENT}_{total}" if LEVEL == "orig" else f"essenherb_{IDENT}_{LEVEL}_{total}")


def batch(total: int, seed: int) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / f"{IDENT}_{LEVEL}_{total}_{seed}")
    prog = Progress("build_essenherb_1743.py")
    B = Builder(); B.preload()
    made = 0
    for n in range(1, total + 1):
        if not cl.take(f"c{n}"):
            continue
        try:
            B.render(n, seed, out_dir(total), LEVEL)
        except BaseException:
            cl.drop(f"c{n}"); raise
        cl.done(f"c{n}"); made += 1
        if made % 10 == 0:
            prog("ESSENHERB 1743: карусели на видеокарте", len(list(cl.d.glob("*.done"))), total)
    prog.close()
    return made


def _md5(f: Path) -> str:
    from strip_jpeg_meta import strip
    return hashlib.md5(strip(f.read_bytes())).hexdigest()


def dedupe(total: int, seed: int) -> int:
    B = Builder(); seen = {}; redone = 0
    for f in sorted(out_dir(total).glob("*.jpg"), key=lambda f: (int(f.name.split("_")[2]), int(f.name.split("_")[1]))):
        h = _md5(f)
        if h not in seen:
            seen[h] = f; continue
        k, n = int(f.name.split("_")[1]), int(f.name.split("_")[2])
        hook, sl = plan(n, seed); slot, path = sl[k - 1]
        for nudge in range(1, 20):
            tt, q, gr = B.slide(n, seed, k, slot, path, hook, nudge, LEVEL)
            B.S.save(tt, f, quality=q, grain=gr, seed=zlib.crc32(f"{seed}-{n}-{k}-{LEVEL}-{nudge}".encode()))
            if (h := _md5(f)) not in seen:
                seen[h] = f; redone += 1; break
    print(f"пересобрано дублей: {redone}")
    return 0


def verify(total: int) -> int:
    fs = sorted(out_dir(total).glob("*.jpg"))
    seen, dup, broken = set(), 0, 0
    for f in fs:
        h = _md5(f); dup += h in seen; seen.add(h)
        try:
            with Image.open(f) as im:
                im.verify()
        except Exception:
            broken += 1
    print(f"{out_dir(total).name}: файлов {len(fs)} (нужно {total * 4}), дублей {dup}, битых {broken}")
    return 1 if (len(fs) != total * 4 or dup or broken) else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--verify", type=int, default=0)
    ap.add_argument("--dedupe", type=int, default=0)
    ap.add_argument("--seed", type=int, default=17430)
    ap.add_argument("--level", default="orig", choices=("orig", "uniq_min", "uniq_max"))
    a = ap.parse_args()
    global LEVEL
    LEVEL = a.level
    if a.verify:
        return verify(a.verify)
    if a.dedupe:
        return dedupe(a.dedupe, a.seed)
    if empty := [s for s in SLOTS if not pool(s)]:
        raise SystemExit(f"нет кадров: {', '.join(empty)}")
    if a.batch:
        print(f"собрано {batch(a.batch, a.seed)} → {out_dir(a.batch)}")
        return 0
    n_test = a.test or 4
    out = WORK / "test"
    B = Builder(); B.preload()
    for n in range(1, n_test + 1):
        B.render(n, a.seed, out, LEVEL)
    S = Image.new("RGB", (270 * 4, 360 * n_test), "white")
    for r in range(n_test):
        for k in range(4):
            S.paste(Image.open(out / f"sort_{k + 1}_{r + 1}_{IDENT}.jpg").convert("RGB").resize((270, 360)), (270 * k, 360 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(f"тест {n_test} → {out}; лист {WORK / '_test.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
