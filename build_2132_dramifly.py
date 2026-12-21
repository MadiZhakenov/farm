#!/usr/bin/env python3
"""POST-2132 Dramifly — новые ролики клиента в старые концепты 1818, YouTube блокирует откровенные кадры.
Юзер 10.12: «можно брать определённые кадры, но блюрить или не весь кадр — разыграть ситуацию».

Тесты на hook_rough_v1 (одинаковый монтаж ≤ 30 с: горячий кусок → «Here's how it all started…» → ссора → поцелуй →
телефон-обрыв → CTA), отличаются тем, чем закрыто тело:
  v1 — c1 на весь экран, тело ниже шеи под мягким размытием (лица и поцелуи видны);
  v2 — c1 на весь экран, на теле стикеры 🔥 с «поп»-появлением + подпись «Can't show you this part»;
  v3 — c2 50/50: сериал сверху, слайм снизу, тело тоже под размытием.
Звук: в горячем куске и поцелуе — только музыка (голос/вздохи сняты demucs), ссора — оригинал.

  .venv/Scripts/python.exe build_2132_dramifly.py --qa     # лист кадров с рамками размытия → output/_work/2132/qa_boxes.jpg
  .venv/Scripts/python.exe build_2132_dramifly.py          # → output/_work/2132/test/2132_dramifly_v{1,2,3}.mp4
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
SW, SH, SFPS = 720, 1280, 30
SRC = ROOT / "downloads" / "2132" / "px" / "h1.mp4"   # 24→30 к/с minterpolate (без повторов кадров)
SEP = ROOT / "output" / "_work" / "2132" / "sep" / "htdemucs" / "h1"
SLIME = ROOT / "downloads" / "2132" / "slime_yt" / "ejHLysj6Mlw.mp4"   # 30 к/с, слайм 1818 (юзер 24.11: @SlimeDazzleShop)
FIRE = ROOT / "assets" / "emoji_apple_160" / "1f525.png"
WORK = ROOT / "output" / "_work" / "2132"
OUT = WORK / "test"
F_SERIF = ROOT / "fonts" / "instrument" / "InstrumentSerif-Regular.ttf"
F_SUB = ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"
DEV = torch.device("cuda")

# монтаж: (начало, конец в исходнике, звук: full — как есть, music — только музыка)
SEGS = [(24.4, 27.0, "music"), (1.9, 16.0, "full"), (16.1, 24.1, "music"), (29.4, 32.15, "full")]   # 16.1: после склейки 16.083
CTA_D = 2.0
SUBS = [(2.2, 3.9, "Where are they, Ethan?"), (6.3, 7.2, "In your bed?"), (7.7, 8.4, "Again?"),
        (8.6, 9.6, "You're unbelievable!"), (9.7, 10.85, "I swear, I've never seen those."),
        (10.85, 12.05, "They were under your pillow!"), (12.3, 14.4, "If I wanted something of yours,"),
        (14.4, 16.0, "it wouldn't be those.")]
TRANSITION = "Here's how it all started…"
CTA = ["Watch the full series", "on Dramifly"]
TEASE = ["Can't show you", "this part"]          # разрыв по смыслу

# где видно бельё/тело: кадры-ключи (t, x0, y0, x1, y1) в пикселях исходника 720×1280, внутри плана — линейно
SHOTS = [
    [(0.3, 400, 400, 590, 830), (1.0, 373, 387, 667, 880), (2.0, 373, 373, 707, 880), (3.0, 400, 360, 720, 880),
     (4.0, 373, 370, 720, 907), (4.25, 330, 395, 720, 1000), (4.5, 240, 425, 700, 1280), (4.7, 200, 440, 700, 1280)],
    [(4.75, 0, 410, 620, 1000), (5.0, 0, 450, 720, 1000), (5.35, 0, 380, 720, 1000)],
    [(5.4, 440, 300, 720, 880), (6.0, 347, 280, 700, 840), (6.5, 320, 267, 720, 840), (8.0, 293, 267, 720, 840),
     (9.6, 340, 267, 720, 860)],
    [(9.7, 380, 290, 720, 880), (10.4, 400, 290, 720, 880), (10.6, 440, 300, 720, 880), (10.8, 450, 320, 720, 700),
     (11.0, 450, 330, 720, 650)],
    [(24.15, 0, 480, 560, 900), (24.5, 27, 400, 587, 870), (25.0, 80, 373, 693, 900), (26.0, 80, 380, 693, 900),
     (26.5, 0, 430, 720, 1010), (26.75, 20, 470, 720, 960), (27.0, 53, 560, 720, 900), (27.25, 330, 640, 720, 900),
     (27.5, 160, 620, 720, 880), (29.35, 160, 620, 720, 880)],
]


def box_at(t: float) -> tuple[float, float, float, float] | None:
    for kf in SHOTS:
        if kf[0][0] - 0.04 <= t <= kf[-1][0] + 0.04:
            if t <= kf[0][0]:
                return kf[0][1:]
            for a, b in zip(kf, kf[1:]):
                if a[0] <= t <= b[0]:
                    k = (t - a[0]) / (b[0] - a[0])
                    return tuple(a[i] + (b[i] - a[i]) * k for i in range(1, 5))
            return kf[-1][1:]
    return None


# ── текст ─────────────────────────────────────────────────────────────────────────────────────────────
def balance(text: str, f, max_w: float) -> list[str]:
    """Одна строка, если влезает; иначе — две по смыслу: разрыв после запятой, иначе ближе к середине."""
    if f.getlength(text) <= max_w:
        return [text]
    ws = text.split()
    cands = [(i, " ".join(ws[:i]), " ".join(ws[i:])) for i in range(1, len(ws))]
    ok = [c for c in cands if max(f.getlength(c[1]), f.getlength(c[2])) <= max_w] or cands
    comma = [c for c in ok if c[1].endswith(",")]
    return list(min(comma or ok, key=lambda c: abs(f.getlength(c[1]) - f.getlength(c[2])))[1:])


def text_rgba(lines: list[str], fnt: Path, px: int, emoji: Path | None = None) -> Image.Image:
    """Белый текст без обводки с мягкой тенью; строки по центру (длинные — в две по смыслу);
    emoji — картинка в конце последней строки."""
    f = ImageFont.truetype(str(fnt), px)
    lines = [x for s in lines for x in balance(s, f, 740 - (px * 1.3 if emoji else 0))]
    lh = int(px * 1.18)
    ws = [f.getlength(s) for s in lines]
    em = int(px * 1.05) if emoji else 0
    ws[-1] += (em + px * 0.25) if emoji else 0
    w, h = int(max(ws)) + 80, lh * len(lines) + 80
    txt = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    for i, s in enumerate(lines):
        x = (w - ws[i]) / 2
        d.text((x, 40 + i * lh), s, font=f, fill=(255, 255, 255, 255))
        if emoji and i == len(lines) - 1:
            e = Image.open(emoji).convert("RGBA").resize((em, em), Image.LANCZOS)
            txt.alpha_composite(e, (int(x + f.getlength(s) + px * 0.25), int(40 + i * lh + (lh - em) / 2 - px * 0.08)))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh.putalpha(txt.getchannel("A").point(lambda a: int(a * 0.55)).filter(ImageFilter.GaussianBlur(7)))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(sh, (0, 4))
    out.alpha_composite(txt)
    return out


class Layer:
    def __init__(self, im: Image.Image, yc: int, t0: float, t1: float, fade: float = 0.12):
        a = np.asarray(im, dtype=np.float32) / 255.0
        bb = im.getchannel("A").getbbox()
        self.x = (W - im.width) // 2
        self.y = yc - im.height // 2
        assert not check_box(W, H, (self.x + bb[0], self.y + bb[1], self.x + bb[2], self.y + bb[3])), \
            check_box(W, H, (self.x + bb[0], self.y + bb[1], self.x + bb[2], self.y + bb[3]))
        self.rgb = torch.from_numpy(a[..., :3]).permute(2, 0, 1).to(DEV, torch.float16)
        self.al = torch.from_numpy(a[..., 3:]).permute(2, 0, 1).to(DEV, torch.float16)
        self.t0, self.t1, self.fade = t0, t1, fade

    def draw(self, fr: torch.Tensor, t: float) -> None:
        if not (self.t0 <= t < self.t1):
            return
        k = min(1.0, (t - self.t0) / self.fade, (self.t1 - t) / self.fade) if self.fade else 1.0
        h, w = self.rgb.shape[1:]
        reg = fr[:, self.y:self.y + h, self.x:self.x + w]
        a = self.al * k
        reg.mul_(1 - a).add_(self.rgb * a)


# ── кадры ─────────────────────────────────────────────────────────────────────────────────────────────
def decode_src() -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(SRC), "-f", "rawvideo", "-pix_fmt",
                          "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, SH, SW, 3)


def up(fr_u8: np.ndarray) -> torch.Tensor:
    x = torch.from_numpy(fr_u8).to(DEV).permute(2, 0, 1)[None].half() / 255.0
    return F.interpolate(x, size=(H, W), mode="bicubic", align_corners=False)[0].clamp_(0, 1)


def soft_mask(box, pad=34, feather=46) -> torch.Tensor:
    x0, y0, x1, y1 = (v * W / SW for v in box)
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    xs = torch.arange(W, device=DEV, dtype=torch.float16)
    ys = torch.arange(H, device=DEV, dtype=torch.float16)
    mx = torch.clamp(torch.minimum(xs - x0, x1 - xs) / feather, 0, 1)
    my = torch.clamp(torch.minimum(ys - y0, y1 - ys) / feather, 0, 1)
    m = my[:, None] * mx[None, :]
    return (m * m * (3 - 2 * m))[None]


def frosted(fr: torch.Tensor) -> torch.Tensor:
    """Матовое стекло: крупное размытие (48 px) + размытие ещё шире (160 px) пополам — форма белья не читается;
    белое приглушено к общему тону."""
    def up_(x):
        return F.interpolate(x, size=(H, W), mode="bilinear", align_corners=False)
    a = F.avg_pool2d(fr[None], 48)
    a = F.avg_pool2d(F.pad(a, (1, 1, 1, 1), mode="replicate"), 3, stride=1)
    b = F.avg_pool2d(fr[None], 160, ceil_mode=True)
    s = (0.45 * up_(a) + 0.55 * up_(b))[0]
    g = s.mean(0, keepdim=True)
    return (g + (s - g) * 0.85).mul_(0.94).clamp_(0, 1)


MASKS = WORK / "masks_h1.npz"          # силуэт тела по кадрам прокси (output/_work/2132/body_masks.py)


def load_masks() -> dict:
    if not MASKS.exists():
        return {}
    z = np.load(MASKS)
    return {int(k): z[k] for k in z.files}


def body_soft(m8: np.ndarray) -> torch.Tensor:
    """Маска силуэта 360×640 → 1080×1920, мягкий край ~10 px."""
    m = torch.from_numpy(m8).to(DEV).half()[None, None] / 255.0
    m = F.interpolate(m, size=(H, W), mode="bilinear", align_corners=False)
    for _ in range(2):
        m = F.avg_pool2d(F.pad(m, (6, 6, 6, 6), mode="replicate"), 13, stride=1)
    return m[0].clamp_(0, 1)


def frosted_body(fr: torch.Tensor, m: torch.Tensor) -> torch.Tensor:
    """«Лёгкое матовое стекло» по силуэту (юзер 10.12: «слишком закрыли, оставь интригу, тело чёрное»): размытие мельче —
    изгибы фигуры и цвет кожи видны, детали белья нет; без серого/чёрного — светлая молочная дымка поверх."""
    k = 28
    num = F.avg_pool2d((fr * m)[None], k)
    den = F.avg_pool2d(m[None], k) + 1e-3
    small = num / den
    small = F.avg_pool2d(F.pad(small, (2, 2, 2, 2), mode="replicate"), 5, stride=1)
    big = F.interpolate(small, size=(H, W), mode="bilinear", align_corners=False)[0]
    big = big + (1 - big) * 0.14                            # молочная дымка: светлее, как стекло, а не тень
    return (big * 1.06).clamp_(0, 1)


class Stickers:
    def __init__(self):
        a = np.asarray(Image.open(FIRE).convert("RGBA"), dtype=np.float32) / 255.0
        self.base = torch.from_numpy(a).permute(2, 0, 1)[None].to(DEV)
        self.t_on: float | None = None

    def draw(self, fr: torch.Tensor, box, t: float) -> None:
        x0, y0, x1, y1 = (v * W / SW for v in box)
        bw, bh = x1 - x0, y1 - y0
        if bh >= bw:
            n, size = 2, min(bw * 1.15, bh / 1.7)
            centers = [((x0 + x1) / 2, y0 + bh * 0.28), ((x0 + x1) / 2, y0 + bh * 0.74)]
        else:
            n, size = 2, min(bh * 1.25, bw / 1.7)
            centers = [(x0 + bw * 0.3, (y0 + y1) / 2), (x0 + bw * 0.74, (y0 + y1) / 2)]
        if self.t_on is None:
            self.t_on = t
        k = min(1.0, (t - self.t_on) / 0.16)
        pop = 0.55 + 0.6 * k - 0.15 * max(0.0, k - 0.75) / 0.25        # 0.55 → 1.15 → 1.0
        for i, (cx, cy) in enumerate(centers[:n]):
            s = max(8, int(size * pop * (1 + 0.03 * np.sin(t * 9 + i))))
            e = F.interpolate(self.base, size=(s, s), mode="bicubic", align_corners=False, antialias=True)[0].clamp(0, 1)
            ex, ey = int(cx - s / 2), int(cy - s / 2)
            sx0, sy0 = max(0, -ex), max(0, -ey)
            ex0, ey0 = max(0, ex), max(0, ey)
            ex1, ey1 = min(W, ex + s), min(H, ey + s)
            if ex1 <= ex0 or ey1 <= ey0:
                continue
            e = e[:, sy0:sy0 + ey1 - ey0, sx0:sx0 + ex1 - ex0].half()
            reg = fr[:, ey0:ey1, ex0:ex1]
            reg.mul_(1 - e[3:]).add_(e[:3] * e[3:])

    def off(self):
        self.t_on = None


def timeline():
    """[(t_out_start, a, b, audio)], общая длина без CTA."""
    out, acc = [], 0.0
    for a, b, au in SEGS:
        out.append((acc, a, b, au))
        acc += b - a
    return out, acc


def src_time(t: float, tl) -> float:
    for s0, a, b, _ in reversed(tl):
        if t >= s0:
            return min(b, a + t - s0)
    return tl[0][1]


def build_audio(dest: Path, dur_main: float) -> None:
    ins, fc = [], []
    for i, (a, b, au) in enumerate(SEGS):
        src = SEP / "no_vocals.wav" if au == "music" else SEP.parents[2] / "h1.wav"
        ins += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src)]
        fc.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.03,"
                  f"afade=t=out:st={b - a - 0.04:.3f}:d=0.04,asetpts=PTS-STARTPTS[a{i}];")
    n = len(SEGS)
    fc.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,apad=pad_dur={CTA_D},"
              f"atrim=0:{dur_main + CTA_D + 0.2:.3f},afade=t=out:st={dur_main + CTA_D - 0.6:.3f}:d=0.6,"
              f"loudnorm=I=-14:TP=-1.5:LRA=9[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", "".join(fc), "-map", "[out]",
                    "-ar", "48000", str(dest)], check=True)


def render(var: str, frames: np.ndarray, aud: Path) -> Path:
    tl, dur = timeline()
    total = dur + CTA_D
    n_out = int(round(total * FPS))
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"2132_dramifly_{var}.mp4"
    c2 = var == "v3"
    TOP, Y0 = 960, 200                                     # c2: окно сериала 1080×960 с y=200 кадра 1080×1920
    sub_y = 860 if c2 else 1400
    lays = [Layer(text_rgba([s], F_SUB, 60), sub_y, 0, 0) for s0, s1, s in SUBS]
    # реплики → время в ролике (кусок ссоры: исходник 1.9–16.0)
    main_s0, main_a = tl[1][0], tl[1][1]
    for L, (s0, s1, s) in zip(lays, SUBS):
        L.t0, L.t1 = main_s0 + s0 - main_a, main_s0 + s1 - main_a
    lays.append(Layer(text_rgba([TRANSITION], F_SERIF, 84), 330, dur_hot := tl[1][0], dur_hot + 2.4, fade=0.2))
    if var == "v2":
        lays.append(Layer(text_rgba(TEASE, F_SERIF, 100, emoji=FIRE), 330, 0.0, tl[1][0], fade=0.15))
    cta = Layer(text_rgba(CTA, F_SERIF, 120), 880, dur, total + 1, fade=0.25)
    st = Stickers()
    MK = load_masks()
    slime = None
    if c2:
        slime = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-stream_loop", "-1", "-i", str(SLIME),
                                  "-vf", f"fps={FPS},scale={W}:-2,crop={W}:{H - TOP}:0:(ih-{H - TOP})/2",
                                  "-frames:v", str(n_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", str(aud), "-map", "0:v", "-map", "1:a",
                            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "10M",
                            "-bufsize", "20M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-metadata:s:v:0", "handler_name=",
                            "-metadata:s:a:0", "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)],
                           stdin=subprocess.PIPE)
    last, plan = None, []
    for k in range(n_out):
        t = k / FPS
        j, box = -1, None
        if t < dur:
            ts = src_time(t, tl)
            j = min(len(frames) - 1, int(round(ts * SFPS)))
            fr = up(frames[j])
            box = box_at(ts)
            if box is not None:
                if var == "v2":
                    st.draw(fr, box, t)
                elif j in MK:
                    m = body_soft(MK[j])
                    fr = fr * (1 - m) + frosted_body(fr, m) * m
                else:
                    m = soft_mask(box)
                    fr = fr * (1 - m) + frosted(fr) * m
            else:
                st.off()
            last = fr.clone()
        else:
            kd = min(1.0, (t - dur) / 0.3)
            fr = last * (1 - 0.5 * kd)
        if c2:
            top = fr[:, Y0:Y0 + TOP, :]
            bot = torch.from_numpy(np.frombuffer(slime.stdout.read(W * (H - TOP) * 3), np.uint8)
                                   .reshape(H - TOP, W, 3).copy()).to(DEV).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([top, bot], 1)
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        cta.draw(fr, t)
        plan.append((j, box, rows))
        enc.stdin.write((fr * 255 + 0.5).clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy().tobytes())
    enc.stdin.close()
    enc.wait()
    if slime:
        slime.kill()
    return dest, plan


def check_out(dest: Path, frames: np.ndarray, plan, c2: bool) -> list[str]:
    """Покадровая сверка: каждый кадр ролика (вне размытия, стикеров и текста) должен совпасть со своим кадром
    исходника лучше соседних ±3 (сдвиги, повторы, чужие кадры) + G.bad_frames (пустые/зелёные/повторы)."""
    from core import gpu_ffmpeg as G
    sw, sh, f = 108, 192, 10                                    # 1080×1920 / 10
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", f"scale={sw}:{sh}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    out = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, sh, sw).copy()).to(DEV).float()
    errs = [] if len(out) == len(plan) else [f"кадров {len(out)} / план {len(plan)}"]
    g = torch.from_numpy(frames).to(DEV)
    src = []
    for i in range(0, len(g), 64):
        x = g[i:i + 64].permute(0, 3, 1, 2).float()
        x = (0.299 * x[:, 0] + 0.587 * x[:, 1] + 0.114 * x[:, 2])[:, None]
        src.append(F.interpolate(F.interpolate(x, size=(H, W), mode="bicubic", align_corners=False).clamp(0, 255),
                                 size=(sh, sw), mode="area")[:, 0])
    src = torch.cat(src)
    del g
    TOP, Y0 = 960, 200
    for k, (j, box, rows) in enumerate(plan[:len(out)]):
        if j < 0:
            continue
        m = torch.ones(sh, sw, device=DEV)
        if box is not None:
            x0, y0, x1, y1 = (v * W / SW for v in box)
            pad = 90
            yo = -Y0 if c2 else 0
            m[max(0, int((y0 - pad + yo) / f)):max(0, int((y1 + pad + yo) / f) + 1),
              max(0, int((x0 - pad) / f)):int((x1 + pad) / f) + 1] = 0
        for a, b in rows:
            m[max(0, a // f - 1):b // f + 1] = 0
        if c2:
            m[TOP // f - 1:] = 0
        if m.sum() < 400:
            continue
        def d(jj):
            e = src[jj, Y0 // f:Y0 // f + sh] if c2 else src[jj]
            if c2:
                e = torch.cat([e[:TOP // f], torch.zeros(sh - TOP // f, sw, device=DEV)])
            return float(((out[k] - e).abs() * m).sum() / m.sum())
        near = {jj: d(jj) for jj in range(max(0, j - 3), min(len(src), j + 4))}
        best = min(near.values())
        if near[j] > 14 or (near[j] > 3 and near[j] > 1.6 * best + 0.5):
            errs.append(f"кадр {k}: свой {j} {near[j]:.1f}, лучший {min(near, key=near.get)} {best:.1f}")
    bad = G.bad_frames(dest)
    return errs + ([f"bad_frames {bad[:10]}"] if bad else [])


def qa_sheet(frames: np.ndarray) -> Path:
    """Рамки размытия поверх исходника каждые 0,25 с на горячих отрезках — проверить глазами до рендера."""
    ts = [t / 4 for t in range(1, 46)] + [t / 4 for t in range(95, 118)]
    tiles = []
    for t in ts:
        im = Image.fromarray(frames[min(len(frames) - 1, int(t * SFPS))]).copy()
        d = ImageDraw.Draw(im)
        b = box_at(t)
        if b:
            d.rectangle(b, outline=(255, 0, 0), width=5)
        d.text((10, 10), f"{t:.2f}", fill=(255, 255, 0), font=ImageFont.truetype(str(F_SUB), 44))
        tiles.append(im.resize((180, 320)))
    cols = 12
    sheet = Image.new("RGB", (180 * cols, 320 * ((len(tiles) + cols - 1) // cols)))
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * 180, (i // cols) * 320))
    p = WORK / "qa_boxes.jpg"
    sheet.save(p, quality=85)
    return p


def main() -> int:
    frames = decode_src()
    if "--qa" in sys.argv:
        print(qa_sheet(frames))
        return 0
    tl, dur = timeline()
    aud = WORK / "test_audio.wav"
    build_audio(aud, dur)
    for v in [a for a in sys.argv[1:] if a.startswith("v")] or ["v1", "v2", "v3"]:
        with torch.no_grad():
            p, plan = render(v, frames, aud)
            errs = check_out(p, frames, plan, v == "v3")
        print("ok" if not errs else "БРАК", p.name, errs[:12], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
