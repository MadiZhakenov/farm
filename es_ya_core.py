"""Яндекс «ES YA»: основа ролика с новым вопросом — Егор (исходник) + наш чистый телефон + голос Егора без фона.

Сценарий (время исходника → время ролика):
  0–11.75   Егор как есть (Х, «Берём телефон…»)
  11.75–14.88  наш телефон на весь экран поверх размытого Егора: Safari ya.ru → главная (вместо истории браузера и акции)
  14.88–20.6   Егор сверху, наш телефон снизу по следу телефона исходника (П «…пишем вопрос… Например,»)
  →  телефон на весь экран, набор НОВОГО вопроса с клавиатурой (голос Егора с его вопросом вырезан)
  →  Н «Нажимаем кнопку Найти» → «Готовлю ответ…» → Г «нейросеть выдаёт готовый ответ…» + настоящий ответ по словам
  →  уход телефона вверх с размытием → Ф «Поздравляю, теперь вы умеете пользоваться ИИ»
Кадры собираются в torch на видеокарте, сырые кадры → NVENC. Концепции навешиваются через hooks (pre/overlay/post).
"""
from __future__ import annotations

import io
import os
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "downloads/es_ya/src.mp4"
VOC = ROOT / "output/_work/es_ya/demucs/htdemucs/src/vocals.wav"
FPS, W, H, SRC_FPS = 30, 1080, 1920, 25
BEZ, SW, SH = 44, 964, 2088
DW, DH = SW + 2 * BEZ, SH + 2 * BEZ
PX = (W - DW) // 2  # 14
FULL_TOP = 110
if str(Path(__file__).resolve()).startswith("\\\\") or os.environ.get("FARM_REMOTE") == "1":   # ноутбук: ffmpeg под Quick Sync, torch на Arc (core/hw.py)
    from core import hw as _hw
    _hw.install()
    DEV = torch.device(_hw.device())
else:
    DEV = torch.device("cuda")
SR = 48000


# ---------- источник ----------
class Reader:
    """Последовательное чтение кадров исходника с t0 (распаковка на видеокарте, кадры в обычной памяти)."""

    def __init__(self, t0: float, t1: float):
        self.t0, self.cur, self.frame = t0, -1, None
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0 + 0.2:.3f}",
                                   "-i", str(SRC), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)

    def at(self, t: float) -> torch.Tensor:
        idx = max(0, int(round((t - self.t0) * SRC_FPS)))
        while self.cur < idx:
            b = self.p.stdout.read(W * H * 3)
            if len(b) < W * H * 3:
                break
            self.frame = torch.frombuffer(bytearray(b), dtype=torch.uint8).view(H, W, 3).to(DEV, non_blocking=True)
            self.cur += 1
        return self.frame

    def close(self):
        self.p.kill()


def blur(img: torch.Tensor, k: int = 4) -> torch.Tensor:
    """Сильное размытие: вниз в 8 раз, два прохода усреднения, обратно."""
    x = img.permute(2, 0, 1)[None].half() / 255
    s = F.interpolate(x, size=(H // 8, W // 8), mode="area")
    for _ in range(2):
        s = F.avg_pool2d(F.pad(s, (k, k, k, k), mode="replicate"), 2 * k + 1, stride=1)
    return (F.interpolate(s, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0) * 255)


# ---------- телефон ----------
def _rrect(h: int, w: int, r: float, soft: float = 1.5) -> torch.Tensor:
    y = torch.arange(h, device=DEV).float()[:, None] + 0.5
    x = torch.arange(w, device=DEV).float()[None] + 0.5
    dx = torch.clamp(torch.maximum(r - x, x - (w - r)), min=0)
    dy = torch.clamp(torch.maximum(r - y, y - (h - r)), min=0)
    d = torch.sqrt(dx * dx + dy * dy) - r
    return torch.clamp(0.5 - d / soft, 0, 1)


class Device:
    """Корпус iPhone (рамка, кромка, «островок») + тень; экран вставляется из PNG состояния."""

    def __init__(self):
        outer = _rrect(DH, DW, 170)
        inner = torch.zeros_like(outer)
        inner[BEZ:BEZ + SH, BEZ:BEZ + SW] = _rrect(SH, SW, 128)
        ring = outer - F.pad(_rrect(DH - 8, DW - 8, 166), (4, 4, 4, 4))
        self.alpha = outer.half()
        self.scr_mask = inner.half()
        body = torch.zeros(DH, DW, 3, device=DEV, dtype=torch.half)
        body[:] = torch.tensor([12, 12, 14], device=DEV, dtype=torch.half)
        body += ring.half()[..., None] * torch.tensor([70, 70, 76], device=DEV, dtype=torch.half)
        self.body = body
        isl = torch.zeros(DH, DW, device=DEV)
        isl[BEZ + 30:BEZ + 30 + 92, (DW - 300) // 2:(DW + 300) // 2] = _rrect(92, 300, 46)
        self.island = isl.half()
        sh = F.pad(outer[None, None], (60, 60, 60, 60))
        for _ in range(3):
            sh = F.avg_pool2d(sh, 41, stride=1, padding=20)
        self.shadow = (sh[0, 0] * 0.55).half()  # (DH+120)×(DW+120)
        self.cache: dict = {}

    def _trim(self):
        """Кэш экранов ограничен (кадры живой записи Safari идут по одному разу — не копим их в видеопамяти)."""
        while len(self.cache) > 16:
            self.cache.pop(next(iter(self.cache)))

    def img(self, png: bytes) -> torch.Tensor:
        key = hash(png)
        if key not in self.cache:
            self._trim()
            arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
            import es_ya_home as HM
            if not HM.is_raw(png):
                arr = HM.fix_screen(arr)               # настоящая строка состояния iOS + аватар, как в исходнике
            scr = torch.from_numpy(np.ascontiguousarray(arr)).to(DEV).half()
            full = self.body.clone()
            m = self.scr_mask[BEZ:BEZ + SH, BEZ:BEZ + SW, None]
            full[BEZ:BEZ + SH, BEZ:BEZ + SW] = full[BEZ:BEZ + SH, BEZ:BEZ + SW] * (1 - m) + scr * m
            full = full * (1 - self.island[..., None])
            self.cache[key] = full.clamp(0, 255).byte()
        return self.cache[key].half()

    def scaled(self, png: bytes, scale: float):
        """(картинка, альфа, тень) телефона в масштабе scale (кэш по состоянию и масштабу)."""
        img = self.img(png)
        if abs(scale - 1) < 1e-3:
            return img, self.alpha, self.shadow
        key = (hash(png), round(scale, 3))
        if key not in self.cache:
            self._trim()
            h, w = int(round(DH * scale)), int(round(DW * scale))
            rs = lambda x, hh, ww: F.interpolate(x.permute(2, 0, 1)[None].float(), size=(hh, ww), mode="area")[0].permute(1, 2, 0).half()
            sh_h, sh_w = int(round(self.shadow.shape[0] * scale)), int(round(self.shadow.shape[1] * scale))
            self.cache[key] = (rs(img, h, w), rs(self.alpha[..., None], h, w)[..., 0], rs(self.shadow[..., None], sh_h, sh_w)[..., 0])
        return self.cache[key]

    def paste(self, frame: torch.Tensor, png: bytes, top: float, vy: float = 0.0, left: float | None = None, scale: float = 1.0) -> torch.Tensor:
        """Вклейка телефона (кадр float16 H×W×3, 0..255); vy — скорость пикс/кадр → размытие в движении; по центру по x."""
        img, al, sh = self.scaled(png, scale)
        left = int(round((W - al.shape[1]) / 2)) if left is None else int(left)
        n = 1 if abs(vy) < 20 else min(14, int(abs(vy) / 12) + 3)
        acc = torch.zeros_like(frame)
        for i in range(n):
            y = int(round(top + (0.5 * vy * (i / max(1, n - 1) - 0.5) if n > 1 else 0)))
            out = frame.clone()
            pad = (sh.shape[1] - al.shape[1]) // 2
            self._blend(out, None, sh, y - pad + int(26 * scale), left - pad)
            self._blend(out, img, al, y, left)
            acc += out
        return acc / n

    @staticmethod
    def _blend(out, img, a, y, x):
        h, w = a.shape
        y0, y1 = max(0, y), min(H, y + h)
        x0, x1 = max(0, x), min(W, x + w)
        if y0 >= y1 or x0 >= x1:
            return
        aa = a[y0 - y:y1 - y, x0 - x:x1 - x, None]
        if img is None:
            out[y0:y1, x0:x1] *= (1 - aa)
        else:
            out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1 - aa) + img[y0 - y:y1 - y, x0 - x:x1 - x] * aa


# ---------- сценарий ----------
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


SRC_TRACK = [(14.88, 660), (14.92, 848), (15.2, 868), (16.28, 868), (16.64, 1060)]  # наш верх ≤ верх телефона исходника − 16


def src_track(t: float) -> float:
    for (a, ya), (b, yb) in zip(SRC_TRACK, SRC_TRACK[1:]):
        if a <= t <= b:
            return ya + (yb - ya) * (t - a) / (b - a)
    return SRC_TRACK[-1][1] if t > SRC_TRACK[-1][0] else SRC_TRACK[0][1]


@dataclass
class Plan:
    typing_s: float
    t_type: float = 20.95       # начало набора
    t_find: float = 0           # голос «Нажимаем кнопку Найти» (src 26.0)
    t_ans: float = 0            # голос «Всё, нейросеть…» (src 28.2)
    t_full: float = 0           # ответ целиком
    t_out: float = 0            # уход телефона
    t_end: float = 0
    hold: float = 1.3
    scale: float = 1.0          # масштаб телефона в полноэкранных частях (концепции оставляют место под графику)
    top: float = FULL_TOP       # верх телефона в полноэкранных частях
    events: list = field(default_factory=list)  # (время, звук)
    off: float = 0.0            # длительность вставки до основы (ставит render)

    def __post_init__(self):
        self.t_find = self.t_type + self.typing_s + 0.25
        self.t_ans = self.t_find + 2.2
        self.t_full = self.t_ans + 2.3
        self.t_out = self.t_ans + 3.75 + self.hold
        self.t_end = self.t_out + (35.55 - 32.4)


def saf_fit(P) -> tuple[float, float]:
    """Масштаб и верх телефона в Safari-части: весь телефон в кадре с полями ~40 px."""
    sc = min(P.scale, (1920 - 80) / DH)
    return sc, (1920 - DH * sc) / 2


def frame_spec(t: float, P: Plan, st: dict) -> dict:
    """Что на кадре в момент t: источник фона, размытие, состояние экрана, положение телефона."""
    if t < 11.75:
        return dict(bg=t, blur=0.0)
    if t < 14.88:
        k = ease((t - 11.75) / 0.35)
        sc_s, top_s = saf_fit(P)                     # Safari целиком в кадре (клавиатура не обрезана, как в исходнике)
        top = 1920 + (top_s - 1920) * k
        import es_ya_home as _HM
        scr = _HM.seq_at(t)                            # набор «ya.ru» в Safari — живая запись из исходника, мусор убран
        return dict(bg=min(t, 11.72), blur=ease((t - 11.75) / 0.3), phone=scr, top=top, vy=(top_s - 1920) / 0.35 / FPS if k < 1 else 0, scale=sc_s)
    if t < 20.6:
        sc = 1.0
        if t < 15.2:
            k = ease((t - 14.88) / 0.32)
            sc_s, top_s = saf_fit(P)
            top = top_s + (868 - top_s) * k
            vy = (868 - top_s) / 0.32 / FPS if k < 1 else 0
            sc = sc_s + (1 - sc_s) * k
        else:
            top, vy = src_track(t), (src_track(t + 1 / FPS) - src_track(t))
        top = min(top, src_track(t)) if t >= 14.92 else top
        scr = st["safari_home"] if t < 17.35 else st["input"][0]
        return dict(bg=t, blur=max(0.0, 1 - (t - 14.88) / 0.3), phone=scr, top=top, vy=vy, scale=sc)
    if t < P.t_type:
        k = ease((t - 20.6) / (P.t_type - 20.6))
        return dict(bg=t, blur=k, phone=st["input"][0], top=1060 + (P.top - 1060) * k,
                    vy=(P.top - 1060) / (P.t_type - 20.6) / FPS if k < 1 else 0, scale=1 + (P.scale - 1) * k)
    bg_t = 20.6 + (t - 20.6) * 0.6  # размытый фон идёт медленнее — Егор под размытием не «говорит»
    if t < P.t_find:
        f = int((t - P.t_type) * FPS)
        n = st["plan"][min(f, len(st["plan"]) - 1)]
        return dict(bg=bg_t, blur=1.0, phone=st["input"][min(n, len(st["input"]) - 1)], top=P.top, scale=P.scale)
    if t < P.t_ans:
        scr = st["input"][-1] if t < P.t_find + 0.95 else (st["find"] if t < P.t_find + 1.25 else st["loading"])
        return dict(bg=bg_t, blur=1.0, phone=scr, top=P.top, scale=P.scale)
    if t < P.t_out:
        if t < P.t_ans + 0.15:
            scr = st["loading"]
        elif t < P.t_full:
            k = int((t - P.t_ans - 0.15) / (P.t_full - P.t_ans - 0.15) * len(st["stream"]))
            scr = st["stream"][min(k, len(st["stream"]) - 1)]
        else:
            scr = st["full"]
        return dict(bg=bg_t, blur=1.0, phone=scr, top=P.top, scale=P.scale)
    k = (t - P.t_out) / 0.3
    src_t = 32.4 + (t - P.t_out)
    if k < 1:
        top = P.top + (-DH - 200 - P.top) * (k * k)
        return dict(bg=src_t, blur=1 - ease(k), phone=st["full"], top=top, vy=(-DH - 200 - P.top) * 2 * k / 0.3 / FPS, scale=P.scale)
    return dict(bg=src_t, blur=0.0)


# ---------- звук ----------
def _wav(path: Path, t0: float = 0, dur: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}"] + (["-t", f"{dur:.3f}"] if dur else []) + \
          ["-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


def sfx(kind: str, rnd: np.random.Generator) -> np.ndarray:
    if kind == "whoosh":                                   # юзер 16.12: «не везде свиш» — переходы тем же свушем H
        from es_ya_kit import text_sfx
        x = text_sfx()
        if x is not None:
            return x
    if kind == "click":
        n = int(0.035 * SR); t = np.arange(n) / SR
        x = rnd.standard_normal(n) * np.exp(-t * 260) * 0.35 + np.sin(2 * np.pi * rnd.uniform(1800, 2600) * t) * np.exp(-t * 400) * 0.25
    elif kind == "tap":
        n = int(0.06 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 900 * t) * np.exp(-t * 90) * 0.4 + rnd.standard_normal(n) * np.exp(-t * 300) * 0.15
    elif kind == "whoosh":
        n = int(0.45 * SR); t = np.arange(n) / SR
        noise = rnd.standard_normal(n)
        env = np.sin(np.pi * t / t[-1]) ** 2
        cut = np.cumsum(noise); cut -= np.convolve(cut, np.ones(40) / 40, "same")
        x = (noise * 0.25 + cut * 0.03) * env * 0.5
    elif kind == "boom":
        n = int(1.6 * SR); t = np.arange(n) / SR
        f = 70 * np.exp(-t * 1.5) + 32
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2) * 0.9 + rnd.standard_normal(n) * np.exp(-t * 18) * 0.25
    elif kind == "riser":
        n = int(1.5 * SR); t = np.arange(n) / SR
        f = 200 * (8 ** (t / t[-1]))
        x = (np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.15 + rnd.standard_normal(n) * 0.12) * (t / t[-1]) ** 2
    elif kind == "pop":
        n = int(0.12 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * (600 + 900 * np.exp(-t * 40)) * t) * np.exp(-t * 35) * 0.45
    elif kind == "tick":
        n = int(0.03 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 3200 * t) * np.exp(-t * 300) * 0.35
    elif kind == "ding":
        n = int(0.9 * SR); t = np.arange(n) / SR
        x = (np.sin(2 * np.pi * 1318 * t) + 0.5 * np.sin(2 * np.pi * 1976 * t)) * np.exp(-t * 5) * 0.18
    else:
        raise ValueError(kind)
    return np.stack([x, x], 1).astype(np.float32)


def build_audio(P: Plan, st: dict, music: Path | None, out: Path, extra: list | None = None, music_db: float = -22, seed: int = 0,
                off: float = 0.0, tail: float = 0.0):
    """off — длительность вставки ДО основы (сдвиг голоса и звуков основы), tail — после. extra: [(время в итоговом ролике, вид|массив)]."""
    rnd = np.random.default_rng(seed)
    total = int((off + P.t_end + tail + 0.3) * SR)
    voice = np.zeros((total, 2), np.float32)

    def put(buf, x, t):
        i = int(t * SR)
        j = min(len(buf), i + len(x))
        if j > i:
            buf[i:j] += x[:j - i]

    def piece(a, b, t, fi=0.01, fo=0.04):
        x = _wav(VOC, a, b - a)
        n1, n2 = int(fi * SR), int(fo * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]
        x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put(voice, x, t)

    piece(0.0, 21.08, off + 0.0, fo=0.06)        # «…Например,» целиком (слово 20,22–21,10), без обрыва
    piece(26.0, 31.95, off + P.t_find)
    piece(32.4, 35.55, off + P.t_out)
    fx = np.zeros_like(voice)
    core = [(off + t, k) for t, k in [(11.75, "whoosh"), (14.88, "whoosh"), (20.6, "whoosh"), (P.t_out, "whoosh"), (17.3, "tap"),
                                      (P.t_find + 0.95, "tap"), (P.t_full, "ding")]]
    for t, k in core + list(extra or []):
        x = k if isinstance(k, np.ndarray) else sfx(k, rnd) * (0.8 if k == "whoosh" else 1.0)
        put(fx, x, t)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put(fx, sfx("click", rnd) * 0.7, off + P.t_type + f / FPS)
    mix = voice + fx * 0.6
    if music:
        m = _wav(music)
        reps = int(math.ceil(total / len(m)))
        m = np.tile(m, (reps, 1))[:total]
        # приглушение музыки под голосом
        env = np.abs(voice).max(1)
        k = int(0.25 * SR)
        c = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
        idx = np.arange(len(env))
        lo, hi = np.clip(idx - k // 2, 0, len(env)), np.clip(idx + k // 2, 0, len(env))
        env = ((c[hi] - c[lo]) / np.maximum(1, hi - lo)).astype(np.float32)
        duck = 1 - 0.55 * np.clip(env / 0.05, 0, 1)
        g = 10 ** (music_db / 20)
        fade = np.ones(total, np.float32); nf = int(0.8 * SR); fade[-nf:] = np.linspace(1, 0, nf)
        mix += m * (g * duck * fade)[:, None] / max(1e-6, np.abs(m).max())
    mix = np.clip(mix, -1, 1).astype(np.float32)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(out)], input=mix.tobytes(), check=True)


# ---------- сборка ----------
def render(a: dict, st: dict, out: Path, music: Path | None = None, typing_s: float = 3.2, hooks=None, seed: int = 0) -> Path:
    """hooks: объект с методами (по желанию) pre_frames(P) -> список кадров (uint8 H×W×3, numpy/torch) перед основой,
    overlay(t, frame, P) -> frame, extra_sfx(P) -> [(t, kind)], post_frames(P)."""
    P = Plan(typing_s=len(st["plan"]) / FPS, **(hooks.plan_kw() if hooks and hasattr(hooks, "plan_kw") else {}))
    dev = Device()
    rd_a = Reader(0.0, 21.0 + P.t_find)  # одна распаковка 0→ (фон набора идёт медленнее, хватит)
    rd_b = None
    tmp_a = out.with_suffix(".wav")
    pre_s = hooks.pre_s(P) if hooks and hasattr(hooks, "pre_s") else 0.0
    post_s = hooks.post_s(P) if hooks and hasattr(hooks, "post_s") else 0.0
    P.off = pre_s
    music = getattr(hooks, "music", None) or music
    music_db = getattr(hooks, "music_db", -22)
    build_audio(P, st, music, tmp_a, extra=(hooks.extra_sfx(P) if hooks and hasattr(hooks, "extra_sfx") else None), seed=seed,
                off=pre_s, tail=post_s, music_db=music_db)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(tmp_a), "-c:v", "h264_nvenc", "-preset", os.environ.get("ESYA_PRESET", "p2"), "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                            "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    def put_frames(gen, n_need):
        last, k = None, 0
        for fr in gen:
            if k >= n_need:
                break
            last = np.ascontiguousarray(fr if isinstance(fr, np.ndarray) else fr.clamp(0, 255).byte().cpu().numpy())
            enc.stdin.write(last.tobytes()); k += 1
        while k < n_need and last is not None:
            enc.stdin.write(last.tobytes()); k += 1

    if pre_s > 0:
        put_frames(hooks.pre_frames(P), int(round(pre_s * FPS)))
    n = int(P.t_end * FPS)
    blur_cache = {}
    for f in range(n):
        t = f / FPS
        s = frame_spec(t, P, st)
        if s["bg"] < 32.0:
            src = rd_a.at(s["bg"])
        else:
            rd_b = rd_b or Reader(32.4, 35.6)
            src = rd_b.at(s["bg"])
        fr = src.half()
        if s.get("blur", 0) > 0:
            key = (s["bg"] >= 32.0, round(s["bg"] * SRC_FPS))
            if key not in blur_cache:
                blur_cache.clear()
                blur_cache[key] = blur(src) * 0.62
            b = blur_cache[key]
            fr = fr * (1 - s["blur"]) + b * s["blur"]
        if s.get("phone") is not None:
            fr = dev.paste(fr, s["phone"], s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
        if hooks and hasattr(hooks, "overlay"):
            fr = hooks.overlay(t, fr, P)
        enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())
    if post_s > 0:
        put_frames(hooks.post_frames(P), int(round(post_s * FPS)))
    enc.stdin.close(); enc.wait()
    rd_a.close(); rd_b and rd_b.close()
    tmp_a.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    import json, sys, time
    from es_ya_phone import Phone
    ans = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a = ans[int(sys.argv[2])] if isinstance(ans, list) else ans
    t0 = time.time()
    ph = Phone(); st = ph.states(a); ph.close()
    t1 = time.time()
    music = Path(sys.argv[4]) if len(sys.argv) > 4 and not sys.argv[4].startswith("--") else None
    hooks = None
    if "--concept" in sys.argv:
        import importlib
        mod = importlib.import_module("es_ya_c_" + sys.argv[sys.argv.index("--concept") + 1])
        hooks = mod.Hooks(a)
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        render(a, st, Path(sys.argv[3]), music=music, hooks=hooks)
    print(f"screens {t1 - t0:.1f}s, render {time.time() - t1:.1f}s")
