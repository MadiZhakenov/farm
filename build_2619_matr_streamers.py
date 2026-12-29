#!/usr/bin/env python3
"""POST-2619 Matryoshka RP «Сплит-скрин и реакции стримеров» · промокод SWAGA · 400 TT + 400 YT.

ТЗ (Google Doc «400 + 400»): яркий момент геймплея (авария, дрифт, трамплин, баг, погоня) + реакция стримера по эмоции
(сплит-скрин или наложение) + короткий хук-кэпшн + промокод SWAGA с первой секунды до конца. Готовые примеры клиента —
downloads/2619/refs (Matreshka_v3_streamers_v1…v5): плашка «ПРОМОКОД SWAGA | 50 000 рублей + BMW M5 на 72 часа»,
субтитры игры жёлтые, стримера — голубые, красные наклейки «ШТРАФ / УГОН / АНТИЧИТ».

Макеты:
  split — стример сверху (камера без зелёного фона, кроп по лицу), игра снизу, промокод на шве;
  over  — игра на весь кадр, стример с зелёного фона вырезан (chromakey) внизу, промокод сверху.
Хук — белый текст с чёрной обводкой (без белых плашек — правило юзера 18.12). Мат в субтитрах — «Н***», в звуке — пик.
Геймплей — свежая запись клиента downloads/2619/fixed/fix.mp4 (1920×886, 30 к/с) + звук fixed.WAV.
Моменты — prep/moments.json, реакции — prep/react.json (окна, пик эмоции, эмоция), слова — asr/*.json.

  python build_2619_matr_streamers.py --test [--n 8]
  python build_2619_matr_streamers.py --batch --jobs 4 [--reverse]     (ПК + ноутбук: заявки output/_work/2619/claims)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401  — без EcoQoS (иначе 4 малых ядра, 28.12)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

ID = "2619"
CODE = "SWAGA"
W, H, FPS, SR = 1080, 1920, 30, 48000
COUNTS = {"TT": 400, "YT": 400}
DL = ROOT / "downloads" / ID
FIX, FWAV = DL / "fixed" / "fix.mp4", DL / "fixed" / "fixed.WAV"
SW, SH = 1920, 886                                  # fix.mp4
WORK = ROOT / "output" / "_work" / ID
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else WORK
TOPH = 760                                          # split: высота полосы стримера
FONT = ROOT / "fonts" / "inter_var" / "Inter-Variable.ttf"
YEL, CYAN, RED = (255, 214, 0), (120, 220, 255), (229, 38, 43)
NVENC = [x if x != "p5" else os.environ.get("NV_PRESET", "p3") for x in G.NVENC]
ZMAX = 1.12


# ----------------------------------------------------------------------------------------------- данные
@functools.lru_cache(maxsize=1)
def streamers() -> dict:
    return json.loads((WORK / "prep" / "streamers.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def reacts() -> list[dict]:
    return json.loads((WORK / "prep" / "react.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def moments() -> list[dict]:
    return json.loads((WORK / "prep" / "moments.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def words(stem: str) -> list[dict]:
    return json.loads((WORK / "asr" / f"{stem}.json").read_text(encoding="utf-8"))["words"]


MAT = re.compile(r"(х[уy][йяеёию]|пизд|бля|^[её]б|[^рлтсн]еб([аоуиеё]|$)|ёб|^сук|[^е]сук[аио]|муда|пидо|пидр|гандон|"
                 r"шлюх|залуп|дроч|хер[^о])", re.I)


def is_mat(w: str) -> bool:
    return bool(MAT.search(re.sub(r"[^\wё]", "", w.lower())))


def censor(w: str) -> str:
    core = re.sub(r"[^\wё]", "", w)
    if not core or not is_mat(w):
        return w
    i = w.find(core[0])
    tail = re.sub(r"[\wё]", "", w[i + len(core):])
    return w[:i] + core[0] + "***" + tail


def phrases(ws: list[dict], t0: float, t1: float, shift: float) -> list[tuple[float, float, str]]:
    """Слова [t0, t1] исходника → фразы (≤4 слова, ≤1,8 с, разрыв на паузе > 0,35 с) во времени ролика (+shift)."""
    sel = [w for w in ws if w["t1"] > t0 + 0.05 and w["t0"] < t1 - 0.1 and w["w"].strip(" .,!?…-")]
    out, cur = [], []
    for w in sel:
        if cur and (len(cur) >= 4 or w["t0"] - cur[-1]["t1"] > 0.35 or w["t1"] - cur[0]["t0"] > 1.8):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    res = []
    for p in out:
        a = max(t0, p[0]["t0"]) - t0 + shift
        b = min(t1, p[-1]["t1"] + 0.25) - t0 + shift
        txt = " ".join(censor(w["w"]) for w in p).strip()
        if b - a >= 0.25 and re.search(r"[A-Za-zА-Яа-яЁё]", txt) and not re.search(r"Субтитр|DimaTorzok|Редактор", txt):
            res.append((round(a, 3), round(b, 3), txt))
    for k in range(len(res) - 1):                    # фраза не висит поверх следующей
        if res[k][1] > res[k + 1][0]:
            res[k] = (res[k][0], res[k + 1][0], res[k][2])
    return [r for r in res if r[1] - r[0] >= 0.2]


# ----------------------------------------------------------------------------------------------- текст
@functools.lru_cache(maxsize=16)
def font(px: int, wght: int = 800) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), px)
    try:
        f.set_variation_by_axes([28, wght])          # оси Inter: оптический размер, жирность
    except Exception:  # noqa: BLE001
        pass
    return f


def tw(s: str, f) -> int:
    b = f.getbbox(s)
    return b[2] - b[0]


def wrap(s: str, f, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in s.split():
        t = (cur + " " + w).strip()
        if cur and tw(t, f) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


def outlined(lines: list[str], px: int, color, cy: int, stroke: int = 5, maxw: int = 750) -> Image.Image:
    """Текст с чёрной обводкой, по центру, блок по центру cy; мягкое тёмное свечение вокруг букв (не плашка):
    поверх чата игры текст иначе теряется (28.12)."""
    from PIL import ImageFilter
    while px > 40 and max(tw(ln, font(px, 800)) for ln in lines) > maxw:   # строки хука — по смыслу: сначала мельче,
        px -= 2                                                           # переносим только если всё равно не влезло
    f = font(px, 800)
    ls = [x for ln in lines for x in wrap(ln, f, maxw)]
    lh = round(px * 1.18)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = cy - lh * len(ls) // 2
    for ln in ls:
        d.text((W // 2, y + lh // 2), ln, font=f, fill=color + (255,), anchor="mm", stroke_width=stroke,
               stroke_fill=(0, 0, 0, 255))
        y += lh
    a_ = im.getchannel("A").filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(9))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow.putalpha(a_.point(lambda v: int(v * 0.62)))
    return Image.alpha_composite(glow, im)


def rrect(d, box, r, fill):
    d.rounded_rectangle(box, radius=r, fill=fill)


def promo_img(cy: int) -> Image.Image:
    """«ПРОМОКОД SWAGA» (жёлтая) + «50 000 рублей / + BMW M5 на 72 часа» (тёмная) — как в примерах клиента, меньше."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f1, f2, f3, f4 = font(19, 800), font(50, 900), font(29, 800), font(22, 800)
    lw = max(tw("ПРОМОКОД", f1), tw(CODE, f2)) + 44
    rw = max(tw("50 000 рублей", f3), tw("+ BMW M5 на 72 часа", f4)) + 40
    h, gap = 104, 8
    x0 = (W - (lw + gap + rw)) // 2
    y0 = cy - h // 2
    rrect(d, (x0, y0, x0 + lw, y0 + h), 18, YEL + (255,))
    d.text((x0 + lw // 2, y0 + 24), "ПРОМОКОД", font=f1, fill=(20, 20, 20, 255), anchor="mm")
    d.text((x0 + lw // 2, y0 + 66), CODE, font=f2, fill=(10, 10, 10, 255), anchor="mm")
    x1 = x0 + lw + gap
    rrect(d, (x1, y0, x1 + rw, y0 + h), 18, (18, 18, 22, 240))
    d.text((x1 + rw // 2, y0 + 36), "50 000 рублей", font=f3, fill=(255, 255, 255, 255), anchor="mm")
    d.text((x1 + rw // 2, y0 + 72), "+ BMW M5 на 72 часа", font=f4, fill=YEL + (255,), anchor="mm")
    return im


def plate_img(text: str, cy: int, bg, fg, px: int = 46) -> Image.Image:
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(px, 900)
    w = tw(text, f) + 2 * round(px * 0.55)
    h = round(px * 1.55)
    x0 = (W - w) // 2
    rrect(d, (x0, cy - h // 2, x0 + w, cy + h // 2), round(h * 0.28), bg + (255,))
    d.text((W // 2, cy), text, font=f, fill=fg + (255,), anchor="mm")
    return im


_LAY: dict = {}


def lay(kind: str, key: str, make) -> tuple[Path, int, int]:
    """Слой (PNG по рамке + смещение) из кэша партии; новый — проверка безопасной зоны."""
    h = f"{kind}_{hashlib.md5(key.encode()).hexdigest()[:12]}"
    if h in _LAY:
        return _LAY[h]
    d = LOCAL / "lay"
    fp, meta = d / f"{h}.png", d / f"{h}.json"
    if fp.exists() and meta.exists():
        m = json.loads(meta.read_text())
        _LAY[h] = (fp, m["x"], m["y"])
        return _LAY[h]
    im = make()
    if bad := check_overlay(im):
        raise RuntimeError(f"текст вне безопасной зоны {bad}: {key[:50]}")
    d.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = im.getbbox()
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    tmp = d / f"{h}.{os.getpid()}.{time.time_ns()}.png"
    im.crop((x0, y0, x1, y1)).save(tmp, compress_level=1)
    try:
        tmp.replace(fp)
        meta.write_text(json.dumps(dict(x=x0, y=y0)))
    except PermissionError:
        tmp.unlink(missing_ok=True)
    _LAY[h] = (fp, x0, y0)
    return _LAY[h]


# ----------------------------------------------------------------------------------------------- звук
def read_audio(path: Path, ss: float, dur: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, ss):.3f}", "-t", f"{dur:.3f}", "-i", str(path),
                          "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    n = int(round(dur * SR))
    return a[:n] if len(a) >= n else np.pad(a, ((0, n - len(a)), (0, 0)))


def lufs(x: np.ndarray, sr: int = SR) -> float:
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    if len(pw) < blk:
        return -70.0
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def bleep(a: np.ndarray, ws: list[dict], t0: float, t1: float) -> np.ndarray:
    """Мат в звуке → пик 1 кГц на время слова."""
    for w in ws:
        if is_mat(w["w"]) and w["t1"] > t0 and w["t0"] < t1:
            i0 = max(0, int((w["t0"] - t0) * SR))
            i1 = min(len(a), int((w["t1"] - t0 + 0.03) * SR))
            if i1 > i0:
                lv = float(np.sqrt((a[i0:i1] ** 2).mean()) + 1e-4)
                s = (np.sin(2 * np.pi * 1000 * np.arange(i1 - i0) / SR) * min(0.25, lv * 1.2)).astype(np.float32)
                a[i0:i1] = s[:, None]
    return a


def limiter(x: np.ndarray, ceil: float = 0.93) -> np.ndarray:
    """Мягкий потолок (tanh выше порога): пики крика не режутся «квадратом»."""
    y = x.copy()
    m = np.abs(y) > 0.7
    y[m] = np.sign(y[m]) * (0.7 + (ceil - 0.7) * np.tanh((np.abs(y[m]) - 0.7) / (ceil - 0.7)))
    return y


# ----------------------------------------------------------------------------------------------- план
def rgame_crop(lay_: str, z: float, cx: float) -> tuple[int, int, int, int]:
    oh = H - TOPH if lay_ == "split" else H
    ch = SH / z
    cw = ch * W / oh
    cw, ch = min(cw, SW), min(ch, SH)
    x0 = min(max(0.0, cx - cw / 2), SW - cw)
    y0 = (SH - ch) / 2
    e = lambda v: int(round(v / 2)) * 2  # noqa: E731
    return e(x0), e(y0), e(cw), e(ch)


def make_row(i: int, plat: str, n: int, alt: int = 0) -> dict:
    rng = random.Random(f"{ID}-{i}" if not alt else f"{ID}-{i}-a{alt}")
    R = reacts()
    M = moments()
    r = R[(i * 7 + i // len(R) + (alt // 2) * 3) % len(R)]     # alt 1 — другой момент, alt 2–3 — и другая реакция
    ok = [m for m in M if set(m["tags"]) & set(r["fits"])] or M
    m = ok[(i * 5 + i // 3 + rng.randrange(len(ok))) % len(ok)]
    st = streamers()[r["clip"]]
    lay_ = "over" if st["green"] else "split"
    s_len = r["s1"] - r["s0"]
    lead = 0.0 if lay_ == "split" else rng.choice([0.0, 0.0, 0.8, 1.2])
    L = min(14.0, max(6.5, lead + s_len))
    if lead + s_len > L:                              # длинная реакция — обрезаем хвост (пик остаётся в кадре)
        s_len = L - lead
    # пик реакции = через 0,3–0,6 с после удара в игре
    delay = rng.uniform(0.3, 0.6)
    t_hit_video = lead + (r["peak"] - r["s0"]) - delay
    t_hit_video = min(max(1.6, t_hit_video), L - 1.2)
    g0 = m["hit"] - t_hit_video
    g0 = min(max(m["t0"], g0), m["t1"] - L)
    z = rng.uniform(1.0, ZMAX if lay_ == "split" else 1.08)
    cx = m.get("cx", SW / 2) + rng.uniform(-60, 60)
    hooks = m["hooks"]
    return dict(i=i, plat=plat, n=n, rid=r["id"], clip=r["clip"], s0=r["s0"], s_len=round(s_len, 3), lead=lead,
                L=round(L, 3), mid=m["id"], g0=round(g0, 3), hit=round(m["hit"] - g0, 3), lay=lay_, z=round(z, 3),
                cx=round(cx, 1), hook=hooks[(i // len(R) + i) % len(hooks)], sticker=m.get("sticker"),
                side=rng.choice(["c", "r", "l"]) if lay_ == "over" else "c", sh=rng.uniform(0.36, 0.42))


def plan() -> list[dict]:
    rows, i = [], 0
    for pl, n in COUNTS.items():
        for k in range(n):
            rows.append(make_row(i, pl, k))
            i += 1
    return rows


# ----------------------------------------------------------------------------------------------- сборка
def streamer_filter(v: dict, st: dict) -> tuple[str, int, int]:
    """Фильтр входа стримера → (цепочка, x, y) для over; для split — полоса W×TOPH."""
    if v["lay"] == "split":
        cx0, cy0, cw, ch = st["content"]
        fx, fy, fw = st["face"] or (cx0 + cw / 2, cy0 + ch * 0.4, cw * 0.3)
        bw = cw
        bh = bw * TOPH / W
        if bh > ch:
            bh = ch
            bw = bh * W / TOPH
        x0 = min(max(cx0, fx - bw / 2), cx0 + cw - bw)
        y0 = min(max(cy0, fy - bh * 0.42), cy0 + ch - bh)
        e = lambda q: int(round(q / 2)) * 2  # noqa: E731
        return f"crop={e(bw)}:{e(bh)}:{e(x0)}:{e(y0)},scale={W}:{TOPH}:flags=bicubic", 0, 0
    bx, by, bw, bh = st["box"]
    th = int(H * v["sh"]) // 2 * 2 if bh < st["h"] * 0.9 else int(H * 0.40) // 2 * 2
    tw_ = int(bw * th / bh) // 2 * 2
    if tw_ > W:
        tw_ = W
        th = int(bh * W / bw) // 2 * 2
    x = {"c": (W - tw_) // 2, "r": W - tw_ + 40, "l": -40}[v["side"]]
    x = max(-80, min(W - tw_ + 80, x))
    sim = st.get("sim", 0.14)
    f = (f"crop={bw // 2 * 2}:{bh // 2 * 2}:{bx // 2 * 2}:{by // 2 * 2},scale={tw_}:{th}:flags=bicubic,"
         f"format=yuv444p,chromakey={st['key']}:{sim}:0.06,despill=type=green:mix=0.6:expand=0.2,format=yuva420p")
    return f, x, H - th


def build(v: dict, dest: Path) -> None:
    st = streamers()[v["clip"]]
    m = next(x for x in moments() if x["id"] == v["mid"])
    L, lead = v["L"], v["lead"]
    nf = int(round(L * FPS))
    clip = DL / "streamers" / st["file"]
    # --- звук: игра (fixed.WAV) + стример со сдвигом lead, мат — пик
    g = read_audio(FWAV, v["g0"], L)
    g = bleep(g, words("fixed"), v["g0"], v["g0"] + L)
    s = read_audio(clip, v["s0"], v["s_len"])
    s = bleep(s, words(Path(st["file"]).stem), v["s0"], v["s0"] + v["s_len"])
    lg, ls_ = lufs(g), lufs(s)
    g *= 10 ** ((-18.0 - lg) / 20) if lg > -60 else 1.0
    s *= 10 ** ((-15.5 - ls_) / 20) if ls_ > -60 else 1.0
    au = g.copy()
    i0 = int(lead * SR)
    au[i0:i0 + len(s)] += s[:len(au) - i0]
    lt = lufs(au)
    au *= 10 ** ((-14.0 - lt) / 20)
    fo = int(0.25 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = limiter(au)
    wav = LOCAL / "tmp" / f"{dest.stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- слои текста
    split = v["lay"] == "split"
    promo_y = TOPH if split else 268
    hook_y = TOPH + 150 if split else 420
    gsub_y = 1440 if split else 880
    ssub_y = TOPH - 110 if split else H - int(H * v["sh"]) - 40
    stick_y = 1150 if split else 650
    end_y = 1250 if split else 760
    L_ = []                                            # (png, x, y, t0, t1)

    def add(kind, key, make, a, b):
        try:
            fp, x, y = lay(kind, key, make)
        except RuntimeError:
            if kind in ("gs", "ss"):                  # 29.12: субтитр крика шире рамки — без него, ролик не бракуем
                return
            raise
        L_.append((fp, x, y, a, b))
    add("promo", f"{promo_y}", lambda: promo_img(promo_y), 0, L + 1)
    hk = v["hook"].split("|")
    add("hook", f"{v['hook']}|{hook_y}", lambda: outlined(hk, 50, (255, 255, 255), hook_y + 25 * (len(hk) - 1)), 0,
        min(3.2, L - 1))
    for a, b, t in phrases(words("fixed"), v["g0"], v["g0"] + L, 0.0):
        t = re.sub(r"(\w)\1{4,}", r"\1\1\1\1", t)
        add("gs", f"{t}|{gsub_y}", lambda t=t: outlined([t], 44, YEL, gsub_y, 4), a, b)
    for a, b, t in phrases(words(Path(st["file"]).stem), v["s0"], v["s0"] + v["s_len"], lead):
        t = re.sub(r"(\w)\1{4,}", r"\1\1\1\1", t)
        add("ss", f"{t}|{ssub_y}", lambda t=t: outlined([t], 46, CYAN, ssub_y, 4), a, b)
    if v.get("sticker"):
        add("st", f"{v['sticker']}|{stick_y}", lambda: plate_img(v["sticker"], stick_y, RED, (255, 255, 255), 44),
            v["hit"] + 0.1, min(L - 1.7, v["hit"] + 2.2))
    add("end", f"end|{end_y}", lambda: plate_img(f"промокод {CODE}", end_y, YEL, (12, 12, 12), 48), L - 1.6, L + 1)
    # --- входы
    oh = H - TOPH if split else H
    x0, y0, cw, ch = rgame_crop(v["lay"], v["z"], v["cx"])
    ins = ["-ss", f"{v['g0']:.3f}", "-t", f"{L + 0.5:.3f}", "-c:v", "h264_cuvid", "-surfaces", "8",
           "-crop", f"{y0}x{SH - y0 - ch}x{x0}x{SW - x0 - cw}", "-resize", f"{W}x{oh}", "-i", str(FIX),
           "-threads", "2", "-ss", f"{v['s0']:.3f}", "-t", f"{v['s_len'] + 0.4:.3f}", "-i", str(clip)]
    for fp, *_ in L_:
        ins += ["-i", str(fp)]
    i_au = 2 + len(L_)
    ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav)]
    sf, sx, sy = streamer_filter(v, st)
    fc = [f"[0:v]settb=1/{FPS},setpts=N,setsar=1,tpad=stop_mode=clone:stop_duration=0.3,trim=end_frame={nf},"
          f"setpts=PTS-STARTPTS,format=yuv420p[g]"]
    ns = int(round(v["s_len"] * FPS))
    fc.append(f"[1:v]fps={FPS},setpts=PTS-STARTPTS,{sf},setsar=1,tpad=stop_mode=clone:stop_duration=0.3,"
              f"trim=end_frame={ns},setpts=PTS-STARTPTS+{lead:.3f}/TB[s]")
    if split:
        fc.append(f"[s]format=yuv420p,tpad=stop_mode=clone:stop_duration={L:.2f},trim=end_frame={nf}[s2];"
                  f"[s2][g]vstack=2,format=yuv420p[b0]")
    else:
        fc.append(f"[g][s]overlay={sx}:{sy}:eof_action=pass:format=auto,format=yuv420p[b0]")
    cur = "b0"
    for k, (fp, x, y, a, b) in enumerate(L_):
        en = "" if a <= 0 and b >= L else f":enable='between(t,{a:.3f},{b - 0.001:.3f})'"
        fc.append(f"[{cur}][{2 + k}:v]overlay={x}:{y}{en}[o{k}]")
        cur = f"o{k}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2", *ins, "-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", f"{i_au}:a", "-frames:v", str(nf), "-r", str(FPS), *NVENC, "-c:a", "aac", "-b:a", "192k",
           "-ar", "48000", "-shortest", *G.CLEAN, str(part)]
    err = ""
    try:
        for att in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            err = r.stderr[-500:]
            if r.returncode == 0 and nframes(part) == nf:
                break
            time.sleep(1 + att)
        else:
            raise RuntimeError(f"{dest.name}: ffmpeg {err}")
    finally:
        wav.unlink(missing_ok=True)
    if bad := inherent(v, st, G.bad_frames(part)):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    part.replace(dest)


def src_dups(path: Path, ss: float, n: int) -> set[int]:
    """Кадры-повторы самого исходника в окне [ss, ss + n кадров) при 30 к/с: запись игры клиента «заикается»
    (64–109 повторов на 8–10 с, замер 28.12), клипы стримеров — тоже. Кадр k = кадр k−1 (порог от соседей)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, ss):.3f}", "-i", str(path), "-frames:v", str(n), "-vf",
                          f"fps={FPS},scale=54:96", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    return {k + 1 for k in range(len(d)) if d[k] < 0.6 * max(0.5, float(np.median(d[max(0, k - 3):k + 4])))}


def inherent(v: dict, st: dict, bad: list[int]) -> list[int]:
    """Убираем повторы, которые есть в исходниках на этом месте: точно в игре или у стримера, либо ±1 в обоих."""
    nf = int(round(v["L"] * FPS))
    gd = src_dups(FIX, v["g0"], nf + 2)
    lead = int(round(v["lead"] * FPS))
    sd = {k + lead for k in src_dups(DL / "streamers" / st["file"], v["s0"], int(round(v["s_len"] * FPS)) + 2)}
    near = lambda b, s: any(b + o in s for o in (-1, 0, 1))  # noqa: E731
    return [b for b in bad if not (b in gd or b in sd or (near(b, gd) and near(b, sd)))]


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().strip(",") or 0)
    except ValueError:
        return 0


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_matreshka_{CODE}_{pl}_{COUNTS[pl]}" / f"{ID}_matreshka_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def test(n: int) -> int:
    from concurrent.futures import ThreadPoolExecutor
    rows = plan()
    out = WORK / "qa"                                   # ночь 28→29.12: свои проверки — в qa/, не во вкладку тестов
    out.mkdir(parents=True, exist_ok=True)
    pick, seen_r, seen_m = [], set(), set()
    for v in rows:
        if v["rid"] in seen_r or v["mid"] in seen_m:
            continue
        if sum(p["lay"] == v["lay"] for p in pick) >= (n + 1) // 2:
            continue
        pick.append(v)
        seen_r.add(v["rid"])
        seen_m.add(v["mid"])
        if len(pick) >= n:
            break

    def one(v):
        dest = out / f"{ID}_test_{v['i'] + 1:03d}_{v['lay']}_{v['rid']}_{v['mid']}.mp4"
        t1 = time.time()
        try:
            build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-300:]}"
        return f"{dest.name}: {v['L']:.1f} с, {time.time() - t1:.0f} с сборки"
    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    rr = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2619_matr_streamers.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for alt in (0, 0, 1, 2, 3):                   # 29.12: брак плана → запасной вариант той же строки
            try:
                build(v if not alt else make_row(v["i"], v["plat"], v["n"], alt), dest)
                if alt:
                    print("запасной вариант", key, alt, flush=True)
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        else:
            try:
                cl.drop(key)
            except OSError:
                pass
            print("ошибка", key, err, flush=True)
            return
        for _att in range(5):
            try:
                cl.done(key)
                break
            except OSError:
                time.sleep(3)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Матрёшка · реакции стримеров: сборка", len(list(cl.d.glob("*.done"))), len(rr))

    if reverse:
        rr = rr[::-1]
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test(a.n)
    if a.batch:
        return batch(a.jobs, a.reverse)
    rows = plan()
    from collections import Counter
    print("строк", len(rows), Counter(r["lay"] for r in rows), Counter(r["rid"] for r in rows).most_common(5),
          Counter(r["mid"] for r in rows).most_common(5))
    return 0


if __name__ == "__main__":
    sys.exit(main())
