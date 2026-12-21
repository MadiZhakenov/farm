#!/usr/bin/env python3
"""POST-2172 DateMyAge «What I learned after losing my husband at 56» — 500 каруселей 3:4 × 6 слайдов (10.12).

ТЗ: «500 каруселей с разными визуалами (сейчас много банов за неориг); текста для уника тоже можно видоизменять».
Тексты — бриф DateMyAge «Lessons I've learned»: A — дословно, B/C — пересказ (output/_work/2172/TEXTS_2172.md).
Фото — 24 кадра Flow (4 сцены на слайд): downloads/2172/flow/<слайд><a-d>_*.jpg; слайд 5 — белый экран ноутбука,
на него перспективой ставится экран сайта (downloads/2172/site, как в 2149).

Разный визуал в каждой карусели: своё сочетание сцен (равномерно), версия текста на каждом слайде (A/B/C),
шрифт (TikTok Sans / Inter), зеркало, кроп ≤ 1,15, цвет/яркость/зерно, сдвиг текста. Потом pub_booster.py.
Текст: заголовок жирный + абзац, белый с мягкой тенью (бриф), по центру, в безопасной рамке 3:4 (x 180–900,
y 6–78 %); на обложке — внизу на груди (лицо не закрываем), на слайде 5 — над экраном ноутбука.

  python build_2172_datemyage.py --test            # 4 карусели → output/_work/2172/test
  python build_2172_datemyage.py --carousels 500   # → output/2172_datemyage_carousel_500 (после PUB)
"""
from __future__ import annotations

import argparse
import itertools
import random
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2149_datemyage as B49  # noqa: E402  (screen_quad / warp_site — экран ноутбука)
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2172"
W, H = 1080, 1440
D = ROOT / "downloads" / ID
FLOW, SITE = D / "flow", D / "site"
WORK = ROOT / "output" / "_work" / ID
IMG = (".png", ".jpg", ".jpeg", ".webp")
X0, X1, Y0, Y1 = 180, 900, round(H * 0.06) + 6, round(H * 0.78) - 6
TT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
FONTS = [  # (заголовок, абзац)
    (TT / "TikTokSans16pt-Bold.ttf", TT / "TikTokSans16pt-SemiBold.ttf"),
    (ROOT / "fonts" / "inter" / "Inter-Bold.ttf", ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"),
]
_FC: dict = {}


def font(path: Path, px: int) -> ImageFont.FreeTypeFont:
    k = (str(path), px)
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(path), px)
    return _FC[k]


# ---------------- тексты ----------------
def texts() -> dict[int, list[tuple[str, str]]]:
    """TEXTS_2172.md → {слайд: [(заголовок, абзац) для A, B, C]}; слайд 1 — только заголовок."""
    src = (WORK / "TEXTS_2172.md").read_text(encoding="utf-8")
    out: dict[int, list[tuple[str, str]]] = {}
    for blk in re.split(r"\n## ", src)[1:]:
        k = int(blk.split()[0])
        vs = re.findall(r"^([ABC]): (.+?)(?:\n   (.+?))?$", blk, re.M)
        out[k] = [(h.strip(), (b or "").strip()) for _, h, b in vs]
        assert len(out[k]) == 3, (k, out[k])
    assert sorted(out) == [1, 2, 3, 4, 5, 6]
    return out


TX = texts()
KEEP = ("DateMyAge", "Mom,", "Dad would", "two years", "every single evening", "after he died", "look forward to",
        "someone to share", "out loud", "the radio", "a voice", "the funeral", "my day", "the evenings", "lost someone")
WEAK = {"i", "a", "the", "my", "to", "and", "of", "in", "at", "on", "for", "so", "is", "was", "an", "or", "but",
        "with", "be", "he", "she", "we", "it", "that", "just", "had", "if", "when", "than", "as", "you",
        "there", "there's", "i'd", "i'll", "didn't", "don't", "isn't", "aren't", "not", "who", "what", "from",
        "into", "after", "about", "still", "never", "every", "someone"}
NB = " "


_WRAP: dict = {}


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Кэш: тексты и кегли повторяются во всей партии."""
    key = (text, f.path, f.size, width)
    if key not in _WRAP:
        _WRAP[key] = _wrap(text, f, width)
    return _WRAP[key]


def _wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Переносы по смыслу (как 2149): строка не кончается служебным словом, лучше рвать после точки/запятой,
    устойчивые сочетания не рвём, строки по ширине ровные."""
    t = text
    for k in KEEP:
        t = t.replace(k, k.replace(" ", NB))
    words = t.split(" ")
    n = len(words)

    _lw: dict = {}

    def lw(s: str) -> float:
        if s not in _lw:
            _lw[s] = f.getlength(s.replace(NB, " "))
        return _lw[s]

    def pen(j: int) -> float:
        last = words[j - 1]
        core = last.strip(".,!?”“\"’").lower().replace("’", "'")
        c = 0.0
        if core in WEAK:
            c += 4
        if re.fullmatch(r"\d+\.", last):                  # «4.» — номер урока от заголовка не отрываем
            c += 20
        if last.startswith(("“", "\"")) and not last.endswith(("”", "\"")):
            c += 4
        if last[-1] in ".?!":
            c -= 3
        elif last[-1] in ",”:":
            c -= 1.5
        return c

    best_all = None
    for L in range(1, n + 1):
        best = {0: (0.0, [])}
        for _ in range(L):
            nxt = {}
            for i, (cost, cuts) in best.items():
                for j in range(i + 1, n + 1):
                    w = lw(" ".join(words[i:j]))
                    if w > width:
                        break
                    c = cost + (pen(j) if j < n else 0) + ((width - w) / width) ** 2 * 2.5
                    if j not in nxt or c < nxt[j][0]:
                        nxt[j] = (c, cuts + [j])
            best = nxt
        if n in best:
            c = best[n][0] + 1.4 * L
            if best_all is None or c < best_all[0]:
                best_all = (c, best[n][1], L)
            if L >= best_all[2] + 2:
                break
    cuts = [0] + best_all[1]
    return [" ".join(words[a:b]).replace(NB, " ") for a, b in zip(cuts, cuts[1:])]


def block(head: str, body: str, fam: int, hp: int, bp: int, width: int) -> tuple[Image.Image, int]:
    """Слой текста (заголовок + абзац) шириной W, верх = 0; возвращает слой и высоту."""
    fh, fb = font(FONTS[fam][0], hp), font(FONTS[fam][1], bp)
    hl, bl = wrap(head, fh, width), (wrap(body, fb, width) if body else [])
    ha, ba = round(hp * 1.14), round(bp * 1.27)
    gap = round(bp * 0.75) if bl else 0
    hgt = len(hl) * ha + gap + len(bl) * ba
    lay = Image.new("RGBA", (W, hgt + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    y = 0
    for ln in hl:
        d.text((W / 2, y + ha * 0.82), ln, font=fh, anchor="ms", fill=(255, 255, 255, 255))
        y += ha
    y += gap
    for ln in bl:
        d.text((W / 2, y + ba * 0.8), ln, font=fb, anchor="ms", fill=(255, 255, 255, 255))
        y += ba
    return lay, hgt


def put(im: Image.Image, head: str, body: str, fam: int, top: int | None, bottom: int | None, max_h: int,
        hp: int, bp: int, rng: random.Random, min_bp: int = 30) -> tuple:
    """Ставит блок: от top вниз или до bottom вверх; кегль уменьшается, пока блок не влезет в max_h."""
    while True:
        lay, hgt = block(head, body, fam, hp, bp, X1 - X0 - 10)
        if hgt <= max_h:
            break
        if bp <= min_bp:
            raise RuntimeError(f"текст не влез: {hgt} > {max_h}")
        hp, bp = hp - 2, bp - 1
    y = top if top is not None else bottom - hgt
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(lay, (0, y))
    box = canvas.getbbox()
    if bad := check_box(W, H, box):
        raise SystemExit(f"текст вне безопасной зоны {box}: {bad}")
    x0, y0, x1, y1 = box                                    # тени и ореол — только в окне вокруг текста (быстро)
    M_ = 90
    cx0, cy0, cx1, cy1 = max(0, x0 - M_), max(0, y0 - M_), min(W, x1 + M_), min(H, y1 + M_)
    crop = canvas.crop((cx0, cy0, cx1, cy1))
    reg = im.crop((cx0, cy0, cx1, cy1))
    lum = float(np.asarray(im.convert("L").crop((x0 - 20, max(0, y0 - 20), x1 + 20, y1 + 20))).mean())
    if lum > 120:                                           # светлый фон под текстом → мягкий тёмный ореол
        a = crop.getchannel("A").filter(ImageFilter.GaussianBlur(26))
        k = min(0.55, 0.18 + (lum - 120) / 135 * 0.4) * 3.2
        halo = Image.new("RGBA", crop.size, (0, 0, 0, 0))
        halo.putalpha(a.point(lambda v: min(255, int(v * k))))
        reg.alpha_composite(halo)
    op = rng.uniform(0.55, 0.7)
    reg.alpha_composite(add_shadow(crop, blur=rng.uniform(8, 12), opacity=op, offset=(0, 2), grow=4, pad=0))
    reg.alpha_composite(add_shadow(crop, blur=2.2, opacity=0.75, offset=(0, 2), grow=1, pad=0))
    im.paste(reg, (cx0, cy0))
    return box


# ---------------- экран ноутбука ----------------
def screen_quad(im: Image.Image) -> np.ndarray | None:
    """Белый экран ноутбука → 4 угла (лв, пв, пн, лн). Края экрана во Flow уходят в голубой/серый, поэтому порог
    считается между яркостью экрана и тёмной рамкой вокруг (а не «почти белый»): маска — вся область внутри рамки.
    Углы: крайние точки контура по x±y, затем каждая сторона — прямая по точкам контура (fitLine), углы — пересечения."""
    import cv2
    from scipy import ndimage
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    core = B49._screen_mask(a)
    if core is None:
        return None
    lum = a.mean(2)
    ys, xs = np.nonzero(core)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    pad = 40
    ring = np.zeros_like(core)
    ring[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad] = True
    ring &= ~ndimage.binary_dilation(core, iterations=6)
    thr = (np.median(lum[core]) + np.percentile(lum[ring], 20)) / 2
    m = ndimage.binary_opening(lum > thr, iterations=2)
    lab, _ = ndimage.label(m)
    ids = np.unique(lab[core])
    ids = ids[ids > 0]
    if not len(ids):
        return None
    k = max(ids, key=lambda i: int((lab[core] == i).sum()))
    m = ndimage.binary_fill_holes(lab == k)
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    P = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(np.float32) + 0.5
    sm, df = P.sum(1), P[:, 0] - P[:, 1]
    q = np.array([P[np.argmin(sm)], P[np.argmax(df)], P[np.argmax(sm)], P[np.argmin(df)]], np.float32)
    lines = []
    for i in range(4):
        p0, p1 = q[i], q[(i + 1) % 4]
        v = p1 - p0
        L = float(np.linalg.norm(v))
        v /= L
        nrm = np.array([-v[1], v[0]])
        t = (P - p0) @ v
        dist = np.abs((P - p0) @ nrm)
        sel = P[(dist < 6) & (t > 0.15 * L) & (t < 0.85 * L)]
        if len(sel) < 20:
            return None
        vx, vy, lx, ly = cv2.fitLine(sel, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.array([lx, ly]), np.array([vx, vy])))
    out = []
    for i in range(4):
        (pa, va), (pb, vb) = lines[i - 1], lines[i]
        t = np.linalg.solve(np.array([va, -vb]).T, pb - pa)
        out.append(pa + va * t[0])
    q = np.array(out, np.float32)
    ctr = q.mean(0)
    return ctr + (q - ctr) * (1 + 1.0 / max(1.0, np.linalg.norm(q[1] - q[0]) / 2))


def warp_site(im: Image.Image, shot: Path, q: np.ndarray) -> Image.Image:
    """Сайт на экран по найденным углам: тот же рендер, что в 2149 (перспектива 3×, белый = цвет экрана, зерно)."""
    old = B49.screen_quad
    B49.screen_quad = lambda _im: q
    try:
        return B49.warp_site(im, shot)
    finally:
        B49.screen_quad = old


# ---------------- фото ----------------
def pool(k: int) -> list[Path]:
    return sorted(p for p in FLOW.glob(f"{k}[a-z]_*") if p.suffix.lower() in IMG)


def bg(p: Path, rng: random.Random, mirror: bool, top: bool = False) -> Image.Image:
    """Только геометрия: зеркало, кроп ≤ 1,15 (зум каруселей ≤ 1,6); top — окно у верхнего края (экран ниже)."""
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    if mirror:
        im = ImageOps.mirror(im)
    z = rng.uniform(1.06, 1.15) if top else rng.uniform(1.0, 1.15)
    im = ImageOps.fit(im, (W, H), Image.Resampling.LANCZOS)
    cw, ch = W / z, H / z
    x0, y0 = rng.uniform(0, W - cw), (rng.uniform(0, 0.15) if top else rng.uniform(0, 1)) * (H - ch)
    return im.resize((W, H), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))


def grade(im: Image.Image, rng: random.Random) -> Image.Image:
    """Цвет/яркость/тёплость/зерно — у каждой карусели свои."""
    im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.96, 1.04))
    im = ImageEnhance.Color(im).enhance(rng.uniform(0.93, 1.07))
    a = np.asarray(im).astype(np.float32)
    warm = rng.uniform(-0.03, 0.03)
    a[..., 0] *= 1 + warm
    a[..., 2] *= 1 - warm
    a += np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(1.5, 3.5), a.shape)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8)).convert("RGBA")


def carousel(frames: list[Path], site: Path | None, rng: random.Random, vers: list[int], fam: int) -> list[Image.Image]:
    shift = rng.randint(0, 36)
    out = []
    for k, f in enumerate(frames, 1):
        im = bg(f, rng, k != 5 and rng.random() < 0.5, top=k == 5)
        q = screen_quad(im) if k == 5 else None              # экран ищем до цветокоррекции
        if k == 5 and site is not None and q is not None:
            im = warp_site(im, site, q)
        im = grade(im, rng)
        head, body = TX[k][vers[k - 1]]
        if k == 1:                                           # обложка: внизу на груди, лицо — верхняя половина
            put(im, head, "", fam, None, Y1 - rng.randint(0, 30), round(H * 0.24), 70, 40, rng)
        elif k == 5:                                         # над экраном ноутбука
            if q is None:
                raise RuntimeError(f"экран ноутбука не найден: {f.name}")
            scr_top = int(q[:, 1].min()) if q is not None else round(H * 0.42)
            top = Y0
            order = [vers[4]] + sorted({0, 1, 2} - {vers[4]}, key=lambda v: len(TX[5][v][1]))
            for v in order:                                  # не влез над высоким экраном → более короткая версия
                try:
                    put(im, *TX[5][v], fam, top, None, scr_top - 40 - top, 52, 37, rng, min_bp=25)
                    break
                except RuntimeError:
                    if v == order[-1]:
                        raise
        else:
            top = Y0 + shift
            put(im, head, body, fam, top, None, round(H * 0.47) - top, 56, 38, rng)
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
    return [[pools[i][v] for i, v in enumerate(c)] for c in out]


def one(args) -> int:
    n, frames, site, out, seed = args
    rng = random.Random(seed * 1000 + n)
    vers = [rng.randrange(3) for _ in range(6)]
    fam = rng.randrange(len(FONTS))
    for k, im in enumerate(carousel(frames, site, rng, vers, fam), 1):
        im.convert("RGB").save(out / f"sort_{k}_{n}_{ID}.jpg", quality=94)
    return n


def build(total: int, out: Path, seed: int, jobs: int, test: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    sites = sorted(p for p in SITE.glob("*") if p.suffix.lower() in IMG)
    cs = combos(total, seed)
    if test:                                                 # тест: все 4 сцены каждого слайда по разу
        cs = [[pool(k)[(n + k) % len(pool(k))] for k in range(1, 7)] for n in range(total)]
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
        t = WORK / "test"
        for f in t.glob("*.jpg"):
            f.unlink()
        build(4, t, 2172, 4, test=True)
    if a.carousels:
        raw = WORK / f"raw_{a.carousels}"
        build(a.carousels, raw, 21720, 14)
        dest = ROOT / "output" / f"{ID}_datemyage_carousel_{a.carousels}"
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
