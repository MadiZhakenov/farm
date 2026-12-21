#!/usr/bin/env python3
"""1646 Gains — «5 trading apps I'll never uninstall», 6 слайдов 3:4, 400 каруселей (2 папки по 200).

Референс @ivantradesss (downloads/gains_1646/ref): дорогой лайфстайл на айфон во весь слайд; на 2–6 сверху иконка
приложения, под ней белая плашка «N. App» (чёрный текст), ниже белая подпись с тонкой обводкой; обложка — фото и
крупный белый текст. Фоны — кадры Flow (downloads/gains_1646/flow/s1_…s6_…); на s6 белый экран телефона заменяется
кадром настоящего скринкаста Gains (downloads/gains_1646/screens). Иконки: App Store (Reddit, X, TradingView),
логотип Forex Factory, иконка Gains клиента.

  python build_1646_gains.py --test 3
  python build_1646_gains.py --batch 400 --jobs 14      # ноутбук: farm_jobs … --jobs 8 --reverse
"""
from __future__ import annotations

import argparse
import hashlib
import random
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_essenherb as E  # noqa: E402  (белый текст с обводкой + эмодзи, безопасная рамка, сохранение)
from core import renderer as R  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H = 1080, 1440
D = ROOT / "downloads" / "gains_1646"
FLOW, ICONS, SCREENS, REF = D / "flow", D / "icons", D / "screens", D / "ref"
WORK = ROOT / "output" / "_work" / "gains_1646"
ID = "1646"
PACK = 200

COVER = ["5 trading apps I'll", "never uninstall 📱"]
APPS = {   # слайд → (плашка, подпись по смыслу, иконка)
    2: ("5. Reddit", ["where i find trading", "discussions and ideas"], "reddit.png"),
    3: ("4. X", ["where i keep up", "with market news"], "x.png"),
    4: ("3. Forex Factory", ["where i check upcoming", "economic events"], "forexfactory_logo.png"),
    5: ("2. TradingView", ["where i study charts", "and plan my setups"], "tradingview.png"),
    6: ("1. Gains", ["where i actually do my trading.", "my favorite part of", "the routine lately 📈"],
        str(D / "src" / "gains logo.jpeg")),
}


def pool(k: int) -> list[Path]:
    fs = sorted(FLOW.glob(f"s{k}_*.jpg")) + sorted(FLOW.glob(f"s{k}_*.png"))
    if not fs and k == 6:                                  # пока нет кадра с телефоном — фон стола (s5)
        fs = sorted(FLOW.glob("s5_*.jpg"))
    return fs or [REF / f"slide{min(k, 5)}.jpg"]          # до кадров Flow — фон рефа (только для теста раскладки)


PLAN_P = WORK / "plan.json"
PLAN = __import__("json").loads(PLAN_P.read_text(encoding="utf-8")) if PLAN_P.exists() else None
CUR = {"n": None}                                          # номер карусели (для окна кадра из плана)


OVERLAY_ONLY = {"on": False}                               # план v3: только слои (иконка/плашка/подпись) на прозрачном


def full(path: Path, rng: random.Random, k: int | None = None) -> Image.Image:
    """Фон во весь слайд. План (plan_1646.py): у карусели n своё окно кадра с непохожим отпечатком; без плана —
    наезд 1.00–1.06 со сдвигом. Уником — через E.uniq_photo."""
    if OVERLAY_ONLY["on"]:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if PLAN and k is not None and CUR["n"] is not None:
        v = PLAN[str(k)][(CUR["n"] - 1) % len(PLAN[str(k)])]
        import torch
        import torch.nn.functional as TF
        src = ImageOps.fit(ImageOps.exif_transpose(Image.open(FLOW / v["file"])).convert("RGB"), (W, H),
                           Image.Resampling.LANCZOS)
        t = torch.tensor(np.asarray(src), dtype=torch.float32).permute(2, 0, 1)[None] / 255
        a = np.radians(v.get("rot", 0.0))
        cx, cy, sx, sy, asp = v["x0"] + v["w"] / 2, v["y0"] + v["h"] / 2, v["w"], v["h"], H / W
        th = torch.tensor([[[np.cos(a) * sx, np.sin(a) * sy * asp, cx * 2 - 1],
                            [-np.sin(a) * sx / asp, np.cos(a) * sy, cy * 2 - 1]]], dtype=torch.float32)
        grid = TF.affine_grid(th, (1, 3, H, W), align_corners=False)   # то же окно и поворот, что в plan_1646.py
        out = TF.grid_sample(t, grid, mode="bicubic", padding_mode="reflection", align_corners=False)
        arr = (out[0].permute(1, 2, 0).clamp(0, 1).numpy() * 255 + 0.5).astype(np.uint8)
        return E.uniq_photo(Image.fromarray(arr, "RGB")).convert("RGBA")
    src = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    src = ImageOps.fit(src, (W, H), Image.Resampling.LANCZOS)
    z = rng.uniform(1.0, 1.06)
    cw, ch = W / z, H / z
    x0, y0 = rng.uniform(0, W - cw), rng.uniform(0, H - ch)
    src = src.resize((W, H), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))
    return E.uniq_photo(src).convert("RGBA")


def screen_quad(a: np.ndarray) -> np.ndarray | None:
    """4 угла белого экрана телефона (TL TR BR BL) или None."""
    m = ((a.min(2) > 200) & (np.ptp(a, 2) < 30)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    cand = [i for i in range(1, n) if st[i, 3] > st[i, 2] * 1.3 and st[i, 4] > 0.01 * a.shape[0] * a.shape[1]]
    if not cand:
        return None
    k = max(cand, key=lambda i: st[i, 4])
    comp = (lab == k).astype(np.uint8) * 255
    cnt = max(cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
    pts = cnt.reshape(-1, 2).astype(np.float32)
    s, d = pts.sum(1), pts[:, 0] - pts[:, 1]
    q = np.float32([pts[s.argmin()], pts[d.argmax()], pts[s.argmax()], pts[d.argmin()]])
    c = q.mean(0)
    return c + (q - c) * 1.02


def put_screen(bg: Image.Image, art_path: Path) -> Image.Image:
    """Скринкаст Gains на белый экран телефона: перспектива по 4 углам, мягкий край, свет кадра."""
    a = np.asarray(bg.convert("RGB")).astype(np.float32)
    q = screen_quad(a.astype(np.int32))
    if q is None:
        return bg
    art = np.asarray(Image.open(art_path).convert("RGB")).astype(np.float32)
    sh, sw = art.shape[:2]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [sw, 0], [sw, sh], [0, sh]]), q)
    h, w = a.shape[:2]
    warp = cv2.warpPerspective(art * 0.93 + 8, M, (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
    mask = cv2.warpPerspective(np.ones((sh, sw), np.float32), M, (w, h), flags=cv2.INTER_LINEAR)
    mask = cv2.GaussianBlur(cv2.erode(mask, np.ones((3, 3), np.uint8)), (0, 0), 1.0)
    white = np.clip((a.min(2) - 150) / 60, 0, 1)                    # пальцы поверх экрана остаются
    alpha = np.clip(mask * cv2.GaussianBlur(white, (0, 0), 1.2), 0, 1)
    out = a * (1 - alpha[..., None]) + cv2.GaussianBlur(warp, (0, 0), 0.6) * alpha[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).convert("RGBA")


def icon(name: str, size: int) -> Image.Image:
    p = Path(name) if Path(name).is_absolute() else ICONS / name
    im = Image.open(p).convert("RGBA")
    if "forexfactory" in p.name:                                    # прямоугольный логотип
        w = size * 1.75
        im = im.resize((round(w), round(w * im.height / im.width)), Image.Resampling.LANCZOS)
        r = 10
    else:
        im = ImageOps.fit(im, (size, size), Image.Resampling.LANCZOS)
        r = round(size * 0.225)
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    im.putalpha(m)
    return im


def shadowed(im: Image.Image, obj: Image.Image, x: int, y: int, blur: int = 14, alpha: int = 90) -> None:
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    a = obj.getchannel("A").point(lambda v: v * alpha // 255)
    sh.paste(Image.new("RGBA", obj.size, (0, 0, 0, 255)), (x, y + 8), a)
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    im.alpha_composite(obj, (x, y))


def pill(im: Image.Image, text: str, cy: int, px: int = 56) -> int:
    f = R._load_font(px)
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    padx, pady = 30, 16
    box = (round(W / 2 - tw / 2 - padx), cy - (asc + desc) // 2 - pady, round(W / 2 + tw / 2 + padx),
           cy + (asc + desc) // 2 + pady)
    if bad := check_box(W, H, box):
        raise SystemExit(f"плашка вне рамки {box}: {bad}")
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle(box, 22, fill=(255, 255, 255, 250))
    im.alpha_composite(lay)
    ImageDraw.Draw(im).text((W / 2, box[1] + pady + asc), text, font=f, anchor="ms", fill=(15, 15, 15, 255))
    return box[3]


def carousel(rng: random.Random) -> list[Image.Image]:
    out = []
    s1 = full(rng.choice(pool(1)), rng, 1)
    E.place_text(s1, COVER, 78, W // 2 + rng.randint(-8, 8), 360 + rng.randint(-90, 120), 1)
    out.append(s1)
    for k in range(2, 7):
        im = full(rng.choice(pool(k)), rng, k)
        if k == 6 and "white" in Path(im.info.get("src", "")).name:      # экран уже в кадре Flow — не трогаем
            im = put_screen(im, rng.choice(sorted(SCREENS.glob("*.png"))))
        name, lines, ic = APPS[k]
        ico = icon(ic, 230)
        top = 300 + rng.randint(-140, 140)                         # блок «иконка-плашка-подпись» на разной высоте:
        #                                                            одинаковые слои иначе сближают отпечатки каруселей
        shadowed(im, ico, (W - ico.width) // 2 + rng.randint(-6, 6), top)
        y = pill(im, name, top + ico.height + 95 + rng.randint(-6, 8), px=58)
        if k == 6:                                                # пёстрый экран: тёмная подложка под подписью
            tmp = Image.new("RGBA", im.size, (0, 0, 0, 0))
            bx = E.place_text(tmp, lines, 50, W // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
            lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(lay).rounded_rectangle((bx[0] - 26, bx[1] - 16, bx[2] + 26, bx[3] + 18), 22,
                                                  fill=(10, 12, 14, 175))
            im.alpha_composite(lay)
            im.alpha_composite(tmp)
        else:
            E.place_text(im, lines, 50, W // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
        out.append(im)
    return out


def out_path(n: int, k: int) -> Path:
    p, i = (n - 1) // PACK + 1, (n - 1) % PACK + 1
    return ROOT / "output" / f"gains_{ID}_carousel_{PACK}_p{p}" / f"sort_{k}_{i}_{ID}.jpg"


def batch_worker(total: int, seed: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / f"{ID}_{total}_{seed}")
    prog = Progress("build_1646_gains.py")
    made = 0
    for n in (range(total, 0, -1) if reverse else range(1, total + 1)):
        if not cl.take(f"c{n}"):
            continue
        try:
            CUR["n"] = n
            for k, im in enumerate(carousel(random.Random(seed * 1000 + n)), 1):
                d = out_path(n, k)
                d.parent.mkdir(parents=True, exist_ok=True)
                E.uniq_save(im, d)
        except Exception as e:                                     # один сбой не роняет партию
            cl.drop(f"c{n}")
            print("ошибка", n, e, flush=True)
            continue
        cl.done(f"c{n}")
        made += 1
        prog(f"1646 Gains: карусели", len(list(cl.d.glob("*.done"))), total)
    prog.close()
    return made


def _bw(args):
    return batch_worker(*args)


def dedupe(total: int, seed: int) -> None:
    from strip_jpeg_meta import strip
    md5 = lambda f: hashlib.md5(strip(f.read_bytes())).hexdigest()   # noqa: E731
    g = defaultdict(list)
    for f in (ROOT / "output").glob(f"gains_{ID}_carousel_{PACK}_p*/*.jpg"):
        g[md5(f)].append(f)
    seen = set(g)
    redo = [f for v in g.values() for f in sorted(v)[1:]]
    for f in redo:
        k = int(f.name.split("_")[1])
        n = int(f.name.split("_")[2]) + (int(f.parent.name.rsplit("_p", 1)[1]) - 1) * PACK
        for dy in (2, 4, 6, 8, 10, 12, 14, 16):
            E.NUDGE.clear()
            E.NUDGE[k] = dy
            CUR["n"] = n
            im = carousel(random.Random(seed * 1000 + n))[k - 1]
            tmp = f.with_name("dd.jpg")
            E.uniq_save(im, tmp)
            if (h := md5(tmp)) not in seen:
                tmp.replace(f)
                seen.add(h)
                break
            tmp.unlink()
    E.NUDGE.clear()
    print("пересобрано дублей:", len(redo))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--dedupe", type=int, default=0)
    ap.add_argument("--seed", type=int, default=16460)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.dedupe:
        dedupe(a.dedupe, a.seed)
        return 0
    if a.batch:
        if a.jobs > 1:
            from multiprocessing import Pool
            with Pool(a.jobs) as p:
                made = sum(p.map(_bw, [(a.batch, a.seed, a.reverse)] * a.jobs))
        else:
            made = batch_worker(a.batch, a.seed, a.reverse)
        print("эта машина собрала", made)
        return 0
    n = a.test or 3
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(1, n + 1):
        CUR["n"] = i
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
