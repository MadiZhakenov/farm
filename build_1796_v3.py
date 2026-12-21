#!/usr/bin/env python3
"""1796 v3 MONDAY Haircare — КОЛЛАЖИ как в рефах (много товаров на странице), по гайду заказчика. 3:4, 5 слайдов:
  1 — обложка: заголовок из ТЗ + коллаж 7–9 ДРУГИХ товаров (без MONDAY);
  2–5 — коллажи по темам: губы / руки / тело / подарки (порядок случайный), на каждом 5–8 товаров с подписями;
  MONDAY — в коллаже 3-го или 4-го слайда, одним из товаров, НЕМНОГО крупнее соседей; последний слайд — без MONDAY.
Чужие бренды — только бальзамы для губ, кремы для рук, лосьоны/кремы для тела и нейтральные подарки;
средств для волос других брендов и других мистов нет. Текст (заголовки, подписи) — в безопасной рамке 3:4.
Christmas-заголовки — рождественский фон. Папки: 1796_monday_v3_christmas_N / 1796_monday_v3_regular_M.

  python build_1796_v3.py --test 8
  python build_1796_v3.py --n 200 [--part 0/2]
"""
from __future__ import annotations

import argparse
import io
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1796_monday as V1  # noqa: E402  (шрифты, заголовки, рождественский фон, wrap/draw_center)
from core.safe_zones import check_box  # noqa: E402

W, H = 1080, 1440
X0, X1, Y0, Y1 = V1.X0, V1.X1, V1.Y0, V1.Y1          # рамка текста 3:4: x 180–900, y 6–78 %
CUT_M = ROOT / "downloads" / "1796" / "products" / "cut"
CUT_O = ROOT / "downloads" / "1796" / "others" / "cut"
CATS = {                                             # файл → подпись (строчными, как в рефах)
    "lips": {"lip_laneige_b.png": "laneige lip sleeping mask", "lip_rhode.png": "rhode peptide lip treatment",
             "lip_summerfridays.png": "summer fridays lip butter balm", "lip_burtsbees.png": "burt's bees lip balm",
             "lip_dior.png": "dior lip glow oil", "lip_aquaphor.png": "aquaphor lip repair",
             "lip_elf.png": "e.l.f. glow reviver lip oil"},
    "hands": {"hand_loccitane.png": "l'occitane shea hand cream", "hand_neutrogena.png": "neutrogena hand cream",
              "hand_kiehls.png": "kiehl's ultimate strength hand salve", "hand_glossier.png": "glossier hand cream",
              "hand_bbw.png": "bath & body works vanilla buttercream hand cream"},
    "body": {"body_soldejaneiro.png": "sol de janeiro bum bum cream", "body_cerave.png": "cerave moisturizing cream",
             "body_aveeno.png": "aveeno daily moisturizing lotion", "body_bbw.png": "bath & body works body cream",
             "body_nivea.png": "nivea creme", "body_necessaire.png": "nécessaire the body lotion"},
    "gifts": {"gift_candle.png": "bath & body works candle", "gift_stanley.png": "stanley quencher",
              "gift_ugg.png": "ugg tasman slippers", "gift_sleepmask.png": "slip silk sleep mask",
              "gift_socks.png": "fuzzy socks", "gift_airpods.png": "pink headphones",
              "gift_jellycat.png": "jellycat bashful bunny", "gift_instax.png": "instax mini 12"},
}
LABEL = {k: v for c in CATS.values() for k, v in c.items()}
HEAD = {
    "lips": ["lip care", "for her lips", "lip balms she'll love", "the lip edit", "lip obsessions"],
    "hands": ["hand cream heaven", "for soft hands", "hand creams she'll love", "the hand cream edit"],
    "body": ["body care", "everyday self-care", "the body edit", "shower & body", "body care must-haves"],
    "gifts": ["cozy gifts", "little luxuries", "gifts she'll actually use", "the cozy edit", "treat yourself"],
}
XHEAD = {
    "lips": ["stocking stuffers: lips", "lip care for the holidays", "the festive lip edit"],
    "hands": ["stocking stuffers: hands", "for cold winter hands", "hand creams for the holidays"],
    "body": ["winter body care", "the holiday body edit", "self-care under the tree"],
    "gifts": ["under the tree", "cozy Christmas gifts", "little holiday luxuries", "the Christmas edit"],
}
P = lambda n: f"monday_us_{n:02d}.png"  # noqa: E731
WN = lambda n: f"monday_wholeandnatural_{n:02d}.png"  # noqa: E731
HERO = {                                             # тема заголовка → (файл MONDAY, подпись)
    "gift": [(WN(3), "monday ultimate moisture gift set"), (WN(1), "monday hair & body mist trio")],
    "hair": [(WN(4), "monday smooth shampoo + conditioner")],
    "gym": [(P(20), "monday dry shampoo"), (WN(5), "monday dry shampoo trio")],
    "cozy": [(P(5), "monday hair & body mist"), (P(6), "monday hair & body mist"), (WN(1), "monday hair & body mist trio")],
}
HOST = {"gift": ["gifts"], "cozy": ["body", "gifts"], "hair": ["body", "gifts"], "gym": ["gifts", "body"]}
BG_LIGHT = [(255, 255, 255), (252, 248, 246), (250, 244, 244), (246, 246, 250), (252, 250, 244), (247, 240, 230),
            (246, 228, 228), (238, 232, 244)]
HSIZE = {4: 400, 5: 380, 6: 355, 7: 335, 8: 315, 9: 295, 10: 275}

_IMG: dict = {}


def _open(p: Path) -> Image.Image:
    if p not in _IMG:
        _IMG[p] = Image.open(p).convert("RGBA")
    return _IMG[p]


def fit(it, h, wmax):
    s = min(h / it.height, wmax / it.width)
    return it.resize((max(1, int(it.width * s)), max(1, int(it.height * s))), Image.LANCZOS)


def soft_shadow(img, it, x, y, a=0.15):
    sh = Image.new("RGBA", it.size, (60, 40, 30, 0))
    sh.putalpha(it.getchannel("A").point(lambda v: int(v * a)).filter(ImageFilter.GaussianBlur(9)))
    img.alpha_composite(sh, (x + 5, y + 10))
    img.alpha_composite(it, (x, y))


class Ctx:
    """Стиль одной карусели + учёт всех текстовых блоков (для проверки рамки)."""

    def __init__(self, rng, xmas):
        self.rng, self.xmas = rng, xmas
        self.lab_italic = rng.random() < 0.5
        self.lab_px = rng.choice([25, 27]) if self.lab_italic else rng.choice([21, 23])
        self.text_boxes: list[tuple] = []
        self.hero_miss = 0                            # MONDAY не встал (должно быть 0)

    def lab_font(self):
        return V1.font(V1.PLAY_I, self.lab_px, 400) if self.lab_italic else V1.font(V1.SANS, self.lab_px)


def _free(r, boxes):
    return all(r[2] < b[0] or r[0] > b[2] or r[3] < b[1] or r[1] > b[3] for b in boxes)


def _hit(a, b, pad=0):
    return not (a[2] + pad <= b[0] or a[0] - pad >= b[2] or a[3] + pad <= b[1] or a[1] - pad >= b[3])


def _ov(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def place(img, ctx: Ctx, items: list[tuple[Path, str, bool]], boxes: list, ytop: int, color, scale=1.0) -> int:
    """Коллаж: товары разносятся равномерно (максимум расстояния до уже стоящих), картинки могут чуть заходить
    друг на друга (≤ 10 % площади рамки), подписи ни с чем не пересекаются и стоят внутри рамки текста.
    hero (True) — MONDAY, крупнее соседей. Возвращает число НЕ поставленных товаров."""
    rng = ctx.rng
    n = len(items)
    hb = int(HSIZE.get(n, 260 if n > 10 else 400) * scale)
    f = ctx.lab_font()
    d = ImageDraw.Draw(img)
    lh = int(ctx.lab_px * 1.22)
    texts = [tuple(b) for b in boxes]                 # заголовок и подписи
    prods: list[tuple] = []
    centers = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in texts]
    miss = 0
    for path, text, hero in items:
        it0 = _open(path)
        h0 = int(hb * rng.uniform(1.2, 1.28)) if hero else rng.randint(hb - 60, hb)
        best = None
        for j in range(7):
            h = int(h0 * 0.9 ** j)
            it = fit(it0, h, int(h * 1.55))
            iw, ih = it.size
            maxw = max(170, min(250, iw + 50))
            lines = V1.wrap(d, text, f, maxw)
            bw = max(d.textlength(s_, font=f) for s_ in lines)
            lab_h = len(lines) * lh
            cx_lo, cx_hi = max(iw // 2 + 14, int(X0 + bw / 2 - 50)), min(W - iw // 2 - 14, int(X1 - bw / 2 + 50))
            if hero:
                cx_lo, cx_hi = max(cx_lo, 330), min(cx_hi, 750)
            y_lo, y_hi = ytop, int(Y1 - lab_h - 8 - ih)
            if cx_hi < cx_lo or y_hi < y_lo:
                continue
            cands = []
            for _ in range(260):
                cx = rng.randint(cx_lo, cx_hi)
                y = rng.randint(y_lo, y_hi)
                x = cx - iw // 2
                pr = (x, y, x + iw, y + ih)
                if pr[3] > int(0.46 * H) and pr[2] > 940:          # колонка кнопок TikTok
                    continue
                lx = min(max(cx - bw / 2, X0), X1 - bw)
                lb = (lx, y + ih + 8, lx + bw, y + ih + 8 + lab_h)
                if any(_hit(pr, t, 6) for t in texts) or any(_hit(lb, t, 10) for t in texts + prods):
                    continue
                if any(_ov(pr, q) > 0.10 * min(iw * ih, (q[2] - q[0]) * (q[3] - q[1])) for q in prods):
                    continue
                c = (cx, y + ih / 2)
                dmin = min([((c[0] - e[0]) ** 2 + (c[1] - e[1]) ** 2) ** 0.5 for e in centers] or [1e9])
                cands.append((dmin + rng.random() * 30, pr, lb, lines, bw, it))
                if len(cands) >= 40:
                    break
            if cands:
                best = max(cands, key=lambda c_: c_[0])
                break
        if best is None:
            miss += 1
            ctx.hero_miss += hero
            continue
        _, pr, lb, lines, bw, it = best
        soft_shadow(img, it, pr[0], pr[1])
        for i, s_ in enumerate(lines):
            w = d.textlength(s_, font=f)
            d.text((lb[0] + (bw - w) / 2, lb[1] + i * lh), s_, font=f, fill=color)
        ctx.text_boxes.append(tuple(int(v) for v in lb))
        prods.append(pr)
        texts.append(lb)
        centers.append(((pr[0] + pr[2]) / 2, (pr[1] + pr[3]) / 2))
    return miss


def header(img, ctx: Ctx, text: str, color, px_choices=(60, 66, 72)) -> tuple[int, int]:
    d = ImageDraw.Draw(img)
    px = ctx.rng.choice(px_choices)
    f = V1.font(V1.SERIF, px)
    lines = V1.wrap(d, text, f, X1 - X0)
    cy = Y0 + 30 + int(len(lines) * px * 1.08) // 2
    top, bot = V1.draw_center(img, lines, f, cy, color)
    w = max(d.textlength(s, font=f) for s in lines)
    ctx.text_boxes.append((int((W - w) / 2), top, int((W + w) / 2), bot))
    return top, bot


SCALES = (1.0, 0.94, 0.88, 0.82, 0.76)


def _attempts(ctx: Ctx, draw):
    """Слайд перерисовывается с меньшими товарами, пока все не встанут (≤ 5 попыток)."""
    n0 = len(ctx.text_boxes)
    h0 = ctx.hero_miss
    for sc in SCALES:
        del ctx.text_boxes[n0:]
        ctx.hero_miss = h0
        img, miss = draw(sc)
        if not miss:
            break
    return img, miss


def cover_slide(ctx: Ctx, title: str, names: list[str], bg) -> tuple[Image.Image, int]:
    rng = ctx.rng
    px0 = rng.choice([86, 94, 102])
    top_title = rng.random() < 0.6
    ty_mid = rng.randint(500, 620)

    def draw(sc):
        img = V1.make_bg(bg, rng)
        ink = V1.ink(bg)
        d = ImageDraw.Draw(img)
        px = px0
        f = V1.font(V1.SERIF, px)
        lines = V1.wrap(d, title, f, X1 - X0)
        while len(lines) * px * 1.08 > 320 and px > 52:
            px -= 6
            f = V1.font(V1.SERIF, px)
            lines = V1.wrap(d, title, f, X1 - X0)
        th = int(len(lines) * px * 1.08)
        ty = Y0 + 24 + th // 2 if top_title else ty_mid
        top, bot = V1.draw_center(img, lines, f, ty, ink)
        w = max(d.textlength(s_, font=f) for s_ in lines)
        ctx.text_boxes.append((int((W - w) / 2), top, int((W + w) / 2), bot))
        boxes = [(X0 - 30, top - 24, X1 + 30, bot + 20)]
        return img, place(img, ctx, [(CUT_O / nm, LABEL[nm], False) for nm in names], boxes, 26, ink, sc)

    return _attempts(ctx, draw)


def theme_slide(ctx: Ctx, cat: str, names: list[str], bg, hero: tuple | None, head: str) -> tuple[Image.Image, int]:
    hpx = ctx.rng.choice((60, 66, 72))

    def draw(sc):
        img = V1.make_bg(bg, ctx.rng)
        ink = V1.ink(bg)
        top, bot = header(img, ctx, head, ink, (hpx,))
        boxes = [(X0 - 30, top - 20, X1 + 30, bot + 16)]
        items = [(CUT_O / nm, LABEL[nm], False) for nm in names]
        if hero:
            items.insert(0, (CUT_M / hero[0], hero[1], True))
        return img, place(img, ctx, items, boxes, bot + 24, ink, sc)

    return _attempts(ctx, draw)


def jpeg(img) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=92, optimize=True)        # без метаданных
    return b.getvalue()


def carousel(k: int, out_x: Path, out_r: Path, idx: dict) -> tuple[int, int, int]:
    """→ (k, не поставлено товаров, текстов вне рамки)."""
    rng = random.Random(1796_300 + k)
    title, theme = V1.TITLES[k % len(V1.TITLES)]
    xmas = any(w in title.lower() for w in V1.XMAS_KEYS)
    rng.xmas = xmas
    ctx = Ctx(rng, xmas)
    pal = V1.XMAS_BGS if xmas else BG_LIGHT
    hero = rng.choice(HERO[theme])
    host = rng.choice(HOST[theme])
    rest = [c for c in CATS if c != host]
    rng.shuffle(rest)
    pos = rng.choice([2, 3])                         # MONDAY — 3-й или 4-й слайд (индекс среди 5)
    order = rest[:pos - 1] + [host] + rest[pos - 1:]
    # обложка: 7–9 товаров, из каждой категории хотя бы один
    pool = {c: list(v) for c, v in CATS.items()}
    for v in pool.values():
        rng.shuffle(v)
    cover = [pool[c][0] for c in CATS]
    extra = [nm for c in CATS for nm in pool[c][1:]]
    rng.shuffle(extra)
    cover += extra[:rng.randint(3, 5)]
    rng.shuffle(cover)
    bgs = [pal[i] for i in rng.sample(range(len(pal)), len(pal))]
    slides, miss = [], 0
    im, m = cover_slide(ctx, title, cover, bgs[0])
    slides.append(im)
    miss += m
    for s, cat in enumerate(order, 1):
        names = list(CATS[cat])
        rng.shuffle(names)
        is_host = s == pos
        cnt = min(len(names), rng.randint(5, 7) if is_host else rng.randint(5, 8))
        heads = XHEAD[cat] if xmas else HEAD[cat]
        im, m = theme_slide(ctx, cat, names[:cnt], bgs[s % len(bgs)], hero if is_host else None, rng.choice(heads))
        slides.append(im)
        miss += m
    bad = sum(1 for b in ctx.text_boxes if check_box(W, H, b)) + 100 * ctx.hero_miss
    out = out_x if xmas else out_r
    n = idx[k]
    for s, img in enumerate(slides, 1):
        (out / f"sort_{s}_{n}_1796.jpg").write_bytes(jpeg(img))
    return k, miss, bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--part", default="")
    ap.add_argument("--jobs", type=int, default=max(4, (os.cpu_count() or 8) - 1))
    a = ap.parse_args()
    from core.farm_node import Progress
    prog = Progress("1796 v3 коллажи MONDAY")
    n = a.test or a.n
    ks = list(range(n))
    xm = [k for k in ks if any(w in V1.TITLES[k % len(V1.TITLES)][0].lower() for w in V1.XMAS_KEYS)]
    rg = [k for k in ks if k not in xm]
    idx = {k: i + 1 for i, k in enumerate(xm)} | {k: i + 1 for i, k in enumerate(rg)}
    base = ROOT / "output"
    if a.test:
        out_x, out_r = base / "1796_v3_test" / "christmas", base / "1796_v3_test" / "regular"
    else:
        out_x, out_r = base / f"1796_monday_v3_christmas_{len(xm)}", base / f"1796_monday_v3_regular_{len(rg)}"
    out_x.mkdir(parents=True, exist_ok=True)
    out_r.mkdir(parents=True, exist_ok=True)
    todo = [k for k in ks if not ((out_x if k in xm else out_r) / f"sort_5_{idx[k]}_1796.jpg").exists()]
    if a.part:
        pi, pk = map(int, a.part.split("/"))
        todo = todo[pi::pk]
    t0 = time.time()
    prog("сборка коллажей", 0, len(todo))
    miss_t = bad_t = 0
    with ProcessPoolExecutor(a.jobs) as ex:
        for c, (k, miss, bad) in enumerate(ex.map(partial(carousel, out_x=out_x, out_r=out_r, idx=idx), todo, chunksize=1), 1):
            miss_t += miss
            bad_t += bad
            if miss or bad:
                print(f"  #{k}: не встало товаров {miss}, текстов вне рамки {bad}", flush=True)
            prog("сборка коллажей", c, len(todo))
    dt = time.time() - t0
    print(f"готово: {len(todo)} каруселей за {dt:.0f} с ({len(todo) / max(dt, 1) * 60:.0f}/мин), "
          f"не встало товаров {miss_t}, текстов вне рамки {bad_t} → {out_x} {out_r}", flush=True)
    prog("готово", len(todo), len(todo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
