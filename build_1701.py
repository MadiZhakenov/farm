#!/usr/bin/env python3
"""1701 OneState · «утёкший код» (Format 6) — 300 TikTok + 300 YouTube, ≤ 10 с (docs/NIGHT_QUEUE_2026-11-22.md).

Кадр 9:16: сверху динамичный геймплей OneState (полоса 1080×Ht), снизу — экран ввода промокода, нарисованный нами по
готовым роликам клиента (downloads/night_1122/1701_dropbox): PROMO CODE → печатается STATE9CNL → ACTIVATE →
«CODE ACCEPTED» → «Your Reward» $0 → $10,000 (звук монет и кассы) → держим. Сверху поверх геймплея — одна подпись из
7 текстов ТЗ (дословно, по кругу). Музыка — энергичная (Pixabay без Content ID — и TT, и YT).

Сборка: нижний экран — 24 заготовки (раскладка/тема/темп) рендерятся один раз (PIL → NVENC) вместе со своей дорожкой
звуков; ролик = куски геймплея (cuvid crop/resize в распаковщике → память → trim/concat) + заготовка экрана (vstack) +
подпись (overlay в памяти) + музыка → NVENC. Уникальность: куски одного исходника не повторяются (по времени и окну
кадрирования, IoU), затем проверка всех пар check_uniq_allframes по полосе геймплея и пересборка совпавших.
Очередь — заявки core.farm_node.Claims (ПК + ноутбук).

  python build_1701.py --prep                 # заготовки экрана + звуки (один раз, ПК)
  python build_1701.py --test 6               # → output/_work/1701/test + лист
  python build_1701.py --batch --tt 300 --yt 300 [--jobs 6]
  python build_1701.py --redo list.json       # пересобрать перечисленные (новый план)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402  (на ноутбуке включает перевод команд под Intel)

ID = 1701
W, H, FPS = 1080, 1920, 30
DUR = 9.0
NF = int(DUR * FPS)
WORK = ROOT / "output" / "_work" / "1701"
PREP = WORK / "prep"
CODE = "STATE9CNL"
TEXTS = [
    ["my friend sent me a code", "and went offline 👀"],
    ["POV: the group chat drops a code", "and refuses to elaborate"],
    ["they said “type this in”", "so here we are"],
    ["my friend sent me this at 2am", "with no explanation"],
    ["someone dropped a code in the chat.", "i had to try it"],
    ["“trust me” is all my friend said 😭"],
    ["wait… what am i supposed", "to get from this?"],
]
SRC_DIRS = [ROOT / "downloads" / "onestate3" / "src", ROOT / "downloads" / "korea_onestate2" / "os_src"]
SRC_EXTRA = [ROOT / "downloads" / "1312" / "bg" / "Parkour_1080.mp4"] + sorted((ROOT / "downloads" / "1309" / "footage").glob("OS_VP_*.mp4"))
SKIP_SRC = ("Hero_Trailer", "Feature_1.1_preview", "ATMRaid", "DocumentCheck", "NewPlayerProfile", "Fishing", "HospitalMakeover")
TRIM = {"Map_Update": (4.0, 5.0), "Hero_Trailer": (2.0, 6.0), "Movie_": (0.2, 0.3), "veh_": (0.2, 0.3)}
CAP = {"Mechanics-001": 108.0}
SRC_DRIVE = Path(os.environ.get("B1701_DRIVE", str(ROOT / "downloads" / "night_1122" / "1701_drive")))
MUSIC = [ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / n for n in
         ("phonk_633169.mp3", "trap_512482.mp3", "drill_438398.mp3", "house_538759.mp3", "house_614889.mp3",
          "house_618587.mp3", "funk_503900.mp3", "funk_614901.mp3", "hiphop_525029.mp3", "trailer_576568.mp3")]
CLICK = ROOT / "downloads" / "drops_beats" / "sfx" / "click" / "computer_352734.mp3"
POP = ROOT / "downloads" / "drops_beats" / "sfx" / "pop" / "pop_402323.mp3"
N_VAR = 24
SR = 48000


def font(px: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for f in (("seguibl.ttf" if bold else "segoeui.ttf"), "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            continue
    return ImageFont.load_default()


# ───────────────────────── нижний экран (заготовки) ─────────────────────────
def variant(i: int) -> dict:
    r = random.Random(17010 + i)
    ht = [880, 900, 920][i % 3]
    return dict(
        i=i, ht=ht, hb=H - ht,
        bg=r.choice([(17, 18, 28), (14, 16, 24), (20, 20, 30), (16, 17, 26), (12, 14, 22)]),
        gold=r.choice([(246, 198, 35), (250, 204, 40), (242, 190, 30), (255, 207, 51)]),
        t0=r.uniform(0.35, 0.7), dt=r.uniform(0.17, 0.24), hold=r.uniform(0.25, 0.45), count=r.uniform(1.0, 1.4),
        dy=r.randint(-16, 16), radius=r.choice([20, 24, 28]), field_h=r.choice([156, 164, 172]),
        headset=r.random() < 0.6,
    )


def timeline(v: dict) -> dict:
    ch = [v["t0"] + k * v["dt"] for k in range(len(CODE))]            # время появления k-го символа
    act = ch[-1] + v["dt"] + v["hold"]
    acc = act + 0.15
    end_count = acc + 0.25 + v["count"]
    return dict(ch=ch, act=act, acc=acc, c0=acc + 0.25, c1=end_count)


def _bag(px: int) -> Image.Image:
    import assemble_ugc_reels as A
    e = A._apple_emoji_rgba("💰", px)
    return e if e is not None else Image.new("RGBA", (px, px), (0, 0, 0, 0))


def render_variant(v: dict) -> None:
    out = PREP / f"ui_{v['i']:02d}.mp4"
    if out.exists():
        return
    PREP.mkdir(parents=True, exist_ok=True)
    tl = timeline(v)
    hb, bg, gold = v["hb"], v["bg"], v["gold"]
    oy = 110 + v["dy"]                                                  # верх блока внутри нижней части
    f_lab, f_code, f_btn = font(38), font(84), font(60)
    f_pill, f_rew, f_val, f_cash, f_tap = font(40), font(56), font(210), font(44), font(32)
    base = Image.new("RGB", (W, hb), bg)
    # фаза A: поле, кнопка
    fy0, fy1 = oy + 52, oy + 52 + v["field_h"]
    gap = 175 if v["headset"] else 90
    by0, by1 = fy1 + gap, fy1 + gap + 170

    def phase_a(k: int, cursor: bool, pressed: bool) -> Image.Image:
        im = base.copy()
        d = ImageDraw.Draw(im)
        d.text((50, oy), "PROMO CODE", font=f_lab, fill=(190, 192, 200))
        d.rounded_rectangle((40, fy0, W - 40, fy1), v["radius"], fill=(22, 23, 33), outline=gold, width=4)
        cy = (fy0 + fy1) // 2
        d.ellipse((72, cy - 40, 152, cy + 40), fill=gold)
        d.text((112, cy), "%", font=font(44), fill=(30, 30, 30), anchor="mm")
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

    # фаза B: награда
    py = oy - 30
    bag = _bag(160)
    glow = Image.new("L", (W, hb), 0)
    ImageDraw.Draw(glow).ellipse((W // 2 - 380, py + 260, W // 2 + 380, py + 700), fill=150)
    glow = glow.filter(ImageFilter.GaussianBlur(70))

    def phase_b(val: int, pulse: float) -> Image.Image:
        g = glow.point(lambda p: int(p * (0.65 + 0.35 * pulse)))
        im = Image.composite(Image.new("RGB", (W, hb), (110, 80, 10)), base, g)
        d = ImageDraw.Draw(im)
        pw = 400
        d.rounded_rectangle((W // 2 - pw // 2, py, W // 2 + pw // 2, py + 70), 35, fill=(16, 60, 30), outline=(46, 190, 90), width=4)
        d.ellipse((W // 2 - pw // 2 + 18, py + 17, W // 2 - pw // 2 + 54, py + 53), fill=(46, 190, 90))
        d.line([(W // 2 - pw // 2 + 27, py + 36), (W // 2 - pw // 2 + 34, py + 44), (W // 2 - pw // 2 + 46, py + 27)], fill=(255, 255, 255), width=5)
        d.text((W // 2 + 22, py + 35), "CODE ACCEPTED", font=f_pill, fill=(220, 255, 230), anchor="mm")
        d.text((W // 2, py + 160), "Your Reward:", font=f_rew, fill=(240, 240, 240), anchor="mm")
        im.paste(bag, (W // 2 - bag.width // 2, py + 215), bag)
        s = f"${val:,}"
        d.text((W // 2, py + 500), s, font=f_val, fill=gold, anchor="mm", stroke_width=4, stroke_fill=(120, 80, 0))
        d.text((W // 2, py + 655), "CASH · added to your balance", font=f_cash, fill=(225, 225, 230), anchor="mm")
        d.rounded_rectangle((W // 2 - 320, py + 720, W // 2 + 320, py + 780), 30, outline=(120, 96, 30), width=3)
        d.text((W // 2, py + 750), "Tap to continue", font=f_tap, fill=(200, 200, 205), anchor="mm")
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
            if t < tl["c0"]:
                val = 0
            elif t < tl["c1"]:
                x = (t - tl["c0"]) / (tl["c1"] - tl["c0"])
                val = int(round(10000 * (1 - (1 - x) ** 3) / 10)) * 10
            else:
                val = 10000
            pulse = 0.5 + 0.5 * math.sin((t - tl["acc"]) * 5.0)
            p.stdin.write(np.asarray(phase_b(val, round(pulse, 1))).tobytes())
    p.stdin.close()
    p.wait()
    render_sfx(v, tl)


def _load_audio(path: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def _coin(kind: str) -> np.ndarray:
    n = int(SR * (0.12 if kind == "clink" else 0.9))
    t = np.arange(n) / SR
    if kind == "clink":
        s = sum(a * np.sin(2 * np.pi * f * t) for a, f in ((0.5, 3150), (0.35, 4720), (0.2, 6300)))
        s *= np.exp(-t * 38)
    else:                                                               # «ка-чинг» кассы
        s = sum(a * np.sin(2 * np.pi * f * t) for a, f in ((0.45, 2093), (0.35, 2637), (0.3, 3136), (0.2, 4186)))
        s *= np.exp(-t * 4.5)
        nb = np.random.RandomState(7).randn(n) * np.exp(-t * 30) * 0.35
        s = s + nb
    return np.stack([s, s], 1).astype(np.float32) * 0.6


def render_sfx(v: dict, tl: dict) -> None:
    out = PREP / f"sfx_{v['i']:02d}.wav"
    buf = np.zeros((int(SR * (DUR + 0.5)), 2), np.float32)
    click = _load_audio(CLICK)[: int(SR * 0.09)] * 0.5
    pop = _load_audio(POP)[: int(SR * 0.4)] * 0.7

    def put(snd, t, g=1.0):
        i = int(t * SR)
        j = min(len(buf), i + len(snd))
        buf[i:j] += snd[: j - i] * g

    for c in tl["ch"]:
        put(click, c, 0.9)
    put(click, tl["act"], 1.4)
    put(pop, tl["acc"], 1.0)
    r = random.Random(v["i"])
    t = tl["c0"]
    while t < tl["c1"]:
        put(_coin("clink"), t, r.uniform(0.5, 0.8))
        t += r.uniform(0.07, 0.11)
    put(_coin("kaching"), tl["c1"], 1.0)
    buf = np.clip(buf, -1, 1)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())


def prep() -> None:
    vs = [variant(i) for i in range(N_VAR)]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(render_variant, vs))
    print("заготовки экрана:", len(list(PREP.glob("ui_*.mp4"))))


# ───────────────────────── подпись ─────────────────────────
def caption_png(lines: list[str], top: int, ht: int) -> Path:
    import build_essenherb as E
    from core.text_shadow import add_shadow
    from core.safe_zones import check_box
    key = f"cap_{abs(hash(tuple(lines))) % 10**8}_{top}.png"
    p = PREP / key
    if p.exists():
        return p
    px = 66
    while True:
        lay = E.text_layer(lines, px, 540, 100)
        b = lay.getbbox()
        if b[2] - b[0] <= 780 or px <= 40:
            break
        px -= 2
    lay = add_shadow(lay, blur=4, opacity=0.3, offset=(0, 2), grow=1, pad=0)
    b = lay.getbbox()
    crop = lay.crop(b)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = (W - crop.width) // 2
    canvas.alpha_composite(crop, (x, top))
    box = (x, top, x + crop.width, top + crop.height)
    assert top + crop.height < ht - 40, "подпись вылезла из полосы геймплея"
    if bad := check_box(W, H, box):
        raise SystemExit(f"подпись вне безопасной зоны: {bad}")
    canvas.save(p)
    return p


# ───────────────────────── геймплей: план ─────────────────────────
def sources() -> list[dict]:
    out = []
    files = [f for d in SRC_DIRS for f in sorted(d.glob("*.mp4"))] + [f for f in SRC_EXTRA if f.exists()] \
        + sorted(SRC_DRIVE.glob("*.mp4"))
    cache = WORK / "sources.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    for f in files:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_name",
                            "-select_streams", "v:0", "-of", "json", str(f)], capture_output=True, text=True)
        j = json.loads(r.stdout)
        s = j["streams"][0]
        if s["codec_name"] not in ("h264", "hevc"):
            continue
        n = f.stem
        if any(k in n for k in SKIP_SRC):
            continue
        dur = float(j["format"]["duration"])
        lo, hi = 0.0, dur
        for k, (a, b) in TRIM.items():                      # заставки «MAP UPDATE» и логотип в конце роликов клиента
            if k in n:
                lo, hi = a, dur - b
        for k, cap in CAP.items():                          # недокачанный файл: дальше cap не читается
            if k in n:
                hi = min(hi, cap)
        out.append(dict(path=f.relative_to(ROOT).as_posix(), w=s["width"], h=s["height"], dur=hi - lo, lo=lo))
    WORK.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as ex:
        dl = list(ex.map(lambda s: dup_list(ROOT / s["path"]), out))
    for s, d in zip(out, dl):
        s["dups"] = len(d)
    cache.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def dup_list(src: Path) -> list[float]:
    """Моменты (секунды) повторов кадра посреди движения в исходнике — на РОДНОЙ частоте (у 60 к/с повтор может
    попасть в любую фазу выборки 30 к/с). Порог мягче bad_frames: d < 0.25 при движении рядом. Кэш output/_work/1701/dups/."""
    cf = WORK / "dups" / f"t_{src.stem}_{src.stat().st_size}.json"
    if cf.exists():
        return json.loads(cf.read_text())
    cf.parent.mkdir(parents=True, exist_ok=True)
    codec, sw, sh = G.probe(src)
    fps = float(eval(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=r_frame_rate", "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip()))
    dec = {"h264": ["-c:v", "h264_cuvid", "-resize", "96x54"], "hevc": ["-c:v", "hevc_cuvid", "-resize", "96x54"]}.get(codec, [])
    raw = subprocess.run(["ffmpeg", "-v", "error", *dec, "-i", str(src), "-vf", "scale=96:54,format=gray",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 54, 96).astype(np.int16)
    d = np.abs(np.diff(a, axis=0)).mean((1, 2))
    out = [round((i + 1) / fps, 3) for i in range(1, len(d) - 1) if d[i] < 0.25 and (d[i - 1] > 0.6 or d[i + 1] > 0.6)]
    cf.write_text(json.dumps(out))
    return out


def iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter)


def src_weight(path: str) -> float:
    """ТЗ: верх — динамика (езда, погоня, пролёт над городом, выезд толпой). Кино-кадры клиента и езда — чаще,
    «работы» с интерфейсом телефона (кристаллы, шахта, медики) — реже."""
    n = Path(path).stem.lower()
    if any(k in n for k in ("veh_", "movie_", "map_update", "feature", "atmraid", "preview", "parkour", "cars", "taxi",
                            "drone", "polic", "army")):
        return 2.0
    if any(k in n for k in ("crystal", "mines", "medics", "mechanic")):
        return 0.4
    return 1.0


class Planner:
    def __init__(self, srcs: list[dict], used_path: Path):
        self.srcs = srcs
        self.used_path = used_path
        self.used: dict = json.loads(used_path.read_text(encoding="utf-8")) if used_path.exists() else {}

    def dups(self, src: str) -> list:
        if not hasattr(self, "_dups"):
            self._dups = {}
        if src not in self._dups:
            self._dups[src] = dup_list(ROOT / src)
        return self._dups[src]

    def free(self, src: str, t0: float, t1: float, crop: tuple) -> bool:
        if any(t0 - 0.12 <= d <= t1 + 0.12 for d in self.dups(src)):
            return False
        for u0, u1, c in self.used.get(src, []):
            if t0 < u1 - 0.3 and u0 + 0.3 < t1 and iou(crop, c) > 0.55:
                return False
        return True

    def plan(self, rng: random.Random, ht: int) -> list[dict] | None:
        k = rng.choice([2, 3, 3])
        cuts = sorted(rng.uniform(0.3, 0.7) for _ in range(k - 1)) if k == 2 else sorted([rng.uniform(0.28, 0.38), rng.uniform(0.62, 0.72)])
        bounds = [0.0] + [c * DUR for c in cuts] + [DUR]
        segs, last = [], None
        weights = [s["dur"] * src_weight(s["path"]) for s in self.srcs]
        for i in range(k):
            dur = bounds[i + 1] - bounds[i]
            for _ in range(700):
                s = rng.choices(self.srcs, weights)[0]
                if s["path"] == last or s["dur"] < dur + 0.9:
                    continue
                t0 = s.get("lo", 0.0) + rng.uniform(0.4, s["dur"] - dur - 0.4)
                a = W / ht
                hmax = min(s["h"], s["w"] / a)
                z = rng.uniform(1.0, 1.55)
                ch = hmax / z
                cw = ch * a
                x = rng.uniform(0, s["w"] - cw)
                y = rng.uniform(0, s["h"] - ch)
                crop = (round(x), round(y), round(cw), round(ch))
                if self.free(s["path"], t0, t0 + dur, crop):
                    segs.append(dict(src=s["path"], t0=round(t0, 3), dur=round(dur, 4), crop=crop))
                    last = s["path"]
                    break
            else:
                return None
        return segs

    def take(self, segs: list[dict]) -> None:
        for sg in segs:
            self.used.setdefault(sg["src"], []).append([sg["t0"], sg["t0"] + sg["dur"], sg["crop"]])

    def save(self) -> None:
        self.used_path.write_text(json.dumps(self.used), encoding="utf-8")


def make_job(n: int, tag: str, seed: int, planner: Planner) -> dict | None:
    rng = random.Random(f"{seed}-{tag}-{n}")
    vi = rng.randrange(N_VAR)
    v = variant(vi)
    segs = planner.plan(rng, v["ht"])
    if segs is None:
        return None
    planner.take(segs)
    text = TEXTS[(n - 1 + (0 if tag == "tt" else 3)) % len(TEXTS)]
    return dict(n=n, tag=tag, v=vi, ht=v["ht"], segs=segs, text=text, cap_top=rng.randint(250, 300),
                music=rng.choice(MUSIC).relative_to(ROOT).as_posix(), mss=round(rng.uniform(5, 40), 2), seed=f"{seed}-{tag}-{n}")


# ───────────────────────── сборка ─────────────────────────
def out_dir(tag: str, total: int) -> Path:
    return ROOT / "output" / f"{ID}_onestate_{tag.upper()}_{total}"


def build(job: dict, dest: Path) -> None:
    ht = job["ht"]
    cap = caption_png(job["text"], job["cap_top"], ht)
    args = ["ffmpeg", "-v", "error", "-y"]
    # кадры кусков по накопленным границам (сумма ровно NF); каждый кусок читается на 1 кадр раньше, и первый кадр
    # отбрасывается — после перемотки распаковщик иногда отдаёт первый кадр дважды (повтор на стыке)
    bounds, acc = [0], 0.0
    for sg in job["segs"]:
        acc += sg["dur"]
        bounds.append(round(acc * FPS))
    bounds[-1] = NF
    nfr = [bounds[i + 1] - bounds[i] for i in range(len(job["segs"]))]
    for sg in job["segs"]:
        args += G.gpu_input(ROOT / sg["src"], crop=tuple(sg["crop"]), resize=(W, ht), ss=max(0.0, sg["t0"] - 1 / FPS))
    k = len(job["segs"])
    args += ["-i", str(PREP / f"ui_{job['v']:02d}.mp4"), "-i", str(cap),
             "-ss", str(job["mss"]), "-i", str(ROOT / job["music"]), "-i", str(PREP / f"sfx_{job['v']:02d}.wav")]
    fl = []
    for i, sg in enumerate(job["segs"]):
        fl.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={FPS}:round=near,trim=start_frame=1:end_frame={nfr[i] + 1},"
                  f"setpts=PTS-STARTPTS,format=yuv420p,setsar=1[g{i}]")
    # одинаковые метки времени у обеих половин (номер кадра / 30): иначе vstack подставляет повтор кадра геймплея
    fl.append("".join(f"[g{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,settb=1/{FPS},setpts=N[top]")
    fl.append(f"[{k}:v]trim=end_frame={NF},settb=1/{FPS},setpts=N,format=yuv420p[ui]")
    fl.append("[top][ui]vstack=inputs=2[base]")
    fl.append(f"[base][{k + 1}:v]overlay=0:0:format=auto,trim=duration={DUR},setpts=PTS-STARTPTS,format=yuv420p[v]")
    fl.append(f"[{k + 2}:a]volume=0.55,afade=t=in:d=0.15,afade=t=out:st={DUR - 0.6}:d=0.6[m]")
    fl.append(f"[{k + 3}:a]volume=1.0[s]")
    fl.append(f"[m][s]amix=inputs=2:normalize=0,alimiter=limit=0.95,atrim=duration={DUR}[a]")
    args += ["-filter_complex", ";".join(fl), "-map", "[v]", "-map", "[a]", "-r", str(FPS), "-t", f"{DUR}"]
    args += G.NVENC + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"] + G.CLEAN
    tmp = dest.with_name(dest.stem + ".part.mp4")
    args += [str(tmp)]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)                         # ffmpeg закрыт сторожем / упал — недописанный файл не оставлять
        raise RuntimeError(f"ffmpeg код {r.returncode}: " + r.stderr[-1500:])
    tmp.replace(dest)


def check(path: Path) -> list:
    bad = G.bad_frames(path)
    n = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip() or 0)
    if n != NF:
        bad = list(bad) + [f"кадров {n} вместо {NF}"]
    return bad


def prog(stage: str, done: int, total: int) -> None:
    pf = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
    pf.parent.mkdir(parents=True, exist_ok=True)
    pf.write_text(json.dumps(dict(stage=stage, done=done, total=total), ensure_ascii=False), encoding="utf-8")


def batch(tt: int, yt: int, seed: int, jobs: int, redo: list | None = None) -> int:
    from core.farm_node import Claims
    srcs = sources()
    planner = Planner(srcs, WORK / f"used_{seed}.json")
    plans_p = WORK / f"plans_{seed}.json"
    plans = json.loads(plans_p.read_text(encoding="utf-8")) if plans_p.exists() else {}
    slots = [("tt", n, tt) for n in range(1, tt + 1)] + [("yt", n, yt) for n in range(1, yt + 1)]
    if redo:
        slots = [s for s in slots if f"{s[0]}{s[1]}" in redo]
        # 23:45: занятые куски — заново из планов роликов, которые лежат в папках (куски удалённых/брошенных планов
        # освобождаются — иначе «кончились свободные куски»); пересборка идёт одним процессом на ПК
        planner.used = {}
        for tag, n, total in [("tt", n, tt) for n in range(1, tt + 1)] + [("yt", n, yt) for n in range(1, yt + 1)]:
            key = f"{tag}{n}"
            if key in redo or key not in plans:
                continue
            if (out_dir(tag, total) / f"onestate_{tag}_{n:04d}_{ID}.mp4").exists():
                planner.take(plans[key]["segs"])
    # план — один раз и общий для обеих машин (файл plans_<seed>.json пишет только ПК, ноутбук читает)
    changed = False
    for tag, n, total in slots:
        key = f"{tag}{n}"
        if key in plans and not (redo and key in redo):
            continue
        for att in range(30):
            rs = f"{seed}r{att}" + (f"t{int(time.time())}" if redo and key in redo else "")   # пересборка — каждый раз новый план
            j = make_job(n, tag, rs if att or (redo and key in redo) else seed, planner)
            if j:
                plans[key] = j
                changed = True
                break
        else:
            raise SystemExit(f"план не сложился для {key} — кончились свободные куски")
    if changed:
        planner.save()
        plans_p.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    if os.environ.get("B1701_PLAN_ONLY"):
        print(f"план: {len(plans)} роликов → {plans_p}")
        return 0
    cname = f"{ID}_{tt}_{yt}_{seed}" + (f"_redo{int(time.time())}" if redo else "")
    cl = Claims(WORK / "claims" / cname)
    made = [0]
    t_start = time.time()

    def one(slot):
        tag, n, total = slot
        key = f"{tag}{n}"
        if not cl.take(key):
            return
        d = out_dir(tag, total)
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"onestate_{tag}_{n:04d}_{ID}.mp4"
        try:
            job = plans[key]
            for att in range(6):
                build(job, dest)
                bad = check(dest)
                if not bad:
                    break
                # повтор кадра из исходника (у некоторых записей клиента — пропуски/двойные кадры): другой план
                job = None
                for a2 in range(30):
                    job = make_job(n, tag, f"{seed}alt{att}_{a2}", planner)
                    if job:
                        break
                if job is None:
                    break
            else:
                bad = ["брак после 6 планов"]
            if bad:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"брак {dest.name}: {bad[:5]}")
            if redo:                                        # записать план, по которому ролик реально собран
                plans[key] = job
        except BaseException as e:
            cl.drop(key)
            print(f"ошибка {key}: {e}", flush=True)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max(1e-6, (time.time() - t_start) / 60)
        if made[0] % 10 == 0:
            print(f"{made[0]} готово, {rate:.1f}/мин", flush=True)
        # прогресс на дашборд — после КАЖДОГО ролика (юзер 21.12: «прогресс не самый свежий»)
        prog(f"1701 OneState код: сборка ({rate:.0f}/мин)", len(list(cl.d.glob('*.done'))), len(slots))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, slots))
    if redo:
        planner.save()
        plans_p.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    return made[0]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=300)
    ap.add_argument("--yt", type=int, default=300)
    ap.add_argument("--seed", type=int, default=17010)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--redo", default=None)
    a = ap.parse_args()
    if a.prep:
        prep()
        sources()
        return 0
    if a.test:
        out = WORK / "test"
        out.mkdir(parents=True, exist_ok=True)
        planner = Planner(sources(), WORK / "used_test.json")
        planner.used = {}
        sheet = []
        for n in range(1, a.test + 1):
            j = make_job(n, "tt" if n % 2 else "yt", 999, planner)
            dest = out / f"test_{n}.mp4"
            t = time.time()
            build(j, dest)
            print(dest.name, f"{time.time() - t:.1f} с", "брак:", check(dest)[:5], j["text"][0], flush=True)
            sheet.append(dest)
        for dest in sheet:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dest), "-vf", "fps=1,scale=216:-1,tile=9x1",
                            "-frames:v", "1", str(dest.with_suffix(".jpg"))])
        return 0
    if a.batch or a.redo:
        redo = json.loads(Path(a.redo).read_text(encoding="utf-8")) if a.redo else None
        made = batch(a.tt, a.yt, a.seed, a.jobs, redo)
        print(f"эта машина собрала {made}")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
