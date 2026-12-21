"""DiegoLoveless — Twitch-клипы зрителей → свой вертикальный монтаж 9:16 (TikTok / Shorts / Reels).

Источник — только исходные Twitch-клипы канала (downloads/diegoloveless/clips, yt-dlp), не чужие нарезки и не запись
экрана. План роликов — output/_work/diego/plan.json (руками по речи + листам кадров: где начинается действие, где
развязка и реакция, хук по реальному содержанию).

Кадр 1080×1920:
  0–440      тёмная полоса: хук (белый, чёрная обводка, логические переносы) + плашка twitch.tv/diegoloveless
  440–960    лицо Диего (вебка, кроп вокруг лица)
  960–1920   геймплей (кроп от центра экрана, мимо вебки)
  субтитры речи (английский, whisper word-level, 1–3 слова, активное слово жёлтое) — на стыке лица и геймплея, y≈960.
Весь текст — в безопасной рамке 9:16 (core/safe_zones: x 140–940, y 200–1540).

Путь (CLAUDE.md): распаковка h264_cuvid → кадры в обычную память → torch на видеокарте (кроп, масштаб, склейка,
субтитры) → сырые кадры rgb24 → NVENC. Звук — atrim тех же кусков, стыки 20 мс, громкость −14 LUFS.
Каждый готовый ролик: bad_frames + покадровая сверка полосы геймплея с исходником (кадр k±3).
Две машины: заявки core.farm_node.Claims, временные файлы — local_dir.

  python build_diegoloveless.py --qa                 # лист кропов лица/геймплея по всем клипам плана
  python build_diegoloveless.py --test 3             # первые 3 ролика плана → output/diegoloveless_1_test
  python build_diegoloveless.py --run                # весь план → output/diegoloveless_1_<N>
  python farm_jobs.py run --hosts ttshop --copies 1 build_diegoloveless.py --run
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from core import gpu_ffmpeg as G  # noqa: E402  (ставит перевод команд ffmpeg на ноутбуке)
from core import hw  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

SRC = R / "downloads" / "diegoloveless" / "clips"
WORK = R / "output" / "_work" / "diego"
PLAN = WORK / "plan.json"
INFO = WORK / "clips_info.json" if (WORK / "clips_info.json").exists() else WORK / "clips_info_partial.json"
FONT = R / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans12pt-Black.ttf"
W, H, FPS = 1080, 1920, 30
SW, SH = 1920, 1080
FACE = (0, 780)                     # строки лица (вебка) — сверху, как у рефа клиента
GAME = (780, 1920)                  # строки геймплея
SEAM = 780                          # стык: по нему плашка Twitch клиента (downloads/diegoloveless/overlays)
SUB_Y = 935                         # центр строки субтитров — верх геймплея, под плашкой
HOOK_BOTTOM = 648                   # низ белой плашки хука (над плашкой Twitch и её персонажем)
CHECK = (1010, 1900)                # строки геймплея без текста — для покадровой сверки
OVL = R / "downloads" / "diegoloveless" / "overlays"
BG = (14, 14, 16)
PURPLE = (145, 70, 255)
YELLOW = (255, 225, 60)
LABEL = "twitch.tv/diegoloveless"
# качество выше общего G.NVENC (cq 27, 6M): при cq 27 геймплей съедал битрейт и вебка «замирала» (19.11, юзер:
# «вебка не двигается вообще» — движение лица в ролике 0.12 против 0.26 в исходнике)
ENC = [a if a not in ("27", "6M", "12M") else {"27": "20", "6M": "16M", "12M": "32M"}[a] for a in G.NVENC]


# ---------------------------------------------------------------- текст
TITLE_FONT = R / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans12pt-ExtraBold.ttf"
EMOJI = R / "assets" / "emoji_apple_64"


def font(px: int, path: Path = FONT) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def _is_emoji(ch: str) -> bool:
    return ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF


def _runs(text: str) -> list[tuple[bool, str]]:
    """Текст → куски (эмодзи?, строка); вариационный селектор FE0F приклеиваем к эмодзи."""
    out: list = []
    for ch in text:
        if ch == "️" and out and out[-1][0]:
            out[-1] = (True, out[-1][1] + ch)
        elif _is_emoji(ch):
            out.append((True, ch))
        elif out and not out[-1][0]:
            out[-1] = (False, out[-1][1] + ch)
        else:
            out.append((False, ch))
    return out


def _emoji_img(e: str, px: int) -> Image.Image | None:
    code = "-".join(f"{ord(c):x}" for c in e if ord(c) != 0xFE0F)
    for name in (code, code + "-fe0f"):
        pth = EMOJI / f"{name}.png"
        if pth.exists():
            return Image.open(pth).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    return None


def rich_w(f: ImageFont.FreeTypeFont, text: str) -> int:
    px = f.size
    return sum((int(px * 1.1) if e else int(f.getlength(t))) for e, t in _runs(text))


def draw_rich(im: Image.Image, xy: tuple, text: str, f: ImageFont.FreeTypeFont, px: int, fill=(0, 0, 0, 255)):
    """Текст с эмодзи Apple (assets/emoji_apple_64) в одну строку; xy — левый край и база как у d.text."""
    d = ImageDraw.Draw(im)
    x, y = xy
    asc = f.getbbox("H")
    for e, t in _runs(text):
        if e:
            em = _emoji_img(t, int(px * 1.0))
            if em is not None:
                im.alpha_composite(em, (int(x + px * 0.05), int(y + asc[3] - px * 0.92)))
            x += int(px * 1.1)
        else:
            d.text((x, y), t, font=f, fill=fill)
            x += int(f.getlength(t))


def text_w(f: ImageFont.FreeTypeFont, s: str, stroke: int) -> int:
    b = f.getbbox(s, stroke_width=stroke)
    return b[2] - b[0]


def twitch_glyph(px: int) -> Image.Image:
    """Значок Twitch (белый «пузырь» с двумя чёрточками), px — высота."""
    s = 4
    w, h = int(px * 0.88) * s, px * s
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = int(w * 0.18)
    body = [(c, 0), (w, 0), (w, int(h * 0.62)), (int(w * 0.72), int(h * 0.84)), (int(w * 0.5), int(h * 0.84)),
            (int(w * 0.3), h), (int(w * 0.3), int(h * 0.84)), (0, int(h * 0.84)), (0, c)]
    d.polygon(body, fill=(255, 255, 255, 255))
    bw = int(w * 0.11)
    for x in (int(w * 0.44), int(w * 0.70)):
        d.rectangle([x, int(h * 0.2), x + bw, int(h * 0.5)], fill=(*PURPLE, 255))
    return im.resize((w // s, h // s), Image.Resampling.LANCZOS)


def overlay_image(hook: list[str], ovl: int) -> tuple[Image.Image, list]:
    """Статичный слой 1080×1920 (RGBA): плашка Twitch клиента на стыке лица и геймплея + хук в белой плашке
    (чёрный текст, строки заданы руками — логический перенос). → (слой, рамки текста)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    boxes = []
    # плашка Twitch: кроп по непрозрачному, ширина 800 (рамка 140–940), полоса — по центру стыка
    ov = Image.open(OVL / f"{ovl}.png").convert("RGBA")
    bb = ov.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
    ov = ov.crop(bb)
    a = np.asarray(ov)[..., 3] > 128
    rows = np.nonzero(a[:, : a.shape[1] // 2].any(1))[0]          # полоса — по левой половине (без персонажа)
    bar_c = (rows[0] + rows[-1]) / 2
    k = 800 / ov.width
    ov = ov.resize((800, round(ov.height * k)), Image.Resampling.LANCZOS)
    ox, oy = (W - 800) // 2, round(SEAM - bar_c * k)
    im.alpha_composite(ov, (ox, oy))
    boxes.append((ox, oy, ox + ov.width, oy + ov.height))
    # заголовок: белая плашка, чёрный жирный текст (+ эмодзи Apple), над полосой баннера — как в примерах клиента.
    # Персонаж баннера торчит над полосой справа — плашку ставим левее него (не перекрывать), иначе над ним.
    bar_top = round(SEAM - (bar_c - rows[0]) * k)
    al = np.asarray(ov)[..., 3] > 60
    above = al[: max(1, round(rows[0] * k) - 2)]
    cols = np.nonzero(above.any(0))[0]
    spr_x0 = ox + (int(cols[0]) if len(cols) else ov.width)            # левый край персонажа над полосой
    spr_top = oy + (int(np.nonzero(above.any(1))[0][0]) if len(cols) else round(rows[0] * k))
    lim = min(752, 2 * (spr_x0 - 8 - W // 2) - 2 * 18)                 # по центру и не доходя до персонажа
    lines = [" ".join(hook)]
    px = 46
    while px > 36 and rich_w(font(px, TITLE_FONT), lines[0]) > lim:
        px -= 2
    if rich_w(font(px, TITLE_FONT), lines[0]) > lim:                    # в одну строку не влезло
        lines, px = hook, 44
        while px > 32 and max(rich_w(font(px, TITLE_FONT), s_) for s_ in lines) > lim:
            px -= 2
    f = font(px, TITLE_FONT)
    lh = int(px * 1.12)
    m = f.getbbox("HAg")
    tw = max(rich_w(f, s_) for s_ in lines)
    pad_x, pad_y = 18, 8
    bh = lh * (len(lines) - 1) + (m[3] - m[1]) + 2 * pad_y
    bw = tw + 2 * pad_x
    x0, y1 = (W - bw) // 2, bar_top - 6                                 # по центру кадра, над полосой
    if x0 + bw > spr_x0 - 4:                                            # всё равно задевает — над персонажем
        y1 = spr_top - 6
    y0 = y1 - bh
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([x0, y0, x0 + bw, y1], radius=12, fill=(255, 255, 255, 255))
    for i, s_ in enumerate(lines):
        draw_rich(im, (x0 + (bw - rich_w(f, s_)) // 2, y0 + pad_y - m[1] + i * lh), s_, f, px)
    boxes.append((x0, y0, x0 + bw, y1))
    return im, boxes


LABEL_Y = 414                                     # плашка канала: в полосе под хуком


def label_image() -> tuple[Image.Image, tuple]:
    """Плашка «twitch.tv/diegoloveless» со значком Twitch (RGBA) и её место."""
    lf = font(36)
    gl = twitch_glyph(38)
    lw = text_w(lf, LABEL, 0)
    pw, ph = gl.width + 12 + lw + 48, 58
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=ph // 2, fill=(*PURPLE, 242))
    im.paste(gl, (24, (ph - gl.height) // 2), gl)
    lb = lf.getbbox(LABEL)
    d.text((24 + gl.width + 12 - lb[0], (ph - (lb[3] - lb[1])) // 2 - lb[1]), LABEL, font=lf, fill=(255, 255, 255))
    return im, ((W - pw) // 2, LABEL_Y)


def chunks(words: list, t0: float, t1: float) -> list[list]:
    """Слова речи внутри [t0, t1] → группы по 1–3 слова (≤ 18 знаков, разрыв на паузе > 0.35 с и на точке)."""
    ws = [(a, b, s) for a, b, s in words if b > t0 + 0.05 and a < t1 - 0.05 and s.strip()]
    out, cur = [], []
    for a, b, s in ws:
        if cur and (len(cur) >= 3 or len(" ".join(x[2] for x in cur + [(a, b, s)])) > 18 or a - cur[-1][1] > 0.35
                    or cur[-1][2][-1:] in ".?!,"):
            out.append(cur)
            cur = []
        cur.append((a, b, s))
    if cur:
        out.append(cur)
    return out


CENSOR = [(r"FUCK", "F*CK"), (r"SHIT", "SH*T"), (r"BITCH", "B*TCH"), (r"DICK", "D*CK"),
          (r"(?<![A-Z])ASS(?=HOLE|$|[^A-Z])", "A*S")]


def sub_word(s: str) -> str:
    """Слово субтитра: заглавные, мат со звёздочкой внутри любого слова (BULLSHIT, FUCKED, BIG-ASS; звук не трогаем)."""
    import re
    w = s.strip().upper()
    for pat, rep_ in CENSOR:
        w = re.sub(pat, rep_, w)
    return w


def render_sub(words: list[str], active: int, upto: int | None = None) -> tuple[Image.Image, tuple]:
    """RGBA-строка субтитра (по центру, y≈SUB_Y), активное слово жёлтое. → (картинка по рамке, (x, y))."""
    stroke = 8
    px = 86
    toks = [sub_word(w) for w in words]
    line = " ".join(toks)
    while px > 50 and text_w(font(px), line, stroke) > 780:
        px -= 2
    f = font(px)
    tw = text_w(f, line, stroke)
    asc, desc = f.getmetrics()
    hh = asc + desc + 2 * stroke
    im = Image.new("RGBA", (tw + 2 * stroke + 8, hh + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = stroke + 4 - f.getbbox(line, stroke_width=stroke)[0] + stroke
    sp = text_w(f, toks[0] + " " + toks[0], 0) - 2 * text_w(f, toks[0], 0)
    for i, t in enumerate(toks):
        d.text((x, 4 + stroke), t, font=f, fill=YELLOW if i == active else (255, 255, 255), stroke_width=stroke,
               stroke_fill=(0, 0, 0))
        x += text_w(f, t, 0) + sp
    bb = im.getchannel("A").getbbox()
    pos = ((W - (bb[2] - bb[0])) // 2, SUB_Y - (bb[3] - bb[1]) // 2)
    if upto is not None and upto < len(toks) - 1:      # ещё не сказанные слова прозрачные
        keep = Image.new("RGBA", im.size, (0, 0, 0, 0))
        cut = stroke + 4 - f.getbbox(line, stroke_width=stroke)[0] + stroke +             sum(text_w(f, t, 0) + sp for t in toks[:upto + 1]) - sp + stroke + 2
        keep.paste(im.crop((0, 0, int(cut), im.height)), (0, 0))
        im = keep
    im = im.crop(bb)
    return im, pos


# ---------------------------------------------------------------- кадр
def clamp_rect(x, y, w, h):
    x = min(max(0, x), SW - w)
    y = min(max(0, y), SH - h)
    return int(x) // 2 * 2, int(y) // 2 * 2, int(w) // 2 * 2, int(h) // 2 * 2


_LAYOUT: dict = {}


def webcam_rect(cid: str, face: list) -> tuple:
    """Рамка вебки вокруг лица: края неподвижной рамки на медианном кадре (кэш output/_work/diego/layout.json)."""
    lp = WORK / "layout.json"
    if not _LAYOUT and lp.exists():
        _LAYOUT.update(json.loads(lp.read_text(encoding="utf-8")))
    if cid in _LAYOUT:
        return tuple(_LAYOUT[cid])
    src = SRC / f"{cid}.mp4"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vf", "fps=1/3,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, SH, SW).astype(np.float32)
    med = np.median(fr, axis=0)
    cx, cy, fw = face
    gx = np.abs(np.diff(med, axis=1))             # gx[:, x] — граница между x и x+1
    gy = np.abs(np.diff(med, axis=0))
    r0, r1 = int(max(0, cy - 120)), int(min(SH, cy + 120))
    c0, c1 = int(max(0, cx - 160)), int(min(SW, cx + 160))

    def best(prof, lo, hi, edge):
        lo, hi = int(max(1, lo)), int(min(len(prof) - 1, hi))
        if hi - lo < 5:
            return edge
        k = int(np.argmax(prof[lo:hi])) + lo
        return k + 1 if prof[k] > 3 * np.median(prof[lo:hi]) + 2 else edge
    xl = best(gx[r0:r1].mean(0), cx - 700, cx - fw * 1.2, 0)
    xr = best(gx[r0:r1].mean(0), cx + fw * 1.2, cx + 700, SW)
    yt = best(gy[:, c0:c1].mean(1), cy - 450, cy - fw * 1.0, 0)
    yb = best(gy[:, c0:c1].mean(1), cy + fw * 1.0, cy + 450, SH)
    rect = (int(xl), int(yt), int(xr), int(yb))
    _LAYOUT[cid] = rect
    lp.write_text(json.dumps(_LAYOUT, indent=0), encoding="utf-8")
    return rect


def default_rects(cid: str, item: dict, info: dict) -> tuple[tuple, tuple]:
    """Кроп лица (внутри вебки, лицо по центру) и геймплея (мимо вебки) в координатах исходника 1920×1080."""
    fa = (FACE[1] - FACE[0]) / W                 # высота/ширина полосы лица
    ga = (GAME[1] - GAME[0]) / W
    cx, cy, fw = item.get("face_c") or info[cid]["face"]
    xl, yt, xr, yb = item.get("cam") or webcam_rect(cid, [cx, cy, fw])
    if item.get("face"):
        face = tuple(item["face"])
    else:
        w = min(xr - xl - 8, (yb - yt - 8) / fa, fw * item.get("face_k", 5.2))
        h = w * fa
        x = min(max(cx - w / 2, xl + 4), xr - 4 - w)
        y = min(max(cy + fw * 0.15 - h / 2, yt + 4), yb - 4 - h)
        face = clamp_rect(x, y, w, h)
    if item.get("game"):
        game = tuple(item["game"])
    else:
        gw = item.get("game_w", 960)
        right = xl - 8 if (xl > 960 and yt < 700) else SW   # вебка справа → кроп левее её
        gx1 = item.get("game_x1", min(right, 960 + gw / 2))
        gh = gw * ga
        y0 = item.get("game_y0", min(max(0, 540 - gh / 2), 990 - gh))   # ниже 990 — живые субтитры стрима
        game = clamp_rect(gx1 - gw, y0, gw, gh)
    return face, game


class Composer:
    """Склейка кадра на видеокарте (torch): полоса хука, лицо, геймплей, субтитр."""

    def __init__(self, layer: Image.Image, face: tuple, game: tuple):
        import torch
        self.t = torch
        self.dev = hw.device()
        self.dt = torch.float16 if hw.half_ok() else torch.float32
        bb = layer.getchannel("A").getbbox()
        self.layer = (torch_rgba(torch, layer.crop(bb), self.dev, self.dt), (bb[0], bb[1]))
        self.face, self.game = face, game
        self.subs: dict = {}
        lab, self.lab_pos = label_image()
        self.lab = torch_rgba(torch, lab, self.dev, self.dt)

    def sub(self, key, im: Image.Image, pos):
        if key not in self.subs:
            a = torch_rgba(self.t, im, self.dev, self.dt)
            self.subs[key] = (a, pos)
        return self.subs[key]

    def frame(self, src: np.ndarray, sub=None, zoom: float = 1.0) -> np.ndarray:
        t = self.t
        F = t.nn.functional
        s = t.from_numpy(src).to(self.dev, non_blocking=True).permute(2, 0, 1).unsqueeze(0).to(self.dt)
        out = t.empty((H, W, 3), dtype=t.uint8, device=self.dev)
        for (x, y, w, h), (r0, r1), z in ((self.face, FACE, zoom), (self.game, GAME, 1.0)):
            c = s[:, :, y:y + h, x:x + w]
            if z > 1.0005:                            # наезд на лицо: дробный кроп без дрожания (grid_sample)
                th = t.tensor([[[1 / z, 0, 0], [0, 1 / z, 0]]], device=self.dev, dtype=t.float32)
                g = F.affine_grid(th, (1, 3, r1 - r0, W), align_corners=False)
                c = F.grid_sample(c.float(), g, mode="bicubic", padding_mode="border",
                                  align_corners=False).clamp_(0, 255)
            else:
                c = F.interpolate(c, size=(r1 - r0, W), mode="bicubic", align_corners=False,
                                  antialias=(w > W)).clamp_(0, 255)
            out[r0:r1] = c[0].permute(1, 2, 0).round().to(t.uint8)
        for a, (px, py) in ([self.layer] + ([sub] if sub is not None else [])):
            h_, w_ = a.shape[:2]
            reg = out[py:py + h_, px:px + w_].to(self.dt)
            al = a[..., 3:4]
            out[py:py + h_, px:px + w_] = (reg * (1 - al) + a[..., :3] * al).round().to(t.uint8)
        return out.cpu().numpy()


def torch_rgba(t, im: Image.Image, dev, dt):
    a = t.from_numpy(np.asarray(im.convert("RGBA"))).to(dev).to(dt)
    a[..., 3] = a[..., 3] / 255.0
    return a


# ---------------------------------------------------------------- сборка
def load_plan() -> list[dict]:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def seg_frames(segs: list) -> list[tuple[float, int]]:
    """Куски [(a, b)] → [(a на сетке кадров, кадров)]."""
    return [(round(a * FPS) / FPS, max(1, round((b - a) * FPS))) for a, b in segs]


def zoom_plan(cid: str, segs: list, nf: int) -> np.ndarray:
    """Наезд на вебку по кадрам ролика: медленно 1.00 → 1.07 за ролик + резкие наезды ×1.16 на 0.7 с
    на самых громких местах голоса Диего (огибающая чистого голоса, ≥ 3 с между ними, до 3 штук)."""
    z = 1.0 + 0.07 * np.linspace(0, 1, nf)
    vp = WORK / "vocals" / f"{cid}.npy"
    if not vp.exists():
        return z
    a = np.load(vp)
    env = []
    for s0, n in segs:                                 # огибающая голоса в осях ролика, по кадрам
        for k in range(n):
            i0 = int((s0 + k / FPS) * 16000)
            seg = a[i0:i0 + 16000 // FPS]
            env.append(float(np.sqrt((seg ** 2).mean() + 1e-12)) if len(seg) else 0.0)
    env = np.convolve(np.array(env), np.ones(6) / 6, mode="same")
    thr = np.percentile(env, 93)
    peaks: list = []
    for f in np.argsort(-env):
        if env[f] < thr or len(peaks) >= 3:
            break
        if f > FPS * 0.8 and all(abs(f - p) > 3 * FPS for p in peaks):
            peaks.append(int(f))
    for p in peaks:
        z[max(0, p - 3):min(nf, p - 3 + int(0.7 * FPS))] += 0.16
    return z


def read_frames(src: Path, a: float, n: int, cpu: bool = False):
    """Кадры исходника с момента a: распаковка видеокартой (cuvid), кадры — в обычной памяти."""
    gi = ["-i", str(src)] if cpu else G.gpu_input(src)  # cpu — запасной путь: битые GOP Twitch видеокарта
    gi[-2:-2] = ["-ss", f"{a:.4f}"]                   # распаковывает иначе (сверка ловит сдвиг на 1–2 кадра)                   # -ss всегда (и 0): кадры с отрицательным временем не берём
    # кадры исходника как есть, без пересчёта частоты (fps=30 на «плавающих» метках Twitch дублирует/выкидывает)
    cmd = ["ffmpeg", "-v", "error", *gi, "-fps_mode", "passthrough", "-frames:v", str(n),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=SW * SH * 3 * 4)
    fsz = SW * SH * 3
    got = 0
    while got < n:
        buf = p.stdout.read(fsz)
        if len(buf) < fsz:
            break
        got += 1
        yield np.frombuffer(buf, np.uint8).reshape(SH, SW, 3)
    p.stdout.close()
    p.wait()


def build(item: dict, out: Path, info: dict, tmp: Path, cpu: bool = False) -> dict:
    cid = item["id"]
    src = SRC / f"{cid}.mp4"
    wv = WORK / "asr_v" / f"{cid}.json"                # время слов по чистому голосу (asr_vocals.py)
    words = json.loads((wv if wv.exists() else WORK / "asr" / f"{cid}.json").read_text(encoding="utf-8"))
    band, tboxes = overlay_image(item["hook"], item.get("ovl") or (load_plan().index(item) % 5 + 1))
    face, game = default_rects(cid, item, info)
    comp = Composer(band, face, game)
    sg = [list(x) for x in item["segs"]]
    first = [w for w in words if w[1] > sg[0][0] + 0.05 and w[0] < sg[0][1]]
    if first and first[0][0] - sg[0][0] > 1.5 and not item.get("keep_intro"):   # сразу в действие: без тишины
        sg[0][0] = round(first[0][0] - 0.6, 2)
    segs = seg_frames(sg)
    nf = sum(n for _, n in segs)
    # субтитры: время → (ключ, картинка) в осях готового ролика
    timeline = []                                      # (t_out0, t_out1, words, active)
    off = 0.0
    for a, n in segs:
        b = a + n / FPS
        for ch in chunks(words, a, b):
            for i, (wa, wb, _s) in enumerate(ch):
                s0 = max(wa, a) - a + off
                nxt = ch[i + 1][0] if i + 1 < len(ch) else wb + 0.3
                if nxt - wb > 0.6:                      # длинная пауза — строка уходит
                    nxt = wb + 0.3
                s1 = min(max(wb, nxt), b) - a + off
                timeline.append((s0, s1, tuple(w[2] for w in ch), i))
        off += n / FPS
    timeline.sort()
    sub_boxes = []
    part = tmp / f"{out.stem}.part.mp4"
    afilt = []
    for i, (a, n) in enumerate(segs):
        d = n / FPS
        afilt.append(f"[1:a]atrim={a:.4f}:{a + d:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.02,afade=t=out:st={max(0, d - 0.02):.4f}:d=0.02[a{i}]")
    graph = ";".join(afilt) + ";" + "".join(f"[a{i}]" for i in range(len(segs))) + \
        f"concat=n={len(segs)}:v=0:a=1,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[ao]"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", str(src), "-filter_complex", graph, "-map", "0:v",
                            "-map", "[ao]", *ENC, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                            *G.CLEAN, str(part)], stdin=subprocess.PIPE)
    # NB: -pix_fmt yuv420p здесь — для входа rgb24 (кадры из памяти), иначе NVENC берёт 4:4:4
    zooms = zoom_plan(cid, segs, nf)
    f_out = 0
    plan_idx = []                                     # для сверки: (сегмент, кадр сегмента)
    q: list = []
    lock = threading.Lock()
    for si, (a, n) in enumerate(segs):
        k = 0
        for fr in read_frames(src, a, n, cpu):
            t_out = f_out / FPS
            sub = None
            for s0, s1, ws, act in timeline:
                if s0 <= t_out < s1:
                    key = (ws, act)
                    if key not in comp.subs:
                        im, pos = render_sub(list(ws), act, act)
                        sub_boxes.append((pos[0], pos[1], pos[0] + im.width, pos[1] + im.height))
                    sub = comp.sub(key, im, pos) if key not in comp.subs else comp.subs[key]
                    break
            enc.stdin.write(comp.frame(fr, sub, float(zooms[min(f_out, len(zooms) - 1)])).tobytes())
            plan_idx.append((si, k))
            f_out += 1
            k += 1
        if k < n:
            print(f"  {cid}: кусок {si} дал {k} из {n} кадров", flush=True)
    enc.stdin.close()
    enc.wait()
    if enc.returncode != 0:
        raise RuntimeError(f"{cid}: ffmpeg {enc.returncode}")
    del q, lock
    boxes = tboxes + sub_boxes
    zone = [e for b in boxes for e in check_box(W, H, tuple(int(v) for v in b))]
    return dict(part=part, nf=f_out, plan=plan_idx, segs=segs, face=face, game=game, zone=zone)


def frame_check(item: dict, res: dict, margin: float = 0.8, junk: float = 16.0) -> tuple[list, set]:
    """Каждый кадр полосы геймплея ролика против кадра исходника по плану (k−3…k+3): фриз / рывок / мусор.
    → (ошибки, кадры ролика, где повтор есть в самом исходнике — их bad_frames не считает браком)."""
    q = 8
    gw, gh = W // q, (CHECK[1] - CHECK[0]) // q
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(res["part"]), "-vf",
                          f"crop={W}:{CHECK[1] - CHECK[0]}:0:{CHECK[0]},scale={gw}:{gh}:flags=area,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    out = np.frombuffer(raw, np.uint8).reshape(-1, gh, gw).astype(np.float32)
    if len(out) != res["nf"]:
        return [("кадров", len(out), res["nf"])], set()
    x, y, w, h = res["game"]
    sc = h / (GAME[1] - GAME[0])                      # строки CHECK в координатах исходника
    y, h = round(y + (CHECK[0] - GAME[0]) * sc), round((CHECK[1] - CHECK[0]) * sc)
    src = SRC / f"{item['id']}.mp4"
    flags, src_rep = [], set()
    f = 0
    for si, (a, n) in enumerate(res["segs"]):
        a0 = max(0.0, a - 4 / FPS)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a0:.4f}", "-i", str(src), "-fps_mode", "passthrough",
                              "-vf", f"crop={w}:{h}:{x}:{y},scale={gw}:{gh}:flags=area,format=gray",
                              "-frames:v", str(n + 30), "-f", "rawvideo", "-"], capture_output=True).stdout
        ref = np.frombuffer(raw, np.uint8).reshape(-1, gh, gw).astype(np.float32)
        # где в эталоне начинается кусок: по первым 5 кадрам (вырезка с -ss a0 даёт ~4 кадра раньше)
        sh = min(range(0, min(24, len(ref) - 5)),
                 key=lambda s0: sum(float(np.abs(out[f + j] - ref[s0 + j]).mean()) for j in range(min(5, n))))
        for k in range(n):
            if f >= len(out):
                break
            kk = sh + k
            if kk >= 1 and kk < len(ref) and float(np.abs(ref[kk] - ref[kk - 1]).mean()) < 0.35:
                src_rep.add(f)
            d = {dk: float(np.abs(out[f] - ref[kk + dk]).mean()) for dk in range(-3, 4) if 0 <= kk + dk < len(ref)}
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((f, "мусор", round(d[best], 1)))
            elif best != 0 and d[0] - d[best] > margin and                     float(np.abs(ref[kk] - ref[kk + best]).mean()) > margin:   # соседний кадр исходника не копия
                flags.append((f, best, round(d[0] - d[best], 2)))
            f += 1
    return flags, src_rep


def qa_sheet(paths: list[Path], dest: Path):
    """Лист: кадр из середины каждого ролика с рамкой безопасной зоны."""
    ims = []
    for p in paths:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(p)], capture_output=True, text=True).stdout.strip() or 1)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{dur * 0.4:.2f}", "-i", str(p), "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(H, W, 3))
        ims.append(draw_overlay(im).resize((360, 640)))
    cols = min(6, len(ims))
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (360 * cols, 640 * rows))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 360, (i // cols) * 640))
    sheet.save(dest, quality=82)


def crop_sheet(plan: list[dict], info: dict, dest: Path):
    """QA кропов: для каждого клипа — полоса лица и геймплея по плану (кадр из середины)."""
    tiles = []
    for it in plan:
        src = SRC / f"{it['id']}.mp4"
        a, b = it["segs"][0][0], it["segs"][-1][1]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{(a + b) / 2:.2f}", "-i", str(src), "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(SH, SW, 3)
        layer, _ = overlay_image(it["hook"], it.get("ovl", 1))
        face, game = default_rects(it["id"], it, info)
        im = Image.new("RGB", (W, H))
        lab, lpos = label_image()
        for (x, y, w, h), (r0, r1) in ((face, FACE), (game, GAME)):
            im.paste(Image.fromarray(fr[y:y + h, x:x + w]).resize((W, r1 - r0), Image.Resampling.BICUBIC), (0, r0))
        tiles.append(im.resize((270, 480)))
    cols = min(8, len(tiles))
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (270 * cols, 480 * rows))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * 270, (i // cols) * 480))
    sheet.save(dest, quality=80)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    from core.farm_node import Claims, Progress, local_dir
    plan = load_plan()
    info = json.loads(INFO.read_text(encoding="utf-8"))
    if args.only:
        keep = set(args.only.split(","))
        plan = [p for i, p in enumerate(plan, 1) if str(i) in keep or p["id"] in keep]
    if args.qa:
        crop_sheet(plan, info, WORK / "qa_crops.jpg")
        print("лист кропов:", WORK / "qa_crops.jpg")
        return
    if args.test:
        plan = plan[:args.test]
    out_dir = (R / "output" / args.out if args.out and not Path(args.out).is_absolute() else Path(args.out))         if args.out else R / "output" / (
        "diegoloveless_1_test" if (args.test or args.only) else f"diegoloveless_1_{len(load_plan())}")
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = local_dir(WORK / "tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    claims = Claims(WORK / "claims" / out_dir.name)
    prog = Progress("DiegoLoveless")
    from core.gpu_slots import gpu_slot
    done, bad = [], []
    for n, it in enumerate(plan, 1):
        num = load_plan().index(next(p for p in load_plan() if p["id"] == it["id"])) + 1
        dest = out_dir / f"diegoloveless_{num:02d}_1.mp4"
        key = dest.stem
        if dest.exists() or not claims.take(key):
            continue
        prog("сборка", len(done), len(plan))
        t0 = time.time()
        try:
            with gpu_slot():
                res = build(it, dest, info, tmp)
            fc, src_rep = frame_check(it, res)
            if fc and not any(x[1] == "мусор" for x in fc):    # сдвиг 1–2 кадра: распаковать процессором
                print(f"{num:02d}: сверка {fc[:3]} — пересборка с распаковкой процессором", flush=True)
                with gpu_slot():
                    res = build(it, dest, info, tmp, cpu=True)
                fc, src_rep = frame_check(it, res)
            bf = [i for i in G.bad_frames(res["part"]) if i not in src_rep and i - 1 not in src_rep]
            ok = not bf and not fc and not res["zone"]
            print(f"{num:02d} {it['id'][:28]}: {res['nf'] / FPS:.1f} с, {time.time() - t0:.0f} с сборки, "
                  f"bad={bf[:5]} сверка={fc[:5]} зона={res['zone'][:3]}", flush=True)
            if ok:
                tmpd = dest.with_suffix(".part.mp4")
                shutil.copyfile(res["part"], tmpd)            # временные файлы ноутбука — на его диске
                os.replace(tmpd, dest)
                Path(res["part"]).unlink(missing_ok=True)
                claims.done(key)
                done.append(dest)
            else:
                bad.append((num, bf[:5], fc[:5], res["zone"][:3]))
                claims.drop(key)
        except Exception as e:  # noqa: BLE001
            print(f"{num:02d} {it['id']}: ОШИБКА {e!r}", flush=True)
            claims.drop(key)
            bad.append((num, repr(e)))
    prog.close()
    allp = sorted(out_dir.glob("*.mp4"))
    if allp:
        qa_sheet(allp, WORK / f"qa_{out_dir.name}.jpg")
    print(f"готово {len(done)}, брак {len(bad)}: {bad}", flush=True)


if __name__ == "__main__":
    main()
