#!/usr/bin/env python3
"""2149 DateMyAge — «Lessons I've learned»: 300 каруселей 3:4 по 6 слайдов, текст ТЗ дословно (09.12).

Слайды: обложка (женщина 56, одна в кадре) → Тишина (радио) → Привычка (две кружки) → Маленький шаг (помидоры) →
DateMyAge (ноутбук: белый экран → скрин сайта от клиента) → Финал (питомец на коленях).
Фоны — кадры Flow: downloads/2149/flow (s1a_*, s1b_*, s1c_*, s2_* … s5_*, s6a_*, s6b_* или папки с такими именами).
Скрины сайта: downloads/2149/site/*.png|jpg (только от клиента — реальные профили брать нельзя).
Текст — белый, без обводки, с мягкой тенью (бриф), по центру, в безопасной рамке 3:4 (x 180–900, y 6–78 %),
переносы по смыслу. Разнообразие: сочетание кадров, лёгкий кроп ≤ 1,08, общий сдвиг текста. Потом pub_booster.py.

  python build_2149_datemyage.py --test          # 3 карусели → output/_work/2149/test
  python build_2149_datemyage.py --carousels 300
"""
from __future__ import annotations

import argparse
import itertools
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import renderer as R  # noqa: E402
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2149"
W, H = 1080, 1440
D = ROOT / "downloads" / "2149"
FLOW, SITE = D / "flow", D / "site"
WORK = ROOT / "output" / "_work" / "2149"
IMG = (".png", ".jpg", ".jpeg", ".webp")

TEXT = [  # ТЗ дословно
    "pov you’re 56 and nobody warned you how long the evenings would feel after losing your husband",
    "you start leaving the radio on while you make dinner. one night the DJ says “see you tomorrow” and you "
    "realize you’ve been looking forward to hearing him say it.",
    "you still reach for two mugs in the morning. some days you put one back. some days you make the second coffee "
    "anyway and take it out to the porch.",
    "your sister asks what you miss most. you tell her it’s having someone to tell the little things to. like how "
    "the tomatoes finally came in.",
    "you open DateMyAge and notice someone your age grows tomatoes too. your first message is “okay, how do you "
    "keep the squirrels out?”",
    "the next evening, the squirrels get two more tomatoes. this time you take a photo. you already know who you’re "
    "sending it to.",
]
KEEP = ("nobody warned you", "how long", "the little things to.", "like how", "your first message is", "looking forward", "see you tomorrow", "first message", "two mugs in the morning", "DateMyAge", "two mugs", "the little things", "your age", "the squirrels",
        "the porch", "two more tomatoes", "take a photo")
WEAK = {"i", "a", "the", "my", "to", "and", "of", "in", "at", "on", "for", "so", "is", "was", "an", "or", "but",
        "with", "be", "your", "he", "she", "we", "it", "that", "just", "had", "if", "when", "than", "as", "you",
        "how", "who", "what", "one", "some", "two", "it’s", "you’re", "you’ve", "like", "is",
        "are", "the next", "this", "your first", "get", "came", "make"}
NB = " "
POOLS = {1: ("s1a", "s1b", "s1c"), 2: ("s2",), 3: ("s3",), 4: ("s4",), 5: ("s5",), 6: ("s6a", "s6b", "s6")}


def pool(k: int) -> list[Path]:
    out = []
    for pre in POOLS[k]:
        out += [p for p in FLOW.glob(f"{pre}_*") if p.suffix.lower() in IMG]
        if (FLOW / pre).is_dir():
            out += [p for p in (FLOW / pre).glob("*") if p.suffix.lower() in IMG]
    return sorted(set(out))


# ---------------- текст ----------------
def lw(line: str, px: int) -> float:
    return R._load_font(px).getlength(line.replace(NB, " "))


def wrap(text: str, px: int, width: int) -> list[str]:
    """Переносы по смыслу: меньше строк; строка не кончается служебным словом и открытой кавычкой; устойчивые
    сочетания не рвём; разрыв после точки/запятой и перед кавычкой — лучше; строки по ширине ровные."""
    t = text
    for k in KEEP:
        t = t.replace(k, k.replace(" ", NB))
    words = t.split(" ")
    n = len(words)

    def pen(j: int) -> float:
        last = words[j - 1]
        core = last.strip(".,!?”“\"").lower()
        c = 0.0
        if core in WEAK:
            c += 4
        if last.startswith("“") and not last.endswith("”"):
            c += 4
        if last[-1] in ".?!":
            c -= 3
        elif last[-1] in ",”":
            c -= 1.5
        if words[j].startswith("“"):
            c -= 1.5
        return c
    def inquote(j: int) -> bool:                         # разрыв внутри кавычек
        opened = sum(w.count("“") for w in words[:j])
        closed = sum(w.count("”") for w in words[:j])
        return opened > closed

    best_all = None
    for L in range(1, n + 1):
        best = {0: (0.0, [])}
        for _ in range(L):
            nxt = {}
            for i, (cost, cuts) in best.items():
                for j in range(i + 1, n + 1):
                    w = lw(" ".join(words[i:j]), px)
                    if w > width:
                        break
                    c = cost + ((pen(j) + (1.5 if inquote(j) else 0)) if j < n else 0) + ((width - w) / width) ** 2 * 2
                    if j not in nxt or c < nxt[j][0]:
                        nxt[j] = (c, cuts + [j])
            best = nxt
        if n in best:
            c = best[n][0] + 1.6 * L                     # лишняя строка — можно, если переносы по смыслу лучше
            if best_all is None or c < best_all[0]:
                best_all = (c, best[n][1], L)
            if L >= best_all[2] + 2:
                break
    if best_all:
        cuts = [0] + best_all[1]
        return [" ".join(words[a:b]).replace(NB, " ") for a, b in zip(cuts, cuts[1:])]
    return [text]


def text_layer(lines: list[str], px: int, cx: int, top: int) -> tuple[Image.Image, tuple]:
    f = R._load_font(px)
    asc, _ = f.getmetrics()
    adv = round(px * 1.24)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, ln in enumerate(lines):
        d.text((cx - f.getlength(ln) / 2, top + i * adv + asc), ln, font=f, anchor="ls", fill=(255, 255, 255, 255))
    return lay, lay.getbbox()


def put_text(im: Image.Image, text: str, px: int, cy: int, rng: random.Random) -> tuple:
    """Блок текста по центру cy, в рамке x 180–900 / y 6–78 %; белый + мягкая тень (две: узкая и широкая)."""
    while True:
        lines = wrap(text, px, 700)
        lay, box = text_layer(lines, px, W // 2, 0)
        hgt = box[3] - box[1]
        if hgt <= H * 0.6 or px <= 36:
            break
        px -= 2
    top = cy - hgt // 2 - box[1]
    top += max(0, 92 - (top + box[1])) - max(0, (top + box[3]) - round(H * 0.78) + 6)
    lay, box = text_layer(lines, px, W // 2, top)
    if bad := check_box(W, H, box):
        raise SystemExit(f"текст вне безопасной зоны {box}: {bad}")
    im.alpha_composite(add_shadow(lay, blur=10, opacity=0.6, offset=(0, 2), grow=4, pad=0))
    im.alpha_composite(add_shadow(lay, blur=2.5, opacity=0.7, offset=(0, 2), grow=1, pad=0))
    return box


# ---------------- экран ноутбука (5-й слайд) ----------------
def _screen_mask(a: np.ndarray) -> np.ndarray | None:
    from scipy import ndimage
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    m = ((b > 190) & (b - r > 22) & (g > 165)) | ((r > 232) & (g > 232) & (b > 232))
    m = ndimage.binary_opening(m, iterations=3)
    m = ndimage.binary_fill_holes(m)
    lab, n = ndimage.label(m)
    if not n:
        return None
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    k = int(np.argmax(sizes)) + 1
    return (lab == k) if sizes[k - 1] >= m.size * 0.05 else None


def screen_quad(im: Image.Image) -> np.ndarray | None:
    """Пустой экран ноутбука (во Flow светло-голубой/белый) → 4 угла (лв, пв, пн, лн) с точностью до долей пикселя:
    грубый четырёхугольник по контуру, затем каждая сторона — прямая по точкам края (fitLine), углы — пересечения."""
    import cv2
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    m = _screen_mask(a)
    if m is None:
        return None
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    hull = cv2.convexHull(c)
    for eps in (0.01, 0.02, 0.03, 0.05):
        ap = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(ap) == 4:
            break
    else:
        return None
    pts = ap.reshape(4, 2).astype(np.float32)
    s_, d_ = pts.sum(1), pts[:, 0] - pts[:, 1]
    q = np.array([pts[np.argmin(s_)], pts[np.argmax(d_)], pts[np.argmax(s_)], pts[np.argmin(d_)]], np.float32)
    P = c.reshape(-1, 2).astype(np.float32) + 0.5          # центр пикселя
    lines = []
    for i in range(4):
        p0, p1 = q[i], q[(i + 1) % 4]
        v = p1 - p0
        L = float(np.linalg.norm(v))
        v /= L
        nrm = np.array([-v[1], v[0]])
        t = (P - p0) @ v
        dist = np.abs((P - p0) @ nrm)
        sel = P[(dist < 4) & (t > 0.12 * L) & (t < 0.88 * L)]
        if len(sel) < 10:
            return q
        vx, vy, x0, y0 = cv2.fitLine(sel, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.array([x0, y0]), np.array([vx, vy])))
    out = []
    for i in range(4):                                     # угол i = пересечение сторон (i-1) и i
        (pa, va), (pb, vb) = lines[i - 1], lines[i]
        A = np.array([va, -vb]).T
        t = np.linalg.solve(A, pb - pa)
        out.append(pa + va * t[0])
    q = np.array(out, np.float32)
    ctr = q.mean(0)
    return ctr + (q - ctr) * (1 + 1.0 / max(1.0, np.linalg.norm(q[1] - q[0]) / 2))   # +1 px наружу: без каёмки


def warp_site(im: Image.Image, shot: Path) -> Image.Image:
    """Скрин экрана (меню macOS + Safari + сайт) → на экран ноутбука по 4 точным углам (перспектива), рендер с
    запасом 3× и уменьшением — без лесенки; белый скрина = цвет пустого экрана на кадре, градиент яркости экрана
    сохраняется, лёгкие уровни черного (свет комнаты), зерно и мягкость как у фото."""
    import cv2
    q = screen_quad(im)
    if q is None:
        return im
    base = np.asarray(im.convert("RGB")).astype(np.float32)
    Hh, Ww = base.shape[:2]
    x0, y0 = np.maximum(np.floor(q.min(0)).astype(int) - 4, 0)
    x1, y1 = np.minimum(np.ceil(q.max(0)).astype(int) + 4, [Ww, Hh])
    S = 3
    ql = (q - [x0, y0]) * S
    src = Image.open(shot).convert("RGB")
    tw = int(np.linalg.norm(ql[1] - ql[0]) * 1.1)
    src = src.resize((tw, round(tw * src.height / src.width)), Image.Resampling.LANCZOS)
    sw, sh = src.size
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [sw, 0], [sw, sh], [0, sh]]), ql.astype(np.float32))
    big = cv2.warpPerspective(np.asarray(src), M, ((x1 - x0) * S, (y1 - y0) * S), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REPLICATE)
    bm = np.zeros(((y1 - y0) * S, (x1 - x0) * S), np.uint8)
    cv2.fillConvexPoly(bm, np.round(ql * 16).astype(np.int32), 255, lineType=cv2.LINE_AA, shift=4)
    C = cv2.resize(big, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    A = cv2.resize(bm, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    crop = base[y0:y1, x0:x1]
    inner = cv2.erode((A > 0.99).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    white = np.percentile(crop[inner], 75, axis=0)          # «белый» экрана на этом кадре
    lum = crop.mean(2)
    g = cv2.GaussianBlur(np.where(inner, lum, np.median(lum[inner])), (0, 0), 9)
    g = np.clip(g / np.percentile(g[inner], 75), 0.8, 1.1)[..., None]   # градиент яркости экрана
    white = np.minimum(white * 1.03, 252)
    black = np.array([14, 13, 14], np.float32)
    out = (black + (white - black) * C) * g
    out = cv2.GaussianBlur(out, (0, 0), 0.45)
    out += np.random.default_rng(int(q.sum())).normal(0, 2.2, out.shape).astype(np.float32)
    a3 = A[..., None]
    base[y0:y1, x0:x1] = crop * (1 - a3) + out * a3
    return Image.fromarray(base.clip(0, 255).astype(np.uint8))


# ---------------- сборка ----------------
def bg(p: Path, rng: random.Random) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    z = rng.uniform(1.0, 1.08)                               # лёгкий кроп ≤ 1,08 (зум каруселей ≤ 1,6)
    cw, ch = im.width / z, im.height / z
    x0, y0 = rng.uniform(0, im.width - cw), rng.uniform(0, im.height - ch)
    im = im.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch)))
    return ImageOps.fit(im, (W, H), Image.Resampling.LANCZOS).convert("RGBA")


def carousel(frames: list[Path], site: Path | None, rng: random.Random) -> list[Image.Image]:
    shift = rng.randint(-50, 50)                             # общий сдвиг текста по высоте на всю карусель
    out = []
    for k, f in enumerate(frames, 1):
        im = bg(f, rng)
        if k == 5 and site is not None:
            im = warp_site(im.convert("RGB"), site).convert("RGBA")
        # центр текста по высоте: лицо и экран ноутбука не закрываем (лицо — верхняя половина на 1-м и 2-м)
        cy = {1: 0.62, 2: 0.63, 3: 0.40, 4: 0.40, 5: 0.19, 6: 0.32}[k]
        put_text(im, TEXT[k - 1], 60 if k == 1 else 46, round(H * cy) + (shift if k != 5 else shift // 3), rng)
        out.append(im)
    return out


def combos(total: int, seed: int) -> list[list[Path]]:
    pools = [pool(k) for k in range(1, 7)]
    allc = list(itertools.product(*[range(len(p)) for p in pools]))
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
        if not allc:
            allc = list(itertools.product(*[range(len(p)) for p in pools]))
    return [[pools[i][v] for i, v in enumerate(c)] for c in out]


def one(args) -> int:
    n, frames, site, out, seed = args
    for k, im in enumerate(carousel(frames, site, random.Random(seed * 1000 + n)), 1):
        im.convert("RGB").save(out / f"sort_{k}_{n}_{ID}.jpg", quality=94)
    return n


def build(total: int, out: Path, seed: int, jobs: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    sites = sorted(p for p in SITE.glob("*") if p.suffix.lower() in IMG) if SITE.is_dir() else []
    cs = combos(total, seed)
    args = [(n, cs[n - 1], sites[n % len(sites)] if sites else None, out, seed) for n in range(1, total + 1)]
    with ProcessPoolExecutor(jobs) as ex:
        list(ex.map(one, args))
    print("карусели:", out, len(list(out.glob("*.jpg"))), "скринов сайта:", len(sites), flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--carousels", type=int, default=0)
    a = ap.parse_args()
    print("кадров по слайдам:", [len(pool(k)) for k in range(1, 7)], flush=True)
    if a.test:
        build(3, WORK / "test", 2149, 3)
    if a.carousels:
        raw = WORK / f"raw_{a.carousels}"
        build(a.carousels, raw, 21490, 12)
        dest = ROOT / "output" / f"{ID}_datemyage_carousel_{a.carousels}"
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
