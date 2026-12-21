#!/usr/bin/env python3
"""1816 Vibe City (pt-BR, EBRABO) — три лучших ролика 20.11 заново, по 500 TT + 500 YT каждого (3000).

ТЗ 23.11: «по 500 на каждый, тот же контент, но уникальным и несхожим, и чтобы смотреть было приятно; размер 1:1,
тайтл сверху — всё прям как в последних Матрёшках и Вайб Сити; + 500 по YT каждому → 3000».
Три ролика (YouTube, канал постинга 20.11) = наши Vibe City 19.11 (build_vibecity.py):
  inspektor  QpNCHC0C2rE «O fiscal me achou antes de eu aprender o caminho»  — сцена t1 «проснулся в чужом доме»
  perviy_den dJwhmm0Fsm4 «O primeiro dia no trampo já começou assim»          — сцена t1
  cena       kPeGo4fHYbg «O preço tava bom até eu abrir a boca»               — сцена t13 «проехал на красный»
Заголовок YouTube = хук, по которому юзер считал результат («лучший хук по сумме») → он и стоит тайтлом сверху.

Ролик (как 1738 v2 / 1693 v2): чёрный 1080×1920, окно игры 1:1 во всю ширину (1080×1080, y 440–1520) — квадрат из
полной высоты записи 2556×1180; тайтл — белый TikTok Sans Black без плашки над окном, мягкая тень; голос стримера
ElevenLabs той же сцены (vc_t01 / vc_t13) + субтитры pt-BR внизу окна; перебивка EBRABO · Código na descrição поверх
верха окна в паузе на 40–60 %; звук игры тихо + забавная музыка (одобренные треки Матрёшки) под голосом.
Монтаж от голоса: каждая фраза — свой кусок из ПУЛА подходящих мест записи (кладовка / дверь / разворот к камере /
спальня; светофор / штраф / полиция / площадь / куст / таран) — один и тот же сюжет, разные кадры → ёмкость.
Уникальность: свой кусок записи на каждую фразу, свой зум/сдвиг/наезд окна, свой размер/место тайтла и субтитров,
поле света в окне, свой вариант голоса (темп ±3 %, тон ±0,5 пт), своя музыка; приёмка ≤ ACC_MAX общих кадров
(40 бит, прямые и зеркальные, в обе стороны) со всеми принятыми + с Vibe City 19.11 и 1693 (v1, v2 — та же запись).

  python build_1816.py --prep                  # заготовки 30 к/с (полоса по x) + варианты голоса
  python build_1816.py --test 6                # → output/_work/1816/test (+ QA)
  python build_1816.py --n 500 --jobs 6        # партия: 3 набора × (TT 500 + YT 500)
  python farm_jobs.py run --hosts ttshop --copies 2 build_1816.py --n 500 --jobs 1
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

os.environ.setdefault("GPU_STAGGER", "1")
os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_vibecity as V  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SR = V.W, V.H, V.FPS, V.SR
SW, SH = V.SW, V.SH
ID = "1816"
WORK = ROOT / "output" / "_work" / "1816"
V.WORK = WORK                                             # кэш слоёв (cached_layer) — свой
PXD = ROOT / "downloads" / "1816" / "proxy"
PX_JSON = WORK / "proxy.json"
VOD = ROOT / "downloads" / "1816" / "vo"
AUDC = ROOT / "downloads" / "1816" / "audio_npy"
MUSIC_DIR = ROOT / "downloads" / "matryoshka" / "music_funny"
MUSIC = ["dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3"]   # одобрены юзером (1738 v2)
WY, WS = 440, 1080                                        # окно игры 1:1
WE = 1200                                                 # распаковка окна больше окна: запас под медленный наезд (±70 px)
SLK = WE - WS
BAND = (580, 1260)                                        # сверка: общая часть окон (y 420…460), без тайтла/субтитров
WYS = (420, 440, 460)                                     # верх окна у ролика (±20 px — на глаз незаметно, для несхожести)
V.BAND = BAND
V.BW8, V.BH8 = W // 8, (BAND[1] - BAND[0]) // 8
BW8, BH8 = V.BW8, V.BH8
PUNCH = 1.08
ZOOM_MAX = 1.35                                           # зум окна с «ударом» — не больше (юзер, 23.11)
PROMO_LEN = 1.3
CUVID_DY = 4          # V.decode_checks: строка 1/4 ролика = строки полного кадра на 4 px выше (замер 23.11: 1,7 против 11,5)
ACC_MAX = int(os.environ.get("ACC_1816", "7"))           # ≤ 7 общих кадров из ~620 (≈ 1,1 %; юзер: «1,27 % не так уж много»)
OLD_MAX = 2

SETS = {
    "inspektor": dict(tid="t1", title="O fiscal me achou antes de eu aprender o caminho", yt="QpNCHC0C2rE"),
    "perviy_den": dict(tid="t1", title="O primeiro dia no trampo já começou assim", yt="dJwhmm0Fsm4"),
    "cena": dict(tid="t13", title="O preço tava bom até eu abrir a boca", yt="kPeGo4fHYbg"),
}
# записи (заготовка — кусок записи): t1 «в чужом доме» — дом героя + два чужих интерьера (особняк, квартира ограбления),
# у ролика ОДИН дом (герой не меняется внутри ролика); t13 — погоня целиком
SRC = {"home": ("Vibe City_home.mp4", 35.0, 108.5), "mafia": ("Vibe City_mafia_house.mp4", 2.5, 28.5),
       "robbery": ("Vibe City_house_robbery_gone_wrong.mp4", 51.5, 96.0),
       "gang_a": ("Vibe City_gang_1st_mission.mp4", 258.5, 285.0), "gang_b": ("Vibe City_gang_1st_mission.mp4", 495.0, 541.0),
       "police": ("Vibe City_police_car_chase.mp4", 15.0, 251.5),
       # 24.11 (юзер: «брать другие сцены Vibe City»): t13 — новый пикап и ночные поездки (1st_car_tuning), чёрный пикап
       # (1st_car_roadrage, места без 1693), участок полиции (in_police) — «calma, seu guarda» / «só queria dar uma voltinha»
       "tuning_a": ("Vibe City_1st_car_tuning.mp4", 110.0, 146.0), "tuning_b": ("Vibe City_1st_car_tuning.mp4", 163.0, 207.0),
       "tuning_c": ("Vibe City_1st_car_tuning.mp4", 388.0, 439.0), "roadrage": ("Vibe City_1st_car_roadrage.mp4", 30.0, 165.0),
       "inpolice": ("Vibe City_in_police.mp4", 12.0, 101.0),
       # t1 «cadê a saída?» / «vou ter que morar aqui!» — улица у дома тем же героем (белая футболка / чёрное худи)
       "randome_s": ("Vibe City_randome_1.mp4", 128.0, 216.0), "gang_s": ("Vibe City_gang_1st_mission.mp4", 138.0, 259.0),
       "mafia_s": ("Vibe City_mafia_house.mp4", 79.0, 110.0)}
STREET = {"white": [("randome_s", 128.5, 153.0, .5), ("randome_s", 158.5, 168.0, .5), ("tuning_a", 110.0, 118.0, .5)],
          "black": [("gang_s", 140.0, 166.0, .5), ("gang_s", 213.0, 258.0, .5), ("mafia_s", 80.0, 109.0, .5)]}
HERO = {"home": "white", "mafia": "black", "robbery": "black", "gang_a": "black", "gang_b": "black"}
# t13: начало ролика (фразы 1–2) — из «основной» записи ролика; полиция (3–9) — погоня; 5 и 9 — иногда участок
T13_PRIMARY = [("police", 0.45), ("tuning", 0.3), ("roadrage", 0.25)]
T13_ALT = {
    "tuning": {0: [("tuning_a", 112.0, 131.0, .5), ("tuning_a", 131.0, 145.0, .5), ("tuning_b", 164.0, 186.0, .5)],
               1: [("tuning_b", 164.0, 206.0, .5), ("tuning_c", 390.0, 438.0, .5)]},
    "roadrage": {0: [("roadrage", 33.0, 58.0, .5)], 1: [("roadrage", 107.0, 125.5, .5), ("roadrage", 138.0, 164.0, .5)]},
}
INPOL = [("inpolice", 14.0, 28.5, .5), ("inpolice", 36.0, 68.5, .5), ("inpolice", 76.0, 80.5, .5), ("inpolice", 86.0, 100.5, .5)]
HOUSES = {"t1": [("home", 0.4), ("robbery", 0.2), ("mafia", 0.12), ("gang_a", 0.1), ("gang_b", 0.18)], "t13": [("police", 1.0)]}
GENERIC = {"home": [(37.0, 41.0, .5), (47.5, 57.0, .5), (60.5, 72.0, .5), (80.0, 105.0, .5)],
           "mafia": [(3.0, 13.6, .5), (19.2, 27.8, .5)],
           "robbery": [(52.2, 72.0, .5), (72.0, 95.6, .5)],
           "gang_a": [(259.5, 267.6, .5), (273.8, 283.8, .5)], "gang_b": [(496.0, 518.0, .5), (518.0, 540.0, .5)],
           "police": [(16.0, 24.0, .47), (30.0, 62.0, .47), (66.5, 80.5, .47), (92.5, 108.6, .47), (127.5, 141.0, .47),
                      (153.5, 176.8, .47), (189.0, 195.0, .48), (223.0, 242.4, .48)]}
P_GENERIC = 0.4                                           # доля «любого места» записи вместо места фразы (ёмкость)
BAND_X = (0.16, 0.86)                                     # заготовка: полоса по x (доли ширины)
# фраза → пул мест записи (a, b, x героя): одно и то же по смыслу, разные кадры. Глазами по листам 2 к/с (23.11).
LINES = {
    "t1": [  # места — в записи home
        ("Mano, acordei na casa de um cara e nem sei quem é o dono.",
         [(37.0, 41.0, .5), (47.5, 53.0, .5), (53.0, 57.0, .5), (60.5, 64.5, .5), (65.0, 71.0, .5), (83.0, 87.0, .5),
          (90.0, 95.0, .5), (95.0, 100.5, .5)]),
        ("Pera… tem alguém ali?", [(40.5, 43.0, .5), (71.0, 74.0, .5), (86.0, 88.5, .5), (100.0, 102.0, .5)]),
        ("Ih, caraca!", [(43.0, 44.8, .5), (74.0, 76.2, .52), (57.0, 59.0, .5), (88.0, 89.5, .5)]),
        ("Salve, chefe!", [(44.5, 46.2, .5), (76.5, 78.2, .52), (101.0, 102.6, .5)]),
        ("Tô só olhando, pô!", [(45.5, 47.6, .5), (77.6, 79.2, .55), (59.0, 60.6, .5)]),
        ("Rapaziada, cadê a saída?", [(47.5, 52.5, .5), (65.0, 70.5, .5), (53.0, 56.8, .5), (102.5, 105.2, .5)]),
        ("Não, esse é o banheiro.", [(41.5, 44.2, .5), (77.4, 79.4, .6)]),
        ("Meu Deus, vou ter que morar aqui!", [(80.0, 84.6, .5), (90.5, 95.0, .5), (95.0, 100.2, .5), (83.5, 86.2, .5)]),
    ],
    # t13 — места погони, которых НЕТ в 1693 v2 (та же запись и раскладка той же ночью: «с прошлыми 53»), кроме штрафа
    "t13": [
        ("Mano, peguei minha caminhonete pra dar uma volta tranquila.", [(16.0, 24.0, .47), (30.0, 46.0, .47), (66.5, 80.5, .47)]),
        ("Ih, o sinal fechou… passei!", [(46.0, 57.8, .47), (92.5, 108.6, .47), (127.5, 137.0, .47)]),
        ("Multa de duzentos?!", [(57.0, 61.2, .47), (108.9, 112.6, .47)]),
        ("A polícia tá atrás de mim, véi!", [(120.5, 123.5, .47), (127.5, 141.0, .47), (153.5, 165.0, .47), (113.0, 126.5, .47),
                                             (138.0, 155.5, .47)]),
        ("Calma, seu guarda, foi sem querer!", [(153.5, 172.0, .47), (189.0, 195.0, .48)]),
        ("Pera, a praça não!", [(165.0, 176.6, .48), (223.0, 233.0, .48)]),
        ("Caí na moita, rapaziada!", [(178.8, 182.6, .48), (238.0, 242.4, .48)]),
        ("Tão me cercando!", [(189.0, 195.0, .48), (223.0, 230.0, .48), (183.0, 190.0, .48), (204.0, 216.0, .48)]),
        ("Eu só queria dar uma voltinha, pô!", [(189.0, 195.0, .48), (223.0, 237.0, .48)]),
    ],
}
VOICE_VAR = [(t, p) for t in (0.97, 1.0, 1.03) for p in (-0.5, 0.0, 0.5)]   # темп × тон (полутоны)


# ---------------- заготовки и голос ----------------
def pxi() -> dict:
    return json.loads(PX_JSON.read_text(encoding="utf-8"))


def prep() -> None:
    PXD.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    idx = {}
    for tid, (src, t0, t1) in SRC.items():
        x0 = G._even(SW * BAND_X[0])
        w_ = G._even(SW * (BAND_X[1] - BAND_X[0]))
        name = f"{tid}_{t0:.0f}_{t1:.0f}.mp4"
        if not (PXD / name).exists():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-hwaccel", "cuda",
                                "-i", str(V.SRC / src), "-vf", f"fps={FPS},crop={w_}:{SH}:{x0}:0", "-c:v", "h264_nvenc",
                                "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "15", "-bf", "0", "-c:a", "aac",
                                "-b:a", "256k", "-ar", str(SR), "-map_metadata", "-1", str(PXD / name)],
                               capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(r.stderr[-800:])
        idx[tid] = dict(file=name, t0=t0, t1=t1, x0=x0, w=w_)
        print(f"  заготовка {name}: x {x0}+{w_}", flush=True)
    PX_JSON.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    VOD.mkdir(parents=True, exist_ok=True)
    for tid in ("t1", "t13"):                              # голос сцены
        base = V.VO / f"vc_t{int(tid[1:]):02d}.mp3"
        for tempo, pitch in VOICE_VAR:
            dst = VOD / f"{tid}_{tempo:.2f}_{pitch:+.1f}.wav"
            if dst.exists():
                continue
            r_ = 2 ** (pitch / 12)
            af = f"asetrate={SR}*{r_:.5f},aresample={SR},atempo={tempo / r_:.5f}"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(base), "-af", af, "-ar", str(SR), "-ac", "2", str(dst)],
                           check=True)
    print("варианты голоса:", len(list(VOD.glob("*.wav"))), flush=True)


_AUD: dict = {}


def aud(path: Path) -> np.ndarray:
    """Звук файла целиком (стерео 48 кГц float32) — из кэша npy рядом (один раз через ffmpeg), mmap."""
    path = Path(path)
    if str(path) not in _AUD:
        npy = AUDC / (path.stem + ".npy")
        if not npy.exists():
            AUDC.mkdir(parents=True, exist_ok=True)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                                 capture_output=True).stdout
            tmp = npy.with_name(npy.stem + f".{os.getpid()}.npy")
            np.save(tmp, np.frombuffer(raw, np.float32).reshape(-1, 2))
            try:
                os.replace(tmp, npy)
            except OSError:                                  # соседний процесс уже положил тот же кэш
                tmp.unlink(missing_ok=True)
        _AUD[str(path)] = np.load(npy, mmap_mode="r")
    return _AUD[str(path)]


def aseg(path: Path, t0: float, dur: float) -> np.ndarray:
    a = aud(path)
    i0 = max(0, round(t0 * SR))
    x = np.array(a[i0:i0 + round(dur * SR)], np.float32)
    n = round(dur * SR)
    return x if len(x) >= n else np.concatenate([x, np.zeros((n - len(x), 2), np.float32)])


_WORDS: dict = {}


def words_of(tid: str, tempo: float) -> list:
    """Слова сценария с временем в варианте голоса (тайминг базового файла / темп)."""
    if tid not in _WORDS:
        _WORDS[tid] = V.script_times(tid, V.VO / f"vc_t{int(tid[1:]):02d}.mp3")[1]
    return [(a / tempo, b / tempo, w) for a, b, w in _WORDS[tid]]


# ---------------- план ----------------
def plan(rng: random.Random, sid: str) -> dict:
    S = SETS[sid]
    tid = S["tid"]
    tempo, pitch = rng.choice(VOICE_VAR)
    take = VOD / f"{tid}_{tempo:.2f}_{pitch:+.1f}.wav"
    words = words_of(tid, tempo)
    lead = round(rng.uniform(0.15, 0.3), 2)
    lines = LINES[tid]
    starts, k = [], 0
    for ln, _ in lines:
        starts.append(words[min(k, len(words) - 1)][0])
        k += len(ln.split())
    v_end = words[-1][1]
    bounds = [0.0] + [lead + s for s in starts[1:]] + [lead + v_end + 0.55]
    # фразы короче 1 с — вместе со следующей (не мельтешить); кусок берёт место из пула первой фразы
    groups, i = [], 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and bounds[j + 1] - bounds[i] < 1.0:
            j += 1
        groups.append((i, j))
        i = j + 1
    names, wts = zip(*HOUSES[tid])
    house = rng.choices(names, weights=wts)[0]
    primary = rng.choices(*zip(*T13_PRIMARY))[0] if tid == "t13" else house
    px = pxi()[house]
    spec_src = "home" if tid == "t1" else "police"
    used: list[tuple[float, float]] = []
    pcs = []
    # окно ближе к верху записи: спидометр/уведомления игры внизу по центру уходят за край, субтитры читаются чище
    # t13: крупнее, чем 1693 v2 (там 1.0–1.35) — та же запись не должна совпасть кадрами; t1: шире разброс (интерьеры
    # однотонные — у отпечатков мало «зацепок», нужен разный масштаб и сдвиг)
    # ПРАВИЛО ЮЗЕРА (1761, 23.11: «1.75 слишком сильный же зум»): зум куска ≤ 1.35 вместе с «ударом» (×1.08);
    # разнообразие — сдвиг окна по x/y, наезд, выбор места записи, тайминг (а не зум)
    zoom = round(rng.uniform(WE / WS + 0.005, ZOOM_MAX / PUNCH), 3)
    jx = rng.uniform(-0.15, 0.15)
    jy = rng.uniform(-1.0, -0.4) if tid == "t13" else rng.uniform(-0.9, 0.3)
    for gi, (i, j) in enumerate(groups):
        L = bounds[j + 1] - bounds[i]
        n = max(12, round(L * FPS))
        best = None
        for _ in range(40):
            src_i = house
            if tid == "t13" and i in (0, 1) and primary != "police":
                src_i, a, b, hx = rng.choice(T13_ALT[primary][i])
            elif tid == "t13" and i in (4, 8) and rng.random() < 0.35:
                src_i, a, b, hx = rng.choice(INPOL)
            elif tid == "t1" and i in (5, 7) and rng.random() < 0.4:      # «cadê a saída?» / «morar aqui» — на улице
                src_i, a, b, hx = rng.choice(STREET[HERO[house]])
            elif house == spec_src and rng.random() >= P_GENERIC:
                a, b, hx = rng.choice(lines[i][1])
            else:
                a, b, hx = rng.choice(GENERIC[house])
            span = max(0.0, (b - a) - L)
            st = a + rng.uniform(0, span)
            st = min(st, pxi()[src_i]["t1"] - L - 0.3)
            ov = sum(max(0.0, min(st + L, u1) - max(st, u0)) for us, u0, u1 in used if us == src_i)
            if best is None or ov < best[0]:
                best = (ov, st, hx, src_i)
            if ov == 0:
                break
        _, st, hx, src_i = best
        used.append((src_i, st - 0.2, st + L + 0.2))
        ox0, oy0 = rng.uniform(0, SLK), rng.uniform(0, SLK)
        ox1 = min(SLK, max(0.0, ox0 + rng.uniform(-70, 70)))
        oy1 = min(SLK, max(0.0, oy0 + rng.uniform(-70, 70)))
        pcs.append(dict(src=src_i, t=round(st, 3), n=n, hx=hx, punch=rng.random() < 0.35,
                        o=[round(ox0, 1), round(oy0, 1), round(ox1, 1), round(oy1, 1)]))
    assert all(zoom * (PUNCH if p["punch"] else 1.0) <= ZOOM_MAX + 1e-6 for p in pcs), ("зум > 1.35", zoom)
    nf_v = sum(p["n"] for p in pcs)
    total_v = nf_v / FPS
    gaps = [(lead + words[q][1], lead + words[q + 1][0]) for q in range(len(words) - 1)]
    cands = [g for g in gaps if 0.4 * total_v <= g[0] <= 0.6 * total_v]
    pg = max(cands, key=lambda g: g[1] - g[0]) if cands else min(gaps, key=lambda g: abs(g[0] - 0.5 * total_v))
    promo_t = min(pg[0] + 0.08, (pg[0] + pg[1]) / 2)
    promo_f = round(promo_t * FPS)
    promo_n = round(PROMO_LEN * FPS)
    shift = lambda t: t + (promo_n / FPS if t >= promo_t else 0.0)  # noqa: E731
    subs, cur = [], []
    for wd in words:
        cur.append(wd)
        txt = " ".join(x[2] for x in cur)
        weak = V.norm(wd[2]) in V.STOP_PT and not re.search(r"[.!?…,]$", wd[2])
        if (len(cur) >= 3 and not weak) or len(cur) >= 5 or (len(txt) >= 18 and not weak) or re.search(r"[.!?…,]$", wd[2]):
            subs.append([shift(lead + cur[0][0]), shift(lead + cur[-1][1]), txt])
            cur = []
    if cur:
        subs.append([shift(lead + cur[0][0]), shift(lead + cur[-1][1]), " ".join(x[2] for x in cur)])
    for q in range(len(subs) - 1):
        subs[q][1] = subs[q + 1][0] if subs[q + 1][0] - subs[q][1] < 0.5 else subs[q][1] + 0.3
    subs[-1][1] += 0.4
    mfile = rng.choice(MUSIC)
    return dict(sid=sid, tid=tid, house=house, primary=primary, take=str(take), tempo=tempo, pitch=pitch, lead=lead, words=words, pcs=pcs,
                zoom=zoom, jx=round(jx, 4), jy=round(jy, 3), promo_f=promo_f, promo_n=promo_n, promo_t=promo_t,
                subs=subs, title=S["title"], total=(nf_v + promo_n) / FPS, nf=nf_v + promo_n,
                light_seed=rng.randrange(10 ** 9), light_amp=round(rng.uniform(0.05, 0.075), 4),
                title_px=rng.choice([76, 82, 88]), title_dy=rng.choice([-24, -8, 8, 24]), wy=rng.choice(WYS),
                sub_px=rng.choice([68, 74, 80]), sub_off=rng.choice([0, 22, 44]),
                game_db=round(rng.uniform(13.0, 16.0), 2), music=mfile, music_off=round(rng.uniform(0, 30), 2),
                music_db=round(rng.uniform(15.0, 18.0), 2),
                sfx=rng.choice(["swing_487667.mp3", "simple_382724.mp3"]))


# ---------------- звук ----------------
def build_audio(pp: dict, dest: Path) -> None:
    """Голос (вариант темпа/тона), звук игры по кускам (тихо), забавная музыка ниже голоса, тишина игры на стоп-кадре
    EBRABO, whoosh + pop на перебивке; loudnorm −14 + лимитер (как Vibe City 19.11)."""
    n_total = round(pp["total"] * SR)
    game = []
    for p in pp["pcs"]:
        px = pxi()[p["src"]]
        game.append(aseg(PXD / px["file"], p["t"] - px["t0"], p["n"] / FPS))
    game = np.concatenate(game)
    pa, pn = round(pp["promo_f"] / FPS * SR), round(pp["promo_n"] / FPS * SR)
    game = np.concatenate([game[:pa], np.zeros((pn, 2), np.float32), game[pa:]])
    v = np.array(aud(Path(pp["take"])), np.float32)
    v *= 0.8 / (np.percentile(np.abs(v), 99.5) + 1e-6)
    lv = V.loud_db(v)
    game *= 10 ** (min(6.0, lv - pp["game_db"] - V.loud_db(game)) / 20)
    game = (0.4 * np.tanh(game / 0.4)).astype(np.float32)
    va = round(pp["lead"] * SR)
    vt = np.zeros((n_total + SR, 2), np.float32)
    head, tail = v[: max(0, pa - va)], v[max(0, pa - va):]
    vt[va:va + len(head)] += head
    vt[pa + pn:pa + pn + len(tail)] += tail[: max(0, len(vt) - pa - pn)]
    mix = vt[:n_total].copy()
    mix[: min(len(game), n_total)] += game[:n_total]
    mu = aseg(MUSIC_DIR / pp["music"], pp["music_off"], n_total / SR)
    mu *= 10 ** ((lv - pp["music_db"] - V.loud_db(mu)) / 20)
    fi, fo = int(0.25 * SR), int(0.8 * SR)
    mu[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mu[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    mix += mu
    wh = aseg(V.SFX / "whoosh" / pp["sfx"], 0, 1.0)
    pop = aseg(V.SFX / "pop" / "pop_402323.mp3", 0, 0.5)
    a0 = max(0, pa - len(wh) // 3)
    mix[a0:a0 + len(wh)] += wh[: max(0, n_total - a0)] * 0.45
    mix[pa + SR // 10:pa + SR // 10 + len(pop)] += pop[: max(0, n_total - pa - SR // 10)] * 0.55
    mix *= 10 ** ((-14.5 - V.loud_db(mix)) / 20)                   # громкость ≈ −14,5 (без loudnorm: быстрее)
    mix = (0.89 * np.tanh(mix / 0.89)).astype(np.float32)           # мягкий потолок ≈ −1 дБ
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())


# ---------------- картинка ----------------
def dec_window(pp: dict, p: dict) -> tuple[int, int, int, int]:
    """Квадрат в заготовке, который распаковщик режет и растягивает до WE×WE (окно WS + запас наезда)."""
    px = pxi()[p["src"]]
    z = pp["zoom"] * (PUNCH if p["punch"] else 1.0)
    cw = G._even(min(SH, SH * WE / (z * WS)))
    cx = SW * min(0.95, max(0.05, p["hx"] + pp["jx"])) - px["x0"]
    x = G._even(min(px["w"] - cw, max(0, cx - cw / 2)))
    y = G._even(min(SH - cw, max(0, (SH - cw) / 2 * (1 + pp["jy"]))))
    return x, y, cw, cw


def offsets(p: dict) -> np.ndarray:
    n = p["n"]
    ox0, oy0, ox1, oy1 = p["o"]
    k = np.arange(n) / max(1, n - 1)
    xs = np.rint(ox0 + (ox1 - ox0) * k).astype(int) & ~1
    ys = np.rint(oy0 + (oy1 - oy0) * k).astype(int) & ~1
    return np.stack([np.clip(xs, 0, SLK), np.clip(ys, 0, SLK)], 1)


def title_img(text: str, px: int, dy: int, wy: int = WY) -> tuple[Image.Image, tuple]:
    """Белый TikTok Sans Black без плашки над окном (полоса 200…wy−20), мягкая тень (как 1738 v2 / 1693 v2)."""
    top_, bot_ = 200, wy - 20
    while True:
        f = V.font(px)
        lines = V.wrap([text], f, 800)
        asc, desc = f.getmetrics()
        adv = round(px * 1.14)
        th = adv * (len(lines) - 1) + asc + desc
        if (th <= bot_ - top_ - 8 and max(f.getlength(s) for s in lines) <= 800) or px <= 48:
            break
        px -= 2
    y0 = top_ + (bot_ - top_ - th) // 2 + dy
    y0 = max(top_, min(bot_ - th, y0))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds, d = ImageDraw.Draw(sh), ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        ds.text((W / 2, y0 + i * adv + asc + 4), s, font=f, anchor="ms", fill=(0, 0, 0, 180))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        d.text((W / 2, y0 + i * adv + asc), s, font=f, anchor="ms", fill=(255, 255, 255, 255))
    tw = max(f.getlength(s) for s in lines)
    return img, (round(W / 2 - tw / 2), y0, round(W / 2 + tw / 2), y0 + th)


def sub_img(txt: str, px: int, off: int, wy: int = WY) -> Image.Image:
    """Субтитр внизу окна (белый с обводкой, как в оригинале), в безопасной зоне, ниже полосы сверки."""
    for top in (wy + WS - 160, wy + WS - 190, wy + WS - 220):
        top = max(BAND[1] + 12, top - off)
        im = V.text_png([txt], px, top, max_w=780, min_px=56)
        bb = im.getbbox()
        if not check_box(W, H, bb) and bb[3] <= wy + WS - 8:
            break
    assert not check_box(W, H, im.getbbox()), ("субтитр вне зоны", txt)
    return im


def promo_img(wy: int = WY) -> Image.Image:
    """EBRABO · Código na descrição — плашка поверх верха окна, без затемнения (как OTDUSHI в 1738 v2)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bw, bh = 700, 300
    x0, y0 = (W - bw) // 2, wy + 70
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=42, fill=(255, 196, 0, 252), outline=(20, 20, 20, 255), width=6)
    d.text((W / 2, y0 + 150), "EBRABO", font=V.font(142), anchor="ms", fill=(20, 20, 20, 255))
    f2 = V.font(52, V.FONT_B)
    t2 = "Código na descrição"
    w2 = f2.getlength(t2)
    xt = (W - w2 - 56) / 2
    d.text((xt, y0 + 236), t2, font=f2, anchor="ls", fill=(20, 20, 20, 255))
    cx, cy = xt + w2 + 30, y0 + 220
    d.polygon([(cx - 18, cy - 16), (cx + 18, cy - 16), (cx, cy + 13)], fill=(20, 20, 20, 255))
    assert not check_box(W, H, (x0, y0, x0 + bw, y0 + bh))
    return img


def layers(pp: dict, keep: Path) -> list:
    """base: поле света только в окне + тайтл над окном (полный кадр, один на ролик); субтитры и EBRABO — из кэша."""
    light = V.light_png(random.Random(pp["light_seed"]), None, amp=pp["light_amp"])
    wy = pp["wy"]
    la = np.array(light)
    la[:wy, :, 3] = 0
    la[wy + WS:, :, 3] = 0
    tl, box = title_img(pp["title"], pp["title_px"], pp["title_dy"], wy)
    assert not check_box(W, H, box) and box[3] < wy, ("тайтл вне зоны/на окне", box)
    base = Image.alpha_composite(Image.fromarray(la, "RGBA"), tl)
    base.save(keep / "base.png", compress_level=1)
    out = [(keep / "base.png", 0, 0, 0.0, pp["total"] + 1)]
    p0, p1 = pp["promo_f"] / FPS, (pp["promo_f"] + pp["promo_n"]) / FPS
    for a, b, txt in pp["subs"]:
        if a < p1 and b > p0:
            if a < p0:
                b = p0
            else:
                a = max(a, p1)
        if b - a < 0.12:
            continue
        spx, soff = pp["sub_px"], pp["sub_off"]
        png, x0, y0 = V.cached_layer(f"sub|1816|{txt}|{spx}|{soff}|{wy}", lambda: sub_img(txt, spx, soff, wy))
        out.append((png, x0, y0, a, b))
    png, x0, y0 = V.cached_layer(f"promo|1816|v1|{wy}", lambda: promo_img(wy))
    out.append((png, x0, y0, p0, p1))
    return out


def render(pp: dict, dest: Path, keep: Path) -> Path:
    """cuvid режет квадрат и растягивает до WE×WE → кадры в памяти → crop 1080×1080 с медленным наездом → склейка →
    стоп-кадр под EBRABO → pad на чёрный 1080×1920 (окно y 440) → слои обычным overlay → NVENC (CLAUDE.md)."""
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(pp, keep / "a.wav")
    lays = layers(pp, keep)
    seg_inputs, lay_inputs, fc = [], [], []
    for i, p in enumerate(pp["pcs"]):
        px = pxi()[p["src"]]
        f_ = PXD / px["file"]
        n = p["n"]
        ox0, oy0, ox1, oy1 = p["o"]
        nn = max(1, n - 1)
        ss = max(0.0, (round((p["t"] - px["t0"]) * FPS) - 0.5) / FPS)
        seg_inputs += ["-ss", f"{ss:.4f}", "-t", f"{n / FPS + 0.4:.4f}", *G.gpu_input(f_, crop=dec_window(pp, p), resize=(WE, WE))]
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,"
                  f"crop={WS}:{WS}:x='{ox0}+({ox1 - ox0:.1f})*min(n\\,{nn})/{nn}':y='{oy0}+({oy1 - oy0:.1f})*min(n\\,{nn})/{nn}',"
                  f"setsar=1,format=yuv420p,tpad=stop_mode=clone:stop={n + 2},trim=end_frame={n},setpts=PTS-STARTPTS[s{i}]")
    k = len(pp["pcs"])
    fc.append("".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,loop=loop={pp['promo_n']}:size=1:"
              f"start={pp['promo_f']},setpts=N/{FPS}/TB,format=yuv420p,pad={W}:{H}:0:{pp['wy']}:black[b0]")
    cur = "b0"
    for j, (png, ox, oy, a, b) in enumerate(lays):
        lay_inputs += ["-i", str(png)]
        fc.append(f"[{k + 1 + j}:v]format=rgba[l{j}]")
        en = "" if j == 0 else f":enable='between(t,{a:.3f},{b:.3f})'"
        fc.append(f"[{cur}][l{j}]overlay={ox}:{oy}{en}[o{j}]")
        cur = f"o{j}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *seg_inputs, "-i", str(keep / "a.wav"), *lay_inputs,
           "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]", "-map", f"{k}:a", "-frames:v", str(pp["nf"]),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return dest


# ---------------- проверка ----------------
def reference(pp: dict, keep: Path) -> tuple[list[np.ndarray], list[int]]:
    q = WE // 4
    ins, fc, outs, pres = [], [], [], []
    for i, p in enumerate(pp["pcs"]):
        px = pxi()[p["src"]]
        f_ = PXD / px["file"]
        # с ТОЙ ЖЕ точки, что сборка (pre = 0): распаковка с другой точки входа на записи с «повторами» игры давала
        # другой порядок одинаковых кадров → ложные «сдвиги» (погоня, 23.11); назад от начала куска не смотрим
        k0 = round((p["t"] - px["t0"]) * FPS)
        pre = 0
        ss = max(0.0, (k0 - 0.5) / FPS)
        pres.append(pre)
        # тем же путём, что сборка (распаковщик растягивает до WE×WE), затем площадью до 1/4: иначе при «наезде»
        # (окно 760–900 px → 1144) эталон мягче ролика на ~6–9 уровней и ловятся ложные сдвиги кадров
        ins += ["-ss", f"{ss:.4f}", "-t", f"{(p['n'] + pre + 6) / FPS:.4f}", *G.gpu_input(f_, crop=dec_window(pp, p), resize=(WE, WE))]
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,scale={q}:{q}:flags=area,format=gray[r{i}]")
        outs += ["-map", f"[r{i}]", "-fps_mode", "passthrough", "-f", "rawvideo", str(keep / f"ref{i}.raw")]   # без дублей кадров
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), *outs],
                       capture_output=True, timeout=300)
    refs = []
    for i in range(len(pp["pcs"])):
        a = np.fromfile(keep / f"ref{i}.raw", np.uint8)
        refs.append(a.reshape(-1, q, q).astype(np.float32) if len(a) else np.zeros((0, q, q), np.float32))
    return refs, pres


def frame_check(pp: dict, G_: np.ndarray, keep: Path, margin: float = 1.5, junk: float = 18.0) -> tuple[list, np.ndarray]:
    """КАЖДЫЙ кадр полосы BAND (окно без тайтла и субтитров) = кадр записи по плану; стоп-кадр EBRABO — пропуск.
    Векторно: окно каждого кадра записи считается один раз (со сдвигом «своего» кадра ролика; соседние ±3 кадра —
    наезд за 3 кадра < 0,5 px в 1/4), затем все кандидаты ±3 сразу."""
    y0, y1 = BAND
    y0, y1 = y0 - CUVID_DY, y1 - CUVID_DY                     # распаковщик при уменьшении до 1/4 сдвигает строки на 4 px
    wy = pp["wy"]
    la = np.asarray(Image.open(keep / "base.png").crop((0, y0, W, y1)).resize((BW8, BH8), Image.Resampling.BOX), np.float32)
    al, lg = la[..., 3] / 255, la[..., 0] * 0.299 + la[..., 1] * 0.587 + la[..., 2] * 0.114
    exp = np.zeros((pp["nf"], BH8, BW8), np.float32)
    if len(G_) != pp["nf"]:
        return [("кадров", len(G_), pp["nf"])], exp
    refs, pres = reference(pp, keep)
    flags, f = [], 0
    pf, pn = pp["promo_f"], pp["promo_n"]
    qb0, qb1 = (y0 - wy) // 4, (y1 - wy) // 4
    wq = W // 4
    for p, src, pre in zip(pp["pcs"], refs, pres):
        m, n = len(src), p["n"]
        if not m:
            return [("запись не прочиталась",)], exp
        offs = offsets(p) / 4
        kk = np.minimum(pre + np.arange(n), m - 1)
        cand = np.clip(kk[:, None] + np.arange(-3, 4)[None, :], 0, m - 1)
        pos = np.argmax(cand == kk[:, None], axis=1)
        sj = f + np.arange(n)
        oj = sj + np.where(sj > pf, pn, 0)
        groups: dict = {}
        for j in range(n):                                   # кадры с одним сдвигом окна — одной операцией
            groups.setdefault((float(offs[j, 0]), float(offs[j, 1])), []).append(j)
        for (ox, oy), jl in groups.items():
            jl = np.asarray(jl)
            lo, hi = int(cand[jl].min()), int(cand[jl].max()) + 1
            ix, iy = int(ox), int(oy)
            fx, fy = ox - ix, oy - iy
            w = src[lo:hi, iy + qb0:iy + qb1 + (1 if fy else 0), ix:ix + wq + (1 if fx else 0)]
            if fx:
                w = w[:, :, :-1] * (1 - fx) + w[:, :, 1:] * fx
            if fy:
                w = w[:, :-1] * (1 - fy) + w[:, 1:] * fy
            w = w.reshape(hi - lo, BH8, 2, BW8, 2).mean((2, 4)) * (1 - al) + lg * al
            exp[oj[jl]] = w[kk[jl] - lo]
            for j in jl[sj[jl] == pf]:
                exp[pf:pf + pn + 1] = w[kk[j] - lo]
            d = np.abs(w[cand[jl] - lo] - G_[oj[jl]][:, None]).mean((2, 3))
            best = d.argmin(1)
            r_ = np.arange(len(jl))
            dk, db = d[r_, pos[jl]], d[r_, best]
            for q, j in enumerate(jl):
                if sj[j] == pf:
                    continue
                if db[q] > junk:
                    flags.append((int(oj[j]), "мусор", round(float(db[q]), 1)))
                elif best[q] != pos[j] and dk[q] - db[q] > margin:
                    flags.append((int(oj[j]), int(cand[j, best[q]] - kk[j]), round(float(dk[q] - db[q]), 2)))
        f += n
    return flags, exp


def decode_checks(path: Path, keep: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ОДНА распаковка готового (видеокарта, полный кадр) → площадью: полоса BAND в 1/8 (сверка — тем же способом, что
    эталон), RGB 54×96 (пустые/повторы), 17×16 (отпечатки). Билинейное уменьшение распаковщика давало ролику ~9 уровней
    расхождения с эталоном на мелкой разметке дороги → ложные «сдвиги кадров» (погоня)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    y0, y1 = BAND
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path), "-filter_complex",
                        f"[0:v]scale={W // 4}:{H // 4}:flags=area,split=3[a][b][c];"
                        f"[a]crop={W // 4}:{(y1 - y0) // 4}:0:{y0 // 4},scale={BW8}:{BH8}:flags=area,format=gray[g];"
                        f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                        "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                        "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True, timeout=300)
    return (np.fromfile(g, np.uint8).reshape(-1, BH8, BW8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def work(key: str, sid: str, seed: int, keep: str) -> dict:
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        pp = plan(random.Random(seed), sid)
        render(pp, tmp, keep)
        G_, R_, H_ = V.decode_checks(tmp, keep)          # распаковщик сам уменьшает до 1/4 (совпадает с процессором ±0,3)
        fr, exp = frame_check(pp, G_, keep)
        bad = V.real_bad(G.bad_frames_arr(R_), R_, exp, pp) if len(R_) == pp["nf"] else ["кадров"]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]}", tmp=str(tmp), t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(V.hash01(H_), axis=1), t=time.time() - t0,
                    plan={k: v for k, v in pp.items() if k != "words"})
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-400:]}", tmp=str(tmp),
                    t=time.time() - t0)


def _compat(pp: dict) -> dict:
    """Планы первого запуска (до 20:00 23.11): без источника куска и высоты окна — t1 = дом героя, t13 = погоня, окно 440."""
    if "wy" not in pp:
        pp["wy"] = WY
    for p in pp["pcs"]:
        p.setdefault("src", "home" if pp.get("tid") == "t1" else "police")
    return pp


# ---------------- прогноз отпечатков (до сборки) ----------------
LOWRES = ROOT / "downloads" / "1816" / "lowres"          # записи: серые 1/8 заготовки (prep_lowres)
_LR: dict = {}
_LAY4: dict = {}


def lowres(src: str) -> np.ndarray:
    if src not in _LR:
        _LR[src] = np.load(LOWRES / f"{src}.npy", mmap_mode="r")
    return _LR[src]


def _lay4(key: str, make) -> tuple[np.ndarray, np.ndarray]:
    """Слой полного кадра → 1/4 (270×480): (альфа, яркость)."""
    if key not in _LAY4:
        im = make()
        a = np.asarray(im.resize((W // 4, H // 4), Image.Resampling.BOX), np.float32)
        _LAY4[key] = (a[..., 3] / 255, a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114)
    return _LAY4[key]


def predict_hash(pp: dict, step: int = 1) -> np.ndarray:
    """(кадры, 512) 0/1 — прогноз отпечатков ролика по плану (как V.hash01 у готового): кадр в 1/4 = чёрный холст +
    окно из записи (кроп, наезд, «удар») + тайтл + субтитр + EBRABO на стоп-кадре → 17×16 площадью."""
    import cv2
    pp = _compat(pp)
    wy4 = pp["wy"] // 4
    ta, tl = _lay4(f"t|{pp['title']}|{pp['title_px']}|{pp['title_dy']}|{pp['wy']}",
                   lambda: title_img(pp["title"], pp["title_px"], pp["title_dy"], pp["wy"])[0])
    pa_, pl_ = _lay4(f"p|{pp['wy']}", lambda: promo_img(pp["wy"]))
    subs = [(a, b, _lay4(f"s|{txt}|{pp['sub_px']}|{pp['sub_off']}|{pp['wy']}",
                         lambda txt=txt: sub_img(txt, pp["sub_px"], pp["sub_off"], pp["wy"]))) for a, b, txt in pp["subs"]]
    pf, pn = pp["promo_f"], pp["promo_n"]
    out = np.zeros((pp["nf"], 16, 17), np.float32)
    canvas = np.zeros((H // 4, W // 4), np.float32)
    q = WS // 4
    f = 0
    last = None
    for p in pp["pcs"]:
        px = pxi()[p["src"]]
        lr = lowres(p["src"])
        sx, sy = lr.shape[2] / px["w"], lr.shape[1] / SH
        x, y, cw, _ = dec_window(pp, p)
        offs = offsets(p)
        k0 = round((p["t"] - px["t0"]) * FPS)
        for j in range(p["n"]):
            fr = lr[min(len(lr) - 1, k0 + j)]
            ox, oy = offs[j]
            s_ = cw / WE                                       # пиксель WE → пиксель заготовки
            x0, y0, size = x + ox * s_, y + oy * s_, WS * s_
            M = np.float32([[size * sx / q, 0, x0 * sx], [0, size * sy / q, y0 * sy]])
            win = cv2.warpAffine(np.asarray(fr, np.float32), M, (q, q), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
            sj = f + j
            oj = sj + (pn if sj > pf else 0)
            frames = [oj] if sj != pf else list(range(pf, pf + pn + 1))
            frames = [o for o in frames if o % step == 0]
            if not frames:
                continue
            for o in frames:
                t = o / FPS
                canvas[:] = 0
                canvas[wy4:wy4 + q] = win
                c = canvas * (1 - ta) + tl * ta
                if pf < o <= pf + pn:
                    c = c * (1 - pa_) + pl_ * pa_
                else:
                    for a, b, (sa, sl) in subs:
                        if a <= t < b:
                            c = c * (1 - sa) + sl * sa
                            break
                out[o] = cv2.resize(c, (17, 16), interpolation=cv2.INTER_AREA)
        f += p["n"]
    return V.hash01(np.round(out[::step]))


# ---------------- план с учётом занятости (до сборки) ----------------
def usage_keys(pp: dict) -> list:
    """Ячейки «место записи × кадрирование», которые занимает ролик: (источник, секунда записи, зум 0.08, x 0.03, y-окно)."""
    out = []
    pp = _compat(pp)
    zb = round(pp["zoom"] / 0.08)
    for p in pp["pcs"]:
        xb = round((p["hx"] + pp["jx"]) / 0.03)
        for k in range(0, p["n"], 15):
            out.append((p["src"], int(p["t"] + k / FPS), zb + (1 if p["punch"] else 0), xb, pp["wy"]))
    return out


def pick_plan(rng: random.Random, sid: str, usage: dict, tries: int = 16) -> tuple[int, dict]:
    """Из нескольких планов — тот, чьи места записи/кадрирования заняты меньше всего (меньше «похож» после сборки)."""
    best = None
    for _ in range(tries):
        seed = rng.randrange(10 ** 12)
        pp = plan(random.Random(seed), sid)
        sc = sum(usage.get(k, 0) for k in usage_keys(pp))
        if best is None or sc < best[0]:
            best = (sc, seed, pp)
        if sc == 0:
            break
    return best[1], best[2]


class Bank(V.Bank):
    """Как V.Bank, но счёт пар без nonzero: совпавшие кадры кандидата суммируются по роликам банка (index_add) кусками
    по 16k строк — память постоянная (на ноутбуке nonzero похожих кадров просил 250–300 МБ XPU и падал)."""
    CH = 16384

    def pair_hits(self, h01: np.ndarray, thr: int = 40, rev: bool = True) -> tuple[int, str]:
        torch = self.torch
        n = len(h01)
        if not self.n:
            return 0, ""
        q = torch.from_numpy(np.concatenate([h01[:, :256], h01[:, 256:]]).astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        hit = torch.zeros((self.nv, n), device=self.dev, dtype=torch.float32)
        rv = torch.zeros(self.nv, device=self.dev)
        with torch.no_grad():
            for i in range(0, self.n, self.CH):
                b = self.buf[i:min(i + self.CH, self.n)]
                m = (256 - q @ b.T) / 2 <= thr
                ma = (m[:n] | m[n:])
                del m
                v = self.vid[i:i + len(b)]
                hit.index_add_(0, v, ma.T.float())
                if rev:
                    rv.index_add_(0, v, ma.any(0).float())
                del ma
        score = (hit > 0).sum(1).float() + rv
        worst = int(score.max().item())
        return worst, self.names[int(score.argmax().item())]


# ---------------- партия ----------------
OLD_DIRS = [ROOT / "output" / "_work" / "vibecity" / "acc", ROOT / "output" / "_work" / "1693" / "acc_2",
            ROOT / "output" / "_work" / "1693" / "v2" / "acc"]


def batch(slots: list, jobs: int, run: str, test: bool = False) -> int:
    import torch
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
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
    prog("1816 Vibe City: подготовка — банк прошлых и принятых", 0, len(slots))
    old = Bank(60000)                                      # растёт сам (×1.25); ноутбук: XPU общий с другими
    old_loaded: set[str] = set()

    def sync_old() -> None:
        for d in OLD_DIRS:
            if not d.exists():
                continue
            for f in d.glob("*.npy"):
                key = f"{d}|{f.name}"
                if key in old_loaded:
                    continue
                try:
                    old.add(np.unpackbits(np.load(f), axis=1)[:, :256], f"{d.parent.name}/{f.name[:-4]}")
                    old_loaded.add(key)
                except (OSError, ValueError):
                    pass
    sync_old()
    bank = Bank(60000)
    loaded: set[str] = set()
    # прогноз отпечатков (до сборки): банк прогнозов принятых (прогноз против прогноза — систематическая ошибка
    # прогноза сокращается), кандидаты-планы выбираются по худшей паре прогноза → меньше «похож» после сборки
    PRED = WORK / "pred" / run
    PRED.mkdir(parents=True, exist_ok=True)
    pbank = Bank(60000)
    ploaded: set[str] = set()

    def sync_pred() -> None:
        for pj in (WORK / "plans" / run).glob("*.json"):
            nm = pj.stem
            if nm in ploaded:
                continue
            f_ = PRED / f"{nm}.npy"
            try:
                if not f_.exists():
                    ph_ = predict_hash(json.loads(pj.read_text(encoding="utf-8")), 3)
                    NODE.save_atomic(f_, lambda t_, a_=np.packbits(ph_, axis=1): V._save_npy(t_, a_))
                a3 = np.unpackbits(np.load(f_), axis=1)
                pbank.add((a3 if len(a3) < 400 else a3[::3])[:, :256], nm)      # старые файлы — полный прогноз
                ploaded.add(nm)
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                pass
    sync_pred()
    pinfl: dict = {}

    def sync() -> None:
        for f in acc.glob("*.npy"):
            if f.name not in loaded:
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
                    loaded.add(f.name)
                except (OSError, ValueError):
                    pass
    sync()
    log_path = WORK / f"batch_{run}_{NODE.HOST}.log"

    def say(s: str) -> None:
        print(s, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + s + "\n")
        except OSError:
            pass
    say(f"машина {NODE.HOST}: прошлых роликов {old.nv}, принятых {bank.nv} ({time.time() - t0:.0f} с), ACC_MAX {ACC_MAX}")
    todo = [s for s in slots if not (Path(s[2]).exists() and (acc / f"{Path(s[2]).name}.npy").exists())]
    total, done0 = len(slots), len(slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, old=0, err=0)
    att: dict = {}
    rng = random.Random(int(time.time() * 1000) ^ os.getpid())
    queue = list(todo)
    live = {}
    usage: dict = {}                                         # занятость ячеек (принятые + в работе)
    for pj in (WORK / "plans" / run).glob("*.json"):
        try:
            for k_ in usage_keys(json.loads(pj.read_text(encoding="utf-8"))):
                usage[tuple(k_)] = usage.get(tuple(k_), 0) + 1
        except (OSError, ValueError, KeyError, TypeError):
            pass
    inflight: dict = {}
    hist: dict = {}                                          # sid → последние исходы (1 — принят, 0 — похож)
    dead: set = set()
    t_build = time.time()
    last_ec = last_old = time.time()
    ctx = __import__("multiprocessing").get_context("spawn")
    with ProcessPoolExecutor(jobs, mp_context=ctx) as ex:
        while queue or live:
            while queue and len(live) < jobs:
                key, sid, dest = queue.pop(0)
                if sid in dead and not test:
                    claims.drop(key) if key in claims.held else None
                    continue
                if not test and key not in claims.held:
                    if Path(dest).exists() and (acc / f"{Path(dest).name}.npy").exists():
                        continue
                    if not claims.take(key):
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                best_ = None
                for _c in range(5):
                    seed_c, pp_c = pick_plan(rng, sid, usage, tries=6)
                    ph_c = predict_hash(pp_c, 3)
                    w_, _ = pbank.pair_hits(ph_c)
                    for ph_i in pinfl.values():              # и с теми, что сейчас собираются
                        m_ = ((ph_c[:, None, :256] != ph_i[None, :, :256]).sum(2) <= 40) |                              ((ph_c[:, None, 256:] != ph_i[None, :, :256]).sum(2) <= 40)
                        w_ = max(w_, int(m_.any(1).sum() + m_.any(0).sum()))
                    if best_ is None or w_ < best_[0]:
                        best_ = (w_, seed_c, pp_c, ph_c)
                    if w_ <= 0:
                        break
                _, seed, pp_, ph_sel = best_
                uk = usage_keys(pp_)
                for k_ in uk:
                    usage[k_] = usage.get(k_, 0) + 1
                fut = ex.submit(work, key, sid, seed, str(cand / f"{key}_{k}"))
                inflight[fut] = uk
                pinfl[fut] = ph_sel
                live[fut] = (key, sid, dest)
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                key, sid, dest = live.pop(fu)
                dest = Path(dest)
                uk = inflight.pop(fu, [])
                pinfl.pop(fu, None)
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 16
                if not r["ok"]:
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} ({sid}, попытка {att[key]}): {r['why'][:400]}")
                    for k_ in uk:
                        usage[k_] = max(0, usage.get(k_, 0) - 1)
                    shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True) if r.get("tmp") else None
                    if retry:
                        queue.insert(0, (key, sid, str(dest)))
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
                        hh = hist.setdefault(sid, [])
                        hh.append(0)
                        if len(hh) >= 40 and sum(hh[-40:]) < 6 and sid not in dead:
                            dead.add(sid)
                            say(f"  ЁМКОСТЬ {sid}: из последних 40 принято {sum(hh[-40:])} — набор остановлен")
                        say(f"  похож {key} ({sid}, попытка {att[key]}): с новыми {nn} ({nm}), с прошлыми {no} ({om})")
                        for k_ in uk:                         # «похожее» место — дороже: больше туда не целиться
                            usage[k_] = usage.get(k_, 0) + 1
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, (key, sid, str(dest)))
                        else:
                            claims.drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)
                    NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: V._save_npy(t_, r["h"]))
                    loaded.add(f"{dest.name}.npy")
                    bank.add(h[:, :256], dest.name)
                hist.setdefault(sid, []).append(1)
                try:
                    ph_a = predict_hash(r["plan"], 3)
                    NODE.save_atomic(PRED / f"{dest.stem}.npy", lambda t_, a_=np.packbits(ph_a, axis=1): V._save_npy(t_, a_))
                    pbank.add(ph_a[:, :256], dest.stem)
                    ploaded.add(dest.stem)
                except Exception:  # noqa: BLE001
                    pass
                (WORK / "plans" / run / f"{dest.stem}.json").write_text(
                    json.dumps(dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1)), ensure_ascii=False), encoding="utf-8")
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims.done(key)
                done += 1
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} (попытка {att[key]}, с новыми {nn}, с прошлыми {no}, "
                    f"{r['plan']['total']:.1f} с, сборка {r['t']:.0f} с) {el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"1816 Vibe City ×3: сборка + проверка каждого кадра {st}", done, total)
            if time.time() - last_ec > 10:
                torch.cuda.empty_cache() if torch.cuda.is_available() else None
                last_ec = time.time()
            if time.time() - last_old > 180:                 # 1693 v2 партия идёт той же ночью — её принятые тоже
                sync_old()
                sync_pred()                                  # принятые соседней машиной
                last_old = time.time()
            if not queue and not live and not test:
                left = [s for s in slots if not claims.is_done(s[0]) and att.get(s[0], 0) < 16 and s[1] not in dead]
                if left and not all(claims.busy_elsewhere(s[0]) for s in left):
                    queue = [s for s in left if not claims.busy_elsewhere(s[0])]
                elif left:
                    prog(f"жду соседа: {len(left)} роликов собирает другая машина", done, total)
                    time.sleep(15)
                    queue = [s for s in left if not claims.busy_elsewhere(s[0]) and not claims.is_done(s[0])]
    n_all = sum(claims.is_done(s[0]) for s in slots) if not test else done
    say(f"ИТОГ 1816 ({NODE.HOST}): эта машина {done - done0}, всего {n_all} из {total}; {st}; {(time.time() - t0) / 60:.1f} мин")
    prog.close()
    return n_all


def out_dir(sid: str, tag: str, n: int) -> Path:
    return ROOT / "output" / f"{ID}_vibecity_{sid}_EBRABO_{tag.upper()}_{n}"


def slots_of(n: int) -> list:
    out = []
    for i in range(n):
        for sid in SETS:
            for tag in ("tt", "yt"):
                out.append((f"{sid}_{tag}_{i + 1:03d}", sid, str(out_dir(sid, tag, n) / f"vibecity_{sid}_{tag}_{i + 1:03d}_{ID}.mp4")))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--run", default="1")
    a = ap.parse_args()
    if a.prep:
        prep()
        return 0
    if a.test:
        out = WORK / "test"
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / "acc_test", ignore_errors=True)
        sids = list(SETS)
        slots = [(f"test_{k + 1:02d}", sids[k % 3], str(out / f"vibecity_test_{k + 1:02d}_{sids[k % 3]}_{ID}.mp4"))
                 for k in range(a.test)]
        batch(slots, a.jobs, "test", test=True)
        V.qa_sheet(sorted(out.glob("*.mp4")), WORK / "test_qa.jpg")
        return 0
    slots = slots_of(a.n)
    n = batch(slots, a.jobs, a.run)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
