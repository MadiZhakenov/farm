"""ESSENHERB 1742 · Red flags — «brutally rating my old pre-makeup habits 💀», 8 слайдов 3:4 (1080×1440).
Реф @holistic.abby/photo/7520245350922325261: сверху белая плашка с названием (чёрный текст), посередине белый
текст TikTok с обводкой, снизу белая плашка с оценкой. Сборка на видеокарте (core/carousel_gpu.py).
Тексты — ТЗ дословно (переносы по смыслу). Слайды 3–6 — в любом порядке (24 перестановки по кругу), 1–2 и 7–8 на месте.
Кадры: downloads/essenherb_1742/photo_pool/<s1..s8>/*.jpg.

  python build_essenherb_1742.py --test 4
  python build_essenherb_1742.py --batch 200 --seed 17420 [--level uniq_min|uniq_max]
  python build_essenherb_1742.py --verify 200 / --dedupe 200   (+ --level)
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import random
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "essenherb_1742" / "photo_pool"
WORK = ROOT / "output" / "_work" / "essenherb_1742"
IDENT = "1742"
W, H = 1080, 1440
SLOTS = ("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8")
LABEL = "\x00label"

# (заголовок-плашка, текст с обводкой, оценка-плашка)
SLIDES = {
    "s2": (["scrubbing my face", "every morning"],
           ['i thought "squeaky = clean"', "lol 😭 my skin was RED", "and my foundation looked", "patchy by noon"], "-10/10"),
    "s3": (["layering like a thousand", "skincare products", "before foundation"],
           ["it LITERALLY ROLLS OFF", "my face?? why did i do this", "for sooo long 🤡"], "0/10"),
    "s4": (["SPF + waiting 5 min", "before makeup"],
           ["sooo underrated,", "no more pilling &", "makeup stays put 💅🏼"], "10/10"),
    "s5": (["thick cream + face oil", "right before makeup"],
           ["my foundation was", "SLIDING OFF by lunch fr 😭"], "2/10"),
    "s6": (["skipping moisturizer", "because I have oily skin 🙃"],
           ["thought I was doing", "my skin a favor…", "girlies  remember", "OILY SKIN CAN STILL", "BE DEHYDRATEDDDD 📌"], "-100/10"),
    "s7": (["thin watery essence layer", "after cleansing"],
           ["this is the one step", "that changed my prep.", "skin looks plump", "and makeup glides"], "500/10"),
    "s8": (["and i swear by", "the bubble one 🫧"],
           ["the foam on your palm", "is so satisfying lol"], "1000/10"),  # 23.11 клиент: без TikTok Shop / «где купить»
}
HOOK = ["brutally rating my old", "pre-makeup habits 💀"]
# основной текст: сразу под плашкой (top) или над оценкой (bottom) — чтобы не закрывать ладонь/лицо/продукт
# юзер 22.11: «текстом перекрываешь вещи» — на ладонях текст сверху (над пальцами/зеркалом), сам продукт на ладони открыт;
# оценка внизу у запястья, на s4/s5 — правее, над раковиной (там тюбик/крем по центру)
BODY_POS = {"s2": "top", "s3": "top", "s4": "top", "s5": "top", "s7": "top"}   # s6/s8 — своя раскладка
SCORE_X = {"s4": 790, "s5": 800, "s8": 770}            # s8: пена по центру внизу — оценка правее
BODY_PX_SLOT = {"s6": 46}
# адаптивный кегль (юзер 22.11 «адаптируй размеры текста»): блок должен уместиться в свободную полосу кадра —
# сверху: от плашки до BODY_END (где начинается продукт/скраб/катышки/пальцы); снизу (s6): от BODY_START (подбородок) до оценки
BODY_END = {"s2": 610, "s3": 660, "s4": 640, "s5": 560, "s7": 560, "s8": 400}
BODY_START = {"s6": 730}
PX_MIN = 36


def block_h(lines, px):
    adv = round(px * 1.18)
    return sum(adv if ln else round(adv * 0.5) for ln in lines)


def fit_px(lines, avail, pmax):
    px = pmax
    while px > PX_MIN and block_h(lines, px) > avail:
        px -= 2
    return px
LABEL_PX, BODY_PX, SCORE_PX, CTA_PX = 48, 50, 58, 40   # CTA s8 — 2 строки под флаконами
TITLE_Y, SCORE_BOTTOM = 96, 1112
ORDERS = list(itertools.permutations(("s3", "s4", "s5", "s6")))


def pool(slot: str) -> list[Path]:
    return sorted(p for p in (D / slot).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


def text_layer(lines: list[str], px: int, cx: int, top: int) -> Image.Image:
    import build_essenherb as E
    if not lines or lines[0] != LABEL:
        return E.text_layer(lines, px, cx, top)              # белый TikTok с обводкой (как 1740/1741)
    # белая плашка на каждую строку (как TikTok «label»), чёрный текст
    import assemble_ugc_reels as A
    from core import renderer as R
    lines = lines[1:]
    f = R._load_font(px)
    asc, desc = f.getmetrics()
    e_px = A._emoji_px(px)
    padx, pady, r = round(px * 0.42), round(px * 0.2), round(px * 0.32)
    adv = asc + desc + 2 * pady - round(px * 0.06)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        runs = [(k, c) for k, c in A._tokenize_runs(ln) if c]
        lw = sum(e_px * 1.08 if k == "emoji" else f.getlength(c) for k, c in runs)
        y = top + i * adv
        d.rounded_rectangle((cx - lw / 2 - padx, y, cx + lw / 2 + padx, y + asc + desc + 2 * pady), r, fill=(255, 255, 255, 255))
    for i, ln in enumerate(lines):
        runs = [(k, c) for k, c in A._tokenize_runs(ln) if c]
        lw = sum(e_px * 1.08 if k == "emoji" else f.getlength(c) for k, c in runs)
        x, base = cx - lw / 2, top + i * adv + pady + asc
        for k, c in runs:
            if k == "emoji":
                e = A._apple_emoji_rgba(c, e_px)
                if e is not None:
                    img.alpha_composite(e, (int(x), int(base - e_px * 0.84)))
                x += e_px * 1.08
            else:
                d.text((x, base), c, font=f, anchor="ls", fill=(0, 0, 0, 255))
                x += f.getlength(c)
    img.info["noshadow"] = True
    return img


def shadow(lay, **_):
    if lay.info.get("noshadow"):
        return lay
    from core.text_shadow import add_shadow
    return add_shadow(lay, blur=4, opacity=0.25, offset=(0, 2), grow=1, pad=0)


def plan(n: int, seed: int):
    order = ORDERS[:]
    random.Random(seed).shuffle(order)
    mid = order[(n - 1) % len(order)]
    rng = random.Random(seed * 100003 + n)
    slots = ("s1", "s2") + mid + ("s7", "s8")
    return [(s, rng.choice(pool(s))) for s in slots]


LEVEL = "orig"


def out_dir(total: int) -> Path:
    return ROOT / "output" / f"essenherb_{IDENT}_{LEVEL}_{total}"


class Builder:
    def __init__(self):
        from core.carousel_gpu import Slides
        self.S = Slides(W, H, text_layer=text_layer, add_shadow=shadow)

    def preload(self):
        self.S.preload([p for s in SLOTS for p in pool(s)])

    def slide(self, n, seed, k, slot, path, nudge=0, lv="orig"):
        """Все блоки строго по центру (юзер 22.11: «из-за движения текста не centered»): по x не двигаем вообще,
        уник сдвигает весь текст слайда одним общим смещением по y. Оценка — внизу по центру, а где внизу продукт
        (s4 тюбик, s5 крем, s8 пена) — по центру сразу под основным текстом."""
        import build_essenherb as E
        sfx = f"-d{nudge}" if nudge else ""
        rng = random.Random(f"{seed}-{n}-{k}{sfx}")
        p = None if lv == "orig" else E.UNIQ_LEVELS[lv.split("_")[1]]
        u = None if p is None else dict(p, rng=random.Random(f"{seed}-{n}-{k}-{lv}{sfx}"))
        t = self.S.photo(path, cy=0.45, uniq=u, rng=rng, zoom=(1.0, 1.05))
        sh = (p or {}).get("shift", 0)
        dy = random.Random(f"{seed}-{n}-{k}-{lv}-t").randint(-sh // 2, sh // 2) if sh else 0
        cx = W // 2

        def txt(lines, px, top):
            return self.S.text(t, lines, px, cx, top + dy)

        def done():
            q = 94 if p is None else random.Random(f"{seed}-{n}-{k}-{lv}-q").randint(*p["q"])
            return t, q, (p or {}).get("grain", 0.0)

        if slot == "s1":
            txt(HOOK, 58, TITLE_Y + 20 + rng.randint(-6, 10))
            return done()
        title, body, score = SLIDES[slot]
        box = txt([LABEL] + title, LABEL_PX, TITLE_Y + rng.randint(-6, 8))
        sc_h = round(SCORE_PX * 1.6)
        if slot == "s6":                                         # подбородок ~830: всё ниже 868, мельче, оценка под текстом
            lines = ["thought I was doing my skin a favor…", "girlies  remember", "OILY SKIN CAN STILL", "BE DEHYDRATEDDDD 📌"]
            b2 = txt(lines, 35, 868 + rng.randint(0, 4))
            txt([LABEL, score], 42, b2[3] - dy + 12)
            return done()
        if slot == "s8":                                         # заголовок, текст про пену, оценка — над флаконами;
            cut = body.index("") if "" in body else len(body)   # 23.11: призыва в TikTok Shop больше нет
            b2 = txt(body[:cut], 40, box[3] - dy + 18)
            txt([LABEL, score], 44, b2[3] - dy + 12)
            if body[cut + 1:]:
                txt(body[cut + 1:], 36, 856 + rng.randint(-2, 4))
            return done()
        by = box[3] - dy + 26 + rng.randint(-4, 4)
        px = fit_px(body, BODY_END[slot] - by, BODY_PX_SLOT.get(slot, BODY_PX))
        b2 = txt(body, px, by)
        if slot in ("s4", "s5"):                                 # внизу по центру тюбик/крем — оценка под текстом
            txt([LABEL, score], 50, b2[3] - dy + 14)
        else:
            txt([LABEL, score], SCORE_PX, SCORE_BOTTOM - sc_h + rng.randint(-8, 2))
        return done()

    def render(self, n, seed, out: Path, lv="orig"):
        out.mkdir(parents=True, exist_ok=True)
        for k, (slot, path) in enumerate(plan(n, seed), 1):
            t, q, gr = self.slide(n, seed, k, slot, path, lv=lv)
            self.S.save(t, out / f"sort_{k}_{n}_{IDENT}.jpg", quality=q, grain=gr, seed=zlib.crc32(f"{seed}-{n}-{k}-{lv}".encode()))


def batch(total: int, seed: int) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / f"{IDENT}_{LEVEL}_{total}_{seed}")
    prog = Progress("build_essenherb_1742.py")
    B = Builder(); B.preload(); made = 0
    for n in range(1, total + 1):
        if not cl.take(f"c{n}"):
            continue
        try:
            B.render(n, seed, out_dir(total), LEVEL)
        except BaseException:
            cl.drop(f"c{n}"); raise
        cl.done(f"c{n}"); made += 1
        if made % 10 == 0:
            prog(f"ESSENHERB 1742 {LEVEL}: карусели на видеокарте", len(list(cl.d.glob("*.done"))), total)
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
        slot, path = plan(n, seed)[k - 1]
        for nudge in range(1, 20):
            t, q, gr = B.slide(n, seed, k, slot, path, nudge, LEVEL)
            B.S.save(t, f, quality=q, grain=gr, seed=zlib.crc32(f"{seed}-{n}-{k}-{LEVEL}-{nudge}".encode()))
            if (h := _md5(f)) not in seen:
                seen[h] = f; redone += 1; break
    print(f"пересобрано дублей: {redone}")
    return 0


def verify(total: int) -> int:
    fs = sorted(out_dir(total).glob("*.jpg")); seen, dup, broken = set(), 0, 0
    for f in fs:
        h = _md5(f); dup += h in seen; seen.add(h)
        try:
            with Image.open(f) as im:
                im.verify()
        except Exception:
            broken += 1
    print(f"{out_dir(total).name}: файлов {len(fs)} (нужно {total * 8}), дублей {dup}, битых {broken}")
    return 1 if (len(fs) != total * 8 or dup or broken) else 0


def main() -> int:
    global LEVEL
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--verify", type=int, default=0)
    ap.add_argument("--dedupe", type=int, default=0)
    ap.add_argument("--seed", type=int, default=17420)
    ap.add_argument("--level", default="orig", choices=("orig", "uniq_min", "uniq_max"))
    a = ap.parse_args()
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
    n_test = a.test or 3
    out = WORK / "test"
    B = Builder(); B.preload()
    for n in range(1, n_test + 1):
        B.render(n, a.seed, out, LEVEL)
    S = Image.new("RGB", (240 * 8, 320 * n_test), "white")
    for r in range(n_test):
        for k in range(8):
            S.paste(Image.open(out / f"sort_{k + 1}_{r + 1}_{IDENT}.jpg").convert("RGB").resize((240, 320)), (240 * k, 320 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(f"тест {n_test} → {out}; лист {WORK / '_test.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
