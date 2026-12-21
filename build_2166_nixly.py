#!/usr/bin/env python3
"""POST-2166 Nixly AI x Reachify: «лицо-хук → реальный проход по nixlyai.com → готовый Roblox-ролик + реакция → AdSense → CTA».

Кадры собираются в numpy (лица/экран/результат распакованы ffmpeg в память один раз) → сырые кадры в NVENC.
Тексты — TikTok Sans Bold, белые с чёрной обводкой, в безопасной зоне 9:16 (x 140–940, y 200–1540).

  python build_2166_nixly.py --test
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / "2166"
D = ROOT / "downloads" / "2166"
FONT = ROOT / "fonts" / "TikTokSans-Bold.ttf"
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["funk_503900.mp3", "funk_527077.mp3", "trap_591318.mp3", "hiphop_525029.mp3", "phonk_633169.mp3", "house_614889.mp3"]
BG = (11, 11, 13)                                   # фон сайта — полоса экрана сливается с холстом

# ---- запись прохода (rec/run1/screen.mp4, 1384×855, время s от начала screen.mp4) ----
RUNS = {
    "run1": dict(screen=WORK / "rec" / "run1" / "screen.mp4", result=D / "results" / "run1.mp4", steps=[
        # (s0, длительность, фокус x, фокус y (css px), ширина кропа, подпись шага, тап (s, x, y) | None)
        (3.45, 1.55, 690, 470, 760, ["go to nixlyai.com"], (4.92, 203, 802)),
        (8.05, 1.55, 480, 560, 760, ["open Content Flow →", "pick Roblox stories"], (8.31, 381, 749)),
        (11.45, 2.10, 700, 700, 700, ["type any story idea"], None),
        (21.15, 1.30, 1000, 700, 760, ["hit Create video"], (22.33, 1235, 741)),
        (119.5, 2.20, 650, 470, 900, ["it writes the whole", "story for you"], None),
        (151.0, 1.20, 520, 430, 900, ["make my video"], None),
    ]),
}
HOOKS = [["I made this Roblox story", "from ONE sentence 🤯"],
         ["this AI makes those", "Roblox story videos 👀"],
         ["faceless Roblox channel", "in 1 minute? 😳"]]
REACT = ["(nixly made the whole thing btw)", "(an AI made all of this)"]
OPP = [["post these on a", "faceless YouTube channel"], ["channels like this can", "earn from AdSense 💸"]]
CTA = ["try it free 👇", "nixlyai.com"]


# ---------------- тексты ----------------
@lru_cache(maxsize=256)
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), px)


def emoji_img(ch: str, px: int) -> Image.Image | None:
    code = "-".join(f"{ord(c):x}" for c in ch if ord(c) != 0xfe0f)
    for d in ("emoji_apple_160", "emoji_apple_64"):
        p = ROOT / "assets" / d / f"{code}.png"
        if p.exists():
            return Image.open(p).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    return None


def is_emoji(c: str) -> bool:
    return ord(c) >= 0x2190 and not ("←" <= c <= "⇿")


TTS_DIR = ROOT / "downloads" / "2166" / "tts"
TEMPO = 1.12
SAY = {   # что произносит голос TikTok для каждой надписи
    "hook0": "I made this Roblox story from one sentence", "hook1": "this AI makes those Roblox story videos",
    "hook2": "faceless Roblox channel in one minute?",
    "st0": "go to nixly ai dot com", "st1": "open Content Flow, pick Roblox stories", "st2": "type any story idea",
    "st3": "hit Create video", "st4": "it writes the whole story for you", "st5": "make my video",
    "react0": "nixly made the whole thing, by the way", "react1": "an AI made all of this",
    "opp0": "post these on a faceless YouTube channel", "opp1": "channels like this can earn from AdSense",
    "cta": "try it free. nixly ai dot com",
}


def tts(key: str) -> tuple[Path, float]:
    """Голос TikTok (en_us_001) → wav с ускорением TEMPO; возвращает путь и длительность, с."""
    import base64, urllib.request
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    wav = TTS_DIR / f"{key}.wav"
    if not wav.exists():
        mp3 = TTS_DIR / f"{key}.mp3"
        if not mp3.exists():
            req = urllib.request.Request("https://ottsy.weilbyte.dev/api/generation", method="POST",
                                         data=json.dumps({"text": SAY[key], "voice": "en_us_001"}).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=60).read())
            mp3.write_bytes(base64.b64decode(d["data"]))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-af",
                        f"silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:"
                        f"start_threshold=-45dB,areverse,atempo={TEMPO},aresample={SR}", "-ac", "2", str(wav)], check=True)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                               capture_output=True, text=True).stdout)
    return wav, dur


def vo_n(key: str, base: int, pad: float = 0.25) -> int:
    return max(base, int(round((tts(key)[1] + pad) * FPS)))


@lru_cache(maxsize=256)
def text_layer(lines: tuple[str, ...], px: int, y0: int, stroke_k: float = 0.11) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """RGBA 1080×1920: строки по центру, белые с чёрной обводкой; эмодзи — картинками Apple."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    while px > 34 and max(font(px).getlength(s) + px * 0.2 * sum(is_emoji(c) for c in s) for s in lines) \
            + 2 * max(3, int(px * stroke_k)) > 770:
        px -= 2
    f = font(px)
    sw = max(3, int(px * stroke_k))
    lh = int(px * 1.22)
    box = [W, y0, 0, y0 + lh * len(lines)]
    for i, s in enumerate(lines):
        parts, cur = [], ""
        for c in s:
            if is_emoji(c):
                if cur:
                    parts.append(("t", cur)); cur = ""
                parts.append(("e", c))
            elif ord(c) != 0xfe0f:
                cur += c
        if cur:
            parts.append(("t", cur))
        ws = [int(f.getlength(t)) if k == "t" else int(px * 1.05) for k, t in parts]
        x = (W - sum(ws)) // 2
        y = y0 + i * lh
        box[0], box[2] = min(box[0], x - sw), max(box[2], x + sum(ws) + sw)
        for (k, t), w_ in zip(parts, ws):
            if k == "t":
                d.text((x, y), t, font=f, fill=(255, 255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
            else:
                e = emoji_img(t, int(px * 0.95))
                if e is not None:
                    im.alpha_composite(e, (x + int(px * 0.05), y + int(px * 0.08)))
            x += w_
    return np.asarray(im), tuple(box)


_PUT: dict = {}


def _put_prep(layer: np.ndarray):
    """Рамка и альфа слоя — один раз на слой (слои из lru_cache, объект тот же)."""
    k = id(layer)
    got = _PUT.get(k)
    if got is not None and got[0] is layer:
        return got[1]
    m = layer[..., 3] > 0
    if not m.any():
        prep = None
    else:
        ys, xs = np.where(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        a = layer[y0:y1, x0:x1, 3:4].astype(np.float32) / 255.0
        prep = (y0, y1, x0, x1, a, 1.0 - a, layer[y0:y1, x0:x1, :3].astype(np.float32) * a)
    if len(_PUT) > 512:
        _PUT.clear()
    _PUT[k] = (layer, prep)
    return prep


def put(fr: np.ndarray, layer: np.ndarray) -> None:
    prep = _put_prep(layer)
    if prep is None:
        return
    y0, y1, x0, x1, _, inv, pre = prep
    fr[y0:y1, x0:x1] = (fr[y0:y1, x0:x1] * inv + pre).astype(np.uint8)


def text(fr, lines, px, y0):
    lay, box = text_layer(tuple(lines), px, y0)
    put(fr, lay)
    return box


# ---------------- исходники ----------------
def _decode_raw(src: Path, t0: float, n: int, vf: str, w: int, h: int) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-i", str(src), "-frames:v", str(n), "-vf", vf + ",format=rgb24",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    a = np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.uint8)
    k = len(a) // (w * h * 3)
    return a[:k * w * h * 3].reshape(k, h, w, 3)


def decode(src: Path, t0: float, n: int, vf: str, w: int, h: int) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-i", str(src), "-frames:v", str(n), "-vf", vf + ",format=rgb24",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-"]      # кадры как есть (без cfr-дубля первого кадра)
    raw = subprocess.run(cmd, capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8)
    k = len(a) // (w * h * 3)
    a = a[:k * w * h * 3].reshape(k, h, w, 3)
    if k < n:                                       # окно вышло за конец исходника — сдвинуть начало назад (повтор кадра = фриз)
        if t0 > 0:
            return decode(src, max(0.0, t0 - (n - k + 2) / FPS), n, vf, w, h)
        a = np.concatenate([a, np.repeat(a[-1:], n - k, 0)])
    return a


def face_frames(k: int, t0: float, n: int, w: int = W, h: int = H, zoom: float = 1.0) -> np.ndarray:
    src = D / "faces" / f"face{k:02d}.mp4"
    cw, ch = int(1080 / zoom) // 2 * 2, int(1920 / zoom) // 2 * 2
    if w / h > cw / ch:                              # полоса шире 9:16 — кроп по высоте
        ch = int(cw * h / w) // 2 * 2
    else:
        cw = int(ch * w / h) // 2 * 2
    vf = f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2*0.6,scale={w}:{h}:flags=lanczos"
    return decode(src, t0, n, vf, w, h)


_SCR: dict = {}


def screen_frames(run: str, s0: float, n: int) -> np.ndarray:
    """Окна записи прохода одинаковы во всех роликах — распаковать один раз на процесс (только чтение)."""
    key = (run, round(s0, 3), n)
    with _RES_LOCK:
        if key not in _SCR:
            a = decode(RUNS[run]["screen"], s0, n, "null", 1384, 855)
            a.setflags(write=False)
            _SCR[key] = a
        return _SCR[key]


_RES: dict = {}
_RES_LOCK = __import__("threading").Lock()
RES_FROM = 21.0                                      # окно результата в памяти: 21 с … конец ролика


def _res_cache(run: str) -> np.ndarray:
    """Готовый ролик Nixly (1080×1920) с 21 с до конца — распаковать один раз на процесс, дальше срезы по кадрам."""
    with _RES_LOCK:
        if run not in _RES:
            src = RUNS[run]["result"]
            n = int(round((RESULT_LEN - RES_FROM) * FPS)) + 2
            a = _decode_raw(src, RES_FROM, n, f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}", W, H)
            a.setflags(write=False)
            _RES[run] = a
        return _RES[run]


def result_frames(run: str, t0: float, n: int, w: int, h: int, y_frac: float = 0.42) -> np.ndarray:
    i0 = int(round(t0 * FPS)) - int(round(RES_FROM * FPS))      # начало — ровно на кадре исходника
    if w == W and i0 >= 0:
        a = _res_cache(run)
        if i0 + n <= len(a):
            if h == H:
                return a[i0:i0 + n]
            y = int((H - h) * y_frac) // 2 * 2
            return a[i0:i0 + n, y:y + h]
    src = RUNS[run]["result"]
    t0 = round(t0 * FPS) / FPS
    vf = (f"scale={w}:-2:flags=lanczos,crop={w}:{h}:0:(ih-{h})*{y_frac}" if h < w * 16 / 9
          else f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}")
    return decode(src, t0, n, vf, w, h)


# ---------------- сегменты ----------------
RESULT_LEN = 33.8                                    # длина ролика Nixly run1, с
BAND_Y, BAND_H = 470, 1000                           # полоса экрана в кадре 9:16


def seg_steps(v: dict, out: list) -> None:
    """Шаги на сайте: кроп вокруг действия, лёгкий наезд, кольцо тапа, подпись шага над полосой."""
    for i, (s0, dur, fx, fy, cw, cap, tap) in enumerate(RUNS[v["run"]]["steps"]):
        n = int(round(dur * FPS))
        if v.get("vo"):
            v["cues"].append((len(out), f"st{i}"))
            n = vo_n(f"st{i}", n)
        src = screen_frames(v["run"], s0, n)
        for j in range(n):
            z = 1.0 + 0.06 * j / max(1, n - 1)
            w_ = cw / z
            h_ = w_ * BAND_H / W
            x0 = min(max(fx - w_ / 2, 0), 1384 - w_)
            y0 = min(max(fy - h_ / 2, 0), 855 - h_)
            M = np.float32([[W / w_, 0, -x0 * W / w_], [0, BAND_H / h_, -y0 * BAND_H / h_]])
            band = cv2.warpAffine(src[j], M, (W, BAND_H), flags=cv2.INTER_CUBIC, borderValue=BG)
            if tap is not None:
                dt = s0 + j / FPS - tap[0]
                if -0.25 <= dt <= 0.45:
                    cx = int((tap[1] - x0) * W / w_)
                    cy = int((tap[2] - y0) * BAND_H / h_)
                    k = (dt + 0.25) / 0.7
                    r = int(34 + 26 * k)
                    ov = band.copy()
                    cv2.circle(ov, (cx, cy), r, (255, 255, 255), -1, cv2.LINE_AA)
                    al = 0.45 * (1 - k) if dt > 0 else 0.45
                    band = cv2.addWeighted(ov, al, band, 1 - al, 0)
                    cv2.circle(band, (cx, cy), r, (255, 255, 255), 5, cv2.LINE_AA)
            fr = np.empty((H, W, 3), np.uint8)
            fr[:] = BG
            fr[BAND_Y:BAND_Y + BAND_H] = band
            text(fr, cap, 66, BAND_Y - 40 - int(66 * 1.22) * len(cap))
            out.append(fr)


def seg_face_hook(v: dict, out: list, n: int) -> None:
    src = face_frames(v["hook_face"], v["hook_t"], n, zoom=v["face_zoom"])
    for j in range(n):
        fr = src[j].copy()
        text(fr, v["hook"], 70, 250)
        out.append(fr)


def seg_react(v: dict, out: list, n: int, t_res: float, caption: list, top_text: list | None = None) -> None:
    """50/50: сверху лицо-реакция, снизу готовый ролик Nixly; подпись — ровно на шве."""
    top = face_frames(v["react_face"], v["react_t"], n, W, H // 2, zoom=1.0)
    bot = result_frames(v["run"], t_res, n, W, H // 2)
    for j in range(n):
        fr = np.concatenate([top[j], bot[j]], 0)
        text(fr, caption, 50, H // 2 - 30)
        if top_text:
            text(fr, top_text, 66, 250)
        out.append(fr)


def seg_result_full(v: dict, out: list, n: int, t_res: float, lines_seq: list) -> None:
    """Готовый ролик на весь кадр; поверх — тексты по очереди (opportunity → CTA)."""
    per = [n // len(lines_seq)] * len(lines_seq)
    if v.get("vo"):
        keys = [("cta" if ln is CTA else f"opp{OPP.index(ln)}") for ln in lines_seq]
        per = [vo_n(k, 30) for k in keys]
        n = sum(per)
        for k, st in zip(keys, np.cumsum([0] + per[:-1])):
            v["cues"].append((len(out) + int(st), k))
    src = result_frames(v["run"], t_res, n, W, H)
    bounds = np.cumsum(per)
    for j in range(n):
        fr = src[j].copy()
        k = min(int(np.searchsorted(bounds, j, side="right")), len(lines_seq) - 1)
        text(fr, lines_seq[k], 72 if lines_seq[k] is not CTA else 84, 300)
        out.append(fr)


def seg_face_cta(v: dict, out: list, n: int) -> None:
    src = face_frames(v["cta_face"], v["cta_t"], n, zoom=v["face_zoom"])
    for j in range(n):
        fr = src[j].copy()
        text(fr, CTA, 84, 300)
        out.append(fr)


# ---------------- ролик ----------------
class Sink:
    """Кадры сразу в NVENC (без накопления в памяти)."""
    def __init__(self, path: Path):
        self.n = 0
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                                   "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *G.NVENC, "-an", str(path)], stdin=subprocess.PIPE)

    def append(self, fr: np.ndarray) -> None:
        self.p.stdin.write(np.ascontiguousarray(fr).tobytes())
        self.n += 1

    def __len__(self) -> int:
        return self.n

    def close(self) -> None:
        self.p.stdin.close()
        if self.p.wait():
            raise RuntimeError("ffmpeg видео")


def render(v: dict, dest: Path) -> dict:
    import time
    t = time.time()
    vid = dest.with_name(dest.stem + ".v.mp4")
    frames, marks = Sink(vid), {}
    v["cues"] = []
    if v["kind"] == "A":            # хук-лицо → шаги → реакция 50/50 → результат: AdSense → CTA
        hk = f"hook{HOOKS.index(v['hook'])}"
        v["cues"].append((0, hk))
        seg_face_hook(v, frames, vo_n(hk, 60) if v.get("vo") else 60)
        seg_steps(v, frames)
        marks["res"] = len(frames)
        v["cues"].append((len(frames), f"react{v['react_cap']}"))
        nr = 105 if v.get("vo") else 150
        rr = v.get("res_react", 22.4)
        seg_react(v, frames, nr, rr, [REACT[v["react_cap"]]])
        if v.get("vo"):                 # продолжение того же кадра генерации; конец — не дальше конца ролика (без заморозки)
            full_n = sum(vo_n(k, 30) for k in ("opp0", "opp1", "cta"))
            rf = min(rr + nr / FPS, RESULT_LEN - full_n / FPS - 0.05)
        else:
            rf = v.get("res_full", 27.9)
        seg_result_full(v, frames, 135, rf, [OPP[0], OPP[1], CTA])
    elif v["kind"] == "B":          # реакция 50/50 сразу (хук сверху) → шаги → лицо + CTA
        marks["res"] = 0
        seg_react(v, frames, 105, v.get("res_react", 22.4), [REACT[v["react_cap"]]], top_text=v["hook"])
        seg_steps(v, frames)
        marks["res2"] = len(frames)
        seg_result_full(v, frames, 90, v.get("res_full", 27.9), [OPP[0], OPP[1]])
        seg_face_cta(v, frames, 60)
    n = len(frames)
    frames.close()
    print(f"  кадры {n} за {time.time() - t:.0f} с", flush=True)
    audio = build_audio(v, n, marks, dest.with_suffix(".wav"))
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vid), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-shortest", *G.CLEAN, str(tmp)], check=True)
    audio.unlink(missing_ok=True)
    vid.unlink(missing_ok=True)
    bad = G.bad_frames(tmp)
    tmp.replace(dest)
    return dict(frames=n, bad=bad, sec=round(time.time() - t))


def build_audio(v: dict, n: int, marks: dict, dest: Path) -> Path:
    """Голос TikTok на каждую надпись — громко (−14 LUFS), музыка noCID отдельно и очень тихо (−34 LUFS, юзер 10.12:
    «музыка оч громко»). Общий loudnorm НЕ ставим: он поднимает музыку в паузах между фразами."""
    dur = n / FPS
    a = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['moff']:.2f}", "-i", str(MUSIC / v["track"])]
    vo = v.get("vo")
    fl = [f"[0:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,aresample={SR},loudnorm=I={-34 if vo else -16}:LRA=7:TP=-6,"
          f"aresample={SR}[m]"]
    cues = v.get("cues", []) if vo else []
    for k, (fr0, key) in enumerate(cues, 1):
        a += ["-i", str(tts(key)[0])]
        ms = int(fr0 / FPS * 1000) + 60
        fl.append(f"[{k}:a]aresample={SR},adelay={ms}|{ms}[v{k}]")
    if cues:
        fl.append(f"{''.join(f'[v{k}]' for k in range(1, len(cues) + 1))}amix=inputs={len(cues)}:normalize=0,"
                  f"apad,atrim=0:{dur:.3f},loudnorm=I=-14:LRA=9:TP=-1.5,aresample={SR}[vb]")
        fl.append(f"[vb][m]amix=inputs=2:normalize=0:duration=first,afade=t=out:st={dur - 0.5:.2f}:d=0.5,"
                  f"alimiter=limit=0.89:level=false")
    else:
        fl.append(f"[m]afade=t=out:st={dur - 0.5:.2f}:d=0.5")
    subprocess.run(a + ["-filter_complex", ";".join(fl), "-t", f"{dur:.3f}", "-ac", "2", "-ar", str(SR), str(dest)],
                   check=True)
    return dest


def qa() -> None:
    """Все тексты — в безопасной зоне."""
    for lines, px, y in ([(h, 70, 250) for h in HOOKS] + [([r], 50, H // 2 - 30) for r in REACT] +
                         [(o, 72, 300) for o in OPP] + [(CTA, 84, 300)] +
                         [(st[5], 66, BAND_Y - 40 - int(66 * 1.22) * len(st[5])) for st in RUNS["run1"]["steps"]]):
        _, box = text_layer(tuple(lines), px, y)
        if bad := check_box(W, H, box):
            raise SystemExit(f"вне безопасной зоны: {lines} {box} {bad}")


def test() -> int:
    qa()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2166)
    tests = [
        dict(kind="A", hook=HOOKS[0], hook_face=21, hook_t=0.0, react_face=32, react_t=1.5, react_cap=0),
        dict(kind="B", hook=HOOKS[1], hook_face=31, hook_t=0.0, react_face=31, react_t=1.0, react_cap=1, cta_face=23, cta_t=0.5),
        dict(kind="A", hook=HOOKS[2], hook_face=26, hook_t=0.5, react_face=30, react_t=2.0, react_cap=0),
    ]
    from concurrent.futures import ThreadPoolExecutor
    for v in tests:
        v.update(run="run1", face_zoom=1.0, track=rng.choice(TRACKS), moff=rng.uniform(5, 40))

    def one(iv):
        i, v = iv
        dest = out / f"2166_t{i}_{v['kind']}.mp4"
        r = render(v, dest)
        print(dest.name, r, flush=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, enumerate(tests, 1)))
    (out / "tests.json").write_text(json.dumps(tests, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


HOOK_FACES = [21, 22, 23, 26, 27, 28, 29, 30, 31, 32, 5, 7, 10, 12, 2]     # удивление/шок (без скепсиса и тёмных)
REACT_FACES = [21, 22, 23, 24, 26, 27, 28, 29, 30, 31, 32, 10, 12]
FOLDERS = [("2166_nixlyai_200_p1", 200), ("2166_nixlyai_100_p2", 100)]  # платформа не известна; NAS по 200


def face_len(k: int) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(D / "faces" / f"face{k:02d}.mp4")], capture_output=True, text=True).stdout)


def plan300() -> list[dict]:
    rng = random.Random(21660)
    fl = {k: face_len(k) for k in set(HOOK_FACES + REACT_FACES)}
    hook_need = max(vo_n(f"hook{i}", 60) for i in range(len(HOOKS))) / FPS + 0.1
    rows, j = [], 0
    for name, n in FOLDERS:
        for i in range(n):
            hf = rng.choice([k for k in HOOK_FACES if fl[k] >= hook_need])
            rf = rng.choice([k for k in REACT_FACES if k != hf and fl[k] >= 3.7])
            rows.append(dict(j=j, kind="A", vo=True, hook=HOOKS[j % len(HOOKS)], hook_face=hf,
                             hook_t=round(rng.uniform(0, max(0.0, fl[hf] - hook_need)), 2), react_face=rf,
                             react_t=round(rng.uniform(0, fl[rf] - 3.7), 2), react_cap=(j // 3) % 2,
                             res_react=round(rng.uniform(22.4, 22.7), 2), run="run1", face_zoom=1.0,
                             track=rng.choice(TRACKS), moff=round(rng.uniform(5, 40), 1),
                             dest=str(ROOT / "output" / name / f"2166_nixlyai_{j + 1:03d}.mp4")))
            j += 1
    return rows


def batch(jobs: int, reverse: bool) -> int:
    import time
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    rows = plan300()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2166_nixly.py")
    t0, made, bad = time.time(), [0], []

    def one(v):
        key, dest = f"{v['j']:03d}", Path(v["dest"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.stem + "_part.mp4")
        try:
            r = render(dict(v), part)
            if r["bad"]:
                raise RuntimeError(f"битые кадры {r['bad'][:6]}")
            part.replace(dest)
        except Exception as e:  # noqa: BLE001
            part.unlink(missing_ok=True)
            cl.drop(key)
            bad.append(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 10 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("POST-2166 Nixly AI: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; ошибок {len(bad)} {bad[:10]}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.batch:
        return batch(a.jobs, a.reverse)
    if a.qa:
        qa()
        print("qa ok")
        return 0
    if a.test:
        return test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
