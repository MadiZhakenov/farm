#!/usr/bin/env python3
"""1986 OneState KR «TOP 3» (ТЗ 28.11): 250 TT + 250 YT, 25–35 с, 1080×1920 30 к/с.

Формула ТЗ: хук «… TOP 3» сверху с первого кадра → 3-е место (трейлер другой игры) → 2-е место → «근데 1위는…» →
OneState 3–4 динамичных момента → CTA; промобаннер STATEDQVH; озвучка KR (ElevenLabs Vita) + субтитры KR по словам.

  • Озвучка: downloads/marathon_vo/1986_0N.wav (+ 1986_CTA.wav), разрезы — по словам «3위는/2위는/(근데|그리고) 1위는».
  • Раскладка (как одобренные OneState/VibeCity): чёрный 1080×1920, окно 1:1 1080×1080 (y 400–440), хук на чёрном
    над окном, бирка места сверху окна («выпрыгивает»), субтитры внизу окна (белый malgunbd, обводка + тень, без
    плашки), баннер STATEDQVH поверх идущего видео на CTA. Всё — в рамке 9:16 x 140–940, y 200–1540.
  • Вступление (до «3위는») — динамичный кадр OneState (город/погоня), дальше места; один исходник — один кусок.
  • Трейлеры: заготовки 30 к/с h264 (VP9/AV1 → cuvid не умеет; 24/25 к/с → 30 без точных повторов — один кадр из
    5–6 смешан из соседних, framerate interp 90..128), куски — внутри одной сцены трейлера (без «25-го кадра»),
    без заставок/текста/чёрного (ручной список BAD по листам).
  • Звук: VO громко, игра/трейлер ~−26 LU, без музыки, loudnorm −14, 48 кГц. Скорость кусков 1, зум ≤ 1,2.

  Скорость (28.11): слои обрезаны до рамки и идут тремя дорожками (хук / бирки / субтитры как ffconcat из PNG — кадр
  слоя меняется только на смене текста), все слои готовит prewarm() до потоков; кадры NV12 от h264_cuvid без перевода
  форматов до NVENC, одно устройство cuda на сборку; громкость BS.1770 в numpy вместо loudnorm; баннер уменьшен заранее;
  проверка готового — одна распаковка h264_cuvid сразу в 54×96 (число кадров + bad_frames_arr).

  python build_1986_os_top3.py --prep            # заготовки трейлеров + сцены + листы для просмотра
  python build_1986_os_top3.py --test            # 9 тестов → output/_work/marathon_1128/tests/1986
  python build_1986_os_top3.py --batch --tt 250 --yt 250 --jobs 3 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

W, H, FPS, SR = 1080, 1920, 30, 48000
GAMES_SRC = ROOT / "downloads" / "1986" / "games"
GPX = ROOT / "downloads" / "1986" / "px"
WORK = ROOT / "output" / "_work" / "1986"


# ---------------- подготовка трейлеров ----------------
def make_proxy(src: Path) -> Path:
    dest = GPX / src.name
    if dest.exists():
        return dest
    GPX.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    vf = "scale=1920:1080:flags=lanczos,setsar=1,framerate=fps=30:interp_start=90:interp_end=128,format=yuv420p"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(src), "-vf", vf, "-c:v", "h264_nvenc",
                    "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "15", "-bf", "0", "-c:a", "aac", "-ar", str(SR), "-ac", "2",
                    "-b:a", "192k", "-map_metadata", "-1", "-f", "mp4", str(tmp)], check=True)
    tmp.replace(dest)
    return dest


def scan(px: Path) -> dict:
    """Склейки и чёрные кадры трейлера по кадрам 64×36 (серый)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(px), "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    cuts = []
    for i in range(len(d)):
        lo, hi = max(0, i - 6), min(len(d), i + 7)
        loc = np.median(np.r_[d[lo:i], d[i + 1:hi]]) if hi - lo > 1 else 0
        if d[i] > 14 and d[i] > 3 * loc + 4:
            cuts.append(round((i + 1) / FPS, 3))
    m = fr.mean(axis=(1, 2))
    sd = fr.std(axis=(1, 2))
    dark = [round(i / FPS, 3) for i in range(len(m)) if m[i] < 9 or sd[i] < 4]   # чёрные/пустые (Granny тёмная — норма)
    dups = [i + 1 for i in range(len(d)) if d[i] < 0.5]       # кадр = предыдущему в самом трейлере (анимация «двойками»)
    return dict(n=len(fr), cuts=cuts, dark=dark, dups=dups)


def sheet(px: Path, dest: Path, step: float = 0.5) -> None:
    """Лист кадров каждые step с (подпись — время), чтобы руками отметить заставки/текст."""
    from PIL import Image, ImageDraw
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(px), "-vf", f"fps={1 / step},scale=192:108", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 108, 192, 3)
    cols = 12
    rows = (len(fr) + cols - 1) // cols
    im = Image.new("RGB", (cols * 194, rows * 124), (30, 30, 30))
    d = ImageDraw.Draw(im)
    for i, f in enumerate(fr):
        x, y = (i % cols) * 194, (i // cols) * 124
        im.paste(Image.fromarray(f), (x, y))
        d.text((x + 2, y + 109), f"{i * step:.1f}", fill=(255, 255, 0))
    im.save(dest, quality=82)


def prep() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    srcs = sorted(GAMES_SRC.glob("*.mp4"))
    with ThreadPoolExecutor(3) as ex:
        pxs = list(ex.map(make_proxy, srcs))
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(scan, pxs))
    scenes = {p.stem: r for p, r in zip(pxs, res)}
    (WORK / "trailer_scenes.json").write_text(json.dumps(scenes), encoding="utf-8")
    (WORK / "sheets").mkdir(exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda p: sheet(p, WORK / "sheets" / f"{p.stem}.jpg"), pxs))
    for k, r in scenes.items():
        print(k, r["n"] / FPS, "склеек", len(r["cuts"]), "тёмных", len(r["dark"]), flush=True)
    return 0


# ================= сборка =================
import random  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import wave  # noqa: E402
from difflib import SequenceMatcher  # noqa: E402

from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

import build_1797_ibt as I  # noqa: E402  (звук: load_audio / loud_db)
import build_1806_os_comment as B6  # noqa: E402  (повторы кадров OneState: DUPS / clean_t0)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

VO = ROOT / "downloads" / "marathon_vo"
SCRIPTS_MD = ROOT / "output" / "_work" / "marathon_1128" / "VO_SCRIPTS_ElevenLabs.md"
OUT_TEST = ROOT / "output" / "_work" / "marathon_1128" / "tests" / "1986"
FOLDER = {"TT": "1986_onestate_STATEDQVH_TT_250", "YT": "1986_onestate_STATEDQVH_YT_250"}
FB = ROOT / "fonts" / "ko" / "malgunbd.ttf"
BANNER = ROOT / "output" / "_work" / "1809" / "banner_crop.mov"       # 984×252 с альфой, петля 2,5 с
OSPX = ROOT / "downloads" / "1806" / "px"                              # OneState 1920×1080 30 к/с (без звука)
OSSRC = {p.name: p for p in list((ROOT / "downloads" / "1806" / "newgp" / "16x9").glob("*.mp4")) +
         list((ROOT / "downloads" / "1806" / "g13" / "The State Renovation Has Begun").glob("*.mp4"))}  # звук игры
WIN = 1080
WYS = (400, 420, 440)
LEAD, GAP = 0.2, 0.3
YELLOW = (255, 224, 0)
POP = [0.55, 0.85, 1.07, 1.0]

KR = {"stumble_guys": "스텀블 가이즈", "among_us": "어몽어스", "goose_goose_duck": "구스구스덕", "brawl_stars": "브롤스타즈",
      "clash_of_clans": "클래시 오브 클랜", "pokemon_unite": "포켓몬 유나이트", "subway_surfers": "서브웨이 서퍼스",
      "pokemon_go": "포켓몬 GO", "granny": "그래니", "pubg_mobile": "배틀그라운드 모바일", "uno": "우노"}
# сценарий N ↔ хук N ТЗ (дословно; перенос строк — по смыслу), игры 3-го и 2-го места — из текста озвучки
SCRIPTS = [
    ("1986_01", ["친구랑 하면", "시간 순삭되는 게임 TOP 3"], "stumble_guys", "among_us"),
    ("1986_02", ["친구들이랑 하기 좋은", "모바일 게임 TOP 3"], "goose_goose_duck", "brawl_stars"),
    ("1986_03", ["친구랑 팀플하기 좋은", "게임 TOP 3"], "clash_of_clans", "pokemon_unite"),
    ("1986_04", ["친구랑 심심할 때", "켜기 좋은 게임 TOP 3"], "subway_surfers", "brawl_stars"),
    ("1986_05", ["친구랑 매일 해도", "안 질리는 게임 TOP 3"], "brawl_stars", "pokemon_go"),
    ("1986_06", ["엄마한테 시켜보고", "반응 봐야 하는 게임 TOP 3"], "granny", "pubg_mobile"),
    ("1986_07", ["심장 쫄깃해지는", "모바일 게임 TOP 3"], "stumble_guys", "pubg_mobile"),
    ("1986_08", ["형제자매랑 같이 하면", "재밌는 게임 TOP 3"], "uno", "brawl_stars"),
    ("1986_09", ["새로운 친구", "사귀기 좋은 게임 TOP 3"], "pokemon_go", "goose_goose_duck"),
]
# OneState: (заготовка, с, по, группа) — динамичные куски без склеек внутри; одна группа — один раз на ролик
OS_INTRO = [("Movie_998.mp4", 0.1, 6.9, "g998"), ("Movie_998.mp4", 7.1, 12.9, "g998"), ("Movie_901_f.mp4", 0.1, 4.4, "g901"),
            ("Movie_886.mp4", 0.1, 5.9, "g886"), ("Cars.mp4", 12.6, 25.1, "cars"), ("Cars.mp4", 25.5, 34.2, "cars")]
OS_MAIN = [("Taxi_job_1.mp4", 2.6, 13.6, "taxi"), ("Taxi_job_1.mp4", 17.4, 27.6, "taxi"),
           ("Polic_job_a.mp4", 27.4, 37.5, "police"), ("Polic_job_a.mp4", 19.1, 22.8, "police"),
           ("Police_job_1.mp4", 14.7, 18.6, "police"),
           ("Cars.mp4", 12.6, 25.1, "cars"), ("Cars.mp4", 25.5, 34.2, "cars"), ("Cars.mp4", 0.1, 4.9, "cars"),
           ("Movie_998.mp4", 0.1, 6.9, "g998"), ("Movie_998.mp4", 7.1, 12.9, "g998"), ("Movie_886.mp4", 0.1, 5.9, "g886")]
# чистые игровые куски трейлеров (с, по) — по листам output/_work/1986/sheets: без заставок, логотипов, титров,
# текстовых карточек, концовок «скачай»; PUBG — без стрельбы по людям
GOOD = {
    "stumble_guys": [(0.1, 6.4), (10.0, 11.3), (13.0, 17.8), (21.6, 27.9), (30.0, 39.4), (43.6, 48.4)],
    "among_us": [(10.0, 25.9), (27.5, 32.9), (34.5, 37.9), (39.0, 42.9), (44.5, 51.9), (62.0, 71.9)],
    "brawl_stars": [(1.5, 13.9), (15.1, 56.4)],
    "granny": [(12.0, 34.0), (35.0, 61.0)],
    "pubg_mobile": [(2.0, 7.3), (8.0, 10.9), (11.5, 19.4), (20.0, 32.9)],
    "goose_goose_duck": [(12.0, 20.4), (24.0, 29.4), (33.0, 41.4), (45.0, 50.4), (56.5, 63.9)],
    "clash_of_clans": [(1.0, 56.4)],
    "pokemon_go": [(11.5, 30.4), (32.0, 33.9)],
    "pokemon_unite": [(9.5, 11.9), (15.5, 17.9), (21.5, 26.4), (28.0, 69.4)],
    "subway_surfers": [(3.6, 20.9), (28.0, 33.4), (37.0, 59.4)],
    "uno": [(13.6, 19.4), (20.6, 26.2), (27.6, 33.2), (34.6, 39.4), (41.0, 46.4)],    # шторки-переходы ~0,6 с — мимо
}
# видимая область кадра (y, высота): Unite — «широкий экран» с чёрными полосами; UNO — подписи трейлера внизу
ACTIVE = {"pokemon_unite": (136, 876), "uno": (0, 800)}
MASK_BOTTOM = {"uno": 70}          # остаток подписи UNO у нижнего края окна — чёрным (сливается с чёрным фоном под окном)
TSC = json.loads((WORK / "trailer_scenes.json").read_text(encoding="utf-8")) if (WORK / "trailer_scenes.json").exists() else {}


# ---------------- озвучка ----------------
from functools import lru_cache  # noqa: E402


@lru_cache(maxsize=None)
def vo_words(vid: str) -> list:
    return json.loads((VO / f"{vid}.words.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def vo_dur(vid: str) -> float:
    with wave.open(str(VO / f"{vid}.wav")) as w:
        return w.getnframes() / w.getframerate()


@lru_cache(maxsize=None)
def script_text(vid: str) -> str:
    txt = SCRIPTS_MD.read_text(encoding="utf-8")
    return re.search(r"\*\*" + vid + r"\*\*\s*\n(.+)", txt).group(1).strip()


@lru_cache(maxsize=None)
def aligned(vid: str) -> list[tuple[float, float, str]]:
    """Слова сценария (дословно) со временем из words.json: сопоставление по буквам (ElevenLabs пишет
    «원스테이트»/«탑3»/«크흐흐» — текст субтитров берём из сценария)."""
    ws = vo_words(vid)
    toks = script_text(vid).split()
    norm = lambda s: re.sub(r"[^0-9A-Za-z가-힣]", "", s)  # noqa: E731
    jc, jt = [], []
    for a, b, t in ws:
        t2 = norm(t)
        for k, ch in enumerate(t2):
            jc.append(ch)
            jt.append(a + (b - a) * k / max(1, len(t2)))
    sc, own = [], []
    for i, t in enumerate(toks):
        for ch in norm(t):
            sc.append(ch)
            own.append(i)
    st: list = [None] * len(toks)
    en: list = [None] * len(toks)
    for blk in SequenceMatcher(None, "".join(sc), "".join(jc), autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            i, tt = own[blk.a + k], jt[blk.b + k]
            st[i] = tt if st[i] is None else min(st[i], tt)
            en[i] = tt if en[i] is None else max(en[i], tt)
    out = []
    for i, t in enumerate(toks):
        if st[i] is None:                                    # не нашлось (OneState ↔ 원스테이트): между соседями
            prev = out[-1][1] if out else 0.0
            nxt = next((st[j] for j in range(i + 1, len(toks)) if st[j] is not None), prev + 0.6)
            out.append((prev, nxt, t))
        else:
            out.append((st[i], max(en[i] + 0.12, st[i] + 0.15), t))
    return out


def sub_chunks(words: list) -> list[tuple[float, float, str]]:
    out, cur = [], []
    end = lambda s: re.search(r"[.,!?…]$|ㅋㅋ\.?$", s)  # noqa: E731
    for j, w in enumerate(words):
        cur.append(w)
        nxt = words[j + 1][2] if j + 1 < len(words) else ""
        if end(w[2]) or (len(cur) >= 3 and not (len(cur) == 3 and end(nxt))) or len(cur) >= 4:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    res = [(c[0][0], c[-1][1], " ".join(x[2] for x in c)) for c in out]
    fixed = []
    for j, (a, b, t) in enumerate(res):                       # без «дыр» < 0,5 с: держим до следующего куска
        nb = res[j + 1][0] if j + 1 < len(res) else b + 0.3
        fixed.append((a, nb if 0 < nb - b < 0.5 else b, t.rstrip(".")))
    return fixed


@lru_cache(maxsize=None)
def rank_times(vid: str) -> tuple[float, float, float, float]:
    """(3위, 2위, начало «근데/그리고 1위», 1위) — с от начала файла озвучки."""
    ws = vo_words(vid)
    t3 = next(a for a, b, t in ws if t.startswith("3위"))
    t2 = next(a for a, b, t in ws if t.startswith("2위"))
    k1 = next(i for i, (a, b, t) in enumerate(ws) if t.startswith("1위"))
    t1 = ws[k1][0]
    turn = ws[k1 - 1][0] if k1 and ws[k1 - 1][2].strip(",.") in ("근데", "그리고") else t1
    return t3, t2, turn, t1


# ---------------- слои ----------------
@lru_cache(maxsize=None)
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FB), px)


def tw(f, s: str) -> int:
    b = f.getbbox(s)
    return int(b[2] - min(0, b[0]))


def _lpath(*key) -> Path:
    import hashlib
    d = WORK / "layers"
    d.mkdir(parents=True, exist_ok=True)
    return d / (hashlib.md5("|".join(map(str, ("v3",) + key)).encode()).hexdigest()[:14] + ".png")


_XY: dict = {}


def xy(p: Path) -> tuple[int, int]:
    """Положение обрезанного слоя в кадре (записано в PNG)."""
    if p not in _XY:
        with Image.open(p) as im:
            _XY[p] = tuple(int(v) for v in im.text["xy"].split(","))
    return _XY[p]


def _save(img: Image.Image, p: Path, what: str, box: tuple | None = None) -> Path:
    """Проверка рамки на полном кадре; на диск — только прямоугольник (box — общий размер дорожки бирок/субтитров,
    иначе рамка текста; чётные x/y) + его место в кадре."""
    import uuid
    from PIL.PngImagePlugin import PngInfo
    if bad := check_overlay(img):
        raise SystemExit(f"{what} вне рамки: {bad}")
    bb = img.getchannel("A").getbbox()
    if box:
        if not (bb[0] >= box[0] and bb[1] >= box[1] and bb[2] <= box[2] and bb[3] <= box[3]):
            raise SystemExit(f"{what}: {bb} не влезает в дорожку {box}")
        x0, y0, x1, y1 = box
    else:
        x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
        x1, y1 = min(W, (bb[2] + 1) // 2 * 2), min(H, (bb[3] + 1) // 2 * 2)
    info = PngInfo()
    info.add_text("xy", f"{x0},{y0}")
    tmp = p.with_suffix(f".{uuid.uuid4().hex}.png")
    img.crop((x0, y0, x1, y1)).save(tmp, pnginfo=info)
    try:
        tmp.replace(p)
    except (PermissionError, FileNotFoundError):
        tmp.unlink(missing_ok=True)
    return p


def text_layer(lines: list, px: int, y0: int, sw: int, shadow: int = 120) -> Image.Image:
    """Строки из цветных кусков: malgunbd, чёрная обводка + мягкая тень (без плашки)."""
    f = font(px)
    adv = round(px * 1.25)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds, d = ImageDraw.Draw(sh), ImageDraw.Draw(img)
    for i, parts in enumerate(lines):
        full = "".join(t for t, _ in parts)
        x = (W - tw(f, full)) / 2
        y = y0 + i * adv
        for t, col in parts:
            ds.text((x, y + 5), t, font=f, fill=(0, 0, 0, shadow), stroke_width=sw + 2, stroke_fill=(0, 0, 0, shadow))
            d.text((x, y), t, font=f, fill=col + (255,), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
            x += f.getlength(t)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bb = sh.getchannel("A").getbbox()
    if bb:                                                   # размытие тени только вокруг текста (быстрее в 10+ раз)
        box = (max(0, bb[0] - 28), max(0, bb[1] - 28), min(W, bb[2] + 28), min(H, bb[3] + 28))
        out.paste(sh.crop(box).filter(ImageFilter.GaussianBlur(7)), box[:2])
    out.alpha_composite(img)
    return out


def hook_png(lines, wy: int) -> Path:
    p = _lpath("hook", "|".join(lines), wy)
    if p.exists():
        return p
    px = 84
    while px > 50 and (max(tw(font(px), s) for s in lines) > 760 or round(px * 1.25) * len(lines) > wy - 30 - 212):
        px -= 2
    blk = round(px * 1.25) * len(lines)
    y0 = max(214, wy - 26 - blk)
    parts = []
    for s in lines:
        if "TOP 3" in s:
            a, b = s.split("TOP 3", 1)
            parts.append([(a, (255, 255, 255)), ("TOP 3", YELLOW), (b, (255, 255, 255))])
        else:
            parts.append([(s, (255, 255, 255))])
    return _save(text_layer(parts, px, y0, max(5, px // 12)), p, "хук")


def sub_png(text: str, wy: int) -> Path:
    p = _lpath("sub", text, wy)
    if p.exists():
        return p
    for px in range(62, 40, -2):                              # не больше 2 строк (рамка дорожки субтитров)
        f = font(px)
        lines, cur = [], ""
        for w in text.split():
            c = (cur + " " + w).strip()
            if cur and tw(f, c) > 740:
                lines.append(cur)
                cur = w
            else:
                cur = c
        lines.append(cur)
        if len(lines) <= 2:
            break
    adv = round(px * 1.25)
    y0 = wy + WIN - 70 - adv * len(lines)
    return _save(text_layer([[(s, (255, 255, 255))] for s in lines], px, y0, 6), p, "субтитр", sub_box(wy))


def sub_box(wy: int) -> tuple:
    return (100, wy + WIN - 280, 980, wy + WIN - 16)


def tag_box(wy: int) -> tuple:
    return (100, wy + 20, 980, wy + 236)


@lru_cache(maxsize=None)
def blank(w: int, h: int) -> Path:
    p = WORK / "layers" / f"blank_{w}x{h}.png"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{time.time_ns()}.png")
        Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(tmp)
        try:
            tmp.replace(p)
        except (PermissionError, FileNotFoundError):
            tmp.unlink(missing_ok=True)
    return p


MEDAL = {3: (214, 140, 72), 2: (206, 214, 226), 1: (255, 204, 0)}


def tag_png(rank: int, name: str, wy: int, sc: float) -> Path:
    """Бирка места «3위 스텀블 가이즈» на плашке бронза/серебро/золото; sc — кадры «выпрыгивания»."""
    p = _lpath("tag", rank, name, wy, sc)
    if p.exists():
        return p
    px0 = 60 if rank > 1 else 68
    while tw(font(px0), f"{rank}위  {name}") > 640 and px0 > 36:
        px0 -= 2
    px = max(16, round(px0 * sc))
    f = font(px)
    s1, s2 = f"{rank}위", f"  {name}"
    tw1, twt = f.getlength(s1), f.getlength(s1 + s2)
    padx, pady = round(px * 0.55), round(px * 0.3)
    bw, bh = round(twt + 2 * padx), round(px * 1.2 + 2 * pady)
    cx, cy = W // 2, wy + 60 + round(px0 * 0.9)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((cx - bw // 2, cy - bh // 2 + 8, cx + bw // 2, cy + bh // 2 + 8), radius=bh // 2,
                                         fill=(0, 0, 0, 140))
    box = (max(0, cx - bw // 2 - 40), max(0, cy - bh // 2 - 30), min(W, cx + bw // 2 + 40), min(H, cy + bh // 2 + 50))
    img.paste(sh.crop(box).filter(ImageFilter.GaussianBlur(8)), box[:2])
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2), radius=bh // 2, fill=MEDAL[rank] + (255,),
                        outline=(20, 20, 24, 255), width=max(2, px // 14))
    x = cx - twt / 2
    ty = cy - bh // 2 + pady - round(px * 0.1)
    d.text((x, ty), s1, font=f, fill=(200, 20, 30, 255) if rank == 1 else (20, 20, 24, 255))
    d.text((x + tw1, ty), s2, font=f, fill=(20, 20, 24, 255))
    return _save(img, p, "бирка", tag_box(wy))


# ---------------- план ----------------
def total_len(vid: str) -> tuple[float, float]:
    """(пауза перед CTA, хвост) так, чтобы ролик был 25,3–34,9 с."""
    base = LEAD + vo_dur(vid) + vo_dur("1986_CTA")
    gap, tail = GAP, 0.5
    if base + gap + tail < 25.3:
        tail = 25.3 - base - gap
    if base + gap + tail > 34.9:
        gap, tail = 0.15, max(0.25, 34.9 - base - 0.15)
    return gap, tail


def trailer_pieces(rng: random.Random, game: str, n: int) -> list[dict]:
    """n кадров трейлера: куски внутри сцен (без склеек исходника), середина трейлера, без чёрных кадров."""
    sc = TSC[game]
    dur = sc["n"] / FPS
    cuts = [0.0] + sc["cuts"] + [dur]
    dark = sc["dark"]
    scenes = []
    for a, b in zip(cuts, cuts[1:]):
        for g0, g1 in GOOD[game]:
            a2, b2 = max(a + 0.12, g0), min(b - 0.12, g1, dur - 0.5)
            if b2 - a2 >= 0.9 and not any(a2 <= t <= b2 for t in dark):
                scenes.append((a2, b2))
    for _ in range(80):
        rng.shuffle(scenes)
        rem, out = n, []
        for a, b in scenes:
            u = int((b - a) * FPS)
            if u >= rem:
                out.append((a + rng.uniform(0, (b - a) - rem / FPS), rem))
                rem = 0
                break
            if u >= 30 and rem - u >= 30 and len(out) < 3:
                out.append((a, u))
                rem -= u
        if rem == 0:
            out.sort()
            px = str(GPX / f"{game}.mp4")
            return [dict(f=px, af=px, s=round(s, 3), n=k, game=game) for s, k in out]
    raise RuntimeError(f"{game}: не набрать {n} кадров из сцен")


def os_piece(rng: random.Random, pool: list, n: int, used: set) -> dict:
    cand = [x for x in pool if x[3] not in used and (x[2] - x[1]) * FPS >= n + 6]
    rng.shuffle(cand)
    for f, a, b, g in cand:
        t0 = B6.clean_t0(rng, f, a, b, n / FPS + 0.1)
        if t0 is not None:
            used.add(g)
            return dict(f=str(OSPX / f), af=str(OSSRC.get(f, OSPX / f)), s=t0, n=n)
    raise RuntimeError(f"OneState: нет куска на {n} кадров")


def variant(rng: random.Random, si: int) -> dict:
    vid, hook, g3, g2 = SCRIPTS[si]
    vd, cd = vo_dur(vid), vo_dur("1986_CTA")
    gap, tail = total_len(vid)
    nf = int(round((LEAD + vd + gap + cd + tail) * FPS))
    t3, t2, turn, t1 = rank_times(vid)
    f3, f2, fturn = (int(round((LEAD + t - 0.06) * FPS)) for t in (t3, t2, turn))
    used: set = set()
    shots = [dict(os_piece(rng, OS_INTRO, f3, used), kind="os")]
    shots += [dict(p, kind="tr") for p in trailer_pieces(rng, g3, f2 - f3)]
    shots += [dict(p, kind="tr") for p in trailer_pieces(rng, g2, fturn - f2)]
    rest = nf - fturn
    k = 4 if rest >= 16 * FPS else 3
    lens = [rest // k] * k
    lens[0] += rest - sum(lens)
    for L in lens:
        shots.append(dict(os_piece(rng, OS_MAIN, L, used), kind="os"))
    for s in shots:
        ay, ah = ACTIVE.get(s.get("game", ""), (0, 1080))
        z = rng.uniform(1.0, 1.15) if s["kind"] == "os" else rng.uniform(1.0, 1.1)
        side = int(min(1080 / z, ah)) // 2 * 2
        x0 = int(min(max((1920 - side) / 2 + rng.uniform(-240, 240), 60), 1860 - side)) // 2 * 2
        s["crop"] = (x0, (ay + (ah - side) // 2) // 2 * 2, side, side)
        s["zoom"] = round(1080 / side, 3)
        assert s["zoom"] <= 1.35
    assert sum(s["n"] for s in shots) == nf, (sum(s["n"] for s in shots), nf)
    return dict(si=si, vid=vid, hook=hook, g3=g3, g2=g2, nf=nf, gap=gap, wy=rng.choice(WYS), shots=shots,
                ranks=(int(round((LEAD + t3) * FPS)), int(round((LEAD + t2) * FPS)), int(round((LEAD + t1) * FPS)), fturn),
                cta0=int(round((LEAD + vd + gap) * FPS)), game_db=-26 + rng.uniform(-1.5, 1.5))


# ---------------- звук и рендер ----------------
_AC: dict = {}


def load_audio(path: Path, t0: float, dur: float) -> np.ndarray:
    """Звук файла целиком в память один раз на процесс (около 25 файлов на партию), кусок — срезом."""
    a = _AC.get(str(path))
    if a is None:
        a = _AC[str(path)] = I.load_audio(path)
    i0, k = max(0, int(round(t0 * SR))), int(round(dur * SR))
    out = a[i0:i0 + k]
    if len(out) < k:
        out = np.concatenate([out, np.zeros((k - len(out), 2), np.float32)])
    return out


@lru_cache(maxsize=None)
def vo_norm(vid: str) -> np.ndarray:
    a = I.load_audio(VO / f"{vid}.wav")
    return (a * 10 ** ((-14 - I.loud_db(a)) / 20)).astype(np.float32)


def lufs(x: np.ndarray) -> float:
    """Интегральная громкость BS.1770-4 (K-фильтр 48 кГц, блоки 400 мс, пороги −70 LUFS и −10 LU)."""
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def build_audio(v: dict, dest: Path) -> None:
    n = v["nf"] * SR // FPS
    out = np.zeros((n, 2), np.float32)
    for vid, t in ((v["vid"], LEAD), ("1986_CTA", v["cta0"] / FPS)):
        a = vo_norm(vid)
        k0 = int(t * SR)
        e = min(n, k0 + len(a))
        out[k0:e] += a[:e - k0]
    pos = 0
    for s in v["shots"]:
        m = s["n"] * SR // FPS
        g = load_audio(Path(s["af"]), s["s"], s["n"] / FPS)[:m].copy()
        if len(g) and I.loud_db(g) > -60:
            g = g * 10 ** ((v["game_db"] - I.loud_db(g)) / 20)
            fd = min(int(0.03 * SR), len(g) // 4)
            g[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
            g[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
            out[pos:pos + len(g)] += g[:n - pos]
        pos += m
    fo = int(0.35 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-12.8 - lufs(out)) / 20)                    # после мягкого ограничения и AAC ≈ −13,8 LUFS, true peak ≈ −2,2 dBTP (замер 28.11)
    c = 10 ** (-2.0 / 20)
    out = (c * np.tanh(out / c)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


def layers_of(v: dict) -> tuple[Path, list, list]:
    """Хук (весь ролик) + дорожка бирок + дорожка субтитров: [(с кадра, по кадр, png)]."""
    wy, nf = v["wy"], v["nf"]
    r3, r2, r1, fturn = v["ranks"]
    tags, subs = [], []
    for rank, name, a, b in ((3, KR[v["g3"]], r3, r2 - 1), (2, KR[v["g2"]], r2, fturn - 1), (1, "OneState", r1, nf)):
        for j, sc in enumerate(POP):
            tags.append((a + j, a + j if j < len(POP) - 1 else b, tag_png(rank, name, wy, sc)))
    for a, b, t in sub_chunks(aligned(v["vid"])):
        subs.append((int((LEAD + a) * FPS), int((LEAD + b) * FPS), sub_png(t, wy)))
    c0 = v["cta0"] / FPS
    for a, b, t in sub_chunks(aligned("1986_CTA")):
        subs.append((int((c0 + a) * FPS), min(nf, int((c0 + b) * FPS)), sub_png(t, wy)))
    return hook_png(tuple(v["hook"]), wy), tags, subs


def track(items: list, nf: int, box: tuple, dest: Path) -> None:
    """Дорожка слоёв одного размера как ffconcat из PNG: кадр меняется только на смене текста (а не 30 overlay
    на кадр). Смена — за полкадра до нужного кадра, чтобы округление времени не сдвигало на кадр позже."""
    bl = blank(box[2] - box[0], box[3] - box[1])
    ev, cur = [], 0
    for a, b, png in sorted(items, key=lambda x: x[0]):
        if a > cur:
            ev.append((cur, bl))
        ev.append((a, png))
        cur = max(cur, b + 1)
    if cur < nf:
        ev.append((cur, bl))
    lines = ["ffconcat version 1.0"]
    for i, (f0, png) in enumerate(ev):
        t0 = 0.0 if i == 0 else (f0 - 0.5) / FPS
        t1 = (ev[i + 1][0] - 0.5) / FPS if i + 1 < len(ev) else nf / FPS + 1.0
        lines += [f"file '{Path(png).as_posix()}'", f"duration {t1 - t0:.6f}"]
    lines.append(f"file '{Path(ev[-1][1]).as_posix()}'")
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


BW = 780
BH = round(252 * BW / 984 / 2) * 2


def banner_small() -> Path:
    """Баннер STATEDQVH, уменьшенный до окна, 30 к/с, с альфой — один раз (а не scale на каждом кадре ролика)."""
    p = WORK / f"banner_{BW}.mov"
    if not p.exists():
        tmp = p.with_suffix(".part.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(BANNER), "-vf", f"fps={FPS},scale={BW}:{BH}:flags=lanczos",
                        "-c:v", "qtrle", "-pix_fmt", "argb", "-an", str(tmp)], check=True)
        tmp.replace(p)
    return p


def prewarm(threads: int = 8) -> None:
    """Все слои (хуки, бирки, субтитры, CTA) для 9 сценариев × 3 положений окна + баннер — до сборок."""
    banner_small()
    import scipy.signal  # noqa: F401  (громкость BS.1770 — импорт один раз до потоков, ~5 с)
    jobs = []
    for vid, hook, g3, g2 in SCRIPTS:
        for wy in WYS:
            jobs.append((hook_png, (tuple(hook), wy)))
            for rank, name in ((3, KR[g3]), (2, KR[g2]), (1, "OneState")):
                for sc in POP:
                    jobs.append((tag_png, (rank, name, wy, sc)))
            for src in (vid, "1986_CTA"):
                for _, _, t in sub_chunks(aligned(src)):
                    jobs.append((sub_png, (t, wy)))
    jobs = list(dict.fromkeys(jobs))
    with ThreadPoolExecutor(threads) as ex:
        ps = list(ex.map(lambda j: j[0](*j[1]), jobs))
    for q in ps:
        xy(q)
    print(f"слоёв готово: {len(ps)}", flush=True)


def src_dup(v: dict, b: int) -> bool:
    """Повтор кадра, который есть в самом трейлере (мультфильм «двойками», 24→30) — не брак сборки."""
    pos = 0
    for s in v["shots"]:
        if pos <= b < pos + s["n"]:
            if s["kind"] != "tr":
                return False
            k = int(round(s["s"] * FPS)) + (b - pos)
            dd = set(TSC[s["game"]].get("dups", []))
            return bool({k - 1, k, k + 1} & dd)
        pos += s["n"]
    return False


# одно подключение к видеокарте на сборку (как build_skinive10): распаковщики кусков берут общее устройство,
# кадры всё равно идут в обычную память (нет -hwaccel_output_format)
SHARE_PRE = ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"]
SHARE_IN = ["-hwaccel", "cuda", "-hwaccel_device", "gpu"]


@lru_cache(maxsize=None)
def _probe(f: str) -> tuple:
    return G.probe(Path(f))


def gin(f: str, crop: tuple, out_h: int = WIN) -> list:
    """Как G.gpu_input (h264_cuvid: обрезка + масштаб в распаковщике, кадры в обычную память), но без ffprobe на
    каждый кусок — размеры исходников запоминаются на процесс."""
    codec, sw, sh = _probe(f)
    if codec != "h264":
        return G.gpu_input(Path(f), crop=crop, resize=(WIN, out_h))
    x, y, w, h = crop
    return ["-c:v", "h264_cuvid", "-crop", f"{y}x{sh - y - h}x{x}x{sw - x - w}", "-resize", f"{WIN}x{out_h}", "-i", f]


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    from core.gpu_slots import gpu_slot
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    ins, fc, labs = [], [], []
    for k, s in enumerate(v["shots"]):
        mb = MASK_BOTTOM.get(s.get("game", ""), 0)
        crop = tuple(s["crop"])
        if mb:                                   # низ кадра (подписи трейлера) не распаковываем: окно ниже — чёрное
            x, y, w, h = crop
            crop = (x, y, w, (h * (WIN - mb) // WIN) // 2 * 2)
        ins += [*SHARE_IN, "-ss", f"{s['s']:.3f}", "-t", f"{s['n'] / FPS + 0.4:.3f}", *gin(s["f"], crop, WIN - mb)]
        box = f",pad={WIN}:{WIN}:0:0:black" if mb else ""
        fc.append(f"[{k}:v]setpts=N/{FPS}/TB,setsar=1,tpad=stop_mode=clone:stop=6,trim=end_frame={s['n']},"
                  f"setpts=PTS-STARTPTS{box}[s{k}]")
        labs.append(f"[s{k}]")
    nf, wy = v["nf"], v["wy"]
    fc.append("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,setpts=N/{FPS}/TB,pad={W}:{H}:0:{wy}:black,setsar=1[o0]")
    li = len(labs)
    hook, tags, subs = layers_of(v)
    track(tags, nf, tag_box(wy), keep / "tags.txt")
    track(subs, nf, sub_box(wy), keep / "subs.txt")
    hx, hy = xy(hook)
    ins += ["-i", str(hook), "-f", "concat", "-safe", "0", "-i", str(keep / "tags.txt"),
            "-f", "concat", "-safe", "0", "-i", str(keep / "subs.txt")]
    tb, sb = tag_box(wy), sub_box(wy)
    fc.append(f"[{li}:v]format=yuva420p[hk];[o0][hk]overlay={hx}:{hy}[x0]")
    fc.append(f"[{li + 1}:v]format=yuva420p[tg];[x0][tg]overlay={tb[0]}:{tb[1]}:eof_action=repeat[x1]")
    fc.append(f"[{li + 2}:v]format=yuva420p[sb];[x1][sb]overlay={sb[0]}:{sb[1]}:eof_action=repeat[x2]")
    cur = "x2"
    # баннер STATEDQVH поверх идущего видео: с начала CTA до конца (петля 2,5 с), над субтитрами;
    # уменьшенная копия готовится один раз (prewarm), в ролик идёт только отрезок CTA
    bi = li + 3
    c0 = v["cta0"] - 6
    ins += ["-stream_loop", "-1", "-t", f"{(nf - c0) / FPS + 0.2:.3f}", "-i", str(banner_small())]
    fc.append(f"[{bi}:v]format=yuva420p,trim=end_frame={nf - c0},setpts=PTS-STARTPTS+{c0}/{FPS}/TB[bn]")
    fc.append(f"[{cur}][bn]overlay={(W - BW) // 2}:{wy + WIN - 250 - BH}:eof_action=pass:enable='gte(n,{c0})'[xb]")
    fc.append("[xb]format=nv12[v]")
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *SHARE_PRE, *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{bi + 1}:a", "-frames:v", str(nf), *G.NVENC, "-ar", str(SR),
           "-c:a", "aac", "-b:a", "160k", "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    # проверка готового: одна распаковка видеокартой сразу в 54×96 (число кадров + пустые/зелёные/фризы)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", "54x96", "-i", str(tmp), "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=300).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    if len(fr) != nf:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {len(fr)} из {nf}")
    bad = [b for b in G.bad_frames_arr(fr) if not src_dup(v, b)]
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:8]}")
    tmp.replace(dest)
    import shutil
    shutil.rmtree(keep, ignore_errors=True)


def test(only: list[int] | None = None) -> int:
    OUT_TEST.mkdir(parents=True, exist_ok=True)
    prewarm()
    idx = only or list(range(len(SCRIPTS)))

    def one(si):
        for k in range(4):
            try:
                v = variant(random.Random(f"1986-test-{si}-{k}"), si)
                dest = OUT_TEST / f"1986_t{si + 1}.mp4"
                t0 = time.time()
                render(v, dest)
                (WORK / f"test_t{si + 1}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
                print(dest.name, f"{v['nf'] / FPS:.1f} с, сборка {time.time() - t0:.0f} с", flush=True)
                return dest
            except Exception as e:  # noqa: BLE001
                print("повтор", si + 1, str(e)[-400:], flush=True)
    with ThreadPoolExecutor(3) as ex:
        res = [r for r in ex.map(one, idx) if r]
    from core.preflight import check_files
    print("preflight:", check_files(res, dur=(25.0, 35.0)) or "ок", flush=True)
    return 0


def qa() -> int:
    """Лист QA: по каждому тесту кадры 3위 / 2위 / 1위 / CTA с безопасной рамкой (draw_overlay)."""
    from core.safe_zones import draw_overlay
    rows = []
    for t in range(1, len(SCRIPTS) + 1):
        f = OUT_TEST / f"1986_t{t}.mp4"
        j = WORK / f"test_t{t}.json"
        if not f.exists() or not j.exists():
            continue
        v = json.loads(j.read_text(encoding="utf-8"))
        r3, r2, r1, _ = v["ranks"]
        ims = []
        for n in (r3 + 10, r2 + 10, r1 + 10, v["cta0"] + 75):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{n / FPS:.3f}", "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            im = draw_overlay(Image.frombytes("RGB", (W, H), raw).convert("RGBA"))
            ims.append(im.convert("RGB").resize((270, 480)))
        rows.append(ims)
    sheet_ = Image.new("RGB", (4 * 274, len(rows) * 484), (40, 40, 40))
    for r, ims in enumerate(rows):
        for c, im in enumerate(ims):
            sheet_.paste(im, (c * 274, r * 484))
    sheet_.save(OUT_TEST / "qa_1986.jpg", quality=85)
    print(OUT_TEST / "qa_1986.jpg", len(rows), "тестов", flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, c in (("TT", tt), ("YT", yt)) for i in range(c)]
    prewarm()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1986_os_top3.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"1986_onestate_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        si = (i + (4 if plat == "YT" else 0)) % len(SCRIPTS)
        for k in range(5):
            try:
                render(variant(random.Random(f"1986-{plat}-{i}-{k}"), si), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog("1986 OneState TOP 3: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", nargs="*", type=int)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--tt", type=int, default=250)
    ap.add_argument("--yt", type=int, default=250)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.prep:
        return prep()
    if a.test is not None:
        return test([n - 1 for n in a.test] or None)
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    if a.qa:
        return qa()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
