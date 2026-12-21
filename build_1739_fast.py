#!/usr/bin/env python3
"""1739 «Путь с нуля: день N» v2 — БЫСТРЫЙ сборщик (23.11, юзер: «нужно 30–40 в минуту»; правки как в 1738 v2).

Раскладка как 1738 v2: чёрный фон, окно игры 1:1 (1080×1080, y 470–1550), сверху белый текст «день N: …» без плашки
и счётчик «💰 N ₽» под ним, субтитры внизу окна, NEWLIFE поверх верха окна. Моменты — смешные (HUMOR_ATTENTION),
ролик = завязка … законченная ударная фраза (ENDS), голоса — demucs+whisper по слову (output/_work/1738/v2/words_v2.json).

Почему быстро (CLAUDE.md «второй шаблон»):
  - окно момента распаковывается ОДИН раз (видеокарта, полоса вокруг героя, высота 1080) и лежит на видеокарте (YUV);
  - кадр ролика = кроп этого окна на видеокарте (grid_sample) по своей плавной траектории (приближение/сдвиг —
    у каждого ролика своя, поэтому ролики одного момента не совпадают по кадрам);
  - отпечатки кадров считаются ДО кодирования (точно, это те же кадры) → похожий на принятые не собирается вовсе;
  - надписи — RGBA на видеокарте, склейка в torch, в ffmpeg идёт сырой yuv420p → только NVENC + звук;
  - проверка готового файла (каждый кадр = отправленному, пустые/зелёные/повторы) — распаковка процессором в потоке.

  python build_1739_fast.py --test 6
  python build_1739_fast.py --batch [--workers 4]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

import build_1738_v2 as V
from core import gpu_ffmpeg as G

B = V.B
ROOT = B.ROOT
W, H = 1080, 1920
WY, WS = 470, 1080
SY0, SY1 = WY + 60, 1260                              # полоса отпечатков/сверки (окно между верхом и субтитрами)
PROJ = "1739"
CODE = "NEWLIFE"
WORK = ROOT / "output" / "_work" / "1739f"
DEV = "cuda" if torch.cuda.is_available() else "cpu"   # ноутбук (Arc падал в torch xpu) — расчёты на процессоре
if DEV == "cpu":
    B._torch = lambda: (torch, "cpu")
SUB_Y = (1350, 1380)
CAP_TOP = 200
GW_, GH_ = 64, 40

# мем-звуки 1739: главный — сразу после ударной фразы (в конце ролика), второй — тише, в другой паузе
SEC = ["rip", "scratch", "b1", "b3", "b5"]
V.KIND.update({
    "f3_bochka": (V.BOOMS + ["what"], SEC), "f4_motden": (["fail", "trombone"], SEC), "g_kuplyu": (V.BOOMS, SEC),
    "f6_dm": (["ohno", "trombone"], SEC), "g_4500": (["what"] + V.BOOMS[:2], SEC), "g_stena": (V.BOOMS + ["ohno"], SEC),
    "g_vedesh": (["trombone", "fail"], SEC), "f1_dorogo": (["what"] + V.BOOMS[:2], SEC), "f6_klub": (V.BOOMS, SEC),
    "f5_srat": (["fail", "trombone"], SEC), "f5_avtoshkola": (["what", "trombone"], SEC), "f1_cvety": (V.BOOMS, SEC),
    "g_25k": (["what"] + V.BOOMS[:2], SEC), "g_hatu": (["trombone", "what"], SEC), "f3_drift": (["fail", "trombone"], SEC),
    "f5_babushka": (["what"] + V.BOOMS[:2], SEC), "g_lv": (V.BOOMS + ["what"], SEC)})

# моменты 1739 после разбора (HUMOR_ATTENTION + ТЗ): вес и (конец ударной фразы k1, не позже b), начало завязки k0
M39: dict = {}                                          # заполняется из moments_1739.json (см. --review)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------- кэш окна момента на видеокарте ----------------
class Clip:
    """Окно момента [t0, t1] при out fps, полоса шириной BAND вокруг героя, высота 1080, YUV420 на видеокарте."""

    def __init__(self, m: dict, t0: float, t1: float, dev: str = DEV):
        sw, sh, sf = B.src_info(m["src"])
        self.fps = B.out_fps(m["src"])
        k = 1080 / sh
        self.k = k
        band = min(sw, int(1.26 * sh)) // 4 * 4         # кроп 0.60–1.0 высоты по центру ±11 %
        x0 = int(min(max(0.5 * sw - band / 2, 0), sw - band)) // 4 * 4
        self.x0s, self.band_s = x0, band
        self.w, self.h = int(band * k) // 4 * 4, 1080
        self.t0 = B.snap(t0, m["src"])
        n = int(round((t1 - self.t0) * self.fps)) + 2
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, self.t0 - 1 / self.fps):.4f}",
                              *G.gpu_input(B.SRC[m["src"]], crop=(x0, 0, band, sh), resize=(self.w, self.h)),
                              "-vf", f"fps={self.fps},setpts=PTS-STARTPTS,trim=start_frame=1:end_frame={n + 1},format=yuv420p",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        fs = self.w * self.h * 3 // 2
        a = np.frombuffer(raw, np.uint8)
        a = a[: len(a) // fs * fs].reshape(-1, fs)
        self.n = len(a)
        t = torch.from_numpy(a.copy()).to(dev)              # заранее — в обычную память (видеопамять — по очереди)
        self.Y = t[:, : self.w * self.h].reshape(-1, 1, self.h, self.w)
        uv = t[:, self.w * self.h:].reshape(-1, 2, self.h // 2, self.w // 2)
        self.UV = uv
        # копия 1/4 для отпечатков (мало памяти; 23.11: OOM на полных кадрах в 4 потоках)
        self.Yq = torch.cat([F.avg_pool2d(self.Y[i:i + 64].float(), 4).to(torch.float16) for i in range(0, self.n, 64)])
        # звук окна (один раз) — wav 48 кГц стерео
        self.wav = WORK / "audio" / f"{m['id']}_{self.t0:.3f}.wav"
        if not self.wav.exists():
            self.wav.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{self.t0:.4f}", "-t", f"{t1 - self.t0 + 0.5:.3f}",
                            "-i", str(B.SRC[m["src"]]), "-vn", "-ac", "2", "-ar", "48000", str(self.wav)], check=True)

    def to_dev(self) -> "Clip":
        self.Y, self.UV, self.Yq = self.Y.to(DEV), self.UV.to(DEV), self.Yq.to(DEV)
        return self

    def box_to_band(self, cx_s: float, cy_s: float, side_s: float) -> tuple[float, float, float]:
        """Кроп в пикселях исходника → в пикселях полосы (центр x, центр y, сторона)."""
        return (cx_s - self.x0s) * self.k, cy_s * self.k, side_s * self.k


def theta(cx: torch.Tensor, cy: torch.Tensor, side: torch.Tensor, w: int, h: int, ang=None) -> torch.Tensor:
    """Аффинные матрицы grid_sample для квадратных кропов (центр/сторона в пикселях полосы), с поворотом ang (рад)."""
    n = len(cx)
    th = torch.zeros(n, 2, 3, device=DEV)
    c = torch.cos(ang) if ang is not None else torch.ones(n, device=DEV)
    s = torch.sin(ang) if ang is not None else torch.zeros(n, device=DEV)
    th[:, 0, 0] = side / w * c
    th[:, 0, 1] = -side / w * s
    th[:, 1, 0] = side / h * s
    th[:, 1, 1] = side / h * c
    th[:, 0, 2] = 2 * cx / w - 1
    th[:, 1, 2] = 2 * cy / h - 1
    return th


def traj(v: dict, clip: Clip, idx: torch.Tensor) -> tuple:
    """Плавная траектория кропа ролика: от кропа A к кропу B (smoothstep) — свои у каждого ролика."""
    N = v["N"]
    u = idx.float() / max(1, N - 1)
    u = u * u * (3 - 2 * u)
    a, b = v["boxA"], v["boxB"]
    cx = a[0] + (b[0] - a[0]) * u
    cy = a[1] + (b[1] - a[1]) * u
    sd = a[2] + (b[2] - a[2]) * u
    ang = (v.get("angA", 0.0) + (v.get("angB", 0.0) - v.get("angA", 0.0)) * u) * math.pi / 180
    return (*clip.box_to_band(cx, cy, sd), ang)


def sample(clip: Clip, v: dict, idx: torch.Tensor, out: int, chroma: bool = True, low: bool = False):
    """Кадры окна (Y и UV) по траектории ролика, размер out×out (UV — out/2); low — по копии 1/4 (отпечатки)."""
    fi = (v["f0"] + idx).clamp(0, clip.n - 1)
    cx, cy, sd, ang = traj(v, clip, idx)
    sd = sd / (torch.cos(ang.abs()) + torch.sin(ang.abs()))          # повёрнутый квадрат — внутри кадра (без углов)
    th = theta(cx, cy, sd, clip.w, clip.h, ang)
    gy = F.affine_grid(th, (len(idx), 1, out, out), align_corners=False)
    src = clip.Yq[fi].float() if low else clip.Y[fi].float()  # (Yq — half; на процессоре — float при выборке)
    Y = F.grid_sample(src, gy, mode="bilinear", padding_mode="border", align_corners=False)
    if not chroma:
        return Y, None
    gu = F.affine_grid(th, (len(idx), 2, out // 2, out // 2), align_corners=False)
    UV = F.grid_sample(clip.UV[fi].float(), gu, mode="bilinear", padding_mode="border", align_corners=False)
    return Y, UV


# ---------------- светотень (уникальность), слои надписей ----------------
def shade_t(seed: int) -> tuple[torch.Tensor, torch.Tensor]:
    """Поле светотени на окне (как V/B shade, MR_SHADE=2): y' = y·a + c — в Y-канале."""
    f = V._shade_orig(seed)[WY:WY + WS] if False else B.shade_field(seed)
    f = np.asarray(f, np.float32)
    f = f[: WS] if f.shape[0] >= WS else np.pad(f, ((0, WS - f.shape[0]), (0, 0)))
    ft = torch.from_numpy(np.ascontiguousarray(f)).to(DEV)[None, None]
    return 1.0 - ft.abs(), 255.0 * ft.clamp(min=0)


def rgba_t(img: Image.Image) -> tuple[torch.Tensor, int, int]:
    bb = img.getbbox()
    x, y = bb[0] // 2 * 2, bb[1] // 2 * 2
    im = img.crop((x, y, bb[2] + (bb[2] - x) % 2, bb[3] + (bb[3] - y) % 2))
    a = torch.from_numpy(np.asarray(im, np.uint8).copy()).to(DEV).permute(2, 0, 1).float()
    return a, x, y


def rgb_to_yuv(rgb: torch.Tensor) -> torch.Tensor:
    r, g, b = rgb[0], rgb[1], rgb[2]
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    u = (b - y) / 1.8556 + 128
    v_ = (r - y) / 1.5748 + 128
    y = y * (219 / 255) + 16
    u = (u - 128) * (224 / 255) + 128
    v_ = (v_ - 128) * (224 / 255) + 128
    return torch.stack([y, u, v_])


class Layer:
    """RGBA-надпись → предумноженные YUV-плоскости для склейки в YUV (Y полный, UV — /2)."""

    def __init__(self, img: Image.Image, t0: float | None = None, t1: float | None = None):
        self.t0, self.t1 = t0, t1
        if img.getbbox() is None:                       # пустой кадр (плашка ещё/уже прозрачная)
            self.h = self.w = 0
            return
        a, self.x, self.y = rgba_t(img)
        self.h, self.w = a.shape[1:]
        al = a[3:4] / 255
        yuv = rgb_to_yuv(a[:3])
        hd = torch.float16 if DEV == "cuda" else torch.float32   # половинная точность — меньше видеопамяти
        self.aY = al.to(hd)
        self.Y = (yuv[0:1] * al).to(hd)
        al2 = F.avg_pool2d(al[None], 2)[0]
        uv2 = F.avg_pool2d((yuv[1:3] * al)[None], 2)[0]
        self.aUV, self.UV = al2.to(hd), uv2.to(hd)
        self.t0, self.t1 = t0, t1

    def on(self, t: float) -> bool:
        return self.h > 0 and (self.t0 is None or t >= self.t0) and (self.t1 is None or t < self.t1)


def caption_layers(v: dict) -> list[Layer]:
    cap_lines, _ = B.CAPS[v["key"]]
    img, box = V.hook_white(cap_lines)                  # белый текст, полоса 200…WY−24 (V.WY=440 → сдвиг ниже)
    out = [Layer(img)]
    return out


def money_layers(v: dict) -> list[Layer]:
    mp = v["money"]
    top = WY - 76
    res = []
    intro = 0.8
    for k in range(1, 7):
        im, _ = B.money_pill(round(mp["v0"] * k / 7 / 10) * 10, top, px=52)
        res.append(Layer(im, (k - 1) * intro / 6, k * intro / 6))
    if mp["t"] is None:
        im, _ = B.money_pill(mp["v0"], top, px=52)
        res.append(Layer(im, intro, None))
    else:
        t = mp["t"]
        im, _ = B.money_pill(mp["v0"], top, px=52)
        res.append(Layer(im, intro, t))
        for k in range(1, 6):
            val = round(mp["v0"] + (mp["v1"] - mp["v0"]) * k / 6)
            im, _ = B.money_pill(val, top, px=52)
            res.append(Layer(im, t + (k - 1) * 0.1, t + k * 0.1))
        im, bx = B.money_pill(mp["v1"], top, px=52)
        res.append(Layer(im, t + 0.5, None))
        im, _ = B.chip(mp["chip"], mp["plus"], WY + 14)
        res.append(Layer(im, t, t + 1.8))
    return res


def sub_layers(v: dict) -> list[Layer]:
    return [Layer(B.sub_img(txt, v["sub_y"], v["sub_px"])[0], a, b) for a, b, txt in v["subs"]]


_PROMO: dict = {}
_PROMO_LOCK = threading.Lock()


def promo_layers(v: dict) -> list[Layer]:
    """Кадры «выпрыгивания» NEWLIFE (как B.promo_frames) — по ключу (поворот, масштаб, центр)."""
    key = tuple(v["promo"]) + (v["fps"],)
    with _PROMO_LOCK:
        if key in _PROMO:
            _PROMO[key] = _PROMO.pop(key)                   # свежий — в конец
            return _PROMO[key]
    if True:
        pdir = WORK / "promo" / f"p_{v['fps']}_{v['promo'][0]:+.0f}_{v['promo'][1]:.2f}_{v['promo'][2]}"
        x, y = B.promo_frames(pdir, PROJ, v["fps"], *v["promo"])
        fr = sorted(pdir.glob("p_*.png"))
        ls = []
        for f in fr:
            im = Image.open(f).convert("RGBA")
            can = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            can.alpha_composite(im, (x, y))
            ls.append(Layer(can))
        with _PROMO_LOCK:                               # 23.11: кэш рос без предела (~5 ГБ видеопамяти) — держим 4
            _PROMO[key] = ls
            while len(_PROMO) > 4:
                _PROMO.pop(next(iter(_PROMO)))
        return ls


# ---------------- план ролика ----------------
def rand_box(m: dict, rng: random.Random) -> tuple[float, float, float]:
    sw, sh, _ = B.src_info(m["src"])
    # юзер 23.11: «не по центру, прям влево» (было ±22 %) → ±11 % от центра; приближение до 0.6 — иначе момент даёт
    # всего ~10 уникальных роликов (замер g_lv: 0.80/±6 % → 10 из 120, 0.62/±10 % → 19, 0.55/±12 % → 25)
    s = rng.uniform(0.58, 1.0) * sh
    cx = 0.5 * sw + rng.uniform(-0.11, 0.11) * s
    cy = min(max(0.5 * sh + rng.uniform(-0.06, 0.06) * s, s / 2), sh - s / 2)
    return cx, cy, s


USED_BOX: dict = {}                                     # момент → [(A, B)] принятых траекторий (норм. параметры)
_UB_LOCK = threading.Lock()


def _bnorm(m: dict, b) -> np.ndarray:
    sw, sh, _ = B.src_info(m["src"])
    return np.array([(b[0] - 0.5 * sw) / sh * 4, (b[1] - 0.5 * sh) / sh * 4, b[2] / sh * 3])


def far_boxes(m: dict, rng: random.Random, k: int = 40):
    """Из k случайных пар (A, B) — самая далёкая от принятых траекторий момента (иначе почти все — «похожие»)."""
    with _UB_LOCK:
        used = list(USED_BOX.get(m["id"], []))
    best, bd = None, -1.0
    for _ in range(k if used else 1):
        a, b = rand_box(m, rng), rand_box(m, rng)
        va, vb = _bnorm(m, a), _bnorm(m, b)
        d = min((min(np.linalg.norm(va - ua) + np.linalg.norm(vb - ub), np.linalg.norm(va - ub) + np.linalg.norm(vb - ua))
                 for ua, ub in used), default=9.0)
        if d > bd:
            best, bd = (a, b), d
    return best


def make_plan(m: dict, row: dict, att: int) -> dict:
    rng = random.Random(row["seed"] * 31 + att)
    S, Dv, P0 = V.choose_window(m, PROJ, rng)
    fps = B.out_fps(m["src"])
    N = round(Dv * fps)
    v = dict(proj=PROJ, mid=m["id"], src=m["src"], key=row["key"], fps=fps, N=N, S=round(S, 4), P0=P0,
             sub_y=rng.randrange(*SUB_Y, 2), sub_px=rng.choice([74, 78, 82]),
             promo=[rng.choice([-3.0, 0.0, 3.0]), rng.choice([0.92, 1.0]), rng.choice([WY + 170, WY + 200, WY + 230])],
             track=rng.choice(B.TRACKS), wi=rng.randrange(2), m_ss=round(rng.uniform(2.0, 40.0), 2),
             shade=rng.randrange(1 << 30))
    v["boxA"], v["boxB"] = far_boxes(m, rng)
    v["angA"], v["angB"] = round(rng.uniform(-4.0, 4.0), 2), round(rng.uniform(-4.0, 4.0), 2)   # живая камера ±4°
    v["subs"] = V.subs_v2(m, S, N / fps)
    v["money"] = B.money_plan(m, row["key"], S, N / fps)
    v["meme"] = V.plan_meme(m, v)
    v["mus_db"] = round(V.MUS_DB + rng.uniform(-1.0, 1.0), 2)
    return v


# ---------------- отпечатки ДО сборки ----------------
def cells_pred(clip: Clip, v: dict) -> np.ndarray:
    """Клетки 16×17 полосы окна каждого кадра (Y, со светотенью) — как отпечаток готового ролика (strip SY0..SY1)."""
    N = v["N"]
    a_, c_ = shade_t(v["shade"])
    aq, cq = F.avg_pool2d(a_, 4), F.avg_pool2d(c_, 4)
    del a_, c_
    r0, r1 = (SY0 - WY), (SY1 - WY)
    out = []
    with torch.no_grad():
        for s in range(0, N, 64):
            idx = torch.arange(s, min(N, s + 64), device=DEV)
            Y, _ = sample(clip, v, idx, 270, chroma=False, low=True)  # по копии 1/4, всё в 1/4 (без растяжения)
            Y = Y[:, :, r0 // 4:r1 // 4]
            Y = Y * aq[:, :, r0 // 4:r1 // 4] + cq[:, :, r0 // 4:r1 // 4] * (219 / 255)
            out.append(F.adaptive_avg_pool2d(Y, (16, 17))[:, 0].cpu().numpy())
    return np.concatenate(out)


# ---------------- склейка и кодирование ----------------
def render(clip: Clip, v: dict, dest: Path) -> np.ndarray:
    """Кадры → ffmpeg (yuv420p по трубе) + звук. → эталон сверки: серые 64×40 полосы каждого кадра."""
    N, fps = v["N"], v["fps"]
    Dv = N / fps
    lay_static = caption_layers(v)
    lay_t = money_layers(v) + sub_layers(v)
    prom = promo_layers(v)
    a_, c_ = shade_t(v["shade"])
    P0 = v["P0"]
    # звук
    gg = V.game_gain(dict(v, mid=v["mid"]))
    mg = B.music_gain(v["track"], v["mus_db"])

    def ms(t_: float) -> int:
        return max(0, round(t_ * 1000))
    off = v["S"] - clip.t0
    fc = (f"[1:a]atrim={off:.4f}:{off + Dv:.4f},asetpts=PTS-STARTPTS,volume={gg}dB,"
          f"alimiter=limit=0.9:attack=5:release=60[gn];"
          f"[2:a]aresample=48000,volume={mg}dB,{V.MUS_EQ},atrim=0:{Dv:.3f},afade=t=in:d=0.25,"
          f"afade=t=out:st={Dv - 0.6:.3f}:d=0.6[mu];"
          f"[3:a]atrim=0:0.9,adelay={ms(P0 - 0.22)}|{ms(P0 - 0.22)},volume=0.42[wh];"
          f"[4:a]atrim=0:0.5,adelay={ms(P0)}|{ms(P0)},volume=0.55[pp];")
    mix = ["[gn]", "[mu]", "[wh]", "[pp]"]
    ins = ["-i", str(clip.wav), "-ss", f"{v['m_ss']:.2f}", "-t", f"{Dv + 1:.2f}", "-i", str(B.MUSIC / v["track"]),
           "-i", str(B.WHOOSH[v["wi"]]), "-i", str(B.POP[v["wi"]])]
    for j, e in enumerate(v.get("meme") or []):
        p, st, _ = V.SFX[e["n"]]
        fo = max(0.05, e["ln"] - 0.22)
        fc += (f"[{5 + j}:a]atrim={st:.3f}:{st + e['ln']:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
               f"aformat=channel_layouts=stereo,afade=t=out:st={fo:.3f}:d=0.2,volume={e['g']}dB,"
               f"adelay={ms(e['t'])}|{ms(e['t'])}[mm{j}];")
        mix.append(f"[mm{j}]")
        ins += ["-i", str(p)]
    fc += f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", *ins, "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-t", f"{Dv:.4f}",
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    exp = []
    r0, r1 = SY0 - WY, SY1 - WY
    try:
        with torch.no_grad():
            for s in range(0, N, 12):
                idx = torch.arange(s, min(N, s + 12), device=DEV)
                Yw, UVw = sample(clip, v, idx, WS)
                Yw = Yw * a_ + c_ * (219 / 255)                       # светотень (в Y, к белому/чёрному)
                n = len(idx)
                Yc = torch.zeros(n, 1, H, W, device=DEV) + 16.0
                UVc = torch.zeros(n, 2, H // 2, W // 2, device=DEV) + 128.0
                Yc[:, :, WY:WY + WS] = Yw
                UVc[:, :, WY // 2:(WY + WS) // 2] = UVw
                # надписи — одной операцией на все кадры пачки, где слой виден (было: по кадру — тысячи мелких операций)
                ts = [(s + k) / fps for k in range(n)]
                jobs = [(l_, list(range(n))) for l_ in lay_static if l_.h]
                jobs += [(l_, [k for k in range(n) if l_.on(ts[k])]) for l_ in lay_t]
                for k in range(n):
                    pi = int(round((ts[k] - P0) * fps))
                    if 0 <= pi < len(prom) and prom[pi].h:
                        jobs.append((prom[pi], [k]))
                for l_, ks in jobs:
                    if not ks or l_.h == 0:
                        continue
                    sel = ks if len(ks) < n else slice(None)
                    ys = Yc[sel, :, l_.y:l_.y + l_.h, l_.x:l_.x + l_.w]
                    Yc[sel, :, l_.y:l_.y + l_.h, l_.x:l_.x + l_.w] = ys * (1 - l_.aY) + l_.Y
                    y2, x2 = l_.y // 2, l_.x // 2
                    us = UVc[sel, :, y2:y2 + l_.h // 2, x2:x2 + l_.w // 2]
                    UVc[sel, :, y2:y2 + l_.h // 2, x2:x2 + l_.w // 2] = us * (1 - l_.aUV) + l_.UV
                # эталон — в полном диапазоне (распаковка yuv420p → gray растягивает 16–235 в 0–255)
                exp.append(((F.adaptive_avg_pool2d(Yc[:, :, SY0:SY1].clamp(16, 235), (GH_, GW_))[:, 0] - 16)
                            * (255 / 219)).cpu().numpy())
                Yb = Yc.clamp(0, 255).round().to(torch.uint8).reshape(n, -1)
                Ub = UVc.clamp(0, 255).round().to(torch.uint8).reshape(n, -1)
                buf = torch.cat([Yb, Ub], 1).cpu().numpy()
                try:
                    pr.stdin.write(buf.tobytes())
                except (BrokenPipeError, OSError):
                    err = pr.stderr.read().decode("utf-8", "replace")[-600:]
                    raise RuntimeError(f"ffmpeg закрылся на кадре {s}: {err}")
        pr.stdin.close()
        err = pr.stderr.read()
        pr.wait()
    except Exception:
        pr.kill()
        raise
    if pr.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg: " + err.decode("utf-8", "replace")[-500:])
    return np.concatenate(exp)


CELLS: dict = {}                                        # готовый файл → клетки 16×17 (для банка — как финальная проверка)


def check_file(path: Path, exp: np.ndarray, v: dict) -> list:
    """Готовый файл (распаковка процессором): кадров ровно N, каждый = отправленному (лучше соседних ±3),
    без пустых/зелёных/повторов посреди движения."""
    path.with_suffix(".r.raw").unlink(missing_ok=True)
    path.with_suffix(".h.raw").unlink(missing_ok=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", "-i", str(path), "-filter_complex",
                          f"[0:v]split=3[a][b][c];[a]crop=iw:{SY1 - SY0}:0:{SY0},scale={GW_}:{GH_}:flags=area,format=gray[g];"
                          f"[b]crop=iw:{WS}:0:{WY},scale=54:54,format=rgb24[r];"
                          f"[c]crop=iw:{SY1 - SY0}:0:{SY0},scale=17:16:flags=area,format=gray[h]",
                          "-map", "[g]", "-f", "rawvideo", "pipe:1", "-map", "[r]", "-f", "rawvideo",
                          str(path.with_suffix(".r.raw")), "-map", "[h]", "-f", "rawvideo",
                          str(path.with_suffix(".h.raw"))], capture_output=True).stdout
    hp = path.with_suffix(".h.raw")
    CELLS[str(path)] = np.fromfile(hp, np.uint8).reshape(-1, 16, 17).astype(np.int16) if hp.exists() else None
    hp.unlink(missing_ok=True)
    g = np.frombuffer(raw, np.uint8).reshape(-1, GH_, GW_).astype(np.float32)
    rp = path.with_suffix(".r.raw")
    R = np.fromfile(rp, np.uint8).reshape(-1, 54, 54, 3)
    rp.unlink(missing_ok=True)
    N = v["N"]
    if len(g) != N:
        return [("кадров", len(g), N)]
    flags = []
    o = g - g.mean(axis=(1, 2), keepdims=True)
    e = exp - exp.mean(axis=(1, 2), keepdims=True)
    for f_ in range(N):
        d = {k: float(np.abs(o[f_] - e[f_ + k]).mean()) for k in range(-3, 4) if 0 <= f_ + k < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            flags.append((f_, "мусор", round(d[best], 1)))
        elif best != 0 and d[0] - d[best] > 0.8:
            flags.append((f_, best, round(d[0] - d[best], 2)))
    m = R.astype(np.int16).mean(axis=(1, 2))
    flags += [("пусто", i) for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 4]
    return flags


# ---------------- партия ----------------
REVERSE = False
EXHAUST: dict = {}                                      # момент → подряд роликов без уникального варианта
def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / f"{PROJ}_matreshka_{CODE}_{plat}_150" / f"matreshka_{plat.lower()}_{n + 1:04d}_{PROJ}.mp4"


def rows_for(ids: list[str], n_tt: int, n_yt: int) -> list[dict]:
    rng = random.Random(17391)
    total = n_tt + n_yt
    wt = {k: M39[k]["w"] for k in ids}
    quota = {k: 0 for k in ids}
    for _ in range(total):
        k = min(ids, key=lambda k_: (quota[k_] + 1) / wt[k_])
        quota[k] += 1
    rows, use_key = [], {}
    for mid, q in quota.items():
        for _ in range(q):
            rows.append(dict(mid=mid))
    rng.shuffle(rows)
    for j, r in enumerate(rows):
        m = B.MOMENTS[r["mid"]]
        key = min(m["keys"], key=lambda k_: (use_key.get(k_, 0), rng.random()))
        use_key[key] = use_key.get(key, 0) + 1
        r.update(key=key, plat="TT" if j % 2 == 0 else "YT", n=j // 2, seed=rng.randrange(1 << 30))
    return rows


def apply_review() -> list[str]:
    """moments_1739.json: {момент: {w, k0, k1, b, a?, keys?}} — разбор юмора (кто/что/реакция) и концы фраз."""
    global M39
    M39 = json.loads((WORK / "moments_1739.json").read_text(encoding="utf-8"))
    for mid, d in M39.items():
        m = B.MOMENTS[mid]
        for k in ("k0", "k1", "b", "a", "s0", "keys", "hx", "hy"):
            if k in d:
                m[k] = d[k]
        m["w"] = d["w"]
        m["button"] = True
        m["dur"] = tuple(d.get("dur", (15.0, 19.0)))
        m["fix"] = list(m.get("fix") or []) + [tuple(x) for x in d.get("fix", [])]
        ws = V.WV2.get(mid, [])                          # пословно: «4 | секунды» в разных кусках субтитров
        for src_, dst_ in d.get("wfix", []):
            n_ = len(src_)
            for i in range(len(ws) - n_ + 1):
                if [V._nw(w[2]) for w in ws[i:i + n_]] == [V._nw(s_) for s_ in src_]:
                    tail = ws[i + n_ - 1][2][len(ws[i + n_ - 1][2].rstrip(".,!?…")):]
                    for j, s_ in enumerate(dst_[:n_]):
                        ws[i + j][2] = s_ + (tail if j == n_ - 1 else "")
        m.pop("_sp2", None)
    return list(M39)



from contextlib import contextmanager


@contextmanager
def _acc_lock(acc: Path, timeout: float = 60.0):
    """Замок общего банка между процессами и машинами (файл acc/.bank.lock, O_EXCL работает и по SMB)."""
    lk = acc / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time():.0f}".encode()); os.close(fd)
            break
        except (FileExistsError, PermissionError):     # Windows: замок удаляется другим процессом
            try:
                if time.time() - lk.stat().st_mtime > 30:       # брошенный замок (процесс убит)
                    lk.unlink(missing_ok=True); continue
            except OSError:
                pass
            if time.time() - t0 > timeout:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        lk.unlink(missing_ok=True)

def run(rows: list[dict], workers: int, test: bool, outdir: Path | None = None) -> None:
    from core.farm_node import Claims
    B._torch()                                           # (там ночное ограничение 0.10 видеопамяти) — снимаем:
    if DEV == "cuda":
        torch.cuda.set_per_process_memory_fraction(float(os.environ.get("MR_FRAC", "0.72")))     # 2 окна (текущее + следующее) ~3.4 ГБ + потоки; ~2.2 ГБ — NVENC
    bank = B.Bank(400000)
    acc = WORK / ("acc_test" if test else "acc")
    acc.mkdir(parents=True, exist_ok=True)
    bank.sync(acc)
    cl = None if test else Claims(WORK / "claims")
    plans = WORK / "plans"
    plans.mkdir(parents=True, exist_ok=True)
    bank_lock = threading.Lock()
    last_sync = [time.time()]
    stat = {"ok": 0, "sim": 0, "bad": 0, "err": 0}
    t_start = time.time()
    checks = ThreadPoolExecutor(6)
    pend = []
    by_m: dict = {}
    for r in rows:
        by_m.setdefault(r["mid"], []).append(r)

    def finish(dest: Path, tmp: Path, exp: np.ndarray, v: dict, key: str, h01: np.ndarray):
        try:
            fl = check_file(tmp, exp, v)
        except Exception as e:  # noqa: BLE001
            fl = [("проверка", str(e)[:100])]
        cells_f = CELLS.pop(str(tmp), None)
        if fl or cells_f is None:
            stat["bad"] += 1
            tmp.unlink(missing_ok=True)
            log(f"  брак {dest.name}: {fl[:4]}")
            if cl:
                cl.drop(key)
            return
        with bank_lock, _acc_lock(acc):                     # похож на принятые по ГОТОВОМУ файлу — не принимаем
            bank.sync(acc)                                  # (замок общий для ПК и ноутбука: без гонки двух приёмок)
            nn = bank.near(cells_f.astype(np.float32))
            if nn > max(1, int(float(os.environ.get("MR_LIM", "0.012")) * v["N"])):   # сумма обеих сторон ≤ 1,2 % (юзер: 1,27 % — норм)
                stat["sim"] += 1
                tmp.unlink(missing_ok=True)
                log(f"  {dest.name}: готовый файл похож на принятые ({nn} кадров) — в добор")
                if cl:
                    cl.drop(key)
                return
            h01 = B.hash01(cells_f)
            bank.add(h01)
            np.save(acc / f"{dest.name}.npy", np.packbits(h01, axis=1))   # в общий банк ДО снятия замка
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, dest)
        try:
            bank.loaded.add(f"{dest.name}.npy@{(acc / f'{dest.name}.npy').stat().st_mtime_ns}")
        except OSError:
            pass
        (plans / f"{dest.stem}.json").write_text(json.dumps({k: (list(x) if isinstance(x, tuple) else x)
                                                             for k, x in v.items()}, ensure_ascii=False),
                                                 encoding="utf-8")
        if cl:
            cl.done(key)
        stat["ok"] += 1
        rate = stat["ok"] / max(1e-6, (time.time() - t_start) / 60)
        log(f"{dest.name} ({v['mid']}) | готово {stat['ok']} ({rate:.1f}/мин) | {stat}")

    def one(r: dict, clip: Clip):
        for _ in range(6):                               # нехватка видеопамяти — подождать и повторить, не падать
            try:
                return one_(r, clip)
            except torch.OutOfMemoryError:
                if DEV == "cuda":
                    torch.cuda.empty_cache()
                time.sleep(2.0)
        log(f"  {r['plat']}_{r['n']:04d}: видеопамяти не хватило 6 раз")
        if cl:
            cl.drop(f"{r['plat']}_{r['n']:04d}")
        return False

    def one_(r: dict, clip: Clip):
        key = f"{r['plat']}_{r['n']:04d}"
        if EXHAUST.get(r["mid"], 0) >= 3:                # момент исчерпан — ролик сразу на второй круг
            return False
        dest = (outdir / f"test_{r['n'] + 1:02d}_{r['mid']}.mp4") if test else out_path(r["plat"], r["n"])
        if not test and (dest.exists() or not cl.take(key)):
            return True
        m = B.MOMENTS[r["mid"]]
        dest.parent.mkdir(parents=True, exist_ok=True)      # ffmpeg пишет .part прямо в папку выдачи
        for att in range(60):
            v = make_plan(m, r, att)
            v["f0"] = int(round((v["S"] - clip.t0) * clip.fps))
            if v["f0"] < 0 or v["f0"] + v["N"] > clip.n:
                continue
            cells = cells_pred(clip, v)
            with bank_lock:
                if time.time() - last_sync[0] > 15:          # отпечатки другой машины (общая папка acc)
                    bank.sync(acc)
                    last_sync[0] = time.time()
                nn = bank.near(cells)
                lim = max(1, int(0.01 * v["N"]))   # ТЗ: ≤ 1 % общих кадров
                if nn > lim:
                    stat["sim"] += 1
                    continue
                h01 = None                                  # в банк — отпечатки ГОТОВОГО файла (в finish)
                with _UB_LOCK:
                    USED_BOX.setdefault(m["id"], []).append((_bnorm(m, v["boxA"]), _bnorm(m, v["boxB"])))
                n0 = bank.n
            try:
                exp = render(clip, v, dest)
            except Exception as e:  # noqa: BLE001
                stat["err"] += 1
                log(f"  ошибка {dest.name}: {str(e)[-200:]}")
                continue
            pend.append(checks.submit(finish, dest, dest.with_name(dest.stem + ".part.mp4"), exp, v, key, h01))
            EXHAUST[r["mid"]] = 0
            return True
        log(f"  {dest.name}: похожих вариантов не осталось")
        EXHAUST[r["mid"]] = EXHAUST.get(r["mid"], 0) + 1
        if cl:
            cl.drop(key)
        return False

    failed: list = []
    orig_one = one

    def one(r: dict, clip: Clip):                       # noqa: F811 — обёртка: запомнить ролики без варианта
        if orig_one(r, clip) is False and not test:
            failed.append(r)
    def load(mid_):
        m_ = B.MOMENTS[mid_]
        lo_, hi_ = m_["dur"]
        return Clip(m_, max(0.0, m_["a"] - 0.6, m_["k1"] - hi_ - 1.2), m_["k1"] + 5.3, dev="cpu")
    todo = [(mid, rs) for mid, rs in by_m.items() if any(not out_path(r["plat"], r["n"]).exists() for r in rs) or test]
    if REVERSE:
        todo = todo[::-1]
    pre = ThreadPoolExecutor(1)
    nxt = pre.submit(load, todo[0][0]) if todo else None
    for i, (mid, rs) in enumerate(todo):
        m = B.MOMENTS[mid]
        clip = nxt.result().to_dev()
        nxt = pre.submit(load, todo[i + 1][0]) if i + 1 < len(todo) else None
        log(f"момент {mid}: окно {clip.t0:.1f}–{m['b']:.1f}, кадров {clip.n}, роликов {len(rs)}")
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(lambda r_: one(r_, clip), rs))
        del clip
        if DEV == "cuda":
            torch.cuda.empty_cache()
    pre.shutdown()
    if failed and not test:                             # ещё круг: те же номера роликов — на другие моменты
        ids = [k for k in sorted(by_m, key=lambda k: -M39[k]["w"]) if EXHAUST.get(k, 0) < 3] or list(by_m)
        moved: dict = {}
        for i, r in enumerate(failed):
            r2 = dict(r, mid=ids[i % len(ids)], seed=r["seed"] + 7919)
            r2["key"] = B.MOMENTS[r2["mid"]]["keys"][i % len(B.MOMENTS[r2["mid"]]["keys"])]
            moved.setdefault(r2["mid"], []).append(r2)
        log(f"второй круг: {len(failed)} роликов на другие моменты")
        failed.clear()
        for mid, rs in moved.items():
            m = B.MOMENTS[mid]
            lo, hi = m["dur"]
            clip = Clip(m, max(0.0, m["a"] - 0.6, m["k1"] - hi - 1.2), m["k1"] + 5.3)
            with ThreadPoolExecutor(workers) as ex:
                list(ex.map(lambda r_: one(r_, clip), rs))
            del clip
            if DEV == "cuda":
                torch.cuda.empty_cache()
    for f in pend:
        f.result()
    checks.shutdown()
    log("итог:", stat, f"{stat['ok'] / max(1e-6, (time.time() - t_start) / 60):.1f}/мин")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    global REVERSE
    REVERSE = a.reverse
    B.load_moments()
    WORK.mkdir(parents=True, exist_ok=True)
    ids = apply_review()
    if a.only:
        ids = [i for i in ids if i in a.only]
    if a.test:
        out = WORK / "test"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*.mp4"):
            f.unlink()
        rows = []
        for i, mid in enumerate(sorted(ids, key=lambda k: -M39[k]["w"])[: a.test]):
            m = B.MOMENTS[mid]
            rows.append(dict(mid=mid, key=m["keys"][0], plat="TT", n=i, seed=random.Random(i * 7 + 1739).randrange(1 << 30)))
        run(rows, a.workers, True, out)
        return 0
    if a.batch:
        pj = WORK / "rows.json"
        if not pj.exists():
            pj.write_text(json.dumps(rows_for(ids, 150, 150), ensure_ascii=False), encoding="utf-8")
        run(json.loads(pj.read_text(encoding="utf-8")), a.workers, False)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
