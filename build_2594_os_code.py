#!/usr/bin/env python3
"""POST-2594 OneState США · «промокод» (23.12): повтор концепта 1701 (геймплей сверху + экран ввода промокода снизу),
но без сумм — «чтобы не вызывало вопросов у соцсетей (может визуально только показать выигрыш, без суммы)».

Отличие от build_1701.py — вторая фаза нижнего экрана: CODE ACCEPTED → кубок 🏆 пружиной, взрыв конфетти, «YOU WON!»,
«Reward added to your account». Ни $, ни цифр, ни денег/монет; «Tap to continue» убран (был ниже безопасной зоны). Звук тот же
(щелчки ввода, поп, монеты, касса). Тексты сверху — 7 подписей ТЗ 1701, музыка noCID. Уникализация не включена.

  python build_2594_os_code.py --prep
  python build_2594_os_code.py --test 6
  python build_2594_os_code.py --batch --tt 300 --yt 300 --jobs 6      (ПК + ноутбук: заявки в output/_work/2594/claims)
"""
from __future__ import annotations

import json
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1701 as P  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

P.ID = 2594
P.WORK = ROOT / "output" / "_work" / "2594"
P.PREP = P.WORK / "prep"
CODE_NAME = P.CODE


def out_dir(tag: str, total: int) -> Path:
    return ROOT / "output" / f"2594_onestate_{CODE_NAME}_{tag.upper()}_{total}"


P.out_dir = out_dir
_prog = P.prog
P.prog = lambda stage, done, total: _prog(stage.replace("1701 OneState код", "2594 OneState промокод"), done, total)


def _emo(ch: str, px: int) -> Image.Image:
    import assemble_ugc_reels as A
    e = A._apple_emoji_rgba(ch, px)
    return e if e is not None else Image.new("RGBA", (px, px), (0, 0, 0, 0))


def ease_back(x: float) -> float:
    """0→1 с небольшим перелётом (пружина)."""
    x = max(0.0, min(1.0, x))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def render_variant(v: dict) -> None:
    out = P.PREP / f"ui_{v['i']:02d}.mp4"
    if out.exists():
        return
    P.PREP.mkdir(parents=True, exist_ok=True)
    W, FPS, NF = P.W, P.FPS, P.NF
    tl = P.timeline(v)
    hb, bg, gold = v["hb"], v["bg"], v["gold"]
    oy = 110 + v["dy"]
    f_lab, f_code, f_btn = P.font(38), P.font(84), P.font(60)
    f_pill, f_sub = P.font(40), P.font(42)
    base = Image.new("RGB", (W, hb), bg)
    fy0, fy1 = oy + 52, oy + 52 + v["field_h"]
    gap = 175 if v["headset"] else 90
    by0, by1 = fy1 + gap, fy1 + gap + 170
    CODE = P.CODE

    def phase_a(k: int, cursor: bool, pressed: bool) -> Image.Image:          # как в 1701
        im = base.copy()
        d = ImageDraw.Draw(im)
        d.text((50, oy), "PROMO CODE", font=f_lab, fill=(190, 192, 200))
        d.rounded_rectangle((40, fy0, W - 40, fy1), v["radius"], fill=(22, 23, 33), outline=gold, width=4)
        cy = (fy0 + fy1) // 2
        d.ellipse((72, cy - 40, 152, cy + 40), fill=gold)
        d.text((112, cy), "%", font=P.font(44), fill=(30, 30, 30), anchor="mm")
        txt = CODE[:k]
        cx = (160 + W - 60) // 2
        tw = f_code.getlength(txt) if txt else 0
        d.text((cx - tw / 2, cy), txt, font=f_code, fill=(255, 255, 255), anchor="lm")
        if cursor:
            x = cx + tw / 2 + 6
            d.rectangle((x, cy - 44, x + 6, cy + 44), fill=gold)
        if v["headset"]:
            hx, hy = W - 160, fy1 + 88
            d.ellipse((hx - 66, hy - 66, hx + 66, hy + 66), fill=(52, 54, 64), outline=(140, 142, 150), width=3)
            d.arc((hx - 30, hy - 30, hx + 30, hy + 26), 180, 360, fill=(235, 235, 235), width=8)
            d.rounded_rectangle((hx - 36, hy - 4, hx - 20, hy + 26), 5, fill=(235, 235, 235))
            d.rounded_rectangle((hx + 20, hy - 4, hx + 36, hy + 26), 5, fill=(235, 235, 235))
        sh = 6 if pressed else 0
        col = tuple(int(c * (0.85 if pressed else 1.0)) for c in gold)
        d.rounded_rectangle((40 + sh, by0 + sh, W - 40 - sh, by1 - sh), 20, fill=col)
        d.text((W // 2, (by0 + by1) // 2), "ACTIVATE", font=f_btn, fill=(24, 24, 24), anchor="mm")
        return im

    # фаза B: выигрыш без сумм — кубок + конфетти + YOU WON! (всё ключевое выше y 1540 кадра)
    py = oy - 30
    TROPHY = Image.open(ROOT / "assets" / "emoji_apple_160" / "1f3c6.png").convert("RGBA")
    SPARK = Image.open(ROOT / "assets" / "emoji_apple_160" / "2728.png").convert("RGBA")
    f_won = P.font(124)
    won = Image.new("RGBA", (W, 200), (0, 0, 0, 0))
    ImageDraw.Draw(won).text((W // 2, 100), "YOU WON!", font=f_won, fill=gold, anchor="mm", stroke_width=5,
                             stroke_fill=(110, 72, 0))
    won = won.crop(won.getbbox())
    glow = Image.new("L", (W, hb), 0)
    ImageDraw.Draw(glow).ellipse((W // 2 - 380, py + 60, W // 2 + 380, py + 520), fill=160)
    glow = glow.filter(ImageFilter.GaussianBlur(75))
    rr = random.Random(25940 + v["i"])
    cols = [(255, 207, 51), (255, 92, 138), (80, 200, 255), (110, 230, 120), (255, 255, 255), (190, 120, 255)]
    conf = [dict(a=rr.uniform(-3.0, -0.15), v=rr.uniform(650, 1250), c=rr.choice(cols), w=rr.randint(12, 20),
                 h=rr.randint(6, 11), r0=rr.uniform(0, 6.28), rv=rr.uniform(-9, 9), dl=rr.uniform(0, 0.12))
            for _ in range(70)]
    sparks = [(rr.uniform(-400, 400), rr.uniform(90, 330), rr.uniform(0, 6.28)) for _ in range(6)]
    cx0, cy0 = W // 2, py + 215                                               # центр кубка
    t_open = tl["c0"] - tl["acc"]                                             # момент «взрыва» конфетти

    def paste_c(im: Image.Image, e: Image.Image, cx: float, cy: float, s: float, a: float = 1.0) -> None:
        if s <= 0.02 or a <= 0.02:
            return
        w2, h2 = max(2, int(e.width * s)), max(2, int(e.height * s))
        e2 = e.resize((w2, h2), Image.LANCZOS)
        if a < 0.999:
            e2.putalpha(e2.getchannel("A").point(lambda q: int(q * a)))
        im.paste(e2, (int(cx - w2 / 2), int(cy - h2 / 2)), e2)

    def phase_b(t: float) -> Image.Image:                                     # t — секунды от CODE ACCEPTED
        pulse = 0.5 + 0.5 * math.sin(t * 5.0)
        g = glow.point(lambda q: int(q * (0.6 + 0.4 * pulse)))
        im = Image.composite(Image.new("RGB", (W, hb), (110, 80, 10)), base, g)
        d = ImageDraw.Draw(im)
        pw = 400
        d.rounded_rectangle((W // 2 - pw // 2, py, W // 2 + pw // 2, py + 70), 35, fill=(16, 60, 30), outline=(46, 190, 90), width=4)
        d.ellipse((W // 2 - pw // 2 + 18, py + 17, W // 2 - pw // 2 + 54, py + 53), fill=(46, 190, 90))
        d.line([(W // 2 - pw // 2 + 27, py + 36), (W // 2 - pw // 2 + 34, py + 44), (W // 2 - pw // 2 + 46, py + 27)],
               fill=(255, 255, 255), width=5)
        d.text((W // 2 + 22, py + 35), "CODE ACCEPTED", font=f_pill, fill=(220, 255, 230), anchor="mm")
        for sx, sy, ph in sparks:                                             # искры вокруг кубка
            a = 0.5 + 0.5 * math.sin(t * 6 + ph)
            if t > t_open:
                paste_c(im, SPARK, cx0 + sx, py + sy, 0.42 + 0.18 * a, a)
        ts = ease_back(t / 0.35) * (1.0 + 0.025 * pulse)                      # кубок: пружина + дыхание
        paste_c(im, TROPHY, cx0, cy0 + 4 * math.sin(t * 3.2), 1.3 * ts)
        if t > t_open:                                                        # конфетти: веер вверх, потом падает
            d = ImageDraw.Draw(im)
            for c in conf:
                u = t - t_open - c["dl"]
                if u <= 0:
                    continue
                x = cx0 + math.cos(c["a"]) * c["v"] * u
                y = cy0 + math.sin(c["a"]) * c["v"] * u + 0.5 * 1500 * u * u
                if y > hb + 20 or x < -20 or x > W + 20:
                    continue
                r = c["r0"] + c["rv"] * u
                hw, hh = c["w"] / 2, c["h"] / 2 * abs(math.cos(r * 1.7))
                pts = [(x + px_ * math.cos(r) - py_ * math.sin(r), y + px_ * math.sin(r) + py_ * math.cos(r))
                       for px_, py_ in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
                d.polygon(pts, fill=c["c"])
        tw = t - t_open - 0.05
        if tw > 0:                                                            # YOU WON! — пружиной
            paste_c(im, won, W // 2, py + 405, ease_back(tw / 0.3) * (1.0 + 0.02 * pulse))
        if t > t_open + 0.5:
            d = ImageDraw.Draw(im)
            d.text((W // 2, py + 500), "Reward added to your account", font=f_sub, fill=(232, 232, 236), anchor="mm")
        return im

    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{hb}", "-r", str(FPS),
           "-i", "-", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "30", "-bf", "0",
           "-pix_fmt", "yuv420p", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cache: dict = {}
    for f in range(NF + 15):
        t = f / FPS
        if t < tl["acc"]:
            k = sum(1 for c in tl["ch"] if t >= c)
            cur = (int(t * 2.2) % 2 == 0) or k < len(CODE)
            pressed = tl["act"] <= t < tl["act"] + 0.14
            key = ("a", k, cur, pressed)
            if key not in cache:
                cache[key] = np.asarray(phase_a(k, cur, pressed)).tobytes()
            p.stdin.write(cache[key])
        else:
            p.stdin.write(np.asarray(phase_b(t - tl["acc"])).tobytes())
    p.stdin.close()
    p.wait()
    P.render_sfx(v, tl)


P.render_variant = render_variant

ZMAX = 1.35                                                                    # правило: зум куска видео ≤ 1,35
_plan = P.Planner.plan


def plan_z(self, rng, ht):
    """Тот же план 1701, но зум 1.0–1.35 (в 1701 было до 1.55)."""
    import random as _r

    class R(_r.Random):
        def uniform(self2, a, b):
            if (a, b) == (1.0, 1.55):
                a, b = 1.0, ZMAX
            return super().uniform(a, b)
    r2 = R(rng.random())
    segs = _plan(self, r2, ht)
    for sg in segs or []:
        src = next(s for s in self.srcs if s["path"] == sg["src"])
        hmax = min(src["h"], src["w"] / (P.W / ht))
        assert hmax / sg["crop"][3] <= ZMAX + 0.01, ("зум", hmax / sg["crop"][3])
    return segs


P.Planner.plan = plan_z

REUSE = 3                                                                      # кусок (время × окно) — не больше 3 роликов


# склейки и статичные участки каждого исходника (24.12): output/_work/2594/src_scan.json
SCAN = json.loads((P.WORK / "src_scan.json").read_text(encoding="utf-8")) if (P.WORK / "src_scan.json").exists() else {}
EDGE = 0.5


def free_2(self, src, t0, t1, crop):
    """Как в 1701, но один и тот же кусок можно взять дважды: уникализация не заказана (правило 24.11), а при зуме ≤ 1,35
    окна шире и «свободные» куски 1701 кончались на 285 роликах из 600 (24.12)."""
    if any(t0 - 0.12 <= d <= t1 + 0.12 for d in self.dups(src)):
        return False
    sc = SCAN.get(src)
    if sc:
        # край куска ближе 0,5 с к склейке внутри исходника = вспышка чужого плана («25 кадр»); статичный участок = «завис»
        if any(0 <= c - t0 < EDGE or 0 <= t1 - c < EDGE for c in sc["cuts"]):
            return False
        if any(t0 < b and a < t1 for a, b in sc["static"]):
            return False
    n = sum(1 for u0, u1, c in self.used.get(src, []) if t0 < u1 - 0.3 and u0 + 0.3 < t1 and P.iou(crop, c) > 0.55)
    return n < REUSE


P.Planner.free = free_2

# ── покадровая сверка с исходником (правило: bad_frames + сверка каждого кадра) — в 1701 её не было ──
_JOB: dict = {}
_build, _check = P.build, P.check


def build_rec(job, dest):
    _JOB[str(dest)] = job
    return _build(job, dest)


def _gray(args: list, n: int) -> np.ndarray:
    raw = subprocess.run(args, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8)[: len(raw) // 1024 * 1024].reshape(-1, 16, 64).astype(np.float32)[:n]


def frame_check(job: dict, path: Path) -> list:
    """Полоса геймплея без текста (низ верхней половины) → 64×16; каждый кадр готового = свой кадр исходника по плану
    (та же распаковка и обрезка кусков, что в сборке). Сдвиг на ±1–3 кадра или чужой кадр — брак."""
    ht = job["ht"]
    y0, y1 = ht - 200, ht - 12
    sf = f"crop=iw:{y1 - y0}:0:{y0},scale=64:16:flags=area,format=gray"
    bounds, acc = [0], 0.0
    for sg in job["segs"]:
        acc += sg["dur"]
        bounds.append(round(acc * P.FPS))
    bounds[-1] = P.NF
    ref = []
    for i, sg in enumerate(job["segs"]):
        nf = bounds[i + 1] - bounds[i]
        ref.append(_gray(["ffmpeg", "-v", "error", *G.gpu_input(ROOT / sg["src"], crop=tuple(sg["crop"]), resize=(P.W, ht),
                                                              ss=max(0.0, sg["t0"] - 1 / P.FPS)),
                          "-vf", f"setpts=PTS-STARTPTS,fps={P.FPS}:round=near,trim=start_frame=1:end_frame={nf + 1},"
                                 f"setpts=PTS-STARTPTS,{sf}", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], nf))
    b = np.concatenate(ref)
    a = _gray(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", sf, "-fps_mode", "passthrough",
               "-f", "rawvideo", "-"], P.NF)
    n = min(len(a), len(b))
    if n < P.NF - 2:
        return [f"сверка: кадров {len(a)}/{len(b)} из {P.NF}"]
    a, b = a[:n], b[:n]
    D = np.full((n, 7), np.inf, np.float32)
    for d in range(-3, 4):
        lo, hi = max(0, -d), min(n, n - d)
        D[lo:hi, d + 3] = np.abs(a[lo:hi] - b[lo + d:hi + d]).mean((1, 2))
    j = D.argmin(1) - 3
    # сдвиг — только когда кадр «со сдвигом» совпадает заметно лучше своего: в почти статичных местах полоса 64×16
    # отличается лишь шумом сжатия (D ≈ 1–2), и лучший сдвиг выбирается случайно — ложный брак (24.12, tt12 Cars 7 с)
    sh = int(((j != 0) & (D[:, 3] > 2 * D.min(1) + 0.6) & (D[:, 3] > 2.0)).sum())
    worst = float(np.percentile(D[:, 3], 99))
    out = []
    if sh:
        out.append(f"сдвигов кадров {sh}")
    if worst > 12:
        out.append(f"кадр не совпал с исходником (p99 {worst:.1f})")
    return out


def check_rec(path):
    bad = list(_check(path))
    job = _JOB.pop(str(path), None)
    if job is not None and not bad:
        bad += frame_check(job, path)
    return bad


P.build, P.check = build_rec, check_rec

if __name__ == "__main__":
    raise SystemExit(P.main())
