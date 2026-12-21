#!/usr/bin/env python3
"""ESSENHERB 1644 — карусель №2 «3 skincare red flags», 6 слайдов 3:4, продукт Day-to-Night Routine Program 30+30ml.

  1 хук — живой кадр клиента: девушка рассматривает/трогает кожу (без продукта и без вшитых субтитров);
  2 «всё новое сразу» — кадр Flow s2;
  3 «каждые 3 дня новый уход» — коллаж из 3 кадров Flow s3a/s3b/s3c (одна ванная, разные наборы);
  4 «больше = лучше» — кадр Flow s4;
  5 ESSENHERB — коллаж: оба тюбика крупно + кадр нанесения (из видео клиента);
  6 финал + CTA — оба тюбика стоят, упаковки видны (из видео клиента).
Тексты ТЗ дословно. На 2–4 номер и ошибка — на белой плашке (номер красным), пояснение мельче отдельной строкой.
Партия как 1577: N каруселей × (оригинал, уником min, уником max), заявки ПК + ноутбук, дедуп слайдов.

  python build_essenherb_1644.py --test 4
  python build_essenherb_1644.py --batch 200 --jobs 14          # ноутбук: farm_jobs … --jobs 8 --reverse
  python build_essenherb_1644.py --dedupe 200
"""
from __future__ import annotations

import argparse
import hashlib
import random
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_essenherb as E  # noqa: E402  (текст TikTok + эмодзи, безопасная рамка, мягкий фон, рамки фото, уником)
from core import renderer as R  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H = E.W, E.H
D = ROOT / "downloads" / "essenherb_1644"
FR = ROOT / "output" / "_work" / "essenherb_1644" / "frames"     # кадры видео клиента, 2 к/с, 1080×1920
FLOW = D / "flow"
WORK = ROOT / "output" / "_work" / "essenherb_1644"
ID = "1644"

TEXTS = {
    1: ["3 skincare red flags", "you NEED to know", "before you mess up", "your skin 🚩"],
    2: ("1.", ["trying every new", "product at once"], ["if your skin reacts, how will you", "know which one caused it?"]),
    3: ("2.", ["switching your", "whole routine", "every three days"], ["a new trend doesn’t mean you", "need a whole new routine."]),
    4: ("3.", ["thinking more products", "= better skincare"], ["your routine doesn’t need", "every serum on your feed."]),
    5: (["less trend-hopping.", "a routine for", "morning + night. 🤍"], ["ESSENHERB Day-to-Night", "Routine Program"]),
    6: (["keep the routine.", "skip the chaos."], []),  # 23.11 клиент: без TikTok Shop / «где купить»
}
# кадры клиента (видео/кадр, центр кропа по высоте); соседние кадры ±1 (0,5 с) — живые «серии»
S1 = [("v20/0054", 0.30), ("v12/0031", 0.25), ("v20/0061", 0.35), ("v18/0044", 0.35), ("v12/0030", 0.25),
      ("v19/0036", 0.35), ("v04/0002", 0.35)]
BOTH = [("v19/0010", 0.45), ("v19/0011", 0.45), ("v21/0010", 0.75), ("v04/0011", 0.75)]   # v19/0046 — зеркальная надпись
APPLY = [("v03/0044", 0.35), ("v20/0030", 0.30), ("v19/0030", 0.35), ("v21/0001", 0.35), ("v20/0024", 0.35),
         ("v12/0040", 0.30), ("v04/0027", 0.35), ("v19/0026", 0.40), ("v17/0005", 0.40)]
S6 = [("v21/0010", 0.62), ("v04/0011", 0.62), ("v03/0008", 0.62), ("v20/0010", 0.62), ("v19/0011", 0.45)]
RED = (232, 50, 46, 255)


_SM: dict = {}


def _small(p: Path):
    import numpy as np
    if p not in _SM:
        _SM[p] = np.asarray(Image.open(p).convert("L").resize((64, 114), Image.Resampling.BOX), np.float32)
    return _SM[p]


def frame(key: str, rng: random.Random, jitter: bool = True) -> Path:
    """Кадр клиента; сосед ±1 (0,5 с) — только если это та же сцена (в роликах клиента бывают склейки)."""
    v, n = key.split("/")
    base = FR / v / f"{n}.jpg"
    if jitter:
        p = FR / v / f"{int(n) + rng.choice((-1, 0, 0, 1)):04d}.jpg"
        if p.exists() and p != base and abs(_small(p) - _small(base)).mean() < 10:
            return p
    return base


def flow_pool(prefix: str) -> list[Path]:
    return sorted(FLOW.glob(f"{prefix}_*.jpg")) or sorted((D / "flow_1546_map").glob(f"{prefix}_*.jpg"))


def flow(prefix: str, rng: random.Random) -> Path:
    pool = flow_pool(prefix)
    if not pool:
        raise SystemExit(f"нет кадров Flow {prefix}_*.jpg в {FLOW}")
    return rng.choice(pool)


def full(path: Path, cy: float, rng: random.Random | None = None) -> Image.Image:
    """Фото во весь слайд. 19.11: у каждой карусели свой кадр — наезд 1.00–1.06 со сдвигом (иначе при 5 кадрах
    на слайд в 200 оригиналах сотни одинаковых слайдов)."""
    src = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    if rng is not None:
        w, h = src.size
        z = rng.uniform(1.0, 1.06)
        cw, ch = w / z, h / z
        x0, y0 = rng.uniform(0, w - cw), rng.uniform(0, h - ch)
        src = src.resize((w, h), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))
    src = E.uniq_photo(src)
    return ImageOps.fit(src, (W, H), Image.Resampling.LANCZOS, centering=(0.5, cy)).convert("RGBA")


def shadow_of(box: tuple, radius: int, im: Image.Image, blur: int = 12, alpha: int = 70, dy: int = 8) -> None:
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + dy, box[2], box[3] + dy), radius, fill=(0, 0, 0, alpha))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))


def plate_title(im: Image.Image, num: str, lines: list[str], top: int, px: int = 60) -> int:
    """Номер (красный) + ошибка (чёрный) на белой скруглённой плашке; → низ плашки."""
    if E.UNIQ is not None and (sh := E.UNIQ_LEVELS[E.UNIQ["level"]]["shift"]):
        top += E.UNIQ["rng"].randint(-sh, sh)
    top = max(top, 92)                                   # сдвиги не выводят плашку за верх безопасной рамки (86)
    f = R._load_font(px)
    lines = [f"{num} {lines[0]}"] + lines[1:]
    while max(f.getlength(s) for s in lines) > 640 and px > 40:
        px -= 2
        f = R._load_font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.2)
    tw = max(f.getlength(s) for s in lines)
    padx, pady = 30, 20
    box = (round(W / 2 - tw / 2 - padx), top, round(W / 2 + tw / 2 + padx),
           top + adv * (len(lines) - 1) + asc + desc + 2 * pady)
    if bad := check_box(W, H, box):
        raise SystemExit(f"плашка вне безопасной рамки {box}: {bad}")
    shadow_of(box, 24, im)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, 24, fill=(255, 255, 255, 250))
    for i, s in enumerate(lines):
        x = W / 2 - f.getlength(s) / 2
        y = top + pady + i * adv + asc
        if i == 0:
            d.text((x, y), num, font=f, anchor="ls", fill=RED)
            x += f.getlength(num + " ")
            s = s[len(num) + 1:]
        d.text((x, y), s, font=f, anchor="ls", fill=(20, 20, 20, 255))
    return box[3]


def mistake(im: Image.Image, k: int, top: int = 110, rng: random.Random | None = None) -> None:
    num, title, expl = TEXTS[k]
    if rng is not None:
        top += rng.randint(-14, 22)
    y = plate_title(im, num, title, top)
    E.place_text(im, expl, 44, W // 2, y + 22, k)


def collage3(rng: random.Random) -> Image.Image:
    im = E.soft_bg(rng)
    # одна ванная = одна «цепочка»: s3a_<n>, s3b_<n>, s3c_<n> (b и c — правки кадра a, юзер 19.11)
    chain = lambda f: f.stem.split("_")[1]                                  # noqa: E731
    by = {k: defaultdict(list) for k in ("s3a", "s3b", "s3c")}
    for k in by:
        for f in flow_pool(k):
            by[k][chain(f)].append(f)
    ok = sorted(set(by["s3a"]) & set(by["s3b"]) & set(by["s3c"]))
    if not ok:
        raise SystemExit("нет полной цепочки s3a_<n> + s3b_<n> + s3c_<n>")
    n = rng.choice(ok)
    picks = [rng.choice(by[k][n]) for k in ("s3a", "s3b", "s3c")]
    cards = []
    for p in picks:
        cards.append(E.framed(p, (380, 507), 0.5))
    xs, ys = [205, 540, 875], [890, 950, 890]
    order = [0, 2, 1]                                     # середина — поверх
    for i in order:
        E.put(im, cards[i], xs[i] + rng.randint(-10, 10), ys[i] + rng.randint(-12, 12), 507, rng, rot=3)
    mistake(im, 3, rng=rng)
    return im


def slide5(rng: random.Random) -> Image.Image:
    im = E.soft_bg(rng)
    b, by = rng.choice(BOTH)
    a, ay = rng.choice(APPLY)
    both = flow("s5", rng) if flow_pool("s5") else frame(b, rng)      # 19.11: свои кадры Flow, если есть
    by = 0.5 if flow_pool("s5") else by
    E.put(im, E.framed(both, (520, 693), by), 330 + rng.randint(-10, 10), 900 + rng.randint(-10, 10), 693, rng, rot=3)
    E.put(im, E.framed(frame(a, rng), (420, 560), ay), 790 + rng.randint(-10, 10), 960 + rng.randint(-12, 12), 560, rng, rot=4)
    main, sub = TEXTS[5]
    box = E.place_text(im, main, 58, W // 2 + rng.randint(-8, 8), 100 + rng.randint(-4, 8), 5)
    E.place_text(im, sub, 40, W // 2, box[3] + 18, 5)
    return im


def carousel(rng: random.Random) -> list[Image.Image]:
    k1, c1 = rng.choice(S1)
    own = bool(flow_pool("s1"))
    s1 = full(flow("s1", rng), 0.45, rng) if own else full(frame(k1, rng), c1, rng)
    lines = TEXTS[1]
    px = 64
    top = (96 + rng.randint(0, 14)) if own else         round(H * 0.78) - 4 - round(px * 1.18) * (len(lines) - 1) - px - rng.randint(0, 40)
    E.place_text(s1, lines, px, W // 2 + rng.randint(-10, 10), top, 1)
    s2 = full(flow("s2", rng), 0.5, rng)
    mistake(s2, 2, rng=rng)
    s3 = collage3(rng)
    s4 = full(flow("s4", rng), 0.5, rng)
    mistake(s4, 4, rng=rng)
    s5 = slide5(rng)
    k6, c6 = rng.choice(S6)
    s6 = full(flow("s6", rng), 0.55, rng) if flow_pool("s6") else full(frame(k6, rng), c6, rng)
    main, sub = TEXTS[6]
    box = E.place_text(s6, main, 64, W // 2 + rng.randint(-8, 8), 110 + rng.randint(-4, 10), 6)
    E.place_text(s6, sub, 42, W // 2, box[3] + 20, 6)
    return [s1, s2, s3, s4, s5, s6]


LEVELS = ("orig", "uniq_min", "uniq_max")


def out_dirs(n: int) -> dict[str, Path]:
    return {lv: ROOT / "output" / f"essenherb_{ID}_{lv}_{n}" for lv in LEVELS}


def set_uniq(lv: str, seed: int, n: int) -> None:
    E.UNIQ = None if lv == "orig" else dict(level=lv.split("_")[1], rng=random.Random(f"{seed}-{n}-{lv}"))


def render_one(n: int, seed: int, total: int) -> None:
    for lv, d in out_dirs(total).items():
        d.mkdir(parents=True, exist_ok=True)
        set_uniq(lv, seed, n)
        for k, im in enumerate(carousel(random.Random(seed * 1000 + n)), 1):
            E.uniq_save(im, d / f"sort_{k}_{n}_{ID}.jpg")
    E.UNIQ = None


def batch_worker(total: int, seed: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / f"{ID}_{total}_{seed}")
    prog = Progress("build_essenherb_1644.py")
    made = 0
    for n in (range(total, 0, -1) if reverse else range(1, total + 1)):
        if not cl.take(f"c{n}"):
            continue
        try:
            render_one(n, seed, total)
        except BaseException:
            cl.drop(f"c{n}")
            raise
        cl.done(f"c{n}")
        made += 1
        prog(f"ESSENHERB {ID}: карусели (оригинал + 2 уником)", len(list(cl.d.glob("*.done"))), total)
    prog.close()
    return made


def _bw(args):
    return batch_worker(*args)


def dedupe(total: int, seed: int) -> None:
    """Слайды-дубли (md5 после очистки метаданных) → пересобрать со сдвигом текста на пару px."""
    from strip_jpeg_meta import strip
    for lv, d in out_dirs(total).items():
        md5 = lambda f: hashlib.md5(strip(f.read_bytes())).hexdigest()   # noqa: E731
        g = defaultdict(list)
        for f in d.glob("*.jpg"):
            g[md5(f)].append(f)
        seen = set(g)
        redo = [f for v in g.values() for f in sorted(v, key=lambda f: int(f.name.split("_")[2]))[1:]]
        for f in redo:
            k, n = int(f.name.split("_")[1]), int(f.name.split("_")[2])
            for dy in (2, 4, 6, 8, 10, 12, 14, 16):
                E.NUDGE.clear()
                E.NUDGE[k] = dy
                set_uniq(lv, seed, n)
                im = carousel(random.Random(seed * 1000 + n))[k - 1]
                tmp = f.with_name("dd.jpg")
                E.uniq_save(im, tmp)
                if (h := md5(tmp)) not in seen:
                    tmp.replace(f)
                    seen.add(h)
                    break
                tmp.unlink()
            else:
                print("не вышло:", f.name)
        E.NUDGE.clear()
        E.UNIQ = None
        print(f"{d.name}: пересобрано {len(redo)}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--seed", type=int, default=16440)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--dedupe", type=int, default=0)
    a = ap.parse_args()
    if a.dedupe:
        dedupe(a.dedupe, a.seed)
        return 0
    if a.batch:
        if a.jobs > 1:
            from multiprocessing import Pool
            with Pool(a.jobs) as pool:
                made = sum(pool.map(_bw, [(a.batch, a.seed, a.reverse)] * a.jobs))
        else:
            made = batch_worker(a.batch, a.seed, a.reverse)
        print(f"эта машина собрала {made}; папки: " + ", ".join(str(d) for d in out_dirs(a.batch).values()))
        return 0
    n = a.test or 3
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(1, n + 1):
        sl = carousel(random.Random(a.seed * 1000 + i))
        for k, im in enumerate(sl, 1):
            im.convert("RGB").save(out / f"sort_{k}_{i}_{ID}.jpg", quality=94)
        rows.append(sl)
    S = Image.new("RGB", (300 * 6, 400 * len(rows)), "white")
    for r, sl in enumerate(rows):
        for k, im in enumerate(sl):
            S.paste(im.convert("RGB").resize((300, 400), Image.Resampling.LANCZOS), (300 * k, 400 * r))
    S.save(WORK / "_test.jpg", quality=88)
    print(WORK / "_test.jpg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
