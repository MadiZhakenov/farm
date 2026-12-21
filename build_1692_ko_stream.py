#!/usr/bin/env python3
"""1692 OneState Корея — нарезка стримов (ночь 22→23.11): 15 с × (500 TT + 500 YT) и 21 с × (500 TT + 500 YT).

ТЗ: «режем по 15с стрим liSr09wQrdQ — 500 тт / 500 ют — лучшие моменты + обязательно добавляем на 1 секунду мем —
добавляем плашку ванстейт промокод корея — и лицо чтобы было в самом начале, по возможности на весь ролик. Вторая
пачка режем по 21 с». Юзер: «моменты будут повторяться, отличаться будут сочетанием, мемом и кадрированием»;
«можешь другие стримы тоже — корейские, очень хорошего качества».

Ролик 9:16 1080×1920, 30 к/с, ровно 15,0 / 21,0 с:
  • 1–3 куска из банка моментов (output/_work/1692/moments.json: распознавание речи + отбор по смыслу — смех, реакции,
    полиция/арест/погоня, смешные фразы), каждый кусок — от начала фразы до конца фразы, скорость 1, звук исходника;
    сильнейший кусок — первым (зацепка);
  • окно ВЕБКИ стримера (вырез из угла, ×1.3–2.3) — весь ролик; в первые 1.2–1.8 с — лицо крупнее (приближение на
    лицо в том же окне); во вставках «лицо на весь экран» окно показывает лицо из вставки;
  • ГЕЙМПЛЕЙ во всю ширину — окно 16:9-исходника, широкое настолько, чтобы вшитые субтитры влезали целиком и лежали
    в безопасной зоне (x 140–940, y ≤ 1540); QR исходника не берём;
  • плашка OneState «쿠폰 코드 STATEDQVH» (banner.mov korea_onestate2) — весь ролик, в безопасной зоне, не на лице и
    не на субтитрах;
  • мем на 1 с (стикер Tenor по смыслу момента + «бум») в момент панчлайна, в разное время/месте.
Раскладки (у каждого ролика своя + свои размеры/сдвиги/кадрирование — уникальность): F1 вебка → плашка → геймплей;
F2 плашка → вебка → геймплей; F3 геймплей с вебкой-окошком в верхнем углу → плашка; F4 вебка → геймплей → плашка.

Рецепт видеокарты (CLAUDE.md): заготовки h264 30 к/с GOP 15 без B → h264_cuvid (кадры в обычной памяти) → обычные
crop/scale/concat/overlay → NVENC. План ролика — в главном процессе: прогноз отпечатков полосы STRIP на видеокарте
(кадры исходников 1/6 в памяти, roi_align) против банка принятых → лучший из кандидатов. Сборка и проверка — в
процессах: одна распаковка готового → bad_frames + покадровая сверка полосы геймплея с исходником по плану +
отпечатки → приёмка ≤ 2 общих кадров на пару (40 бит, прямые и зеркальные) под общим замком двух машин.

  python build_1692_ko_stream.py --fs                     # кадры исходников 1/6 (память) + признаки кадров
  python build_1692_ko_stream.py --test 6 --sec 15        # → output/_work/1692/test (+ QA-лист)
  python build_1692_ko_stream.py --capacity 1000 --sec 15 # ёмкость прогнозом
  python build_1692_ko_stream.py --sec 15 --tt 500 --yt 500 --jobs 5
  python farm_jobs.py run --hosts ttshop --copies 3 build_1692_ko_stream.py --sec 15 --tt 500 --yt 500 --jobs 1
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
# COMMON_RULES 17 (22.11 22:45): новая сборка на видеокарте стартует, если видеопамять < 6000 МБ (сторож страхует)
os.environ["GPU_VRAM_MAX_MB"] = "5500"                   # п.18 (22:55): старт только при < 5500 МБ
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "1692"
W, H, FPS, SR = 1080, 1920, 30, 48000
SW, SH = 1920, 1080                                          # исходники 16:9
WORK = ROOT / "output" / "_work" / "1692"
PROXY = WORK / "proxy"
FSD = WORK / "fs"
FSW, FSH = 256, 144                                          # кадры исходников 1/7.5 (серые) — план и сверка
FSS = SW / FSW
STRIP = (100, 1800)                                          # полоса отпечатков (вся раскладка без краёв)
MEME_DIR = ROOT / "downloads" / "korea_onestate1" / "memes" / "cand"
BOOMS = sorted((ROOT / "downloads" / "drops_beats" / "sfx_ref" / "meme").glob("*.wav"))
BANNER = ROOT / "downloads" / "korea_onestate2" / "banner" / "banner.mov"
BANNER_BOX = (56, 836, 968, 248)                             # непрозрачная часть кадра баннера 1080×1920
MOMENTS = Path(os.environ.get("K1692_MOMENTS", str(WORK / "moments.json")))

# исходники: заготовка, вебка (окно в кадре 1920×1080), середина лица во вставках «лицо на весь экран»,
# где субтитры (строки), откуда можно брать геймплей (QR/коды чужих каналов — мимо)
SOURCES = {
    "baedon1": dict(file="baedon1.mp4", cam=(1500, 800, 420, 280), face_c=(1130, 470), face_w=1020,
                    cam_face=(1745, 935), sub_rows=(850, 1010), qr=(0, 0, 240, 240), y1_min=1012, y1_max=1080,
                    x1_max=1600),
}


# Полная запись того же стрима 배돈 (긴배돈 ND6wB6Xo5X4, 2,5 ч; ролик ТЗ смонтирован из неё): ёмкости одного
# 13-мин ролика хватает на ~300 роликов (прогноз 22.11), поэтому добавлены куски записи (полиция: участок, патрули,
# спецназ, перестрелки, летучка; эвакуатор). Без вшитых субтитров и без приближений монтажёра — вебка всегда.
RAW_SEGS = {"braw1": (4100, 300, "salute", "участок: экскурсия, камеры"),
            "braw2": (4680, 480, "police_meme", "патруль на машинах"),
            "braw3": (5160, 480, "police_meme", "патруль: вызовы, задержания"),
            "braw4": (6240, 480, "speed_fast_meme", "спецназ-броневик, погоня"),
            "braw5": (7200, 480, "shocked_meme", "перестрелки с бандой"),
            "braw6": (8220, 300, "confused_meme", "летучка в участке"),
            "braw7": (3240, 300, "laughing_meme", "эвакуатор, механик"),
            "braw8": (5640, 300, "deal_with_it_sunglasses", "ночной патруль, аллея славы"),
            "braw9": (6720, 480, "mafia_boss", "спецназ ночью, банды"),
            "braw10": (7680, 420, "shocked_meme", "перестрелки пешком"),
            "braw11": (1020, 300, "speed_fast_meme", "город, машина, первые встречи"),
            "braw12": (2740, 300, "side_eye_meme", "ночь: разговоры с игроками")}
for _k in RAW_SEGS:
    SOURCES[_k] = dict(file=f"{_k}.mp4", cam=(1490, 800, 420, 280), cam_face=(1705, 915), face_c=(960, 500),
                       face_w=1020, qr=(0, 0, 240, 240), y1_min=820, y1_max=1080, x1_max=1540, subs=False,
                       sub_rows=(850, 1010), streamer="baedon")
SOURCES["baedon1"]["streamer"] = "baedon"


def streamer(s: str) -> str:
    return SOURCES[s].get("streamer", s)


def src_cfg(s: str) -> dict:
    c = dict(SOURCES[s])
    c.setdefault("y0_min", 0)
    return c


# ---------------- кадры исходников (1/6, серые) и признаки ----------------
def fs_path(s: str) -> Path:
    return FSD / f"{s}.u8"


def fs_build(s: str) -> None:
    """Все кадры заготовки 30 к/с → 320×180 серые (memmap) — один раз; видеокарта распаковывает и уменьшает."""
    FSD.mkdir(parents=True, exist_ok=True)
    out = fs_path(s)
    if out.exists():
        return
    src = PROXY / SOURCES[s]["file"]
    if s == "baedon1":                                      # (сделано 22.11 так — видеокарта, -resize)
        with dec_slot():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(src, resize=(FSW, FSH)), "-vf",
                                "format=gray", "-f", "rawvideo", str(out) + ".tmp"], capture_output=True, text=True)
    else:                                                   # куски записи — процессор (видеокарта занята заготовками)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "6", "-i", str(src), "-vf",
                            f"scale={FSW}:{FSH}:flags=area,format=gray", "-f", "rawvideo", str(out) + ".tmp"],
                           capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])
    os.replace(str(out) + ".tmp", out)
    n = out.stat().st_size // (FSW * FSH)
    print(f"  {s}: {n} кадров ({n / FPS / 60:.1f} мин)", flush=True)


_FS: dict = {}


def fs(s: str) -> np.ndarray:
    if s not in _FS:
        p = fs_path(s)
        n = p.stat().st_size // (FSW * FSH)
        _FS[s] = np.memmap(p, np.uint8, "r", shape=(n, FSH, FSW))
    return _FS[s]


def features(s: str) -> dict:
    """Признаки каждого кадра: qr (геймплей с HUD), cam (похожесть угла вебки на медиану), sub (полуширина белых
    субтитров, px исходника), mot (движение). Кэш WORK/feat_<s>.npz."""
    cf = WORK / f"feat_{s}.npz"
    if cf.exists():
        z = np.load(cf)
        return {k: z[k] for k in z.files}
    a = fs(s)
    c = src_cfg(s)
    n = len(a)
    qx0, qy0, qx1, qy1 = (round(v / FSS) for v in (c["qr"][0] + 20, c["qr"][1] + 20, c["qr"][2] - 10, c["qr"][3] - 10))
    cx, cy, cw, ch = (round(v / FSS) for v in c["cam"])
    cw, ch = cw // 2 * 2, ch // 2 * 2
    r0, r1 = round(c["sub_rows"][0] / FSS), round(c["sub_rows"][1] / FSS)
    sx0, sx1 = round(240 / FSS), round(1480 / FSS)
    qr = np.zeros(n, np.float32)
    sub = np.zeros(n, np.float32)
    mot = np.zeros(n, np.float32)
    camv = np.zeros((n, ch // 2, cw // 2), np.float32)
    prev = None
    for i0 in range(0, n, 2000):
        blk = np.asarray(a[i0:i0 + 2000]).astype(np.float32)
        q = blk[:, qy0:qy1, qx0:qx1]
        qr[i0:i0 + len(blk)] = ((q < 70) | (q > 185)).mean((1, 2)) * np.abs(np.diff(q, axis=2)).mean((1, 2)) / 40
        sb = blk[:, r0:r1, sx0:sx1]
        wh = (sb > 214).mean(1) > 0.12                       # столбцы, где в строках субтитров много белого
        cols = np.arange(sx0, sx1)
        for j in range(len(blk)):
            cc = cols[wh[j]]
            sub[i0 + j] = (np.abs(cc - FSW / 2).max() * FSS) if len(cc) >= 6 else 0.0
        cv = blk[:, cy:cy + ch, cx:cx + cw]
        camv[i0:i0 + len(blk)] = cv.reshape(len(blk), ch // 2, 2, cw // 2, 2).mean((2, 4))
        sm = blk[:, ::4, ::4]
        if prev is not None:
            sm2 = np.concatenate([prev[None], sm])
        else:
            sm2 = np.concatenate([sm[:1], sm])
        mot[i0:i0 + len(blk)] = np.abs(np.diff(sm2, axis=0)).mean((1, 2))
        prev = sm[-1]
    game = qr > np.percentile(qr, 40)
    med = np.median(camv[game][:: max(1, game.sum() // 3000)], axis=0)
    d = np.abs(camv - med[None]).mean((1, 2))
    out = dict(qr=qr, sub=sub, mot=mot, camd=d.astype(np.float32))
    np.savez(cf, **out)
    return out


def build_classes(s: str) -> list:
    """Разметка кадров: 0 — геймплей с HUD (вебка стримера в углу), 1 — вставка «лицо на весь экран» (лицо найдено
    каскадом Хаара, крупное), 2 — прочее (приближения монтажёра без вебки, меню, заставки). Прогоны < 8 кадров — к
    соседу. Для прогонов 1 — середина и размер лица (окно вебки показывает это лицо). → WORK/classes_<s>.json
    [[кадр от, до, тип, fx, fy, fh]]."""
    import cv2
    p = WORK / f"classes_{s}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    a = fs(s)
    q = feat(s)["qr"]
    n = len(a)
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cl = np.where(q > 0.5, 0, 2).astype(np.int8)
    fx = np.zeros(n, np.float32)
    fy = np.zeros(n, np.float32)
    fh = np.zeros(n, np.float32)
    for k in range(0, n, 3):
        if q[k] > 0.5:
            continue
        r = casc.detectMultiScale(np.asarray(a[k]), 1.1, 4, minSize=(26, 26))
        if len(r):
            x, y, w, h = max(r, key=lambda t: t[2] * t[3])
            if h / FSH > 0.2:
                cl[k:k + 3] = 1
                fx[k:k + 3], fy[k:k + 3], fh[k:k + 3] = (x + w / 2) * FSS, (y + h / 2) * FSS, h * FSS
    runs, i = [], 0
    while i < n:
        j = i
        while j < n and cl[j] == cl[i]:
            j += 1
        runs.append([i, j, int(cl[i])])
        i = j
    last = runs[0][2]
    for r in runs:                                          # короткие прогоны — к соседу слева
        if r[1] - r[0] < 8:
            r[2] = last
        last = r[2]
    merged = []
    for r in runs:
        if merged and merged[-1][2] == r[2]:
            merged[-1][1] = r[1]
        else:
            merged.append(list(r))
    out = []
    for a_, b_, c_ in merged:
        if c_ == 1:
            m = fh[a_:b_] > 0
            if m.sum() < 2:
                c_ = 2
                out.append([a_, b_, 2, 0, 0, 0])
                continue
            out.append([a_, b_, 1, round(float(np.median(fx[a_:b_][m]))), round(float(np.median(fy[a_:b_][m]))),
                        round(float(np.median(fh[a_:b_][m])))])
        else:
            out.append([a_, b_, c_, 0, 0, 0])
    p.write_text(json.dumps(out), encoding="utf-8")
    return out


def classes(s: str) -> np.ndarray:
    """Тип каждого кадра (0 геймплей+вебка, 1 лицо на весь экран, 2 прочее) по разметке build_classes."""
    n = len(fs(s))
    out = np.zeros(n, np.int8)
    for a_, b_, t, *_r in build_classes(s):
        out[a_:b_] = t
    return out


_FACE: dict = {}


def face_of(s: str, k: int) -> tuple[float, float, float]:
    """Лицо во вставке (кадр k): середина и высота, px исходника."""
    if s not in _FACE:
        _FACE[s] = [r for r in build_classes(s) if r[2] == 1]
    for a_, b_, _t, x, y, h in _FACE[s]:
        if a_ <= k < b_:
            return x, y, h
    return 960.0, 520.0, 420.0


# ---------------- банк моментов ----------------
_MOM: list = []
ASR: dict = {}


def moments() -> list[dict]:
    """Банк: id, src, s, e (с, границы фраз), starts/ends (границы фраз внутри), score 1–5, tags, meme (категория
    Tenor), hot (с — панчлайн для мема)."""
    if not _MOM:
        _MOM.extend(json.loads(MOMENTS.read_text(encoding="utf-8")))
        for m in _MOM:
            m.setdefault("starts", [m["s"]])
            m.setdefault("ends", [m["e"]])
            m["starts"] = sorted(set(round(x, 2) for x in m["starts"] if m["s"] <= x < m["e"] - 2.5))
            m["ends"] = sorted(set(round(x, 2) for x in m["ends"] if m["s"] + 2.5 < x <= m["e"]))
    return _MOM


_SUBW: dict = {}


def sub_hw(s: str) -> np.ndarray:
    """Полуширина вшитых субтитров по кадрам (px исходника): белая плашка по центру (геймплей) — растим от центра
    по столбцам с белым (пропуски ≤ 3); во вставках «лицо» (белый текст с обводкой) — по старому признаку."""
    if s in _SUBW:
        return _SUBW[s]
    cf = WORK / f"subw_{s}.npy"
    if cf.exists():
        _SUBW[s] = np.load(cf)
        return _SUBW[s]
    a = fs(s)
    c = src_cfg(s)
    r0, r1 = round(c["sub_rows"][0] / FSS), round(c["sub_rows"][1] / FSS)
    lo, hi = round(240 / FSS), round(1490 / FSS)
    cc = FSW // 2
    old = feat(s)["sub"]
    cl = classes(s)
    out = np.zeros(len(a), np.float32)
    for i0 in range(0, len(a), 2000):
        blk = np.asarray(a[i0:i0 + 2000, r0:r1]).astype(np.float32)
        col = (blk > 205).mean(1)
        col = (col[:, :-2] + col[:, 1:-1] + col[:, 2:]) / 3
        col = np.pad(col, ((0, 0), (1, 1)))
        on = col > 0.18
        on[:, :lo] = False
        on[:, hi:] = False
        for j in range(len(blk)):
            o = on[j]
            idx = np.nonzero(o[cc - 12:cc + 12])[0]
            v = 0.0
            if len(idx):
                L = R = cc - 12 + int(idx[len(idx) // 2])
                for step in (1, -1):
                    x, gap = (R if step > 0 else L), 0
                    while 0 <= x + step < len(o):
                        x += step
                        if o[x]:
                            gap = 0
                            if step > 0:
                                R = x
                            else:
                                L = x
                        else:
                            gap += 1
                            if gap > 3:
                                break
                v = max(cc - L, R - cc) * FSS
            if cl[i0 + j] == 1:
                v = max(v, float(old[i0 + j]))
            out[i0 + j] = v
    np.save(cf, out)
    _SUBW[s] = out
    return out


# Банк моментов baedon1 (13 мин, «Baedon got too immersed and became a cop lol») — по листам review_baedon1_*.jpg
# (кадр раз в 2 с с субтитрами) и распознаванию речи: (id, с, по, оценка 1–5, мем-категория, панчлайны (с), о чём).
# 0–95 с и 738+ с — вступление/конец с чужим кодом BAEDON и QR — не берём.
SCENES = {
    "baedon1": [
        ("b01", 96, 121, 4, "fail_meme", [101, 108], "первый выход: «경찰 없나요? 이거 경찰?», «야 내 차 타이어»"),
        ("b02", 123, 149, 3, "side_eye_meme", [128, 140], "больница: «자동으로 회복되네», «왜 이렇게 리얼해?»"),
        ("b03", 159, 197, 3, "salute", [180, 186], "медик про работы: «군인 좋은데요?»"),
        ("b04", 197, 240, 3, "rizz_wink", [212, 236], "новичок на машине, «성비가 어떻게 되나요?»"),
        ("b05", 240, 300, 4, "laughing_meme", [262, 284, 290], "механики: «갱이랑 싸우는 거?», «여기 저런 사람 많나요?» ㅋㅋㅋ"),
        ("b06", 300, 340, 4, "salute", [308, 314, 336], "участок полиции: «안녕하세요», «아 네 안녕하세요»"),
        ("b07", 340, 372, 5, "police_meme", [348, 356, 368], "камеры: «하나 있는 거 아닙니까?», «착하게 살아 임마», ㅋㅋㅋ"),
        ("b08", 372, 420, 5, "shocked_meme", [394, 406, 414], "патруль: стрельба, «아 누가 저 총 쐈어요», «이런 싸가지 없는 놈»"),
        ("b09", 420, 441, 4, "side_eye_meme", [426, 434], "«훈련생이 원래 경찰복을 입나?», «경찰 훈련생이 아니라 경찰이에요»"),
        ("b10", 441, 481, 2, "deal_with_it_sunglasses", [446, 452], "машина, «재밌을 거 같은데요 진짜로», «경찰 취직까지 딱 하고»"),
        ("b11", 481, 530, 3, "nervous_sweating", [496, 502, 514], "«운영자가 관리를 빡세게», «RP 안 지키면 밴»"),
        ("b12", 530, 576, 5, "mafia_boss", [548, 552, 566, 572], "банда дразнит, «1명? 이씨 장난하나?», «공권력 낭비다»"),
        ("b13", 576, 600, 4, "nervous_sweating", [582, 590], "«낚이면 안 되겠습니다», «GOD 5명 들어왔어요»"),
        ("b14", 600, 640, 5, "fail_meme", [608, 622, 628, 636], "перестрелка: «경찰 지겠다», «전국 갱 다 온 거 같은데?», «티배깅»"),
        ("b15", 640, 681, 5, "confused_meme", [666, 672, 678], "летучка: «짬이 돼야 여기 앉는데», «사수가 누구예요?»"),
        ("b16", 681, 738, 5, "salute", [698, 706, 716, 730], "«티배깅을 했습니다», «엎드리세요», «경찰 화이팅», «충성»"),
    ],
}


def phrase_bounds(s: str) -> tuple[list[float], list[float]]:
    """Границы фраз по вшитым субтитрам: кадр, где картина субтитров сменилась и держится (новая строка / исчезла)
    → начала (после границы субтитр есть) и концы (до границы он был); только тихие места (звук ниже 45-го
    перцентиля в ±0.12 с) — не режем посреди слова."""
    cf = WORK / f"phr_{s}.json"
    if cf.exists():
        st, en = json.loads(cf.read_text(encoding="utf-8"))
        return st, en
    if not SOURCES[s].get("subs", True):                    # запись без субтитров — паузы речи
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(PROXY / SOURCES[s]["file"]), "-ac", "1", "-ar", "8000",
                              "-f", "f32le", "-"], capture_output=True).stdout
        au = np.frombuffer(raw, np.float32)
        r = np.sqrt((au[: len(au) // 80 * 80].reshape(-1, 80) ** 2).mean(1) + 1e-9)
        r = np.convolve(r, np.ones(25) / 25, "same")          # 0.25 с
        thr = np.percentile(r, 30)
        st, last = [], -9.0
        for i in range(1, len(r) - 1):
            t = i / 100
            if r[i] <= thr and r[i] <= r[i - 1] and r[i] <= r[i + 1] and t - last >= 0.8:
                st.append(round(t, 3))
                last = t
        en = list(st)
        cf.write_text(json.dumps([st, en]), encoding="utf-8")
        return st, en
    a = fs(s)
    r0, r1 = round(840 / FSS), round(1040 / FSS)
    c0, c1 = round(240 / FSS), round(1490 / FSS)
    n = len(a)
    S = np.zeros((n, r1 - r0, c1 - c0), bool)
    for i0 in range(0, n, 3000):
        S[i0:i0 + 3000] = np.asarray(a[i0:i0 + 3000, r0:r1, c0:c1]) > 205
    cnt = S.reshape(n, -1).sum(1)
    bnd = []
    for k in range(2, n - 4):
        x = (S[k] ^ S[k - 1]).sum() / max(1, max(cnt[k], cnt[k - 1]))
        if x > 0.35 and (S[k + 3] ^ S[k]).sum() / max(1, cnt[k]) < 0.3 and (not bnd or k - bnd[-1] >= 6):
            bnd.append(k)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(PROXY / SOURCES[s]["file"]), "-ac", "1", "-ar", "8000",
                          "-f", "f32le", "-"], capture_output=True).stdout
    au = np.frombuffer(raw, np.float32)
    rms = np.sqrt((au[: len(au) // 80 * 80].reshape(-1, 80) ** 2).mean(1) + 1e-9)
    thr = np.percentile(rms, 45)
    st, en = [], []
    T = 25
    for k in bnd:
        t = k / FPS
        i = int(t * 100)
        quiet = rms[max(0, i - 12):i + 12].min() <= thr
        if not quiet:
            continue
        if cnt[k] > T:
            st.append(round(t, 3))
        if cnt[k - 1] > T:
            en.append(round(t + 0.05, 3))
    cf.write_text(json.dumps([st, en]), encoding="utf-8")
    return st, en


def make_moments() -> None:
    """moments.json: сцены SCENES + границы фраз внутри (начала/концы)."""
    out = []
    for s, rows in SCENES.items():
        st, en = phrase_bounds(s)
        for mid, a, b, sc, meme, hot, about in rows:
            ss = [x for x in st if a <= x < b - 2.5]
            ee = [x for x in en if a + 2.5 < x <= b]
            out.append(dict(id=mid, src=s, s=float(a), e=float(b), starts=ss or [float(a)], ends=ee or [float(b)],
                            score=sc, meme=meme, hot=hot, about=about))
            print(f"  {mid}: {a}–{b} с, начал {len(ss)}, концов {len(ee)} — {about}", flush=True)
    for sname, (_t0, dur, meme, about) in RAW_SEGS.items():
        if not fs_path(sname).exists():
            print(f"  {sname}: заготовки нет — пропуск", flush=True)
            continue
        st, en = phrase_bounds(sname)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(PROXY / SOURCES[sname]["file"]), "-ac", "1", "-ar",
                              "8000", "-f", "f32le", "-"], capture_output=True).stdout
        au = np.frombuffer(raw, np.float32)
        r = np.sqrt((au[: len(au) // 800 * 800].reshape(-1, 800) ** 2).mean(1))      # 10 Гц
        hot, order = [], np.argsort(-r)
        for i in order:                                     # громкие места (смех, крик) — панчлайны для мема
            if all(abs(i / 10 - h) > 4 for h in hot) and 3 < i / 10 < dur - 3:
                hot.append(round(i / 10, 1))
            if len(hot) >= max(6, int(dur / 25)):
                break
        for j, a in enumerate(range(1, int(dur) - 20, 60)):   # сцены по ~60 с (в ролике — куски разных сцен)
            b = min(dur - 1.0, a + 60.0)
            out.append(dict(id=f"r{sname[4:]}_{j}", src=sname, s=float(a), e=float(b),
                            starts=[x for x in st if a <= x < b - 4], ends=[x for x in en if a + 4 < x <= b], score=3,
                            meme=meme, hot=[h for h in sorted(hot) if a <= h < b], about=about))
        print(f"  {sname}: {dur} с, пауз {len(st)}, панчлайнов {len(hot)} — {about}", flush=True)
    MOMENTS.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


@__import__("functools").lru_cache(maxsize=200000)
def sub_need(s: str, k0: int, k1: int) -> float:
    """Полуширина субтитров в куске (px исходника, с запасом) — окно геймплея должно их вмещать."""
    if not SOURCES[s].get("subs", True):
        return 0.0
    f = np.minimum(sub_hw(s)[k0:k1], 520.0)                 # шире 1040 px — это HUD рядом с плашкой, не субтитр
    v = float(np.percentile(f, 92)) if len(f) else 0.0
    return max(300.0, v + 24.0)


_FEAT: dict = {}


def feat(s: str) -> dict:
    if s not in _FEAT:
        _FEAT[s] = features(s)
    return _FEAT[s]


_CLS: dict = {}


def cls(s: str) -> np.ndarray:
    if s not in _CLS:
        _CLS[s] = classes(s)
    return _CLS[s]


# ---------------- плашка, рамка вебки, мемы ----------------
def layer_dir() -> Path:
    from core.farm_node import local_dir
    d = local_dir(WORK / "layer_cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


PLATE_W = (700, 740, 780)


def plate_h(pw: int) -> int:
    return G._even(BANNER_BOX[3] * pw / BANNER_BOX[2])


def plate_mov(pw: int) -> Path:
    """Плашка STATEDQVH: баннер korea_onestate2 (анимированный, 6 с) по рамке, ширина pw, с прозрачностью."""
    d = layer_dir()
    out = d / f"plate_{pw}.mov"
    if out.exists():
        return out
    x, y, w, h = BANNER_BOX
    tmp = d / f"plate_{pw}.{os.getpid()}.mov"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(BANNER), "-vf",
                        f"fps={FPS},crop={w}:{h}:{x}:{y},scale={pw}:{plate_h(pw)}:flags=lanczos,format=argb",
                        "-c:v", "qtrle", str(tmp)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    try:
        os.replace(tmp, out)
    except OSError:
        tmp.unlink(missing_ok=True)
    return out


def plate_png(pw: int) -> Path:
    """Плашка STATEDQVH одним кадром (кадр 1 с баннера) — 00:30: анимированный баннер (qtrle) распаковывался и
    переводился в цвет каждый кадр (~14 % процессора сборки), процессор ПК в потолке."""
    d = layer_dir()
    out = d / f"plate_{pw}.png"
    if out.exists():
        return out
    x, y, w, h = BANNER_BOX
    tmp = d / f"plate_{pw}.{os.getpid()}.png"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(BANNER), "-frames:v", "1", "-vf",
                        f"crop={w}:{h}:{x}:{y},scale={pw}:{plate_h(pw)}:flags=lanczos,format=rgba", str(tmp)],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    try:
        os.replace(tmp, out)
    except OSError:
        tmp.unlink(missing_ok=True)
    return out


_PLG: dict = {}


def plate_gray(pw: int) -> tuple[np.ndarray, np.ndarray]:
    """Серый + альфа плашки (кадр 1 с) — для прогноза отпечатков."""
    if pw not in _PLG:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(BANNER), "-frames:v", "1", "-vf",
                              f"crop={BANNER_BOX[2]}:{BANNER_BOX[3]}:{BANNER_BOX[0]}:{BANNER_BOX[1]},"
                              f"scale={pw}:{plate_h(pw)}:flags=area,format=rgba", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        a = np.frombuffer(raw, np.uint8).reshape(plate_h(pw), pw, 4).astype(np.float32)
        lum = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
        _PLG[pw] = (lum, a[..., 3] / 255.0)
    return _PLG[pw]


BG_N = 400                                                    # фонов (тёмные мягкие переливы) — у ролика свой


def bg_array(seed: int, w: int = W, h: int = H) -> np.ndarray:
    """Фон ролика 1080×1920: тёмный цвет + мягкий перелив и 3 пятна света (±10–16 ед.) — вместо пустого чёрного
    (и пустые места кадра у роликов разные)."""
    r = random.Random(seed * 7919 + 17)
    hue = np.array([r.uniform(0.3, 1.0), r.uniform(0.3, 1.0), r.uniform(0.3, 1.0)], np.float32)
    hue = hue / hue.max()
    base = r.uniform(12, 26)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    ang = r.uniform(0, 2 * math.pi)
    g = (np.cos(ang) * x + np.sin(ang) * y)
    v = base + r.uniform(6, 14) * (g - g.mean()) / (np.abs(g - g.mean()).max() + 1e-6)
    for _ in range(3):
        cx, cy, rad = r.uniform(0, 1), r.uniform(0, 1), r.uniform(0.15, 0.4)
        v = v + r.uniform(-10, 16) * np.exp(-(((x - cx) * W / H) ** 2 + (y - cy) ** 2) / (2 * rad ** 2))
    v = np.clip(v, 2, 60)
    return np.clip(v[..., None] * (0.55 + 0.45 * hue[None, None]), 0, 255).astype(np.uint8)


def bg_png(seed: int) -> Path:
    d = layer_dir()
    out = d / f"bg_{seed}.png"
    if out.exists():
        return out
    tmp = out.with_name(out.name + f".{os.getpid()}.png")
    Image.fromarray(bg_array(seed), "RGB").save(tmp, compress_level=3)
    try:
        os.replace(tmp, out)
    except OSError:
        tmp.unlink(missing_ok=True)
    return out


_BGG: dict = {}


def bg_gray4(seed: int) -> np.ndarray:
    """Фон серым в 1/4 — для прогноза отпечатков."""
    if seed not in _BGG:                                    # фон плавный — считаем сразу в 1/4 (в 50 раз быстрее)
        a = bg_array(seed, W // 4, H // 4).astype(np.float32)
        _BGG[seed] = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
    return _BGG[seed]


RING_COL = [(255, 255, 255), (255, 214, 64), (120, 220, 255), (255, 120, 170)]


def ring_png(w: int, h: int, b: int, rad: int, col: int) -> Path:
    """Рамка окна вебки: скруглённая обводка + углы снаружи скругления — чёрные (фон)."""
    d = layer_dir()
    out = d / f"ring_{w}x{h}_{b}_{rad}_{col}.png"
    if out.exists():
        return out
    tw, th = w + 2 * b, h + 2 * b
    im = Image.new("RGBA", (tw, th), (0, 0, 0, 255))
    m = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(m).rounded_rectangle((b, b, b + w - 1, b + h - 1), rad, fill=255)
    im.putalpha(Image.eval(m, lambda v: 255 - v))
    ImageDraw.Draw(im).rounded_rectangle((b // 2, b // 2, tw - 1 - b // 2, th - 1 - b // 2), rad + b // 2,
                                         outline=RING_COL[col] + (255,), width=b)
    tmp = out.with_name(out.name + f".{os.getpid()}.png")
    im.save(tmp)
    try:
        os.replace(tmp, out)
    except OSError:
        tmp.unlink(missing_ok=True)
    return out


MEME_N = 30                                                   # мем — ровно 1 с
POP_IN = [0.55, 0.85, 1.08, 1.03, 1.0]
POP_OUT = [0.9, 0.62, 0.3]


# мемы Tenor (пул korea_onestate1 batch 2) — только просмотренные (лист output/_work/1692/memesheet/all.jpg):
# без чёрных/пустых начал и случайных кадров
MEME_OK = {
    "laughing_meme": "00 01 02 03 04 07 11", "shocked_meme": "03 04 05 06 09 10",
    "police_meme": "01 02 06 07 09 10 11", "salute": "01 02 03 04 05 06 08 09 10 11",
    "side_eye_meme": "00 01 03 04 05 07 08 11", "confused_meme": "01 03 04 06 09 10",
    "deal_with_it_sunglasses": "00 01 02 04 05 07 08 09 10 11", "nervous_sweating": "00 01 02 03 05 06 07 08 09 10 11",
    "speed_fast_meme": "00 01 02 03 04 06 07 08 09 10 11", "fail_meme": "00 01 02 03 04 07 09 10",
    "mafia_boss": "00 01 03 04 05 06 08 09 10 11", "blushing_shy": "00 01 02 03 04 05 06 07 08 09 10 11",
    "broke_no_money_meme": "00 01 02 04 05 07 08 09 10 11", "tired_meme": "02 03 05 06 07 08 10",
    "rizz_wink": "00 01 03 04 05 06 07 08 09 10 11",
}


def meme_clips(cat: str) -> list[Path]:
    ok = set(MEME_OK.get(cat, "").split())
    return sorted(p for p in (MEME_DIR / cat).glob("*.mp4") if p.name[:2] in ok)


def meme_frames(clip: Path, side: int) -> tuple[Path, int, int]:
    """Стикер 1 с: мем (поля обрезаны) → карточка со скруглением, белой рамкой и тенью, «выскакивает» и сжимается в
    конце. → (папка m_000…m_029.png, ширина, высота холста)."""
    key = hashlib.md5(f"{clip.parent.name}/{clip.name}|{side}|v1".encode()).hexdigest()[:14]
    d = layer_dir() / f"meme_{key}"
    if (d / "ok").exists():
        w, h = (int(v) for v in (d / "ok").read_text().split())
        return d, w, h
    tmp = d.with_name(d.name + f".tmp{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    pw, ph = (int(v) for v in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                               "stream=width,height", "-of", "csv=p=0", str(clip)], capture_output=True,
                                              text=True).stdout.strip().split(",")[:2])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", f"fps={FPS}", "-frames:v", "90", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, ph, pw, 3)
    lit = [i for i in range(len(fr)) if fr[i].mean() > 25]          # тёмное начало клипа (затемнение) — мимо
    if lit and lit[0] > 0 and len(fr) - lit[0] >= MEME_N:
        fr = fr[lit[0]:]
    av = fr[:: max(1, len(fr) // 10)].astype(np.float32).mean(0).mean(2)
    rows, cols = np.where(av.mean(1) > 14)[0], np.where(av.mean(0) > 14)[0]
    y0, y1 = (int(rows[0]), int(rows[-1]) + 1) if len(rows) > 4 else (0, ph)
    x0, x1 = (int(cols[0]), int(cols[-1]) + 1) if len(cols) > 4 else (0, pw)
    fr = fr[:, y0:y1, x0:x1]
    hh, ww = fr.shape[1:3]
    s = side / max(ww, hh)
    w2, h2 = G._even(ww * s), G._even(hh * s)
    bd, rad, pad = 9, 26, 26
    cw, ch = w2 + 2 * bd, h2 + 2 * bd
    big = (G._even((cw + 2 * pad) * 1.1), G._even((ch + 2 * pad) * 1.1))
    sh = Image.new("L", (cw + 2 * pad, ch + 2 * pad), 0)
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 8, pad + cw, pad + ch + 8), rad + bd, fill=120)
    sh = sh.filter(ImageFilter.GaussianBlur(11))
    white = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(white).rounded_rectangle((0, 0, cw - 1, ch - 1), rad + bd, fill=255)
    mk = Image.new("L", (w2, h2), 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, w2 - 1, h2 - 1), rad, fill=255)
    for i in range(MEME_N):
        card = Image.new("RGBA", sh.size, (0, 0, 0, 0))
        card.putalpha(sh)
        card.paste(Image.new("RGBA", (cw, ch), (255, 255, 255, 255)), (pad, pad), white)
        im = Image.fromarray(fr[min(i, len(fr) - 1) if len(fr) >= MEME_N else i % len(fr)]).resize(
            (w2, h2), Image.Resampling.LANCZOS)
        card.paste(im.convert("RGBA"), (pad + bd, pad + bd), mk)
        k = POP_IN[i] if i < len(POP_IN) else (POP_OUT[i - (MEME_N - len(POP_OUT))] if i >= MEME_N - len(POP_OUT) else 1.0)
        c2 = card.resize((max(2, round(card.width * k)), max(2, round(card.height * k))), Image.Resampling.BILINEAR)
        cv = Image.new("RGBA", big, (0, 0, 0, 0))
        cv.alpha_composite(c2, ((big[0] - c2.width) // 2, (big[1] - c2.height) // 2))
        cv.save(tmp / f"m_{i:03d}.png", compress_level=1)
    (tmp / "ok").write_text(f"{big[0]} {big[1]}")
    try:
        os.replace(tmp, d)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
    return d, big[0], big[1]


_MSZ: dict = {}


def meme_size(side: int, clip: Path) -> tuple[int, int]:
    """Размер холста стикера без рендера (по пропорциям клипа) — для плана."""
    if (side, str(clip)) in _MSZ:
        return _MSZ[(side, str(clip))]
    _MSZ[(side, str(clip))] = _meme_size(side, clip)         # примерно (без обрезки полей) — для выбора кандидата
    return _MSZ[(side, str(clip))]


_DIMS: dict = {}


def clip_dims(clip: Path) -> tuple[int, int]:
    """Размер клипа мема (кэш WORK/meme_dims.json — ffprobe под нагрузкой ~0.8 с)."""
    cf = WORK / "meme_dims.json"
    if not _DIMS and cf.exists():
        _DIMS.update(json.loads(cf.read_text(encoding="utf-8")))
    k = f"{clip.parent.name}/{clip.name}"
    if k not in _DIMS:
        _DIMS[k] = [int(v) for v in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                                     "stream=width,height", "-of", "csv=p=0", str(clip)],
                                                    capture_output=True, text=True).stdout.strip().split(",")[:2]]
        try:
            cf.write_text(json.dumps(_DIMS), encoding="utf-8")
        except OSError:
            pass
    return tuple(_DIMS[k])


def _meme_size(side: int, clip: Path) -> tuple[int, int]:
    pw, ph = clip_dims(clip)
    s = side / max(pw, ph)
    cw, ch = G._even(pw * s) + 18, G._even(ph * s) + 18
    return G._even((cw + 52) * 1.1), G._even((ch + 52) * 1.1)


# ---------------- план ролика ----------------
CAT_W = {}


_PAIRS: dict = {}


def pairs_of(m: dict) -> list[tuple[float, float]]:
    """Куски момента «начало фразы → конец фразы» 2.5–16 с, где кадров без вебки (приближения монтажёра, меню)
    не больше 6."""
    if m["id"] not in _PAIRS:
        cl = cls(m["src"])
        out = []
        for a in m["starts"]:
            for e in m["ends"]:
                if 2.5 <= e - a <= 16.0:
                    k0, k1 = round((a - 0.08) * FPS), round(e * FPS)
                    if (cl[k0:k1] == 2).sum() <= 6:
                        out.append((a, e))
        _PAIRS[m["id"]] = out
    return _PAIRS[m["id"]]


def pick_pieces(rng: random.Random, nf: int, src: str, use: dict) -> list[dict] | None:
    """1–3 куска (15 с) / 1–4 (21 с) — фразы целиком из моментов одного исходника, сумма = nf кадров. Конец ролика —
    через 0–0.6 с после конца фразы (затухание 0.3 с)."""
    ms = [m for m in moments() if m["src"] == src and pairs_of(m)]
    if not ms:
        return None
    mm = {m["id"]: m for m in ms}
    dur = nf / FPS
    k_max = 3 if dur <= 16 else 4
    for _ in range(40):
        k = rng.choice([1, 2, 2, 3] if k_max == 3 else [2, 2, 3, 3, 4])
        pcs, used, t = [], set(), 0.0
        ok = True
        for _j in range(k - 1):
            rest = dur - t
            pool = [m for m in ms if m["id"] not in used]
            if not pool:
                ok = False
                break
            wts = [m["score"] ** 2 / (1.0 + use.get(m["id"], 0) / 8.0) for m in pool]
            m = rng.choices(pool, wts)[0]
            pr = [(a, e) for a, e in pairs_of(m) if e - a <= rest - 3.0]
            if not pr:
                ok = False
                break
            a, e = rng.choice(pr)
            used.add(m["id"])
            pcs.append(dict(mid=m["id"], a=round(a, 3), b=round(e + 0.1, 3)))
            t += e + 0.1 - a
        if not ok:
            continue
        rest = dur - t
        last = [(m["id"], a, e) for m in ms if m["id"] not in used for a, e in pairs_of(m) if -0.6 <= e - (a + rest) <= 0.0]
        if not last:
            continue
        wl = [mm[x[0]]["score"] ** 2 / (1.0 + use.get(x[0], 0) / 8.0) for x in last]
        mid, a, e = rng.choices(last, wl)[0]
        pcs.append(dict(mid=mid, a=round(a, 3), b=round(a + rest, 3)))
        break
    else:
        return None
    out, f = [], 0
    for i, p in enumerate(pcs):
        k0 = max(0, round((p["a"] - 0.08) * FPS))
        n = (nf - f) if i == len(pcs) - 1 else round((p["b"] - p["a"] + 0.08) * FPS)
        out.append(dict(p, k0=k0, n=int(n)))
        f += n
    if any(p["n"] < 60 for p in out) or f != nf:
        return None
    if len(out) > 1:                                         # сильнейший кусок — первым (зацепка)
        head = max(out[:-1], key=lambda p: mm[p["mid"]]["score"])
        if mm[head["mid"]]["score"] > mm[out[0]["mid"]]["score"]:
            out.remove(head)
            out.insert(0, head)
    n_src = len(fs(src))
    cl = cls(src)
    for p in out:
        if p["k0"] + p["n"] + 4 >= n_src or (cl[p["k0"]:p["k0"] + p["n"]] == 2).sum() > 8:
            return None
    return out


def cam_box(src: str, kind: int, zoom: float, face_k: int = 0) -> tuple[int, int, int, int]:
    """Окно вебки в кадре исходника (aspect 3:2): kind 0 — угол с вебкой, 1 — лицо из вставки на весь экран;
    zoom > 1 — ближе к лицу (начало ролика)."""
    c = src_cfg(src)
    if kind == 1:
        cx, cy, fh = face_of(src, face_k)
        w = min(1600.0, max(520.0, fh * 2.9)) / zoom
        cy += fh * 0.08
    else:
        x, y, w0, h0 = c["cam"]
        w = w0 / zoom
        fx, fy = c["cam_face"]
        cx = x + w0 / 2 + (fx - (x + w0 / 2)) * (1 - 1 / zoom)
        cy = y + h0 / 2 + (fy - (y + h0 / 2)) * (1 - 1 / zoom)
    if kind == 1:                                           # окно лица — выше вшитых субтитров (их не дублируем)
        w = min(w, (c["sub_rows"][0] - 14) * 1.5)
    w = G._even(w)
    h = G._even(w / 1.5)
    x0 = G._even(min(SW - w, max(0, cx - w / 2)))
    ymax = SH - h if kind != 1 else c["sub_rows"][0] - 14 - h
    y0 = G._even(min(ymax, max(0, cy - h / 2)))
    return x0, y0, w, h


def cam_segments(src: str, pcs: list[dict], n0: int, zoom0: float) -> list[list]:
    """Окно вебки по кадрам кусков: [кусок, кадр от, кадр до, (x, y, w, h)] — смена при вставке «лицо на весь
    экран» и после начала ролика (первые n0 кадров — приближение zoom0)."""
    cl = cls(src)
    segs = []
    f = 0
    for j, p in enumerate(pcs):
        cur = None
        for i in range(p["n"]):
            kind = 1 if cl[p["k0"] + i] == 1 else 0
            z = zoom0 if f + i < n0 else 1.0
            box = cam_box(src, kind, z, p["k0"] + i)
            if cur and cur[3] == box:
                cur[2] = i + 1
            else:
                cur = [j, i, i + 1, box]
                segs.append(cur)
        f += p["n"]
    # короткие (< 8 кадров) вставки — к соседу (не мелькать)
    changed = True
    while changed:
        changed = False
        for q in range(len(segs)):
            j, a, b, box = segs[q]
            if b - a < 8 and len(segs) > 1:
                nb = q - 1 if q > 0 and segs[q - 1][0] == j else (q + 1 if q + 1 < len(segs) and segs[q + 1][0] == j else None)
                if nb is None:
                    continue
                lo, hi = min(a, segs[nb][1]), max(b, segs[nb][2])
                segs[nb] = [j, lo, hi, segs[nb][3]]
                del segs[q]
                changed = True
                break
    return segs


def band_window(rng: random.Random, src: str, pcs: list[dict], cw_lo: float, cw_hi: float,
                tall: bool = False) -> dict | None:
    """Окно геймплея в исходнике: вмещает субтитры (по ширине с запасом и так, чтобы в ролике они легли в x 140–940),
    без QR; y — от верха HUD до низа субтитров (+ запас)."""
    c = src_cfg(src)
    if not c.get("subs", True):                             # запись без субтитров: окно свободнее (зум, сдвиг)
        cw = G._even(rng.uniform(cw_lo, cw_hi))
        y1 = rng.uniform(c["y1_min"], c["y1_max"])
        y0 = rng.uniform(0, min(150 if tall else 330, y1 - 560))
        x1max = c["x1_max"] if y1 > c["cam"][1] + 30 else SW
        if cw > x1max:
            return None
        x0 = rng.uniform(0, x1max - cw)
        qx1, qy1 = c["qr"][2], c["qr"][3]
        if x0 < qx1 and y0 < qy1:
            if rng.random() < 0.5 and qx1 <= x1max - cw:
                x0 = rng.uniform(qx1, x1max - cw)
            else:
                y0 = rng.uniform(qy1, min(qy1 + 120, y1 - 520))
        return dict(cw=cw, ch=G._even(y1 - y0), x0=G._even(x0), y0=G._even(y0), hw=0)
    hw = max(sub_need(src, p["k0"], p["k0"] + p["n"]) for p in pcs)
    lo = max(cw_lo, 2 * hw + 40, hw * W / 420.0)
    hi = min(cw_hi, SW)
    if lo > hi:
        return None
    cw = G._even(rng.uniform(lo, hi))
    sx = 960 - hw, 960 + hw                                  # субтитры в исходнике
    # центр окна: субтитры внутри окна и в ролике в x 140–940
    s = W / cw
    x_lo = max(0.0, sx[1] - (960 / s), sx[1] + 20 - cw)
    x_hi = min(SW - cw, sx[0] - (120 / s), sx[0] - 20, c.get("x1_max", SW) - cw)
    if x_lo > x_hi:
        return None
    x0 = rng.uniform(x_lo, x_hi)
    y1 = rng.uniform(c["y1_min"], c["y1_max"])
    y0 = rng.uniform(c.get("y0_min", 0), min(330, y1 - 640))
    qx1, qy1 = c["qr"][2], c["qr"][3]
    if x0 < qx1 and y0 < qy1:                               # QR исходника — мимо (сдвиг вправо или вниз)
        if rng.random() < 0.5 and qx1 <= x_hi:
            x0 = rng.uniform(qx1, x_hi)
        else:
            y0 = rng.uniform(qy1, min(qy1 + 120, y1 - 600))
    ch = y1 - y0
    return dict(cw=cw, ch=G._even(ch), x0=G._even(x0), y0=G._even(y0), hw=round(hw))


def sub_src_rows(c: dict, y0: float, ch: float) -> tuple[float, float]:
    """Строки субтитров в исходнике; у записи без субтитров — низ окна геймплея (для тех же проверок места)."""
    if not c.get("subs", True):
        return y0 + ch - 130, y0 + ch - 50
    return c["sub_rows"]


def sub_rows_out(L: dict, src: str) -> tuple[int, int]:
    c = src_cfg(src)
    s = L["bh"] / L["ch"]
    r0, r1 = sub_src_rows(c, L["y0"], L["ch"])
    return round(L["yb"] + (r0 - L["y0"]) * s), round(L["yb"] + (r1 - L["y0"]) * s)


def layout(rng: random.Random, src: str, pcs: list[dict]) -> dict | None:
    """Раскладка ролика (семейство + размеры + места), кадр заполнен сверху донизу безопасной зоны:
    F1 вебка → плашка → геймплей; F2 плашка → вебка → геймплей; F3 геймплей (окошко вебки в верхнем углу) → плашка;
    F4 вебка → геймплей → плашка. Проверки: субтитры в y ≤ 1532 и x 140–940, плашка в безопасной зоне и не на
    вебке/геймплее, окошко F3 не на субтитрах."""
    c = src_cfg(src)
    for _ in range(150):
        fam = rng.choice(["F1", "F1", "F2", "F2", "F3", "F4"])
        pw = rng.choice(PLATE_W)
        ph = plate_h(pw)
        xp = G._even((W - pw) / 2 + rng.uniform(-8, 8))
        rngw = {"F1": (1160, 1560), "F2": (1160, 1560), "F3": (1100, 1360), "F4": (1240, 1600)}[fam]
        if not c.get("subs", True):
            rngw = {"F1": (960, 1540), "F2": (960, 1540), "F3": (900, 1150), "F4": (1100, 1540)}[fam]
        bw = band_window(rng, src, pcs, *rngw, tall=fam == "F3")
        if not bw:
            continue
        bh = G._even(bw["ch"] * W / bw["cw"])
        f1 = (sub_src_rows(c, bw["y0"], bw["ch"])[1] - bw["y0"]) / bw["ch"]   # низ субтитров — доля высоты окна
        g1, g2 = rng.uniform(10, 24), rng.uniform(6, 20)
        ytop = rng.uniform(96, 170)
        if fam in ("F1", "F2"):
            yb = rng.uniform(1450, 1530) - f1 * bh
            if fam == "F1":
                camh = min(700.0, yb - g2 - ph - g1 - ytop)
            else:
                yp0 = rng.uniform(200, 232)
                camh = min(640.0, yb - g2 - (yp0 + ph + g1))
            camw = min(1040.0, camh * 1.5)
            camh = camw / 1.5
            if camw < 600:
                continue
            if fam == "F1":
                yc = yb - g2 - ph - g1 - camh
                yp = yc + camh + g1
            else:
                yp = yp0
                yc = yb - g2 - camh
        elif fam == "F4":
            yp = rng.uniform(1310, 1528 - ph)
            yb = yp - g1 - bh
            camh = min(660.0, yb - g2 - ytop)
            camw = min(1040.0, camh * 1.5)
            camh = camw / 1.5
            if camw < 600:
                continue
            yc = yb - g2 - camh
        else:                                               # F3: низ плашки — 1380–1500, окошко вебки над углом
            yp = rng.uniform(1380, 1500) - ph
            yb = max(rng.uniform(150, 200), yp - g1 - bh)
            camw = rng.uniform(440, 540)
            camh = camw / 1.5
            yc = yb - rng.uniform(0, 36)
            yp = yb + bh + g1
        camw, camh = G._even(camw), G._even(camw / 1.5)
        if fam == "F3":
            xc = rng.choice([20, W - camw - 20])
        elif camw >= W - 70:
            xc = (W - camw) // 2
        else:
            xc = rng.choice([(W - camw) // 2, (W - camw) // 2, 28, W - camw - 28])
        L = dict(fam=fam, pw=pw, ph=ph, xp=xp, bh=bh, yb=G._even(yb), camw=camw, camh=camh, xc=G._even(xc),
                 yc=G._even(yc), yp=G._even(yp), **bw)
        s0, s1 = sub_rows_out(L, src)
        if s1 > 1532 or s0 < 220 or L["yb"] + bh > H - 10 or L["yc"] < 60:
            continue
        if check_box(W, H, (L["xp"], L["yp"], L["xp"] + pw, L["yp"] + ph)):
            continue
        if fam == "F3" and L["yc"] + camh + 8 > s0:
            continue
        L["ring"] = rng.choice([6, 8])
        L["rad"] = rng.choice([22, 30, 38])
        L["rcol"] = rng.randrange(len(RING_COL))
        return L
    return None


def plan(rng: random.Random, nf: int, src: str, use: dict) -> dict | None:
    pcs = None
    for _ in range(20):
        pcs = pick_pieces(rng, nf, src, use)
        if pcs:
            break
    if not pcs:
        return None
    L = layout(rng, src, pcs)
    if not L:
        return None
    n0 = rng.randint(36, 54)
    z0 = round(rng.uniform(1.3, 1.55), 3)
    mm = {m["id"]: m for m in moments()}
    # мем: в панчлайн одного из кусков (hot), не в первые 1.3 с и не в последние 1.2 с
    f, cands = 0, []
    for p in pcs:
        m = mm[p["mid"]]
        for hot in m.get("hot", []):
            ff = f + round((hot - p["a"]) * FPS)
            if 40 <= ff <= nf - 36 and p["k0"] <= p["k0"] + (ff - f) < p["k0"] + p["n"]:
                cands.append((ff, m.get("meme") or "laughing_meme"))
        f += p["n"]
    if cands:
        mf, cat = rng.choice(cands)
    else:
        mf = rng.randint(60, nf - 60)
        cat = mm[pcs[0]["mid"]].get("meme") or "laughing_meme"
    clips = meme_clips(cat) or meme_clips("laughing_meme")
    clip = rng.choice(clips)
    side = rng.choice([400, 440, 480, 520])
    mw, mh = meme_size(side, clip)
    s0, _s1 = sub_rows_out(L, src)
    zone_y = (L["yb"] + 10, s0 - 10)
    if L["fam"] == "F3":
        zone_y = (max(zone_y[0], L["yc"] + L["camh"] + 10), zone_y[1])
    if zone_y[1] - zone_y[0] < mh * 0.8:
        side = 360
        mw, mh = meme_size(side, clip)
    my = G._even(rng.uniform(zone_y[0] - mh * 0.08, max(zone_y[0] - mh * 0.08, zone_y[1] - mh * 0.92)))
    mx = G._even(rng.uniform(30, W - mw - 30))
    L["bg"] = rng.randrange(BG_N)
    pp = dict(src=src, nf=nf, pcs=pcs, L=L, n0=n0, z0=z0, meme=dict(clip=str(clip.relative_to(ROOT)), side=side,
              f=mf, x=mx, y=my, w=mw, h=mh, boom=str(rng.choice(BOOMS).relative_to(ROOT))))
    pp["cam"] = cam_segments(src, pcs, n0, z0)
    pp["_zone"] = zone_y
    return pp


def finalize_meme(pp: dict) -> None:
    """Выбранному плану — точный холст стикера (поля клипа обрезаны; кадры готовятся один раз, кэш) и место в той же
    зоне (над субтитрами, в полосе геймплея)."""
    me = pp["meme"]
    _d, w, h = meme_frames(ROOT / me["clip"], me["side"])
    cx, cy = me["x"] + me["w"] / 2, me["y"] + me["h"] / 2
    z0, z1 = pp.pop("_zone", (pp["L"]["yb"], pp["L"]["yb"] + pp["L"]["bh"]))
    y = min(max(cy - h / 2, z0 - h * 0.08), max(z0 - h * 0.08, z1 - h * 0.92))
    x = min(max(cx - w / 2, 30), W - w - 30)
    me.update(w=w, h=h, x=G._even(x), y=G._even(y))


# ---------------- прогноз отпечатков (главный процесс, видеокарта) ----------------
PRED_STEP = 5                                                # 6 к/с


def predict(pps: list[dict], dev: str):
    """Отпечатки полосы STRIP каждого 5-го кадра (прямые + зеркальные, ±1 half) — модель раскладки в 1/4:
    геймплей и вебка — roi_align из кадров 1/6, плашка — серой с альфой. → список тензоров (n, 512)."""
    import torch
    import torch.nn.functional as F
    from torchvision.ops import roi_align
    out = []
    q = 4
    cw4, ch4 = W // q, H // q
    for pp in pps:
        src, L = pp["src"], pp["L"]
        a = fs(src)
        fl, ks, cb = [], [], []
        segs = pp["cam"]
        f = 0
        for j, p in enumerate(pp["pcs"]):
            for i in range(0, p["n"]):
                if (f + i) % PRED_STEP == 0:
                    fl.append(f + i)
                    ks.append(p["k0"] + i)
                    box = next(s_[3] for s_ in segs if s_[0] == j and s_[1] <= i < s_[2])
                    cb.append(box)
            f += p["n"]
        ks = np.asarray(ks)
        x = torch.from_numpy(np.ascontiguousarray(a[ks])).to(dev).float()[:, None]
        n = len(ks)
        ar = torch.arange(n, device=dev, dtype=torch.float32)[:, None]
        bb = torch.tensor([[L["x0"] / FSS, L["y0"] / FSS, (L["x0"] + L["cw"]) / FSS, (L["y0"] + L["ch"]) / FSS]],
                          device=dev).repeat(n, 1)
        band = roi_align(x, torch.cat([ar, bb], 1), (L["bh"] // q, cw4), 1.0, 2, True)[:, 0]
        cbt = torch.tensor([[bx / FSS, by / FSS, (bx + bw) / FSS, (by + bh_) / FSS] for bx, by, bw, bh_ in cb],
                           device=dev, dtype=torch.float32)
        cam = roi_align(x, torch.cat([ar, cbt], 1), (L["camh"] // q, L["camw"] // q), 1.0, 2, True)[:, 0]
        can = torch.from_numpy(bg_gray4(L.get("bg", 0))).to(dev)[None].repeat(n, 1, 1) if "bg" in L else \
            torch.zeros((n, ch4, cw4), device=dev)
        yb = L["yb"] // q
        can[:, yb:yb + band.shape[1]] = band[:, :max(0, ch4 - yb)]
        yc, xc = L["yc"] // q, L["xc"] // q
        hh, ww = cam.shape[1:]
        can[:, yc:yc + hh, xc:xc + ww] = cam[:, :ch4 - yc, :cw4 - xc]
        lum, al = plate_gray(L["pw"])
        lum4 = torch.from_numpy(lum).to(dev)[None, None]
        al4 = torch.from_numpy(al.astype(np.float32)).to(dev)[None, None]
        lum4 = F.avg_pool2d(lum4, q)[0, 0]
        al4 = F.avg_pool2d(al4, q)[0, 0]
        yp, xp = L["yp"] // q, L["xp"] // q
        ph_, pw_ = lum4.shape
        reg = can[:, yp:yp + ph_, xp:xp + pw_]
        can[:, yp:yp + ph_, xp:xp + pw_] = reg * (1 - al4[:reg.shape[1], :reg.shape[2]]) + \
            lum4[:reg.shape[1], :reg.shape[2]] * al4[:reg.shape[1], :reg.shape[2]]
        st = can[:, STRIP[0] // q:STRIP[1] // q][:, None]
        g = F.adaptive_avg_pool2d(st, (16, 17))[:, 0]
        hd = (g[:, :, 1:] > g[:, :, :-1]).reshape(n, -1)
        gm = torch.flip(g, (2,))
        hm = (gm[:, :, 1:] > gm[:, :, :-1]).reshape(n, -1)
        out.append(torch.cat([hd, hm], 1).half() * 2 - 1)
        del x, band, cam, can
    return out


class Bank:
    """Прямые отпечатки ±1 (half) по исходнику — кусками по CH строк (01:50: один растущий буфер при переразмещении
    требовал старый + новый > 10 % видеопамяти → нехватка памяти torch; куски не переразмещаются)."""
    CH = 16384                                               # кусок 16384×256 half = 8 МБ

    def __init__(self, dev: str, cap: int = 0):
        import torch
        self.torch, self.dev = torch, dev
        self.dt = torch.half if dev != "cpu" else torch.float32
        self.bufs: list = []                                 # [(тензор CH×256, тензор vid CH)]
        self.fill = 0                                        # заполнено в последнем куске
        self.n = self.nv = 0
        self.names: list[str] = []

    def add(self, h01: np.ndarray | None = None, name: str = "", pm=None) -> None:
        """h01 (n, ≥256) 0/1 — настоящие отпечатки; или pm — тензор ±1 (n, 512) прогноза (берутся прямые)."""
        torch = self.torch
        c = pm[:, :256].to(self.dt) if pm is not None else \
            torch.from_numpy(np.asarray(h01)[:, :256].astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        i = 0
        while i < len(c):
            if not self.bufs or self.fill == self.CH:
                self.bufs.append((torch.empty((self.CH, 256), dtype=self.dt, device=self.dev),
                                  torch.empty(self.CH, dtype=torch.int64, device=self.dev)))
                self.fill = 0
            bb, vv = self.bufs[-1]
            k = min(self.CH - self.fill, len(c) - i)
            bb[self.fill:self.fill + k] = c[i:i + k]
            vv[self.fill:self.fill + k] = self.nv
            self.fill += k
            i += k
        self.n += len(c)
        self.nv += 1
        self.names.append(name)

    def hits(self, q, thr: int, rev: bool = False) -> tuple[int, str]:
        """q (n, 512) ±1: прямые и зеркальные кадры кандидата против банка → (худшая пара: число кадров, имя)."""
        torch = self.torch
        if not self.n:
            return 0, ""
        n = len(q)
        qq = torch.cat([q[:, :256], q[:, 256:]]).to(self.dt)
        js, vs = [], []
        rv = torch.zeros(self.nv, device=self.dev)
        with torch.no_grad():
            for ci, (bb, vv) in enumerate(self.bufs):
                L_ = self.fill if ci == len(self.bufs) - 1 else self.CH
                b = bb[:L_]
                m = (qq @ b.T) >= (256 - 2 * thr)           # (256 − скаляр)/2 ≤ thr без копий во float (память)
                ma = m[:n] | m[n:]
                del m
                if bool(ma.any()):
                    nz = ma.nonzero()
                    js.append(nz[:, 0])
                    vs.append(vv[nz[:, 1]])
                    if rev:
                        rv.index_add_(0, vv[:L_], ma.any(0).float())
                del ma
        if not js:
            return 0, ""
        j, v = torch.cat(js), torch.cat(vs)
        key = torch.unique(v * n + j)
        score = torch.bincount(key // n, minlength=self.nv).float() + rv
        return int(score.max().item()), self.names[int(score.argmax().item())]


# ---------------- звук ----------------
def load_audio(path: Path, t0: float, dur: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t0):.4f}", "-t", f"{dur:.4f}", "-i", str(path),
                          "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    need = int(round(dur * SR))
    if len(a) < need:
        a = np.concatenate([a, np.zeros((need - len(a), 2), np.float32)])
    return a[:need]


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


def build_audio(pp: dict, dest: Path) -> None:
    """Звук кусков исходника (стыки — 20 мс), «бум» мема, громкость ~−15, конец — затухание 0.3 с."""
    src = PROXY / SOURCES[pp["src"]]["file"]
    parts = []
    for p in pp["pcs"]:
        a = load_audio(src, p["k0"] / FPS, p["n"] / FPS)
        fd = int(0.02 * SR)
        a[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
        a[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        parts.append(a)
    mix = np.concatenate(parts)
    n_total = pp["nf"] * SR // FPS
    mix = mix[:n_total]
    if len(mix) < n_total:
        mix = np.concatenate([mix, np.zeros((n_total - len(mix), 2), np.float32)])
    gl = loud_db(mix)
    if gl > -60:
        mix *= 10 ** ((-16.0 - gl) / 20)
    me = pp["meme"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ROOT / me["boom"]), "-ac", "2", "-ar", str(SR), "-f", "f32le",
                          "-"], capture_output=True).stdout
    bm = np.frombuffer(raw, np.float32).reshape(-1, 2)[: int(1.2 * SR)].copy()
    bl = loud_db(bm)
    bm *= 10 ** ((-15.5 - bl) / 20) if bl > -60 else 1.0
    b0 = me["f"] * SR // FPS + int(0.03 * SR)
    seg = mix[b0:b0 + len(bm)]
    seg += bm[:len(seg)]
    fo = int(0.3 * SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    fi = int(0.04 * SR)
    mix[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mix = (0.9 * np.tanh(mix / 0.9)).astype(np.float32)
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
TIMES: dict = {}


def render(pp: dict, dest: Path, keep: Path) -> None:
    """Куски: h264_cuvid (кадры в память) → split: геймплей crop/scale и окно вебки crop/scale по отрезкам → concat →
    фон (pad) + вебка + рамка + плашка + мем обычным overlay → NVENC."""
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(pp, keep / "a.wav")
    L, src = pp["L"], pp["src"]
    proxy = PROXY / SOURCES[src]["file"]
    nf = pp["nf"]
    ins, fc = [], []
    pcs = pp["pcs"]
    ring_png(L["camw"], L["camh"], L["ring"], L["rad"], L["rcol"])   # слои — заранее (кэш), до мест распаковщика
    meme_frames(ROOT / pp["meme"]["clip"], pp["meme"]["side"])
    plate_png(L["pw"])
    if "bg" in L:
        bg_png(L["bg"])
    import contextlib as _cl
    es = _cl.ExitStack()
    # 23:50: процессор ПК освободился (~30 %), а места распаковщиков (≤ 4 на сборщик) и видеопамять (< 5500 МБ) —
    # узкое место: куски распаковывает видеокарта, если места есть сразу, иначе процессор (ждать не нужно)
    gpu_dec = es.enter_context(dec_slot(len(pcs), wait=False)) if os.environ.get("K1692_CPU_DEC") != "1" else False
    for j, p in enumerate(pcs):
        ss = max(0.0, (p["k0"] - 0.5) / FPS)
        segs = [s for s in pp["cam"] if s[0] == j]
        # 22.11 22:45 (COMMON_RULES 17 «фокус на видюхах»): распаковка — h264_cuvid, сразу вырез общей рамки окна
        # геймплея и окон вебки (кадры в обычную память); дальше обычные crop/scale
        ux0 = min([L["x0"]] + [b_[0] for *_r, b_ in segs]) // 2 * 2
        uy0 = min([L["y0"]] + [b_[1] for *_r, b_ in segs]) // 2 * 2
        ux1 = min(SW, max([L["x0"] + L["cw"]] + [b_[0] + b_[2] for *_r, b_ in segs]) + 1) // 2 * 2
        uy1 = min(SH, max([L["y0"] + L["ch"]] + [b_[1] + b_[3] for *_r, b_ in segs]) + 1) // 2 * 2
        if gpu_dec:
            gi = G.gpu_input(proxy, crop=(ux0, uy0, ux1 - ux0, uy1 - uy0))
            gi[2:2] = ["-surfaces", "8"]                      # меньше видеопамяти на распаковщик (ноутбук — снимается)
            ins += ["-ss", f"{ss:.4f}", "-t", f"{p['n'] / FPS + 0.6:.4f}", *gi]
            pre = ""
        else:
            ins += ["-threads", "3", "-ss", f"{ss:.4f}", "-t", f"{p['n'] / FPS + 0.6:.4f}", "-i", str(proxy)]
            pre = f"crop={ux1 - ux0}:{uy1 - uy0}:{ux0}:{uy0},"
        fc.append(f"[{j}:v]{pre}setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=4,trim=end_frame={p['n']},"
                  f"setpts=PTS-STARTPTS,split={1 + len(segs)}[pb{j}]" + "".join(f"[pc{j}_{q}]" for q in range(len(segs))))
        fc.append(f"[pb{j}]crop={L['cw']}:{L['ch']}:{L['x0'] - ux0}:{L['y0'] - uy0},scale={W}:{L['bh']}:flags=bilinear,"
                  f"format=yuv420p,setsar=1[b{j}]")
        for q, (_j, a, b, (bx, by, bw, bh_)) in enumerate(segs):
            fc.append(f"[pc{j}_{q}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,crop={bw}:{bh_}:{bx - ux0}:"
                      f"{by - uy0},scale={L['camw']}:{L['camh']}:flags=bicubic,format=yuv420p,setsar=1[c{j}_{q}]")
    allc = [f"[c{j}_{q}]" for j in range(len(pcs)) for q in range(len([s for s in pp["cam"] if s[0] == j]))]
    fc.append("".join(f"[b{j}]" for j in range(len(pcs))) + f"concat=n={len(pcs)}:v=1:a=0,setpts=N/{FPS}/TB[band]")
    fc.append("".join(allc) + f"concat=n={len(allc)}:v=1:a=0,setpts=N/{FPS}/TB[cam]")
    k = len(pcs)
    ring = ring_png(L["camw"], L["camh"], L["ring"], L["rad"], L["rcol"])
    md, _mw, _mh = meme_frames(ROOT / pp["meme"]["clip"], pp["meme"]["side"])
    ins += ["-i", str(ring), "-i", str(plate_png(L["pw"])), "-framerate", str(FPS),
            "-i", str(md / "m_%03d.png"), "-i", str(keep / "a.wav")]
    if "bg" in L:
        ins += ["-framerate", str(FPS), "-i", str(bg_png(L["bg"]))]   # 30 к/с: фон — главный вход overlay
    b = L["ring"]
    me = pp["meme"]
    if "bg" in L:                                            # свой тёмный фон ролика (картинка один раз → loop)
        fc.append(f"[{k + 4}:v]format=yuv420p,loop=loop={nf - 1}:size=1:start=0,setpts=N/{FPS}/TB,fps={FPS}[bgl]")
        fc.append(f"[bgl][band]overlay=0:{L['yb']}[bg]")
    else:
        fc.append(f"[band]pad={W}:{H}:0:{L['yb']}:black[bg]")
    fc.append(f"[bg][cam]overlay={L['xc']}:{L['yc']}[v1]")
    fc.append(f"[{k}:v]format=yuva420p,loop=loop={nf - 1}:size=1:start=0,setpts=N/{FPS}/TB[rg]")   # перевод цвета один раз
    fc.append(f"[v1][rg]overlay={L['xc'] - b}:{L['yc'] - b}[v2]")
    fc.append(f"[{k + 1}:v]format=yuva420p,loop=loop={nf - 1}:size=1:start=0,setpts=N/{FPS}/TB[pl]")
    fc.append(f"[v2][pl]overlay={L['xp']}:{L['yp']}[v3]")
    fc.append(f"[{k + 2}:v]format=rgba,setpts=PTS-STARTPTS+{me['f']}/{FPS}/TB[mm]")
    fc.append(f"[v3][mm]overlay={me['x']}:{me['y']}:eof_action=pass,format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", f"{k + 3}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    tw = time.time()
    with es, gpu_slot():
        tf = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        TIMES.update(wait=round(tf - tw, 1), ff=round(time.time() - tf, 1), gpu_dec=bool(gpu_dec))
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])


# ---------------- проверка: одна распаковка готового ----------------
DEC_SLOTS = 12                                                # 00:40: 7 сборок × ~2 куска — иначе половина уходит на процессор (он в потолке)


import contextlib  # noqa: E402


@contextlib.contextmanager
def dec_slot(need: int = 1, wait: bool = True):
    """Свой замок сборщика: не больше DEC_SLOTS распаковок на видеокарте одновременно (все процессы этой машины);
    сборка из k кусков занимает k мест; старт — не чаще раза в 3 с (COMMON_RULES 18)."""
    from core import hw as HW
    from core.farm_node import local_dir
    if not HW.nvidia():
        yield not wait
        return
    import msvcrt
    d = local_dir(WORK / "_dec_slots")
    d.mkdir(parents=True, exist_ok=True)
    need = max(1, min(need, DEC_SLOTS))
    while True:
        got = []
        for i in range(DEC_SLOTS):
            fh = open(d / f"slot{i}", "a+b")
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                got.append(fh)
            except OSError:
                fh.close()
            if len(got) == need:
                break
        if len(got) == need:
            last = d / "last_start"
            try:
                gap = time.time() - last.stat().st_mtime
            except OSError:
                gap = 9.0
            if gap < 3.0 and not wait:                       # места есть — подождать паузу между стартами (≤ 3 с)
                time.sleep(3.0 - gap)
                gap = 3.0
            if gap >= 3.0:
                last.touch()
                break
        for fh in got:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            fh.close()
        if not wait:                                        # мест нет — без ожидания: распакует процессор
            yield False
            return
        time.sleep(0.25)
    try:
        yield True
    finally:
        for fh in got:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            fh.close()


def decode_checks(path: Path, pp: dict, keep: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ОДНА распаковка (видеокарта, 1/4): полоса геймплея серым 1/8 (сверка), RGB 54×96 (bad_frames), 17×16 полосы
    STRIP (отпечатки, как check_uniq_allframes)."""
    L = pp["L"]
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    q = 4
    y0, bh = L["yb"] // q, L["bh"] // q
    bw8, bh8 = W // 8, L["bh"] // 8
    s0, s1 = STRIP[0] // q, STRIP[1] // q
    from core.gpu_slots import gpu_slot
    graph = (f"split=3[a][b][c];[a]crop={W // q}:{bh}:0:{y0},scale={bw8}:{bh8}:flags=area,format=gray[g];"
             f"[b]scale=54:96,format=rgb24[r];[c]crop={W // q}:{s1 - s0}:0:{s0},scale=17:16:flags=area,format=gray[h]")
    outs = ["-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r), "-map", "[h]", "-f",
            "rawvideo", str(h)]
    # 22.11 22:50: видеопамять ПК у потолка 6000 МБ (чужие партии) — проверка не ждёт её: видеокарта, если сразу есть
    # место, иначе процессор (15–21 с ролика 1080×1920 — 2–3 с)
    with dec_slot(wait=False) as dec_ok, gpu_slot(wait=False) as hw_ok:   # мест нет — сразу процессор, без ожидания
        hw_ok = hw_ok and dec_ok
        if hw_ok:
            rr = subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path, resize=(W // q, H // q)),
                                 "-filter_complex", "[0:v]" + graph, *outs], capture_output=True, text=True, timeout=300)
    if not hw_ok:
        rr = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-i", str(path), "-filter_complex",
                             f"[0:v]scale={W // q}:{H // q}:flags=area," + graph, *outs], capture_output=True, text=True,
                            timeout=300)
    if rr.returncode:
        raise RuntimeError("проверка: " + rr.stderr[-400:])
    return (np.fromfile(g, np.uint8).reshape(-1, bh8, bw8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def expected_band(pp: dict) -> tuple[np.ndarray, np.ndarray]:
    """Эталон полосы геймплея (1/8, серый) для КАЖДОГО кадра плана ±3 соседних кадра исходника; маска (мем,
    окошко вебки F3). → (эталон (nf, 7, h8, w8), маска (nf, h8, w8))."""
    L, src = pp["L"], pp["src"]
    a = fs(src)
    w8, h8 = W // 8, L["bh"] // 8
    box = (L["x0"] / FSS, L["y0"] / FSS, (L["x0"] + L["cw"]) / FSS, (L["y0"] + L["ch"]) / FSS)
    cache: dict = {}

    def one(k: int) -> np.ndarray:
        if k not in cache:
            k2 = min(max(k, 0), len(a) - 1)
            cache[k] = np.asarray(Image.fromarray(np.asarray(a[k2])).resize((w8, h8), Image.Resampling.BILINEAR, box=box),
                                  np.float32)
        return cache[k]
    nf = pp["nf"]
    exp = np.zeros((nf, 7, h8, w8), np.float32)
    f = 0
    for p in pp["pcs"]:
        for i in range(p["n"]):
            for d in range(-3, 4):
                exp[f + i, d + 3] = one(p["k0"] + i + d)
        f += p["n"]
    mask = np.ones((nf, h8, w8), np.float32)
    mask[:, :1] = 0                                          # край полосы (полпикселя фона при 1/4)
    mask[:, -1:] = 0
    me = pp["meme"]
    r0, r1 = (me["y"] - L["yb"]) // 8 - 1, (me["y"] + me["h"] - L["yb"]) // 8 + 1
    c0, c1 = me["x"] // 8 - 1, (me["x"] + me["w"]) // 8 + 1
    mask[me["f"]:me["f"] + MEME_N + 1, max(0, r0):max(0, r1), max(0, c0):max(0, c1)] = 0
    if L["fam"] == "F3":
        b = L["ring"]
        r0, r1 = (L["yc"] - b - L["yb"]) // 8 - 1, (L["yc"] + L["camh"] + b - L["yb"]) // 8 + 1
        c0, c1 = (L["xc"] - b) // 8 - 1, (L["xc"] + L["camw"] + b) // 8 + 1
        mask[:, max(0, r0):max(0, r1), max(0, c0):max(0, c1)] = 0
    return exp, mask


def frame_check(pp: dict, G_: np.ndarray, junk: float = 22.0) -> tuple[list, np.ndarray]:
    """КАЖДЫЙ кадр: полоса геймплея = кадр исходника по плану (сдвиг ищется в ±3 кадрах). Сравнение в 1/16 (эталон —
    кадры 1/7.5 из распаковщика, у них свой шум ~8 ед.): брак — «мусор» (далеко от всех соседей) или сдвиг, который
    держится ≥ 2 кадров подряд и заметно ближе (запас > max(1.0, 12 % расстояния)). → (флаги, эталон кадра по плану)."""
    nf = pp["nf"]
    exp, mask = expected_band(pp)
    if len(G_) != nf:
        return [("кадров", len(G_), nf)], exp[:, 3]
    hh = min(G_.shape[1], exp.shape[2]) // 2 * 2
    ww = G_.shape[2] // 2 * 2

    def pool(x):
        sh = x.shape
        return x[..., :hh, :ww].reshape(*sh[:-2], hh // 2, 2, ww // 2, 2).mean((-3, -1))
    o, e, m = pool(G_), pool(exp), pool(mask)
    m = (m > 0.99).astype(np.float32)[:, None]
    d = (np.abs(e - o[:, None]) * m).sum((2, 3)) / np.maximum(1, m.sum((2, 3)))
    best = d.argmin(1)
    marg = d[:, 3] - d[np.arange(nf), best]
    sh = (best != 3) & (marg > np.maximum(1.5, 0.2 * d[:, 3]))
    flags = []
    for f in range(nf):
        if d[f, best[f]] > junk:
            flags.append((f, "мусор", round(float(d[f, best[f]]), 1)))
        elif sh[f] and abs(int(best[f]) - 3) <= 2 and all(0 <= g < nf and sh[g] and best[g] == best[f] for g in (f - 1, f + 1)):
            flags.append((f, int(best[f]) - 3, round(float(marg[f]), 2)))   # сдвиг держится ≥ 3 кадров подряд
    return flags, exp[:, 3]


def real_bad(bad: list, R_: np.ndarray, exp: np.ndarray) -> list:
    """bad_frames без ложных повторов: повтор — брак, только если по плану кадры разные (в исходнике бывают свои
    повторы). Пустые/зелёные/чёрные — всегда."""
    out = []
    for b in bad:
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or m.mean() < 8 or b == 0 or b >= len(exp):
            out.append(b)
        elif float(np.abs(exp[b] - exp[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


def hash01(H_: np.ndarray) -> np.ndarray:
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return np.concatenate([h, m], 1).astype(np.uint8)


def work(key: str, pp: dict, keep: str) -> dict:
    """Один ролик — в ОТДЕЛЬНОМ процессе (без torch/CUDA): сборка → одна распаковка → bad_frames + покадровая сверка
    → отпечатки."""
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        if "_zone" in pp:                                   # точный стикер мема — здесь, в процессе сборки
            finalize_meme(pp)
        render(pp, tmp, keep)
        t1 = time.time()
        G_, R_, H_ = decode_checks(tmp, pp, keep)
        fr, exp = frame_check(pp, G_)
        bad = real_bad(G.bad_frames_arr(R_), R_, exp) if len(R_) == pp["nf"] else ["кадров", len(R_)]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]} (всего {len(fr)})", tmp=str(tmp),
                        t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(hash01(H_), axis=1), t=time.time() - t0,
                    t_render=t1 - t0, plan=pp, times=dict(TIMES))
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-500:]}", tmp=str(tmp),
                    t=time.time() - t0)


def qa_sheet(files: list[Path], dest: Path, fps: float = 1) -> None:
    """QA-лист: строка кадров ролика через 1 с с зонами интерфейса (draw_overlay)."""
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


# ---------------- партия: план в главном процессе, сборка в процессах, две машины ----------------
ACC_MAX = 2                                                   # ≤ 2 общих кадров на пару (40 бит), в обе стороны
PLAN_THR = 44
K_CANDS = 12


def gpu_cap(dev: str) -> None:
    """COMMON_RULES 14 (22.11 ~21:00 видеопамять 7,96 ГБ): torch этого процесса — не больше 14 % видеопамяти."""
    if dev == "cuda":
        import torch
        torch.cuda.set_per_process_memory_fraction(0.35)      # 02:15 координатор: п.19 снят для 1692 (ПК свободен)
        torch.cuda.empty_cache()


def src_weights() -> dict:
    """Доля роликов на исходник — по суммарной длине моментов × средняя оценка."""
    w: dict = {}
    for m in moments():
        w[m["src"]] = w.get(m["src"], 0.0) + (m["e"] - m["s"]) * m["score"]
    return w


def choose_plan(rng: random.Random, nf: int, banks: dict, pend: dict, use: dict, dev: str,
                k: int = K_CANDS, fin: bool = True) -> tuple[dict, int]:
    """Кандидаты пачками по 3 → прогноз отпечатков → первый без похожих кадров с принятыми и «в работе» (00:20:
    раньше считались все 12 — план ролика ~5 с в главном процессе тормозил 5–7 сборок), иначе лучший из ≤ k."""
    import torch
    sw = src_weights()
    srcs = list(sw)
    best = None
    made = 0
    for _round in range(max(1, k // 3)):
        cands = []
        for _ in range(12):
            s_ = rng.choices(srcs, [sw[x] for x in srcs])[0]
            pp = plan(rng, nf, s_, use)
            if pp:
                cands.append(pp)
            if len(cands) >= 3:
                break
        if not cands:
            continue
        made += len(cands)
        for pp, q in zip(cands, predict(cands, dev)):
            st_ = streamer(pp["src"])
            sc, _nm = banks[st_].hits(q, PLAN_THR) if st_ in banks else (0, "")
            sp = 0
            for pq in pend.get(st_, {}).values():
                m = (torch.cat([q[:, :256], q[:, 256:]]) @ pq[:, :256].T) >= (256 - 2 * PLAN_THR)
                sp = max(sp, int((m[:len(q)] | m[len(q):]).any(1).sum()))
            score = sc + sp * PRED_STEP
            if best is None or score < best[0]:
                best = (score, pp, q)
        if best is not None and best[0] == 0:
            break
    if best is None:
        raise RuntimeError("план не собрался")
    return best[1], best[0], best[2]


def batch(slots: list, jobs: int, run: str, test: bool = False, avoid: list | None = None) -> int:
    import torch
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
    from core import farm_node as NODE
    from core import hw as HW
    NODE.tee_remote_log(__file__)
    prog = NODE.Progress(Path(__file__).name)
    dev = HW.device()
    gpu_cap(dev)
    # 23:30: одна партия может вести обе (15 с и 21 с) — у ролика своя «партия» по началу ключа (s15_…, s21_…):
    # свои папки отпечатков/планов/заявок; процесс torch один на проект (п.19)
    def rk(key: str) -> str:
        return key.split("_")[0]
    runs = sorted({rk(s_[0]) for s_ in slots}) or [run]
    acc = {r_: WORK / f"acc_{r_}" for r_ in runs}
    for d_ in acc.values():
        d_.mkdir(parents=True, exist_ok=True)
    cand = NODE.local_dir(WORK / "cand" / run)
    cand.mkdir(parents=True, exist_ok=True)
    for r_ in runs:
        (WORK / "plans" / r_).mkdir(parents=True, exist_ok=True)
    claims = {r_: NODE.Claims(WORK / "claims" / r_) for r_ in runs}
    t0 = time.time()
    prog("1692 KO стримы: подготовка — банк принятых", 0, len(slots))
    for s in {m["src"] for m in moments()}:
        fs(s)
        feat(s)
        cls(s)
    banks: dict = {}
    loaded: set[str] = set()
    use: dict = {}

    others = [(WORK / f"acc_{r2}", r2) for r2 in (avoid or []) if r2 not in runs]

    def sync() -> None:
        """Новые отпечатки принятых: своей партии и соседней (15 с ↔ 21 с идут параллельно, 23:30) — все в одном банке."""
        for adir, rr in [(acc[r_], r_) for r_ in runs] + others:
            for f in adir.glob("*.npy"):
                key_ = f"{rr}/{f.name}"
                if key_ in loaded:
                    continue
                try:
                    h = np.unpackbits(np.load(f), axis=1)[:, :512]
                    pj = WORK / "plans" / rr / f"{f.name[:-8]}.json"
                    src = json.loads(pj.read_text(encoding="utf-8"))["src"] if pj.exists() else "baedon1"
                    st_ = streamer(src)
                    if st_ not in banks:
                        banks[st_] = Bank(dev)
                    banks[st_].add(h, key_[:-4])
                    loaded.add(key_)
                    if pj.exists() and rr in runs:
                        for p in json.loads(pj.read_text(encoding="utf-8"))["pcs"]:
                            use[p["mid"]] = use.get(p["mid"], 0) + 1
                except (OSError, ValueError, KeyError):
                    pass
    sync()
    print(f"машина {NODE.HOST} ({dev}): принятых в банке {len(loaded)} ({time.time() - t0:.0f} с); промежуточные — {cand}",
          flush=True)
    todo = [s for s in slots if not (Path(s[2]).exists() and (acc[rk(s[0])] / f"{Path(s[2]).name}.npy").exists())]
    total, done0 = len(slots), len(slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, err=0)
    att: dict = {}
    rng = random.Random(int(time.time() * 1000) ^ os.getpid())
    queue = list(todo)
    live: dict = {}
    pend: dict = {}
    t_build = time.time()
    t_plan = 0.0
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
                key, nf, dest = queue.pop(0)
                if not test and key not in claims[rk(key)].held:
                    if Path(dest).exists() and (acc[rk(key)] / f"{Path(dest).name}.npy").exists():
                        continue
                    if not claims[rk(key)].take(key):
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                with NODE.shared_lock(WORK / ".bank.lock"):
                    sync()
                tp0 = time.time()
                pp, pscore, q = choose_plan(rng, nf, banks, pend, use, dev)
                t_plan = time.time() - tp0
                pend.setdefault(streamer(pp["src"]), {})[key] = q
                for p in pp["pcs"]:
                    use[p["mid"]] = use.get(p["mid"], 0) + 1
                live[ex.submit(work, key, pp, str(cand / f"{key}_{k}"))] = (key, nf, dest, pp, pscore)
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                key, nf, dest, pp, pscore = live.pop(fu)
                pend.get(streamer(pp["src"]), {}).pop(key, None)
                dest = Path(dest)
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 12
                if not r["ok"]:
                    for p in pp["pcs"]:
                        use[p["mid"]] = max(0, use.get(p["mid"], 1) - 1)
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} (попытка {att[key]}): {r['why'][:500]}")
                    if test and r.get("tmp"):                   # тест: брак оставляем для разбора
                        (Path(r["tmp"]).parent / "plan.json").write_text(json.dumps(pp), encoding="utf-8")
                    elif r.get("tmp"):
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                    if retry:
                        queue.insert(0, (key, nf, str(dest)))
                    elif not test:
                        claims[rk(key)].drop(key)
                    continue
                h = np.unpackbits(r["h"], axis=1)[:, :512]
                with NODE.shared_lock(WORK / ".bank.lock"):
                    sync()
                    qh = torch.from_numpy(h.astype(np.float16) * 2 - 1).to(dev)
                    if dev == "cpu":
                        qh = qh.float()
                    st_ = streamer(pp["src"])
                    nn, nm = banks[st_].hits(qh, 40, rev=True) if st_ in banks else (0, "")
                    if nn > ACC_MAX:
                        for p in pp["pcs"]:
                            use[p["mid"]] = max(0, use.get(p["mid"], 1) - 1)
                        st["sim"] += 1
                        say(f"  похож {key} (попытка {att[key]}, прогноз {pscore}): {nn} кадров с {nm}")
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, (key, nf, str(dest)))
                        elif not test:
                            claims[rk(key)].drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)
                    (WORK / "plans" / rk(key) / f"{dest.stem}.json").write_text(
                        json.dumps(dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1)), ensure_ascii=False),
                        encoding="utf-8")
                    NODE.save_atomic(acc[rk(key)] / f"{dest.name}.npy", lambda t_: np.save(open(t_, "wb"), r["h"]))
                    loaded.add(f"{rk(key)}/{dest.name}.npy")
                    if st_ not in banks:
                        banks[st_] = Bank(dev)
                    banks[st_].add(h, dest.name)
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims[rk(key)].done(key)
                done += 1
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} ({pp['src']} {pp['L']['fam']}, куски "
                    f"{'+'.join(p['mid'] for p in pp['pcs'])}, попытка {att[key]}, прогноз {pscore}, с принятыми {nn}, "
                    f"сборка {r['t']:.0f} с: рендер {r.get('t_render', 0):.0f} (ждал видеокарту {r.get('times', {}).get('wait')}, "
                    f"ffmpeg {r.get('times', {}).get('ff')}, cuvid {r.get('times', {}).get('gpu_dec')}), план {t_plan:.1f} с) "
                    f"{el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"1692 KO стримы {nf // FPS} с: сборка + проверка каждого кадра {st}", done, total)
            if dev == "cuda":
                torch.cuda.empty_cache()
            if not queue and not live and not test:
                left = [s for s in slots if not claims[rk(s[0])].is_done(s[0]) and att.get(s[0], 0) < 12]
                if left and not all(claims[rk(s[0])].busy_elsewhere(s[0]) for s in left):
                    queue = [s for s in left if not claims[rk(s[0])].busy_elsewhere(s[0])]
                elif left:
                    prog(f"жду соседа: {len(left)} роликов собирает другая машина", done, total)
                    time.sleep(15)
                    queue = [s for s in left if not claims[rk(s[0])].busy_elsewhere(s[0])
                             and not claims[rk(s[0])].is_done(s[0])]
    n_all = sum(claims[rk(s[0])].is_done(s[0]) for s in slots) if not test else done
    say(f"ИТОГ 1692 ({NODE.HOST}): эта машина {done - done0}, всего готово {n_all} из {total}; {st}; "
        f"{(time.time() - t0) / 60:.1f} мин")
    prog.close()
    return n_all


def capacity(n: int, nf: int) -> None:
    """Ёмкость прогнозом: n роликов подряд планируются против банка прогнозов (без сборки) — сколько роликов
    находят вариант без похожих кадров."""
    import torch
    from core import hw as HW
    dev = HW.device()
    gpu_cap(dev)
    banks: dict = {}
    use: dict = {}
    rng = random.Random(7)
    t0 = time.time()
    sc = []
    for i in range(n):
        pp, s, q = choose_plan(rng, nf, banks, {}, use, dev, fin=False)
        for p in pp["pcs"]:
            use[p["mid"]] = use.get(p["mid"], 0) + 1
        st_ = streamer(pp["src"])
        if st_ not in banks:
            banks[st_] = Bank(dev)
        banks[st_].add(pm=q, name=str(i))
        sc.append(s)
        if (i + 1) % 100 == 0:
            a = np.asarray(sc[-100:])
            print(f"  {i + 1}: последние 100 — без похожих {np.mean(a == 0) * 100:.0f} %, ≤ 10 кадров "
                  f"{np.mean(a <= 10) * 100:.0f} %, медиана {np.median(a):.0f}, макс {a.max()} ({time.time() - t0:.0f} с)",
                  flush=True)
        if dev == "cuda" and i % 50 == 0:
            torch.cuda.empty_cache()
    a = np.asarray(sc)
    print(f"ЁМКОСТЬ {nf // FPS} с: {n} роликов, без похожих (прогноз 6 к/с) {np.mean(a == 0) * 100:.0f} %, "
          f"≤ 10 кадров {np.mean(a <= 10) * 100:.0f} %; использование моментов: {sorted(use.values())[-5:]} … "
          f"{sorted(use.values())[:5]}", flush=True)


def slots_of(sec: int, tt: int, yt: int) -> list:
    out = []
    nf = sec * FPS
    for tag, n in (("tt", tt), ("yt", yt)):
        if not n:
            continue
        d = ROOT / "output" / f"{ID}_ko_stream{sec}_{tag.upper()}_{n}"
        out += [(f"s{sec}_{tag}_{i + 1:04d}", nf, str(d / f"ko_stream{sec}_{tag}_{i + 1:04d}_{ID}.mp4")) for i in range(n)]
    out.sort(key=lambda s: (s[0][-4:], s[0]))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--fs", action="store_true")
    ap.add_argument("--moments", action="store_true")
    ap.add_argument("--test", type=int, default=None)
    ap.add_argument("--capacity", type=int, default=None)
    ap.add_argument("--sec", type=int, default=15)
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--run", default=None)
    ap.add_argument("--both", action="store_true", help="обе партии (15 с, потом 21 с) одним процессом")
    ap.add_argument("--avoid", nargs="*", default=None, help="прошлые партии (s15) — их ролики в банк сравнения")
    a = ap.parse_args()
    if a.fs:
        for s in SOURCES:
            if (PROXY / SOURCES[s]["file"]).exists():
                fs_build(s)
                features(s)
        return 0
    if a.moments:
        make_moments()
        return 0
    if a.capacity:
        capacity(a.capacity, a.sec * FPS)
        return 0
    if a.test is not None:
        out = WORK / "test"
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / "acc_test", ignore_errors=True)
        shutil.rmtree(WORK / "plans" / "test", ignore_errors=True)
        slots = [(f"test_{k + 1:02d}", a.sec * FPS, str(out / f"ko_stream{a.sec}_test_{k + 1:02d}_{ID}.mp4"))
                 for k in range(a.test)]
        batch(slots, a.jobs, "test", test=True)
        files = sorted(out.glob("*.mp4"))
        if files:
            qa_sheet(files, WORK / f"test_qa_{a.sec}.jpg")
            print(f"QA-лист: {WORK / f'test_qa_{a.sec}.jpg'}", flush=True)
        return 0
    if a.both:
        slots = slots_of(15, a.tt, a.yt) + slots_of(21, a.tt, a.yt)
        n = batch(slots, a.jobs, a.run or "s15s21", avoid=a.avoid)
    else:
        slots = slots_of(a.sec, a.tt, a.yt)
        n = batch(slots, a.jobs, a.run or f"s{a.sec}", avoid=a.avoid)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
