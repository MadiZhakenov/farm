"""VIBE CITY — «эмоции игрока в моменте»: геймплей Vibe City + голос бразильского стримера (ElevenLabs, pt-BR), субтитры pt-BR
снизу, хук сверху с первого кадра, перебивка «EBRABO / Código na descrição 👇» в середине. ТЗ 17.11: 250 YT + 150 TT, ID 1.

Сцены и тексты: output/_work/vibecity/scenes.json (13 текстов: t1–t5 клиента дословно, t6–t13 наши; окна, куски, биты
«фраза → что на экране → время в ролике»). Голос: downloads/vibecity/vo/vc_tNN*.mp3 (утро 18.11, ElevenLabs); пока их нет —
временный голос Microsoft (edge-tts pt-BR-AntonioNeural) только для отладки монтажа.

Монтаж от голоса: каждая фраза ложится на свой бит картинки — длины кусков подгоняются (скорость всегда 1, тянется/режется
хвост куска), паузы геймплея не нужны. Рецепт сборки — CLAUDE.md: cuvid обрезает окно 9:16 и увеличивает → кадры в памяти →
склейка → стоп-кадр под промокод → слои обычным overlay → NVENC. Проверка: каждый кадр полосы без текста = кадр исходника
по плану; отпечатки — core.clip_batch (≤ 2 общих кадров в обе стороны).

19.11 — быстрый шаблон и две машины (как build_1633_kolibri / moveon v2): кандидаты собираются в ПРОЦЕССАХ (work),
главный процесс держит банк отпечатков на видеокарте (выделен один раз, куски ≤ 64 МБ, half) и принимает по одному:
≤ 2 общих кадров (40 бит) с КАЖДЫМ принятым роликом в обе стороны и с тестами 17.11; заявки core/farm_node.Claims,
банк output/_work/vibecity/acc/*.npy под acc/.bank.lock, промежуточные — local_dir. Одна распаковка готового на все
проверки: bad_frames + покадровая сверка с планом + отпечатки. У ролика своя точка кадрирования и медленный сдвиг кадра
в каждом куске, своё поле света.

  python build_vibecity.py --test t1 t1 t1 t5 t8 t12     # тесты → output/_work/vibecity/test2
  python build_vibecity.py --tt 150 --yt 250 --jobs 6    # партия → output/vibecity_1_TT_150, vibecity_1_YT_250
  python farm_jobs.py run --hosts ttshop --copies 3 build_vibecity.py --tt 150 --yt 250 --jobs 2
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "vibecity"
SRC = D / "src"
VO = D / "vo"
WORK = ROOT / "output" / "_work" / "vibecity"
SW, SH = 2556, 1180
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
FONT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans12pt-Black.ttf"
FONT_B = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans12pt-ExtraBold.ttf"
SCENES = {e["id"]: e for e in json.loads((WORK / "scenes.json").read_text(encoding="utf-8"))}
# общий список хуков ТЗ — дословно
HOOKS_ALL = ["QUE ISSO, MANO? KKKKK", "O QUE TÁ ACONTECENDO AQUI? KKKK", "MANO, ONDE EU VIM PARAR?",
             "EU SÓ QUERIA JOGAR DE BOA…", "O DIA MAIS NORMAL NO VIBE CITY", "NÃO TEM UM MINUTO DE PAZ KKKK",
             "COMO EU FUI PARAR NESSA SITUAÇÃO?", "ESSA GALERA NÃO EXISTE KKKKK", "ERA PRA SER SÓ UMA VOLTINHA…",
             "OLHA A IDEIA DO MALUCO KKKK", "EU NÃO TÔ ACREDITANDO NISSO KKKK", "TAVA TUDO INDO TÃO BEM…",
             "É CADA UMA QUE ME ACONTECE…", "FUI INVENTAR DE CONFIAR NO CARA…", "ALGUÉM ME EXPLICA ESSA CENA KKKK"]
BAND = (560, 1248)                                        # полоса без текста: ниже хука, выше субтитров — для сверки
PROMO_LEN = 1.3
BSIZE = (136, 86)                                         # полоса сверки в 1/8, чётная (распаковщик видеокарты)
STOP_PT = {"o", "a", "os", "as", "um", "uma", "de", "do", "da", "e", "e", "que", "na", "no", "pra", "se", "te", "me", "eu", "tu", "nem", "com", "em", "por", "ao", "ta", "to"}


# ---------------- текст ----------------
def font(px: int, path: Path = FONT) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def wrap(lines: list[str], f, max_w: int) -> list[str]:
    out = []
    for ln in lines:
        if f.getlength(ln) <= max_w or " " not in ln:
            out.append(ln)
            continue
        ws = ln.split()
        k = min(range(1, len(ws)), key=lambda i: abs(f.getlength(" ".join(ws[:i])) - f.getlength(" ".join(ws[i:]))))
        out += wrap([" ".join(ws[:k]), " ".join(ws[k:])], f, max_w)
    return out


def text_png(lines: list[str], px: int, top: int, fill=(255, 255, 255), stroke: float = 0.11, max_w: int = 790,
             min_px: int = 64) -> Image.Image:
    """Белый текст с ровной чёрной обводкой (как в нативных шортсах), по центру; не шире безопасной зоны."""
    while px > min_px and max(font(px).getlength(ln) for ln in lines) + 2 * max(3, round(px * stroke)) > max_w:
        px -= 2
    f = font(px)
    st = max(3, round(px * stroke))
    lines = wrap(lines, f, max_w - 2 * st)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc, _ = f.getmetrics()
    for i, ln in enumerate(lines):
        d.text((W / 2, top + i * round(px * 1.12) + asc), ln, font=f, anchor="ms", fill=fill + (255,), stroke_width=st,
               stroke_fill=(0, 0, 0, 255))
    return img


def hook_lines(h: str) -> list[str]:
    """Логичный перенос хука: по запятой/«?», иначе пополам по смыслу (wrap)."""
    m = re.match(r"^(.+?[,?])\s+(.+)$", h)
    return [m.group(1), m.group(2)] if m and len(h) > 18 else [h]


def top_shade(img: Image.Image, y1: int) -> Image.Image:
    """Мягкое затемнение сверху под хуком (чат и уведомления игры под текстом — каша): 45 % → 0 к y1."""
    a = np.zeros((H, 1), np.float32)
    a[:y1, 0] = np.linspace(0.62, 0.0, y1) ** 1.2
    sh = Image.fromarray(np.dstack([np.zeros((H, W, 3), np.uint8), (np.repeat(a, W, 1) * 255).astype(np.uint8)]), "RGBA")
    return Image.alpha_composite(sh, img)


def promo_png(dest: Path) -> None:
    """Перебивка: затемнение + плашка «EBRABO / Código na descrição 👇» по центру безопасной зоны."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 125))
    d = ImageDraw.Draw(img)
    bw, bh = 780, 360
    x0, y0 = (W - bw) // 2, 760
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=46, fill=(255, 196, 0, 250), outline=(20, 20, 20, 255), width=6)
    d.text((W / 2, y0 + 168), "EBRABO", font=font(160), anchor="ms", fill=(20, 20, 20, 255))
    f2 = font(58, FONT_B)
    t2 = "Código na descrição"
    w2 = f2.getlength(t2)
    d.text(((W - w2 - 70) / 2, y0 + 268), t2, font=f2, anchor="ls", fill=(20, 20, 20, 255))
    emo = ROOT / "assets" / "emoji_apple_160" / "1f447.png"
    if emo.exists():
        e = Image.open(emo).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        img.alpha_composite(e, (int((W - w2 - 70) / 2 + w2 + 6), y0 + 214))
    else:
        cx, cy = (W - w2 - 70) / 2 + w2 + 40, y0 + 248
        d.polygon([(cx - 22, cy - 20), (cx + 22, cy - 20), (cx, cy + 16)], fill=(20, 20, 20, 255))
    assert not check_box(W, H, (x0, y0, x0 + bw, y0 + bh))
    img.save(dest)


def light_png(rng: random.Random, dest: Path, amp: float = 0.035) -> Image.Image:
    """Мягкое «поле света» по сетке отпечатка (17×16) + волны: у каждого ролика своё — для несхожести, на глаз почти не видно."""
    w4, h4 = W // 4, H // 4
    x = np.linspace(0, 1, w4, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, h4, dtype=np.float32)[:, None]
    wave = np.sin(2 * math.pi * rng.uniform(1.0, 2.5) * x + y * rng.uniform(-5, 5) + rng.uniform(0, 6.28))
    cell = np.asarray(Image.fromarray(np.random.default_rng(rng.randrange(2 ** 32)).random((16, 17), dtype=np.float32), "F")
                      .resize((w4, h4), Image.Resampling.BICUBIC), np.float32)
    v = 0.5 * amp * wave + amp * (cell * 2 - 1)
    v = np.asarray(Image.fromarray(v.astype(np.float32), "F").resize((W, H), Image.Resampling.BILINEAR), np.float32)
    a = (np.abs(v) * 255).clip(0, 255).astype(np.uint8)
    rgb = np.where(v[..., None] > 0, 255, 0).astype(np.uint8).repeat(3, 2)
    im = Image.fromarray(np.dstack([rgb, a]), "RGBA")
    if dest is not None:
        im.save(dest, compress_level=1)
    return im


# ---------------- голос ----------------
def norm(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def tts_placeholder(tid: str) -> tuple[Path, list]:
    """Временный голос (только для отладки до ElevenLabs): edge-tts pt-BR-AntonioNeural + тайминг слов."""
    import edge_tts
    d = WORK / "tts"
    d.mkdir(parents=True, exist_ok=True)
    mp3, js = d / f"{tid}.mp3", d / f"{tid}.json"
    if not (mp3.exists() and js.exists()):
        async def go():
            c = edge_tts.Communicate(SCENES[tid]["text"], "pt-BR-AntonioNeural", rate="+12%", boundary="WordBoundary")
            words, audio = [], bytearray()
            async for ch in c.stream():
                if ch["type"] == "audio":
                    audio += ch["data"]
                elif ch["type"] == "WordBoundary":
                    words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
            mp3.write_bytes(bytes(audio))
            js.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
        asyncio.run(go())
    return mp3, json.loads(js.read_text(encoding="utf-8"))


_ASR = None


def asr_words(path: Path) -> list:
    """Слова с таймингом для файла ElevenLabs (whisper-large-v3-turbo, кэш рядом)."""
    global _ASR
    js = path.with_suffix(".words.json")
    if js.exists():
        return json.loads(js.read_text(encoding="utf-8"))
    import os
    import torch
    from transformers import pipeline
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    if _ASR is None:
        _ASR = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", device=0,
                        torch_dtype=torch.float16)
    a = load_audio(path, mono16=True)
    r = _ASR({"raw": a, "sampling_rate": 16000}, return_timestamps="word",
             generate_kwargs={"language": "portuguese", "task": "transcribe"})
    ws = [(c["timestamp"][0] or 0, c["timestamp"][1] or (c["timestamp"][0] or 0) + 0.2, c["text"].strip())
          for c in r["chunks"]]
    js.write_text(json.dumps(ws, ensure_ascii=False), encoding="utf-8")
    return ws


def voice_takes(tid: str) -> list[Path]:
    n = int(tid[1:])
    return sorted(VO.glob(f"vc_t{n:02d}*.mp3"))


def script_times(tid: str, take: Path | None) -> tuple[Path, list[tuple[float, float, str]]]:
    """Слова сценария (дословно, без тегов) с временем в файле голоса: сопоставление с распознанными словами."""
    if take is None:
        audio, rec = tts_placeholder(tid)
    else:
        audio, rec = take, asr_words(take)
    script = SCENES[tid]["text"].split()
    a = [norm(w) for w in script]
    b = [norm(w[2]) for w in rec]
    t = [None] * len(script)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for i in range(blk.size):
            t[blk.a + i] = (rec[blk.b + i][0], rec[blk.b + i][1])
    known = [i for i, x in enumerate(t) if x]
    for i in range(len(t)):                                   # пропущенные — между соседями
        if t[i] is None:
            lo = max([k for k in known if k < i], default=None)
            hi = min([k for k in known if k > i], default=None)
            t0 = t[lo][1] if lo is not None else 0.0
            t1 = t[hi][0] if hi is not None else t0 + 0.4
            n_gap = (hi if hi is not None else len(t)) - (lo if lo is not None else -1) - 1
            pos = i - (lo if lo is not None else -1)
            step = max(0.05, (t1 - t0) / (n_gap + 1))
            t[i] = (t0 + step * (pos - 1), t0 + step * pos)
    return audio, [(t[i][0], t[i][1], script[i]) for i in range(len(script))]


# ---------------- звук ----------------
_ACACHE: dict = {}


def load_audio(path: Path, t0: float = 0.0, dur: float | None = None, mono16: bool = False) -> np.ndarray:
    """Звук файла (стерео 48 кГц float). Голос, эффекты и заготовки читаются целиком один раз на процесс (кэш) —
    19.11: по ffmpeg на каждый кусок/эффект было ~9 с на ролик под нагрузкой."""
    path = Path(path)
    if not mono16 and path.parent in (VO, SFX / "whoosh", SFX / "pop", D / "proxy"):
        a = _ACACHE.get(str(path))
        if a is None:
            a = load_audio_raw(path)
            if len(_ACACHE) > 48:
                _ACACHE.pop(next(iter(_ACACHE)))
            _ACACHE[str(path)] = a
        i0 = max(0, int(round(t0 * SR)))
        i1 = len(a) if dur is None else i0 + int(round(dur * SR))
        return a[i0:i1].copy()
    return load_audio_raw(path, t0, dur, mono16)


def load_audio_raw(path: Path, t0: float = 0.0, dur: float | None = None, mono16: bool = False) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.4f}", "-i", str(path)] + (["-t", f"{dur:.4f}"] if dur else [])
    if mono16:
        cmd += ["-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
        return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).copy()
    cmd += ["-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


# ---------------- план ----------------
# 19.11 (ночь, партия 250 YT + 150 TT): у каждого ролика своя точка кадрирования (зум 1.07–1.16, x ±4 %, y ±60 % запаса)
# и медленный сдвиг кадра внутри каждого куска (до 40×60 px) — урок 1629: «своя точка + короткое движение» снимает
# 88–98 % общих кадров. Окно декодируется чуть шире (WE×HE) и режется crop с движением в памяти.
WE, HE = 1144, 2032                                       # окно чуть шире кадра: запас под сдвиг (кратно 8 — сверка в 1/4)
SLACK = (WE - W, HE - H)
PUNCH = 1.08
BW8, BH8 = W // 8, (BAND[1] - BAND[0]) // 8              # полоса сверки в 1/8: 135×86


PROXY = D / "proxy"                                       # заготовки кусков: 30 к/с, полоса по x, ключевой кадр 0,5 с
PX_INDEX = WORK / "proxy.json"
_PXI: dict = {}


def seg_key(s: dict, w: dict) -> str:
    return f"{s['src']}|{s['start']}|{s.get('x', w.get('hero_x', 0.5))}"


def proxies() -> dict:
    if not _PXI and PX_INDEX.exists():
        _PXI.update(json.loads(PX_INDEX.read_text(encoding="utf-8")))
    return _PXI


def px_src(p: dict) -> tuple[Path, float]:
    """Файл и время куска: заготовка (если есть) или исходник."""
    e = proxies().get(p.get("seg", ""))
    if e is None:
        return SRC / p["src"], p["t"]
    return PROXY / e["file"], p["t"] - e["t0"]


def no_black(pcs: list) -> None:
    """Кусок не заходит в чёрный экран игры (затемнение при смене одежды и т. п.): хвост режется по началу чёрного,
    недостающее время берёт следующий кусок (начинается раньше), у последнего — сам кусок раньше."""
    px = proxies()
    for j, p in enumerate(pcs):
        e = px.get(p["seg"])
        if not e or not e["black"]:
            continue
        a, b = p["t"], p["t"] + p["n"] / FPS + 0.05
        hit = [bl for bl in e["black"] if bl[0] < b and bl[1] > a]
        if not hit:
            continue
        tb = min(bl[0] for bl in hit)
        if tb <= a + 0.4:                                     # чёрное в самом начале — начать после него
            p["t"] = round(max(bl[1] for bl in hit) + 0.05, 3)
            continue
        keep_n = max(12, int((tb - a) * FPS) - 1)
        deficit = p["n"] - keep_n
        p["n"] = keep_n
        q = pcs[j + 1] if j + 1 < len(pcs) else p
        q["t"] = round(max(px.get(q["seg"], {"t0": 0.0})["t0"], q["t"] - deficit / FPS), 3)
        q["n"] += deficit


def loud_db(a: np.ndarray) -> float:
    """Громкость как LUFS без взвешивания: блоки 0,4 с, порог −70 дБ, затем −10 дБ от среднего (EBU R128 gating)."""
    m = a.mean(1) if a.ndim == 2 else a
    w = int(0.4 * SR)
    n = len(m) // w
    if n < 1:
        return -70.0
    e = (m[: n * w].reshape(n, w) ** 2).mean(1)
    e = e[e > 1e-7]
    if not len(e):
        return -70.0
    e = e[e > e.mean() * 0.1]
    return float(10 * np.log10(e.mean() + 1e-12))


def prep_proxies(sims: int = 120) -> None:
    """Один раз: заготовка на каждый кусок сцены (исходник, начало, x) — время с запасом по 120 случайным планам,
    по x — все окна (зум, сдвиг, наезд) + запас; 30 к/с, ключевой кадр каждые 15 кадров; заодно — где чёрный экран.
    Распаковка 2556×1180 60 к/с была узким местом (декодер видеокарты 99 %, 6 сборок по 50 с вместо 11 с)."""
    need: dict = {}
    for tid, sc in SCENES.items():
        for wi, w in enumerate(sc["windows"]):
            for s in w["segments"]:
                need.setdefault(seg_key(s, w), [s["src"], s["start"], s["start"], s.get("x", w.get("hero_x", 0.5))])
            for k in range(sims):
                pp = plan(random.Random(k * 7919 + wi), tid, wi=wi)
                for p in pp["pcs"]:
                    e = need[p["seg"]]
                    e[2] = max(e[2], p["t"] + p["n"] / FPS + 0.5)
    PROXY.mkdir(parents=True, exist_ok=True)
    idx = {}
    cw_max = G._even(SH * 9 / 16 / (1.07 * W / WE)) + 2

    def one(item):
        key, (src, st, en, x) = item
        t0 = max(0.0, st - 1.5)
        dur = en + 0.6 - t0
        x0 = int(max(0, SW * (x - 0.045) - cw_max / 2)) // 2 * 2
        x1 = min(SW, int(SW * (x + 0.045) + cw_max / 2 + 2))
        w_ = (x1 - x0) // 2 * 2
        name = f"{Path(src).stem.replace(' ', '_')}_{st:.2f}_{x:.2f}.mp4"
        g = PROXY / (name + ".gray")
        if not (PROXY / name).exists() or not g.exists():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-hwaccel", "cuda",
                                "-i", str(SRC / src), "-filter_complex",
                                f"[0:v]fps={FPS},crop={w_}:{SH}:{x0}:0,split[a][b];[b]scale=32:18,format=gray[g]",
                                "-map", "[a]", "-map", "0:a?", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr",
                                "-cq", "15", "-g", "15", "-bf", "0", "-c:a", "aac", "-b:a", "256k", "-ar", str(SR),
                                "-map_metadata", "-1", str(PROXY / name),
                                "-map", "[g]", "-f", "rawvideo", str(g)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(r.stderr[-800:])
        br = np.fromfile(g, np.uint8).reshape(-1, 18 * 32).mean(1)
        black, i = [], 0
        while i < len(br):
            if br[i] < 14:
                j = i
                while j < len(br) and br[j] < 14:
                    j += 1
                if j - i >= 2:
                    black.append([round(t0 + i / FPS, 3), round(t0 + j / FPS, 3)])
                i = j
            else:
                i += 1
        return key, dict(file=name, t0=round(t0, 3), x0=x0, w=w_, dur=round(dur, 3), black=black)

    from concurrent.futures import ThreadPoolExecutor
    from core.gpu_slots import gpu_slot

    def guarded(item):
        with gpu_slot():
            return one(item)
    with ThreadPoolExecutor(4) as ex:
        for key, e in ex.map(guarded, sorted(need.items())):
            idx[key] = e
            print(f"  {e['file']}: {e['dur']:.1f} с, x {e['x0']}+{e['w']}, чёрное {e['black']}", flush=True)
    PX_INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    _PXI.clear()
    print(f"заготовок {len(idx)} → {PROXY}", flush=True)


def plan(rng: random.Random, tid: str, wi: int | None = None, take: Path | None = None, hook: str | None = None) -> dict:
    """Ролик: окно сцены, куски (подогнаны под голос), голос, субтитры, перебивка EBRABO в середине."""
    sc = SCENES[tid]
    wi = rng.randrange(len(sc["windows"])) if wi is None else wi
    w = sc["windows"][wi]
    takes = voice_takes(tid)
    take = take if take is not None else (rng.choice(takes) if takes else None)
    audio, words = script_times(tid, take)
    lead = round(rng.uniform(0.15, 0.3), 2)                 # голос с первой ~0.2 с, хук с первого кадра
    lines = [b["line"] for b in w["beats"]]
    starts, k = [], 0
    for ln in lines:
        n = len(ln.split())
        starts.append(words[min(k, len(words) - 1)][0])
        k += n
    v_end = words[-1][1]
    # опорные точки: время бита в старом монтаже → время его фразы в голосе (+lead); кусок тянется/режется хвостом
    old_t = [0.0] + [b["edit_t"] for b in w["beats"]]
    new_t = [0.0] + [lead + s for s in starts]
    segs = w["segments"]
    old_len = [s["end"] - s["start"] for s in segs]
    old_end = sum(old_len)
    old_t.append(old_end)
    new_t.append(lead + v_end + 0.55)
    for i in range(1, len(new_t)):                            # монотонно
        new_t[i] = max(new_t[i], new_t[i - 1] + 0.05)
        old_t[i] = max(old_t[i], old_t[i - 1] + 0.05)
    f = lambda x: float(np.interp(x, old_t, new_t))         # noqa: E731
    pcs, o = [], 0.0
    # 19.11 03:20: после ~14 роликов на текст похожих стало 60 % кандидатов — шире зум, свой размер/место хука и
    # субтитров (одинаковые текстовые слои давали треть общих бит отпечатка у роликов одного текста)
    zoom = round(rng.uniform(1.07, 1.28), 3)
    jx = rng.uniform(-0.045, 0.045)
    jy = rng.uniform(-0.6, 0.6)
    for j, s in enumerate(segs):
        a_old, b_old = o, o + old_len[j]
        o = b_old
        L = max(0.4, f(b_old) - f(a_old))
        st = s["start"] + rng.uniform(0, min(0.15, max(0.0, old_len[j] - L)))
        n = max(12, round(L * FPS))
        ox0, oy0 = rng.uniform(0, SLACK[0]), rng.uniform(0, SLACK[1])
        ox1 = min(SLACK[0], max(0.0, ox0 + rng.uniform(-40, 40)))
        oy1 = min(SLACK[1], max(0.0, oy0 + rng.uniform(-60, 60)))
        pcs.append(dict(src=s["src"], t=round(st, 3), n=n, x=min(0.95, max(0.05, s.get("x", w.get("hero_x", 0.5)) + jx)),
                        punch=(j % 2 == 1), o=[round(ox0, 1), round(oy0, 1), round(ox1, 1), round(oy1, 1)],
                        seg=seg_key(s, w)))
    no_black(pcs)
    nf_v = sum(p["n"] for p in pcs)
    total_v = nf_v / FPS
    # EBRABO: в середине, в паузе между фразами (40–60 % ролика)
    gaps = [(lead + words[i][1], lead + words[i + 1][0]) for i in range(len(words) - 1)]
    cands = [g for g in gaps if 0.4 * total_v <= g[0] <= 0.6 * total_v]
    pg = max(cands, key=lambda g: g[1] - g[0]) if cands else min(gaps, key=lambda g: abs(g[0] - 0.5 * total_v))
    promo_t = min(pg[0] + 0.08, (pg[0] + pg[1]) / 2)
    promo_f = round(promo_t * FPS)
    promo_n = round(PROMO_LEN * FPS)
    shift = lambda t: t + (promo_n / FPS if t >= promo_t else 0.0)  # noqa: E731
    # субтитры: 1–3 слова, рвём на знаках
    subs, cur = [], []
    for wd in words:
        cur.append(wd)
        txt = " ".join(x[2] for x in cur)
        weak = norm(wd[2]) in STOP_PT and not re.search(r"[.!?…,]$", wd[2])   # не рвать на «o / de / é / que»
        if (len(cur) >= 3 and not weak) or len(cur) >= 5 or (len(txt) >= 18 and not weak) or re.search(r"[.!?…,]$", wd[2]):
            subs.append([shift(lead + cur[0][0]), shift(lead + cur[-1][1]), txt])
            cur = []
    if cur:
        subs.append([shift(lead + cur[0][0]), shift(lead + cur[-1][1]), " ".join(x[2] for x in cur)])
    for i in range(len(subs) - 1):
        subs[i][1] = subs[i + 1][0] if subs[i + 1][0] - subs[i][1] < 0.5 else subs[i][1] + 0.3
    subs[-1][1] += 0.4
    if hook is None:
        hook = sc["hook"] if rng.random() < 0.5 else rng.choice(HOOKS_ALL)
    return dict(tid=tid, wi=wi, take=str(audio), lead=lead, words=words, pcs=pcs, zoom=zoom, jy=round(jy, 3),
                promo_f=promo_f, promo_n=promo_n, promo_t=promo_t, subs=subs, hook=hook,
                total=(nf_v + promo_n) / FPS, nf=nf_v + promo_n, light_seed=rng.randrange(10 ** 9),
                light_amp=round(rng.uniform(0.03, 0.05), 4),
                hook_px=rng.choice([86, 92, 98, 104]), hook_top=rng.choice([214, 236, 258, 280]),
                sub_px=rng.choice([74, 80, 86]), sub_off=rng.choice([0, 24, 48]),
                game_db=round(rng.uniform(13.0, 16.0), 2), sfx=rng.choice(["swing_487667.mp3", "simple_382724.mp3"]))


def build_audio(pp: dict, dest: Path, stems: Path | None = None) -> None:
    """Голос стримера (громко), звук игры по тем же кускам (тихо), тишина на стоп-кадре, whoosh + pop на EBRABO.
    stems — папка: ещё и голос / игра отдельно (тест: громкость голоса над игрой)."""
    n_total = round(pp["total"] * SR)
    game = []
    for p in pp["pcs"]:
        f_, t_ = px_src(p)
        game.append(load_audio(f_, t_, p["n"] / FPS)[: round(p["n"] / FPS * SR)])
    game = np.concatenate(game)
    pa, pn = round(pp["promo_f"] / FPS * SR), round(pp["promo_n"] / FPS * SR)
    game = np.concatenate([game[:pa], np.zeros((pn, 2), np.float32), game[pa:]])
    v = load_audio(Path(pp["take"]))
    vp = np.percentile(np.abs(v), 99.5) + 1e-6
    v *= 0.8 / vp
    # 19.11: звук игры — по ГРОМКОСТИ, а не по пикам: на тестах peak-норма давала игру от 7 до 21 LU под голосом
    # (магазин с музыкой — почти вровень). Теперь игра на game_db (13–16 дБ) тише голоса, пики игры ≤ 0.3.
    gdb = pp.get("game_db", 14.5)
    # в части записей звука игры нет (дом, автошкола, магазин: −52…−70 LUFS, только шум) — шум не поднимаем: ≤ +6 дБ
    game *= 10 ** (min(6.0, loud_db(v) - gdb - loud_db(game)) / 20)
    game = (0.4 * np.tanh(game / 0.4)).astype(np.float32)               # удары/взрывы игры мягко ниже голоса
    va = round(pp["lead"] * SR)
    vt = np.zeros((n_total + SR, 2), np.float32)
    head = v[: max(0, pa - va)]
    tail = v[max(0, pa - va):]
    vt[va:va + len(head)] += head
    vt[pa + pn:pa + pn + len(tail)] += tail[: max(0, len(vt) - pa - pn)]
    mix = vt[:n_total].copy()
    gm = np.zeros_like(mix)
    gm[: min(len(game), n_total)] += game[: n_total]
    mix += gm
    wh = load_audio(SFX / "whoosh" / pp["sfx"])[:SR]
    pop = load_audio(SFX / "pop" / "pop_402323.mp3")[: SR // 2]
    a0 = max(0, pa - len(wh) // 3)
    mix[a0:a0 + len(wh)] += wh[: max(0, n_total - a0)] * 0.45
    mix[pa + SR // 10:pa + SR // 10 + len(pop)] += pop[: max(0, n_total - pa - SR // 10)] * 0.55
    mix = (np.tanh(mix * 1.1) / np.tanh(1.1)).astype(np.float32)
    if stems is not None:
        for nm, x in (("voice", vt[:n_total]), ("game", gm)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                            str(stems / f"{nm}.wav")], input=np.ascontiguousarray(x, np.float32).tobytes(), check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,alimiter=limit=0.84:level=false", "-ar", str(SR), str(dest)],
                   input=mix.tobytes(), check=True)


def window_of(p: dict, zoom: float, jy: float = 0.0) -> tuple[int, int, int, int]:
    """Окно 9:16 в исходнике вокруг героя/машины (x — доля ширины), с зумом; jy — сдвиг по высоте (доля запаса)."""
    cw, ch = G._even(SH * 9 / 16 / zoom), G._even(SH / zoom)
    x = G._even(min(SW - cw, max(0, SW * p["x"] - cw / 2)))
    y = G._even(min(SH - ch, max(0, (SH - ch) / 2 * (1 + jy))))
    return x, y, cw, ch


def dec_window(pp: dict, p: dict) -> tuple[int, int, int, int]:
    """Окно, которое распаковщик режет и растягивает до WE×HE (шире кадра на запас сдвига) — в координатах заготовки."""
    z = pp["zoom"] * (PUNCH if p["punch"] else 1.0)
    x, y, cw, ch = window_of(p, z * W / WE, pp.get("jy", 0.0))
    e = proxies().get(p.get("seg", ""))
    if e is None:
        return x, y, cw, ch
    x = G._even(min(max(0, x - e["x0"]), e["w"] - cw))
    return x, y, cw, ch


def offsets(p: dict) -> np.ndarray:
    """Сдвиг кадра (x, y) в окне WE×HE для каждого кадра куска — как его считает crop в ffmpeg (lrint, чётный)."""
    n = p["n"]
    ox0, oy0, ox1, oy1 = p["o"]
    k = np.arange(n) / max(1, n - 1)
    xs = np.rint(ox0 + (ox1 - ox0) * k).astype(int) & ~1
    ys = np.rint(oy0 + (oy1 - oy0) * k).astype(int) & ~1
    return np.stack([np.clip(xs, 0, SLACK[0]), np.clip(ys, 0, SLACK[1])], 1)


def crop_layer(png: Path) -> tuple[Path, int, int]:
    """Слой PNG → только его непрозрачная часть + место (x, y): overlay маленькой картинки вместо кадра 1080×1920."""
    im = Image.open(png)
    bb = im.getbbox()
    if not bb or (bb[2] - bb[0]) * (bb[3] - bb[1]) > 0.8 * im.width * im.height:
        return png, 0, 0
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    out = png.with_name(png.stem + "_c.png")
    im.crop((x0, y0, bb[2], bb[3])).save(out, compress_level=1)
    return out, x0, y0


_HOOKS: dict = {}


def cached_layer(key: str, make) -> tuple[Path, int, int]:
    """Слой, одинаковый у многих роликов (субтитр текста, плашка EBRABO): один раз — только непрозрачная часть в
    кэш на диске этой машины, дальше — готовый файл и место (x, y). 19.11: слои пересоздавались в каждом ролике (~8 с)."""
    import hashlib
    from core.farm_node import local_dir
    d = local_dir(WORK / "layer_cache")
    d.mkdir(parents=True, exist_ok=True)
    h = hashlib.md5(key.encode("utf-8")).hexdigest()[:20]
    png, meta = d / f"{h}.png", d / f"{h}.json"
    if png.exists() and meta.exists():
        x0, y0 = json.loads(meta.read_text(encoding="utf-8"))
        return png, x0, y0
    im = make()
    bb = im.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tag = f".{os.getpid()}_{random.randrange(10 ** 6)}"
    tmp = png.with_name(png.name + tag + ".png")
    im.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tm = meta.with_name(meta.name + tag)
    tm.write_text(json.dumps([x0, y0]), encoding="utf-8")
    for a_, b_ in ((tm, meta), (tmp, png)):               # соседний процесс как раз пишет тот же слой — его и берём
        try:
            os.replace(a_, b_)
        except OSError:
            a_.unlink(missing_ok=True)
            if not b_.exists():
                raise
    return png, x0, y0


def sub_img(txt: str, px: int = 80, off: int = 0) -> Image.Image:
    for top in (1420, 1380, 1340, 1300):                  # 2 строки — чуть выше, но в безопасной зоне
        top = max(BAND[1] + 8, top - off)                 # не заходить в полосу сверки
        im = text_png([txt], px, top)
        if not check_box(W, H, im.getbbox()):
            break
    assert not check_box(W, H, im.getbbox()), ("субтитр вне зоны", txt)
    return im


def promo_img() -> Image.Image:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        promo_png(Path(td) / "p.png")
        return Image.open(Path(td) / "p.png").copy()


def layers(pp: dict, keep: Path) -> list:
    """Слои (png, x, y, от, до): base (поле света + затемнение + хук — один полнокадровый слой на весь ролик),
    субтитры и EBRABO — из кэша."""
    out = []
    light = light_png(random.Random(pp["light_seed"]), None, amp=pp.get("light_amp", 0.035))
    hkey = (pp["hook"], pp.get("hook_px", 96), pp.get("hook_top", 226))
    hk = _HOOKS.get(hkey)
    if hk is None:
        hk = text_png(hook_lines(pp["hook"]), hkey[1], hkey[2], min_px=78)
        assert not check_box(W, H, hk.getbbox()), "хук вне зоны"
        hk = top_shade(hk, min(H, hk.getbbox()[3] + 160))
        _HOOKS[hkey] = hk
    base = Image.alpha_composite(light, hk)
    base.save(keep / "base.png", compress_level=1)
    out.append((keep / "base.png", 0, 0, 0.0, pp["total"] + 1))
    p0, p1 = pp["promo_f"] / FPS, (pp["promo_f"] + pp["promo_n"]) / FPS
    for i, (a, b, txt) in enumerate(pp["subs"]):
        if a < p1 and b > p0:
            if a < p0:
                b = p0
            else:
                a = max(a, p1)
        if b - a < 0.12:
            continue
        spx, soff = pp.get("sub_px", 80), pp.get("sub_off", 0)
        png, x0, y0 = cached_layer(f"sub|v2|{txt}|{spx}|{soff}", lambda: sub_img(txt, spx, soff))
        out.append((png, x0, y0, a, b))
    png, x0, y0 = cached_layer("promo|v1", promo_img)
    out.append((png, x0, y0, p0, p1))
    return out


def render(pp: dict, dest: Path, keep: Path, stems: bool = False) -> Path:
    """cuvid режет окно и растягивает до WE×HE → кадры в памяти → crop с медленным сдвигом → склейка → стоп-кадр под
    промокод → слои обычным overlay → NVENC (CLAUDE.md, рецепт видеокарты)."""
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(pp, keep / "a.wav", stems=keep if stems else None)
    lays = layers(pp, keep)
    seg_inputs, lay_inputs, fc = [], [], []
    for i, p in enumerate(pp["pcs"]):
        n = p["n"]
        ox0, oy0, ox1, oy1 = p["o"]
        nn = max(1, n - 1)
        f_, t_ = px_src(p)
        cfr = f_.parent == PROXY                              # заготовка 30 к/с: без fps (он дублировал 1-й кадр куска)
        ss = max(0.0, (round(t_ * FPS) - 0.5) / FPS) if cfr else t_
        seg_inputs += ["-ss", f"{ss:.4f}", "-t", f"{n / FPS + 0.4:.4f}",
                       *G.gpu_input(f_, crop=dec_window(pp, p), resize=(WE, HE))]
        fc.append(f"[{i}:v]{'' if cfr else f'fps={FPS},'}setpts=PTS-STARTPTS,"
                  f"crop={W}:{H}:x='{ox0}+({ox1 - ox0:.1f})*min(n\\,{nn})/{nn}':y='{oy0}+({oy1 - oy0:.1f})*min(n\\,{nn})/{nn}',"
                  f"setsar=1,format=yuv420p,tpad=stop_mode=clone:stop={n + 2},trim=end_frame={n},setpts=PTS-STARTPTS[s{i}]")
    k = len(pp["pcs"])
    fc.append("".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,loop=loop={pp['promo_n']}:size=1:"
              f"start={pp['promo_f']},setpts=N/{FPS}/TB,format=yuv420p[b0]")
    cur = "b0"
    for j, (png, ox, oy, a, b) in enumerate(lays):
        lay_inputs += ["-i", str(png)]
        fc.append(f"[{k + 1 + j}:v]format=rgba[l{j}]")
        en = "" if j == 0 else f":enable='between(t,{a:.3f},{b:.3f})'"
        fc.append(f"[{cur}][l{j}]overlay={ox}:{oy}{en}[o{j}]")
        cur = f"o{j}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    # порядок входов: куски (0..k-1), звук (k), слои (k+1..)
    cmd = ["ffmpeg", "-v", "error", "-y", *seg_inputs, "-i", str(keep / "a.wav"), *lay_inputs,
           "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]", "-map", f"{k}:a", "-frames:v", str(pp["nf"]),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return dest


# ---------------- проверка: одна распаковка готового ----------------
def decode_checks(path: Path, keep: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ОДНА распаковка готового ролика: полоса BAND серым в 1/8 (сверка), RGB 54×96 (пустые/повторы), 17×16
    (отпечатки — как core.uniq_fast.real_hash по всему кадру)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    y0, y1 = BAND
    # 19.11: кадр уменьшается до 1/4 прямо в распаковщике видеокарты (кадры — в обычную память): уменьшение
    # 1080×1920 тремя scale на процессоре ело ~4 ядра на проверку, и партия упиралась в процессор (8,5/мин)
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path, resize=(W // 4, H // 4)), "-filter_complex",
                        f"[0:v]split=3[a][b][c];[a]crop={W // 4}:{(y1 - y0) // 4}:0:{y0 // 4},scale={BW8}:{BH8}:flags=area,"
                        f"format=gray[g];"
                        f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                        "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                        "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True, timeout=300)
    return (np.fromfile(g, np.uint8).reshape(-1, BH8, BW8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def reference(pp: dict, keep: Path) -> tuple[list[np.ndarray], list[int]]:
    """Кадры исходника для сверки: ОДИН ffmpeg на все куски, каждое окно — тем же распаковщиком видеокарты (с -ss
    сразу с места куска), растянуто до WE/4×HE/4 серым."""
    qw, qh = WE // 4, HE // 4
    ins, fc, outs, pres = [], [], [], []
    for i, p in enumerate(pp["pcs"]):
        f_, t_ = px_src(p)
        cfr = f_.parent == PROXY
        if cfr:
            k0 = round(t_ * FPS)
            pre = min(3, k0)
            ss = max(0.0, (k0 - pre - 0.5) / FPS)
        else:
            pre = min(3, int(t_ * FPS))
            ss = max(0.0, t_ - pre / FPS)
        pres.append(pre)
        ins += ["-ss", f"{ss:.4f}", "-t", f"{(p['n'] + pre + 6) / FPS:.4f}",
                *G.gpu_input(f_, crop=dec_window(pp, p), resize=(qw, qh))]
        # setpts обязателен: без него rawvideo-выход дублирует первый кадр после -ss (замер 19.11) → сдвиг на 1
        fc.append(f"[{i}:v]{'' if cfr else f'fps={FPS},'}setpts=PTS-STARTPTS,format=gray[r{i}]")
        outs += ["-map", f"[r{i}]", "-f", "rawvideo", str(keep / f"ref{i}.raw")]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), *outs],
                       capture_output=True, timeout=300)
    refs = []
    for i in range(len(pp["pcs"])):
        a = np.fromfile(keep / f"ref{i}.raw", np.uint8)
        refs.append(a.reshape(-1, qh, qw).astype(np.float32) if len(a) else np.zeros((0, qh, qw), np.float32))
    return refs, pres


def frame_check(pp: dict, G_: np.ndarray, keep: Path, margin: float = 1.5, junk: float = 18.0) -> tuple[list, np.ndarray]:
    """КАЖДЫЙ кадр полосы BAND (без субтитров) = кадр исходника по плану (окно, зум, «наезд», сдвиг, слой base);
    стоп-кадр EBRABO пропускается. → (флаги, эталон полосы для каждого кадра ролика)."""
    y0, y1 = BAND
    la = np.asarray(Image.open(keep / "base.png").crop((0, y0, W, y1)).resize((BW8, BH8), Image.Resampling.BOX), np.float32)
    al, lg = la[..., 3] / 255, la[..., 0] * 0.299 + la[..., 1] * 0.587 + la[..., 2] * 0.114
    exp = np.zeros((pp["nf"], BH8, BW8), np.float32)
    if len(G_) != pp["nf"]:
        return [("кадров", len(G_), pp["nf"])], exp
    refs, pres = reference(pp, keep)
    flags, f = [], 0
    pf, pn = pp["promo_f"], pp["promo_n"]
    qb0, qb1 = y0 // 4, y1 // 4
    for p, src, pre in zip(pp["pcs"], refs, pres):
        if not len(src):
            return [("исходник не прочитался", p["src"])], exp
        offs = offsets(p) / 4
        for j in range(p["n"]):
            sj = f + j
            oj = sj + (pn if sj > pf else 0)
            kk = min(pre + j, len(src) - 1)
            lo, hi = max(0, kk - 3), min(len(src), kk + 4)
            ox, oy = offs[j]
            ix, iy = int(ox), int(oy)
            fx, fy = ox - ix, oy - iy                                # сдвиг чётный → в 1/4 ровно 0 или 0.5
            win = src[lo:hi, iy + qb0:iy + qb1 + (1 if fy else 0), ix:ix + W // 4 + (1 if fx else 0)]
            if fx:
                win = win[:, :, :-1] * (1 - fx) + win[:, :, 1:] * fx
            if fy:
                win = win[:, :-1] * (1 - fy) + win[:, 1:] * fy
            win = win.reshape(len(win), BH8, 2, BW8, 2).mean((2, 4)) * (1 - al) + lg * al
            exp[oj] = win[kk - lo]
            if sj == pf:
                exp[pf:pf + pn + 1] = win[kk - lo]                    # стоп-кадр EBRABO: тот же кадр
                continue
            d = np.abs(win - G_[oj]).mean((1, 2))
            best = int(np.argmin(d))
            if d[best] > junk:
                flags.append((oj, "мусор", round(float(d[best]), 1)))
            elif best != kk - lo and d[kk - lo] - d[best] > margin:
                flags.append((oj, best - (kk - lo), round(float(d[kk - lo] - d[best]), 2)))
        f += p["n"]
    return flags, exp


def real_bad(bad: list, R_: np.ndarray, exp: np.ndarray, pp: dict) -> list:
    """bad_frames без ложных «повторов»: повтор кадра — брак, только если по плану кадры разные (в записи 60 к/с игра
    сама повторяет кадры — «ties»); стоп-кадр EBRABO — по плану. Пустые/зелёные/чёрные — всегда брак."""
    out = []
    pf, pn = pp["promo_f"], pp["promo_n"]
    for b in bad:
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or (m.mean() < 8 and (b >= len(exp) or exp[b].mean() > 14)) \
                or b == 0 or b >= len(exp):
            out.append(b)
        elif pf <= b <= pf + pn + 1:
            continue
        elif float(np.abs(exp[b] - exp[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


def hash01(H_: np.ndarray) -> np.ndarray:
    """(кадры, 512) 0/1: прямые 256 | зеркальные 256 (как real_hash)."""
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return np.concatenate([h, m], 1).astype(np.uint8)


def work(key: str, tid: str, seed: int, keep: str, stems: bool = False) -> dict:
    """Один кандидат — в ОТДЕЛЬНОМ процессе: план → сборка → одна распаковка → bad_frames + покадровая сверка →
    отпечатки. Видеокарта: распаковка/кодирование ffmpeg; банк — в главном процессе."""
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        pp = plan(random.Random(seed), tid)
        render(pp, tmp, keep, stems=stems)
        t1 = time.time()
        G_, R_, H_ = decode_checks(tmp, keep)
        fr, exp = frame_check(pp, G_, keep)
        bad = real_bad(G.bad_frames_arr(R_), R_, exp, pp) if len(R_) == pp["nf"] else ["кадров"]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]}", tmp=str(tmp), t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(hash01(H_), axis=1), t=time.time() - t0,
                    t_render=t1 - t0, plan={k: v for k, v in pp.items() if k != "words"})
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-400:]}", tmp=str(tmp),
                    t=time.time() - t0)


# ---------------- банк отпечатков (видеокарта, главный процесс) ----------------
class Bank:
    """Прямые отпечатки ±1 (half). Место выделяется ОДИН раз и заполняется кусками ≤ 64 МБ (1626: torch.cat-банк
    дорос до 8 ГБ видеопамяти). Запрос — прямые и зеркальные кадры кандидата. (Копия build_1633_kolibri.Bank.)"""
    CH = 131072

    def __init__(self, cap: int = 0):
        import torch
        from core import hw as HW
        self.torch, self.dev = torch, HW.device()
        self.dt = torch.half if HW.half_ok() else torch.float32
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=self.dt, device=self.dev)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=self.dev)
        self.n = 0
        self.nv = 0
        self.names: list[str] = []

    def add(self, h01: np.ndarray, name: str = "") -> None:
        """h01 (n, 256) 0/1 — прямые кадры ОДНОГО ролика."""
        torch = self.torch
        h01 = np.asarray(h01)
        k = len(h01)
        if self.n + k > len(self.buf):
            cap = max(int(len(self.buf) * 1.25), self.n + k)
            nb = torch.empty((cap, 256), dtype=self.dt, device=self.dev)
            nv = torch.empty(cap, dtype=torch.int64, device=self.dev)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            nv[:self.n] = self.vid[:self.n]
            self.buf, self.vid = nb, nv
            torch.cuda.empty_cache() if self.dev == "cuda" else None
        for i in range(0, k, self.CH):
            c = torch.from_numpy(h01[i:i + self.CH].astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.vid[self.n:self.n + k] = self.nv
        self.n += k
        self.nv += 1
        self.names.append(name)

    def pair_hits(self, h01: np.ndarray, thr: int = 40, rev: bool = True) -> tuple[int, str]:
        """Схожесть ПО ПАРАМ (как check_uniq_allframes): кадры кандидата, узнанные в ролике банка (прямые и зеркальные
        кадры кандидата), + кадры ролика, узнанные в кандидате. h01 (n, 512) 0/1. → (худшая пара, кадров; имя)."""
        torch = self.torch
        n = len(h01)
        if not self.n:
            return 0, ""
        q = torch.from_numpy(np.concatenate([h01[:, :256], h01[:, 256:]]).astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        js, vs = [], []
        rv = torch.zeros(self.nv, device=self.dev)
        with torch.no_grad():
            for i in range(0, self.n, 65536):
                b = self.buf[i:min(i + 65536, self.n)]
                m = (256 - q @ b.T) / 2 <= thr
                ma = m[:n] | m[n:]
                del m
                if bool(ma.any()):
                    nz = ma.nonzero()
                    js.append(nz[:, 0])
                    vs.append(self.vid[i + nz[:, 1]])
                    if rev:
                        rv.index_add_(0, self.vid[i:i + len(b)], ma.any(0).float())
                del ma
        if not js:
            return 0, ""
        j, v = torch.cat(js), torch.cat(vs)
        key = torch.unique(v * n + j)
        score = torch.bincount(key // n, minlength=self.nv).float() + rv
        worst = int(score.max().item())
        return worst, self.names[int(score.argmax().item())]


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:                           # np.save(путь) дописал бы .npy к временному имени
        np.save(fh, a)


def file_hash01(path: Path) -> np.ndarray:
    """(кадры, 512) 0/1 готового файла (прошлые ролики Vibe City — в банк прошлых)."""
    hw = ["-hwaccel", "cuda"] if G._hw.nvidia() else []
    raw = subprocess.run(["ffmpeg", "-v", "error", *hw, "-i", str(path), "-vf", "scale=17:16:flags=area,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return hash01(np.frombuffer(raw, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def qa_sheet(files: list[Path], dest: Path, fps: float = 2) -> None:
    """QA-лист: каждый ролик — кадры через 0.5 с с зонами интерфейса (draw_overlay)."""
    from core.safe_zones import draw_overlay
    rows = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"fps={fps},scale=180:320", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 320, 180, 3)
        rows.append([draw_overlay(Image.fromarray(x).resize((W, H))).resize((180, 320)) for x in fr])
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 180, len(rows) * 320), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 180, y * 320))
    sheet.save(dest, quality=82)


# ---------------- партия: процессы + две машины ----------------
ACC_MAX = 2                                                # ≤ 2 общих кадров на пару (40 бит), в обе стороны
OLD_MAX = 2


def batch(slots: list, jobs: int, run: str, test: bool = False, stems: bool = False) -> int:
    """slots — [(ключ, текст, путь готового)]. Кандидаты собираются в ПРОЦЕССАХ (work); главный процесс держит банк на
    видеокарте и принимает по одному под общим замком двух машин (acc/.bank.lock); заявки — core.farm_node.Claims."""
    import torch
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
    from core import farm_node as NODE
    NODE.tee_remote_log(__file__)
    prog = NODE.Progress(Path(__file__).name)
    acc = WORK / ("acc" if run == "1" else f"acc_{run}")
    acc.mkdir(parents=True, exist_ok=True)
    cand = NODE.local_dir(WORK / "cand" / run)                # промежуточные — на диске этой машины
    cand.mkdir(parents=True, exist_ok=True)
    (WORK / "plans" / run).mkdir(parents=True, exist_ok=True)
    claims = NODE.Claims(WORK / "claims" / run)
    t0 = time.time()
    prog("Vibe City: подготовка — банк прошлых и принятых", 0, len(slots))
    old = Bank(40000)
    for f in sorted((ROOT / "output" / "vibecity_test").glob("*.mp4")):    # тесты 17.11 (временный голос) — прошлые
        old.add(file_hash01(f)[:, :256], f.name)
    bank = Bank(len(slots) * 720 + 20000)
    loaded: set[str] = set()

    def sync() -> None:
        for f in acc.glob("*.npy"):
            if f.name not in loaded:
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
                    loaded.add(f.name)
                except (OSError, ValueError):
                    pass
    sync()
    print(f"машина {NODE.HOST}: прошлых роликов {old.nv}, принятых в банке {bank.nv} ({time.time() - t0:.0f} с); "
          f"промежуточные — {cand}", flush=True)
    todo = [s for s in slots if not (Path(s[2]).exists() and (acc / f"{Path(s[2]).name}.npy").exists())]
    total, done0 = len(slots), len(slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, old=0, err=0)
    att: dict = {}
    worst_seen = []
    rng = random.Random(int(time.time()))
    queue = list(todo)
    live = {}
    t_build = time.time()
    last_ec = time.time()
    log_path = WORK / f"batch_{run}_{NODE.HOST}.log"

    def say(s: str) -> None:
        print(s, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + s + "\n")
        except OSError:
            pass
    ctx = __import__("multiprocessing").get_context("spawn")
    with ProcessPoolExecutor(jobs, mp_context=ctx) as ex:
        while queue or live:
            while queue and len(live) < jobs:
                key, tid, dest = queue.pop(0)
                if not test and key not in claims.held:
                    if Path(dest).exists() and (acc / f"{Path(dest).name}.npy").exists():
                        continue
                    if not claims.take(key):
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                seed = rng.randrange(10 ** 12)
                live[ex.submit(work, key, tid, seed, str(cand / f"{key}_{k}"), stems)] = (key, tid, dest)
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                key, tid, dest = live.pop(fu)
                dest = Path(dest)
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 14
                if not r["ok"]:
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} ({tid}, попытка {att[key]}): {r['why'][:400]}")
                    shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True) if r.get("tmp") else None
                    if retry:
                        queue.insert(0, (key, tid, str(dest)))
                    elif not test:
                        claims.drop(key)
                    continue
                h = np.unpackbits(r["h"], axis=1)[:, :512]
                with NODE.shared_lock(acc / ".bank.lock"):
                    sync()
                    nn, nm = bank.pair_hits(h)
                    no, om = old.pair_hits(h, rev=False)
                    if (nn > ACC_MAX or no > OLD_MAX) and not test:
                        st["sim" if nn > ACC_MAX else "old"] += 1
                        say(f"  похож {key} ({tid}, попытка {att[key]}): с новыми {nn} ({nm}), с прошлыми {no} ({om})")
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, (key, tid, str(dest)))
                        else:
                            claims.drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)                         # ролик в папку ДО отпечатка: готовым считается пара
                    NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: _save_npy(t_, r["h"]))
                    loaded.add(f"{dest.name}.npy")
                    bank.add(h[:, :256], dest.name)
                (WORK / "plans" / run / f"{dest.stem}.json").write_text(
                    json.dumps(dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1)), ensure_ascii=False), encoding="utf-8")
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims.done(key)
                done += 1
                worst_seen.append(nn)
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} ({tid}, попытка {att[key]}, с новыми {nn}, с прошлыми {no}, "
                    f"{r['plan']['total']:.1f} с, сборка {r['t']:.0f} с) {el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"Vibe City: сборка + проверка каждого кадра {st}", done, total)
            if time.time() - last_ec > 10:
                torch.cuda.empty_cache() if torch.cuda.is_available() else None
                last_ec = time.time()
            if not queue and not live and not test:            # чужие заявки: сосед бросил — забрать
                left = [s for s in slots if not claims.is_done(s[0]) and att.get(s[0], 0) < 14]
                if left and not all(claims.busy_elsewhere(s[0]) for s in left):
                    queue = [s for s in left if not claims.busy_elsewhere(s[0])]
                elif left:
                    prog(f"жду соседа: {len(left)} роликов собирает другая машина", done, total)
                    time.sleep(15)
                    queue = [s for s in left if not claims.busy_elsewhere(s[0]) and not claims.is_done(s[0])]
    n_all = sum(claims.is_done(s[0]) for s in slots) if not test else done
    say(f"ИТОГ Vibe City ({NODE.HOST}): эта машина {done - done0}, всего готово {n_all} из {total}; {st}; "
        f"{(time.time() - t0) / 60:.1f} мин")
    prog.close()
    return n_all


def slots_of(tt: int, yt: int) -> list:
    tids = [t for t in SCENES if voice_takes(t)] or list(SCENES)
    out = []
    for tag, n in (("tt", tt), ("yt", yt)):
        d = ROOT / "output" / f"vibecity_1_{tag.upper()}_{n}"
        out += [(f"{tag}_{i + 1:03d}", tids[i % len(tids)], str(d / f"vibecity_{tag}_{i + 1:03d}_1.mp4")) for i in range(n)]
    out.sort(key=lambda s: (int(s[0][3:]), s[0][:2]))      # tt/yt вперемешку: обе папки растут вместе
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", nargs="*", default=None, help="тексты тестов (t1 t1 t1 t5 …) → output/_work/vibecity/test2")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--run", default="1")
    ap.add_argument("--prep", action="store_true", help="заготовки кусков (один раз)")
    a = ap.parse_args()
    missing = [str(t) for t_ in SCENES for t in voice_takes(t_) if not t.with_suffix(".words.json").exists()]
    if missing:                                              # слова голоса — заранее, одним процессом (не в процессах партии)
        global _ASR
        for t in missing:
            asr_words(Path(t))
        if _ASR is not None:
            import torch
            _ASR = None
            torch.cuda.empty_cache()
    if a.prep:
        prep_proxies()
        return 0
    if not PX_INDEX.exists():
        print("нет заготовок — сначала --prep", flush=True)
        return 1
    if a.test is not None:
        out = WORK / "test2"
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / "acc_test", ignore_errors=True)
        tids = a.test or ["t1", "t1", "t1", "t5", "t8", "t12"]
        slots = [(f"test_{k + 1:02d}", t, str(out / f"vibecity_test_{k + 1:02d}_{t}_1.mp4")) for k, t in enumerate(tids)]
        batch(slots, a.jobs, "test", test=True)
        return 0
    slots = slots_of(a.tt, a.yt)
    n = batch(slots, a.jobs, a.run)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
