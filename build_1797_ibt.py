#!/usr/bin/env python3
"""1797 Idle Bank Tycoon — «wtf is this mobile game ad»: реакция креатора ночью в кровати + плашка → AI-драма IBT.
500 TT + 500 YT (ночь 23→24.11, юзер спит: «делай до утра»).

ТЗ (дословно): 9:16, фоном забавная музыка; первые 2–3 с — реакция креатора в шоке ночью в кровати (реф
vt.tiktok.com/ZSs8GdHqv — девушка в кровати в темноте, лицо снизу) + плашка текста, потом AI-драма Idle Bank Tycoon
(Dropbox: 4 эпизода FruitSoap + 3 «голубя»). Трендовый звук клиент добавит в TikTok сам. 7 текстов на плашку —
дословно; «strawberry is NOT innocent» — только под EP3 (TheMissingBag), «banana» — под эпизоды с бананом (EP1, EP3).

Ролик = реакция 2,5 с (75 кадров) + эпизод целиком (с игровым концом и «part 2? IDLE BANK TYCOON»).
  • Реакции: заготовки downloads/1797/proxy/r_*.mp4 (1080×1920 30 к/с) — UGC-хуки (библиотека хуков агентства),
    Veo-девушки (наши, skinive_emo; 24→30 к/с minterpolate) и Pexels; дневные — в «ночь»: лицо подсвечено экраном,
    фон в темноте (output/_work/1797/prep_1797.py). Окна подобраны глазами под настроение каждой плашки (REACT).
  • Плашка: белая, чёрный TikTok Sans Black (одобрено в Kolibri), над головой или под подбородком — лицо не
    закрываем; безопасная зона 9:16.
  • Драма: заготовка эпизода целиком, своё кадрирование на ролик (зум/сдвиг) — набор заранее посчитанных
    несхожих вариантов (output/_work/1797/drama_var_<эп>.json, cap_drama.py).
  • Звук: смешная музыка Pixabay noCID (matryoshka/music_funny) — на реакции громко, под драмой тише её речи.
Рецепт видеокарты (CLAUDE.md): cuvid crop/resize → кадры в памяти → concat + overlay → NVENC; проверка — одна
распаковка: bad_frames + покадровая сверка с заготовками + отпечатки (полоса 450–930, как check_uniq_allframes) →
приёмка ≤ 2 общих кадров на пару (40 бит, прямые и зеркальные) под общим замком двух машин.

  python build_1797_ibt.py --test 6
  python build_1797_ibt.py --tt 500 --yt 500 --jobs 4
  python farm_jobs.py run --hosts ttshop --copies 2 build_1797_ibt.py --tt 500 --yt 500 --jobs 1
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "1797"
W, H, FPS, SR = 1080, 1920, 30, 48000
NR = 75                                                     # реакция 2,5 с
PX = ROOT / "downloads" / "1797" / "proxy"
WORK = ROOT / "output" / "_work" / "1797"
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
FONT_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"
MUSIC = [ROOT / "downloads" / "matryoshka" / "music_funny" / f for f in
         ("bouncy_578469.mp3", "comedy_625697.mp3", "humor_634990.mp3", "quirky_616896.mp3", "turnitup_195069.mp3",
          "dustytrail_315882.mp3", "silly_wobble_goofy_578470.mp3")]
STRIP = (450, 930)                                          # полоса отпечатков (check_uniq_allframes по умолчанию)
DEC_MAX = 3

# ТЗ дословно, переносы по смыслу; настроение реакции; эпизоды
TEXTS = [
    (["not me watching this", "AI drama at 3am 😭😭😭"], "guilty", None),
    (["WAIT WHAT DID", "I JUST WATCH 😭"], "shock", None),
    (["i'm actually", "speechless"], "stunned", None),
    (["nah this plot twist", "is insane 💀"], "shock", None),
    (["somebody explain", "what just happened…."], "confused", None),
    (["guys i know it's 3am", "but strawberry is", "NOT innocent 😭"], "suspicious", ["EP3_TheMissingBag"]),
    (["not me developing", "feelings for banana at 2am ….", "i know IM NOT THE ONLY ONE"], "smitten",
     ["EP1_TheAudit", "EP3_TheMissingBag"]),
]
EPISODES = ["EP1_TheAudit", "EP2_ThePromotion", "EP3_TheMissingBag", "EP4_TheCousin", "Pigeon01_Auditor",
            "Pigeon02_BroVault", "Pigeon03_3am"]

# Окна реакций (заготовка, начало, с) — подобраны глазами по листам 0,25 с (output/_work/1797/rsheet_*.jpg):
# лицо по настроению плашки весь отрезок или реакция «нарастает» к нему с первых кадров (memory reaction-matches-text)
REACT = {
    "guilty": [("th28", 0.5), ("th28", 1.25), ("s_teal", 0.5), ("s_teal", 4.0), ("s_teal", 7.5), ("s_teal", 11.0),
               ("v_bed", 5.2), ("s_wake", 0.08), ("v_bed2", 0.2)],
    "shock": [("th190", 0.75), ("th69", 0.0), ("th69", 1.0), ("th63", 1.0), ("th279", 1.25), ("v_disb", 0.25),
              ("v_disb", 5.25), ("v_red", 0.5), ("v_bed", 1.6), ("v_blond", 1.25)],
    "stunned": [("th265", 0.75), ("th265", 1.25), ("th75", 0.0), ("th75", 1.25), ("th63", 0.0), ("il24", 1.25),
                ("s_wake", 0.08), ("v_bed", 2.1)],
    "confused": [("th227", 1.0), ("il10", 1.25), ("v_disb", 2.2), ("v_brun", 0.5)],
    "suspicious": [("th137", 1.0), ("th227", 1.25), ("v_play", 2.0)],
    "smitten": [("v_bed2", 2.0), ("v_bed2", 5.0), ("s_teal", 2.0), ("s_teal", 8.5), ("v_brun", 5.0), ("v_blond", 5.25),
                ("v_red2", 3.0), ("v_red", 4.25), ("v_play", 5.5)],
}
# настроения для плашки по порядку: сначала своё, при нехватке несхожих кадрирований — близкие по смыслу
MOODS_OF = {0: ["guilty", "stunned", "smitten"], 1: ["shock", "stunned"], 2: ["stunned", "shock"], 3: ["shock", "stunned"],
            4: ["confused", "stunned"], 5: ["suspicious", "shock", "stunned"], 6: ["smitten"]}
SCAN = WORK / "react_scan.json"
REACT_SRC = {                                               # заготовка → исходник (для лица из react_scan.json)
    **{f"th{n}": f"downloads\\gains_1645\\src\\Taryn Hall hook ({n}).mp4" for n in (137, 190, 227, 265, 279, 28, 63, 69, 75)},
    **{f"il{n}": f"downloads\\gains_1645\\src\\ilianniaangel hook ({n}).mp4" for n in (10, 17, 24)},
    "v_disb": "downloads\\skinive_emo\\flow\\zip2\\Woman_reacting_in_disbelief_dd5e1f2c.mp4",
    "v_red": "downloads\\skinive_emo\\flow\\zip2\\Woman_reacts_to_phone_screen_d628aebe.mp4",
    "v_bed": "downloads\\skinive_emo\\flow\\zip2\\Woman_reading_phone_in_bed_56f57248.mp4",
    "v_brun": "downloads\\skinive_emo\\flow\\zip2\\Woman_reading_phone_screen_reacting_184534e2.mp4",
    "v_play": "downloads\\skinive_emo\\flow\\zip3\\Woman_making_playful_facial_expr…_856ab771.mp4",
    "v_blond": "downloads\\skinive_emo\\flow\\zip3\\Woman_reacting_in_selfie_video_cd70ad75.mp4",
    "v_bed2": "downloads\\skinive_emo\\flow\\zip3\\Woman_reacting_playfully_in_bed_c2ec60f5.mp4",
    "v_red2": "downloads\\skinive_emo\\flow\\zip3\\Woman_smiling_for_selfie_video_30eb4603.mp4",
    "s_teal": "downloads\\1797\\stock\\p6598883.mp4",
    "s_wake": "downloads\\1797\\stock\\p31809591.mp4",
}

_FACE: dict = {}
_NFR: dict = {}


def nframes(path: Path) -> int:
    k = str(path)
    if k not in _NFR:
        f = path.with_suffix(".n")
        if f.exists():
            _NFR[k] = int(f.read_text())
        else:
            n = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                    "stream=nb_read_frames", "-of", "csv=p=0", str(path)], capture_output=True,
                                   text=True).stdout.strip())
            try:
                f.write_text(str(n))
            except OSError:
                pass
            _NFR[k] = n
    return _NFR[k]


def face_box(rname: str, t0: float) -> tuple[float, float, float, float]:
    """Рамка лица (доли кадра 9:16 заготовки) на окне реакции: объединение по кадрам окна (react_scan, 10 к/с).
    Заготовки — scale с обрезкой до 9:16: у Pexels/Veo исходник того же соотношения — доли совпадают."""
    if not _FACE:
        _FACE.update(json.loads(SCAN.read_text(encoding="utf-8")))
    d = _FACE.get(REACT_SRC[rname])
    if not d:
        return 0.3, 0.25, 0.7, 0.6
    i0, i1 = int(t0 * 10), int((t0 + NR / FPS) * 10) + 1
    b = [f["box"] for f in d["frames"][i0:i1] if f]
    if not b:
        b = [f["box"] for f in d["frames"] if f]
    b = np.clip(np.array(b), 0.009, 0.991)               # лицо у края кадра: рамка внутри кадра
    return float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].max()), float(b[:, 3].max())


# ---------------- текст ----------------
_EMO_RE = re.compile(r"([\U0001F300-\U0001FAFF☀-➿]️?)")


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BLACK), px)


def runs(s: str) -> list[tuple[bool, str]]:
    out, i = [], 0
    for m in _EMO_RE.finditer(s):
        if m.start() > i:
            out.append((False, s[i:m.start()]))
        out.append((True, m.group(0)))
        i = m.end()
    if i < len(s):
        out.append((False, s[i:]))
    return out


def emoji_img(e: str, px: int) -> Image.Image:
    cps = [f"{ord(c):x}" for c in e]
    for name in ("-".join(cps), "-".join(c for c in cps if c != "fe0f")):
        p = EMOJI / f"{name}.png"
        if p.exists():
            return Image.open(p).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    raise FileNotFoundError(f"нет эмодзи {cps}")


def line_w(f: ImageFont.FreeTypeFont, s: str) -> float:
    return sum(f.size * 1.1 if e else f.getlength(t) for e, t in runs(s))


def draw_line(img: Image.Image, cx: float, base: float, s: str, f: ImageFont.FreeTypeFont, fill) -> None:
    d = ImageDraw.Draw(img)
    px = f.size
    x = cx - line_w(f, s) / 2
    for e, t in runs(s):
        if e:
            img.alpha_composite(emoji_img(t, round(px * 1.0)), (round(x + px * 0.05), round(base - px * 0.84)))
            x += px * 1.1
        else:
            d.text((x, base), t, font=f, anchor="ls", fill=fill)
            x += f.getlength(t)


def plate_layer(lines: list[str], px: int) -> Image.Image:
    """Белая плашка с чёрным текстом (TikTok), обрезанная по себе: RGBA."""
    max_w = 760
    while px > 40 and max(line_w(font(px), ln) for ln in lines) > max_w:
        px -= 2
    f = font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.17)
    tw = max(line_w(f, ln) for ln in lines)
    th = adv * (len(lines) - 1) + asc + desc
    padx, pady, r = round(px * 0.55), round(px * 0.36), round(px * 0.42)
    bw, bh = round(tw + 2 * padx), round(th + 2 * pady)
    img = Image.new("RGBA", (bw + 40, bh + 50), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((20, 28, 20 + bw, 28 + bh), radius=r, fill=(0, 0, 0, 80))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(9)))
    ImageDraw.Draw(img).rounded_rectangle((20, 20, 20 + bw, 20 + bh), radius=r, fill=(255, 255, 255, 252))
    for i, ln in enumerate(lines):
        draw_line(img, 20 + bw / 2, 20 + pady + i * adv + asc - round(px * 0.04), ln, f, (14, 14, 14, 255))
    return img


def layer_cache_dir() -> Path:
    from core.farm_node import local_dir
    d = local_dir(WORK / "layer_cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


def plate_png(ti: int, px: int) -> tuple[Path, int, int]:
    import hashlib
    key = f"plate|v1|{ti}|{px}"
    h = hashlib.md5(key.encode("utf-8")).hexdigest()[:16]
    p = layer_cache_dir() / f"{h}.png"
    if not p.exists():
        im = plate_layer(TEXTS[ti][0], px)
        tmp = p.with_name(p.name + f".{os.getpid()}_{random.randrange(10 ** 6)}.png")
        im.save(tmp, compress_level=1)
        try:
            os.replace(tmp, p)
        except OSError:
            tmp.unlink(missing_ok=True)
    with Image.open(p) as im:
        return p, im.width, im.height


# ---------------- план ----------------
_VAR: dict = {}


def var_drama(ep: str) -> dict:
    """Планы эпизода и несхожие кадрирования каждого плана (output/_work/1797/variants_1797.py)."""
    if ep not in _VAR:
        z = np.load(WORK / f"var_d_{ep}.npz")
        shots = z["shots"]
        _VAR[ep] = dict(shots=[(int(a), int(b)) for a, b in shots], kinds=list(z["kinds"]),
                        cands=[z[f"c{i}"] for i in range(len(shots))],
                        conf=[np.unpackbits(z[f"x{i}"], axis=1)[:, :len(z[f"c{i}"])].astype(bool)
                              for i in range(len(shots))])
    return _VAR[ep]


def var_react(rname: str) -> dict:
    k = f"r:{rname}"
    if k not in _VAR:
        z = np.load(WORK / f"var_r_{rname}.npz")
        c = z["cand"]
        _VAR[k] = dict(cand=c, conf=np.unpackbits(z["conf"], axis=1)[:, :len(c)].astype(bool))
    return _VAR[k]


def crop_rect(z: float, cx: float, cy: float, sw: int = W, sh: int = H) -> tuple[int, int, int, int]:
    """Окно 9:16 в заготовке (sw×sh): зум z, центр (cx, cy) в долях; в пределах кадра; чётное."""
    w, h = sw / z, sh / z
    x = min(max(cx * sw - w / 2, 0), sw - w)
    y = min(max(cy * sh - h / 2, 0), sh - h)
    return G._even(x), G._even(y), G._even(w), G._even(h)


def place_plate(fb: tuple, rect: tuple, pw: int, ph: int) -> tuple[int, int] | None:
    """Плашка над головой или под подбородком (лицо в координатах ролика после кадрирования), в безопасной зоне."""
    x, y, w, h = rect
    sy = H / h
    fy0, fy1 = (fb[1] * H - y) * sy, (fb[3] * H - y) * sy
    px0 = (W - pw) // 2
    cands = []
    top = fy0 - 40 - ph                                     # над лбом (с запасом на волосы)
    if top >= 205:
        cands.append(int(min(top, 330)))
    low = fy1 + 40                                          # под подбородком
    if low + ph <= 1535:
        cands.append(int(max(low, 1000)))
    eye = fy0 + 0.40 * (fy1 - fy0)                          # лицо во весь кадр — плашка на лбу/волосах, глаза открыты
    if not cands and eye - 25 - ph >= 205:
        cands.append(int(205 + max(0, min(60, eye - 25 - ph - 205))))
    for ty in cands:
        box = (px0 + 20, ty + 20, px0 + pw - 20, ty + ph - 30)
        if not check_box(W, H, box):
            return px0, ty
    return None


def _pick(conf: np.ndarray, used: list, allowed: list, rng: random.Random) -> int:
    """Кандидат с наименьшим числом конфликтов с уже принятыми (0 — несхож со всеми)."""
    if not used:
        return rng.choice(allowed)
    u = np.array(used)
    al = np.array(allowed)
    cnt = conf[al][:, u].sum(1) + np.isin(al, u)
    m = cnt.min()
    return int(rng.choice([a for a, c in zip(allowed, cnt) if c == m]))


class NoCapacity(Exception):
    """Несхожих кусков/кадрирований больше нет — партия упирается в ёмкость исходника."""


CH_LO, CH_HI = 240, 450                                     # кусок драмы 8–15 с
# «strawberry» — куски EP3 со сценами клубники (кадры заготовки); «banana» — EP1 и EP3
STRAWBERRY = [(236, 310), (500, 620)]


def chunks_of(ep: str) -> list:
    """Куски: подряд идущие сюжетные планы (титр + сцены; без игры и финального титра) 8–15 с, от стыка до стыка."""
    V = var_drama(ep)
    ok_k = ("title", "normal", "game") if ep.startswith("Pigeon") else ("title", "normal")   # голубь: сюжет + его игра
    out = []
    for i in range(len(V["shots"])):
        if V["kinds"][i] not in ok_k or (ep.startswith("Pigeon") and i > 0):
            continue
        tot = 0
        for j in range(i, len(V["shots"])):
            if V["kinds"][j] not in ok_k:
                break
            tot += V["shots"][j][1] - V["shots"][j][0]
            if tot > CH_HI:
                break
            if tot >= CH_LO:
                out.append((i, j))
    return out


PART_CHUNKS = True
PART_MIN = 15                                               # от крайнего плана — не меньше 0,5 с


def part_chunks(ep: str, rng: random.Random) -> list:
    """Куски, начинающиеся/кончающиеся ВНУТРИ крайних планов (8–15 с): (i, j, начало, конец) в кадрах; по одному
    случайному варианту обрезки на пару планов i..j."""
    V = var_drama(ep)
    ok_k = ("title", "normal", "game") if ep.startswith("Pigeon") else ("title", "normal")
    sh, out = V["shots"], []
    for i in range(len(sh)):
        if V["kinds"][i] not in ok_k:
            continue
        for j in range(i, len(sh)):
            if V["kinds"][j] not in ok_k:
                break
            full = sh[j][1] - sh[i][0]
            if full - (sh[i][1] - sh[i][0] - PART_MIN) * (1 if j > i else 0) - (sh[j][1] - sh[j][0] - PART_MIN) > CH_HI:
                break
            if full < CH_LO:
                continue
            lo_a, hi_a = sh[i][0], (sh[i][1] - PART_MIN if j > i else sh[i][1] - CH_LO)
            for _t in range(6):
                a0 = rng.randint(lo_a, max(lo_a, hi_a))
                lo_b = max(a0 + CH_LO, sh[j][0] + PART_MIN if j > i else a0 + CH_LO)
                hi_b = min(a0 + CH_HI, sh[j][1])
                if lo_b > hi_b:
                    continue
                a1 = rng.randint(lo_b, hi_b)
                if (a0, a1) != (sh[i][0], sh[j][1]):
                    out.append((i, j, a0, a1))
                break
    return out


def free_state(ep: str, usage: dict) -> list:
    """Свободные кадрирования каждого плана: не совпадают ни с одним уже выданным на этом плане."""
    V = var_drama(ep)
    fr = []
    for si, X in enumerate(V["conf"]):
        f = np.ones(len(X), bool)
        for c in usage.get(f"sh:{ep}:{si}", []):
            f &= ~X[c]
            f[c] = False
        for c in usage.get(f"ban:{ep}:{si}", []):           # совпало с принятым по реальным отпечаткам
            f[c] = False
        fr.append(f)
    return fr


SOFT_MAX = 1                                                # выбор кадрирования: допустимо ≤ 1 совпавший отсчёт (каждый 2-й кадр)
BAN_MIN = 4                                                 # запрет кадрирования: ≥ 4 совпавших отсчёта с принятыми
PRE_STEP = 2                                                # прогноз при выборе кадрирования: каждый 2-й кадр
PRE_EVAL = 96                                               # сколько кадрирований плана проверить прогнозом


def _plate_pos(ti: int, px: int, fb: tuple, rect: tuple) -> tuple:
    pos, pp_path = None, None
    for p_ in (px, 50, 46):
        pp_path, pw, ph = plate_png(ti, p_)
        pos = place_plate(fb, rect, pw, ph)
        if pos:
            return p_, pp_path, pos
    return px, pp_path, ((W - pw) // 2, 230)


def plan(rng: random.Random, ti: int, usage: dict | None = None, chk=None) -> dict:
    """chk(h01 (N,512)) → (N,) bool «кадр совпал с принятым/собираемым» — тогда кадрирования выбираются по прогнозу."""
    lines, mood, eps = TEXTS[ti]
    usage = usage or {}
    pool = eps or list(EPISODES)
    feas = []
    for ep in pool:
        fr = free_state(ep, usage)
        V = var_drama(ep)
        for i, j in chunks_of(ep):
            if ti == 5:                                      # клубника в кадре куска
                a0, b0 = V["shots"][i][0], V["shots"][j][1]
                if not any(a0 < y and x < b0 for x, y in STRAWBERRY):
                    continue
            m = min(int(fr[q].sum()) for q in range(i, j + 1))
            if m > 0:
                feas.append((m, ep, i, j, fr, V["shots"][i][0], V["shots"][j][1]))
        if chk is not None and PART_CHUNKS:
            for i, j, a0, a1 in part_chunks(ep, rng):
                if ti == 5 and not any(a0 < y and x < a1 for x, y in STRAWBERRY):
                    continue
                mid = [int(fr[q].sum()) for q in range(i + 1, j)]
                m = min(mid) if mid else 40
                if m > 0:
                    feas.append((min(m, 40), ep, i, j, fr, a0, a1))
    if not feas:
        raise NoCapacity(f"текст {ti}: нет свободного куска")
    # случайно, но чаще просторные куски (параллельные сборки и вторая машина не берут один и тот же)
    pban, prban = [], []
    for _ct in range(12 if chk else 1):
        if not feas:
            break
        wts = [f[0] ** 2 for f in feas]
        fi = int(rng.choices(range(len(feas)), weights=wts)[0])
        _, ep, i, j, fr, a0, a1 = feas.pop(fi)
        V = var_drama(ep)
        dcrop = []
        for q in range(i, j + 1):
            part = (q == i and a0 > V["shots"][q][0]) or (q == j and a1 < V["shots"][q][1])
            if part:                                         # часть плана: матрица (весь план) не указ, решает прогноз
                bn_ = set(usage.get(f"ban:{ep}:{q}", []))
                cand = np.array([c for c in range(len(fr[q])) if c not in bn_ and c not in usage.get(f"sh:{ep}:{q}", [])])
            else:
                cand = np.nonzero(fr[q])[0]
            if not len(cand):
                break
            hurt = V["conf"][q][cand][:, fr[q]].sum(1)
            if chk is None:
                top = cand[np.argsort(hurt)[:8]]                 # из 8 «наименее вредных» — случайно
                dcrop.append(int(rng.choice(list(top))))
                continue
            order = list(cand[np.argsort(hurt + np.array([rng.random() for _ in cand]) * 0.5)][:PRE_EVAL])
            head = order[:24]
            rng.shuffle(head)
            order = head + order[24:]
            f0_, f1_ = max(V["shots"][q][0], a0), min(V["shots"][q][1], a1)
            frs = _frames(gray(f"d_{ep}"), np.arange(f0_, f1_, PRE_STEP))
            got, soft = None, []
            for b in range(0, len(order), 8):
                cs = order[b:b + 8]
                hh = hash01(np.concatenate([_cells_of(frs, crop_rect(*(float(v) for v in V["cands"][q][c])))
                                            for c in cs]))
                hb_, hp_ = chk(hh)
                nb_ = hb_.reshape(len(cs), len(frs)).sum(1)
                np_ = hp_.reshape(len(cs), len(frs)).any(1)
                pban += [[ep, q, int(c)] for c, x_ in zip(cs, nb_) if x_ >= BAN_MIN]
                zero = [int(c) for c, x_, y_ in zip(cs, nb_, np_) if x_ == 0 and not y_]
                soft += [(int(x_), int(c)) for c, x_, y_ in zip(cs, nb_, np_) if 0 < x_ <= SOFT_MAX and not y_]
                if zero:
                    got = rng.choice(zero)
                    break
            if got is None and soft:
                got = min(soft)[1]
            if got is None:
                break
            dcrop.append(got)
        if len(dcrop) == j - i + 1:
            break
    else:
        dcrop = []
    if len(dcrop) != j - i + 1:
        raise NoCapacity(f"текст {ti}: нет куска, несхожего по прогнозу", pban, prban)
    # реакция: окно под настроение, где ещё есть кадрирование без совпадений с принятыми (своё настроение первым)
    best_w = (1, None, None)
    for md in (MOODS_OF[ti] if chk is None else []):
        zero = []
        for rname_, t_ in REACT[md]:
            VR_ = var_react(rname_)
            ban_ = set(usage.get(f"rban:{rname_}", []))
            al = [k for k, c in enumerate(VR_["cand"]) if abs(float(c[0]) - t_) < 1e-3 and k not in ban_]
            if not al:
                continue
            used_ = [u[1] for u in usage.get(f"r:{rname_}", [])]
            if used_:
                cnt_ = VR_["conf"][np.array(al)][:, np.array(used_)].sum(1) + np.isin(np.array(al), np.array(used_))
                m_ = int(cnt_.min())
            else:
                m_ = 0
            if best_w[1] is None or m_ < best_w[0]:
                best_w = (m_, rname_, t_)
            if m_ == 0:
                zero.append((rname_, t_))
        if zero:
            best_w = (0, *rng.choice(zero))
            break
    px0 = rng.choice([54, 58, 62])
    if chk is not None:
        # окна под настроение (своё первым) → кадрирования без совпадений по матрице → прогноз против принятых
        pick = None
        for md in MOODS_OF[ti]:
            wins = list(REACT[md])
            rng.shuffle(wins)
            for rname_, t_ in wins:
                VR_ = var_react(rname_)
                ban_ = set(usage.get(f"rban:{rname_}", []))
                al = [k for k, c in enumerate(VR_["cand"]) if abs(float(c[0]) - t_) < 1e-3 and k not in ban_]
                if not al:
                    continue
                used_ = [u[1] for u in usage.get(f"r:{rname_}", [])]
                cnt_ = (VR_["conf"][np.array(al)][:, np.array(used_)].sum(1) + np.isin(np.array(al), np.array(used_))
                        if used_ else np.zeros(len(al), int))
                al = [a_ for a_, c_ in zip(al, cnt_) if c_ == 0]
                rng.shuffle(al)
                if not al:
                    continue
                k0_ = round(t_ * FPS)
                frs = _frames(gray(f"r_{rname_}"), np.arange(k0_, k0_ + NR, PRE_STEP))
                fb_ = face_box(rname_, t_)
                for b in range(0, min(len(al), 24), 8):
                    cs = al[b:b + 8]
                    cells, meta = [], []
                    for c in cs:
                        _, rz_, rcx_, rcy_ = (float(v) for v in VR_["cand"][c])
                        rect_ = crop_rect(rz_, rcx_, rcy_)
                        px_, pth_, pos_ = _plate_pos(ti, px0, fb_, rect_)
                        cells.append(_cells_of(frs, rect_, _plate_grid(ti, px_, int(pos_[0]), int(pos_[1]))))
                        meta.append((c, rz_, rcx_, rcy_, rect_, px_, pth_, pos_))
                    hb_, hp_ = chk(hash01(np.concatenate(cells)))
                    nb_ = hb_.reshape(len(cs), len(frs)).sum(1)
                    np_ = hp_.reshape(len(cs), len(frs)).any(1)
                    prban += [[rname_, int(c)] for c, x_ in zip(cs, nb_) if x_ >= BAN_MIN]
                    zero = [m_ for m_, x_, y_ in zip(meta, nb_, np_) if x_ == 0 and not y_]
                    if zero:
                        pick = (rname_, t_, zero[0])
                        break
                if pick:
                    break
            if pick:
                break
        if pick is None:
            raise NoCapacity(f"текст {ti}: нет реакции, несхожей по прогнозу", pban, prban)
        rname, t0, (ri, rz, rcx, rcy, rect, px, pp_path, pos) = pick
        VR = var_react(rname)
    else:
        if best_w[0] > 0:
            raise NoCapacity(f"текст {ti}: нет несхожей реакции")
        _, rname, t0 = best_w
        VR = var_react(rname)
        ban_r = set(usage.get(f"rban:{rname}", []))
        allowed = [k for k, c in enumerate(VR["cand"]) if abs(float(c[0]) - t0) < 1e-3 and k not in ban_r]
        used_r = [u[1] for u in usage.get(f"r:{rname}", [])]
        ri = _pick(VR["conf"], used_r, allowed, rng)
        _, rz, rcx, rcy = (float(v) for v in VR["cand"][ri])
        rect = crop_rect(rz, rcx, rcy)
        px, pp_path, pos = _plate_pos(ti, px0, face_box(rname, t0), rect)
    tr = rng.choice(MUSIC)
    f0, f1 = a0, a1
    out = dict(ti=ti, ep=ep, ci=i, cj=j, dcrop=dcrop, react=rname, rt=round(t0, 3), ri=int(ri), rz=round(rz, 4),
               rcx=round(rcx, 4), rcy=round(rcy, 4), rrect=list(rect), px=px, plate=str(pp_path), plx=int(pos[0]),
               ply=int(pos[1]), music=str(tr), m_frac=round(rng.random(), 3), d0=int(f0), nd=int(f1 - f0))
    if chk is not None:
        out["_pban"], out["_prban"] = pban, prban
    return out


# рамки, которые нельзя резать (доли кадра драмы) — как output/_work/1797/variants_1797.py
KEEP_CAP = (0.13, 0.60, 0.87, 0.745)                        # вшитые субтитры
KEEP_HEAD = (0.24, 0.13, 0.76, 0.42)                        # головы персонажей
KEEP_GAME_P = (0.10, 0.10, 0.90, 0.90)                      # игра голубей
TITLE_BOX = {"EP1_TheAudit": (0.03, 0.10, 0.97, 0.235), "EP2_ThePromotion": (0.04, 0.10, 0.96, 0.235),
             "EP3_TheMissingBag": (0.05, 0.12, 0.95, 0.225), "EP4_TheCousin": (0.08, 0.50, 0.92, 0.63),
             "Pigeon01_Auditor": (0.20, 0.53, 0.80, 0.635), "Pigeon02_BroVault": (0.11, 0.53, 0.89, 0.635),
             "Pigeon03_3am": (0.20, 0.125, 0.80, 0.225)}
B_ZMAX = 1.31                                               # зум внутри драмы (субтитры целиком)
B_SUB_MAX = 1560                                            # низ вшитых субтитров на экране — выше подписи/ника


def layout_b(rng: random.Random, ti: int, px: int) -> dict | None:
    """Вид B: плашка-заголовок сверху (та же, что на реакции), под ней драма шириной 0,72–0,9 кадра на чёрном."""
    _, pw, ph = plate_png(ti, px)
    yt = rng.randint(205, 245)
    for _ in range(30):
        sc = rng.uniform(0.72, 0.90)
        wd = G._even(W * sc)
        yd = G._even(yt + ph + rng.randint(28, 90))
        dh = G._even(min(1880 - yd, H * sc) - rng.randint(0, 80))
        if dh / sc < 0.70 * H:                               # при зуме 1 окно должно вместить головы и субтитры
            continue
        xd = G._even((W - wd) / 2 + rng.randint(-40, 40))
        return dict(s=round(wd / W, 5), wd=wd, dh=dh, xd=xd, yd=yd, tx=(W - pw) // 2, yt=yt)
    return None


def layout_c(rng: random.Random, ti: int, px: int) -> dict | None:
    """Вид C: драма на весь экран (1080×1920), плашка поверх снизу — чёрного нет."""
    _, pw, ph = plate_png(ti, px)
    yt = G._even(H - ph - rng.randint(60, 140))
    return dict(s=1.0, wd=W, dh=H, xd=0, yd=0, tx=(W - pw) // 2, yt=yt)


def crops_b(ep: str, q: int, lay: dict, rng: random.Random, n: int) -> list:
    """Окна драмы для плана q (пропорция wd:dh): зум 1–1,31, рамки «не резать» внутри, субтитры выше подписи."""
    V = var_drama(ep)
    kind = V["kinds"][q]
    if kind == "game":
        boxes = [KEEP_GAME_P]
    elif kind == "title":
        boxes = [KEEP_CAP, KEEP_HEAD, TITLE_BOX[ep]]
    else:
        boxes = [KEEP_CAP, KEEP_HEAD]
    sc, wd, dh = lay["wd"] / W, lay["wd"], lay["dh"]
    zmin = max(1.0, dh / (sc * H))
    out, m = [], 0.012
    for _ in range(n * 60):
        if len(out) >= n or zmin > B_ZMAX:
            break
        z = rng.uniform(zmin, B_ZMAX)
        wf, hf = 1 / z, dh / (sc * z) / H
        if hf > 1:
            continue
        cx, cy = rng.uniform(wf / 2, 1 - wf / 2), rng.uniform(hf / 2, 1 - hf / 2)
        x0, y0 = cx - wf / 2, cy - hf / 2
        if not all(x0 <= b[0] - m and x0 + wf >= b[2] + m and y0 <= b[1] - m and y0 + hf >= b[3] + m for b in boxes):
            continue
        if kind != "game" and lay["yd"] + (KEEP_CAP[3] - y0) * H * (wd / (wf * W)) > B_SUB_MAX:
            continue
        w_, h_ = G._even(wf * W), G._even(hf * H)
        x_, y_ = min(G._even(x0 * W), W - w_), min(G._even(y0 * H), H - h_)
        out.append((x_, y_, w_, h_))
    return out


def _cells_b(frs: np.ndarray, rect: tuple, lay: dict, plate: tuple | None) -> np.ndarray:
    """Клетки полосы 450–930 кадра вида B: драма (окно rect заготовки) в прямоугольнике lay, вокруг чёрное."""
    import cv2
    x, y, w, h = rect
    oy = STRIP[0] + (np.arange(64) + 0.5) * (STRIP[1] - STRIP[0]) / 64
    ox = (np.arange(136) + 0.5) * W / 136
    sy = (y + (oy - lay["yd"]) * h / lay["dh"]) / 4 - 0.5
    sx = (x + (ox - lay["xd"]) * w / lay["wd"]) / 4 - 0.5
    sy[(oy < lay["yd"]) | (oy >= lay["yd"] + lay["dh"])] = -1000
    sx[(ox < lay["xd"]) | (ox >= lay["xd"] + lay["wd"])] = -1000
    mx, my = np.meshgrid(sx.astype(np.float32), sy.astype(np.float32))
    out = np.empty((len(frs), 16, 17), np.float32)
    for i in range(len(frs)):
        s_ = cv2.remap(frs[i], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=16)
        if plate is not None:
            s_ = s_ * (1 - plate[1]) + plate[0] * plate[1]
        out[i] = s_.reshape(16, 4, 17, 8).mean((1, 3))
    return out


def _react_choose(rng: random.Random, ti: int, usage: dict, chk, prban: list, px0: int):
    """Реакция по настроению текста (своё первым): кадрирование без совпадений по матрице и по прогнозу."""
    for md in MOODS_OF[ti]:
        wins = list(REACT[md])
        rng.shuffle(wins)
        for rname_, t_ in wins:
            VR_ = var_react(rname_)
            ban_ = set(usage.get(f"rban:{rname_}", []))
            al = [k for k, c in enumerate(VR_["cand"]) if abs(float(c[0]) - t_) < 1e-3 and k not in ban_]
            if not al:
                continue
            used_ = [u[1] for u in usage.get(f"r:{rname_}", [])]
            cnt_ = (VR_["conf"][np.array(al)][:, np.array(used_)].sum(1) + np.isin(np.array(al), np.array(used_))
                    if used_ else np.zeros(len(al), int))
            al = [a_ for a_, c_ in zip(al, cnt_) if c_ == 0]
            rng.shuffle(al)
            if not al:
                continue
            k0_ = round(t_ * FPS)
            frs = _frames(gray(f"r_{rname_}"), np.arange(k0_, k0_ + NR, PRE_STEP))
            fb_ = face_box(rname_, t_)
            for b in range(0, min(len(al), 24), 8):
                cs = al[b:b + 8]
                cells, meta = [], []
                for c in cs:
                    _, rz_, rcx_, rcy_ = (float(v) for v in VR_["cand"][c])
                    rect_ = crop_rect(rz_, rcx_, rcy_)
                    px_, pth_, pos_ = _plate_pos(ti, px0, fb_, rect_)
                    cells.append(_cells_of(frs, rect_, _plate_grid(ti, px_, int(pos_[0]), int(pos_[1]))))
                    meta.append((c, rz_, rcx_, rcy_, rect_, px_, pth_, pos_))
                hb_, hp_ = chk(hash01(np.concatenate(cells)))
                nb_ = hb_.reshape(len(cs), len(frs)).sum(1)
                np_ = hp_.reshape(len(cs), len(frs)).any(1)
                prban += [[rname_, int(c)] for c, x_ in zip(cs, nb_) if x_ >= BAN_MIN]
                zero = [m_ for m_, x_, y_ in zip(meta, nb_, np_) if x_ == 0 and not y_]
                if zero:
                    return rname_, t_, rng.choice(zero)
    return None


def plan_c(rng: random.Random, ti: int, usage: dict | None = None, chk=None) -> dict:
    """Вид C: то же, что plan_b, но layout_c (драма на весь экран сверху, плашка снизу)."""
    lines, mood, eps = TEXTS[ti]
    usage = usage or {}
    if chk is None:
        chk = lambda h: (np.zeros(len(h), bool), np.zeros(len(h), bool))  # noqa: E731
    pool = eps or list(EPISODES)
    by_ep = {}
    for ep in pool:
        V = var_drama(ep)
        lst = [(i, j, V["shots"][i][0], V["shots"][j][1]) for i, j in chunks_of(ep)] + part_chunks(ep, rng)
        if ti == 5:
            lst = [c for c in lst if any(c[2] < y and x < c[3] for x, y in STRAWBERRY)]
        if lst:
            by_ep[ep] = lst
    if not by_ep:
        raise NoCapacity(f"текст {ti}: нет куска")
    pban, prban = [], []
    # Look C: без реакции — выбираем px напрямую, плашка без лица
    px = rng.choice([54, 58, 62])
    pp_path, _, _ = plate_png(ti, px)
    dcrop, lay = [], None
    for _ct in range(10):
        ep = rng.choice(sorted(by_ep))
        i, j, a0, a1 = rng.choice(by_ep[ep])
        lay = layout_c(rng, ti, px)
        if lay is None:
            continue
        plg = _plate_grid(ti, px, lay["tx"], lay["yt"])
        V = var_drama(ep)
        dcrop = []
        for q in range(i, j + 1):
            f0_, f1_ = max(V["shots"][q][0], a0), min(V["shots"][q][1], a1)
            frs = _frames(gray(f"d_{ep}"), np.arange(f0_, f1_, PRE_STEP))
            cands = crops_b(ep, q, lay, rng, 48)
            got, soft = None, []
            for b in range(0, len(cands), 8):
                cs = cands[b:b + 8]
                hb_, hp_ = chk(hash01(np.concatenate([_cells_b(frs, r_, lay, plg) for r_ in cs])))
                nb_ = hb_.reshape(len(cs), len(frs)).sum(1)
                np_ = hp_.reshape(len(cs), len(frs)).any(1)
                zero = [r_ for r_, x_, y_ in zip(cs, nb_, np_) if x_ == 0 and not y_]
                soft += [(int(x_), r_) for r_, x_, y_ in zip(cs, nb_, np_) if 0 < x_ <= SOFT_MAX and not y_]
                if zero:
                    got = rng.choice(zero)
                    break
            if got is None and soft:
                got = min(soft)[1]
            if got is None:
                break
            dcrop.append([int(v) for v in got])
        if len(dcrop) == j - i + 1:
            break
    else:
        dcrop = []
    if not dcrop or len(dcrop) != j - i + 1:
        raise NoCapacity(f"текст {ti}: нет куска вида C, несхожего по прогнозу", pban, prban)
    # Look C: только драма — реакцию из плана убираем (react нет, видос без лица)
    return dict(look="C", ti=ti, ep=ep, ci=i, cj=j, dcrop=dcrop, lay=lay, px=px, plate=str(pp_path),
                tx=lay["tx"], yt=lay["yt"], music=str(rng.choice(MUSIC)), m_frac=round(rng.random(), 3),
                d0=int(a0), nd=int(a1 - a0), _pban=pban, _prban=prban)


def plan_b(rng: random.Random, ti: int, usage: dict | None = None, chk=None) -> dict:
    """Вид B: реакция 2,5 с с плашкой → плашка остаётся заголовком сверху на чёрном, кусок драмы 8–15 с ниже."""
    lines, mood, eps = TEXTS[ti]
    usage = usage or {}
    if chk is None:
        chk = lambda h: (np.zeros(len(h), bool), np.zeros(len(h), bool))  # noqa: E731
    pool = eps or list(EPISODES)
    by_ep = {}
    for ep in pool:
        V = var_drama(ep)
        lst = [(i, j, V["shots"][i][0], V["shots"][j][1]) for i, j in chunks_of(ep)] + part_chunks(ep, rng)
        if ti == 5:
            lst = [c for c in lst if any(c[2] < y and x < c[3] for x, y in STRAWBERRY)]
        if lst:
            by_ep[ep] = lst
    if not by_ep:
        raise NoCapacity(f"текст {ti}: нет куска")
    pban, prban = [], []
    rc = _react_choose(rng, ti, usage, chk, prban, rng.choice([54, 58, 62]))
    if rc is None:
        raise NoCapacity(f"текст {ti}: нет реакции, несхожей по прогнозу", pban, prban)
    rname, t0, (ri, rz, rcx, rcy, rect, px, pp_path, pos) = rc
    dcrop, lay = [], None
    for _ct in range(10):
        ep = rng.choice(sorted(by_ep))
        i, j, a0, a1 = rng.choice(by_ep[ep])
        lay = layout_b(rng, ti, px)
        if lay is None:
            continue
        plg = _plate_grid(ti, px, lay["tx"], lay["yt"])
        V = var_drama(ep)
        dcrop = []
        for q in range(i, j + 1):
            f0_, f1_ = max(V["shots"][q][0], a0), min(V["shots"][q][1], a1)
            frs = _frames(gray(f"d_{ep}"), np.arange(f0_, f1_, PRE_STEP))
            cands = crops_b(ep, q, lay, rng, 48)
            got, soft = None, []
            for b in range(0, len(cands), 8):
                cs = cands[b:b + 8]
                hb_, hp_ = chk(hash01(np.concatenate([_cells_b(frs, r_, lay, plg) for r_ in cs])))
                nb_ = hb_.reshape(len(cs), len(frs)).sum(1)
                np_ = hp_.reshape(len(cs), len(frs)).any(1)
                zero = [r_ for r_, x_, y_ in zip(cs, nb_, np_) if x_ == 0 and not y_]
                soft += [(int(x_), r_) for r_, x_, y_ in zip(cs, nb_, np_) if 0 < x_ <= SOFT_MAX and not y_]
                if zero:
                    got = rng.choice(zero)
                    break
            if got is None and soft:
                got = min(soft)[1]
            if got is None:
                break
            dcrop.append([int(v) for v in got])
        if len(dcrop) == j - i + 1:
            break
    else:
        dcrop = []
    if not dcrop or len(dcrop) != j - i + 1:
        raise NoCapacity(f"текст {ti}: нет куска вида B, несхожего по прогнозу", pban, prban)
    return dict(look="B", ti=ti, ep=ep, ci=i, cj=j, dcrop=dcrop, lay=lay, react=rname, rt=round(t0, 3), ri=int(ri),
                rz=round(rz, 4), rcx=round(rcx, 4), rcy=round(rcy, 4), rrect=list(rect), px=px, plate=str(pp_path),
                plx=int(pos[0]), ply=int(pos[1]), music=str(rng.choice(MUSIC)), m_frac=round(rng.random(), 3),
                d0=int(a0), nd=int(a1 - a0), _pban=pban, _prban=prban)


def drama_shots(pp: dict) -> list:
    """Планы куска: (от, до) в кадрах КУСКА (от его начала) и окно кадрирования."""
    V = var_drama(pp["ep"])
    out = []
    a0, a1 = pp["d0"], pp["d0"] + pp["nd"]
    for q, ci in zip(range(pp["ci"], pp["cj"] + 1), pp["dcrop"]):
        f0, f1 = max(V["shots"][q][0], a0), min(V["shots"][q][1], a1)
        if pp.get("look") in ("B", "C"):                      # виды B/C: окно заготовки записано в плане
            out.append((f0 - a0, f1 - a0, tuple(int(v) for v in ci)))
            continue
        z, cx, cy = (float(v) for v in V["cands"][q][ci])
        out.append((f0 - a0, f1 - a0, crop_rect(z, cx, cy)))
    return out


# ---------------- звук ----------------
_ACACHE: dict = {}


def load_audio(path: Path, t0: float = 0.0, dur: float | None = None) -> np.ndarray:
    a = _ACACHE.get(str(path))
    if a is None:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le",
                              "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
        if len(_ACACHE) > 30:
            _ACACHE.pop(next(iter(_ACACHE)))
        _ACACHE[str(path)] = a
    i0 = max(0, int(round(t0 * SR)))
    i1 = len(a) if dur is None else i0 + int(round(dur * SR))
    out = a[i0:i1].copy()
    if dur is not None and len(out) < int(round(dur * SR)):
        out = np.concatenate([out, np.zeros((int(round(dur * SR)) - len(out), 2), np.float32)])
    return out


def loud_db(a: np.ndarray) -> float:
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


def build_audio_c(pp: dict, dest: Path) -> None:
    """Look C (только драма): звук эпизода + музыка тише на 12 дБ, NR секций нет."""
    nd = pp["nd"] * SR // FPS
    dr = load_audio(PX / f"d_{pp['ep']}.wav", pp["d0"] / FPS, pp["nd"] / FPS)[:nd]
    fd = min(int(0.05 * SR), len(dr) // 4)
    dr[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
    dr[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
    dl = loud_db(dr)
    if dl > -60:
        dr *= 10 ** ((-16.0 - dl) / 20)
    mus_all = load_audio(Path(pp["music"]))
    dur = nd / SR
    span = max(0.0, len(mus_all) / SR - dur - 1.0)
    ss = 0.5 + span * pp["m_frac"] if span > 0 else 0.0
    mu = load_audio(Path(pp["music"]), ss, dur)[:nd]
    if len(mu) < nd:
        mu = np.concatenate([mu, load_audio(Path(pp["music"]), 0.5, dur)])[:nd]
    mu *= 10 ** ((-28.0 - loud_db(mu)) / 20)
    fo = int(1.2 * SR)
    mu[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    mix = mu + dr[:len(mu)]
    mix *= 10 ** ((-15.0 - loud_db(mix)) / 20)
    mix = (0.86 * np.tanh(mix / 0.86)).astype(np.float32)
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


def build_audio(pp: dict, dest: Path) -> None:
    """Реакция — музыка громко (без звука клипа); драма — её звук (речь, музыка эпизода) + наша музыка тише на 12 дБ."""
    nr = NR * SR // FPS
    nd = pp["nd"] * SR // FPS
    n = nr + nd
    dr = load_audio(PX / f"d_{pp['ep']}.wav", pp["d0"] / FPS, pp["nd"] / FPS)[:nd]
    fd = min(int(0.05 * SR), len(dr) // 4)                 # стыки куска — без щелчков
    dr[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
    dr[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
    dl = loud_db(dr)
    if dl > -60:
        dr *= 10 ** ((-16.0 - dl) / 20)
    mus_all = load_audio(Path(pp["music"]))
    dur = n / SR
    span = max(0.0, len(mus_all) / SR - dur - 1.0)
    ss = 0.5 + span * pp["m_frac"] if span > 0 else 0.0
    mu = load_audio(Path(pp["music"]), ss, dur)[:n]
    if len(mu) < n:                                       # трек короче ролика — по кругу
        mu = np.concatenate([mu, load_audio(Path(pp["music"]), 0.5, dur)])[:n]
    mu *= 10 ** ((-17.0 - loud_db(mu)) / 20)
    g = np.ones(n, np.float32)                             # огибающая музыки: реакция 1.0 → драма −12 дБ
    k0 = nr - int(0.15 * SR)
    g[k0:] = 10 ** (-12 / 20)
    ramp = int(0.3 * SR)
    g[k0:k0 + ramp] = np.linspace(1.0, 10 ** (-12 / 20), ramp)
    fo = int(1.2 * SR)
    g[-fo:] *= np.linspace(1, 0, fo)
    mix = mu * g[:, None]
    mix[nr:nr + len(dr)] += dr
    mix *= 10 ** ((-15.0 - loud_db(mix)) / 20)
    mix = (0.86 * np.tanh(mix / 0.86)).astype(np.float32)
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
class dec_slots:
    """Межпроцессный счётчик распаковок cuvid этого сборщика (файлы-замки)."""

    def __init__(self, k: int):
        self.k, self.fh = min(k, DEC_MAX), []

    def __enter__(self):
        if G.HW_MODE != "nvidia" or self.k <= 0:
            return self
        import msvcrt
        from core.farm_node import local_dir
        d = local_dir(WORK / "_dec_slots")
        d.mkdir(parents=True, exist_ok=True)
        while True:
            got = []
            for i in range(DEC_MAX):
                f = open(d / f"s{i}.lock", "a+")
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    got.append(f)
                except OSError:
                    f.close()
                if len(got) == self.k:
                    self.fh = got
                    return self
            for f in got:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                finally:
                    f.close()
            time.sleep(0.15 + random.random() * 0.3)

    def __exit__(self, *a):
        import msvcrt
        for f in self.fh:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            f.close()
        self.fh = []
        return False


def _render_c(pp: dict, dest: Path, keep: Path) -> None:
    """Look C: только драма (W×H), плашка снизу, без реакции."""
    keep.mkdir(parents=True, exist_ok=True)
    build_audio_c(pp, keep / "a.wav")
    dsrc = PX / f"d_{pp['ep']}.mp4"
    lay = pp["lay"]
    nd = pp["nd"]
    shots = drama_shots(pp)
    n_gpu = 0
    if G.HW_MODE == "nvidia":
        ins = ["-ss", f"{max(0.0, (pp['d0'] - 0.5) / FPS):.4f}", "-t", f"{(nd + 6) / FPS:.4f}", *G.gpu_input(dsrc)]
        n_gpu = 1
        pre_d = ""
    else:
        ins = ["-ss", f"{max(0.0, (pp['d0'] - 0.5) / FPS):.4f}", "-t", f"{(nd + 6) / FPS:.4f}", "-i", str(dsrc)]
        pre_d = ""
    ins += ["-i", str(keep / "a.wav"), "-i", pp["plate"]]
    fc = [f"[0:v]{pre_d}setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop=4,split={len(shots)}"
          + "".join(f"[ds{i}]" for i in range(len(shots)))]
    for i, (f0, f1, (x, y, w, h)) in enumerate(shots):
        fc.append(f"[ds{i}]trim=start_frame={f0}:end_frame={f1},setpts=PTS-STARTPTS,crop={w}:{h}:{x}:{y},"
                  f"scale={lay['wd']}:{lay['dh']}:flags=bilinear,setsar=1,"
                  f"pad={W}:{H}:{lay['xd']}:{lay['yd']}:black,format=yuv420p[dd{i}]")
    fc.append("".join(f"[dd{i}]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[dc]")
    fc.append(f"[2:v]format=rgba[plt];[dc][plt]overlay={lay['tx']}:{lay['yt']},format=yuv420p,setpts=N/{FPS}/TB[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    nf = nd
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", "1:a", "-frames:v", str(nf), *G.NVENC,
           "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with dec_slots(n_gpu), gpu_slot():
        import subprocess as _sp
        r = _sp.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])


def render(pp: dict, dest: Path, keep: Path) -> Path:
    """Реакция: cuvid режет окно → кадры в памяти + плашка; драма: распаковка целиком (в память) → каждый план
    trim + своё окно crop/scale → concat; NVENC (CLAUDE.md)."""
    if pp.get("look") == "C":
        return _render_c(pp, dest, keep)
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(pp, keep / "a.wav")
    rsrc = PX / f"r_{pp['react']}.mp4"
    dsrc = PX / f"d_{pp['ep']}.mp4"
    k0 = round(pp["rt"] * FPS)
    ins, n_gpu = [], 0
    if G.HW_MODE == "nvidia":
        ins += ["-ss", f"{max(0.0, (k0 - 0.5) / FPS):.4f}", "-t", f"{(NR + 6) / FPS:.4f}",
                *G.gpu_input(rsrc, crop=pp["rrect"], resize=(W, H))]
        ins += ["-ss", f"{max(0.0, (pp['d0'] - 0.5) / FPS):.4f}", "-t", f"{(pp['nd'] + 6) / FPS:.4f}", *G.gpu_input(dsrc)]
        n_gpu = 2
        pre_r = ""
    else:
        x, y, w, h = pp["rrect"]
        ins += ["-ss", f"{max(0.0, (k0 - 0.5) / FPS):.4f}", "-t", f"{(NR + 6) / FPS:.4f}", "-i", str(rsrc)]
        ins += ["-ss", f"{max(0.0, (pp['d0'] - 0.5) / FPS):.4f}", "-t", f"{(pp['nd'] + 6) / FPS:.4f}", "-i", str(dsrc)]
        pre_r = f"crop={w}:{h}:{x}:{y},scale={W}:{H}:flags=bicubic,"
    nd = pp["nd"]
    ins += ["-i", str(keep / "a.wav"), "-i", pp["plate"]]
    shots = drama_shots(pp)
    fc = [f"[0:v]{pre_r}setpts=PTS-STARTPTS,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop=4,trim=end_frame={NR},"
          f"setpts=PTS-STARTPTS[r0]",
          (f"[3:v]format=rgba,split=2[pl][plt];[r0][pl]overlay={pp['plx']}:{pp['ply']},format=yuv420p[r]"
           if pp.get("look") == "B" else f"[3:v]format=rgba[pl];[r0][pl]overlay={pp['plx']}:{pp['ply']},format=yuv420p[r]"),
          f"[1:v]setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop=4,split={len(shots)}"
          + "".join(f"[ds{i}]" for i in range(len(shots)))]
    if pp.get("look") in ("B", "C"):
        lay = pp["lay"]
        for i, (f0, f1, (x, y, w, h)) in enumerate(shots):
            fc.append(f"[ds{i}]trim=start_frame={f0}:end_frame={f1},setpts=PTS-STARTPTS,crop={w}:{h}:{x}:{y},"
                      f"scale={lay['wd']}:{lay['dh']}:flags=bilinear,setsar=1,"
                      f"pad={W}:{H}:{lay['xd']}:{lay['yd']}:black,format=yuv420p[dd{i}]")
        fc.append("".join(f"[dd{i}]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[dc]")
        fc.append(f"[dc][plt]overlay={lay['tx']}:{lay['yt']},format=yuv420p[dt]")
        fc.append(f"[r][dt]concat=n=2:v=1:a=0,setpts=N/{FPS}/TB,format=yuv420p[v]")
    else:
        for i, (f0, f1, (x, y, w, h)) in enumerate(shots):
            fc.append(f"[ds{i}]trim=start_frame={f0}:end_frame={f1},setpts=PTS-STARTPTS,crop={w}:{h}:{x}:{y},"
                      f"scale={W}:{H}:flags=bilinear,setsar=1,format=yuv420p[dd{i}]")
        fc.append("[r]" + "".join(f"[dd{i}]" for i in range(len(shots)))
                  + f"concat=n={len(shots) + 1}:v=1:a=0,setpts=N/{FPS}/TB,format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    nf = NR + nd
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", "2:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with dec_slots(n_gpu), gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return dest


# ---------------- проверка: одна распаковка готового ----------------
QW, QH = W // 4, H // 4
B8W, B8H = W // 8, H // 8


def decode_checks(path: Path, keep: Path, nf: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ОДНА распаковка: кадр серым 135×240 (сверка), RGB 54×96 (bad_frames), полоса 450–930 → 17×16 (отпечатки)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    s0, s1 = STRIP[0] // 4, STRIP[1] // 4
    with dec_slots(1):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path, resize=(QW, QH)), "-filter_complex",
                        f"[0:v]split=3[a][b][c];[a]scale={B8W}:{B8H}:flags=area,format=gray[g];[b]scale=54:96,"
                        f"format=rgb24[r];[c]crop={QW}:{s1 - s0}:0:{s0},scale=17:16:flags=area,format=gray[h]",
                        "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                        "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True, timeout=600)
    return (np.fromfile(g, np.uint8).reshape(-1, B8H, B8W).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


_GC: dict = {}


def gray(name: str) -> np.ndarray:
    if name not in _GC:
        _GC[name] = np.load(PX / f"g_{name}.npy", mmap_mode="r")
    return _GC[name]


def _ref_frame(a: np.ndarray, k: int, rect: tuple) -> np.ndarray:
    import cv2
    x, y, w, h = (v // 4 for v in rect)
    return cv2.resize(np.asarray(a[k, y:y + h, x:x + w], np.float32), (B8W, B8H), interpolation=cv2.INTER_AREA)


def reference(pp: dict, keep: Path) -> tuple:
    """Эталон кадров (135×240 серым) из кэша заготовок 1/4: реакция с запасом 3 кадра, драма — по планам."""
    da = gray(f"d_{pp['ep']}")
    if pp.get("look") == "C":
        rr = np.empty((0, B8H, B8W), np.float32)
        pp["_pre"] = 0
    else:
        k0 = round(pp["rt"] * FPS)
        pre = min(3, k0)
        ra = gray(f"r_{pp['react']}")
        rr = np.array([_ref_frame(ra, min(k, len(ra) - 1), pp["rrect"]) for k in range(k0 - pre, k0 + NR + 4)])
        pp["_pre"] = pre
    sh = drama_shots(pp)
    shot_of = np.zeros(pp["nd"] + 4, int)
    for i, (f0, f1, _) in enumerate(sh):
        shot_of[f0:f1] = i
    shot_of[sh[-1][1]:] = len(sh) - 1
    d0 = pp["d0"]
    if pp.get("look") in ("B", "C"):
        import cv2
        lay = pp["lay"]
        bx0, by0 = round(lay["xd"] / 8), round(lay["yd"] / 8)
        bx1, by1 = min(B8W, round((lay["xd"] + lay["wd"]) / 8)), min(B8H, round((lay["yd"] + lay["dh"]) / 8))
        dd = np.full((pp["nd"] + 4, B8H, B8W), 16.0, np.float32)
        for k in range(pp["nd"] + 4):
            x, y, w, h = (v // 4 for v in sh[shot_of[k]][2])
            fr = np.asarray(da[min(d0 + k, len(da) - 1), y:y + h, x:x + w], np.float32)
            dd[k, by0:by1, bx0:bx1] = cv2.resize(fr, (bx1 - bx0, by1 - by0), interpolation=cv2.INTER_AREA)
    else:
        dd = np.array([_ref_frame(da, min(d0 + k, len(da) - 1), sh[shot_of[k]][2]) for k in range(pp["nd"] + 4)])
    pp["_shot_of"] = shot_of
    return rr, dd


def frame_check(pp: dict, G_: np.ndarray, keep: Path, nf: int, margin: float = 3.0, junk: float = 18.0):
    """Каждый кадр ролика = кадр заготовки по плану (реакция: вне плашки — по кадру целиком с допуском на неё;
    драма — кадр в кадр). Сдвиг ищется в ±3 кадрах."""
    exp = np.zeros((nf, B8H, B8W), np.float32)
    if len(G_) != nf:
        return [("кадров", len(G_), nf)], exp
    rr, dd = reference(pp, keep)
    pre = pp["_pre"]
    is_c = pp.get("look") == "C"
    # плашка: маска её прямоугольника в 1/8 — на реакции сравниваем вне неё
    mask = np.ones((B8H, B8W), bool)
    if not is_c:
        with Image.open(pp["plate"]) as im:
            pw, ph = im.size
        mask[max(0, pp["ply"] // 8 - 1):(pp["ply"] + ph) // 8 + 2, max(0, pp["plx"] // 8 - 1):(pp["plx"] + pw) // 8 + 2] = False
    mask_t = None
    if pp.get("look") in ("B", "C"):                          # виды B/C: на драме плашка — вне сравнения
        lay = pp["lay"]
        with Image.open(pp["plate"]) as im:
            pw, ph = im.size
        mask_t = np.ones((B8H, B8W), bool)
        mask_t[max(0, lay["yt"] // 8 - 1):(lay["yt"] + ph) // 8 + 2, max(0, lay["tx"] // 8 - 1):(lay["tx"] + pw) // 8 + 2] = False
    flags = []
    for oj in range(nf):
        if oj < NR and not is_c:
            src, kk, m = rr, pre + oj, mask
        elif is_c:
            src, kk, m = dd, oj, mask_t
        else:
            src, kk, m = dd, oj - NR, mask_t
        if not len(src):
            return [("эталон не прочитался", oj)], exp
        kk = min(kk, len(src) - 1)
        lo, hi = max(0, kk - 3), min(len(src), kk + 4)
        exp[oj] = src[kk]
        if oj >= NR or is_c:
            so = pp["_shot_of"]                                  # сдвиг ищется только внутри своего плана
            lo = max(lo, int(np.searchsorted(so, so[kk], "left")))
            hi = min(hi, int(np.searchsorted(so, so[kk], "right")))
            d = np.array([(np.abs(src[q] - G_[oj])[m].mean() if m is not None else np.abs(src[q] - G_[oj]).mean())
                          for q in range(lo, hi)])
        else:
            d = np.array([np.abs(src[q] - G_[oj])[m].mean() for q in range(lo, hi)])
        best = int(np.argmin(d))
        if d[best] > junk:
            flags.append((oj, "мусор", round(float(d[best]), 1)))
        elif best != kk - lo and d[kk - lo] - d[best] > margin:
            flags.append((oj, best - (kk - lo), round(float(d[kk - lo] - d[best]), 2)))
    return flags, exp


def real_bad(bad: list, R_: np.ndarray, exp: np.ndarray) -> list:
    """bad_frames без ложных: повтор — брак, только если по плану кадры разные; тёмные кадры эталона (ночь,
    титр «part 2?») — не «чёрный экран», если эталон такой же."""
    out = []
    for b in bad:
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or b >= len(exp):
            out.append(b)
        elif m.mean() < 8:
            if exp[b].mean() > 14:
                out.append(b)
        elif b == 0:
            out.append(b)
        elif float(np.abs(exp[b] - exp[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


_PLG: dict = {}


def _plate_grid(ti: int, px: int, plx: int, ply: int) -> tuple:
    """Плашка в точках сетки полосы (64×136 в координатах ролика): яркость (Y 16–235) и прозрачность."""
    k = (ti, px, plx, ply)
    if k not in _PLG:
        pth, pw, ph = plate_png(ti, px)
        with Image.open(pth) as im:
            a = np.asarray(im.convert("RGBA"), np.float32)
        yo = STRIP[0] + (np.arange(64) + 0.5) * (STRIP[1] - STRIP[0]) / 64
        xo = (np.arange(136) + 0.5) * W / 136
        yi, xi = np.floor(yo - ply).astype(int), np.floor(xo - plx).astype(int)
        al = np.zeros((64, 136), np.float32)
        lu = np.zeros((64, 136), np.float32)
        oky, okx = (yi >= 0) & (yi < ph), (xi >= 0) & (xi < pw)
        if oky.any() and okx.any():
            sub = a[np.ix_(yi[oky], xi[okx])]
            al[np.ix_(oky, okx)] = sub[..., 3] / 255.0
            lu[np.ix_(oky, okx)] = 16 + 219 * (0.299 * sub[..., 0] + 0.587 * sub[..., 1] + 0.114 * sub[..., 2]) / 255
        _PLG[k] = (lu, al)
    return _PLG[k]


_TD: list = []
_TF: dict = {}


def _tdev():
    """torch и устройство для прогноза (видеокарта ПК / Arc ноутбука); нет — None (обычная память, cv2)."""
    if not _TD:
        try:
            import torch
            from core import hw as HW
            d = HW.device()
            _TD.append((torch, d) if d != "cpu" else (None, "cpu"))
        except Exception:  # noqa: BLE001
            _TD.append((None, "cpu"))
    return _TD[0]


PRED_GPU = False                                            # 24.11: на занятой видеокарте прогноз медленнее cv2 (1,7 с против 0,7)


def _cells_gpu(frs: np.ndarray, rect: tuple, plate: tuple | None):
    if not PRED_GPU:
        return None
    torch, dev = _tdev()
    if torch is None:
        return None
    try:
        if _TF.get("a") is not frs:                          # кадры плана — в видеокарту один раз на все кадрирования
            _TF.clear()
            _TF["a"], _TF["F"] = frs, torch.from_numpy(np.ascontiguousarray(frs, dtype=np.float32)).to(dev)[:, None]
        F = _TF["F"]
        x, y, w, h = rect
        hs, ws = frs.shape[1], frs.shape[2]
        ys = (y + (np.linspace(STRIP[0], STRIP[1], 64, endpoint=False) + (STRIP[1] - STRIP[0]) / 128) / H * h) / 4
        xs = (x + (np.arange(136) + 0.5) / 136 * w) / 4
        gyy, gxx = np.meshgrid(ys / hs * 2 - 1, xs / ws * 2 - 1, indexing="ij")
        g = torch.from_numpy(np.stack([gxx, gyy], -1).astype(np.float32)).to(dev)[None].expand(len(frs), -1, -1, -1)
        smp = torch.nn.functional.grid_sample(F, g, mode="bilinear", padding_mode="border", align_corners=False)
        if plate is not None:
            lu = torch.from_numpy(plate[0]).to(dev)
            al = torch.from_numpy(plate[1]).to(dev)
            smp = smp * (1 - al) + lu * al
        return torch.nn.functional.avg_pool2d(smp, (4, 8))[:, 0].cpu().numpy()
    except Exception:  # noqa: BLE001
        _TD[0] = (None, "cpu")
        return None


def _cells_of(frs: np.ndarray, rect: tuple, plate: tuple | None = None) -> np.ndarray:
    """frs (T,480,270) float32 — серые кадры заготовки 1/4 → клетки 17×16 полосы 450–930 ролика с кадрированием rect."""
    out = _cells_gpu(frs, rect, plate)
    if out is not None:
        return out
    import cv2
    x, y, w, h = rect
    ys = (y + (np.linspace(STRIP[0], STRIP[1], 64, endpoint=False) + (STRIP[1] - STRIP[0]) / 128) / H * h) / 4 - 0.5
    xs = (x + (np.arange(136) + 0.5) / 136 * w) / 4 - 0.5
    mx, my = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32))
    out = np.empty((len(frs), 16, 17), np.float32)
    for i in range(len(frs)):
        s_ = cv2.remap(frs[i], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if plate is not None:
            s_ = s_ * (1 - plate[1]) + plate[0] * plate[1]
        out[i] = s_.reshape(16, 4, 17, 8).mean((1, 3))
    return out


def _frames(a: np.ndarray, ks: np.ndarray) -> np.ndarray:
    return np.asarray(a[np.minimum(ks, len(a) - 1)], np.float32)


def _pred_cells(a: np.ndarray, ks: np.ndarray, rect: tuple, plate: tuple | None = None) -> np.ndarray:
    """Клетки 17×16 полосы 450–930 ролика, предсказанные из серого кэша 1/4 (как variants_1797.hashes)."""
    return _cells_of(_frames(a, np.asarray(ks)), rect, plate)


def pred_hash01(pp: dict) -> np.ndarray:
    """Прогноз отпечатков всего ролика (реакция + драма) по плану — ДО сборки (0/1, прямой | зеркальный)."""
    da = gray(f"d_{pp['ep']}")
    if pp.get("look") == "C":
        lay = pp["lay"]
        plg = _plate_grid(pp["ti"], pp["px"], lay["tx"], lay["yt"])
        cells = []
        for f0, f1, rect in drama_shots(pp):
            cells.append(_cells_b(_frames(da, np.arange(pp["d0"] + f0, pp["d0"] + f1)), rect, lay, plg))
        return hash01(np.concatenate(cells))
    k0 = round(pp["rt"] * FPS)
    pl = _plate_grid(pp["ti"], pp["px"], pp["plx"], pp["ply"])
    cells = [_pred_cells(gray(f"r_{pp['react']}"), np.arange(k0, k0 + NR), tuple(pp["rrect"]), pl)]
    if pp.get("look") == "B":
        lay = pp["lay"]
        plg = _plate_grid(pp["ti"], pp["px"], lay["tx"], lay["yt"])
        for f0, f1, rect in drama_shots(pp):
            cells.append(_cells_b(_frames(da, np.arange(pp["d0"] + f0, pp["d0"] + f1)), rect, lay, plg))
        return hash01(np.concatenate(cells))
    for f0, f1, rect in drama_shots(pp):
        cells.append(_pred_cells(da, np.arange(pp["d0"] + f0, pp["d0"] + f1), rect))
    return hash01(np.concatenate(cells))


def hash01(H_: np.ndarray) -> np.ndarray:
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return np.concatenate([h, m], 1).astype(np.uint8)


def work(key: str, ti: int, seed: int, keep: str, usage: dict | None = None, pp0: dict | None = None) -> dict:
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        pp = dict(pp0) if pp0 else plan(random.Random(seed), ti, usage)
        nf = pp["nd"] if pp.get("look") == "C" else NR + pp["nd"]
        render(pp, tmp, keep)
        t1 = time.time()
        G_, R_, H_ = decode_checks(tmp, keep, nf)
        t2 = time.time()
        fr, exp = frame_check(pp, G_, keep, nf)
        t3 = time.time()
        bad = real_bad(G.bad_frames_arr(R_), R_, exp) if len(R_) == nf else ["кадров"]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        pp.pop("_pre", None)
        pp.pop("_shot_of", None)
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]} (всего {len(fr)})", tmp=str(tmp),
                        t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(hash01(H_), axis=1), t=time.time() - t0,
                    tt=f"сборка {t1 - t0:.0f} + распаковка {t2 - t1:.0f} + сверка {t3 - t2:.0f}", plan=pp)
    except NoCapacity as e:
        return dict(key=key, ok=False, why=f"ёмкость: {e}", tmp=str(tmp), t=time.time() - t0, cap=True)
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-400:]}", tmp=str(tmp),
                    t=time.time() - t0)


# ---------------- банк отпечатков ----------------
class Bank:
    """Прямые отпечатки ±1 (half), куски ≤ 64 МБ (как build_1693_vibecity.Bank)."""
    CH = 131072

    def __init__(self, cap: int = 0):
        import torch
        from core import hw as HW
        self.torch, self.dev = torch, HW.device()
        if self.dev == "cuda":
            torch.cuda.set_per_process_memory_fraction(0.14)
        self.dt = torch.half if HW.half_ok() else torch.float32
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=self.dt, device=self.dev)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=self.dev)
        self.n = 0
        self.nv = 0
        self.names: list[str] = []

    def add(self, h01: np.ndarray, name: str = "") -> None:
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

    def frame_hits(self, h01: np.ndarray, thr: int = 40) -> np.ndarray:
        """(n,) bool: кадр кандидата (прямой или зеркальный) ближе thr бит к какому-то кадру принятых."""
        torch = self.torch
        n = len(h01)
        out = np.zeros(n, bool)
        if not self.n:
            return out
        q = torch.from_numpy(np.concatenate([h01[:, :256], h01[:, 256:]]).astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        with torch.no_grad():
            for i in range(0, self.n, 16384):
                b = self.buf[i:min(i + 16384, self.n)]
                m = (256 - q @ b.T) / 2 <= thr
                out |= (m[:n] | m[n:]).any(1).cpu().numpy()
                del m
        return out

    def pair_hits(self, h01: np.ndarray, thr: int = 40, rev: bool = True) -> tuple[int, str]:
        torch = self.torch
        n = len(h01)
        if not self.n:
            return 0, ""
        q = torch.from_numpy(np.concatenate([h01[:, :256], h01[:, 256:]]).astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        js, vs = [], []
        rv = torch.zeros(self.nv, device=self.dev)
        with torch.no_grad():
            for i in range(0, self.n, 16384):
                b = self.buf[i:min(i + 16384, self.n)]
                m = (256 - q @ b.T) / 2 <= thr
                ma = m[:n] | m[n:]
                del m
                if bool(ma.any()):
                    # без nonzero по всей матрице (на очень похожем кандидате — сотни МБ): кадр кандидата × ролик
                    vb = self.vid[i:i + len(b)]
                    uv, cnt = torch.unique_consecutive(vb, return_counts=True)
                    cs = ma.to(torch.int32).cumsum(1)[:, torch.cumsum(cnt, 0) - 1]
                    hv = torch.diff(cs, dim=1, prepend=torch.zeros((n, 1), dtype=cs.dtype, device=self.dev)) > 0
                    nz = hv.nonzero()
                    js.append(nz[:, 0])
                    vs.append(uv[nz[:, 1]])
                    del cs, hv, nz
                    if rev:
                        rv.index_add_(0, vb, ma.any(0).float())
                del ma
        if self.dev == "cuda":
            torch.cuda.empty_cache()
        if not js:
            return 0, ""
        j, v = torch.cat(js), torch.cat(vs)
        key = torch.unique(v * n + j)
        score = torch.bincount(key // n, minlength=self.nv).float() + rv
        return int(score.max().item()), self.names[int(score.argmax().item())]


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def qa_sheet(files: list[Path], dest: Path) -> None:
    """QA-лист: строка на ролик — кадры 0,3 / 1,2 / 2,3 с (реакция) + драма через ~4 с, с зонами интерфейса."""
    from core.safe_zones import draw_overlay
    rows = []
    for f in files:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(f)], capture_output=True, text=True).stdout)
        ts = [0.3, 1.2, 2.3, 2.7] + [2.6 + k * (dur - 3.0) / 6 for k in range(1, 7)]
        r = []
        for t in ts:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(f), "-frames:v", "1", "-vf",
                                  "scale=180:320", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            if len(raw) == 180 * 320 * 3:
                im = Image.frombytes("RGB", (180, 320), raw)
                r.append(draw_overlay(im.resize((W, H))).resize((180, 320)) if t < 2.5 else im)
        rows.append(r)
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 182, len(rows) * 322), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 182, y * 322))
    sheet.save(dest, quality=82)


# ---------------- партия ----------------
ACC_MAX = int(os.environ.get("ACC_MAX", "4"))            # 23.11 ночь: ≤ 4 общих кадров на пару (≈1,1 %; юзер: «1.27 проц не так уж много»)
ACC_THR = int(os.environ.get("ACC_THR", "40"))
# драма — общий рекламный ролик клиента: кадры эпизода повторяются во всех роликах этого эпизода, их кадрирование по
# планам разносится (наименьшее число совпадений); жёсткий предел — чтобы не было «близнецов»
PRE_THR = int(os.environ.get("PRE_THR", "40"))         # прогноз до сборки: тот же порог (калибровка 23.11)
PRE_TRIES = 8
TEXT_FALLBACK = True                                       # 24.11: исчерпан текст (клубника/банан) — слот берёт другой
PRE_GATE = 2                                              # прогноз всего ролика: ≤ 2 общих (приёмка ≤ 4 — запас на неточность прогноза)
PRE_SAFE = int(os.environ.get("PRE_SAFE", "0"))           # 0 — без запасного порога (23.11: 77 % планов отсеивал зря)
ACC_ALL = 0.0                                            # 23.11: только строго ≤ 2 общих кадров на пару


EXTRA_BANKS = [ROOT / "output" / "_work" / "1762" / "acc", ROOT / "output" / "_work" / "k1691" / "acc"]   # старые Колибри


def batch(slots: list, jobs: int, run: str, test: bool = False, look: str = "A") -> int:
    import torch
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
    from core import farm_node as NODE
    NODE.tee_remote_log(__file__)
    prog = NODE.Progress(Path(__file__).name)
    acc = WORK / ("acc" if run == "1" else f"acc_{run}")
    acc.mkdir(parents=True, exist_ok=True)
    cand = NODE.local_dir(WORK / "cand" / run)
    cand.mkdir(parents=True, exist_ok=True)
    (WORK / "plans" / run).mkdir(parents=True, exist_ok=True)
    claims = NODE.Claims(WORK / "claims" / run)
    t0 = time.time()
    prog("1797 IBT: подготовка — банк принятых", 0, len(slots))
    bank = Bank(len(slots) * 1200 + 20000 + (700000 if look in ("B", "C") else 0))
    loaded: set[str] = set()
    usage: dict = {}
    seen_plans: set[str] = set()

    def use_plan(pp_: dict, sign: int = 1) -> None:
        """sign=+1 — учесть (принят или в работе), −1 — снять резерв (брак/похож)."""
        if "ban" in pp_ or "rban" in pp_:                    # запреты: навсегда
            for ep_, q_, c_ in pp_.get("ban", []):
                usage.setdefault(f"ban:{ep_}:{q_}", []).append(int(c_))
            for rn_, ri_ in pp_.get("rban", []):
                usage.setdefault(f"rban:{rn_}", []).append(int(ri_))
            return
        if "ci" not in pp_:
            return
        items = ([] if pp_.get("look") in ("B", "C") else
                 [(f"sh:{pp_['ep']}:{q}", c) for q, c in zip(range(pp_["ci"], pp_["cj"] + 1), pp_["dcrop"])])
        if pp_.get("react"):
            items.append((f"r:{pp_['react']}", (pp_["rt"], pp_["ri"])))
        for k_, v_ in items:
            lst = usage.setdefault(k_, [])
            if sign > 0:
                lst.append(v_)
            elif v_ in lst:
                lst.remove(v_)

    res_other: dict = {}                                 # резервы других процессов/машины: снять, когда исчезли

    def sync_plans() -> None:
        now = time.time()
        names = set()
        for f in (WORK / "plans" / run).glob("*.json"):
            names.add(f.name)
            if f.name.startswith("res_") and f.name not in seen_plans:
                try:
                    if now - f.stat().st_mtime > 900:            # резерв упавшего процесса
                        f.unlink(missing_ok=True)
                        names.discard(f.name)
                        continue
                except OSError:
                    pass
            if f.name not in seen_plans:
                try:
                    pj = json.loads(f.read_text(encoding="utf-8"))
                    use_plan(pj)
                    seen_plans.add(f.name)
                    if f.name.startswith("res_"):
                        res_other[f.name] = pj
                        pend_add(f.name, pj)
                except (OSError, ValueError, KeyError):
                    pass
        for nm in [nm for nm in res_other if nm not in names]:
            use_plan(res_other.pop(nm), -1)
            pend.pop(nm, None)
            seen_plans.discard(nm)

    n_ban = [0]
    pend: dict = {}                                      # прогноз отпечатков собираемых сейчас (свои + другая машина)

    def pend_add(name: str, pp_: dict) -> None:
        try:
            pend[name] = pred_hash01(pp_)[:, :256].astype(np.float32) * 2 - 1
        except Exception:  # noqa: BLE001
            pass

    def _pend_d(h01: np.ndarray):
        q = h01.astype(np.float32) * 2 - 1
        for nm, P in list(pend.items()):
            yield nm, np.minimum((256 - q[:, :256] @ P.T) / 2, (256 - q[:, 256:] @ P.T) / 2)

    def chk(h01: np.ndarray) -> np.ndarray:
        """Кадры кандидата, совпавшие с принятыми (реальные отпечатки) или с собираемыми (прогноз)."""
        hit = bank.frame_hits(h01, thr=PRE_THR)
        hp = np.zeros(len(h01), bool)
        for _, d in _pend_d(h01):
            hp |= (d <= PRE_THR).any(1)
        return hit, hp

    def pend_pair(h01: np.ndarray) -> tuple[int, str]:
        best = (0, "")
        for nm, d in _pend_d(h01):
            m = d <= PRE_THR
            sc = int(m.any(1).sum() + m.any(0).sum())
            if sc > best[0]:
                best = (sc, nm)
        return best

    def ban_rec(bans: list, rbans: list, why: str) -> int:
        if not bans and not rbans:
            return 0
        rec = dict(ban=bans, rban=rbans, why=why)
        use_plan(rec)
        n_ban[0] += 1
        fn = f"ban_{NODE.HOST}_{os.getpid()}_{n_ban[0]}.json"
        try:
            (WORK / "plans" / run / fn).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            seen_plans.add(fn)
        except OSError:
            pass
        return len(bans) + len(rbans)

    def ban_plan(pp_: dict, hit: np.ndarray, why: str, mn: int = 1) -> int:
        """Запретить кадрирования планов (и окно реакции), где ≥ mn кадров совпали с принятыми; файл виден всем.
        Если ни один сегмент не набрал mn — запрещается сегмент с наибольшим числом совпадений."""
        segs = [("r", int(hit[:NR].sum()))] + [(qi, int(hit[NR + f0:NR + f1].sum()))
                                               for qi, (f0, f1, _) in enumerate(drama_shots(pp_))]
        pick = [sg for sg, n_ in segs if n_ >= mn] or [max(segs, key=lambda x: x[1])[0]] if max(n_ for _, n_ in segs) else []
        bans, rbans = [], []
        for sg in pick:
            if sg == "r" and pp_.get("react"):
                rbans.append([pp_["react"], int(pp_["ri"])])
            elif pp_.get("look") not in ("B", "C"):               # виды B/C: окна драмы не из списка — запрет не нужен
                bans.append([pp_["ep"], pp_["ci"] + sg, int(pp_["dcrop"][sg])])
        return ban_rec(bans, rbans, why)

    def sync() -> None:
        for f in acc.glob("*.npy"):
            if f.name not in loaded:
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
                    loaded.add(f.name)
                except (OSError, ValueError):
                    pass
    if look in ("B", "C"):                                 # виды B/C: проверка против ВСЕХ — вид A, B, старые банки
        for d_ in [WORK / "acc", WORK / "acc_B"] + EXTRA_BANKS:
            for f in sorted(d_.glob("*.npy")):
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f"{d_.parent.name}/{f.name[:-4]}")
                except (OSError, ValueError):
                    pass
        for f in (WORK / "plans" / "1").glob("*.json"):     # реакции вида A (матрицы окон) и запреты окон
            try:
                pj = json.loads(f.read_text(encoding="utf-8"))
                if "rban" in pj:
                    use_plan(dict(rban=pj["rban"]))
                elif "react" in pj and not f.name.startswith("res_"):
                    usage.setdefault(f"r:{pj['react']}", []).append((pj["rt"], pj["ri"]))
            except (OSError, ValueError, KeyError):
                pass
    sync()
    sync_plans()
    print(f"машина {NODE.HOST}: принятых в банке {bank.nv} ({time.time() - t0:.0f} с); промежуточные — {cand}", flush=True)
    todo = [s for s in slots if not (Path(s[2]).exists() and (acc / f"{Path(s[2]).name}.npy").exists())]
    total, done0 = len(slots), len(slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, err=0)
    att: dict = {}
    rng = random.Random(int(time.time() * 1000) ^ os.getpid())
    pre_fail: dict = {}
    text_cap: dict = {}                                  # текст исчерпан: 3 слота подряд закрыты по ёмкости
    queue = list(todo)
    live = {}
    t_build = time.time()
    last_ec = last_sp = time.time()
    last_sub = 0.0
    log_path = WORK / f"batch_{run}_{NODE.HOST}.log"

    def say(s: str) -> None:
        print(s, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + s + "\n")
        except OSError:
            pass
    ctx = __import__("multiprocessing").get_context("spawn")
    with (ThreadPoolExecutor(jobs) if NODE.REMOTE else ProcessPoolExecutor(jobs, mp_context=ctx)) as ex:
        while queue or live:
            while queue and len(live) < jobs and time.time() - last_sub >= (2.0 if G.HW_MODE == "nvidia" else 0.0):
                key, ti, dest = queue.pop(0)
                if not test and key not in claims.held:
                    if Path(dest).exists() and (acc / f"{Path(dest).name}.npy").exists():
                        continue
                    if not claims.take(key):
                        continue
                if text_cap.get(ti, 0) >= 3:
                    alt = [t_ for t_ in range(len(TEXTS)) if text_cap.get(t_, 0) < 3]
                    if alt and TEXT_FALLBACK:
                        ti = alt[sum(map(ord, key)) % len(alt)]
                    else:
                        st["cap"] = st.get("cap", 0) + 1
                        say(f"  ёмкость {key} (t{ti}): текст исчерпан")
                        if not test:
                            claims.done(key)
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                sync_plans()                                     # перед КАЖДЫМ планом: принятые и резервы обеих машин
                sync()
                last_sp = time.time()
                pp0, nocap = None, None
                for _pt in range(PRE_TRIES):
                    try:
                        pp_t = (plan_c if look == "C" else plan_b if look == "B" else plan)(
                            random.Random(rng.randrange(10 ** 12)), ti, usage, chk)
                    except NoCapacity as e:
                        if len(e.args) > 2:
                            ban_rec(e.args[1], e.args[2], "прогноз: выбор кадрирования")
                        nocap = e
                        break
                    ban_rec(pp_t.pop("_pban", []), pp_t.pop("_prban", []), "прогноз: выбор кадрирования")
                    sync_plans()                                 # свежие резервы других: они могли взять то же самое за время плана
                    hp = pred_hash01(pp_t)
                    na_p, am_p = bank.pair_hits(hp, thr=PRE_THR)
                    nb_p, bm_p = pend_pair(hp)
                    if nb_p > na_p:
                        na_p, am_p = nb_p, f"собирается {bm_p}"
                    if na_p <= PRE_GATE and PRE_SAFE and _pt < PRE_TRIES - 2:
                        # запас: при пороге +4 бита тоже ≤ 2 (прогноз ±7 бит) — иначе другой план, без запрета
                        ns_p, _ = bank.pair_hits(hp, thr=PRE_THR + PRE_SAFE)
                        if ns_p > ACC_MAX:
                            st["pre2"] = st.get("pre2", 0) + 1
                            continue
                    if na_p <= PRE_GATE:
                        pp0 = pp_t
                        break
                    st["pre"] = st.get("pre", 0) + 1
                    ban_plan(pp_t, bank.frame_hits(hp, thr=PRE_THR), f"прогноз {na_p} с {am_p}", 3)
                if pp0 is None:
                    pre_fail[key] = pre_fail.get(key, 0) + 1
                    att[key] = k
                    st["cand"] -= 1
                    if pre_fail[key] >= 3:
                        text_cap[ti] = text_cap.get(ti, 0) + 1
                        alt = [t_ for t_ in range(len(TEXTS)) if text_cap.get(t_, 0) < 3 and t_ != ti]
                        if alt and TEXT_FALLBACK:                # слот — другому тексту
                            pre_fail[key] = 0
                            ti2 = alt[sum(map(ord, key)) % len(alt)]
                            say(f"  текст {ti} без места для {key} → текст {ti2}")
                            queue.append((key, ti2, dest))
                            continue
                        st["cap"] = st.get("cap", 0) + 1
                        say(f"  ёмкость {key} (t{ti}): " + (str(nocap.args[0]) if nocap is not None else
                                                             f"{PRE_TRIES} планов подряд похожи по прогнозу") + " (3 раза)")
                        if not test:
                            claims.done(key)
                    else:
                        queue.append((key, ti, dest))
                    continue
                use_plan(pp0)                                    # резерв, пока собирается
                res_f = WORK / "plans" / run / f"res_{NODE.HOST}_{os.getpid()}_{key}_{k}.json"
                try:                                             # резерв виден другим процессам и машине
                    res_f.write_text(json.dumps(pp0, ensure_ascii=False), encoding="utf-8")
                    seen_plans.add(res_f.name)
                except OSError:
                    pass
                pp0["_res"] = str(res_f)
                pend_add(res_f.name, pp0)
                live[ex.submit(work, key, ti, 0, str(cand / f"{key}_{k}"), None, pp0)] = (key, ti, dest, pp0)
                last_sub = time.time()
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                key, ti, dest, pp0 = live.pop(fu)
                dest = Path(dest)
                try:
                    Path(pp0.get("_res", "")).unlink(missing_ok=True) if pp0.get("_res") else None
                except OSError:
                    pass
                pend.pop(Path(pp0.get("_res", "x")).name, None)
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 16
                if not r["ok"] and r.get("cap"):
                    use_plan(pp0, -1)
                    st["cap"] = st.get("cap", 0) + 1
                    say(f"  ёмкость {key} (t{ti}): {r['why']}")
                    if not test:
                        claims.done(key)                      # слот закрыт: несхожего материала больше нет
                    continue
                if not r["ok"]:
                    use_plan(pp0, -1)
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} (t{ti}, попытка {att[key]}): {r['why'][:400]}")
                    shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True) if r.get("tmp") else None
                    if retry:
                        queue.insert(0, (key, ti, str(dest)))
                    elif not test:
                        claims.drop(key)
                    continue
                h = np.unpackbits(r["h"], axis=1)[:, :512]
                with NODE.shared_lock(acc / ".bank.lock"):
                    sync()
                    na, am = bank.pair_hits(h, thr=ACC_THR)
                    nf_ = len(h)
                    nn = na
                    if na > ACC_MAX:
                        use_plan(pp0, -1)
                        st["sim"] += 1
                        ban_plan(pp0, bank.frame_hits(h, thr=ACC_THR), f"сборка {na} с {am}", 2)
                        say(f"  похож {key} (t{ti}, попытка {att[key]}): {na} общих кадров с {am}")
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, (key, ti, str(dest)))
                        elif not test:
                            claims.drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)
                    NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: _save_npy(t_, r["h"]))
                    loaded.add(f"{dest.name}.npy")
                    bank.add(h[:, :256], dest.name)
                (WORK / "plans" / run / f"{dest.stem}.json").write_text(
                    json.dumps({k_: v_ for k_, v_ in dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1)).items()
                                if k_ != "_res"}, ensure_ascii=False), encoding="utf-8")
                seen_plans.add(f"{dest.stem}.json")
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims.done(key)
                text_cap[ti] = 0
                done += 1
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} (t{ti} {r['plan']['ep']} {r['plan'].get('react','noact')}, попытка {att[key]}, "
                    f"общих {na}, {nf_} кадров, {r.get('tt', '')} с) {el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"1797 IBT: сборка + проверка каждого кадра {st}", done, total)
            if time.time() - last_ec > 10:
                torch.cuda.empty_cache() if torch.cuda.is_available() else None
                last_ec = time.time()
            if not queue and not live and not test:
                left = [s for s in slots if not claims.is_done(s[0]) and att.get(s[0], 0) < 16]
                if left and not all(claims.busy_elsewhere(s[0]) for s in left):
                    queue = [s for s in left if not claims.busy_elsewhere(s[0])]
                elif left:
                    prog(f"жду соседа: {len(left)} роликов собирает другая машина", done, total)
                    time.sleep(15)
                    queue = [s for s in left if not claims.busy_elsewhere(s[0]) and not claims.is_done(s[0])]
    n_all = sum(1 for s in slots if Path(s[2]).exists()) if not test else done
    say(f"ИТОГ 1797 ({NODE.HOST}): эта машина {done - done0}, всего готово {n_all} из {total}; {st}; "
        f"{(time.time() - t0) / 60:.1f} мин")
    prog.close()
    return n_all


def slots_of(tt: int, yt: int) -> list:
    out = []
    for tag, n in (("tt", tt), ("yt", yt)):
        d = ROOT / "output" / f"{ID}_kolibri_{tag.upper()}_{n}"
        off = 0 if tag == "tt" else 3
        out += [(f"{tag}_{i + 1:04d}", (i + off) % len(TEXTS), str(d / f"kolibri_{tag}_{i + 1:04d}_{ID}.mp4"))
                for i in range(n)]
    out.sort(key=lambda s: (int(s[0][3:]), s[0][:2]))
    return out


def slots_b(tt: int, yt: int, tt0: int, yt0: int) -> list:
    out = []
    for tag, n, n0 in (("tt", tt, tt0), ("yt", yt, yt0)):
        d = ROOT / "output" / f"{ID}_kolibri_{tag.upper()}_B"
        off = 0 if tag == "tt" else 3
        out += [(f"{tag}_b{i + 1:04d}", (n0 + i + off) % len(TEXTS), str(d / f"kolibri_{tag}_b{i + 1:04d}_{ID}.mp4"))
                for i in range(n)]
    out.sort(key=lambda s_: (int(s_[0][4:]), s_[0][:2]))
    return out


def slots_c(tt: int, yt: int, tt0: int, yt0: int) -> list:
    out = []
    for tag, n, n0 in (("tt", tt, tt0), ("yt", yt, yt0)):
        d = ROOT / "output" / f"{ID}_kolibri_{tag.upper()}_C"
        off = 0 if tag == "tt" else 3
        out += [(f"{tag}_c{i + 1:04d}", (n0 + i + off) % len(TEXTS), str(d / f"kolibri_{tag}_c{i + 1:04d}_{ID}.mp4"))
                for i in range(n)]
    out.sort(key=lambda s_: (int(s_[0][4:]), s_[0][:2]))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=None)
    ap.add_argument("--texts", nargs="*", type=int, default=None)
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--run", default=None)
    ap.add_argument("--look", default="A", choices=["A", "B", "C"])
    ap.add_argument("--tt0", type=int, default=141)
    ap.add_argument("--yt0", type=int, default=139)
    a = ap.parse_args()
    a.run = a.run or {"B": "B", "C": "C"}.get(a.look, "1")
    if a.test is not None:
        tn = "test" if a.run == "1" else f"test{a.run}"
        out = WORK / tn
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / f"acc_{tn}", ignore_errors=True)
        shutil.rmtree(WORK / "plans" / tn, ignore_errors=True)
        tis = a.texts or [k % len(TEXTS) for k in range(a.test)]
        slots = [(f"test_{k + 1:02d}", ti, str(out / f"kolibri_test_{k + 1:02d}_t{ti}_{ID}.mp4")) for k, ti in enumerate(tis)]
        batch(slots, a.jobs, tn, test=True, look=a.look)
        files = sorted(out.glob("*.mp4"))
        if files:
            qa_sheet(files, WORK / f"{tn}_qa.jpg")
            print(f"QA-лист: {WORK / f'{tn}_qa.jpg'}", flush=True)
        return 0
    slots = (slots_c(a.tt, a.yt, a.tt0, a.yt0) if a.look == "C" else
             slots_b(a.tt, a.yt, a.tt0, a.yt0) if a.look == "B" else slots_of(a.tt, a.yt))
    n = batch(slots, a.jobs, a.run, look=a.look)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
