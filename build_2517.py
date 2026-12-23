#!/usr/bin/env python3
"""POST-2517 OneState США — нарезки англоязычных стримеров (ТЗ: «тестим нарезки стримеров по ванстейт сша», 500 TT + 500 YT).

ТЗ: англоязычные ролики/стримы после 10.04.2026, никаких упоминаний GTA, канал RDjavi нельзя. Юзер 21.12: не ультра и не
60 к/с — по-своему (1080×1920, 30 к/с); схожесть любых двух роликов 0–1 %.
У американских стримеров (PabloTheCreator, SG LEET …) нет вебки — только игра, голос и чат, поэтому раскладка как в 1816
Vibe City (общее правило юзера 27.11): чёрный кадр, окно игры 1:1 1080×1080 посередине (wy 400–460), сверху — белый
заголовок TikTok Sans Black с мягкой тенью (на чёрном, в безопасной зоне), внизу окна — английские субтитры голоса
(белые с чёрной обводкой, по 2–4 слова, по словам whisper). Звук — исходник стрима, громкость −14 LUFS.

Моменты (output/_work/2517/moments.json) — только взаимодействие (правило Матрёшки/1692): другой игрок / полиция / банда
что-то делает герою на экране, и живая реплика попадает в эту секунду; кусок от начала фразы до законченной ударной фразы.

  python build_2517.py --clips              # заготовки моментов (h264 30 к/с, 1080p, звук) + слова whisper
  python build_2517.py --test 8             # → output/_work/2517/test (+ info.json, QA-лист)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "2517"
W, H, FPS, SR = 1080, 1920, 30, 48000
WS = 1080                                                   # окно игры 1:1
WYS = (400, 420, 440, 460)
ZMAX = 1.30                                                 # зум ≤ 1,35 (правило), берём с запасом
SRC = ROOT / "downloads" / "2517" / "src"
CLIPS = ROOT / "downloads" / "2517" / "clips"
WORK = ROOT / "output" / "_work" / ID
MOMENTS = WORK / "moments.json"
LAYERS = WORK / "layers"
FONT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans12pt-Black.ttf"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"

# где в кадре 1920×1080 игра без чата/рамок/полос (x0, x1, y0, y1) — по исходнику
_SG = (250, 1670, 120, 1080)                                 # SG LEET: iPad 4:3 в рамке 16:9, сверху чат и комментарий
_PABLO = (430, 1920, 0, 1080)                                # PabloTheCreator: чат зрителей слева
CROP = {"_cY7fvoUB0A": _SG, "L-VG9zZ6dLg": _SG, "Kplhc20_E0Y": _SG, "9eGuHtgxFBk": _SG, "LQkBN6GOTm8": _SG,
        "TGl04nkoliA": _PABLO, "5oNyjOGLqKw": _PABLO, "VfSJoDwte8s": _PABLO, "-I-4BIN7U0A": _PABLO,
        "H300sHuAMlk": (0, 1920, 108, 960),                  # ZINO: полосы сверху и снизу
        "APrvLfuterU": (0, 1920, 248, 1080),
        "x4i66qi-bn8": (0, 1920, 240, 1080)}            # Chicken Cheese: вшитые подписи автора сверху                  # Off Saturday: строки чата сверху
CROP_DEFAULT = (0, 1920, 0, 1080)

BAD_WORDS = re.compile(r"\b(gta|grand theft|n[i1]gg\w*|f[a@]gg?\w*|retard\w*)\b", re.I)
MASK = [(re.compile(r"\bgod ?damn", re.I), lambda m: "g*ddamn"),
        (re.compile(r"\bf+u+c+k", re.I), lambda m: m.group(0)[0] + "**" + m.group(0)[-1]),
        (re.compile(r"\bsh[i1]t", re.I), lambda m: m.group(0)[0] + "**" + m.group(0)[-1]),
        (re.compile(r"\bb[i1]tch", re.I), lambda m: m.group(0)[0] + "***" + m.group(0)[-1]),
        (re.compile(r"\bass(hole)?\b", re.I), lambda m: "a**" + m.group(0)[3:])]


def progress(stage: str, done: int, total: int) -> None:
    PROG.parent.mkdir(parents=True, exist_ok=True)
    PROG.write_text(json.dumps({"name": f"{ID} OneState США — {stage}", "stage": stage, "done": done, "total": total,
                                "t": time.time()}, ensure_ascii=False), encoding="utf-8")


def moments() -> list[dict]:
    return json.loads(MOMENTS.read_text(encoding="utf-8"))


def src_file(sid: str) -> Path:
    for d in (SRC, SRC.parent / "src2", SRC.parent / "src3", SRC.parent / "src4"):
        for ext in (".mp4", ".mkv", ".webm"):
            p = d / f"{sid}{ext}"
            if p.exists():
                return p
    raise FileNotFoundError(sid)


# ---------------- заготовки ----------------
def cut_clip(m: dict) -> Path:
    dest = CLIPS / f"{m['id']}.mp4"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{m['a']:.3f}", "-t", f"{m['b'] - m['a']:.3f}", "-hwaccel", "cuda",
                    "-i", str(src_file(m["src"])), "-vf", "fps=30,scale=-2:1080:flags=lanczos", "-c:v", "h264_nvenc",
                    "-preset", "p5", "-rc", "vbr", "-cq", "16", "-g", "15", "-bf", "0", "-c:a", "aac", "-b:a", "192k",
                    "-ar", str(SR), "-ac", "2", "-map_metadata", "-1", str(tmp)], check=True)
    os.replace(tmp, dest)
    return dest


def words_of(clips: list[Path]) -> None:
    """Слова whisper (по словам; клип короткий — память в норме) → <clip>.words.json."""
    todo = [c for c in clips if not c.with_suffix(".words.json").exists()]
    if not todo:
        return
    import torch
    from transformers import pipeline
    torch.cuda.set_per_process_memory_fraction(0.7)
    asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", dtype=torch.float16,
                   device="cuda:0")
    for c in todo:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(c), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).copy()
        r = asr({"raw": a, "sampling_rate": 16000}, return_timestamps="word", chunk_length_s=30, batch_size=1,
                generate_kwargs={"language": "en", "task": "transcribe", "num_beams": 1})   # 23.12: лучи → нехватка видеопамяти
        ws = [dict(w=x["text"].strip(), a=round(x["timestamp"][0] or 0, 2),
                   b=round(x["timestamp"][1] or (x["timestamp"][0] or 0) + 0.3, 2)) for x in r["chunks"] if x["text"].strip()]
        c.with_suffix(".words.json").write_text(json.dumps(ws, ensure_ascii=False), encoding="utf-8")
        print(f"{c.stem}: {r['text'].strip()[:160]}", flush=True)
        torch.cuda.empty_cache()


def make_clips() -> None:
    ms = moments()
    with ThreadPoolExecutor(4) as ex:
        clips = list(ex.map(cut_clip, ms))
    words_of(clips)


# ---------------- текст ----------------
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), px)


def wrap(text: str, f, max_w: int) -> list[str]:
    """Перенос по смыслу: сначала по «|» (ручной перенос), иначе по запятой/точке, иначе ровно пополам по ширине."""
    if "|" in text:
        out = []
        for part in text.split("|"):
            out += wrap(part.strip(), f, max_w)
        return out
    if f.getlength(text) <= max_w or " " not in text:
        return [text]
    m = re.match(r"^(.+?[,.?!:])\s+(.+)$", text)
    if m and f.getlength(m.group(1)) <= max_w:
        return [m.group(1)] + wrap(m.group(2), f, max_w)
    ws = text.split()
    k = min(range(1, len(ws)), key=lambda i: abs(f.getlength(" ".join(ws[:i])) - f.getlength(" ".join(ws[i:]))))
    return wrap(" ".join(ws[:k]), f, max_w) + wrap(" ".join(ws[k:]), f, max_w)


def title_img(text: str, px: int, wy: int) -> tuple[Image.Image, tuple]:
    """Белый TikTok Sans Black без плашки над окном (полоса 200…wy−18), мягкая тень (1816)."""
    top_, bot_ = 214, wy - 18                               # 214: тень заголовка не выходит выше 200
    while True:
        f = font(px)
        lines = wrap(text, f, 790)
        asc, desc = f.getmetrics()
        adv = round(px * 1.12)
        th = adv * (len(lines) - 1) + asc + desc
        if (th <= bot_ - top_ and max(f.getlength(s) for s in lines) <= 790) or px <= 44:
            break
        px -= 2
    y0 = top_ + (bot_ - top_ - th) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for i, s in enumerate(lines):
        ds.text((W / 2, y0 + i * adv + asc + 4), s, font=f, anchor="ms", fill=(0, 0, 0, 190))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        d.text((W / 2, y0 + i * adv + asc), s, font=f, anchor="ms", fill=(255, 255, 255, 255))
    tw = max(f.getlength(s) for s in lines)
    return img, (round(W / 2 - tw / 2), y0, round(W / 2 + tw / 2), y0 + th)


def sub_img(txt: str, px: int, top: int, col=(255, 255, 255)) -> Image.Image:
    """Субтитр: белый (или жёлтый) с ровной чёрной обводкой, по центру, ширина ≤ 760 (x 160–920)."""
    while px > 46 and font(px).getlength(txt) + 2 * round(px * 0.12) > 760:
        px -= 2
    f = font(px)
    st = max(3, round(px * 0.12))
    lines = wrap(txt, f, 760 - 2 * st)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc, _ = f.getmetrics()
    for i, ln in enumerate(lines):
        d.text((W / 2, top + i * round(px * 1.1) + asc), ln, font=f, anchor="ms", fill=col + (255,), stroke_width=st,
               stroke_fill=(0, 0, 0, 255))
    return img


def clean_sub(s: str) -> str:
    for rx, fn in MASK:
        s = rx.sub(fn, s)
    return s


def sub_chunks(words: list[dict], dur: float, n_max: int = 4) -> list[tuple[float, float, str]]:
    """Слова → куски по 2–4 слова (рвём на паузе > 0,35 с и на знаках препинания); показ до начала следующего (≤ +0,6 с)."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        gap = words[i + 1]["a"] - w["b"] if i + 1 < len(words) else 9
        if len(cur) >= n_max or gap > 0.35 or re.search(r"[.,!?]$", w["w"]):
            out.append([cur[0]["a"], cur[-1]["b"], " ".join(x["w"] for x in cur)])
            cur = []
    res = []
    for k, (a, b, t) in enumerate(out):
        nxt = out[k + 1][0] if k + 1 < len(out) else dur
        b2 = min(max(b + 0.15, a + 0.5), nxt, dur, b + 0.6)
        t = clean_sub(t.strip(" ,")).upper() if False else clean_sub(t.strip(" ,"))
        if t:
            res.append((round(max(0, a), 3), round(b2, 3), t))
    return res


# ---------------- план и сборка ----------------
def clip_w(mid: str) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width", "-of", "csv=p=0",
                        str(CLIPS / f"{mid}.mp4")], capture_output=True, text=True)
    return int(r.stdout.strip().split(",")[0])


LAYOUTS = {                                                 # окно игры: ширина×высота, где окно по y, где субтитры
    "sq":   dict(ww=1080, wh=1080, wys=(400, 420, 440, 460), subs="in"),     # квадрат 1:1 (1816)
    "p45":  dict(ww=1080, wh=1350, wys=(360, 380, 400), subs="in"),          # 4:5 — игра крупнее
    "wide": dict(ww=1080, wh=608, wys=(600, 640, 680), subs="below"),        # весь кадр 16:9, мем-формат: текст на чёрном
}


def plan(rng: random.Random, m: dict, layout: str | None = None) -> dict:
    x0, x1, y0, y1 = CROP.get(m.get("crop_key", m["src"])) or m.get("crop") or (0, clip_w(m["id"]), 0, 1080)
    lay = layout or rng.choice(m.get("layouts", ["sq", "p45", "wide"]))
    L_ = LAYOUTS[lay]
    ww, wh = L_["ww"], L_["wh"]
    ar = ww / wh
    hmax, wmax = y1 - y0, x1 - x0
    # кроп с той же пропорцией, что окно; зум = окно / кроп ≤ 1,35 (правило), для wide допускаем уменьшение
    ch_max = min(hmax, int(wmax / ar))
    zmin = wh / ch_max
    zmax = 1.30 if lay != "wide" else max(zmin, min(1.30, zmin * 1.25))
    assert zmin <= 1.35 + 1e-6, ("окно не помещается при зуме ≤ 1,35", m["src"], lay, round(zmin, 3))
    z = rng.uniform(zmin, max(zmin, zmax))
    ch = min(int(wh / z) // 2 * 2, ch_max // 2 * 2)
    cw = int(round(ch * ar)) // 2 * 2
    fx, fy = m.get("fx", 0.5), m.get("fy", 0.5)
    cx = x0 + fx * wmax + rng.uniform(-60, 60)
    cy = y0 + fy * hmax + rng.uniform(-40, 40)
    x = int(min(max(cx - cw / 2, x0), x1 - cw)) // 2 * 2
    y = int(min(max(cy - ch / 2, y0), y1 - ch)) // 2 * 2
    x, y = max(x, x0 + (x0 % 2)), max(y, y0 + (y0 % 2))
    zoom = wh / ch
    assert zoom <= 1.35 + 1e-6, ("зум > 1,35", zoom)
    pz = 1.0
    if m.get("punch") is not None:                          # один сильный наезд на реакции, держим до конца
        pz = round(min(rng.uniform(1.18, 1.32), 1.35 / max(zoom, 1.0)), 3)
        if pz < 1.08:
            pz = 1.0
    wy = rng.choice(L_["wys"])
    return dict(mid=m["id"], lay=lay, sub_from=m.get("sub_from", 0), bleep=m.get("bleep", []), crop=(x, y, cw, ch),
                win=(ww, wh), zoom=round(zoom, 3), punch=m.get("punch"), pz=pz, pfx=rng.uniform(0.42, 0.58),
                pfy=rng.uniform(0.40, 0.55), wy=wy, title=rng.choice(m["titles"]),
                title_px=rng.choice([74, 80, 86]) + (8 if lay == "wide" else 0), sub_px=rng.choice([68, 72, 76] if lay == "wide" else [54, 58, 62]),
                sub_col=rng.choice([(255, 255, 255), (255, 255, 255), (255, 220, 40)]),
                sub_up=rng.random() < 0.35, sub_dy=rng.choice([150, 175, 200]))


_GAIN: dict = {}


def clip_gain(clip: Path) -> str:
    """Громкость куска к −14 LUFS: усиление считается один раз на кусок (loudnorm на каждом ролике — ~5 с процессора)."""
    if clip.name not in _GAIN:
        gp = WORK / "gain.json"
        g = json.loads(gp.read_text(encoding="utf-8")) if gp.exists() else {}
        if clip.name not in g:
            r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", str(clip), "-vn", "-af", "ebur128=framelog=quiet",
                                "-f", "null", "-"], capture_output=True, text=True).stderr
            i_ = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])
            g[clip.name] = round(-14.0 - i_, 2)
            try:
                gp.write_text(json.dumps(g, indent=0), encoding="utf-8")
            except OSError:
                pass
        _GAIN[clip.name] = g[clip.name]
    return f"volume={_GAIN[clip.name]:.2f}dB,alimiter=limit=0.84:level=false,aresample=48000"


def render(pp: dict, dest: Path) -> None:
    clip = CLIPS / f"{pp['mid']}.mp4"
    words = json.loads(clip.with_suffix(".words.json").read_text(encoding="utf-8"))
    while words and re.fullmatch(r"[\d.,]+", words[0]["w"]):    # обрывок номера в начале куска
        words = words[1:]
    words = [w for w in words if w["a"] >= pp.get("sub_from", 0)]
    bleep = pp.get("bleep", [])
    for w in words:                                          # запиканные слова — «****» в субтитрах
        if any(a <= (w["a"] + w["b"]) / 2 <= b for a, b in bleep):   # 23.12: по середине слова (соседи не под звёздочки)
            w["w"] = "****" + ("." if w["w"].endswith(".") else "")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
                               capture_output=True, text=True).stdout)
    wy = pp["wy"]
    ww, wh = pp["win"]
    LAYERS.mkdir(parents=True, exist_ok=True)
    tl, box = title_img(pp["title"], pp["title_px"], wy)
    assert not check_box(W, H, box) and box[3] < wy, ("заголовок вне зоны / на окне", box)
    tp = LAYERS / f"{dest.stem}_t.png"
    tl.crop((0, 0, W, wy)).save(tp)
    subs = sub_chunks(words, dur)
    inputs = [*G.gpu_input(clip, crop=pp["crop"], resize=(ww, wh)), "-i", str(tp)]
    fc = [f"[0:v]fps={FPS},format=yuv420p[g0]"]
    if pp.get("punch") is not None and pp.get("pz", 1) > 1.0:
        pz = pp["pz"]
        cw2, ch2 = int(ww / pz) // 2 * 2, int(wh / pz) // 2 * 2
        px_ = int((ww - cw2) * pp["pfx"]) // 2 * 2
        py_ = int((wh - ch2) * pp["pfy"]) // 2 * 2
        fc.append(f"[g0]split[ga][gb];[gb]crop={cw2}:{ch2}:{px_}:{py_},scale={ww}:{wh}:flags=lanczos[gz];"
                  f"[ga][gz]overlay=0:0:enable='gte(t,{pp['punch']:.3f})'[g1]")
    else:
        fc.append("[g0]null[g1]")
    fc += [f"[g1]pad={W}:{H}:0:{wy}:black[b0]",
           f"[1:v]loop=-1:1:0,setpts=N/{FPS}/TB[t]", "[b0][t]overlay=0:0:shortest=1[v0]"]
    if LAYOUTS[pp["lay"]]["subs"] == "below":
        top = wy + wh + 36                                   # под окном на чёрном
        lim = min(1540, H)
    else:
        top = wy + wh - pp["sub_dy"]
        lim = min(wy + wh - 10, 1540)
    ims = []                                                 # субтитры: одна полоса-поток (concat картинок), один overlay
    for i, (a, b, txt) in enumerate(subs):
        if pp.get("sub_up"):
            txt = txt.upper()
        im = sub_img(txt, pp["sub_px"], top, tuple(pp["sub_col"]))
        bb = im.getbbox()
        if bb is None:
            continue
        if bb[3] > lim:                                      # ушло ниже окна/зоны — поднять
            im = sub_img(txt, pp["sub_px"], top - (bb[3] - lim), tuple(pp["sub_col"]))
            bb = im.getbbox()
        assert not check_box(W, H, bb), ("субтитр вне зоны", txt, bb)
        ims.append((a, b, im, bb))
    k = 0
    if ims:
        y0 = min(bb[1] for *_, bb in ims) // 2 * 2
        y1 = min(H, (max(bb[3] for *_, bb in ims) + 1) // 2 * 2)
        blank = LAYERS / f"{dest.stem}_sb.png"
        Image.new("RGBA", (W, y1 - y0), (0, 0, 0, 0)).save(blank)
        lines, t = ["ffconcat version 1.0"], 0.0
        for i, (a, b, im, bb) in enumerate(ims):
            a, b = max(a, t), min(b, dur)
            if b <= a:
                continue
            if a > t + 1e-3:
                lines += [f"file '{blank.as_posix()}'", f"duration {a - t:.3f}"]
            p_ = LAYERS / f"{dest.stem}_s{i}.png"
            im.crop((0, y0, W, y1)).save(p_)
            lines += [f"file '{p_.as_posix()}'", f"duration {b - a:.3f}"]
            t = b
        lines += [f"file '{blank.as_posix()}'", f"duration {max(dur - t, 0.05) + 1:.3f}", f"file '{blank.as_posix()}'"]
        lst = LAYERS / f"{dest.stem}_subs.txt"
        lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        inputs += ["-f", "concat", "-safe", "0", "-i", str(lst)]
        fc.append("[2:v]format=rgba,setpts=PTS-STARTPTS[sb]")
        fc.append(f"[v0][sb]overlay=0:{y0}:eof_action=pass:repeatlast=0[v1]")
        k = 1
    fc.append(f"[v{k}]null[vout]")
    if bleep:                                                # мат — классический «пи-ип» поверх
        en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in bleep)
        fc.append(f"[0:a]aresample=48000,volume=0:enable='{en}'[a0]")
        fc.append(f"sine=frequency=1000:sample_rate=48000:duration={dur:.3f},volume=0.35,volume=0:enable='not({en})'[bp]")
        fc.append(f"[a0][bp]amix=inputs=2:duration=first:normalize=0,{clip_gain(clip)}[aout]")
    else:
        fc.append(f"[0:a]aresample=48000,{clip_gain(clip)}[aout]")
    tmp = dest.with_suffix(".tmp.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]",
           "-t", f"{dur:.3f}", *G.NVENC, "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), *G.CLEAN, str(tmp)]
    subprocess.run(cmd, check=True)
    os.replace(tmp, dest)
    for p_ in [*LAYERS.glob(f"{dest.stem}_*.png"), *LAYERS.glob(f"{dest.stem}_*.txt")]:
        p_.unlink()


def qa_sheet(files: list[Path], dest: Path) -> None:
    tiles = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", "fps=0.5,scale=216:384", "-frames:v", "6",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 384, 216, 3)
        tiles.append(np.concatenate(list(fr), 1))
    wmax = max(t.shape[1] for t in tiles)
    tiles = [np.pad(t, ((0, 0), (0, wmax - t.shape[1]), (0, 0))) for t in tiles]
    Image.fromarray(np.concatenate(tiles, 0)).save(dest, quality=85)


def test(n: int, seed: int) -> None:
    ms = [m for m in moments() if (CLIPS / f"{m['id']}.words.json").exists()]
    rng = random.Random(seed)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    ms = sorted([m for m in ms if m.get("score", 0) >= 8], key=lambda m: -m.get("score", 0))
    pick = [ms[i % len(ms)] for i in range(n)]
    lays = ["sq", "p45", "wide"]
    jobs = []
    for i, m in enumerate(pick, 1):
        pp = plan(rng, m, m.get("test_layout") or lays[(i - 1) % 3])
        name = f"{i:02d}_{m['id']}_{pp['lay']}_2517.mp4"
        pp["file"] = name
        jobs.append((pp, out / name))
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    files = [d for _, d in jobs]
    for f in files:
        bad = G.bad_frames(f)
        print(f.name, "битых кадров:", len(bad))
    qa_sheet(files, WORK / "qa_test.jpg")
    (out / "plans.json").write_text(json.dumps([p for p, _ in jobs], ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", action="store_true")
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--seed", type=int, default=2517)
    a = ap.parse_args()
    if a.clips:
        make_clips()
    if a.test:
        test(a.test, a.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
