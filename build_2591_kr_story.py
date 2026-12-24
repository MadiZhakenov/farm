#!/usr/bin/env python3
"""POST-2591 OneState KR · «썰» поверх геймплея (ТЗ 23.12, Google Doc «корейские ролики ванстейт»): 200 роликов 9:16, 30–45 с.

ТЗ: озвучку берём из корейских роликов-историй (рассказчик-носитель), геймплей — OneState (можно нарезки стримеров);
история — крючок и к игре не относится, геймплей непрерывный, всё время в движении (езда по городу, погоня, побережье),
без вставок не из игры. Крупные корейские субтитры посередине, тихая музыка, промобаннер, в конце — карточка с кодом.
Рефы: shorts HqSvwzqL9tE (история поверх игры + субтитры), 24mi_CaJa5U (бытовая история, заголовок сверху).

Кадр: геймплей на весь экран 9:16 (кроп 16:9 по высоте, зум 1,0–1,12, скорость 1), сверху — заголовок-крючок в 2 строки
(белая + жёлтая, BlackHanSans, чёрная обводка), посередине — субтитры по словам whisper (правленые вручную), внизу
безопасной зоны — анимированный баннер STATEDQVH; последние 2 с — затемнение + логотип OneState + крупный баннер.
Звук: голос рассказчика (−14,5 LUFS) + тихая музыка Pixabay без Content ID (≈ −31 LUFS) → итог −14.

  python build_2591_kr_story.py fetch            # аудио историй (stories.json → downloads/2591/stories)
  python build_2591_kr_story.py asr              # слова whisper (ko) → output/_work/2591/caps/<id>.json (правим руками)
  python build_2591_kr_story.py test 6           # → output/_work/2591/test
  python build_2591_kr_story.py batch --tt 100 --yt 100 --jobs 4 [--reverse]   (ПК + ноутбук: заявки)
"""
from __future__ import annotations

import argparse
import json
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

ID = 2591
W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / "2591"
STORIES = WORK / "stories.json"                                            # собранные из scripts/*.txt
CAND = WORK / "cand.json"                                                  # кандидаты (поиск по YouTube)
SCRIPTS = WORK / "scripts"
VO_MAX = 43.0                                                              # голос ≤ 43 с (+ 2 с карточка = ТЗ 30–45 с)
CAPS = WORK / "caps"
LAY = WORK / "layers"
SDIR = ROOT / "downloads" / "2591" / "stories"
VO = ROOT / "downloads" / "2591" / "vo"
FB = ROOT / "fonts" / "ko" / "BlackHanSans-Regular.ttf"
FJ = ROOT / "fonts" / "ko" / "Jua-Regular.ttf"
BANNER = ROOT / "output" / "_work" / "1809" / "banner_crop.mov"            # STATEDQVH «쿠폰 코드», 984×252, петля 2,5 с
LOGO = ROOT / "downloads" / "2188" / "promo" / "New Logo" / "Copy of logo_text_horizontal_color_2048.png"
CODE = "STATEDQVH"
END = 2.0                                                                   # карточка с кодом в конце
MUSIC = [ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / n for n in
         ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "warm_acoustic_232912.mp3", "piano_508963.mp3",
          "house_538759.mp3", "hiphop90s_617537.mp3", "funk_527077.mp3")]
YEL = (255, 212, 0)

# геймплей: только непрерывное движение (езда, погоня, паркур, пролёт над городом); (файл, от, до) — без заставок/логотипов
D = ROOT / "downloads"
POOL = [
    (D / "1312/bg/Parkour.mp4", 1.0, 154.0),
    (D / "night_1122/1701_drive/OS_VP_Map_Update_Compton_1920x1080.mp4", 4.5, 45.0),
    (D / "night_1122/1701_drive/OS_VP_Map_Update_Countryside_1920x1080.mp4", 0.5, 41.0),
    (D / "night_1122/1701_drive/OS_VP_Map_Update_Santa_Monica_1920x1080_48s.mp4", 4.5, 43.0),
    (D / "onestate3/src/Taxi_job_1.mp4", 2.5, 25.8),                       # 26–27.5 стоит на месте
    (D / "onestate3/src/Polic_job.mp4", 0.3, 7.5),                         # 7.7–13.1 и 23.7–25.8 — стоп-кадр (24.12)
    (D / "onestate3/src/Polic_job.mp4", 13.4, 23.5),
    (D / "onestate3/src/Polic_job.mp4", 26.0, 37.4),
    (D / "onestate3/src/Cars.mp4", 0.3, 34.0),
    (D / "night_1122/1701_drive/Movie_900_f.mp4", 0.3, 14.0),
    (D / "night_1122/1701_drive/Movie_901_f.mp4", 0.3, 14.2),
    (D / "night_1122/1701_drive/Movie_998.mp4", 0.3, 12.8),
    (D / "night_1122/1701_drive/Mechanics-001.mp4", 0.5, 34.0),           # дальше — ремонт на месте
]                                                                       # veh_* (5 с) убраны 23.12: короткие куски = рваный фон;
                                                                        # Movie_1690_f убран 24.12: внутри 25 к/с → каждый 6-й кадр повтор
# 24.12: исходники 1440p 60 к/с по 70–200 Мбит/с забивали распаковщик видеокарты на 100 % (добор 3,5 ролика/мин) →
# прокси 30 к/с того же размера, ключевой кадр каждую секунду (output/_work/2591/make_proxy.py); время кадров то же
PROXY = D / "2591_proxy"
POOL = [((PROXY / Path(p).name) if (PROXY / Path(p).name).exists() else p, a, b) for p, a, b in POOL]
SEG_MIN = 6.0
# склейки внутри исходников (монтаж map update и т.п.): край куска ближе 0,5 с к склейке = вспышка чужого плана («25 кадр»)
CUTS = json.loads((WORK / "src_cuts.json").read_text(encoding="utf-8")) if (WORK / "src_cuts.json").exists() else {}
EDGE = 0.5


# повторы кадра посреди движения в самих исходниках (запись игры подтормаживала) — build_1701.dup_list, 24.12
DUPS = json.loads((WORK / "src_dups.json").read_text(encoding="utf-8")) if (WORK / "src_dups.json").exists() else {}


def edge_ok(p: Path, t0: float, take: float) -> bool:
    n = Path(p).name
    return not (any(0 <= c - t0 < EDGE or 0 <= t0 + take - c < EDGE for c in CUTS.get(n, []))
                or any(t0 - 0.12 <= d <= t0 + take + 0.12 for d in DUPS.get(n, [])))


def font(p: Path, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(p), px)


def stories() -> list[dict]:
    return json.loads(STORIES.read_text(encoding="utf-8"))


# ───────────────────────── подготовка ─────────────────────────
def fetch() -> None:
    SDIR.mkdir(parents=True, exist_ok=True)

    def one(s):
        out = SDIR / f"{s['id']}.m4a"
        if out.exists():
            return
        subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(out),
                        f"https://www.youtube.com/shorts/{s['id']}"])
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, json.loads(CAND.read_text(encoding="utf-8"))))
    print("аудио:", len(list(SDIR.glob("*.m4a"))))


SEP = ROOT / "downloads" / "2591" / "sep" / "htdemucs"


def voice_src(sid: str) -> Path:
    """Чистый голос (demucs), если есть, иначе исходное аудио."""
    v = SEP / sid / "vocals.wav"
    return v if v.exists() else SDIR / f"{sid}.m4a"


def pieces16(a: np.ndarray, sr: int = 16000, lim: float = 28.5) -> list[tuple[int, int]]:
    """Режем на куски ≤ lim с по самой тихой точке в [lim−9, lim] (whisper надёжен только в окне 30 с: на стыке
    окон конвейер transformers путает время и повторяет слова)."""
    out, s0, n = [], 0, len(a)
    hop = int(0.05 * sr)
    while n - s0 > lim * sr:
        lo, hi = s0 + int((lim - 9) * sr), s0 + int(lim * sr)
        seg = a[lo:hi]
        e = np.sqrt(np.convolve(seg ** 2, np.ones(hop) / hop, "same"))
        cut = lo + int(np.argmin(e))
        out.append((s0, cut))
        s0 = cut
    out.append((s0, n))
    return out


def asr(ids: list[str] | None = None) -> None:
    """whisper-large-v3-turbo (ko) по словам на чистом голосе → caps/<id>.words.json + черновые субтитры caps/<id>.json."""
    import torch
    from transformers import pipeline
    CAPS.mkdir(parents=True, exist_ok=True)
    todo = [s for s in json.loads(CAND.read_text(encoding="utf-8")) if (not ids or s["id"] in ids)
            and not (CAPS / f"{s['id']}.words.json").exists() and (SDIR / f"{s['id']}.m4a").exists()]
    if not todo:
        return
    torch.cuda.set_per_process_memory_fraction(0.7)
    p = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", dtype=torch.float16, device="cuda:0")
    for s in todo:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(voice_src(s["id"])), "-vn", "-ac", "1", "-ar", "16000",
                              "-f", "f32le", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).copy()
        ws, txt = [], []
        for s0, s1 in pieces16(a):
            r = p({"raw": a[s0:s1], "sampling_rate": 16000}, return_timestamps="word",
                  generate_kwargs={"language": "ko", "task": "transcribe", "num_beams": 1})
            off = s0 / 16000
            txt.append(r["text"].strip())
            for x in r["chunks"]:
                if not x["text"].strip():
                    continue
                t0 = x["timestamp"][0] or 0
                t1 = x["timestamp"][1] if x["timestamp"][1] is not None else t0 + 0.3
                ws.append(dict(w=x["text"].strip(), a=round(off + t0, 2), b=round(off + t1, 2)))
        (CAPS / f"{s['id']}.words.json").write_text(json.dumps(ws, ensure_ascii=False), encoding="utf-8")
        (CAPS / f"{s['id']}.json").write_text(json.dumps(group(ws), ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{s['id']} {len(a) / 16000:.1f} с: {' '.join(txt)}", flush=True)
        torch.cuda.empty_cache()


def group(ws: list[dict], maxc: int = 14) -> list[dict]:
    """Черновик: слова → подписи до maxc знаков, разрыв на паузе > 0,35 с и после конца предложения."""
    out, cur = [], []
    for i, w in enumerate(ws):
        cur.append(w)
        n = sum(len(x["w"]) for x in cur)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        end = re.search(r"[.?!…~]$", w["w"]) is not None
        gap = nxt is not None and nxt["a"] - w["b"] > 0.35
        if nxt is None or end or gap or n + len(nxt["w"]) > maxc:
            out.append(dict(a=cur[0]["a"], b=cur[-1]["b"], t=" ".join(x["w"] for x in cur)))
            cur = []
    return out


_KEEP = re.compile(r"[0-9A-Za-z\uac00-\ud7a3]")


def align(lines: list[str], ws: list[dict]) -> list[dict]:
    """Мои выверенные строки (текст правлю руками) → время по словам whisper: посимвольное совпадение (difflib),
    несовпавшие символы — интерполяция между соседями. Строка = [время первого символа, время последнего]."""
    import difflib
    wc, wt = [], []                                         # символы whisper и их время (равномерно внутри слова)
    for w in ws:
        cs = [c for c in w["w"] if _KEEP.match(c)]
        for i, c in enumerate(cs):
            wc.append(c)
            wt.append((w["a"] + (w["b"] - w["a"]) * i / len(cs), w["a"] + (w["b"] - w["a"]) * (i + 1) / len(cs)))
    sc, owner = [], []
    for k, ln in enumerate(lines):
        for c in ln:
            if _KEEP.match(c):
                sc.append(c)
                owner.append(k)
    m = [None] * len(sc)
    for blk in difflib.SequenceMatcher(None, sc, wc, autojunk=False).get_matching_blocks():
        for i in range(blk.size):
            m[blk.a + i] = wt[blk.b + i]
    known = [i for i, x in enumerate(m) if x is not None]
    known_set = set(known)
    assert len(known) > 0.6 * len(sc), f"выравнивание: совпало {len(known)} из {len(sc)}"
    for i in range(len(sc)):                                # интерполяция пропусков
        if m[i] is None:
            lo = max([j for j in known if j < i], default=None)
            hi = min([j for j in known if j > i], default=None)
            if lo is None:
                m[i] = (m[hi][0] - 0.12 * (hi - i), m[hi][0] - 0.12 * (hi - i - 1))
            elif hi is None:
                m[i] = (m[lo][1] + 0.12 * (i - lo - 1), m[lo][1] + 0.12 * (i - lo))
            else:
                f0 = (i - lo) / (hi - lo)
                t = m[lo][1] + (m[hi][0] - m[lo][1]) * f0
                m[i] = (t, t + 0.01)
    out = []
    for k, ln in enumerate(lines):
        idx = [i for i, o in enumerate(owner) if o == k]
        hit = [i for i in idx if i in known_set]
        if len(hit) < max(1, 0.4 * len(idx)):
            print(f"  ⚠ слабое совпадение строки «{ln}»: {len(hit)}/{len(idx)}")
        # совпавшие символы строки — кластеры по времени (разрыв > 1 с = ложное совпадение далеко) → самый большой
        cl, cur = [], [hit[0]] if hit else []
        for i in hit[1:]:
            if m[i][0] - m[cur[-1]][1] > 1.0:
                cl.append(cur)
                cur = [i]
            else:
                cur.append(i)
        if cur:
            cl.append(cur)
        if cl:
            best = max(cl, key=len)
            a = m[best[0]][0] - 0.1 * (best[0] - idx[0])
            b = m[best[-1]][1] + 0.1 * (idx[-1] - best[-1])
        else:
            a, b = m[idx[0]][0], m[idx[-1]][1]
        out.append(dict(t=ln, a=round(a, 3), b=round(b, 3)))
    for i in range(1, len(out)):                            # монотонно
        out[i]["a"] = max(out[i]["a"], out[i - 1]["a"] + 0.2)
        out[i]["b"] = max(out[i]["b"], out[i]["a"] + 0.25)
    return out


_CM: dict = {}


def _cmap(fp: Path) -> set:
    if fp not in _CM:
        from fontTools.ttLib import TTFont
        _CM[fp] = set(TTFont(str(fp)).getBestCmap())
    return _CM[fp]


def parse_script(p: Path) -> dict:
    """scripts/<ключ>.txt: строки «src: id», «hook: строка1 | строка2» (несколько), «tail: 0.35», затем «---» и по строке
    на субтитр (текст выверен руками, разбивка по смыслу)."""
    head, body = p.read_text(encoding="utf-8").split("---", 1)
    d = dict(key=p.stem, hooks=[], tail=0.35)
    for ln in head.splitlines():
        if ":" not in ln or ln.strip().startswith("#"):
            continue
        k, v = ln.split(":", 1)
        k, v = k.strip(), v.strip()
        if k == "hook":
            d["hooks"].append([x.strip() for x in v.split("|")])
        elif k == "src":
            d["src"] = v
        elif k == "tail":
            d["tail"] = float(v)
    d["lines"] = [x.strip() for x in body.splitlines() if x.strip() and not x.strip().startswith("#")]
    return d


def prep() -> None:
    """Сценарии → stories.json: выравнивание, отрезок [a, b] (от первой до последней строки), темп ≤ 1,12 при > 43 с."""
    out = []
    for p in sorted(SCRIPTS.glob("*.txt")):
        d = parse_script(p)
        ws = json.loads((CAPS / f"{d['src']}.words.json").read_text(encoding="utf-8"))
        caps = align(d["lines"], ws)
        prev = [w for w in ws if w["b"] <= caps[0]["a"] + 0.05]           # слово перед первой строкой не должно попасть
        a = max(0.0, caps[0]["a"] - 0.12, (prev[-1]["b"] + 0.04) if prev else 0.0)
        nxt = [w for w in ws if w["a"] >= caps[-1]["b"] - 0.05]           # и начало следующего — тоже
        tail = d["tail"] if not nxt else max(0.06, min(d["tail"], nxt[0]["a"] - caps[-1]["b"] - 0.06))
        b = caps[-1]["b"] + tail
        for c in caps:
            missing = [ch for ch in c["t"] if not ch.isspace() and ord(ch) not in _cmap(FB)]
            assert not missing, f"{d['key']}: нет символов в шрифте {missing} — «{c['t']}»"
        for h in d["hooks"]:
            missing = [ch for ch in "".join(h) if not ch.isspace() and ord(ch) not in _cmap(FB)]
            assert not missing, f"{d['key']}: нет символов в шрифте {missing} — {h}"
        tempo = 1.0
        if b - a > VO_MAX:
            tempo = round((b - a) / VO_MAX + 0.004, 3)
        assert tempo <= 1.08, f"{d['key']}: {b - a:.1f} с — слишком длинно (темп {tempo})"
        assert (b - a) / tempo >= 26, f"{d['key']}: {b - a:.1f} с — коротко"
        for c in caps:
            c["a"] = round((c["a"] - a) / tempo, 3)
            c["b"] = round((c["b"] - a) / tempo, 3)
        assert d["hooks"], f"{d['key']}: нет заголовка"
        out.append(dict(key=d["key"], src=d["src"], a=round(a, 3), b=round(b, 3), tempo=tempo, dur=round((b - a) / tempo, 3),
                        hooks=d["hooks"], caps=caps))
        syl = sum(1 for c in "".join(x["t"] for x in caps) if "\uac00" <= c <= "\ud7a3")
        rate = syl / ((b - a) / tempo)
        out[-1]["rate"] = round(rate, 2)
        print(f"{d['key']:22s} {b - a:5.1f} с → {(b - a) / tempo:5.1f} с (темп {tempo}), {len(caps)} строк, {rate:.1f} слог/с"
              + ("  ⚠ БЫСТРО" if rate > 9.3 else ""))
    STORIES.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("историй:", len(out))


def vo_file(st: dict) -> Path:
    """Голос истории (demucs-голос) [a, b] × темп → wav 48 кГц стерео, −14,5 LUFS (два прохода loudnorm). Один раз."""
    out = VO / f"{st['key']}_{st['a']:.2f}_{st['b']:.2f}_{st['tempo']}.wav"
    if out.exists():
        return out
    VO.mkdir(parents=True, exist_ok=True)
    src = voice_src(st["src"])
    base = ["ffmpeg", "-v", "error", "-y", "-ss", f"{st['a']:.3f}", "-t", f"{st['b'] - st['a']:.3f}", "-i", str(src)]
    tp = f"atempo={st['tempo']}," if st["tempo"] != 1.0 else ""
    af = tp + "afade=t=in:d=0.04,afade=t=out:st={:.3f}:d=0.18".format(max(0.0, st["dur"] - 0.18))
    meas = ["ffmpeg", "-hide_banner", "-nostats"] + base[3:]
    r = subprocess.run(meas + ["-af", af + ",loudnorm=I=-14.5:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    j = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14.5:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
          f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    tmp = out.with_suffix(".tmp.wav")
    subprocess.run(base + ["-af", af + "," + ln + ",aresample=48000", "-ac", "2", "-c:a", "pcm_s16le", str(tmp)], check=True)
    os.replace(tmp, out)
    return out


def lufs(p: Path, extra: list | None = None) -> float | None:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *(extra or []), "-i", str(p), "-af", "ebur128=framelog=quiet",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?\d+\.\d+) LUFS", r.stderr)
    return float(m[-1]) if m else None


_MG: dict = {}


def music_gain(p: Path) -> float:
    """Множитель громкости, чтобы музыка была ≈ −31 LUFS (тихо под голосом)."""
    if p not in _MG:
        lu = lufs(p, ["-t", "60"])
        assert lu is not None, p
        _MG[p] = 10 ** ((-31.0 - lu) / 20)
    return _MG[p]


# ───────────────────────── слои (картинки) ─────────────────────────
def draw_text(lines: list[tuple[str, tuple]], f: ImageFont.FreeTypeFont, cy: int, stroke: int, lh: float,
              shadow: bool = True) -> tuple[Image.Image, tuple]:
    """Строки по центру кадра, блок вертикально по центру cy; возвращает слой W×H и рамку текста."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    hs = [f.getbbox(t)[3] - f.getbbox(t)[1] for t, _ in lines]
    step = int(f.size * lh)
    y = cy - (step * (len(lines) - 1) + max(hs)) // 2
    for t, col in lines:
        d.text((W // 2, y), t, font=f, fill=col, anchor="mt", stroke_width=stroke, stroke_fill=(0, 0, 0))
        y += step
    box = im.getbbox()
    if shadow:
        a = im.getchannel("A").filter(ImageFilter.GaussianBlur(6)).point(lambda q: int(q * 0.45))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(a)
        sh = sh.transform((W, H), Image.AFFINE, (1, 0, 0, 0, 1, -4))
        sh.alpha_composite(im)
        im = sh
    return im, box


def fit_lines(text: str, f: ImageFont.FreeTypeFont, maxw: int) -> list[str]:
    """Подпись в 1–2 строки по словам (разрыв ближе к середине), каждая ≤ maxw."""
    if f.getlength(text) <= maxw:
        return [text]
    ws = text.split()
    best = None
    for k in range(1, len(ws)):
        a, b = " ".join(ws[:k]), " ".join(ws[k:])
        m = max(f.getlength(a), f.getlength(b))
        if best is None or m < best[0]:
            best = (m, [a, b])
    return best[1]


def title_layer(hook: list[str], style: dict) -> tuple[Image.Image, tuple]:
    px = style["t_px"]
    while True:
        f = font(FB, px)
        if max(f.getlength(t) for t in hook) <= 780 or px <= 52:
            break
        px -= 2
    cols = [(255, 255, 255), YEL] if style["t_col"] == "wy" else [YEL, (255, 255, 255)]
    lines = [(t, cols[i % 2]) for i, t in enumerate(hook)]
    im, box = draw_text(lines, f, style["t_cy"], 8, 1.14)
    return im, box


def sub_layer(text: str, style: dict) -> tuple[Image.Image, tuple]:
    px = style["s_px"]
    fp = FB if style["s_font"] == "bh" else FJ
    while True:
        f = font(fp, px)
        ls = fit_lines(text, f, 760)
        if all(f.getlength(t) <= 780 for t in ls) or px <= 56:
            break
        px -= 3
    col = (255, 255, 255) if style["s_col"] == "w" else YEL
    im, box = draw_text([(t, col) for t in ls], f, style["s_cy"], 9 if fp == FB else 10, 1.16)
    return im, box


def end_layer(k: int, nk: int) -> Image.Image:
    """Карточка кода: затемнение + логотип + крупный баннер (k-й кадр «пружины» из nk)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, int(165 * min(1.0, (k + 1) / 4))))
    x = min(1.0, (k + 1) / nk)
    s = 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2                 # пружина с перелётом
    logo = Image.open(LOGO).convert("RGBA")
    lw = int(620 * max(0.05, s))
    lg = logo.resize((lw, lw * logo.height // logo.width), Image.LANCZOS)
    im.alpha_composite(lg, ((W - lg.width) // 2, 640 - lg.height // 2))
    return im


def banner_still() -> Image.Image:
    p = WORK / "banner_still.png"
    if not p.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1.2", "-i", str(BANNER), "-frames:v", "1", "-vf", "format=rgba",
                        str(p)], check=True)
    return Image.open(p).convert("RGBA")


def banner_sized(w: int) -> Path:
    """Баннер STATEDQVH сразу нужной ширины (qtrle с прозрачностью) — масштаб один раз, а не на каждом кадре ролика."""
    h = round(252 * w / 984) // 2 * 2
    p = WORK / f"banner_{w}.mov"
    if not p.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"banner_{w}.{os.getpid()}.tmp.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(BANNER), "-vf", f"fps={FPS},scale={w}:{h}:flags=lanczos,format=argb",
                        "-c:v", "qtrle", "-an", str(tmp)], check=True)
        os.replace(tmp, p)
    return p


# ───────────────────────── план ─────────────────────────
_DUR: dict = {}


def src_info(p: Path) -> tuple[int, int, float]:
    if p not in _DUR:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                            "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip().split(",")
        _DUR[p] = (int(r[0]), int(r[1]), eval(r[2]))
    return _DUR[p]


def plan_bg(rng: random.Random, dur: float) -> list[dict]:
    """1–3 непрерывных куска геймплея (длинные — чаще), каждый ≥ SEG_MIN; кроп 9:16 по высоте, зум 1,0–1,12."""
    segs, left, last, tries = [], dur, None, 0
    while left > 1e-3:
        tries += 1
        assert tries < 500, "plan_bg: не найти куски без вспышек у склеек"
        long_ = [(p, a, b) for p, a, b in POOL if b - a >= min(left, 30) and p != last]
        pool = long_ if long_ and rng.random() < 0.75 else [x for x in POOL if x[0] != last]
        p, a, b = rng.choice(pool)
        L = b - a
        take = min(left, L)
        if left - take < SEG_MIN and left > take:                         # хвост короче SEG_MIN — отдать этому куску
            take = max(SEG_MIN, take - (SEG_MIN - (left - take)))
            if take > L:
                continue
        ok = [t for t in (a + rng.uniform(0, max(0.0, L - take)) for _ in range(40)) if edge_ok(p, t, take)]
        if not ok:
            continue
        t0 = ok[0]
        sw, sh, _ = src_info(p)
        z = rng.uniform(1.0, 1.12)
        ch = int(sh / z) // 2 * 2
        cw = int(ch * 9 / 16) // 2 * 2
        cx = sw / 2 + rng.uniform(-0.22, 0.22) * (sw - cw)
        x = int(min(max(cx - cw / 2, 0), sw - cw)) // 2 * 2
        y = int((sh - ch) * rng.uniform(0.3, 0.7)) // 2 * 2
        assert sh / ch <= 1.35
        segs.append(dict(src=p.relative_to(ROOT).as_posix(), t0=round(t0, 3), dur=round(take, 3), crop=(x, y, cw, ch)))
        left -= take
        last = p
    return segs


def make_job(n: int, tag: str, seed: int, st: dict, k: int) -> dict:
    rng = random.Random(f"{seed}-{tag}-{n}")
    style = dict(t_px=rng.choice([84, 90, 96]), t_col=rng.choice(["wy", "wy", "yw"]), t_cy=rng.choice([300, 320, 340]),
                 s_px=rng.choice([88, 94, 100]), s_font=rng.choice(["bh", "bh", "jua"]), s_col=rng.choice(["w", "w", "y"]),
                 s_cy=rng.choice([900, 940, 980]))
    hooks = st["hooks"]
    return dict(n=n, tag=tag, key=st["key"], dur=st["dur"], hook=hooks[k % len(hooks)], style=style,
                segs=plan_bg(rng, st["dur"] + END), music=rng.choice(MUSIC).relative_to(ROOT).as_posix(),
                mss=round(rng.uniform(0, 60), 2), seed=f"{seed}-{tag}-{n}")


# ───────────────────────── сборка ─────────────────────────
def build(job: dict, dest: Path) -> None:
    st = next(s for s in stories() if s["key"] == job["key"])
    sty = job["style"]
    dur = st["dur"]
    T = dur + END
    NF = round(T * FPS)
    caps = st["caps"]
    lay = LAY / dest.stem
    lay.mkdir(parents=True, exist_ok=True)
    tl, tbox = title_layer(job["hook"], sty)
    assert not check_box(W, H, tbox), ("заголовок вне зоны", tbox)
    frames = []                                                     # (картинка, длительность) — по сетке кадров
    q = lambda x: round(x * FPS) / FPS                              # noqa: E731
    t = 0.0
    blank_t = lay / "t.png"
    tl.save(blank_t, compress_level=1)                              # слои 1080×1920: сжатие 1 — в 4 раза быстрее
    for i, c in enumerate(caps):
        a = q(max(c["a"], t))
        nxt = caps[i + 1]["a"] if i + 1 < len(caps) else None
        b = q(min(dur, nxt if nxt is not None and nxt - c["b"] < 0.6 else c["b"] + 0.25))
        if b <= a + 0.05:
            continue
        if a > t + 1e-3:
            frames.append((blank_t, a - t))
        sl, sbox = sub_layer(c["t"], sty)
        assert not check_box(W, H, sbox), ("субтитр вне зоны", c["t"], sbox)
        assert sbox[1] > tbox[3] + 40 and sbox[3] < 1300, ("субтитр налез на заголовок/баннер", c["t"], sbox, tbox)
        im = tl.copy()
        im.alpha_composite(sl)
        p = lay / f"s{i:03d}.png"
        im.save(p, compress_level=1)
        frames.append((p, b - a))
        t = b
    if dur > t + 1e-3:
        frames.append((blank_t, dur - t))
    nk = 8
    for k in range(nk):
        p = lay / f"e{k}.png"
        end_layer(k, nk).save(p, compress_level=1)
        frames.append((p, 1 / FPS if k < nk - 1 else END - (nk - 1) / FPS))
    lines = ["ffconcat version 1.0"]
    for p, d in frames:
        lines += [f"file '{Path(p).as_posix()}'", f"duration {d:.4f}"]
    lines += [f"file '{Path(frames[-1][0]).as_posix()}'"]
    lst = lay / "layers.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")

    args = ["ffmpeg", "-v", "error", "-y"]
    bounds, acc = [0], 0.0
    for sg in job["segs"]:
        acc += sg["dur"]
        bounds.append(round(acc * FPS))
    bounds[-1] = NF
    nfr = [bounds[i + 1] - bounds[i] for i in range(len(job["segs"]))]
    for sg in job["segs"]:
        args += G.gpu_input(ROOT / sg["src"], crop=tuple(sg["crop"]), resize=(W, H), ss=max(0.0, sg["t0"] - 1 / FPS))
    k = len(job["segs"])
    vo = vo_file(st)
    bw, bwb = 708, 788
    args += ["-f", "concat", "-safe", "0", "-i", str(lst),
             "-stream_loop", "-1", "-i", str(banner_sized(bw)),
             "-i", str(vo), "-ss", str(job["mss"]), "-stream_loop", "-1", "-i", str(ROOT / job["music"]),
             "-stream_loop", "-1", "-i", str(banner_sized(bwb))]
    fl = []
    for i in range(k):
        fl.append(f"[{i}:v]fps={FPS}:round=near,trim=start_frame=1:end_frame={nfr[i] + 1},setpts=PTS-STARTPTS,"
                  f"format=yuv420p,setsar=1[g{i}]")
    fl.append("".join(f"[g{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,settb=1/{FPS},setpts=N[bg]")
    # слои переводятся в yuva420p ДО размножения кадров fps: перевод ~40 картинок, а не 1300 кадров (24.12, быстрее)
    fl.append(f"[{k}:v]format=yuva420p,fps={FPS},setpts=PTS-STARTPTS[ly]")
    by = 1340
    fl.append(f"[{k + 1}:v]format=yuva420p,setpts=PTS-STARTPTS[bn1]")
    fl.append(f"[{k + 4}:v]format=yuva420p,setpts=PTS-STARTPTS[bnb]")
    fl.append(f"[bg][ly]overlay=0:0:format=yuv420:eof_action=repeat[v1]")
    # баннер: весь рассказ — внизу зоны; на карточке — в центре и крупнее (второй экземпляр)
    fl.append(f"[v1][bn1]overlay={(W - bw) // 2}:{by}:format=yuv420:enable='lt(t,{dur:.3f})'[v2]")
    fl.append(f"[v2][bnb]overlay={(W - bwb) // 2}:820:format=yuv420:enable='gte(t,{dur + 0.12:.3f})'[v3]")
    fl.append(f"[v3]trim=end_frame={NF},setpts=PTS-STARTPTS,format=yuv420p[v]")
    g = music_gain(ROOT / job["music"])
    fl.append(f"[{k + 3}:a]volume={g:.4f},atrim=duration={T:.3f},asetpts=PTS-STARTPTS,"
              f"volume='if(gte(t,{dur:.3f}),2.2,1)':eval=frame,afade=t=in:d=0.4,afade=t=out:st={T - 0.7:.3f}:d=0.7[m]")
    fl.append(f"[{k + 2}:a]apad=whole_dur={T:.3f}[vo]")
    fl.append(f"[vo][m]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.89:level=false,atrim=duration={T:.3f}[a]")
    args += ["-filter_complex", ";".join(fl), "-map", "[v]", "-map", "[a]", "-r", str(FPS), "-t", f"{T:.3f}"]
    args += G.NVENC + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"] + G.CLEAN
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(args + [str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg код {r.returncode}: " + r.stderr[-1500:])
    tmp.replace(dest)
    for p in lay.glob("*"):
        p.unlink()
    lay.rmdir()


STRIP = (1560, 1900)                                               # полоса без текста и баннера — для сверки кадров


def _gray(args: list, n: int) -> np.ndarray:
    raw = subprocess.run(args, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 16, 64).astype(np.float32)[:n]


def frame_check(job: dict, path: Path) -> list:
    """Покадровая сверка с исходниками: та же распаковка/обрезка кусков, полоса без слоёв → 64×16; каждый кадр готового
    = свой кадр исходника (сдвиг на ±1–3 кадра = «дёрнулось»). Последние END с не сверяем (затемнение карточки)."""
    n_story = round(job["dur"] * FPS)
    sf = f"crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=64:16:flags=area,format=gray"
    ref = []
    for sg in job["segs"]:
        nf = round(sg["dur"] * FPS)
        ref.append(_gray(["ffmpeg", "-v", "error", *G.gpu_input(ROOT / sg["src"], crop=tuple(sg["crop"]), resize=(W, H),
                                                              ss=max(0.0, sg["t0"] - 1 / FPS)),
                          "-vf", f"fps={FPS}:round=near,trim=start_frame=1:end_frame={nf + 1},setpts=PTS-STARTPTS,{sf}",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], nf))
    b = np.concatenate(ref)[:n_story]
    a = _gray(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", sf, "-fps_mode", "passthrough",
               "-f", "rawvideo", "-"], n_story)
    n = min(len(a), len(b))
    if n < n_story - 2:
        return [f"сверка: кадров {len(a)}/{len(b)} из {n_story}"]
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


def check(path: Path, job: dict) -> list:
    want = job["dur"] + END
    os.environ.setdefault("GF_HWDEC", "1")                         # bad_frames — распаковка видеокартой (на ноутбуке hw.py уберёт)
    with ThreadPoolExecutor(3) as ex:                              # три проверки одновременно, а не по очереди
        f_bad, f_lu, f_fc = ex.submit(G.bad_frames, path), ex.submit(lufs, path), ex.submit(frame_check, job, path)
        bad, lu, fc = list(f_bad.result()), f_lu.result(), f_fc.result()
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,"
                                    "sample_rate:format=duration", "-of", "json", str(path)], capture_output=True, text=True).stdout)
    v = next(s for s in pr["streams"] if s["codec_type"] == "video")
    au = next((s for s in pr["streams"] if s["codec_type"] == "audio"), None)
    if (v["width"], v["height"], v["r_frame_rate"]) != (W, H, "30/1"):
        bad.append(f"формат {v['width']}×{v['height']} {v['r_frame_rate']}")
    if au is None or au.get("sample_rate") != "48000":
        bad.append("звук не 48 кГц")
    d = float(pr["format"]["duration"])
    if abs(d - want) > 0.15:
        bad.append(f"длительность {d:.2f} вместо {want:.2f}")
    if lu is None or not -16.5 <= lu <= -12.5:
        bad.append(f"громкость {lu} LUFS")
    bad += fc
    return bad


def prog(stage: str, done: int, total: int) -> None:
    pf = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
    pf.parent.mkdir(parents=True, exist_ok=True)
    pf.write_text(json.dumps(dict(name=f"2591 OneState KR 썰 — {stage}", stage=stage, done=done, total=total, t=time.time()),
                             ensure_ascii=False), encoding="utf-8")


PART = 1      # добор после сдачи (24.12: «ещё 200 штук») — новые папки …_p2, номера роликов с START + 1
START = 0
PREV = 0      # сид сданной партии: подписи-хуки продолжают круг с того места, где он кончился


def out_dir(tag: str, total: int) -> Path:
    return ROOT / "output" / (f"2591_onestate_{CODE}_{tag.upper()}_{total}" + (f"_p{PART}" if PART > 1 else ""))


def plan_all(tt: int, yt: int, seed: int) -> dict:
    p = WORK / f"plans_{seed}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    sts = stories()
    rng = random.Random(seed)
    slots = [("tt", n) for n in range(START + 1, START + tt + 1)] + [("yt", n) for n in range(START + 1, START + yt + 1)]
    order = []                                                      # истории по кругу, каждая ≈ поровну
    while len(order) < len(slots):
        r = sts[:]
        rng.shuffle(r)
        order += r
    use: dict = {}
    if PREV:
        for j in json.loads((WORK / f"plans_{PREV}.json").read_text(encoding="utf-8")).values():
            use[j["key"]] = use.get(j["key"], 0) + 1
    plans = {}
    for (tag, n), st in zip(slots, order):
        k = use.get(st["key"], 0)
        use[st["key"]] = k + 1
        plans[f"{tag}{n}"] = make_job(n, tag, seed, st, k)
    p.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    return plans


def batch(tt: int, yt: int, seed: int, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims
    plans = plan_all(tt, yt, seed)
    cl = Claims(WORK / "claims" / f"{tt}_{yt}_{seed}")
    keys = list(plans)
    if reverse:
        keys = keys[::-1]
    made, t_start = [0], time.time()

    def one(key):
        if not cl.take(key):
            return
        j = plans[key]
        total = tt if j["tag"] == "tt" else yt
        d = out_dir(j["tag"], total)
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"onestate_kr_{j['tag']}_{j['n']:04d}_{ID}.mp4"
        try:
            for att in range(3):
                t0 = time.time()
                build(j, dest)
                t1 = time.time()
                bad = check(dest, j)
                print(f"{key} {j['key']}: сборка {t1 - t0:.0f} с, проверка {time.time() - t1:.0f} с, брак {bad[:2]}", flush=True)
                if not bad:
                    break
                print(f"брак {key} (попытка {att + 1}): {bad[:4]}", flush=True)
                j = dict(j, segs=plan_bg(random.Random(f"{j['seed']}r{att}"), j["dur"] + END))
            else:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"брак после 3 попыток: {bad[:4]}")
        except BaseException as e:
            cl.drop(key)
            print(f"ошибка {key}: {e}", flush=True)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max(1e-6, (time.time() - t_start) / 60)
        prog(f"сборка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), len(keys))
        if made[0] % 10 == 0:
            print(f"{made[0]} готово, {rate:.1f}/мин", flush=True)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, keys))
    return made[0]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("n", nargs="?", type=int, default=6)
    ap.add_argument("--ids", default="")
    ap.add_argument("--tt", type=int, default=100)
    ap.add_argument("--yt", type=int, default=100)
    ap.add_argument("--seed", type=int, default=25910)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--part", type=int, default=1)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--prev", type=int, default=0)
    a = ap.parse_args()
    global PART, START, PREV
    PART, START, PREV = a.part, a.start, a.prev
    if a.cmd == "fetch":
        fetch()
    elif a.cmd == "prep":
        prep()
    elif a.cmd == "asr":
        asr([x for x in a.ids.split(",") if x])
    elif a.cmd == "test":
        out = WORK / "qa"                                        # не test/: бот шлёт test/ в Телеграм (юзер 23.12)
        out.mkdir(parents=True, exist_ok=True)
        sts = stories()
        rng = random.Random(7)
        picks = rng.sample(sts, min(a.n, len(sts)))
        for i, st in enumerate(picks, 1):
            j = make_job(i, "tt" if i % 2 else "yt", 999, st, i)
            dest = out / f"test_{i}_{st['key']}.mp4"
            t = time.time()
            build(j, dest)
            print(dest.name, f"{time.time() - t:.1f} с", "брак:", check(dest, j), flush=True)
    elif a.cmd == "plan":
        pl = plan_all(a.tt, a.yt, a.seed)
        from collections import Counter
        print(len(pl), "планов;", dict(Counter(j["key"] for j in pl.values())), "; папки",
              out_dir("tt", a.tt).name, out_dir("yt", a.yt).name)
    elif a.cmd == "batch":
        print("эта машина собрала", batch(a.tt, a.yt, a.seed, a.jobs, a.reverse))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
