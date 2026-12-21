#!/usr/bin/env python3
"""POST-2423 Матрёшка ×10: 10 моментов × 10 разных монтажей = 100 роликов ≤ 14,6 с (юзер 19.12: «хотя бы 10 штук
найди … и дальше 10 штук монтажа разных для каждого»).

Куски истории (план реза по словам, концы договариваются) — один раз на момент (build_2423_matr.plan_pieces), дальше
каждый вид сам распаковывает свои куски на видеокарте (cuvid crop+resize → кадры в памяти → NVENC) и собирает кадр.
Виды:
  a  история: окно 1:1 на y=460, караоке (как _1 раунда 3)
  b  хук: серый флешфорвард → вспышка → история, текст с обводкой (как _v2; без белой плашки)
     (история длинная для хука → k: окно 16:9 внизу, крупный заголовок сверху)
  c  16:9 по центру, фон — размытый кадр, заголовок сверху, субтитры под окном, наезд ×1,3 на панчлайне
  d  окно 4:5 сверху, заголовок по верху окна, жёлтое караоке
  e  широкая полоса 2,2:1, жёлтый заголовок капсом над ней, субтитры с тенью под ней, наезд ×1,3 на панчлайне
  f  1:1 зум 1,15 со сдвигом, заголовок сверху, караоке
  g  1:1 с медленным дрейфом и наездом 1,04 → 1,2, размытый фон, жёлтый заголовок
  h  16:9 повыше, в конце повтор панчлайна крупнее (×1,3), если влезает в 14,6 с; иначе наезд ×1,3 на панчлайне
  i  сплит: сверху общий план 16:9, снизу крупно, субтитры на шве
  j  окно 3:4, тёплый цвет + виньетка, заголовок по верху окна

Моменты: output/_work/2423/x10/moments.json — как moments3_test.json + "rect": [x, y, w, h] (область игры в исходнике,
по умолчанию весь кадр), "zc": [доля x, доля y] (центр наезда), "titles": {"c": [строка, строка], ...}.

  python build_2423_x10.py --keys JZgE_780 --views a c d     # тест
  python build_2423_x10.py --all --jobs 3
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
import build_2423_matr as B  # noqa: E402

R, G, D, MS = B.R, B.G, B.D, B.MS
WORK = B.WORK
X = WORK / "x10"
OUT = ROOT / "output" / "2423_matreshka_x10"
FPS, W, H = 30, 1080, 1920
MAXD = 14.6
VIEWS = "abcdefghij"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
_lock = threading.Lock()
_prog = {"done": 0, "total": 0, "stage": "подготовка"}


def log(*a):
    with _lock:
        print(time.strftime("%H:%M:%S"), *a, flush=True)


def progress(**kw):
    with _lock:
        _prog.update(kw)
        PROG.parent.mkdir(parents=True, exist_ok=True)
        PROG.write_text(json.dumps({"name": "2423 Матрёшка ×10", **_prog}, ensure_ascii=False), encoding="utf-8")


def ev(v: float) -> int:
    v = int(round(v))
    return v - v % 2


# ---------------- геометрия ----------------
def probe_wh(f: Path) -> tuple[int, int]:
    s = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip().split(",")
    return int(s[0]), int(s[1])


def crop_rect(rect, aspect: float, zoom: float = 1.0, cx: float = 0.5, cy: float = 0.5):
    """Самый большой прямоугольник с отношением aspect (w/h) внутри rect, / zoom, центр (cx, cy) в долях rect."""
    rx, ry, rw, rh = rect
    w, h = (rh * aspect, rh) if rw / rh >= aspect else (rw, rw / aspect)
    w, h = w / zoom, h / zoom
    x = min(max(rx + cx * rw - w / 2, rx), rx + rw - w)
    y = min(max(ry + cy * rh - h / 2, ry), ry + rh - h)
    return ev(x), ev(y), ev(w), ev(h)


def zoom_in(crop, z: float, zc_abs):
    """Наезд ×z внутри crop к точке zc_abs (координаты исходника), не выходя за crop."""
    x, y, w, h = crop
    w2, h2 = w / z, h / z
    x2 = min(max(zc_abs[0] - w2 / 2, x), x + w - w2)
    y2 = min(max(zc_abs[1] - h2 / 2, y), y + h - h2)
    return ev(x2), ev(y2), ev(w2), ev(h2)


# ---------------- кусок окна ----------------
def piece(key: str, tag: str, k: int, f: Path, crop, size, a: float, b: float, last: bool, vend=None, fn=None,
          thumbs: list | None = None) -> tuple[Path, int]:
    """Кусок окна size: cuvid crop+resize → кадры в памяти → починка повторов (dejudder) → fn(i, кадр) → NVENC."""
    ww, wh = size
    ntot = round((b - a) * FPS)
    n = round(((vend if vend is not None else b) - a) * FPS)
    dest = X / key / tag / f"p{k}.mov"
    dest.parent.mkdir(parents=True, exist_ok=True)
    x, y, w, h = crop
    pre = ""
    try:
        vin = G.gpu_input(f, crop=(x, y, w, h), resize=(ww, wh), ss=a)
    except ValueError:
        vin = ["-hwaccel", "cuda", "-ss", f"{a:.3f}", "-i", str(f)]
        pre = f"crop={w}:{h}:{x}:{y},scale={ww}:{wh}:flags=lanczos,"
    raw = subprocess.run(["ffmpeg", "-v", "error", *vin, "-t", f"{n / FPS + 0.5:.3f}", "-vf",
                          f"{pre}fps={FPS},trim=end_frame={n},format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    V = np.frombuffer(raw, np.uint8).reshape(-1, wh, ww, 3)
    ntot += len(V) - n
    n = len(V)
    rep = B.dejudder(V)
    d = ntot / FPS
    fo = 0.08 if last else 0.03
    pr = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ww}x{wh}", "-r",
                           str(FPS), "-i", "-", "-ss", f"{a:.3f}", "-t", f"{d + 0.5:.3f}", "-i", str(f), "-filter_complex",
                           f"[0:v]setsar=1,format=yuv420p[v];[1:a]aresample=48000,asetpts=PTS-STARTPTS,atrim=0:{d:.4f},"
                           f"afade=t=in:d=0.025,afade=t=out:st={d - fo:.4f}:d={fo},apad,atrim=0:{d:.4f}[a]",
                           "-map", "[v]", "-map", "[a]", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "16",
                           "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(dest)], stdin=subprocess.PIPE)
    for i in range(ntot):
        j = min(i, n - 1)
        fr = rep.get(j, V[j])
        if fn is not None:
            fr = fn(i, fr)
        if thumbs is not None:
            thumbs.append(thumb(fr))
        pr.stdin.write(np.ascontiguousarray(fr).tobytes())
    pr.stdin.close()
    if pr.wait():
        raise RuntimeError(f"{key} {tag} p{k}: ffmpeg {pr.returncode}")
    return dest, ntot


def thumb(fr: np.ndarray) -> np.ndarray:
    import cv2
    h = fr.shape[0]
    return cv2.resize(cv2.cvtColor(fr[: int(h * 0.42)], cv2.COLOR_RGB2GRAY), (48, 24),
                      interpolation=cv2.INTER_AREA).astype(np.float32)


def drift_fn(size, n_total: int, z0: float, z1: float, dx: float):
    """Дрейф: наезд z0 → z1 и сдвиг центра на dx (доля ширины) за весь ролик; i — номер кадра в ролике."""
    import cv2
    ww, wh = size
    state = {"base": 0}

    def make(base: int):
        def fn(i, fr):
            t = min(1.0, (base + i) / max(1, n_total - 1))
            t = 0.5 - 0.5 * math.cos(math.pi * t)
            z = z0 + (z1 - z0) * t
            cx = ww / 2 + dx * ww * (t - 0.5)
            M = np.float32([[z, 0, ww / 2 - z * cx], [0, z, wh / 2 - z * wh / 2]])
            return cv2.warpAffine(fr, M, (ww, wh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return fn
    return make, state


# ---------------- текст ----------------
def _font(px):
    return R.font(px, R.F_BLACK)


def text_lines_img(lines: list[str], cy: int, px: int, fill=(255, 255, 255), stroke=True, shadow=False,
                   maxw: int = 760) -> Image.Image:
    """Заголовок: строки по центру вокруг cy, кегль ужимается под maxw. Обводка чёрная или мягкая тень."""
    while True:
        f = _font(px)
        st = max(4, round(px * 0.11)) if stroke else 0
        wmax = max(f.getlength(s) for s in lines) + 2 * st
        if wmax <= maxw or px <= 40:
            break
        px -= 2
    asc, desc = f.getmetrics()
    adv = round(px * 1.16)
    top = cy - (adv * (len(lines) - 1) + asc) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for i, s in enumerate(lines):
        ds.text((W / 2, top + i * adv + asc + 4), s, font=f, anchor="ms", fill=(0, 0, 0, 170 if shadow else 120),
                stroke_width=st + 3, stroke_fill=(0, 0, 0, 170 if shadow else 120))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(6 if shadow else 4)))
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        d.text((W / 2, top + i * adv + asc), s, font=f, anchor="ms", fill=fill + (255,), stroke_width=st,
               stroke_fill=(0, 0, 0, 255))
    return img


def sub_imgs(txt: str, cy: int, px: int, style: str, maxw: int = 740) -> list[Image.Image]:
    """Субтитр-фраза: по картинке на каждое слово. kar — белый, текущее слово жёлтое; kary — жёлтый, текущее белое;
    out — белый с обводкой; shadow — белый без обводки с тенью; yel — жёлтый с обводкой."""
    words = txt.split(" ")
    stroke = style != "shadow"

    def setup(px):
        f = _font(px)
        return f, (max(4, round(px * 0.1)) if stroke else 0), f.getlength(" ")
    f, st, sp = setup(px)

    def width(ws):
        return sum(f.getlength(w_) for w_ in ws) + sp * (len(ws) - 1)
    lines = [list(range(len(words)))]
    if width(words) + 2 * st > maxw and len(words) > 1:
        k = min(range(1, len(words)), key=lambda i: abs(width(words[:i]) - width(words[i:])))
        lines = [list(range(k)), list(range(k, len(words)))]
    while px > 44 and max(width([words[i] for i in ln]) for ln in lines) + 2 * st > maxw:
        px -= 2
        f, st, sp = setup(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.1)
    top = cy - (adv * (len(lines) - 1) + asc) // 2
    pos = {}
    for li, ln in enumerate(lines):
        x = W / 2 - width([words[i] for i in ln]) / 2
        for i in ln:
            pos[i] = (x, top + li * adv + asc)
            x += f.getlength(words[i]) + sp
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    a_sh = 190 if style == "shadow" else 150
    for i, (x, y) in pos.items():
        ds.text((x, y + 4), words[i], font=f, anchor="ls", fill=(0, 0, 0, a_sh), stroke_width=st + 3,
                stroke_fill=(0, 0, 0, a_sh))
    shb = sh.filter(ImageFilter.GaussianBlur(6 if style == "shadow" else 5))
    WH, YE = (255, 255, 255, 255), (255, 225, 0, 255)
    base, hi = {"kar": (WH, YE), "kary": (YE, WH), "out": (WH, WH), "shadow": (WH, WH), "yel": (YE, YE)}[style]
    karaoke = style in ("kar", "kary")
    out = []
    for h_ in range(len(words) if karaoke else 1):
        img = shb.copy()
        d = ImageDraw.Draw(img)
        for i, (x, y) in pos.items():
            d.text((x, y), words[i], font=f, anchor="ls", fill=hi if (karaoke and i == h_) else base,
                   stroke_width=st, stroke_fill=(0, 0, 0, 255))
        out.append(img)
    return out if karaoke else out * len(words)


# ---------------- план ----------------
def plan(m: dict) -> dict:
    """Куски и слова — один раз на момент (кэш x10/<key>/plan.json)."""
    key = m["key"]
    cf = X / key / "plan.json"
    f, off = B.source(m)
    if cf.exists():
        j = json.loads(cf.read_text(encoding="utf-8"))
        if j.get("pieces_in") == m["pieces"]:
            return dict(f=f, off=off, P=j["P"], Wd=[tuple(w) for w in j["Wd"]])
    P, Wd = B.plan_pieces(m, f, off)
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps({"pieces_in": m["pieces"], "P": P, "Wd": Wd}, ensure_ascii=False), encoding="utf-8")
    return dict(f=f, off=off, P=P, Wd=Wd)


def items_for(P: list, Wd: list, lens: list[int]) -> list:
    """Фразы субтитров в времени ролика: (начало, конец, текст, начала слов, конец куска)."""
    items, t_out = [], 0.0
    for pc, n in zip(P, lens):
        a, b = pc[0], pc[1]
        ws = [w for w in Wd if a - 0.05 <= w[1] < b - 0.05]
        for txt, starts, end in B.phrases(ws):
            st = [max(0.0, s - a) + t_out for s in starts]
            items.append([st[0], min(end - a, b - a) + t_out, txt, st, t_out + n / FPS])
        t_out += n / FPS
    return items


def overlay_seq(d: Path, nf: int, items: list, sub_cy: int, sub_px: int, style: str, title: Image.Image | None,
                maxw: int = 740) -> Path:
    """PNG на каждый кадр (жёсткие ссылки на уникальные картинки): заголовок + текущий субтитр."""
    seq = []
    for i, (s, e, txt, st, pe) in enumerate(items):
        nxt = items[i + 1][0] if i + 1 < len(items) else nf / FPS
        e2 = min(max(e + 0.35, s + 0.5), nxt, pe)
        imgs = sub_imgs(txt, sub_cy, sub_px, style, maxw)
        bb = imgs[0].getchannel("A").point(lambda a_: 255 if a_ > 10 else 0).getbbox()
        if bb and (bb[3] > 1534 or bb[1] < 206):     # две строки вылезли за рамку — сдвигаем внутрь
            dy = (1534 - bb[3]) if bb[3] > 1534 else (206 - bb[1])
            imgs = [Image.fromarray(np.roll(np.asarray(im), dy, axis=0)) for im in imgs]
        if len(imgs) != len(st):
            st = (st + [st[-1]] * len(imgs))[:len(imgs)]
        fr = [round(w * FPS) for w in st] + [min(round(e2 * FPS), round(pe * FPS))]
        for j, im in enumerate(imgs):
            seq.append((fr[j], max(fr[j + 1], fr[j] + 1) if j + 1 < len(imgs) else fr[j + 1], im))
    base = title if title is not None else Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if bad := R.check_overlay(base):
        raise ValueError(f"{d.name}: заголовок вне безопасной зоны: {bad}")
    bp = d / "ov_base.png"
    base.save(bp, compress_level=1)
    sq = d / "seq"
    shutil.rmtree(sq, ignore_errors=True)
    sq.mkdir(parents=True)
    per = [bp] * nf
    for i, (fs, fe, im) in enumerate(seq):
        if fe <= fs:
            continue
        c = Image.alpha_composite(base, im)
        if bad := R.check_overlay(c):
            raise ValueError(f"{d.name}: субтитр вне безопасной зоны: {bad}")
        p = d / f"ov{i:03d}.png"
        c.save(p, compress_level=1)
        for q in range(fs, min(fe, nf)):
            per[q] = p
    for q, p in enumerate(per):
        os.link(p, sq / f"f_{q:04d}.png")
    return sq


# ---------------- виды ----------------
def titles(m: dict, v: str) -> list[str]:
    t = (m.get("titles") or {}).get(v)
    return t if t else list(m["plate"])


def compose(m: dict, pl: dict, v: str, dest: Path) -> dict:
    """Один вид c…k: окно(а) + фон + заголовок + субтитры → mp4. Возвращает данные для сверки."""
    key, f, P, Wd = m["key"], pl["f"], pl["P"], pl["Wd"]
    off = pl["off"]
    sw, sh = probe_wh(f)
    rect = m.get("rect") or [0, 0, sw, sh]
    rx, ry, rw, rh = rect
    zc = m.get("zc") or [((m["crop_x"] + rh / 2 - rx) / rw) if m.get("crop_x") is not None else 0.5, 0.5]
    zc_abs = (rx + zc[0] * rw, ry + zc[1] * rh)
    d = X / key / v
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    pu = (m["punch"] - off) if m.get("punch") is not None else None
    tl = titles(m, v)
    tall = rw / rh < 1.3                       # 19.12: клип TikTok вертикальный/квадратный — окна выше, полоса по лицам
    bcy = m.get("band_cy", zc[1])
    # вид: окно(а), позиция, фон, стиль, наезд/повтор
    cfg = dict(bg="black", grade="", snap=None, replay=False, drift=None, second=None)
    if v == "c":
        cfg.update(crop=crop_rect(rect, 4 / 3 if tall else 16 / 9, cy=bcy), size=(1080, 810 if tall else 608),
                   y=555 if tall else 656, bg="blur", snap=1.3,
                   title=text_lines_img(tl, 390 if tall else 440, 70), sub=(1450 if tall else 1420, 64, "out"))
    elif v == "d":
        cfg.update(crop=crop_rect(rect, 4 / 5, zoom=1.25 if tall else 1.0, cx=zc[0], cy=bcy), size=(1080, 1350), y=285,
                   title=text_lines_img(tl, 395, 66), sub=(1430, 70, "kary"))
    elif v == "e":
        cfg.update(crop=crop_rect(rect, 16 / 9 if tall else 2.2, zoom=1.0 if tall else 1.12, cx=zc[0], cy=bcy),
                   size=(1080, 608 if tall else 490), y=715, bg="blur",
                   title=text_lines_img([s.upper() for s in tl], 560, 66, fill=(255, 225, 0)),
                   sub=(1420 if tall else 1300, 62, "shadow"))
    elif v == "f":
        side = 1 if zc[0] < 0.5 else -1
        cfg.update(crop=crop_rect(rect, 1.0, zoom=1.15, cx=zc[0] + side * 0.04, cy=zc[1]), size=(1080, 1080), y=560,
                   title=text_lines_img(tl, 390, 68), sub=(1460, 72, "kar"))
    elif v == "g":
        cfg.update(crop=crop_rect(rect, 1.0, cx=zc[0]), size=(1080, 1080), y=640, bg="blur",
                   drift=(1.0, 1.12, 0.14 if zc[0] < 0.5 else -0.14),
                   title=text_lines_img(tl, 420, 64, fill=(255, 225, 0)), sub=(1470, 64, "shadow"))
    elif v == "h":
        cfg.update(crop=crop_rect(rect, 5 / 4 if tall else 4 / 3, zoom=1.15 if tall else 1.0, cx=zc[0], cy=bcy),
                   size=(1080, 864 if tall else 810), y=400, bg="blur",     # 19.12: без чёрного низа — h разных моментов не похожи
                   replay=True,
                   title=text_lines_img(tl[:1] if len(" ".join(tl)) > 30 else [" ".join(tl)], 300, 58), sub=(1380 if tall else 1330, 66, "yel"))
    elif v == "i":
        ty, th = (200, 810) if tall else (250, 608)
        cfg.update(crop=crop_rect(rect, 4 / 3 if tall else 16 / 9, cy=bcy), size=(1080, th), y=ty,
                   second=dict(crop=zoom_in(crop_rect(rect, 1080 / 800, cy=bcy), 1.3, zc_abs), size=(1080, 800),
                               y=ty + th),
                   title=None, sub=(ty + th, 60, "out"))
    elif v == "j":
        cfg.update(crop=crop_rect(rect, 3 / 4, zoom=1.3, cx=min(0.9, zc[0] + 0.12), cy=zc[1]), size=(840, 1120), y=450,
                   x=120, bg="blur",
                   grade="eq=saturation=1.12:contrast=1.06,colorbalance=rm=0.06:gm=0.015:bm=-0.06",
                   title=text_lines_img(tl, 300, 66), sub=(1480, 66, "kar"))
    elif v == "k":
        cfg.update(crop=crop_rect(rect, 4 / 3 if tall else 16 / 9, zoom=1.2 if tall else 1.0, cx=zc[0], cy=bcy),
                   size=(1080, 810 if tall else 608), y=860,
                   bg="blur",
                   title=text_lines_img(tl, 560, 84, maxw=780), sub=(1420, 62, "out"))
    else:
        raise ValueError(v)
    crop, size = cfg["crop"], cfg["size"]
    # куски
    files, lens, segs = [], [], []          # segs: (кадр начала в ролике, кадров, crop, size, fn) — для сверки
    P2 = [list(p) for p in P]
    tot = sum(round(((p[2] if len(p) > 2 else p[1]) - p[0]) * FPS) for p in P2)
    if cfg["replay"] and MAXD - 0.1 - tot / FPS < 1.6:     # повтор не влезает — наезд ×1,3 на панчлайне
        cfg.update(replay=False, snap=1.3)
    drift_make = None
    if cfg["snap"] and pu is not None:          # наезд: кусок с панчлайном режем на «до» и «после»
        for k, p_ in enumerate(P2):
            if p_[0] + 0.5 < pu < p_[1] - 0.5:
                P2[k:k + 1] = [[p_[0], pu], [pu] + p_[1:]]
                break
    if cfg["drift"]:
        z0, z1, dx = cfg["drift"]
        drift_make, _ = drift_fn(size, tot, z0, z1, dx)
    t_frames = 0
    thumbs: list = []
    for k, p_ in enumerate(P2):
        a, b = p_[0], p_[1]
        ve = p_[2] if len(p_) > 2 else None
        cr = zoom_in(crop, cfg["snap"], zc_abs) if (cfg["snap"] and pu is not None and a >= pu - 1e-6) else crop
        fn = drift_make(t_frames) if drift_make else None
        pf, n = piece(key, v, k, f, cr, size, a, b, last=k == len(P2) - 1 and not cfg["replay"], vend=ve, fn=fn,
                      thumbs=thumbs)
        nv = round(((ve if ve is not None else b) - a) * FPS)
        segs.append((t_frames, min(n, nv), a, cr, size, fn))
        files.append(pf)
        lens.append(n)
        t_frames += n
    P_sub = [[p[0], p[1]] for p in P2]
    if cfg["replay"]:
        last = P2[-1]
        e_ = last[2] if len(last) > 2 else last[1]
        r0 = (pu - 0.35) if pu is not None else e_ - 2.5
        r0 = max(r0, e_ - 3.2, last[0])
        room = MAXD - 0.1 - t_frames / FPS
        if room >= 1.6 and e_ - r0 >= 1.0:
            r0 = max(r0, e_ - room)
            r0 = B.gap_at(f, r0, -0.15, 0.1)
            cr = zoom_in(crop, 1.34, (zc_abs[0], zc_abs[1] - 0.06 * rh))
            pf, n = piece(key, v, len(P2), f, cr, size, r0, e_, last=True, thumbs=thumbs)
            segs.append((t_frames, n, r0, cr, size, None))
            files.append(pf)
            lens.append(n)
            P_sub.append([r0, e_])
            t_frames += n
            cfg["replay_at"] = t_frames - n
    second_files = []
    if cfg["second"]:
        s2 = cfg["second"]
        for k, p_ in enumerate(P2):
            a, b = p_[0], p_[1]
            ve = p_[2] if len(p_) > 2 else None
            pf, n = piece(key, v + "2", k, f, s2["crop"], s2["size"], a, b, last=k == len(P2) - 1, vend=ve)
            second_files.append(pf)
    nf = t_frames
    items = items_for(P_sub, Wd, lens)
    sy, spx, sst = cfg["sub"]
    sq = overlay_seq(d, nf, items, sy, spx, sst, cfg["title"])
    n = len(files)
    fc = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca];"
    gr = (cfg["grade"] + ",") if cfg["grade"] else ""
    y = cfg["y"]
    if cfg["bg"] == "blur":
        fc += (f"[cv]{gr}split[w1][w2];[w2]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
               f"gblur=sigma=8,eq=brightness=-0.16:saturation=0.85,scale={W}:{H}[bg];[bg][w1]overlay={cfg.get('x', 0)}:{y}[b0];")
    else:
        fc += f"[cv]{gr}pad={W}:{H}:{cfg.get('x', 0)}:{y}:black[b0];"
    k_ov = n
    if second_files:
        m2 = len(second_files)
        fc += "".join(f"[{n + i}:v]" for i in range(m2)) + f"concat=n={m2}:v=1:a=0[sv];[b0][sv]overlay=0:{cfg['second']['y']}[b1];"
        last_lbl = "b1"
        k_ov = n + m2
    else:
        last_lbl = "b0"
    fc += f"[{k_ov}:v]format=rgba[sb];"
    fc += (f"[{last_lbl}][sb]overlay=0:0:eof_action=pass,trim=end_frame={nf},format=yuv420p[v];"
           "[ca]apad=pad_dur=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,"
           f"aresample=48000,asetpts=N/SR/TB,atrim=end_sample={round(nf / FPS * 48000)}[a]")
    out = d / f"{key}_{v}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for pf in files + second_files:
        cmd += ["-i", str(pf)]
    cmd += ["-framerate", str(FPS), "-i", str(sq / "f_%04d.png"), "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
            "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(out)]
    subprocess.run(cmd, check=True)
    return dict(out=out, segs=segs, wy=y, wx=cfg.get("x", 0), size=size, f=f, thumbs=thumbs, nf=nf)


# ---------------- сверка ----------------
def frame_check(r: dict) -> list[int]:
    """Покадровая сверка (CLAUDE.md): 1) ролик = поданные кадры (склейка/наложение не сдвинули кадры);
    2) поданные кадры = исходник по плану (независимая распаковка на процессоре тем же кропом)."""
    out, (ww, wh), wy, wx = r["out"], r["size"], r["wy"], r.get("wx", 0)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf",
                          f"crop={ww}:{int(wh * 0.42)}:{wx}:{wy},scale=48:24:flags=area,format=gray", "-fps_mode",
                          "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    S = np.frombuffer(raw, np.uint8).reshape(-1, 24, 48).astype(np.float32)
    T = np.stack(r["thumbs"])
    bad = []
    for i in range(min(len(S), len(T))):
        e = np.abs(S[i] - T[i]).mean()
        nb = min(np.abs(S[i] - T[j]).mean() for j in (i - 1, i + 1) if 0 <= j < len(T))
        if e > 6 and nb < e * 0.5:
            bad.append(i)
    # 2) поданные кадры против исходника (первые 8 кадров каждого куска + каждый 3-й)
    import cv2
    for t0, n, a, cr, size, fn in r["segs"]:
        x, y, w, h = cr
        rawq = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, a - 2 / FPS):.3f}", "-i", str(r["f"]), "-t",
                               f"{n / FPS + 6 / FPS:.3f}", "-vf", f"fps={FPS},crop={w}:{h}:{x}:{y},"
                               f"scale={size[0]}:{size[1]}:flags=area,format=rgb24", "-fps_mode", "passthrough",
                               "-f", "rawvideo", "-"], capture_output=True).stdout
        Q = np.frombuffer(rawq, np.uint8).reshape(-1, size[1], size[0], 3)
        sh_ = 2 if a >= 2 / FPS else round(a * FPS)
        Qt = [thumb(fn(j - sh_, Q[j]) if fn else Q[j]) for j in range(len(Q))]
        best = min(range(max(0, sh_ - 2), sh_ + 3), key=lambda o: np.mean(
            [np.abs(T[t0 + j] - Qt[o + j]).mean() for j in range(min(8, n)) if o + j < len(Qt)]))
        for j in range(n):
            if best + j + 1 >= len(Qt) or t0 + j >= len(T):
                break
            e = np.abs(T[t0 + j] - Qt[best + j]).mean()
            nb = min(np.abs(T[t0 + j] - Qt[best + j + dd]).mean() for dd in (-1, 1) if 0 <= best + j + dd < len(Qt))
            if e > 6 and nb < e * 0.5:
                bad.append(t0 + j)
    return sorted(set(bad))


def src_dup(st: dict, pl: dict, i: int) -> bool:
    """Кадр i истории попал на точный повтор в исходнике (его заменил промежуточный — dejudder), это не сдвиг."""
    for (t0, t1), (a, b) in zip(st["src_pieces"], st["bounds"]):
        if a <= i < b:
            k = round((t0 - pl["off"]) * FPS) + (i - a)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, (k - 2) / FPS):.3f}", "-i", str(pl["f"]),
                                  "-frames:v", "5", "-vf", "scale=64:64,format=gray", "-f", "rawvideo", "-"],
                                 capture_output=True).stdout
            Q = np.frombuffer(raw, np.uint8).reshape(-1, 64, 64).astype(np.float32)
            d = np.abs(np.diff(Q, axis=0)).mean((1, 2)) if len(Q) > 1 else np.array([9.0])
            return bool((d < B.DUP).any())
    return False


# ---------------- момент ----------------
def run_moment(m: dict, views: str, dest: Path) -> list[str]:
    key = m["key"]
    pl = plan(m)
    res = []
    st = None
    for v in views:
        o = dest / f"{key}_{v}.mp4"
        if o.exists():
            res.append(f"{o.name} есть")
            continue
        try:
            if v in "ab":
                if st is None:
                    st = B.story(m, pl["f"], pl["off"])
                if v == "a":
                    sb = [i for i in B.frame_check(st, pl["f"], st["crop"]) if not src_dup(st, pl, i)]
                    if len(sb) > 2:
                        raise ValueError(f"сверка: кадры {sb[:8]}")
                    shutil.copy2(st["out"], o)
                    e = B.check(o, MAXD, src_ok=True)
                else:
                    tallsrc = bool(m.get("rect")) and m["rect"][2] / m["rect"][3] < 1.3   # 19.12: v2 = тот же квадрат, что a
                    if st["nf"] > int(B.MAXV2 * FPS) - 10 - 30 or not m.get("plate") or tallsrc or m.get("b_alt"):
                        r = compose(m, pl, "k", o)
                        sb = frame_check(r)
                        if len(sb) > 2:
                            raise ValueError(f"сверка k: кадры {sb[:8]}")
                        shutil.copy2(r["out"], o)
                    else:
                        shutil.copy2(B.v2(m, st), o)
                    e = B.check(o, MAXD, src_ok=True)
            else:
                r = compose(m, pl, v, o)
                sb = frame_check(r)
                if len(sb) > 2:
                    raise ValueError(f"сверка: кадры {sb[:8]}")
                shutil.copy2(r["out"], o)
                e = B.check(o, MAXD, src_ok=True)
            if e:
                o.unlink(missing_ok=True)
                raise ValueError(e)
            res.append(f"{o.name} ok")
        except Exception as ex:  # noqa: BLE001
            res.append(f"{key}_{v} ОШИБКА {str(ex)[:300]}")
        progress(done=_prog["done"] + 1)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--views", nargs="*", default=list(VIEWS))
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--moments", type=Path, default=X / "moments.json")
    a = ap.parse_args()
    ms = json.loads(a.moments.read_text(encoding="utf-8"))
    if a.keys:
        ms = [m for m in ms if m["key"] in a.keys]
    a.out.mkdir(parents=True, exist_ok=True)
    views = "".join(a.views)
    progress(stage="план кусков", total=len(ms) * len(views), done=0)
    for m in ms:                                   # слова/whisper — в главном потоке, до пула
        plan(m)
    B._asr = None
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass
    progress(stage="сборка")
    t = time.time()
    with ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(run_moment, m, views, a.out): m["key"] for m in ms}
        for fu, k in futs.items():
            for line in fu.result():
                log(k, line)
    progress(stage="готово")
    log(f"готово за {time.time() - t:.0f} с")
    return 0


if __name__ == "__main__":
    sys.exit(main())
