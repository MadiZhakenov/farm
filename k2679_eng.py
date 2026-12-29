"""POST-2679 «Уник» v2 — общий сборщик кадра для 10 форматов (см. k2679_looks.py).

План ролика P (словарь): tl — лента (куски исходника, стоп-кадры, карточки), bg — фон (PIL RGB), lay — место кадра
(w, h, x0, y0, r), frame — рамка/наклон кадра, vfx — обработка картинки исходника, ov — слои с временем показа,
dyn — рисование на каждом кадре, post — обработка всего холста, audio — музыка/диктор/звуки.
Кадры исходника лежат в обычной памяти, холст собирается в torch (видеокарта), сырые кадры идут в NVENC."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import build_2679_uniq as B
from core import gpu_ffmpeg as G

W, H, FPS, DEV = B.W, B.H, B.FPS, B.DEV
ROOT, WORK, SFX = B.ROOT, B.WORK, B.SFX
TTS = WORK / "tts"
KEY = {v["slug"]: k for k, v in B.META.items()}
F_BEBAS, F_TT, F_EMOJI = B.F_BEBAS, B.F_TT, B.F_EMOJI
F_HAND = ROOT / "fonts" / "hand" / "PatrickHand-Regular.ttf"
F_TYPE = ROOT / "fonts" / "courierprime" / "CourierPrime-Bold.ttf"
F_NEWS = ROOT / "fonts" / "serif" / "Newsreader[opsz,wght].ttf"
F_PLAY = ROOT / "fonts" / "playfair" / "PlayfairDisplay[wght].ttf"
F_PLAY_I = ROOT / "fonts" / "playfair" / "PlayfairDisplay-Italic[wght].ttf"
F_LILITA = ROOT / "fonts" / "lilita" / "LilitaOne-Regular.ttf"
F_INTER_B = ROOT / "fonts" / "inter" / "Inter-Bold.ttf"
F_INTER_M = ROOT / "fonts" / "inter" / "Inter-Medium.ttf"
F_INTER_SB = ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"
F_MONO = ROOT / "fonts" / "jetbrains" / "JetBrainsMono[wght].ttf"
_VF: dict = {}


def vfont(p: Path, px: int, wght: int | None = None) -> ImageFont.FreeTypeFont:
    k = (str(p), px, wght)
    if k not in _VF:
        f = ImageFont.truetype(str(p), px)
        if wght is not None:
            try:
                ax = f.get_variation_axes()
                f.set_variation_by_axes([wght if a.get("name") in (b"Weight", "Weight") or i == len(ax) - 1 else a["default"] for i, a in enumerate(ax)])
            except Exception:                              # noqa: BLE001
                pass
        _VF[k] = f
    return _VF[k]


# ───────────────────────────── графика ─────────────────────────────
def wrap(text: str, f, maxw: int) -> list[str]:
    out, cur = [], ""
    for w_ in text.split():
        t = (cur + " " + w_).strip()
        if cur and f.getlength(t) > maxw:
            out.append(cur)
            cur = w_
        else:
            cur = t
    if cur:
        out.append(cur)
    return out


def ptext(text, fp: Path, px: int, fill=(20, 20, 20), maxw: int = 600, lh: float = 1.18, wght: int | None = None, align: str = "left",
          shadow: float = 0.0, stroke: int = 0, stroke_fill=(0, 0, 0), lines: list[str] | None = None) -> Image.Image:
    """Абзац с переносом по словам (или готовые строки), выравнивание left/center; рисуем в 2× и уменьшаем."""
    SS = 2
    f = vfont(fp, px * SS, wght)
    ls = lines if lines is not None else wrap(text, f, maxw * SS)
    asc, desc = f.getmetrics()
    lhp = int((asc + desc) * lh)
    pad = (stroke + (12 if shadow else 3)) * SS
    ws = [f.getlength(s) for s in ls]
    cw, chh = int(max(ws + [1])) + 2 * pad, lhp * len(ls) + 2 * pad
    im = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(ls):
        x = pad if align == "left" else (cw - ws[i]) / 2
        d.text((x, pad + i * lhp), s, font=f, fill=fill, stroke_width=stroke * SS, stroke_fill=stroke_fill)
    if shadow:
        a = im.split()[3].filter(ImageFilter.GaussianBlur(6 * SS))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * shadow)))
        base = Image.new("RGBA", im.size, (0, 0, 0, 0))
        base.alpha_composite(sh, (0, 3 * SS))
        base.alpha_composite(im)
        im = base
    return im.resize((max(1, cw // SS), max(1, chh // SS)), Image.LANCZOS)


def noise_tex(w: int, h: int, base: tuple, amp: float = 10.0, blur: float = 0.8, seed: int = 1, fibre: float = 0.0) -> Image.Image:
    """Фактура бумаги/картона: шум + (по желанию) волокна вдоль строки."""
    rng = np.random.default_rng(seed)
    n = rng.normal(0, 1, (h, w)).astype(np.float32)
    im = Image.fromarray(np.clip(n * 40 + 128, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
    a = (np.asarray(im, np.float32) - 128) / 40 * amp
    if fibre:
        fb = rng.normal(0, 1, (h, 1)).astype(np.float32).repeat(w, 1)
        fb = np.asarray(Image.fromarray(np.clip(fb * 40 + 128, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)), np.float32)
        a = a + (fb - 128) / 40 * fibre
    out = np.clip(np.array(base, np.float32)[None, None] + a[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB")


def vignette(im: Image.Image, strength: float = 0.5, power: float = 2.2) -> Image.Image:
    w, h = im.size
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2) / math.sqrt(2)
    k = 1 - strength * np.clip(d, 0, 1) ** power
    return Image.fromarray(np.clip(np.asarray(im, np.float32) * k[..., None], 0, 255).astype(np.uint8), "RGB")


def drop_shadow(bg: Image.Image, box: tuple, r: int = 20, blur: int = 26, alpha: float = 0.55, off: tuple = (0, 14), deg: float = 0.0) -> None:
    """Мягкая тень под прямоугольником (с тем же наклоном, что у кадра)."""
    x0, y0, x1, y1 = box
    pad = blur * 3
    m = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0)
    ImageDraw.Draw(m).rounded_rectangle((pad, pad, pad + x1 - x0, pad + y1 - y0), r, fill=int(255 * alpha))
    if deg:
        m = m.rotate(deg, resample=Image.BICUBIC)
    m = m.filter(ImageFilter.GaussianBlur(blur))
    sh = Image.new("RGB", m.size, (0, 0, 0))
    bg.paste(sh, (x0 - pad + off[0], y0 - pad + off[1]), m)


def rot_img(im: Image.Image, deg: float) -> Image.Image:
    return im.rotate(deg, resample=Image.BICUBIC, expand=True) if deg else im


def stamp(text: str, px: int = 84, col: tuple = (190, 30, 30), deg: float = -9, seed: int = 3, sub: str | None = None) -> Image.Image:
    """Штамп: рамка + текст, «непропечатанные» места шумом."""
    SS = 2
    f = vfont(F_BEBAS, px * SS)
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    fs = vfont(F_TYPE, int(px * 0.3) * SS)
    sw = fs.getlength(sub) if sub else 0
    w = int(max(tw, sw)) + px * SS
    h = asc + desc + int(px * 0.35) * SS + (int(px * 0.42) * SS if sub else 0)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4 * SS, 4 * SS, w - 4 * SS, h - 4 * SS), 10 * SS, outline=col + (255,), width=6 * SS)
    d.rounded_rectangle((13 * SS, 13 * SS, w - 13 * SS, h - 13 * SS), 6 * SS, outline=col + (255,), width=2 * SS)
    d.text(((w - tw) / 2, int(px * 0.14) * SS), text, font=f, fill=col + (255,))
    if sub:
        d.text(((w - sw) / 2, asc + desc + int(px * 0.06) * SS), sub, font=fs, fill=col + (255,))
    rng = np.random.default_rng(seed)
    n = Image.fromarray((rng.random((h // 6 + 1, w // 6 + 1)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    a = np.asarray(im.split()[3], np.float32) * np.clip((np.asarray(n, np.float32) - 40) / 90, 0.25, 1.0) * 0.92
    im.putalpha(Image.fromarray(a.astype(np.uint8)))
    im = im.resize((w // SS, h // SS), Image.LANCZOS)
    return rot_img(im, deg)


def icon_circle(d: int, col: tuple, text: str = "", fp: Path | None = None, tcol=(255, 255, 255)) -> Image.Image:
    SS = 3
    im = Image.new("RGBA", (d * SS, d * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, d * SS - 1, d * SS - 1), fill=col + (255,))
    if text:
        f = vfont(fp or F_INTER_B, int(d * 0.46) * SS)
        tw = f.getlength(text)
        asc, desc = f.getmetrics()
        dr.text(((d * SS - tw) / 2, (d * SS - asc - desc) / 2 - d * SS * 0.02), text, font=f, fill=tcol)
    return im.resize((d, d), Image.LANCZOS)


# ───────────────────────────── лента ─────────────────────────────
class TL(B.TL):
    def raw(self, idx: np.ndarray, lay: tuple | None = None, tag: str = "", fx=None, a: float = 0.0):
        n = len(idx)
        self.items.append(dict(kind="src", f0=self.n, n=n, idx=np.asarray(idx), a=a, b=a, sp=1.0, lay=lay, flash=False, main=False, dim=None,
                               tag=tag, fx=fx))
        self.n += n

    def card(self, img: Image.Image, dur: float, tag: str = ""):
        n = int(round(dur * FPS))
        self.items.append(dict(kind="card", f0=self.n, n=n, img=img, tag=tag, idx=np.zeros(n, int)))
        self.n += n

    def t_of(self, tag: str) -> float:
        return next(it["f0"] for it in self.items if it.get("tag") == tag) / FPS


# ───────────────────────────── диктор: дорожка по времени исходника ─────────────────────────────
def _read_wav(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p), "rb") as wf:               # PCM16 — без soundfile (на ноутбуке его нет)
        sr, ch, sw, n = wf.getframerate(), wf.getnchannels(), wf.getsampwidth(), wf.getnframes()
        raw = wf.readframes(n)
    assert sw == 2, (p, sw)
    y = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(1)
    return y, sr


def wav_dur(p: Path) -> float:
    with wave.open(str(p), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def _trim(y: np.ndarray, sr: int) -> np.ndarray:
    e = np.sqrt(np.convolve(y ** 2, np.ones(480) / 480, mode="same"))
    thr = max(1e-4, e.max() * 0.03)
    idx = np.where(e > thr)[0]
    if len(idx) == 0:
        return y
    a, b = max(0, idx[0] - int(0.03 * sr)), min(len(y), idx[-1] + int(0.06 * sr))
    y = y[a:b].copy()
    rms = float(np.sqrt((y ** 2).mean())) or 1e-4
    y *= 0.085 / rms
    fade = int(0.012 * sr)
    y[:fade] *= np.linspace(0, 1, fade)
    y[-fade:] *= np.linspace(1, 0, fade)
    return np.clip(y, -0.98, 0.98)


def _atempo(y: np.ndarray, sr: int, k: float) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", f"atempo={k:.4f}",
                        "-f", "f32le", "-"], input=y.astype(np.float32).tobytes(), capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def narr_track(slug: str, kind: str, times: list[float], total: float, gap: float = 0.14, max_lag: float = 1.1) -> dict:
    """Фразы tts/wav/<slug>.<kind>.NN.wav → одна дорожка tts/track/<slug>.<kind>.wav, фраза i — не раньше times[i].
    Если диктор отстаёт от субтитров больше max_lag — речь чуть ускоряется (до ×1,2). Возвращает {path, seg: [(a, b)], sr}."""
    out = TTS / "track" / f"{slug}.{kind}.wav"
    meta = out.with_suffix(".json")
    wavs = [TTS / "wav" / f"{slug}.{kind}.{i:02d}.wav" for i in range(len(times))]
    miss = [w.name for w in wavs if not w.exists()]
    if miss:
        raise FileNotFoundError(f"нет озвучки: {miss[:4]}")
    stamp_ = max(w.stat().st_mtime for w in wavs)
    if out.exists() and meta.exists() and out.stat().st_mtime >= stamp_:
        m = json.loads(meta.read_text(encoding="utf-8"))
        if m.get("times") == times:
            return dict(path=out, seg=m["seg"], sr=m["sr"], tempo=m["tempo"])
    segs, sr = [], 24000
    for w in wavs:
        y, sr = _read_wav(w)
        segs.append(_trim(y, sr))
    best = None
    for tempo in (1.0, 1.05, 1.1, 1.15, 1.2):
        t, sch, lag = 0.0, [], 0.0
        for i, s in enumerate(segs):
            a = max(times[i], t + (gap if i else 0))
            b = a + len(s) / sr / tempo
            sch.append((a, b))
            lag = max(lag, a - times[i])
            t = b
        best = (tempo, sch, lag)
        if lag <= max_lag and t <= total + 0.4:
            break
    tempo, sch, lag = best
    if tempo > 1.0:
        segs = [_atempo(s, sr, tempo) for s in segs]
    n = int((max(total, sch[-1][1]) + 0.5) * sr)
    y = np.zeros(n, np.float32)
    seg = []
    for (a, _), s in zip(sch, segs):
        i0 = int(a * sr)
        y[i0:i0 + len(s)] += s[:max(0, n - i0)]
        seg.append((round(a, 3), round(a + len(s) / sr, 3)))
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    meta.write_text(json.dumps(dict(times=times, seg=seg, sr=sr, tempo=tempo, lag=round(lag, 2))), encoding="utf-8")
    return dict(path=out, seg=seg, sr=sr, tempo=tempo)


def envelope(path: Path, n: int, offset: float = 0.0) -> np.ndarray:
    """Громкость дорожки по кадрам ролика (0…1) — для «волны голоса»."""
    y, sr = _read_wav(path)
    hop = sr // FPS
    e = np.sqrt(np.add.reduceat(y ** 2, np.arange(0, len(y), hop)) / hop)
    e = e / (np.percentile(e, 98) + 1e-6)
    out = np.zeros(n, np.float32)
    o = int(round(offset * FPS))
    k = min(len(e), n - o)
    if k > 0:
        out[o:o + k] = np.clip(e[:k], 0, 1)
    return out


# ───────────────────────────── сборка ─────────────────────────────
class R:
    """Состояние сборки одного ролика: фон, маски, слои на видеокарте."""

    def __init__(self, S: dict, P: dict):
        self.S, self.P = S, P
        self.bg = torch.from_numpy(np.asarray(P["bg"].convert("RGB"), np.float32)).to(DEV).permute(2, 0, 1)
        self.masks: dict = {}
        self.ovs = [dict(o, t=B.to_t(o["img"])) for o in P.get("ov", [])]
        self.cards: dict = {}
        self.cache: dict = {}
        fr = P.get("frame") or {}
        self.b, self.bcol, self.deg = int(fr.get("b", 0)), fr.get("col", (255, 255, 255)), float(fr.get("deg", 0.0))

    def mask(self, w: int, h: int, r: int) -> torch.Tensor:
        k = (w, h, r)
        if k not in self.masks:
            self.masks[k] = B.rmask(w, h, r)
        return self.masks[k]

    def place(self, cv: torch.Tensor, up: torch.Tensor, L: tuple, main: bool) -> None:
        w, h, x0, y0, r = L
        b, deg = (self.b, self.deg) if main else (0, 0.0)
        m = self.mask(w, h, r)
        if not b and not deg:
            cv[:, :, y0:y0 + h, x0:x0 + w] = cv[:, :, y0:y0 + h, x0:x0 + w] * (1 - m) + up * m
            return
        nb = up.shape[0]
        ph, pw = h + 2 * b, w + 2 * b
        col = torch.tensor(self.bcol, dtype=torch.float32, device=DEV)[None, :, None, None]
        patch = torch.cat([col.expand(nb, 3, ph, pw).clone(), self.mask(pw, ph, r + b if r else 0).expand(nb, 1, ph, pw).clone()], 1)
        patch[:, :3] = patch[:, :3] * patch[:, 3:4]
        patch[:, :3, b:b + h, b:b + w] = patch[:, :3, b:b + h, b:b + w] * (1 - m) + up * m
        px0, py0 = x0 - b, y0 - b
        if deg:
            pad = int(math.ceil((pw + ph) * abs(math.sin(math.radians(deg))) / 2)) + 4
            patch = F.pad(patch, (pad, pad, pad, pad))
            Hp, Wp = patch.shape[2:]
            c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            th = torch.tensor([[c, s * Hp / Wp, 0.0], [-s * Wp / Hp, c, 0.0]], dtype=torch.float32, device=DEV)[None].expand(nb, 2, 3)
            grid = F.affine_grid(th, list(patch.shape), align_corners=False)
            patch = F.grid_sample(patch, grid, mode="bilinear", padding_mode="zeros", align_corners=False)
            px0, py0 = px0 - pad, py0 - pad
        Hp, Wp = patch.shape[2:]
        X0, Y0, X1, Y1 = max(0, px0), max(0, py0), min(W, px0 + Wp), min(H, py0 + Hp)
        sub = patch[:, :, Y0 - py0:Y1 - py0, X0 - px0:X1 - px0]
        cv[:, :, Y0:Y1, X0:X1] = cv[:, :, Y0:Y1, X0:X1] * (1 - sub[:, 3:4]) + sub[:, :3]

    def card(self, it: dict) -> torch.Tensor:
        k = id(it["img"])
        if k not in self.cards:
            self.cards[k] = torch.from_numpy(np.asarray(it["img"].convert("RGB"), np.float32)).to(DEV).permute(2, 0, 1)
        return self.cards[k]

    def src_frames(self, idx: np.ndarray, w: int, h: int) -> torch.Tensor:
        src = torch.from_numpy(self.S["fr"][idx]).to(DEV).permute(0, 3, 1, 2).float()
        return F.interpolate(src, size=(h, w), mode="bicubic", align_corners=False).clamp_(0, 255)

    def batch(self, it: dict, b0: int, nb: int) -> torch.Tensor:
        P = self.P
        if it["kind"] == "card":
            cv = self.card(it)[None].repeat(nb, 1, 1, 1)
        else:
            L = it["lay"] or P["lay"]
            up = self.src_frames(it["idx"][b0:b0 + nb], L[0], L[1])
            fx = it.get("fx") or (P.get("vfx") if not it["lay"] else P.get("vfx_mini"))
            if fx:
                up = fx(up, it["f0"] + b0, self)
            if it["dim"]:
                kk = torch.tensor([1 - (1 - it["dim"]) * min(1.0, (b0 + j + 1) / 8) for j in range(nb)], device=DEV)
                up = up * kk[:, None, None, None]
            cv = self.bg[None].repeat(nb, 1, 1, 1)
            if P.get("under"):
                P["under"](cv, it["f0"] + b0, self)
            self.place(cv, up, L, main=not it["lay"])
        for j in range(nb):
            fo = it["f0"] + b0 + j
            t = fo / FPS
            for o in self.ovs:
                if o["t0"] <= t < o["t1"] and (it["kind"] != "card" or o.get("on_card")):
                    draw_ov(cv[j], o, t)
            for f in P.get("dyn", []):
                f(cv[j], fo, t, self, it)
            if it.get("flash") and b0 + j < 5:
                a = (1 - (b0 + j) / 5) * 0.85
                cv[j] = cv[j] * (1 - a) + 255.0 * a
        if P.get("post"):
            cv = P["post"](cv, it["f0"] + b0, self, it)
        return cv.clamp_(0, 255)


def draw_ov(cvj: torch.Tensor, o: dict, t: float) -> None:
    fd = o.get("fade", 0.14)
    a = min(1.0, (t - o["t0"]) / fd + 0.2, (o["t1"] - t) / fd) if fd > 0 else 1.0
    a *= o.get("alpha", 1.0)
    sl = o.get("slide", 14)
    dy = int(round(sl * max(0.0, 1 - (t - o["t0"]) / 0.16) ** 2))
    tt, x, y = o["t"], o["x"], o["y"] + dy
    if o.get("wipe"):
        k = min(1.0, (t - o["t0"]) / o["wipe"])
        tt = tt[:, :, :max(1, int(tt.shape[2] * k))]
    if o.get("pop"):
        k = (t - o["t0"]) / 0.22
        if k < 1:
            s = 0.55 + 0.6 * k if k < 0.75 else 1.0 + 0.2 * (1 - k)
            hh, ww = tt.shape[1:]
            nh, nw = max(2, int(hh * s)), max(2, int(ww * s))
            tt = F.interpolate(tt[None], size=(nh, nw), mode="bilinear", align_corners=False)[0]
            x, y = x + (ww - nw) // 2, y + (hh - nh) // 2
            a = min(1.0, a + 0.3)
    B.over(cvj, tt, x, y, a)


def audio_graph(P: dict, D: float) -> tuple[list[str], str]:
    """Входы ffmpeg (после видео) и граф звука: музыка (приглушается под диктора) + диктор + звуки → −14 LUFS, 44,1 кГц."""
    A = P["audio"]
    ins: list[str] = []
    fc: list[str] = []
    n_in = 1
    if A.get("music"):
        mus, m0 = B.music_start(A["music"], D)
        ins += ["-stream_loop", "-1", "-ss", f"{m0:.2f}", "-i", str(mus)]
        fc.append(f"[{n_in}:a]atrim=0:{D:.3f},asetpts=N/SR/TB,afade=t=in:d=0.08,afade=t=out:st={D - 0.9:.3f}:d=0.9,"
                  f"volume={A.get('mgain', 0.9)},aformat=sample_rates=44100:channel_layouts=stereo[m0]")
    else:
        ins += ["-f", "lavfi", "-t", f"{D:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
        fc.append(f"[{n_in}:a]anull[m0]")
        m0 = 0.0
    n_in += 1
    voices = []
    for i, (p, t, g) in enumerate(A.get("narr", [])):
        ins += ["-i", str(p)]
        ms = int(max(0, t) * 1000)
        nn = "dynaudnorm=f=150:g=5:p=0.6:m=10," if A.get("nnorm") else ""      # короткие реплики: выровнять громкость, чтобы конец фразы не тонул
        fc.append(f"[{n_in}:a]{nn}aformat=sample_rates=44100:channel_layouts=stereo,adelay={ms}|{ms},volume={g}[v{i}]")
        voices.append(f"[v{i}]")
        n_in += 1
    mix = []
    if voices:
        fc.append(f"{''.join(voices)}amix=inputs={len(voices)}:normalize=0:duration=longest,apad,atrim=0:{D:.3f},asplit[nv][nk]")
        fc.append(f"[m0][nk]sidechaincompress=threshold={A.get('duck', 0.015)}:ratio=9:attack=12:release=420:makeup=1[m]")
        mix = ["[m]", "[nv]"]
    else:
        mix = ["[m0]"]
    for i, (ts, f, g) in enumerate(A.get("sfx", [])):
        ins += ["-i", str(f if Path(f).is_absolute() else SFX / f)]
        ms = int(max(0, ts) * 1000)
        fc.append(f"[{n_in}:a]atrim=0:{A.get('sfx_len', 2.5)},aformat=sample_rates=44100:channel_layouts=stereo,adelay={ms}|{ms},volume={g}[s{i}]")
        mix.append(f"[s{i}]")
        n_in += 1
    fc.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.84:level=false,aresample=44100[a]")
    return ins, ";".join(fc)


def render(S: dict, P: dict, out: Path, tmp: Path, prog=None) -> dict:
    tl = P["tl"]
    D = tl.n / FPS
    rr = R(S, P)
    ins, fc = audio_graph(P, D)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           *ins, "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
           "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p",
           *G.NVENC, "-g", "60", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-t", f"{D:.3f}", *G.CLEAN, str(tmp)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    NB = 12
    try:
        try:
            for it in tl.items:
                for b0 in range(0, it["n"], NB):
                    nb = min(NB, it["n"] - b0)
                    cv = rr.batch(it, b0, nb)
                    enc.stdin.write(cv.round().byte().permute(0, 2, 3, 1).contiguous().cpu().numpy().tobytes())
                    if prog:
                        prog(it["f0"] + b0 + nb, tl.n)
            enc.stdin.close()
        except OSError as e:                              # ffmpeg умер раньше времени — показать его ошибку, а не «Errno 22»
            raise RuntimeError(f"ffmpeg закрыл вход ({e}): " + enc.stderr.read().decode("utf-8", "replace")[-700:]) from e
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait() != 0:
            raise RuntimeError(err[-700:])
    finally:
        if enc.poll() is None:
            enc.kill()
    shutil.move(str(tmp), str(out))
    return dict(n=tl.n, dur=D)


def stills(S: dict, P: dict, times: list[float]) -> list[Image.Image]:
    """Отдельные кадры ролика (для проверки вида без кодирования)."""
    rr = R(S, P)
    out = []
    for t in times:
        fo = min(P["tl"].n - 1, max(0, int(round(t * FPS))))
        it = next(i for i in P["tl"].items if i["f0"] <= fo < i["f0"] + i["n"])
        cv = rr.batch(it, fo - it["f0"], 1)
        out.append(Image.fromarray(cv[0].round().byte().permute(1, 2, 0).cpu().numpy(), "RGB"))
    return out
