#!/usr/bin/env python3
"""POST-2548 Bandle «бандл 600+600+20» — направление [A] «Drums + face hook» из ТЗ Bandle.

Структура ТЗ: you say the hook and put on headphones (2-3 sec) → split screen: you listening on top, Bandle below,
instruments one by one → the answer → "how many instruments did you need? 👇".
  * хук: Alex / Marinna (UGC клиента, Creator 1/2) на весь кадр, говорит строку хука своим голосом (дубли найдены по
    распознанной речи, начало/конец — по громкости голоса), подпись = сказанное, сверху; тянется к наушникам;
  * дальше раздел: сверху лицо слушает в наушниках (окна «слушает/думает», на смене слоя — склейка на другой дубль),
    снизу ряды Bandle; слои по одному (движок 2189: музыка непрерывна, слой k со сдвигом), на шве «layer k/5»,
    со 2-го слоя «btw the game is called Bandle»;
  * ответ: TT/IG — оригинал (припев), YT — звук игры продолжается; карточка «the song was», текст
    «how many instruments did you need? 👇» (ТЗ дословно), лицо — радуется/кивает.
Кадры склеиваются в torch на видеокарте, лица и игра — cuvid -crop -resize → обычная память, NVENC; каждый ролик — bad_frames.

  python build_2548_bandle.py --test
  python build_2548_bandle.py --batch --jobs 3 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2189_bandle as M  # noqa: E402  (раунды/слои, звук игры, GameStream, карточка ответа, torch-склейка)
import build_2125_bandle as B25  # noqa: E402
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import hw  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2548"
W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / ID
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else WORK
PX = ROOT / "downloads" / "2125" / "proxy"
ASR = ROOT / "downloads" / "2126" / "asr"
COUNTS = {"TT": 600, "YT": 600, "IG": 20}
TOPH = 960                                   # лицо сверху 0…960
GW = 780
GH = round((M.GAME_CROP[1] - M.GAME_CROP[0]) * GW / 888 / 2) * 2
GX, GY = (W - GW) // 2, TOPH + 20            # игра 980…1538 (низ — над подписью площадки)
NAVY = (14, 18, 44)
STROKE = 4
CTA = ["how many instruments", "did you need? 👇"]   # ТЗ дословно
BTW = ["btw the game is called Bandle"]
DEC_THREADS = os.environ.get("DEC_THREADS", "1")   # ~10 входов на ролик: потоки распаковки по умолчанию = ядра → лишняя нагрузка
os.environ.setdefault("GF_HWDEC", "1")   # bad_frames: готовый ролик распаковывает видеодекодер, не процессор
NVENC_FAST = [x if x != "p5" else os.environ.get("NV_PRESET", "p2") for x in G.NVENC]   # p5 упирается в NVENC 100 % (замер 22.12)
FACE_CY = 0.42                               # центр лица по высоте кадра (оба автора)

# хуки: (автор, файл-префикс, подпись по строкам = сказанное). Дубли внутри файла ищутся по словам подписи.
HOOK_CLIPS = [
    ("alex", "IMG_7207", ["can you guess", "the song before me?"]),
    ("alex", "IMG_7210", ["let's guess the song", "from one or two instruments,", "you ready?"]),
    ("alex", "IMG_7211", ["guess the song", "from just one instrument"]),
    ("alex", "IMG_7212", ["hey, quick game,", "guess the song,", "one instrument at a time"]),
    ("alex", "IMG_7213", ["i bet you can't guess", "the song from two instruments"]),
    ("alex", "IMG_7214", ["think you know music?", "let's find out"]),
    ("marinna", "ptA_Frame_A_-_1_Marinna", ["can you guess", "the song before me?"]),
    ("marinna", "ptA_Frame_A_-_1_B_Marinna", ["can you guess", "the song before me?"]),
    ("marinna", "ptA_Frame_A_-_2_Marinna", ["guess the song", "from just one instrument"]),
    ("marinna", "ptA_Frame_A_-_2_B_Marinna", ["guess the song", "from just one instrument"]),
    ("marinna", "ptA_Frame_A_-_3_Marinna", ["let's guess the song", "from just one or two instruments.", "ready?"]),
    ("marinna", "ptA_Frame_A_-_3_B_Marinna", ["let's guess the song", "from just one or two instruments.", "ready?"]),
    ("marinna", "ptA_Frame_A_-_4_Marinna", ["okay, quick game,", "guess the song", "one instrument at a time"]),
    ("marinna", "ptA_Frame_A_-_4_B_Marinna", ["okay, quick game,", "guess the song", "one instrument at a time"]),
    ("marinna", "ptA_Frame_A_-_4_C_Marinna", ["okay, quick game.", "guess the song,", "just one instrument at a time"]),
    ("marinna", "ptA_Frame_A_-_5_Marinna", ["i bet you can guess", "this song from two instruments"]),
    ("marinna", "ptA_Frame_A_-_5_B_Marinna", ["i bet you can guess this song", "from just two instruments"]),
    ("marinna", "ptA_Frame_A_-_6_Marinna", ["oh, you think", "you know music?", "let's find out"]),
    ("marinna", "ptA_Frame_A_-_6_B_Marinna", ["think you know music?", "let's find out"]),
]
# слушает в наушниках (окна без разговора) и реакция на ответ
LISTEN = {
    "alex": [("IMG_7215", 1.2, 13.0), ("IMG_7216", 1.0, 14.3), ("IMG_7217", 1.0, 21.0), ("IMG_7219", 1.0, 8.8),
             ("IMG_7220", 3.6, 15.3), ("IMG_7221", 1.0, 14.3)],
    "marinna": [],                           # заполняется: хвосты ptA (вставила наушник и слушает)
}
FIRST = {"alex": [("IMG_7220", 0.9, 4.6)], "marinna": []}   # 1-й слой: вставляет наушники
REACT = {"alex": [("IMG_7218", 1.0, 12.4), ("IMG_7216", 1.0, 14.3)], "marinna": []}


def face_file(who: str, pref: str) -> Path:
    fs = [p for p in (PX / who).glob(f"{pref}*.mp4") if ".part" not in p.name]
    fs = [p for p in fs if p.stem == pref or p.stem.startswith(pref + "_")] or fs
    assert len(fs) == 1, (who, pref, fs)
    return fs[0]


@functools.lru_cache(maxsize=None)
def dur_of(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def _fill_marinna() -> None:
    if LISTEN["marinna"]:
        return
    for p in sorted((PX / "marinna").glob("ptA_*.mp4")):
        d = dur_of(p)
        if "_7" in p.stem:                                   # «Shh! Silence.» → вставляет наушник, слушает с 5 с
            LISTEN["marinna"].append((p.stem, 5.0, d - 0.5))
            FIRST["marinna"].append((p.stem, 2.4, d - 0.5))
        else:
            LISTEN["marinna"].append((p.stem, max(0.0, d - 3.6), d - 0.5))   # конец файла: кадров может не хватить
    REACT["marinna"] = LISTEN["marinna"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9' ]", "", s.lower().replace("’", "'"))


@functools.lru_cache(maxsize=None)
def speech_mask(p: Path) -> tuple[np.ndarray, float]:
    """Голос: огибающая 10 мс → маска «говорит» (порог от громких мест, паузы < 0,15 с закрыты)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.float32)
    hop = 160
    n = len(a) // hop
    e = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    thr = max(np.percentile(e, 95) * 0.12, 1e-3)
    m = e > thr
    k = 15
    mm = m.copy()
    for i in range(n):                                       # закрыть короткие паузы между словами
        if not m[i]:
            lo, hi = max(0, i - k), min(n, i + k + 1)
            mm[i] = m[lo:i].any() and m[i + 1:hi].any()
    return mm, hop / 16000


@functools.lru_cache(maxsize=1)
def hook_takes() -> list[dict]:
    """Все годные дубли хуков: начало/конец по словам распознавания, уточнённые по громкости голоса."""
    out = []
    for who, pref, lines in HOOK_CLIPS:
        p = face_file(who, pref)
        js = ASR / f"{p.stem}.json"
        words = json.loads(js.read_text(encoding="utf-8"))
        cap = _norm(" ".join(lines)).split()
        ws = [_norm(w["w"]).strip() for w in words]
        mask, hop = speech_mask(p)
        d = dur_of(p)
        for i in range(len(ws) - len(cap) + 1):
            if ws[i:i + len(cap)] != cap:
                continue
            a1 = words[i + 1]["a"] if len(cap) > 1 else words[i]["b"]
            t = int(a1 / hop)
            lo = int(max(0.0, words[i]["a"] - 0.05) / hop)
            while t > lo and mask[t - 1]:                     # назад от 2-го слова, пока звучит голос
                t -= 1
            start = max(0.0, t * hop - 0.12)
            j = i + len(cap) - 1
            te = int(words[j]["a"] / hop)
            while te < len(mask) and mask[te]:
                te += 1
            send = te * hop
            cut = min(send + 0.4, d - 0.1)
            F = cut - start
            if 1.4 <= F <= 4.6:
                out.append(dict(who=who, face=p.stem, lines=lines, start=round(start, 3), F=round(F, 3),
                                rest=round(d - cut, 3)))
    return out


# ---------------------------------------------------------------- текст: белый, чёрная обводка, мягкая тень
def txt(lines: list[str], px: int, y_top: int, maxw: int = 740) -> tuple[Image.Image, int]:
    while True:
        f = B25.font(px)
        if max(A._line_width_mixed(ln, f, px, STROKE) for ln in lines) <= maxw or px <= 36:
            break
        px -= 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh = round(px * 1.22)
    y = y_top
    for ln in lines:
        w = A._line_width_mixed(ln, f, px, STROKE)
        A._draw_line_mixed(img, d, int((W - w) / 2), y, ln, f, px, STROKE)
        y += lh
    img = add_shadow(img, blur=6, opacity=0.5, offset=(0, 3), grow=2, pad=0)
    return img, y


def pill(k: int, n: int, y: int) -> Image.Image:
    """«layer k/5» — тёмная таблетка в цветах игры (не белая плашка)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = B25.font(40)
    lab = f"layer {k}/5"
    w = d.textlength(lab, font=f)
    c = M.COLS[min(k - 1, len(M.COLS) - 1)]
    x0, x1 = (W - w) / 2 - 46, (W + w) / 2 + 26
    d.rounded_rectangle((x0, y, x1, y + 62), radius=31, fill=(18, 22, 50, 235), outline=c + (255,), width=4)
    d.ellipse((x0 + 18, y + 22, x0 + 36, y + 40), fill=c + (255,))
    d.text((x0 + 46, y + 9), lab, font=f, fill=(255, 255, 255, 255))
    return img


# ---------------------------------------------------------------- лица: cuvid -crop -resize → обычная память, по кадру
class FaceStream:
    """Куски лиц подряд: (файл, начало, кадров, кроп «t x b x l x r», ширина, высота). Следующий кусок открыт заранее."""

    def __init__(self, parts: list[tuple]):
        self.parts = parts
        self.k, self.left, self.last = -1, 0, None
        self.procs: dict[int, subprocess.Popen] = {}

    def _open(self, k: int) -> None:
        if k >= len(self.parts) or k in self.procs:
            return
        p, ss, n, crop, w, h = self.parts[k]
        cmd = ["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-crop", crop, "-resize", f"{w}x{h}",
               "-ss", f"{ss:.3f}", "-i", str(p), "-fps_mode", "passthrough", "-frames:v", str(n),   # без fps= (дубли кадров)
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.procs[k] = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 6)

    def next(self) -> np.ndarray:
        while self.left == 0 and self.k + 1 < len(self.parts):
            self.k += 1
            self.left = self.parts[self.k][2]
            self.last = None
            self._open(self.k)
            self._open(self.k + 1)
        self.left -= 1
        _, _, _, _, w, h = self.parts[self.k]
        buf = self.procs[self.k].stdout.read(w * h * 3)
        if buf and len(buf) == w * h * 3:
            self.last = np.frombuffer(bytearray(buf), np.uint8).reshape(h, w, 3)
        elif self.last is None:
            raise RuntimeError(f"лицо {self.parts[self.k][0].name}: нет кадров")
        return self.last

    def close(self) -> None:
        for p in self.procs.values():
            try:
                p.kill()
                p.wait(5)
            except Exception:  # noqa: BLE001
                pass


def crop_box(z: float, out_w: int, out_h: int, fx: float, cy: float) -> tuple[int, int, int, int]:
    cw, ch = G._even(out_w / z), G._even(out_h / z)
    cw, ch = min(cw, W), min(ch, H)
    x0 = G._even((W - cw) * fx)
    y0 = G._even(min(max(0.0, cy * H - ch * 0.45), H - ch))
    return x0, y0, cw, ch


def crop_str(z: float, out_w: int, out_h: int, fx: float, cy: float) -> str:
    x0, y0, cw, ch = crop_box(z, out_w, out_h, fx, cy)
    return f"{y0}x{H - y0 - ch}x{x0}x{W - x0 - cw}"


# ---------------------------------------------------------------- план
def pick_win(rng: random.Random, pool: list[tuple], nf: int, avoid: str | None) -> list[tuple]:
    """Кусок лица на nf кадров: одно окно, а если окна короче — склейка из двух дублей (jump cut)."""
    dur = nf / FPS
    ok = [w for w in pool if w[2] - w[1] >= dur + 0.05 and w[0] != avoid] or [w for w in pool if w[2] - w[1] >= dur + 0.05]
    if ok:
        f, a, b = rng.choice(ok)
        return [(f, round(rng.uniform(a, b - dur - 0.02), 3), nf)]
    h = nf // 2
    p1 = pick_win(rng, pool, h, avoid)
    return p1 + pick_win(rng, pool, nf - h, p1[-1][0])


def make_row(plat: str, n: int, take: dict, r: dict) -> dict | None:
    rng = random.Random(f"{ID}-{plat}-{n}")
    tag = plat.lower()
    j = M.make_job(r, tag, "A", rng.randrange(1 << 30), n_layers=rng.choice((3, 3, 4)))
    if not j or len(j["layers"]) < 3:
        return None
    who = take["who"]
    _fill_marinna()
    nh = int(round(take["F"] * FPS))
    nk = [int(round(x * FPS)) for x in j["dk"]]
    na = int(round(j["ans"] * FPS))
    segs, prev = [], take["face"]
    for i, nf in enumerate(nk + [na]):
        dur = nf / FPS
        if i == 0 and who == "marinna" and take["rest"] >= dur + 0.45:
            got = [(take["face"], round(take["start"] + take["F"], 3), nf)]    # тот же дубль: вставляет наушник, слушает
        elif i == 0 and rng.random() < 0.6:
            got = pick_win(rng, FIRST[who], nf, None)
        elif i == len(nk):
            got = pick_win(rng, REACT[who], nf, prev)
        else:
            got = pick_win(rng, LISTEN[who], nf, prev)
        segs += got
        prev = got[-1][0]
    return dict(j, plat=plat, n=n, who=who, hook=take["face"], lines=take["lines"], hs=take["start"], nh=nh,
                nk=nk, na=na, segs=segs, mir=rng.random() < 0.5, zh=round(rng.uniform(1.0, 1.12), 3),
                hfx=round(rng.random(), 3), zt=round(rng.uniform(1.0, 1.18), 3), tfx=round(rng.random(), 3),
                hy=rng.choice((230, 250, 270)))


def plan() -> list[dict]:
    tk = hook_takes()
    rows = []
    for plat in ("TT", "YT", "IG"):
        pl = M.pool(plat.lower())
        rng = random.Random(f"{ID}-{plat}")
        clips = sorted({t["face"] for t in tk})
        rng.shuffle(clips)
        by = {c: [t for t in tk if t["face"] == c] for c in clips}
        for n in range(COUNTS[plat]):
            c = clips[n % len(clips)]
            take = by[c][(n // len(clips)) % len(by[c])]
            for tr in range(len(pl)):
                row = make_row(plat, n, take, pl[(n * 7 + tr) % len(pl)])
                if row:
                    rows.append(row)
                    break
    return rows


# ---------------------------------------------------------------- сборка
def build(v: dict, dest: Path) -> None:
    import queue
    import threading

    import torch
    d = M.dev()
    hook_p = face_file(v["who"], v["hook"])
    F = v["nh"] / FPS
    dk = [x / FPS for x in v["nk"]]
    ans = v["na"] / FPS
    nl = len(dk)
    # --- звук: голос хука → слои игры (непрерывно) → ответ (TT/IG оригинал, YT игра)
    voice = M.read_audio(str(hook_p), v["hs"], F)
    voice = voice * 10 ** ((-14.5 - B25.lufs(voice)) / 20)
    parts, starts = [], []
    for k, Lk in enumerate(v["layers"]):
        ss = Lk["a"] + v["off"][k]
        parts.append(M.read_audio(v["src"], ss, dk[k] + 0.03))
        starts.append(ss)
    if v["tag"] == "yt":
        an = M.read_audio(v["src"], starts[-1] + dk[-1], ans + 0.03)
    else:
        o = M.origs()[v["key"]]
        an = M.read_audio(o["file"], max(0.0, (o.get("hook") or o.get("dur", 30) * 0.3) - 0.25), ans + 0.03)
    game = M.xjoin(parts + [an])
    game = game * 10 ** ((-14.0 - B25.lufs(game)) / 20)
    f2 = int(0.02 * SR)
    voice[-f2:] *= np.linspace(1, 0, f2, dtype=np.float32)[:, None]
    game[:f2] *= np.linspace(0, 1, f2, dtype=np.float32)[:, None]
    T = F + sum(dk) + ans
    n = v["nh"] + sum(v["nk"]) + v["na"]
    au = np.concatenate([voice[:int(round(F * SR))], game])[:int(round(T * SR))]
    au = np.pad(au, ((0, max(0, int(round(T * SR)) - len(au))), (0, 0)))
    fo = int(0.35 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = np.clip(au, -0.98, 0.98)
    wav = LOCAL / "tmp" / f"{dest.stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- тексты
    cap, _ = txt(v["lines"], 66, v["hy"])
    pills = [pill(k + 1, 5, TOPH - 78) for k in range(nl)]
    btw, _ = txt(BTW, 40, TOPH - 140)
    cta, _ = txt(CTA, 56, TOPH - 168)
    card = M.answer_card(v["song"], GY + GH // 2 - 130, True)
    for im in (cap, *pills, btw, cta, card):
        if bad := check_overlay(im):
            raise RuntimeError(f"{dest.name}: текст вне безопасной зоны {bad}")
    cap_t, btw_t, cta_t, card_t = (M.overlay_t(x) for x in (cap, btw, cta, card))
    pill_t = [M.overlay_t(x) for x in pills]
    # --- кадры: хук на весь кадр, дальше лицо сверху (1080×960) + игра снизу
    fparts = [(hook_p, v["hs"], v["nh"], crop_str(v["zh"], W, H, v["hfx"], FACE_CY), W, H)]
    for f, ss, nf in v["segs"]:
        fparts.append((face_file(v["who"], f), ss, nf, crop_str(v["zt"], W, TOPH, v["tfx"], FACE_CY), W, TOPH))
    fs = FaceStream(fparts)
    gs = M.GameStream(v["src"], [(starts[k], v["nk"][k]) for k in range(nl)], GW, GH)
    base = torch.empty((H, W, 3), device=d, dtype=torch.float32)
    base[:] = torch.tensor(NAVY, device=d, dtype=torch.float32)
    yy, xx = torch.meshgrid(torch.arange(GH, device=d), torch.arange(GW, device=d), indexing="ij")
    rad = 30
    cx_ = torch.clamp(torch.minimum(xx - rad, GW - 1 - rad - xx), max=0).float()
    cy_ = torch.clamp(torch.minimum(yy - rad, GH - 1 - rad - yy), max=0).float()
    gmask = (rad + 0.5 - torch.sqrt(cx_ ** 2 + cy_ ** 2)).clamp(0, 1)[..., None]
    del yy, xx, cx_, cy_
    lv_end = np.cumsum(v["nk"]) + v["nh"]
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav),
           "-map", "0:v", "-map", "1:a", *G.NVENC, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-shortest", *G.CLEAN, str(part)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    qw: queue.Queue = queue.Queue(maxsize=6)
    werr: list = []

    def writer():
        try:
            while (b_ := qw.get()) is not None:
                pr.stdin.write(memoryview(b_))
        except Exception as e:  # noqa: BLE001
            werr.append(e)
            while qw.get() is not None:
                pass
    th = threading.Thread(target=writer, daemon=True)
    th.start()

    def stuck():
        werr.append(TimeoutError("сборка > 150 с"))
        gs.close()
        fs.close()
        pr.kill()
    wd = threading.Timer(150, stuck)
    wd.daemon = True
    wd.start()

    def put(fr, ov):
        x0, y0, rgb, a = ov
        r_ = fr[y0:y0 + rgb.shape[0], x0:x0 + rgb.shape[1]]
        r_.mul_(1 - a).add_(rgb * a)
    try:
        fr = torch.empty((H, W, 3), device=d, dtype=torch.float32)
        for i in range(n):
            if i % 30 == 0 and (werr or pr.poll() is not None):
                raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
            face = torch.from_numpy(fs.next()).to(d).float()
            if v["mir"]:
                face = face.flip(1)
            if i < v["nh"]:
                fr.copy_(face)
                put(fr, cap_t)
            else:
                fr.copy_(base)
                fr[:TOPH] = face
                g = torch.from_numpy(gs.next()).to(d).float()
                k = int(np.searchsorted(lv_end, i, side="right"))
                if k >= nl:
                    g.mul_(0.35)
                reg = fr[GY:GY + GH, GX:GX + GW]
                reg.mul_(1 - gmask).add_(g * gmask)
                if k < nl:
                    put(fr, pill_t[k])
                    if k >= 1:
                        put(fr, btw_t)
                else:
                    put(fr, cta_t)
                    put(fr, card_t)
            qw.put(M.yuv420(fr).cpu().numpy())
        qw.put(None)
        th.join()
        if werr:
            raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
        pr.stdin.close()
        if pr.wait() != 0:
            raise RuntimeError(f"{dest.name}: ffmpeg {pr.returncode}")
    except BaseException:
        pr.kill()
        try:
            pr.wait(10)
        except subprocess.TimeoutExpired:
            pass
        qw.put(None)
        th.join(10)
        part.unlink(missing_ok=True)
        raise
    finally:
        wd.cancel()
        gs.close()
        fs.close()
        wav.unlink(missing_ok=True)
        del base, gmask
        hw.empty_cache()
    if bad := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    part.replace(dest)


_LAY: dict[str, tuple[Path, int, int]] = {}


def lay_cached(kind: str, key: str, make) -> tuple[Path, int, int]:
    """Слой текста из кэша (PNG по рамке + смещение); нет — нарисовать, проверить безопасную зону, сохранить."""
    import hashlib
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
        raise RuntimeError(f"текст вне безопасной зоны {bad}: {key[:40]}")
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


def _png(im: Image.Image, tag: str) -> tuple[Path, int, int]:
    """Слой → PNG по рамке текста (смешивается только этот прямоугольник), чётные координаты."""
    x0, y0, x1, y1 = im.getbbox()
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    d = LOCAL / "lay"
    d.mkdir(parents=True, exist_ok=True)
    fp = d / f"{tag}.png"
    im.crop((x0, y0, x1, y1)).save(fp, compress_level=1)
    return fp, x0, y0


@functools.lru_cache(maxsize=1)
def corners_png() -> Path:
    """Рамка-маска игры: тёмные скруглённые углы поверх кадра игры (вместо попиксельной маски)."""
    im = Image.new("RGBA", (GW, GH), NAVY + (255,))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, GW - 1, GH - 1), radius=30, fill=(0, 0, 0, 0))
    d = LOCAL / "lay"
    d.mkdir(parents=True, exist_ok=True)
    fp = d / "corners.png"
    im.save(fp)
    return fp


def build_ff(v: dict, dest: Path) -> None:
    """Тот же ролик одним графом ffmpeg (как 2125/2546): cuvid -crop -resize → обычная память → trim/concat/overlay
    обычными фильтрами → NVENC. Каждый кусок — свой вход с -ss, кадры исходника по порядку (setpts=N), без fps=."""
    hook_p = face_file(v["who"], v["hook"])
    F = v["nh"] / FPS
    dk = [x / FPS for x in v["nk"]]
    ans = v["na"] / FPS
    nl = len(dk)
    # --- звук (как build)
    voice = M.read_audio(str(hook_p), v["hs"], F)
    voice = voice * 10 ** ((-14.5 - B25.lufs(voice)) / 20)
    parts, starts = [], []
    for k, Lk in enumerate(v["layers"]):
        ss = Lk["a"] + v["off"][k]
        parts.append(M.read_audio(v["src"], ss, dk[k] + 0.03))
        starts.append(ss)
    if v["tag"] == "yt":
        an = M.read_audio(v["src"], starts[-1] + dk[-1], ans + 0.03)
    else:
        o = M.origs()[v["key"]]
        an = M.read_audio(o["file"], max(0.0, (o.get("hook") or o.get("dur", 30) * 0.3) - 0.25), ans + 0.03)
    game = M.xjoin(parts + [an])
    game = game * 10 ** ((-14.0 - B25.lufs(game)) / 20)
    f2 = int(0.02 * SR)
    voice[-f2:] *= np.linspace(1, 0, f2, dtype=np.float32)[:, None]
    game[:f2] *= np.linspace(0, 1, f2, dtype=np.float32)[:, None]
    T = F + sum(dk) + ans
    au = np.concatenate([voice[:int(round(F * SR))], game])[:int(round(T * SR))]
    au = np.pad(au, ((0, max(0, int(round(T * SR)) - len(au))), (0, 0)))
    fo = int(0.35 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = np.clip(au, -0.98, 0.98)
    stem = dest.stem
    wav = LOCAL / "tmp" / f"{stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- слои текста: рисуются один раз на партию (кэш PNG), не на каждый ролик
    lays = [lay_cached("cap", "|".join(v["lines"]) + f"|{v['hy']}", lambda: txt(v["lines"], 66, v["hy"])[0])] + \
           [lay_cached("pill", f"{k}", lambda k=k: pill(k + 1, 5, TOPH - 78)) for k in range(nl)] + \
           [lay_cached("btw", "btw", lambda: txt(BTW, 40, TOPH - 140)[0]),
            lay_cached("cta", "cta", lambda: txt(CTA, 56, TOPH - 168)[0]),
            lay_cached("card", v["song"], lambda: M.answer_card(v["song"], GY + GH // 2 - 130, True))]
    # --- входы
    ins, fc = [], []
    hf = ",hflip" if v["mir"] else ""

    ins_idx: list[int] = []
    pre: dict[int, str] = {}
    dec = os.environ.get("FACE_DEC", "cpu")      # cpu: распаковка процессором (нет контекстов CUDA на каждый кусок)

    def add_face(z, out_h, fx, ss, dur, path, gpu=False):
        x0, y0, cw, ch = crop_box(z, W, out_h, fx, FACE_CY)
        if dec == "cuvid" or gpu:
            ins.extend(["-c:v", "h264_cuvid", "-surfaces", "8", "-crop", f"{y0}x{H - y0 - ch}x{x0}x{W - x0 - cw}",
                        "-resize", f"{W}x{out_h}"])
            f = ""
        else:
            f = f"crop={cw}:{ch}:{x0}:{y0},scale={W}:{out_h}:flags=bicubic,"
        ins.extend(["-threads", DEC_THREADS, "-ss", f"{ss:.3f}", "-t", f"{dur + 0.6:.3f}", "-i", str(path)])
        ins_idx.append(len(ins_idx))
        pre[ins_idx[-1]] = f
        return ins_idx[-1]

    def add_game(k):                              # копия записи: ряды 888×636, 30 к/с, опорный кадр 0,5 с (prep_game.py)
        gp = ROOT / "downloads" / "2548" / "game" / f"{Path(v['src'].replace(chr(92), '/')).stem}.mp4"
        ins.extend(["-threads", DEC_THREADS, "-ss", f"{starts[k]:.3f}", "-t", f"{dk[k] + 0.6:.3f}", "-i", str(gp)])
        ins_idx.append(len(ins_idx))
        pre[ins_idx[-1]] = f"scale={GW}:{GH}:flags=bicubic,"
        return ins_idx[-1]
    i_h = add_face(v["zh"], H, v["hfx"], v["hs"], F, hook_p, gpu=os.environ.get("HOOK_DEC", "cuvid") == "cuvid")  # полный кадр — масштаб в распаковщике
    i_f = [add_face(v["zt"], TOPH, v["tfx"], ss, nf / FPS, face_file(v["who"], f)) for f, ss, nf in v["segs"]]
    i_g = [add_game(k) for k in range(nl)]
    n_v = len(ins_idx)
    for fp, *_ in lays:
        ins.extend(["-i", str(fp)])
    ins.extend(["-i", str(corners_png())])
    i_lay = list(range(n_v, n_v + len(lays)))
    i_cor = n_v + len(lays)
    ins.extend(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav)])
    i_au = i_cor + 1

    def seg(i: int, nf: int, flip: str) -> str:
        return (f"[{i}:v]{pre[i]}settb=1/{FPS},setpts=N,setsar=1{flip},tpad=stop_mode=clone:stop_duration=0.3,"
                f"trim=end_frame={nf},setpts=PTS-STARTPTS")
    (cp, cx, cy), *rest = lays
    pls, (btp, bx, by), (ctp, ctx, cty), (cdp, cdx, cdy) = rest[:nl], rest[nl], rest[nl + 1], rest[nl + 2]
    fc.append(f"{seg(i_h, v['nh'], hf)},format=yuv420p[h0];[h0][{i_lay[0]}:v]overlay={cx}:{cy}:format=auto,format=yuv420p[hk]")
    for j, (i, (_, _, nf)) in enumerate(zip(i_f, v["segs"])):
        fc.append(f"{seg(i, nf, hf)},format=yuv420p[f{j}]")
    fc.append("".join(f"[f{j}]" for j in range(len(i_f))) + f"concat=n={len(i_f)}:v=1:a=0,settb=1/{FPS},setpts=N[top]")
    for k, i in enumerate(i_g):
        fc.append(f"{seg(i, v['nk'][k], '')},format=yuv420p[g{k}]")
    tg = sum(v["nk"]) / FPS
    fc.append("".join(f"[g{k}]" for k in range(nl)) + f"concat=n={nl}:v=1:a=0,settb=1/{FPS},setpts=N,"
              f"tpad=stop_mode=clone:stop_duration={ans + 0.2:.3f},trim=end_frame={sum(v['nk']) + v['na']},"
              f"lutyuv=y=val*0.35+10.4:u=128+(val-128)*0.35:v=128+(val-128)*0.35:enable='gte(t,{tg - 0.001:.3f})'[gm]")
    ns = sum(v["nk"]) + v["na"]
    navy = "0x%02X%02X%02X" % NAVY
    # низ 1080×960: игра на тёмном поле + скруглённые углы; верх — лицо; склейка vstack (меньше копий полного кадра)
    fc.append(f"[gm]pad={W}:{H - TOPH}:{GX}:{GY - TOPH}:color={navy}[gp];[gp][{i_cor}:v]overlay={GX}:{GY - TOPH}[gc];"
              f"[top][gc]vstack=2,format=yuv420p[s2]")
    cur, t0 = "s2", 0.0
    for k in range(nl):
        t1 = t0 + dk[k]
        _, px_, py_ = pls[k]
        fc.append(f"[{cur}][{i_lay[1 + k]}:v]overlay={px_}:{py_}:enable='between(t,{t0:.3f},{t1 - 0.001:.3f})'[pk{k}]")
        cur, t0 = f"pk{k}", t1
    fc.append(f"[{cur}][{i_lay[1 + nl]}:v]overlay={bx}:{by}:enable='between(t,{dk[0]:.3f},{tg - 0.001:.3f})'[sb]")
    fc.append(f"[sb][{i_lay[2 + nl]}:v]overlay={ctx}:{cty}:enable='gte(t,{tg:.3f})'[sc]")
    fc.append(f"[sc][{i_lay[3 + nl]}:v]overlay={cdx}:{cdy}:enable='gte(t,{tg:.3f})',format=yuv420p[sp]")
    fc.append(f"[hk][sp]concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N,format=yuv420p[v]")
    n = v["nh"] + ns
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_threads", "1", "-filter_complex_threads", "1",   # 18 → 8 с·ядра на ролик
           *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{i_au}:a",
           "-frames:v", str(n), "-r", str(FPS), *NVENC_FAST, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
           *G.CLEAN, str(part)]
    err = ""
    try:
        for att in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            err = r.stderr[-400:]
            if r.returncode == 0 and B25.nframes(part) == n:
                break
            time.sleep(1 + att)
        else:
            raise RuntimeError(f"{dest.name}: ffmpeg {err}")
    finally:
        wav.unlink(missing_ok=True)
    if bad := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    part.replace(dest)


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_bandle_{pl}_{COUNTS[pl]}" / f"{ID}_bandle_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def test(n: int = 6) -> int:
    from concurrent.futures import ThreadPoolExecutor
    tk = hook_takes()
    print(f"дублей хуков: {len(tk)} (alex {sum(t['who'] == 'alex' for t in tk)}, marinna {sum(t['who'] == 'marinna' for t in tk)})")
    for t in tk:
        print(f"  {t['face'][:28]:28s} {t['start']:6.2f} +{t['F']:.2f}  {' / '.join(t['lines'])}")
    rows = plan()
    print("строк:", {p: sum(r["plat"] == p for r in rows) for p in COUNTS})
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    pick, seen = [], set()
    want = ["TT", "YT", "TT", "YT", "TT", "IG"]
    for pl in want:
        for v in rows:
            key = (v["who"], " ".join(v["lines"]))
            if v["plat"] != pl or key[1] in {s[1] for s in seen} or \
                    sum(p["who"] == v["who"] for p in pick) >= n // 2:
                continue
            seen.add(key)
            pick.append(v)
            break

    def one(v):
        dest = out / f"{ID}_{v['plat'].lower()}{v['n'] + 1:03d}_{v['who']}_{len(v['nk'])}layers.mp4"
        t1 = time.time()
        if dest.exists():
            return f"{dest.name}: уже есть"
        try:
            build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-160:]}"
        return f"{dest.name}: {(v['nh'] + sum(v['nk']) + v['na']) / FPS:.1f} с, {v['song']}, {time.time() - t1:.0f} с сборки"
    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    rr = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_bandle.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for _att in range(3):
            try:
                (build if os.environ.get("B2548_TORCH") else build_ff)(v, dest)   # граф ffmpeg: ~4× быстрее torch-пути
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-200:]
        else:
            try:
                cl.drop(key)
            except OSError:                       # сеть до общей папки моргнула — заявка сама протухнет
                pass
            print("ошибка", key, err, flush=True)
            return
        for _att in range(5):                     # 22.12: «Сетевая папка недоступна» уронила ноутбук
            try:
                cl.done(key)
                break
            except OSError:
                time.sleep(3)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Bandle [A] лицо + слои: сборка", len(list(cl.d.glob("*.done"))), len(rr))

    if reverse:
        rr = [r for pl in ("TT", "YT", "IG") for r in rr[::-1] if r["plat"] == pl]
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
