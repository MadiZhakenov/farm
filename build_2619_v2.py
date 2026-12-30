#!/usr/bin/env python3
"""POST-2619 v2 — Матрёшка RP · сплит-скрин и реакции стримеров · SWAGA · 400 TT + 400 YT (переделка 29.12).

Отзыв юзера по v1: «скучные и непонятные, нету контекста, мемные моменты не к месту, друг друга перебивают (голоса)».
Что иначе (по эталонам клиента downloads/2619/refs v1–v5):
  * сцена игры целиком: подводка → событие → последствия (11–17 с), кадр следует за действием (ключи cx);
  * голоса НИКОГДА не звучат одновременно: игра разделена demucs на голоса игроков и звуки игры
    (output/_work/2619/v2/game_voc.wav / game_bg.wav) — звуки игры идут весь ролик, голос игрока — только в выбранных
    репликах, голос стримера — только в его выкрике; пересечение → остаётся одна реплика (приоритет);
  * реакции подобраны по СЛОВАМ к событию (короткие выкрики), монологи/мемы не по теме выкинуты; субтитры — ручные
    (распознавание выдумывало «Субтитры сделал DimaTorzok» и т. п.);
  * хук над чатом игры читается: тёмный градиент поверх чата + белый текст с чёрной обводкой (без белых плашек).

  python build_2619_v2.py --test            (по одному ролику на сцену → output/_work/2619/test)
  python build_2619_v2.py --batch --jobs 4  (ПК + ноутбук: заявки output/_work/2619/claims_v2)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
from core import gpu_ffmpeg as G  # noqa: E402
import build_2619_matr_streamers as B  # noqa: E402  — шрифты, плашки, слои, громкость
import gfx_2619 as X  # noqa: E402  — графика продакшн-уровня (29.12)
from core.safe_zones import check_box  # noqa: E402
_SAFE: dict = {}

ID, CODE = "2619", "SWAGA"
W, H, FPS, SR = 1080, 1920, 30, 48000
COUNTS = {"TT": 400, "YT": 400}
DL = ROOT / "downloads" / ID
FIX = DL / "fixed" / "fix.mp4"
SW, SH = 1920, 886
WORK = ROOT / "output" / "_work" / ID
V2 = WORK / "v2"
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else WORK
BG_WAV, VOC_WAV = V2 / "game_bg.wav", V2 / "game_voc.wav"
YEL, CYAN, RED = (255, 214, 0), (120, 220, 255), (229, 38, 43)
NVENC = [x if x != "p5" else os.environ.get("NV_PRESET", "p3") for x in G.NVENC]

# ------------------------------------------------------------------------------------------------- сцены игры
# e — событие (с в fix.mp4); g0 — диапазон начала; end — конец; lines — реплики игроков (с, с, текст, приоритет);
# beep — мат в звуке (с, с); cx — ключи центра кадра (с, x); voice — оставлять голос вне реплик (нет — только звуки игры)
MOMENTS = {
    "fine": dict(e=206.6, g0=(195.8, 196.9), end=(211.7, 212.1), sticker="ШТРАФ 1 920 ₽",
                 lines=[(196.35, 198.8, "Да, скорость хорошая, конечно…", 1), (201.8, 204.3, "Это можно летать, мне кажется", 2),
                        (205.1, 206.1, "Высоко, высоко!", 1), (207.4, 209.7, "Вау! Вау!", 1), (210.4, 211.5, "Ни фига ты улетел!", 3)],
                 hooks=["разогнался до 200,|а штраф прилетел прямо в воздухе", "200 км/ч по льду —|что может пойти не так?",
                        "решил проверить максималку|на зимней трассе"],
                 cx=[(190, 960)]),
    "jump": dict(e=1284.9, g0=(1277.8, 1278.6), end=(1290.0, 1290.4), sticker="АНТИЧИТ", st_at=(1287.0, 1289.6),
                 lines=[(1278.9, 1279.8, "Ну, сейчас попрыгаем.", 1), (1280.5, 1281.5, "Давай, сколько осталось?", 1),
                        (1281.8, 1283.4, "Давай, прыгаем, прыгаем!", 2), (1283.5, 1284.1, "Ура!", 2),
                        (1288.4, 1289.5, "Античит сервера…", 2)],
                 hooks=["прыгнули с трамплина,|а античит решил, что летать нельзя",
                        "выпрыгнул из тачки на 120 км/ч|ради красивого кадра"],
                 cx=[(1270, 960)]),
    "van": dict(e=634.6, peak=638.3, g0=(627.4, 628.2), end=(641.6, 642.0), sticker="ДТП",
                lines=[(628.6, 630.0, "Вот сюда, на дорогу.", 1), (630.3, 631.1, "Сейчас тормози!", 2)],
                hooks=["хотел красиво объехать газель,|а газель решила полетать", "газель не ожидала,|что я не умею тормозить"],
                cx=[(627, 960), (631.5, 1020), (633.0, 1120), (634.4, 1180), (635.6, 1320), (637.4, 1340), (638.6, 1420),
                    (640.0, 1300), (641.5, 1150)]),
    "flip": dict(e=656.6, g0=(648.6, 649.4), end=(661.6, 662.0), sticker="ДТП",
                 lines=[(652.5, 653.3, "Смотри, где я, брат.", 1), (655.05, 656.4, "Опа! Ах ты!", 2),
                        (656.5, 657.6, "Зачем ты так?", 2), (660.4, 661.0, "Всё, я поехал.", 1)],
                 hooks=["договорились разогнаться|друг на друга", "дрифт закончился немного не так,|как я планировал"],
                 cx=[(645, 960)]),
    "steal": dict(e=311.0, g0=(300.9, 301.6), end=(316.8, 317.1), sticker="УГОН", st_at=(311.4, 313.6),
                  lines=[(303.4, 305.0, "Ладно, что, извини, извини.", 2), (305.0, 306.3, "Ты чё, я военный как бы!", 2),
                         (310.1, 311.2, "Стоять!", 3), (312.3, 315.3, "Опа, погоди меня! Дай я сяду!", 2),
                         (315.6, 316.5, "Я пошутил.", 3)],
                  hooks=["попросил друга открыть тачку|и сразу решил, что она моя", "«да я только посижу»|— через секунду:"],
                  cx=[(300, 960)]),
    "left1": dict(e=487.6, g0=(486.0, 486.05), end=(494.1, 494.3), sticker="ДРУГ УЕХАЛ", st_at=(488.0, 490.2),
                  lines=[(486.1, 486.65, "Газовать!", 2), (486.9, 488.0, "Стоп, без меня куда?!", 3),
                         (488.5, 489.6, "Алло, остановись!", 2), (489.7, 490.9, "Всё, всё, давай, давай.", 1),
                         (491.5, 493.1, "Я не собираюсь здесь на холоде стоять!", 3)],
                  hooks=["когда друг сказал «я быстро»|и уехал без тебя", "друг нажал «газовать»…|без меня"],
                  cx=[(486.0, 700), (486.6, 820), (487.2, 650), (488.4, 620), (489.2, 1150), (489.9, 1280), (490.6, 1000),
                      (491.3, 760), (494, 760)]),
    "water": dict(e=1503.0, g0=(1494.6, 1495.4), end=(1508.4, 1508.8), sticker="В ВОДУ", lines=[],
                  hooks=["одно касание отбойника —|и ты уже плаваешь", "срезал по мосту…|прямо в воду"],
                  cx=[(1494, 960), (1502.6, 950), (1503.4, 860), (1504.5, 840), (1505.5, 880)]),
    "repair": dict(e=853.6, g0=(849.4, 850.0), end=(862.6, 862.9), sticker="ТАЧКА СЛОМАНА", st_at=(854.0, 856.2),
                   lines=[(851.6, 852.3, "Да, всё, еду.", 1), (853.0, 854.3, "Так, едь, едь, едь…", 2),
                          (855.6, 856.9, "Давай другую тачку.", 2), (857.4, 857.95, "Я х** знает.", 1),
                          (858.3, 859.85, "Покупай новую тачку, ***!", 3), (860.9, 861.7, "А как я её куплю?", 3)],
                   beep=[(857.45, 857.8), (859.35, 859.8)],
                   hooks=["купил ремонт, а он не работает.|ладно, покупаю новую", "тачка сломалась,|а друг: «покупай новую»"],
                   cx=[(849, 800), (855, 760), (862, 800)]),
}

# ------------------------------------------------------------------------------------------------- реакции
# клип, вид (одежда), реплики (с клипа, с клипа, текст), мат в звуке (с клипа), конец годного куска
CLIPS = {
    "M01": dict(f="01_mellstroy_zeleniy_fon", look="plaid", end=11.84,
                lines=[(7.30, 7.74, "Хо-хо-хо!"), (8.26, 9.00, "Н***!"), (9.68, 11.22, "Н*** ты, б***!")],
                beep=[(8.30, 8.95), (9.70, 10.30), (10.72, 11.20)]),
    "M02": dict(f="02_mellstroy_zeleniy_fon", look="black", end=4.95, lines=[(3.70, 4.78, "Всё будет хорошо.")]),
    "M03": dict(f="03_mellstroy_zeleniy_fon", look="green", end=7.17, lines=[(1.86, 3.00, "УАААА!"), (4.08, 4.96, "Ааааа!")]),
    "M04": dict(f="04_mellstroy_zeleniy_fon", look="brown", end=6.13,
                lines=[(0.70, 1.32, "Ммм!"), (3.20, 3.78, "Ммм…"), (4.58, 5.36, "Ты что, с***?")], beep=[(4.98, 5.36)]),
    "M06": dict(f="06_mellstroy_zeleniy_fon", look="black", end=4.6, lines=[(1.48, 4.45, "ООООО!")]),
    "M07": dict(f="07_mellstroy_zeleniy_fon", look="black", end=6.0, lines=[(1.64, 1.96, "Нет.")]),
    "E19": dict(f="19_evelone_zeleniy_fon", look="ev", end=9.5, lines=[(0.02, 1.68, "Да ну на***!"), (6.78, 8.94, "Айяяяй!")],
                beep=[(0.45, 1.66)]),
    "P11": dict(f="11_papich", look="papich", end=21.6,
                lines=[(1.84, 4.36, "Не надо! Дядя, не надо!"), (7.14, 8.96, "Да как же?!"), (13.24, 14.88, "НЕ НАДО, ДЯДЯ!"),
                       (16.56, 17.54, "ААААА!"), (19.52, 20.60, "Ай, это было близко!")]),
    "P12": dict(f="12_papich", look="papich", end=8.0,
                lines=[(0.12, 1.46, "У меня 13 отмычек есть ещё."), (2.52, 4.10, "Я не то что олигарх, я олигофрен."),
                       (6.80, 7.28, "Короче, кайф.")]),
}
# спокойные куски (молча смотрит): до реакции и после неё стример остаётся в кадре (как у клиента)
IDLE = {"M01": [(0.0, 4.3)], "M02": [(0.0, 3.6)], "M03": [(0.0, 1.8), (5.05, 6.45)], "M04": [(1.4, 3.1)],
        "M06": [(0.0, 1.45)], "M07": [(2.1, 5.2), (0.0, 1.6)]}
AFTER = {"M01": ("M01", 0.0, 4.3), "M02": ("M02", 0.2, 3.6), "M03": ("M03", 5.05, 6.45), "M04": ("M04", 1.4, 3.1),
         "M06": ("M06", 0.0, 1.45), "M07": ("M07", 2.1, 5.2)}
# связки: [(клип, № реплики-якоря, сдвиг якоря от события: желаемый, мин, макс)]; выкрик ищет паузу между репликами
# игроков (сначала мимо всех важных, потом мимо ключевых), иначе — желаемый сдвиг и выкрик побеждает
COMBOS = {                                                            # один клип стримера на ролик (одна одежда)
    "K3": [("M01", 1, 0.2, 0.0, 0.6)],                                # «Хо-хо-хо» → «Н***!» → «Н*** ты, б***!»
    "K4": [("M03", 0, 0.1, -0.1, 0.5)],                               # «УАААА!» … «Ааааа!»
    "K6": [("M04", 2, 1.6, 0.3, 7.0)],                                # «Ммм!» … «Ммм…» … «Ты что, с***?»
    "K7": [("M07", 0, 1.5, 0.2, 7.0)],                                # «Нет.»
    "K10": [("M06", 0, 0.1, -0.1, 0.4)],                              # «ООООО!»
    "K11": [("M02", 0, -1.2, -1.8, -0.3)],                            # «Всё будет хорошо.» — за миг до удара
    "P11": [("P11", 3, 0.1, -0.1, 0.4)],                              # Папич: «НЕ НАДО, ДЯДЯ!» … «ААААА!» на ударе
    "P12": [("P12", 2, 1.2, 1.2, 1.2)],                               # Папич: «13 отмычек… олигофрен… кайф»
}
PLAN_M = {
    "fine": ["K3", "K4", "K10", "P11"], "jump": ["K3", "K4", "K10", "P11"],
    "van": ["K3", "K4", "K10", "P11"], "flip": ["K3", "K4", "K10", "P11"], "steal": ["K6", "P12", "K7"],
    "left1": ["K6", "K7"], "water": ["K7", "K4", "K10"], "repair": ["K7", "K6"],
}
STREAM = None
# настройки для повторов формата (2676/2695); по умолчанию — ровно как сдано в 2619
GAME_DEC = ["-c:v", "h264_cuvid", "-surfaces", "8"]     # распаковка игры; под нехваткой видеопамяти cuvid портит кадры
STK_TAIL = 1.7                                         # за сколько до конца уходит стикер
SOFT_CHAT = 0                                          # > 0: чат игры в верхних SOFT_CHAT px кадра мягко растворён (маска с плавным краем)
FRAME_CHECK = None                                     # f(готовый, сведения) → список плохих кадров; ролик с ними не выходит


def streamers() -> dict:
    global STREAM
    if STREAM is None:
        STREAM = json.loads((WORK / "prep" / "streamers.json").read_text(encoding="utf-8"))
    return STREAM


# ------------------------------------------------------------------------------------------------- план
def _row(i, plat, n, alt, ck):
    rng = random.Random(f"{ID}-v2-{i}-{alt}")
    keys = list(MOMENTS)
    mid = keys[(i * 5 + i // len(keys) + alt) % len(keys)]
    m = MOMENTS[mid]
    combos = PLAN_M[mid]
    if ck is None:
        ck = combos[(i // len(keys) + i * 3 + alt) % len(combos)]
    g0 = round(rng.uniform(*m["g0"]), 3)
    end = round(rng.uniform(*m["end"]), 3)
    if ck == "P12":                                     # короткий клип Папича — окно под него (8 с)
        g0 = round(m["e"] + 1.2 - 6.80 + rng.uniform(0.0, 0.1), 3)
        end = round(g0 + 7.9, 3)
    L = round(end - g0, 3)
    hook = m["hooks"][(i // (len(keys) * 2) + i) % len(m["hooks"])]
    return dict(i=i, plat=plat, n=n, mid=mid, combo=ck, g0=g0, L=L, split=ck.startswith("P"),
                z=round(rng.uniform(1.0, 1.08), 3), dx=round(rng.uniform(-50, 50), 1), hook=hook,
                side=rng.choice(["c", "c", "r", "l"]), sh=round(rng.uniform(0.33, 0.36), 3))


def feasible(v: dict) -> bool:
    tr = streamer_track(v)
    g, s = voice_lines(v, tr)
    m = MOMENTS[v["mid"]]
    kept = {t for _, _, t in g}
    need = [t for t0, t1, t, pr in m["lines"] if pr >= 3 and t0 - v["g0"] >= 0.05 and t1 - v["g0"] <= v["L"] - 0.15]
    anc = [x for x in tr if x.get("anchor")]
    return all(t in kept for t in need) and bool(anc) and any(t == anc[-1]["anchor"] for _, _, t in s)


def make_row(i: int, plat: str, n: int, alt: int = 0, ck: str | None = None, strict: bool = True) -> dict:
    v = _row(i, plat, n, alt, ck)
    if (ck is not None and strict) or feasible(v):
        return v
    combos = PLAN_M[v["mid"]]
    k0 = combos.index(v["combo"])
    for d in range(1, len(combos)):
        w = _row(i, plat, n, alt, combos[(k0 + d) % len(combos)])
        if feasible(w):
            return w
    return v


def plan() -> list[dict]:
    """Сцены по кругу, связки — по кругу внутри сцены (равные доли)."""
    import collections
    rows, i, cnt = [], 0, collections.Counter()
    keys = list(MOMENTS)
    for pl, n in COUNTS.items():
        for k in range(n):
            mid = keys[(i * 5 + i // len(keys)) % len(keys)]
            cs = PLAN_M[mid]
            rows.append(make_row(i, pl, k, 0, cs[cnt[mid] % len(cs)], strict=False))
            cnt[mid] += 1
            i += 1
    return rows


def streamer_track(v: dict) -> list[dict]:
    """Куски клипов стримера во времени ролика: [{clip, c0, c1, a, b, lines:[(a,b,text)], beep:[(a,b)]}]."""
    m = MOMENTS[v["mid"]]
    te = m["e"] - v["g0"]
    L = v["L"]
    combo = COMBOS[v["combo"]]
    glines = [(t0 - v["g0"], t1 - v["g0"], pr) for t0, t1, _, pr in m["lines"]
              if t0 - v["g0"] >= 0.05 and t1 - v["g0"] <= L - 0.15]

    def free(a0, b0, lvl):
        return all(b0 + 0.12 <= x or a0 >= y + 0.12 for x, y, pr in glines if pr >= lvl)

    def search(lo, hi, pref, dur, ok_end):
        cand = sorted(np.arange(lo, hi + 1e-6, 0.05), key=lambda o: abs(o - pref))
        for lvl in (2, 3):
            for o in cand:
                if te + o >= 0.3 and ok_end(o) and free(te + o, te + o + dur, lvl):
                    return float(o)
        return float(min(max(pref, lo), hi))
    segs = []
    last = combo[-1]
    c = CLIPS[last[0]]
    ln = c["lines"][last[1]]
    te = m.get("peak", m["e"]) - v["g0"] if last[0] in ("M01", "M03", "M06", "P11") else te
    if last[0] == "P11":                                # Папич 11 — весь ролик, якорь «ААААА!» на ударе
        off = search(last[3], last[4], last[2], ln[1] - ln[0], lambda o: True)
        shift = min(te + off - ln[0], 0.0)
        shift = max(shift, L - c["end"])
        segs.append(dict(clip=last[0], shift=shift, anchor=ln[2]))
    else:
        off = search(last[3], last[4], last[2], ln[1] - ln[0], lambda o: te + o + ln[1] - ln[0] <= L - 0.2)
        segs.append(dict(clip=last[0], shift=te + off - ln[0], anchor=ln[2]))
    if len(combo) > 1:                                  # реплика «до» — в паузу, без дыры перед следующим клипом
        ck, li, pref, lo, hi = combo[0]
        c0 = CLIPS[ck]
        anchor, a_end = c0["lines"][li][0], c0["lines"][li][1]
        dur = a_end - anchor
        nshift = segs[0]["shift"]
        lo = max(lo, nshift - te - (c0["end"] - anchor) + 0.03)
        hi = min(hi, -0.3 - dur, segs[0]["shift"] + CLIPS[last[0]]["lines"][last[1]][0] - te - dur - 0.4)
        off = search(lo, hi, pref, dur, lambda o: True) if lo <= hi else lo
        segs.insert(0, dict(clip=ck, shift=te + off - anchor, pre=c0["lines"][li][2]))
    out = []
    for k, s in enumerate(segs):
        c = CLIPS[s["clip"]]
        sh = s["shift"]
        a = max(0.0, sh)                                # начало куска во времени ролика
        if out:
            a = max(a, out[-1]["b"])
        b = min(L, c["end"] + sh)
        if k + 1 < len(segs):                           # стык: следующий клип — с его начала, но не на полуслове
            ends = [t1 + sh for t0, t1, _ in c["lines"] if a - 0.01 <= t0 + sh < segs[k + 1]["shift"]]
            b = min(b, max(segs[k + 1]["shift"], max(ends, default=0) + 0.1))
        if s["clip"] == "P11":
            a = 0.0
        if b - a < 0.3:
            continue
        ls = [(t0 + sh, t1 + sh, txt) for t0, t1, txt in c["lines"] if t0 + sh >= a - 0.01 and t1 + sh <= b + 0.05]
        bp = [(t0 + sh, t1 + sh) for t0, t1 in c.get("beep", [])]
        out.append(dict(clip=s["clip"], c0=round(a - sh, 3), c1=round(b - sh, 3), a=round(a, 3), b=round(b, 3),
                        lines=ls, beep=bp, anchor=s.get("anchor"), pre=s.get("pre")))
    return out


def pingpong(a: float, b: float, D: float, pos: float, end_at: bool) -> list[tuple[float, float, bool]]:
    """Молчаливый кусок [a, b] туда-обратно на D с. end_at: последний кусок кончается в pos (стык с реакцией без
    скачка); иначе первый начинается в pos. → [(t0, t1, обратно)] по порядку."""
    out, eps = [], 1 / FPS
    if end_at:
        p, rev = pos, True                              # p — где начинается следующий (более поздний) кусок
        while D > eps:
            if rev:
                ln = min(D, b - p)
                out.append((p, p + ln, True))
                p = p + ln
            else:
                ln = min(D, p - a)
                out.append((p - ln, p, False))
                p = p - ln
            D -= ln
            rev = not rev
        return out[::-1]
    p, rev = pos, pos >= b - eps
    while D > eps:
        if rev:
            ln = min(D, p - a)
            out.append((p - ln, p, True))
            p -= ln
        else:
            ln = min(D, b - p)
            out.append((p, p + ln, False))
            p += ln
        D -= ln
        rev = not rev
    return out


def fill_track(v: dict, track: list[dict]) -> list[dict]:
    """Весь ролик со стримером: до реакции и после — его молчаливые куски (туда-обратно, стык без скачка)."""
    L = v["L"]
    if v["split"] or not track:
        return [dict(clip=s["clip"], a=s["a"], b=s["b"], c0=s["c0"], rev=False) for s in track]
    out = []
    f = track[0]
    if f["a"] > 0.04:
        rng = next(((i0, i1) for i0, i1 in IDLE[f["clip"]] if i0 - 0.02 <= f["c0"] and i1 - f["c0"] >= 0.8), None)
        if rng:
            D = min(f["a"], max(2.5, 2 * (rng[1] - f["c0"])))
            pcs = pingpong(f["c0"], rng[1], D, f["c0"], True)
        else:
            i0, i1 = max(IDLE[f["clip"]], key=lambda r: r[1] - r[0])
            D = min(f["a"], max(2.5, 2 * (i1 - i0)))
            pcs = pingpong(i0, i1, D, i1, True)
        t = f["a"] - D
        for t0, t1, rv in pcs:
            out.append(dict(clip=f["clip"], a=t, b=t + t1 - t0, c0=t0, c1=t1, rev=rv))
            t += t1 - t0
    for s in track:
        out.append(dict(clip=s["clip"], a=s["a"], b=s["b"], c0=s["c0"], rev=False))
    z = track[-1]
    if z["b"] < L - 0.04:
        c1 = z["c0"] + z["b"] - z["a"]
        rng = next(((i0, i1) for i0, i1 in IDLE[z["clip"]] if i1 + 0.02 >= c1 >= i0 + 0.8), None)
        if rng:
            ck, pcs = z["clip"], pingpong(rng[0], c1, min(L - z["b"], max(2.5, 2 * (c1 - rng[0]))), c1, False)
        else:
            ck, i0, i1 = AFTER[z["clip"]]
            pcs = pingpong(i0, i1, min(L - z["b"], max(2.5, 2 * (i1 - i0))), i0, False)
        t = z["b"]
        for t0, t1, rv in pcs:
            out.append(dict(clip=ck, a=t, b=t + t1 - t0, c0=t0, c1=t1, rev=rv))
            t += t1 - t0
    return out


def voice_lines(v: dict, track: list[dict]) -> tuple[list, list]:
    """Одна реплика за раз: стример (выкрик-якорь — приоритет 4, прочие — 2) и игроки (их приоритет).
    Пересечения (с зазором 0,12 с) решаются в пользу большего приоритета. → (игроки, стример): (a, b, текст)."""
    m = MOMENTS[v["mid"]]
    g0, L = v["g0"], v["L"]
    cand = []
    for t0, t1, txt, pr in m["lines"]:
        a, b = t0 - g0, t1 - g0
        if a >= 0.05 and b <= L - 0.15:
            cand.append((pr + 0.5 if pr >= 3 else pr, "g", a, b, txt))
    te = m["e"] - g0
    for s in track:
        for a, b, txt in s["lines"]:
            if b <= 0.05 or a >= L - 0.15:
                continue
            pr = 4 if txt == s.get("anchor") or "ДЯДЯ" in txt else 2.2 if txt == s.get("pre") else 1.5
            cand.append((pr, "s", max(0.0, a), min(L - 0.1, b), txt))
    cand.sort(key=lambda c: -c[0])
    keep = []
    for c in cand:
        if all(c[1] == k[1] or c[3] + 0.1 <= k[2] or c[2] >= k[3] + 0.1 for k in keep):
            keep.append(c)
    keep.sort(key=lambda c: c[2])
    return [(c[2], c[3], c[4]) for c in keep if c[1] == "g"], [(c[2], c[3], c[4]) for c in keep if c[1] == "s"]


# ------------------------------------------------------------------------------------------------- звук
def read_wav(path: Path, ss: float, dur: float) -> np.ndarray:
    return B.read_audio(path, ss, dur)


def env(n: int, spans: list[tuple[float, float]], ramp: float = 0.04) -> np.ndarray:
    g = np.zeros(n, np.float32)
    r = max(1, int(ramp * SR))
    for a, b in spans:
        i0, i1 = max(0, int(a * SR)), min(n, int(b * SR))
        if i1 <= i0:
            continue
        g[i0:i1] = 1.0
        up = np.linspace(0, 1, r, dtype=np.float32)
        j0 = max(0, i0 - r)
        g[j0:i0] = np.maximum(g[j0:i0], up[r - (i0 - j0):])
        j1 = min(n, i1 + r)
        g[i1:j1] = np.maximum(g[i1:j1], up[::-1][:j1 - i1])
    return g


def beep_into(a: np.ndarray, spans: list[tuple[float, float]]) -> None:
    for t0, t1 in spans:
        i0, i1 = max(0, int(t0 * SR)), min(len(a), int(t1 * SR))
        if i1 - i0 < 10:
            continue
        lv = float(np.sqrt((a[i0:i1] ** 2).mean()) + 1e-4)
        s = (np.sin(2 * np.pi * 1000 * np.arange(i1 - i0) / SR) * min(0.22, lv * 1.1)).astype(np.float32)
        a[i0:i1] = s[:, None]


def mix_audio(v: dict, track: list[dict], glines: list, slines: list) -> np.ndarray:
    m = MOMENTS[v["mid"]]
    g0, L = v["g0"], v["L"]
    n = int(round(L * SR))
    bg = read_wav(BG_WAV, g0, L)
    vo = read_wav(VOC_WAV, g0, L)
    gb = [(t0 - g0, t1 - g0) for t0, t1 in m.get("beep", [])]
    beep_into(vo, gb)
    vo *= env(n, [(a - 0.06, b + 0.12) for a, b, _ in glines])[:, None]
    st = np.zeros((n, 2), np.float32)
    for s in track:
        c = CLIPS[s["clip"]]
        x = read_wav(DL / "streamers" / f"{c['f']}.mp4", s["c0"], s["b"] - s["a"])
        sh = s["a"] - s["c0"]
        beep_into(x, [(t0 - s["a"], t1 - s["a"]) for t0, t1 in s["beep"]])
        spans = [(a - s["a"] - 0.08, b - s["a"] + 0.2) for a, b, _ in slines if s["a"] - 0.01 <= a < s["b"]]
        x *= env(len(x), spans)[:, None]
        i0 = int(round(s["a"] * SR))
        k = min(len(x), n - i0)
        if k > 0:
            st[i0:i0 + k] += x[:k]
        del sh
    lb, lv, ls = B.lufs(bg), B.lufs(vo), B.lufs(st)
    bg *= 10 ** ((-21.0 - lb) / 20) if lb > -60 else 1.0
    if lv > -60:
        vo *= 10 ** ((-16.0 - lv) / 20)
    if ls > -60:
        st *= 10 ** ((-14.5 - ls) / 20)
    au = bg + vo + st
    lt = B.lufs(au)
    au *= 10 ** ((-14.0 - lt) / 20)
    fo = int(0.25 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    return B.limiter(au, 0.84)                          # запас под AAC: истинный пик ≤ −1 дБ


# ------------------------------------------------------------------------------------------------- картинка
def gradient_png(y0: int, y1: int, alpha: float, key: str) -> Path:
    d = LOCAL / "lay2"
    d.mkdir(parents=True, exist_ok=True)
    fp = d / f"grad_{key}.png"
    if not fp.exists():
        a = np.zeros((y1 - y0, W), np.uint8)
        t = np.linspace(0, 1, y1 - y0)
        prof = np.where(t < 0.55, alpha, alpha * (1 - (t - 0.55) / 0.45) ** 1.6)
        a[:] = (prof * 255).astype(np.uint8)[:, None]
        im = np.zeros((y1 - y0, W, 4), np.uint8)
        im[..., 3] = a
        tmp = fp.with_suffix(f".{os.getpid()}.png")
        Image.fromarray(im, "RGBA").save(tmp)
        tmp.replace(fp)
    return fp


def soft_mask(h: int) -> Path:
    """Маска растворения чата: 1 сверху, плавно к 0 внизу (без видимой границы)."""
    fp = LOCAL / "lay2" / f"soft2_{h}.png"
    fp.parent.mkdir(parents=True, exist_ok=True)
    if not fp.exists():
        t = np.linspace(0, 1, h)
        a = np.where(t < 0.8, 1.0, 0.5 + 0.5 * np.cos(np.pi * (t - 0.8) / 0.2))
        tmp = fp.with_suffix(f".{os.getpid()}.png")
        Image.fromarray(np.repeat((a * 255).astype(np.uint8)[:, None], W, 1), "L").save(tmp)
        tmp.replace(fp)
    return fp


def ease_expr(keys: list[tuple[float, float]], lo: float, hi: float) -> str:
    """Центр кадра по ключам (время ролика) → выражение x левого края кропа (плавно, косинус)."""
    keys = sorted(keys)
    if len(keys) == 1:
        return f"{min(max(keys[0][1], lo), hi):.1f}"
    e = f"{min(max(keys[-1][1], lo), hi):.1f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(keys, keys[1:]))):
        x0c, x1c = min(max(x0, lo), hi), min(max(x1, lo), hi)
        seg = f"({x0c:.1f}+({x1c - x0c:.1f})*(1-cos(PI*(t-{t0:.3f})/{max(0.05, t1 - t0):.3f}))/2)"
        e = f"if(lt(t,{t1:.3f}),{seg},{e})"
    t0, x0 = keys[0]
    return f"if(lt(t,{t0:.3f}),{min(max(x0, lo), hi):.1f},{e})"


PROXY = WORK / "v2" / "proxy"                           # стримеры: кроп рамки + 30 к/с + h264 (на общей папке)
PROXY_TH = 692                                          # высота прокси зелёных = H·0,36 (максимум sh)


def proxy_path(clip: str) -> Path:
    return PROXY / f"{clip}.mp4"


def make_proxies() -> None:
    """Один раз на видеокарте: исходник стримера (HEVC 1080×1920 60 к/с) → кроп рамки, 30 к/с, h264 g=10.
    Раньше каждый кусок каждого ролика распаковывал полный HEVC процессором — процессор 98 %, видеокарта 17 % (29.12)."""
    PROXY.mkdir(parents=True, exist_ok=True)
    e2 = lambda q: int(round(q / 2)) * 2  # noqa: E731
    used = sorted({c[0] for cs in COMBOS.values() for c in cs} | {a[0] for a in AFTER.values()})
    for clip in used:
        out = proxy_path(clip)
        if out.exists():
            continue
        st = streamers()[CLIPS[clip]["f"]]
        src = DL / "streamers" / f"{CLIPS[clip]['f']}.mp4"
        if st["green"]:
            bx, by, bw, bh = st["box"]
            vf = (f"fps={FPS},crop={e2(bw)}:{e2(bh)}:{e2(bx)}:{e2(by)},"
                  f"scale={e2(bw * PROXY_TH / bh)}:{PROXY_TH}:flags=bicubic")
        else:
            vf = f"fps={FPS}," + _papich_geom(st, 640)
        tmp = out.with_suffix(f".{os.getpid()}.mp4")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", vf + ",format=yuv420p",
                            "-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "13", "-b:v", "0", "-g", "10",
                            "-bf", "0", "-an", *G.CLEAN, str(tmp)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"прокси {clip}: {r.stderr[-400:]}")
        tmp.replace(out)
        print("прокси", clip, out.stat().st_size // 1024, "КБ", flush=True)
    for clip in used:                                   # зелёный фон вырезан один раз (было ~0,8 с процессора на секунду)
        st = streamers()[CLIPS[clip]["f"]]
        kd = key_dir(clip)
        if not st["green"] or (kd / "done").exists():
            continue
        tmpd = kd.with_name(kd.name + f".{os.getpid()}")
        shutil.rmtree(tmpd, ignore_errors=True)
        tmpd.mkdir(parents=True)
        sim = st.get("sim", 0.14)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(proxy_path(clip)), "-vf",
                            f"format=yuv444p,chromakey={st['key']}:{sim}:0.06,despill=type=green:mix=0.6:expand=0.2,"
                            f"format=rgba", "-start_number", "0", "-compression_level", "1", str(tmpd / "%05d.png")],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"вырезка {clip}: {r.stderr[-400:]}")
        (tmpd / "done").write_text("1")
        try:
            tmpd.rename(kd)
        except OSError:
            shutil.rmtree(tmpd, ignore_errors=True)
        print("вырезка", clip, len(list(kd.glob("*.png"))), "кадров", flush=True)


def key_dir(clip: str) -> Path:
    return PROXY / f"{clip}_key"


def _papich_geom(st: dict, split_h: int) -> str:
    e2 = lambda q: int(round(q / 2)) * 2  # noqa: E731
    cx0, cy0, cw, ch = st["content"]
    fx, fy, fw = st["face"]
    bw = cw
    bh = bw * split_h / W
    if bh > ch:
        bh = ch
        bw = bh * W / split_h
    x0 = min(max(cx0, fx - bw / 2), cx0 + cw - bw)
    y0 = min(max(cy0, fy - bh * 0.45), cy0 + ch - bh)
    return f"crop={e2(bw)}:{e2(bh)}:{e2(x0)}:{e2(y0)},scale={W}:{split_h}:flags=bicubic"


def streamer_geom(v: dict, clip: str, split_h: int) -> tuple[str, int, int]:
    """Вход — прокси (кроп уже сделан). → (фильтр: масштаб, вырезка зелёного), ширина, высота.
    Папич — прокси уже полоса W×640."""
    st = streamers()[CLIPS[clip]["f"]]
    e2 = lambda q: int(round(q / 2)) * 2  # noqa: E731
    if not st["green"]:
        assert split_h == 640, split_h
        return "format=yuva420p", W, split_h
    bx, by, bw, bh = st["box"]
    th = e2(H * v["sh"])
    tw_ = e2(bw * th / bh)
    if tw_ > W:
        tw_ = W
        th = e2(bh * W / bw)
    return f"scale={tw_}:{th}:flags=bicubic,format=yuva420p", tw_, th     # вход — готовые вырезанные кадры


def build(v: dict, dest: Path) -> dict:
    m = MOMENTS[v["mid"]]
    nf = int(round(v["L"] * FPS))
    v = dict(v, L=nf / FPS)                             # звук ровно под число кадров (иначе -shortest срезает кадр)
    g0, L = v["g0"], v["L"]
    split = v["split"]
    track = streamer_track(v)
    glines, slines = voice_lines(v, track)
    pieces = fill_track(v, track)
    # --- звук
    au = mix_audio(v, track, glines, slines)
    wav = LOCAL / "tmp" / f"{dest.stem}.{os.getpid()}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- раскладка: Папич — полоса сверху; зелёные — игра на весь экран, стример снизу поверх игры весь ролик
    if split:
        TOP = 640
        band_y, band_h = TOP, H - TOP
        promo_y, hook_y, gsub_y, ssub_y, stick_y, end_y = TOP + 52, TOP + 200, 1420, TOP - 84, 1150, 1260
        grad = gradient_png(TOP, TOP + 420, 0.62, "s")
        grad_y = TOP
    else:
        band_y, band_h = 0, H
        promo_y, hook_y = 262, 412
        gsub_y, stick_y, end_y = 612, 760, 900
        grad = gradient_png(0, 640, 0.55, "f")
        grad_y = 0
    ch = SH / v["z"]
    cw = ch * W / band_h
    cw, ch = min(cw, SW), min(ch, SH)
    e2 = lambda q: int(round(q / 2)) * 2  # noqa: E731
    cw, ch = e2(cw), e2(ch)
    y0 = e2((SH - ch) / 2)
    keys = [(t - g0, x + v["dx"]) for t, x in m["cx"]]
    xexpr = ease_expr(keys, cw / 2, SW - cw / 2)
    xexpr = f"({xexpr})-{cw / 2:.1f}"
    # --- стример: куски одной дорожкой (одинаковая высота, ширина — по самому широкому, прозрачные поля)
    geo = {c: streamer_geom(v, c, band_y if split else 0) for c in {p_["clip"] for p_ in pieces}}
    sw_ = max(g[1] for g in geo.values())
    sth = max(g[2] for g in geo.values())
    if split:
        sx, sy = 0, 0
    else:
        sx = {"c": (W - sw_) // 2, "r": W - sw_ + 40, "l": -40}[v["side"]]
        sx = max(-80, min(W - sw_ + 80, sx))
        sy = H - sth
    # --- слои: анимированная графика (gfx_2619: кадры PNG, последний держится до конца показа)
    L_ = []

    def add(kind, key, make, cx_, cy_, a, b):
        pat, w_, h_, n_ = X.seq(kind, key, make, LOCAL / "gfx")
        ox, oy = X.seq_center(pat)
        x, y = int(round(cx_ - ox)) // 2 * 2, int(round(cy_ - oy)) // 2 * 2
        ck = (pat, x, y)
        if ck not in _SAFE:
            last = Image.open(Path(pat.replace("%04d", f"{n_ - 1:04d}"))).convert("RGBA")
            full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            full.alpha_composite(last, (x, y))
            al = full.getchannel("A").point(lambda q: 255 if q > 90 else 0)    # тень не считаем
            bb = al.getbbox()
            _SAFE[ck] = check_box(W, H, bb) if bb else []
        if _SAFE[ck]:
            raise RuntimeError(f"{kind}: текст вне безопасной зоны {_SAFE[ck]}: {key[:50]}")
        L_.append((pat, x, y, a, b))
    add("promo", f"{CODE}", lambda: X.promo_frames(CODE, 24.0), W // 2, promo_y, 0, L + 1)
    hk = v["hook"]
    n_hk = len(hk.split("|"))
    add("hook", hk, lambda: X.hook_frames(hk), W // 2, hook_y + 28 * (n_hk - 1), 0.15, min(3.4, L - 1))
    for k, (a, b, t) in enumerate(glines):
        nb = glines[k + 1][0] if k + 1 < len(glines) else L
        b2 = min(b + 0.3, nb, L)
        yy = gsub_y + 70 if a < 3.4 else m.get("gsub_y", gsub_y) if not split else gsub_y   # пока виден хук — реплика ниже хука
        add("gsub", t, lambda t=t: X.sub_frames(t, YEL, 46), W // 2, yy, a, b2)
    for a, b, t in slines:
        yy = ssub_y if split else max(gsub_y + 140, sy + 60)
        add("ssub", t, lambda t=t: X.sub_frames(t, CYAN, 54), W // 2, yy, a, min(b + 0.35, L))
    sa, sb = m.get("st_at", (m["e"] + 0.35, m["e"] + 2.5))
    sa, sb = sa - g0 if "st_at" in m else m["e"] - g0 + 0.35, sb - g0 if "st_at" in m else m["e"] - g0 + 2.5
    if m.get("sticker") and 0 < sa < L - STK_TAIL - 0.1:
        add("stk", m["sticker"], lambda: X.sticker_frames(m["sticker"], -4.0), W // 2, stick_y, sa, min(L - STK_TAIL, sb))
    # финальной капсулы «ПРОМОКОД SWAGA» нет: ТЗ — промокод один раз, с первой секунды до конца (юзер 29.12: «разве тз
    # просит дважды показывать промо?»)
    # --- входы и граф
    ins = ["-ss", f"{g0:.3f}", "-t", f"{L + 0.5:.3f}", *GAME_DEC, "-i", str(FIX)]
    pf = []                                             # куски стримера в кадрах: (вход, кадров, обратно)
    for p_ in pieces:
        n_p = int(round(p_["b"] * FPS)) - int(round(p_["a"] * FPS))
        if n_p <= 0:
            continue
        if streamers()[CLIPS[p_["clip"]]["f"]]["green"]:
            ins += ["-framerate", str(FPS), "-start_number", str(int(round(p_["c0"] * FPS))),
                    "-t", f"{n_p / FPS + 0.3:.3f}", "-i", str(key_dir(p_["clip"]) / "%05d.png")]
        else:
            ins += ["-threads", "2", "-ss", f"{p_['c0']:.3f}", "-t", f"{n_p / FPS + 0.3:.3f}",
                    "-i", str(proxy_path(p_["clip"]))]
        pf.append((p_["clip"], n_p, p_["rev"]))
    i_gr = 1 + len(pf)
    ins += ["-i", str(grad)]
    i_lay = i_gr + 1
    for fp, *_ in L_:
        ins += ["-framerate", str(FPS), "-i", str(fp)]
    i_au = i_lay + len(L_)
    ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav)]
    g_out = "g" if split else "b0"
    fc = [f"[0:v]settb=1/{FPS},setpts=N,setsar=1,crop={cw}:{ch}:'{xexpr}':{y0},scale={W}:{band_h}:flags=bicubic,"
          f"tpad=stop_mode=clone:stop_duration=0.3,trim=end_frame={nf},setpts=N/{FPS}/TB,format=yuv420p"
          + (",split=2[g][gb]" if split else "[b0]")]
    if split:
        fc += [f"[gb]scale=270:480,boxblur=10:2,scale={W}:{H},eq=brightness=-0.12:saturation=0.8[bg]",
               f"[bg][g]overlay=0:{band_y}:format=yuv420[b0]"]
    del g_out
    if SOFT_CHAT:                                       # строки чата не спорят с хуком и промокодом
        sh_ = e2(SOFT_CHAT * (band_h / H))
        i_m = i_au + 1
        ins += ["-i", str(soft_mask(sh_))]
        fc[-1] = fc[-1].replace("[b0]", "[b00]")
        fc += [f"[b00]split=2[b01][b02]", f"[b02]crop={W}:{sh_}:0:{band_y},scale=90:{e2(sh_ / 12)}:flags=area,boxblur=3:2,scale={W}:{sh_}:flags=bicubic,format=yuv420p[sc]",
               f"[{i_m}:v]format=gray,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N,trim=end_frame={nf}[sm]",
               f"[sc][sm]alphamerge[sa]", f"[b01][sa]overlay=0:{band_y}:format=yuv420:shortest=1[b0]"]
    fc += [f"[{i_gr}:v]format=yuva420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N,trim=end_frame={nf}[gr]",
           f"[b0][gr]overlay=0:{grad_y}:format=yuv420[b1]"]
    for k, (clip, n_p, rv) in enumerate(pf):
        f, tw_, th = geo[clip]
        pad = f",pad={sw_}:{sth}:{(sw_ - tw_) // 2}:{sth - th}:color=black@0" if (tw_, th) != (sw_, sth) else ""
        fc.append(f"[{1 + k}:v]fps={FPS},setpts=PTS-STARTPTS,{f},setsar=1,tpad=stop_mode=clone:stop_duration=0.4,"
                  f"trim=end_frame={n_p}{',reverse' if rv else ''},setpts=PTS-STARTPTS{pad}[p{k}]")
    t_in = int(round(pieces[0]["a"] * FPS)) / FPS
    n_st = sum(n_p for _, n_p, _ in pf)
    t_out = t_in + n_st / FPS
    fc.append("".join(f"[p{k}]" for k in range(len(pf))) + f"concat=n={len(pf)}:v=1:a=0,trim=end_frame={n_st},"
              f"setpts=N/{FPS}/TB+{t_in:.4f}/TB[st]")
    yt = [f"{sy}"]
    if t_in > 0.05:
        yt.append(f"max(0,({t_in + 0.25:.3f}-t))/0.25*{sth}")
    if t_out < L - 0.05:
        yt.append(f"max(0,(t-{t_out - 0.25:.3f}))/0.25*{sth}")
    yexpr = "'" + "+".join(yt) + "'" if len(yt) > 1 else yt[0]
    en = "" if t_in <= 0.02 and t_out >= L - 0.02 else f":enable='between(t,{t_in:.3f},{t_out - 0.001:.3f})'"
    fc.append(f"[b1][st]overlay={sx}:{yexpr}:eof_action=pass:format=yuv420{en}[c0]")
    cur = "c0"
    for k, (fp, x, y, a, b) in enumerate(L_):
        en = "" if a <= 0 and b >= L else f":enable='between(t,{a:.3f},{b - 0.001:.3f})'"
        fc.append(f"[{i_lay + k}:v]setpts=PTS-STARTPTS+{max(0.0, a):.4f}/TB[l{k}]")
        fc.append(f"[{cur}][l{k}]overlay={x}:{y}:eof_action=repeat:format=yuv420{en}[o{k}]")
        cur = f"o{k}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "3", *ins, "-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", f"{i_au}:a", "-frames:v", str(nf), "-r", str(FPS), *NVENC, "-c:a", "aac", "-b:a", "192k",
           "-ar", "48000", "-shortest", *G.CLEAN, str(part)]
    err = ""
    try:
        for att in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            err = r.stderr[-800:]
            if r.returncode == 0 and B.nframes(part) == nf:
                break
            time.sleep(1 + att)
        else:
            raise RuntimeError(f"{dest.name}: ffmpeg {err} кадров {B.nframes(part) if part.exists() else 0}/{nf}")
    finally:
        wav.unlink(missing_ok=True)
    bad = bad_frames_fast(part)
    if bad:
        gd = game_dups(g0, nf + 2, f"crop={cw}:{ch}:'{xexpr}':{y0}")
        sd = set()
        for p_ in pieces:
            off = int(round(p_["a"] * FPS))
            sd |= {off - 1, off, off + 1}               # стык/разворот кусков стримера
            if not split:
                continue
            sd |= {k + off for k in B.src_dups(proxy_path(p_["clip"]), p_["c0"],
                                              int(round((p_["b"] - p_["a"]) * FPS)) + 2)}
        near = lambda b_, S: any(b_ + o in S for o in (-1, 0, 1))  # noqa: E731
        # запись игры клиента местами идёт кадр через кадр; сверка с исходником может сдвинуться на кадр (поиск cuvid)
        bad = [b_ for b_ in bad if not (near(b_, gd) or b_ in sd)]
        if bad:                                         # быстрая проверка нашла — перепроверка прежним точным путём
            bad = [b_ for b_ in G.bad_frames(part) if not (near(b_, gd) or b_ in sd)]
    if bad:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:6]}")
    if FRAME_CHECK:
        k_ref = next(k for k, q in enumerate(fc) if q.endswith("[b1]")) + 1
        box = [(0, W, sy, H, t_in, t_out)] if not split else []                # где кадр закрыт: стример и надписи
        for fp, x, y, a, b in L_:
            w_, h_ = Image.open(fp % 0).size
            box.append((x, x + w_, y, y + h_, a, b))
        k_w = ins.index(str(wav))                       # звук уже удалён — номера входов держим тишиной
        ins2 = ins[:k_w - 7] + ["-f", "lavfi", "-i", "anullsrc"] + ins[k_w + 1:]
        bad = FRAME_CHECK(part, dict(ins=ins2, fc=fc[:k_ref], out="b1", nf=nf, box=box, y0=640 if split else 0))
        if bad:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{dest.name}: кадры не как в исходнике {bad[:6]}")
    part.replace(dest)
    return dict(glines=glines, slines=slines, pieces=[(p_["clip"], round(p_["a"], 2), round(p_["b"], 2),
                                                       round(p_["c0"], 2), p_["rev"]) for p_ in pieces])


def bad_frames_fast(path: Path) -> list[int]:
    """G.bad_frames, но распаковка и уменьшение до 54×96 — в видеодекодере (h264_cuvid -resize): процессор почти не
    занят (было ~12 с процессора на ролик — больше всей остальной сборки, 29.12)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", "54x96", "-i", str(path),
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if not raw:
        return G.bad_frames(path)
    return G.bad_frames_arr(np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3))


def game_dups(ss: float, n: int, crop: str) -> set[int]:
    """Повторы записи игры В ТОЙ ЖЕ ОБЛАСТИ, что в ролике: интерфейс игры (спидометр, карта) обновляется отдельно от
    сцены, поэтому по всему кадру повтор сцены не виден (29.12, flip: 0,4–1,1 по кадру против 0,02 в кропе)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{max(0.0, ss):.3f}", "-i", str(FIX),
                          "-frames:v", str(n), "-vf",
                          f"settb=1/{FPS},setpts=N,{crop},scale=54:62", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 62, 54).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    return {k + 1 for k in range(len(d)) if d[k] < 0.6 * max(0.5, float(np.median(d[max(0, k - 3):k + 4])))}


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_matreshka_{CODE}_{pl}_{COUNTS[pl]}_v2" / f"{ID}_matreshka_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def test(only: str | None) -> int:
    from concurrent.futures import ThreadPoolExecutor
    rows = plan()
    out = WORK / "qa"
    out.mkdir(parents=True, exist_ok=True)
    want = [("fine", "P11"), ("jump", "K4"), ("van", "K3"), ("flip", "K10"), ("steal", "P12"), ("left1", "K6"),
            ("water", "K7"), ("repair", "K7")]
    pick = []
    for mid, ck in want:
        if only and mid not in only.split(","):
            continue
        v = next((r for r in rows if r["mid"] == mid and r["combo"] == ck), None)
        if v is None:
            r0 = next(r for r in rows if r["mid"] == mid)
            v = make_row(r0["i"], r0["plat"], r0["n"], 0, ck)
        pick.append(v)

    def one(v):
        dest = out / f"{ID}_test_{v['mid']}_{v['combo']}.mp4"
        if dest.exists():
            return f"{dest.name}: уже есть"
        t1 = time.time()
        try:
            info = build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-600:]}"
        return f"{dest.name}: {v['L']:.1f} с, {time.time() - t1:.0f} с | {info}"
    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    rr = plan()
    cl = Claims(WORK / "claims_v2")
    prog = Progress("build_2619_v2.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for alt in (0, 0, 1, 2):
            try:
                build(v if not alt else make_row(v["i"], v["plat"], v["n"], alt), dest)
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        else:
            print("ОШИБКА", key, err, flush=True)
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog("сборка", made[0], len(rr))
        if made[0] % 20 == 0:
            print(f"{made[0]} готово, {made[0] / max(1, time.time() - t0) * 60:.1f}/мин", flush=True)
    order = rr[::-1] if reverse else rr
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, order))
    print("готово", made[0], f"{(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    make_proxies()
    if a.test:
        sys.exit(test(a.only))
    if a.batch:
        sys.exit(batch(a.jobs, a.reverse))
    rows = plan()
    import collections
    print(len(rows), collections.Counter((r["mid"], r["combo"]) for r in rows).most_common(8))
