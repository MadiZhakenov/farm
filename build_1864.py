#!/usr/bin/env python3
"""1864 OneState STATE9CNL — ещё 700 TT + 700 YT к 1701, 4 новые концепции нижней панели (по кругу):
  chat    — переписка: друг кидает код → «WAIT… $10,000»
  notes   — заметки: галочка на «type STATE9CNL in OneState» → «+$10,000»
  scratch — скретч-карта: монетка стирает фольгу → код и $10,000
  lock    — экран блокировки: уведомления от друга с кодом → OneState «$10,000 added»
Сверху — геймплей OneState и подпись своей концепции (как 1701: build_1701.build/check/Planner/Claims, ПК + ноутбук).
Уникальность — только бесплатная (разные куски, кроп, панель, тексты, музыка), без проверки пар (правило 24.11).

  python build_1864.py --prep
  python build_1864.py --test
  python build_1864.py --batch --tt 700 --yt 700 --jobs 6
"""
from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1701 as B  # noqa: E402

ID = 1864
W, H, FPS, DUR, SR = B.W, B.H, B.FPS, B.DUR, B.SR
NF = B.NF
CODE = B.CODE
WORK = ROOT / "output" / "_work" / "1864"
PREP = WORK / "prep"
CONCEPTS = ["chat", "notes", "scratch", "lock"]
NV = 8                                                   # заготовок панели на концепцию
X0, X1, YMAX = 140, 940, 1540                            # безопасная зона 9:16

TEXTS = {
    "chat": [["my friend sent this in the group chat", "and left me on read 😭"], ["POV: your cousin knows", "the secret code"],
             ["when the group chat actually", "comes in clutch"], ["bro said “don't share this”", "so i'm sharing it"],
             ["i thought it was a scam…", "it wasn't 💀"]],
    "notes": [["my to-do list today", "(only one thing mattered)"], ["found this in my brother's notes app 👀"],
              ["productive day:", "did exactly one thing"], ["things i'm not telling anyone", "(except you)"],
              ["my notes app is a gold mine"]],
    "scratch": [["scratch it before", "they take it down 🤫"], ["POV: you scratch the card", "and it's actually real"],
                ["i don't usually win anything", "but this time…"], ["one scratch.", "that's all it took"],
                ["wait for the number 😳"]],
    "lock": [["woke up to this", "on my lock screen 😳"], ["my phone at 3am:"],
             ["she texted me a code", "and i didn't ask questions"], ["unknown number sent me this", "and honestly? worth it"],
             ["notifications i actually like seeing"]],
}


# ───────────────────────── шрифты, эмодзи ─────────────────────────
_FC: dict = {}


def F(px: int, w: str = "r") -> ImageFont.FreeTypeFont:
    names = {"r": ("segoeui.ttf",), "sb": ("seguisb.ttf", "segoeuib.ttf"), "b": ("segoeuib.ttf",),
             "bl": ("seguibl.ttf", "segoeuib.ttf"), "l": ("segoeuil.ttf", "segoeui.ttf")}[w]
    k = (px, w)
    if k not in _FC:
        for n in names:
            try:
                _FC[k] = ImageFont.truetype(n, px)
                break
            except OSError:
                continue
    return _FC[k]


_EM: dict = {}


def is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o == 0x2705


def emoji(ch: str, px: int):
    if (ch, px) not in _EM:
        import assemble_ugc_reels as A
        _EM[(ch, px)] = A._apple_emoji_rgba(ch, px)
    return _EM[(ch, px)]


def tlen(text: str, f) -> float:
    return sum(f.size * 1.12 if is_emoji(c) else f.getlength(c) for c in text if c != "️")


def draw_t(im: Image.Image, x: float, cy: float, text: str, f, fill, chk: tuple | None = None) -> float:
    """Текст с эмодзи Apple, x — левый край, cy — середина строки. chk=(ht,) — проверка безопасной зоны."""
    d = ImageDraw.Draw(im)
    x0 = x
    buf = ""
    for c in text + "\0":
        if c == "️":
            continue
        if c == "\0" or is_emoji(c):
            if buf:
                d.text((x, cy), buf, font=f, fill=fill, anchor="lm")
                x += f.getlength(buf)
                buf = ""
            if c != "\0":
                e = emoji(c, int(f.size * 1.0))
                if e is not None:
                    im.paste(e, (int(x + f.size * 0.06), int(cy - e.height / 2)), e)
                x += f.size * 1.12
        else:
            buf += c
    if chk is not None:
        ht = chk[0]
        assert x0 >= X0 - 1 and x <= X1 + 1 and ht + cy + f.size / 2 <= YMAX, f"текст вне зоны: {text} x{x0:.0f}-{x:.0f} y{ht + cy:.0f}"
    return x


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


# ───────────────────────── звуки ─────────────────────────
def _snd(path: Path, sec: float, g: float) -> np.ndarray:
    return B._load_audio(path)[: int(SR * sec)] * g


def tone(freqs, sec, decay, g=0.5) -> np.ndarray:
    t = np.arange(int(SR * sec)) / SR
    s = sum(a * np.sin(2 * np.pi * f * t) for a, f in freqs) * np.exp(-t * decay) * g
    return np.stack([s, s], 1).astype(np.float32)


def write_sfx(out: Path, events: list) -> None:
    buf = np.zeros((int(SR * (DUR + 0.5)), 2), np.float32)
    for snd, t, g in events:
        i = int(t * SR)
        j = min(len(buf), i + len(snd))
        if i < len(buf):
            buf[i:j] += snd[: j - i] * g
    buf = np.clip(buf, -1, 1)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())


def coins(t0: float, t1: float, rng: random.Random) -> list:
    ev, t = [], t0
    while t < t1:
        ev.append((B._coin("clink"), t, rng.uniform(0.4, 0.7)))
        t += rng.uniform(0.08, 0.12)
    return ev


DING = None


def ding() -> np.ndarray:
    global DING
    if DING is None:
        DING = np.concatenate([tone([(0.5, 1568), (0.3, 3136)], 0.12, 18), tone([(0.5, 2093), (0.3, 4186)], 0.35, 9)])
    return DING


# ───────────────────────── панели ─────────────────────────
def vinfo(v: int) -> dict:
    c = CONCEPTS[v // NV]
    k = v % NV
    r = random.Random(18640 + v)
    ht = {"lock": [780, 790, 800], "chat": [820, 860, 900], "notes": [840, 880, 900], "scratch": [840, 880, 900]}[c][k % 3]
    return dict(v=v, c=c, k=k, ht=ht, hb=H - ht, dark=k % 2 == 1, r=r, script=k % 3, lim=YMAX - ht - 24)


def panel_chat(vi: dict):
    hb, dark, ht = vi["hb"], vi["dark"], vi["ht"]
    bg = (0, 0, 0) if dark else (255, 255, 255)
    inc_bg, inc_fg = ((38, 38, 41), (255, 255, 255)) if dark else ((233, 233, 235), (0, 0, 0))
    out_bg = (10, 132, 255)
    name = ["Mia 🫶", "bro", "Jake", "Emma ✨", "the boys", "Liam", "sis 💅", "Noah"][vi["k"]]
    S = [[("in", "yo type this in onestate rn", 0.4), ("code", CODE, 1.1), ("out", "what is it", 2.1), ("in", "just do it 💀", 2.8),
          ("out", "WAIT", 4.3), ("out", "$10,000??? 😭", 4.9)],
         [("in", "don't share this with anyone", 0.4), ("code", CODE, 1.2), ("out", "ok?? what do i do", 2.2),
          ("in", "promo code in onestate", 2.9), ("out", "BRO", 4.4), ("out", "it gave me $10,000 😭", 5.0)],
         [("in", "code for onestate 🤫", 0.4), ("code", CODE, 1.1), ("out", "is this real", 2.0), ("in", "try it", 2.7),
          ("out", "I'M RICH 😭", 4.4), ("out", "$10,000 just landed", 5.0)]][vi["script"]]
    jit = vi["r"].uniform(-0.1, 0.15)
    S = [(a, b, t + jit) for a, b, t in S]
    f, fc = F(54), F(78, "b")

    def bubble(kind: str, text: str) -> Image.Image:
        ff = fc if kind == "code" else f
        tw = tlen(text, ff)
        pw, ph = 34, 22 if kind != "code" else 30
        bw, bh = int(tw + 2 * pw), int(ff.size * 1.25 + 2 * ph)
        im = Image.new("RGBA", (bw, bh + (34 if kind == "code" else 0)), (0, 0, 0, 0))
        col = out_bg if kind == "out" else inc_bg
        ImageDraw.Draw(im).rounded_rectangle((0, 0, bw, bh), 42, fill=col)
        draw_t(im, pw, bh / 2, text, ff, (255, 255, 255) if kind == "out" else inc_fg)
        if kind == "code":
            ImageDraw.Draw(im).text((12, bh + 18), "tap to copy", font=F(28), fill=(140, 140, 146), anchor="lm")
        return im

    def typing() -> Image.Image:
        im = Image.new("RGBA", (150, 90), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, 150, 90), 42, fill=inc_bg)
        return im

    bubs = [(k, bubble(k, t), t0) for k, t, t0 in S]
    top0, gap = 176, 16
    ys, y = [], top0
    for k, b, _ in bubs:
        ys.append(y)
        y += b.height + gap
    head = Image.new("RGB", (W, hb), bg)
    d = ImageDraw.Draw(head)
    d.ellipse((W // 2 - 42, 14, W // 2 + 42, 98), fill=(150, 156, 170))
    d.text((W // 2, 56), name[0].upper(), font=F(42, "sb"), fill=(255, 255, 255), anchor="mm")
    nw = tlen(name, F(32))
    draw_t(head, W // 2 - nw / 2, 128, name, F(32), (230, 230, 235) if dark else (20, 20, 20))
    d.line((0, 158, W, 158), fill=(40, 40, 44) if dark else (225, 225, 228), width=2)

    def off_for(n: int) -> float:
        if n == 0:
            return 0.0
        bot = ys[n - 1] + bubs[n - 1][1].height
        return max(0.0, bot - vi["lim"])

    def frame(t: float) -> Image.Image:
        n = sum(1 for _, _, t0 in bubs if t >= t0)
        o_prev, o_now = off_for(max(0, n - 1)), off_for(n)
        age = t - bubs[n - 1][2] if n else 9
        off = o_prev + (o_now - o_prev) * ease(age / 0.22)
        im = head.copy()
        body = Image.new("RGBA", (W, hb), (0, 0, 0, 0))
        for i in range(n):
            k, b, t0 = bubs[i]
            a = t - t0
            s = 0.8 + 0.2 * ease(a / 0.16)
            bb = b if s >= 0.999 else b.resize((max(1, int(b.width * s)), max(1, int(b.height * s))))
            x = (X1 - 10 - bb.width) if k == "out" else X0 + 10
            y = int(ys[i] - off)
            if y + b.height < 160:
                continue
            body.alpha_composite(bb, (int(x), max(0, y)))
        nxt = next((j for j in range(n, len(bubs)) if bubs[j][0] != "out"), None)
        if nxt is not None and nxt == n and bubs[n][2] - 0.55 <= t < bubs[n][2]:
            tb = typing()
            y = int((ys[n - 1] + bubs[n - 1][1].height + gap if n else top0) - off_for(n) * 0 - off)
            if y + tb.height <= vi["lim"] + 30:
                body.alpha_composite(tb, (X0 + 10, y))
                dd = ImageDraw.Draw(body)
                for j in range(3):
                    ph = 0.5 + 0.5 * math.sin(t * 9 - j * 0.9)
                    c = int(120 + 100 * ph)
                    dd.ellipse((X0 + 40 + j * 34, y + 36, X0 + 60 + j * 34, y + 56), fill=(c, c, c + 4))
        body.paste((0, 0, 0, 0), (0, 0, W, 160))
        im.paste(body, (0, 0), body)
        return im

    rng = vi["r"]
    pop = _snd(B.POP, 0.4, 0.6)
    swoosh = tone([(0.4, 900), (0.3, 1350)], 0.12, 25, 0.35)
    ev = [(pop if k != "out" else swoosh, t0, 1.0) for k, _, t0 in bubs]
    tl = bubs[-1][2]
    ev += [(B._coin("kaching"), tl + 0.05, 0.9)] + coins(tl + 0.1, tl + 0.9, rng)
    return frame, ev


def panel_notes(vi: dict):
    hb, dark, ht = vi["hb"], vi["dark"], vi["ht"]
    bg = (28, 28, 30) if dark else (255, 252, 242)
    fg = (240, 240, 240) if dark else (25, 25, 25)
    gold = (232, 172, 10)
    S = [("today 📝", ["gym", "call mom back", f"type {CODE} in OneState", "$$$"], [], [2, 3], "+$10,000 💰 worth it"),
         ("codes 🤫", [f"{CODE} — OneState", "don't tell anyone", "seriously"], [], [0], "it works. $10,000 💰"),
         ("monday", ["wake up", "coffee", f"{CODE} in OneState", "get rich"], [0, 1], [2, 3], "done ✅ $10,000")][vi["script"]]
    title, items, pre, later, typed = S
    f, ft = F(52), F(68, "b")
    lh = 86
    y_it = 244
    base = Image.new("RGB", (W, hb), bg)
    d = ImageDraw.Draw(base)
    d.text((X0 + 10, 54), "‹ Folders", font=F(38), fill=gold, anchor="lm")
    d.text((X1 - 10, 54), "Done", font=F(38, "sb"), fill=gold, anchor="rm")
    draw_t(base, X0 + 10, 150, title, ft, fg, (ht,))
    jit = vi["r"].uniform(-0.1, 0.2)
    t_check = {i: 1.0 + jit + 0.9 * j for j, i in enumerate(later)}
    t_type0 = max(t_check.values()) + 0.6
    dt = 0.055
    rng = vi["r"]

    def frame(t: float) -> Image.Image:
        im = base.copy()
        d = ImageDraw.Draw(im)
        for i, it in enumerate(items):
            cy = y_it + i * lh
            done = i in pre or (i in t_check and t >= t_check[i])
            cx = X0 + 32
            if done:
                a = 1.0 if i in pre else ease((t - t_check[i]) / 0.15)
                r = 26 * (0.6 + 0.4 * a)
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=gold)
                d.line([(cx - 10, cy), (cx - 3, cy + 8), (cx + 11, cy - 9)], fill=(255, 255, 255), width=5)
            else:
                d.ellipse((cx - 26, cy - 26, cx + 26, cy + 26), outline=(150, 150, 150), width=3)
            x = X0 + 82
            if CODE in it and i in t_check:
                k = it.index(CODE)
                hx = x + f.getlength(it[:k])
                hw = f.getlength(CODE) * ease((t - t_check[i] - 0.1) / 0.6)
                if hw > 0:
                    d.rectangle((hx - 4, cy - 30, hx + hw + 4, cy + 30), fill=(255, 226, 90) if not dark else (120, 96, 10))
            draw_t(im, x, cy, it, f, (130, 130, 130) if done and CODE not in it else fg, (ht,))
        if t >= t_type0:
            n = min(len(typed), int((t - t_type0) / dt) + 1)
            cy = y_it + len(items) * lh + 14
            draw_t(im, X0 + 10, cy, typed[:n], F(56, "sb"), gold if not dark else (255, 200, 60), (ht,))
            if n < len(typed) or int(t * 2.4) % 2 == 0:
                x = X0 + 14 + tlen(typed[:n], F(56, "sb"))
                d.rectangle((x, cy - 32, x + 4, cy + 32), fill=gold)
        return im

    click = _snd(B.CLICK, 0.08, 0.5)
    pop = _snd(B.POP, 0.4, 0.6)
    ev = [(pop, tc, 0.9) for tc in t_check.values()]
    ev += [(click, t_type0 + i * dt, 0.7) for i, c in enumerate(typed) if c != " "]
    te = t_type0 + len(typed) * dt
    ev += [(B._coin("kaching"), te + 0.05, 0.9)] + coins(te + 0.1, te + 0.9, rng)
    return frame, ev


def panel_scratch(vi: dict):
    hb, ht = vi["hb"], vi["ht"]
    th = [((60, 20, 110), (20, 10, 50)), ((10, 70, 80), (5, 25, 35)), ((20, 30, 90), (8, 10, 35)), ((110, 20, 60), (40, 8, 25))][vi["k"] % 4]
    gold = (255, 205, 50)
    g = np.linspace(0, 1, hb)[:, None, None]
    bgarr = (np.array(th[0])[None, None] * (1 - g) + np.array(th[1])[None, None] * g).repeat(W, 1).astype(np.uint8)
    base = Image.fromarray(bgarr)
    d = ImageDraw.Draw(base)
    d.text((W // 2, 64), "SCRATCH & WIN", font=F(58, "bl"), fill=gold, anchor="mm")
    cx0, cy0, cx1, cy1 = X0 + 10, 130, X1 - 10, min(560, vi["lim"] - 10)
    cw, ch = cx1 - cx0, cy1 - cy0
    under = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    u = ImageDraw.Draw(under)
    u.rounded_rectangle((0, 0, cw, ch), 30, fill=(255, 255, 255))
    u.text((cw // 2, ch * 0.17), "YOUR PROMO CODE", font=F(32, "sb"), fill=(120, 120, 128), anchor="mm")
    u.text((cw // 2, ch * 0.42), CODE, font=F(100, "bl"), fill=(20, 20, 26), anchor="mm")
    u.line((60, ch * 0.62, cw - 60, ch * 0.62), fill=(225, 225, 230), width=3)
    u.text((cw // 2, ch * 0.80), "= $10,000 CASH", font=F(66, "bl"), fill=(230, 160, 0), anchor="mm",
           stroke_width=2, stroke_fill=(150, 90, 0))
    foil_a = np.zeros((ch, cw, 3), np.float32)
    yy, xx = np.mgrid[0:ch, 0:cw]
    foil_a[:] = (178 + 40 * np.sin((xx + yy) / 26.0))[..., None] + np.array([0, 2, 8])
    foil = Image.fromarray(np.clip(foil_a, 0, 255).astype(np.uint8)).convert("RGBA")
    fd = ImageDraw.Draw(foil)
    fd.text((cw // 2, ch // 2), "SCRATCH HERE", font=F(70, "bl"), fill=(120, 124, 135), anchor="mm")
    rmask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(rmask).rounded_rectangle((0, 0, cw, ch), 30, fill=255)
    rng = vi["r"]
    t0, t1 = 0.6 + rng.uniform(0, 0.2), 3.5 + rng.uniform(0, 0.3)
    rows = 5
    pts = []
    for i in range(rows):
        y = ch * (i + 0.5) / rows
        xs = [40, cw - 40] if i % 2 == 0 else [cw - 40, 40]
        pts += [(xs[0], y), (xs[1], y + ch / rows * 0.5)]
    seg = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    L = sum(seg)

    def pos(s: float):
        s *= L
        for i, l in enumerate(seg):
            if s <= l:
                a = s / l
                return pts[i][0] + (pts[i + 1][0] - pts[i][0]) * a, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * a
            s -= l
        return pts[-1]

    mask = Image.new("L", (cw, ch), 255)
    md = ImageDraw.Draw(mask)
    state = {"s": 0.0}
    t_rev = t1 + 0.35

    def frame(t: float) -> Image.Image:
        im = base.copy()
        s = min(1.0, max(0.0, (t - t0) / (t1 - t0)))
        while state["s"] < s:
            state["s"] = min(s, state["s"] + 0.004)
            x, y = pos(state["s"])
            md.ellipse((x - 66, y - 66, x + 66, y + 66), fill=0)
        if t > t_rev:
            pulse = 0.5 + 0.5 * math.sin((t - t_rev) * 6)
            glow = Image.new("L", (W, hb), 0)
            ImageDraw.Draw(glow).rounded_rectangle((cx0 - 30, cy0 - 30, cx1 + 30, cy1 + 30), 50, fill=int(90 + 80 * pulse))
            glow = glow.filter(ImageFilter.GaussianBlur(28))
            im = Image.composite(Image.new("RGB", (W, hb), gold), im, glow)
        card = under.copy()
        fm = mask if t < t1 else mask.point(lambda p: int(p * max(0.0, 1 - (t - t1) / 0.3)))
        card.alpha_composite(Image.composite(foil, Image.new("RGBA", (cw, ch), (0, 0, 0, 0)), fm))
        im.paste(card, (cx0, cy0), Image.composite(card.split()[3], Image.new("L", (cw, ch), 0), rmask))
        if t0 <= t <= t1 + 0.1:
            x, y = pos(s)
            dd = ImageDraw.Draw(im)
            X, Y = cx0 + x + 30, cy0 + y + 30
            dd.ellipse((X - 46, Y - 46, X + 46, Y + 46), fill=(240, 190, 40), outline=(160, 110, 0), width=5)
            dd.text((X, Y), "$", font=F(56, "bl"), fill=(150, 100, 0), anchor="mm")
        return im

    n = int(SR * (t1 - t0))
    tt = np.arange(n) / SR
    noise = np.random.RandomState(vi["v"]).randn(n).astype(np.float32)
    noise = np.convolve(noise, np.ones(6) / 6, "same") - np.convolve(noise, np.ones(60) / 60, "same")
    env = 0.55 + 0.45 * np.abs(np.sin(tt * 2 * np.pi * 3.2))
    scr = (noise * env * 0.35)[:, None].repeat(2, 1)
    ev = [(scr, t0, 1.0), (B._coin("kaching"), t_rev, 1.0)] + coins(t_rev + 0.1, t_rev + 1.0, rng)
    return frame, ev


def panel_lock(vi: dict):
    hb, ht = vi["hb"], vi["ht"]
    rng = vi["r"]
    pal = [((255, 140, 120), (90, 60, 160)), ((60, 120, 220), (20, 30, 80)), ((250, 190, 120), (200, 80, 120)),
           ((40, 160, 150), (20, 40, 90))][vi["k"] % 4]
    g = np.linspace(0, 1, hb)[:, None, None]
    arr = (np.array(pal[0])[None, None] * (1 - g) + np.array(pal[1])[None, None] * g).repeat(W, 1).astype(np.uint8)
    base = Image.fromarray(arr)
    blob = Image.new("L", (W, hb), 0)
    ImageDraw.Draw(blob).ellipse((rng.randint(-200, 500), rng.randint(0, 300), rng.randint(700, 1300), rng.randint(500, 900)), fill=120)
    base = Image.composite(Image.new("RGB", (W, hb), (255, 255, 255)), base, blob.filter(ImageFilter.GaussianBlur(120)))
    d = ImageDraw.Draw(base)
    clock = rng.choice(["3:12", "2:47", "3:04", "1:58", "7:02", "11:41"])
    d.text((W // 2, 36), rng.choice(["Tuesday, November 25", "Wednesday, November 26", "Friday, November 28"]),
           font=F(34, "sb"), fill=(255, 255, 255), anchor="mm")
    d.text((W // 2, 128), clock, font=F(132, "sb"), fill=(255, 255, 255), anchor="mm")
    for bx in (170, W - 170):
        d.ellipse((bx - 58, hb - 250, bx + 58, hb - 134), fill=(40, 40, 50))
    d.rounded_rectangle((152, hb - 222, 188, hb - 160), 10, outline=(235, 235, 235), width=5)
    d.rounded_rectangle((W - 206, hb - 210, W - 134, hb - 170), 10, outline=(235, 235, 235), width=5)
    d.ellipse((W - 184, hb - 204, W - 156, hb - 176), outline=(235, 235, 235), width=4)
    d.rounded_rectangle((W // 2 - 140, hb - 40, W // 2 + 140, hb - 30), 5, fill=(255, 255, 255))
    who = ["Mia", "bro", "Unknown", "Jake", "Emma", "Liam", "sis", "Noah"][vi["k"]]
    S = [[("msg", who, CODE, 0.5), ("msg", who, "type it in OneState 🤫", 1.5), ("os", "OneState", f"Code {CODE} activated ✅", 3.0),
          ("os", "OneState", "💰 $10,000 added to your balance", 4.0)],
         [("msg", who, CODE, 0.5), ("msg", who, "don't ask. just type it", 1.4), ("os", "OneState", "Promo code accepted ✅", 2.9),
          ("os", "OneState", "💰 +$10,000 cash", 3.9)],
         [("msg", who, CODE, 0.5), ("msg", who, "onestate promo code. go", 1.4), ("os", "OneState", f"Code {CODE} activated ✅", 3.0),
          ("os", "OneState", "💰 $10,000 added to your balance", 4.0)]][vi["script"]]
    jit = rng.uniform(-0.1, 0.2)
    S = [(a, b, c, t + jit) for a, b, c, t in S]
    cw, chh, gap, top = X1 - X0, 150, 12, 226

    def card(kind: str, title: str, body: str) -> Image.Image:
        im = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
        dd = ImageDraw.Draw(im)
        dd.rounded_rectangle((0, 0, cw, chh), 36, fill=(245, 245, 248, 215))
        if kind == "msg":
            dd.rounded_rectangle((20, 34, 102, 116), 20, fill=(52, 199, 89))
            dd.ellipse((36, 52, 86, 92), fill=(255, 255, 255))
            dd.polygon([(42, 84), (36, 102), (58, 90)], fill=(255, 255, 255))
        else:
            dd.rounded_rectangle((20, 34, 102, 116), 20, fill=(18, 18, 28))
            dd.text((61, 75), "OS", font=F(38, "bl"), fill=(250, 204, 40), anchor="mm")
        dd.text((122, 50), title, font=F(36, "b"), fill=(20, 20, 20), anchor="lm")
        dd.text((cw - 24, 50), "now", font=F(30), fill=(120, 120, 126), anchor="rm")
        draw_t(im, 122, 104, body, F(34), (25, 25, 25))
        return im

    cards = [(card(k, a, b), t0) for k, a, b, t0 in S]

    def frame(t: float) -> Image.Image:
        im = base.copy().convert("RGBA")
        shown = [(c, t0) for c, t0 in cards if t >= t0]
        n = len(shown)
        if n:
            age = t - shown[-1][1]
            slide = ease(age / 0.25)
            for j, (c, t0) in enumerate(reversed(shown)):   # новое — сверху
                if j > 3:
                    break
                y = top + (j - 1 + slide) * (chh + gap) if j else top - (1 - slide) * 50
                a = slide if j == 0 else (1.0 if j < 3 else 1 - slide)
                if a <= 0 or y + chh > vi["lim"] + 10:
                    continue
                cc = c if a >= 0.999 else Image.fromarray((np.asarray(c) * np.array([1, 1, 1, a])).astype(np.uint8))
                im.alpha_composite(cc, (X0, int(y)))
        return im.convert("RGB")

    ev = [(ding(), t0, 0.8) for _, t0 in cards]
    tl = cards[-1][1]
    ev += [(B._coin("kaching"), tl + 0.1, 0.9)] + coins(tl + 0.15, tl + 0.9, rng)
    return frame, ev


PANELS = {"chat": panel_chat, "notes": panel_notes, "scratch": panel_scratch, "lock": panel_lock}


def render_panel(v: int) -> None:
    out = PREP / f"ui_{v:02d}.mp4"
    if out.exists() and (PREP / f"sfx_{v:02d}.wav").exists():
        return
    vi = vinfo(v)
    frame, ev = PANELS[vi["c"]](vi)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{vi['hb']}", "-r", str(FPS),
           "-i", "-", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "30", "-bf", "0",
           "-pix_fmt", "yuv420p", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(NF + 15):
        p.stdin.write(np.asarray(frame(f / FPS).convert("RGB")).tobytes())
    p.stdin.close()
    p.wait()
    write_sfx(PREP / f"sfx_{v:02d}.wav", ev)


def prep() -> None:
    PREP.mkdir(parents=True, exist_ok=True)
    w1701 = ROOT / "output" / "_work" / "1701"
    if not (WORK / "sources.json").exists():
        shutil.copy2(w1701 / "sources.json", WORK / "sources.json")
    if not (WORK / "dups").exists():
        shutil.copytree(w1701 / "dups", WORK / "dups")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(render_panel, range(len(CONCEPTS) * NV)))
    print("заготовки панелей:", len(list(PREP.glob("ui_*.mp4"))))


# ───────────────────────── план и сборка (из 1701) ─────────────────────────
_free0 = B.Planner.free


def _free(self, src, t0, t1, crop):
    if getattr(self, "loose", False):                    # свободные куски кончились: пересечения можно, повторы кадров — нет
        return not any(t0 - 0.12 <= d <= t1 + 0.12 for d in self.dups(src))
    return _free0(self, src, t0, t1, crop)


B.Planner.free = _free


def make_job(n: int, tag: str, seed, planner) -> dict | None:
    rng = random.Random(f"{seed}-{tag}-{n}")
    ci = (n - 1 + (0 if tag == "tt" else 2)) % len(CONCEPTS)
    c = CONCEPTS[ci]
    v = ci * NV + rng.randrange(NV)
    ht = vinfo(v)["ht"]
    segs = planner.plan(rng, ht)
    if segs is None:
        planner.loose = True
        segs = planner.plan(rng, ht)
        planner.loose = False
        if segs is None:
            return None
    planner.take(segs)
    tx = TEXTS[c]
    text = tx[((n - 1) // len(CONCEPTS) + (0 if tag == "tt" else 2)) % len(tx)]
    return dict(n=n, tag=tag, v=v, c=c, ht=ht, segs=segs, text=text, cap_top=rng.randint(240, 300),
                music=rng.choice(B.MUSIC).relative_to(ROOT).as_posix(), mss=round(rng.uniform(5, 40), 2), seed=f"{seed}-{tag}-{n}")


def out_dir(tag: str, total: int) -> Path:
    return ROOT / "output" / f"{ID}_onestate_{CODE}_{tag.upper()}_{total}"


B.ID, B.WORK, B.PREP, B.make_job, B.out_dir = ID, WORK, PREP, make_job, out_dir


def test() -> None:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    planner = B.Planner(B.sources(), WORK / "used_test.json")
    planner.used = {}
    jobs = [make_job(n, "tt", 999, planner) for n in range(1, 9)]
    import time

    def one(j):
        dest = out / f"test_{j['n']}_{j['c']}.mp4"
        t = time.time()
        B.build(j, dest)
        return dest, time.time() - t, B.check(dest)

    with ThreadPoolExecutor(4) as ex:
        for j, (dest, dt, bad) in zip(jobs, ex.map(one, jobs)):
            print(dest.name, f"{dt:.1f} с", "брак:", bad[:3], j["text"][0], flush=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dest), "-vf", "fps=1,scale=216:-1,tile=9x1",
                            "-frames:v", "1", str(dest.with_suffix(".jpg"))])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=700)
    ap.add_argument("--yt", type=int, default=700)
    ap.add_argument("--seed", type=int, default=18640)
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    if a.prep:
        prep()
    if a.test:
        test()
    if a.batch:
        print("эта машина собрала", B.batch(a.tt, a.yt, a.seed, a.jobs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
