#!/usr/bin/env python3
"""
1691 Kolibri (Idle Bank Tycoon) — «what the ad promised vs what i got 😭», 500 TT + 500 YT, схожесть 0–1 % (ночь 22→23.11).

Реф (YT EvPrpBR_mGE, 10.77 с) = наш Kolibri 2 YT (build_kolibri2.py): часть 1 — трейлерная нарезка в полосе на чёрном
до удара трека рефа (4.77 с), часть 2 — игра ×1.25 (мир → второй мир → финал: новый банк) 6.0 с, «…and i still can't put
it down» в конце. ТЗ: «уникалим, но вторую часть короче на 1 с; не замудрить уником, много нулей; не используем кадры из
фильмов с лицами актёров» →
  • часть 1 = 114 кадров (4.755 с, склейка на ударе трека рефа 4.85 с) — стоковые клипы без людей (деньги, монеты,
    золото, взрывы, снос, салют, суперкары, город; downloads/night_1122/1691_stock) + кадры фильмов без людей (роботы,
    машины, лучи, обломки, здания; окна из shots.json). КАЖДЫЙ кадр каждого окна проверен детекторами лиц (mediapipe
    BlazeFace весь кадр + плитки 2×2 и 3×3, OpenCV Haar анфас + профиль): кадр с находкой ±3 — не берётся.
  • часть 2 = 120 кадров (5.0 с, на 1 с короче рефа) ×1.2 ТОЧНЫМ прореживанием (каждый 3-й кадр 59.94 к/с; карта
    нового банка — каждый 8-й, ×3.2 как в рефе): мир → мир другого банка → финал (новый банк / 220.15M / 657.43ad).
  • выход 24000/1001 к/с, 234 кадра: одна общая пара кадров = 0.85 % → приёмка 0 общих кадров (40 бит) с новыми и
    прошлыми Kolibri/Calibri + 1628 + 1633.
Уникальность — сочетанием, без «замудрённых» эффектов: свой набор планов, своё кадрирование (зум 1.0–1.35) и медленный
сдвиг внутри плана, свои куски игры, еле заметное поле света. Тексты — плашки рефа дословно, по центру x=540.
Звук: TT — трек рефа до удара + звук игры; YT — удар из трейлера Pixabay без Content ID ровно на склейке + звук игры.
Рецепт быстрой партии (1633/moveon v2): прогноз отпечатков на видеокарте → cuvid -crop -resize → кадры в памяти →
overlay в памяти → NVENC; одна распаковка готового на все проверки. Две машины: заявки Claims + банк acc/*.npy.

  python build_1691_kolibri.py --prep
  python build_1691_kolibri.py --probe 1000
  python build_1691_kolibri.py --test 6
  python build_1691_kolibri.py --tt 500 --yt 500 --jobs 6
  python farm_jobs.py run --hosts ttshop --copies 3 build_1691_kolibri.py --tt 500 --yt 500 --jobs 1
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

W, H = 1080, 1920
FR, TB = "24000/1001", "1001/24000"
FPS = 24000 / 1001
ID = "1691"
WORK = ROOT / "output" / "_work" / "k1691"
MOV, FAST, PREP, ACC = WORK / "mov", WORK / "fast", WORK / "prep", WORK / "acc"
OLD_FILES = [ROOT / "output" / "_work" / "1628" / "old30.npz", ROOT / "output" / "_work" / "1628" / "new30.npz",
             WORK / "from1633" / "hash_all.npz"]
JOBS_DIR = NODE.local_dir(WORK / "jobs")
N_MOV, N_GAME = 114, 120                                   # 4.755 с до удара трека рефа (4.85) + 5.005 с игры
NF = N_MOV + N_GAME
N_END = 40                                                 # «…and i still can't put it down» — последние 1.67 с
Q8 = 8
THR, THR_PRED = int(os.environ.get("K_THR", "40")), int(os.environ.get("K_THR_PRED", "44"))
ACC_MAX, OLD_MAX = int(os.environ.get("K_ACC_MAX", "0")), int(os.environ.get("K_OLD_MAX", "0"))
SRC = ROOT / "downloads" / "night_1122" / "1691_src" / "ibt"
AUD = ROOT / "downloads" / "night_1122" / "1691_src" / "audio"     # звук игры (дорожки исходников, -c:a copy)
STOCK = ROOT / "downloads" / "night_1122" / "1691_stock"
FILMS = ROOT / "downloads" / "calibri2" / "movies"
NEW, B03, B06, B11 = "IBT_new-account.mp4.mp4", "IBT_bank-03.mp4", "IBT_bank-06.mp4", "IBT_bank-11.mp4"
GAME = {"B03": (B03, 32.0, 3), "B06": (B06, 25.0, 3), "B11": (B11, 25.0, 3), "NW": (NEW, 185.0, 3),   # (файл, t кадра 0, шаг)
        "FN3": (NEW, 843.0, 3), "FN8": (NEW, 848.0, 8), "FM3": (B03, 601.8, 3), "FA3": (B11, 560.0, 3)}
WORLD = ("NW", "B03", "B06", "B11")                        # порядок банков (сумма растёт)
RANGES_K2 = {NEW: (185, 820), B03: (32, 595), B06: (18, 860), B11: (12, 690)}
REF_SOUND = ROOT / "downloads" / "calibri2" / "ref" / "ref_sound.mp3"
REF_T0 = 0.09
MUS = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
HITS = [("trailer_576568.mp3", 56.17), ("trailer_576568.mp3", 93.53), ("trailer_627555.mp3", 23.48),
        ("trailer_524357.mp3", 30.91)]                     # удары после паузы (1633 v2, Pixabay без Content ID)
TAIL = 0.6
HOOK = "what the ad promised\nvs what i got 😭"            # реф дословно (😭 — как на плашке рефа)
ENDING = "…and i still can't put it down"
HOOK_PX, END_PX = 58, 52
FINALS = ("new",)          # как в рефе — новый банк; 220.15M / 657.43ad есть в сотнях прошлых Kolibri: прогноз с ними
                           # не сходится (тест 22.11: 517 столкновений на 50 планов), поэтому только диалог + карта
STEP_S = lambda key: GAME[key][2] * 1001 / 60000            # noqa: E731  секунд исходника на кадр заготовки

# ======================= окна части 1: сток без людей + фильмы без людей =======================
# (ключ, файл, t0, t1, категория, ударный — можно последним планом)
# категории: money (деньги/монеты/золото), lux (машины/город/салют), boom (взрывы/снос/роботы/лучи/обломки)
STOCK_WIN = [
    ("st_lambo", "cars_pexels_7727416.mp4", 0.0, 9.0, "lux", False),
    ("st_car3d", "cars_pixabay_135728.mp4", 0.0, 9.0, "lux", False),
    ("st_hyper", "cars_pixabay_327855.mp4", 0.0, 9.0, "lux", False),
    ("st_citydn", "city_pexels_12965380.mp4", 0.0, 7.9, "lux", False),
    ("st_dallas", "city_pexels_18505647.mp4", 0.0, 9.0, "lux", False),
    ("st_chicago", "city_pexels_36244314.mp4", 0.0, 9.0, "lux", False),
    ("st_implode", "demolition_pexels_855464.mp4", 0.0, 12.4, "boom", True),
    ("st_tower", "demolition_pixabay_223593.mp4", 0.0, 12.0, "boom", True),
    ("st_fire1", "explosion_pexels_17807763.mp4", 0.0, 6.3, "boom", True),
    ("st_fire2", "explosion_pixabay_16646.mp4", 0.0, 7.4, "boom", True),
    ("st_fire3", "explosion_pixabay_205533.mp4", 0.0, 5.85, "boom", True),
    ("st_fw_dubai", "fireworks_pexels_31882346.mp4", 0.0, 10.0, "lux", False),
    ("st_fw_nyc", "fireworks_pexels_38426761.mp4", 0.0, 10.0, "lux", False),     # тёмный — не последним
    ("st_fw_burj", "fireworks_pixabay_46950.mp4", 0.0, 10.0, "lux", True),
    ("st_pounds", "money_pexels_8209044.mp4", 0.0, 10.0, "money", False),
    ("st_bills", "money_pexels_856668.mp4", 0.0, 10.0, "money", False),
    ("st_bluebills", "money_pixabay_180016.mp4", 0.0, 11.0, "money", True),
    ("st_rain3d", "money_pixabay_208082.mp4", 0.0, 10.0, "money", True),
    ("st_gold1", "vault_pixabay_164394.mp4", 0.0, 9.0, "money", False),
    ("st_gold2", "vault_pixabay_277099.mp4", 0.0, 8.2, "money", False),
    ("st_gold3", "vault_pixabay_69279.mp4", 0.0, 9.0, "money", False),
]
# фильмы: планы shots.json без находок детектора (4 к/с), отобраны глазами (output/_work/k1691/calib/free_shots.jpg)
FILM_WIN = [
    ("f_debris1", "BhF7G3EDtzs", 165.2, 166.2, "boom", True), ("f_debris2", "BhF7G3EDtzs", 183.3, 185.4, "boom", True),
    ("f_debris3", "BhF7G3EDtzs", 186.1, 187.7, "boom", False), ("f_debris4", "BhF7G3EDtzs", 193.4, 197.9, "boom", True),
    ("f_cars1", "ET9SHYzMz_4", 0.8, 2.1, "lux", False), ("f_cars2", "ET9SHYzMz_4", 9.1, 11.4, "lux", False),
    ("f_robot1", "ET9SHYzMz_4", 36.1, 36.7, "boom", False), ("f_cars3", "ET9SHYzMz_4", 41.0, 42.5, "lux", False),
    ("f_cars4", "ET9SHYzMz_4", 42.9, 43.5, "lux", False), ("f_cars5", "ET9SHYzMz_4", 51.5, 56.2, "lux", False),
    ("f_robot2", "ET9SHYzMz_4", 71.9, 76.5, "boom", True), ("f_cars6", "ET9SHYzMz_4", 96.4, 97.3, "lux", False),
    ("f_truck", "ET9SHYzMz_4", 137.6, 138.3, "lux", False), ("f_robot3", "ET9SHYzMz_4", 170.8, 172.8, "boom", True),
    ("f_robot4", "ET9SHYzMz_4", 184.6, 185.7, "boom", True), ("f_robot5", "ET9SHYzMz_4", 187.2, 188.1, "boom", True),
    ("f_robot6", "ET9SHYzMz_4", 193.9, 194.6, "boom", True), ("f_robot7", "ET9SHYzMz_4", 204.7, 206.6, "boom", True),
    ("f_beam1", "cgLbRQK_Rg4", 140.8, 141.6, "boom", True), ("f_beam2", "cgLbRQK_Rg4", 163.7, 165.2, "boom", True),
    ("f_beam3", "cgLbRQK_Rg4", 165.2, 166.7, "boom", True), ("f_beam4", "cgLbRQK_Rg4", 196.7, 198.4, "boom", True),
    ("f_ships", "ooOSFvBa55w", 195.8, 196.7, "boom", False),
    ("f_fold1", "pjl3XN_HIdA", 109.2, 111.2, "boom", True), ("f_fold2", "pjl3XN_HIdA", 117.0, 119.5, "boom", False),
    ("f_fold3", "pjl3XN_HIdA", 133.9, 136.4, "boom", False), ("f_fold4", "pjl3XN_HIdA", 149.1, 151.9, "boom", False),
    ("f_fold5", "pjl3XN_HIdA", 176.1, 177.6, "boom", True), ("f_fold6", "pjl3XN_HIdA", 181.3, 183.0, "boom", True),
    ("f_dock1", "v2H1s9gj5DA", 200.1, 202.8, "boom", True), ("f_dock2", "v2H1s9gj5DA", 282.9, 284.3, "boom", False),
    ("f_dock3", "v2H1s9gj5DA", 299.6, 301.1, "boom", False),
]
DEC4 = {"pjl3XN_HIdA"}
USE_FR = {"st_implode": (150, 262), "st_tower": (15, 200)}  # снос: только сам момент обрушения (кадры заготовки, по листам)                                      # Доктор Стрэндж: повтор каждого 4-го кадра (1633)
MIN_RUN = 14                                                # кусок плана — от 14 кадров (0.58 с)

_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


def probe_v(p: Path) -> tuple[int, int, float, str]:
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,r_frame_rate,codec_name", "-of", "json", str(p)],
                                  capture_output=True, text=True).stdout)["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(a) / float(b), s["codec_name"]


def probe_size(p: Path) -> tuple[int, int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,nb_read_packets", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip().split(",")
    return int(out[0]), int(out[1]), int(out[2])


# ======================= подготовка (один раз) =======================
def _gray(path: Path, w: int, h: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *G.gpu_input(path, resize=(w, h)), "-vf", "format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


ENC_SEM = threading.BoundedSemaphore(2)                     # COMMON_RULES 14: ≤ 2 одновременных работ видеокарты
FF_SEM = threading.BoundedSemaphore(int(os.environ.get("K_FF_SEM", "2")))   # ≤ 2 ffmpeg с распаковкой на видеокарте


def make_proxy(key: str, src: Path, t0: float, t1: float, film: bool) -> Path:
    """Окно → заготовка 23.976 к/с CFR, каждый кадр исходника ровно один раз (24/25/30 к/с — чуть медленнее, 50/60 —
    каждый 2-й; у Стрэнджа — decimate повторов); длинная сторона ≤ 1920. Распаковка процессором (VP9/AV1 фильмов),
    кодирование NVENC."""
    dest = MOV / f"{key}.mp4"
    if dest.exists():
        return dest
    sw, sh, fps, _c = probe_v(src)
    sel = "select='not(mod(n\\,2))'," if fps > 45 else ""
    dec = "decimate=cycle=4," if film and src.stem in DEC4 else ""
    sc = min(1.0, 1920 / max(sw, sh))
    w2, h2 = G._even(sw * sc), G._even(sh * sc)
    tmp = MOV / f"{key}.tmp.mp4"
    with ENC_SEM:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}",
                        "-i", str(src), "-an", "-vf", f"{dec}{sel}scale={w2}:{h2}:flags=lanczos,setpts=N/(24000/1001)/TB",
                        "-r", "24000/1001", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "12",
                        "-bf", "0", "-pix_fmt", "yuv420p", "-map_metadata", "-1", str(tmp)], check=True)
    tmp.replace(dest)
    return dest


_DET = threading.local()


def detectors():
    if not hasattr(_DET, "d"):
        import zipfile

        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        mdl = WORK / "face_detector.tflite"
        if not mdl.exists():
            mdl.write_bytes(zipfile.ZipFile(ROOT / "models" / "face_landmarker.task").read("face_detector.tflite"))
        cv2.setNumThreads(1)
        fd = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=str(mdl)), min_detection_confidence=0.45))
        hc = cv2.data.haarcascades
        _DET.d = (mp, cv2, fd, cv2.CascadeClassifier(hc + "haarcascade_frontalface_alt2.xml"),
                  cv2.CascadeClassifier(hc + "haarcascade_profileface.xml"))
    return _DET.d


def faces_in(rgb: np.ndarray, profile: bool) -> list:
    """Детекторы, что установлены: BlazeFace (весь кадр + 2×2 + 3×3 плитки с перекрытием) + Haar анфас (+ профиль
    для фильмов). → [макс. оценка BlazeFace, находок Haar анфас, находок Haar профиль]."""
    mp, cv2, fd, fr, pr = detectors()
    h, w = rgb.shape[:2]
    tl = [(0, 0, w, h)]
    for n in (2, 3):
        tw, th = int(w / n * 1.3), int(h / n * 1.3)
        tl += [(int(round((w - tw) * i / (n - 1))), int(round((h - th) * j / (n - 1))), tw, th)
               for i in range(n) for j in range(n)]
    bz = 0.0
    for x, y, tw, th in tl:
        r = fd.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb[y:y + th, x:x + tw])))
        bz = max([bz] + [d.categories[0].score for d in r.detections])
    if not profile and bz < 0.45:                        # сток: Haar нужен только в паре с BlazeFace (см. is_face)
        return [round(float(bz), 3), 0, 0]
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)              # Haar на 640 px (минимум 11–12 px = 16–18 px на 960)
    g = cv2.equalizeHist(cv2.resize(g, (640, int(round(640 * h / w))), interpolation=cv2.INTER_AREA)) if w > h else         cv2.equalizeHist(cv2.resize(g, (360, int(round(360 * h / w))), interpolation=cv2.INTER_AREA))
    hf = len(fr.detectMultiScale(g, 1.1, 5, minSize=(11, 11)))
    hp = sum(len(pr.detectMultiScale(gg, 1.1, 6, minSize=(12, 12))) for gg in (g, g[:, ::-1].copy())) if profile else 0
    return [round(float(bz), 3), int(hf), int(hp)]


# порог «лицо»: фильмы (актёры) — строго, любая находка любого детектора; сток (людей нет по отбору, каждый клип
# отсмотрен) — откалиброванный по листам output/_work/k1691/calib: BlazeFace ≥ 0.75 — почти всегда настоящее лицо,
# ниже и Haar — на стоке это монеты/фары/салют (st_coins3: «лицо» на 270 из 270 кадров вращающихся монет)
def is_face(sc: list, film: bool) -> bool:
    bz, hf, hp = sc
    return (bz >= 0.45 or hf > 0 or hp > 0) if film else bz >= 0.75


def face_scan(key: str, film: bool) -> list:
    """КАЖДЫЙ кадр заготовки окна → детекторы. → оценки по кадрам."""
    nfr = probe_size(MOV / f"{key}.mp4")[2]
    dest = PREP / f"faces2_{key}_{nfr}.json"
    if dest.exists():
        return json.loads(dest.read_text(encoding="utf-8"))
    old = PREP / f"faces2_{key}.json"                      # первый прогон (до дедупликации): годится, если кадров столько же
    if old.exists() and len(json.loads(old.read_text(encoding="utf-8"))) == nfr:
        dest.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
        return json.loads(dest.read_text(encoding="utf-8"))
    p = MOV / f"{key}.mp4"
    sw, sh, _n = probe_size(p)
    w2 = 960 if sw >= sh else 540
    h2 = G._even(w2 * sh / sw)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(p), "-vf", f"scale={w2}:{h2}", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    out, fsz = [], w2 * h2 * 3
    while True:
        buf = proc.stdout.read(fsz)
        if len(buf) < fsz:
            break
        out.append(faces_in(np.frombuffer(buf, np.uint8).reshape(h2, w2, 3), film))
    proc.wait()
    dest.write_text(json.dumps(out), encoding="utf-8")
    return out


def prep_mov() -> dict:
    """Заготовки окон части 1 + лица на каждом кадре + серые 1/4 (mmap) + рабочие куски (без лиц ±3, с движением)."""
    MOV.mkdir(parents=True, exist_ok=True)
    PREP.mkdir(parents=True, exist_ok=True)
    wins = [(k, STOCK / f, a, b, c, hit, False) for k, f, a, b, c, hit in STOCK_WIN] + \
           [(k, FILMS / f"{fid}.mp4", a, b, c, hit, True) for k, fid, a, b, c, hit in FILM_WIN]
    meta = {}
    t0 = time.time()

    def one(wn):
        key, src, a, b, cat, hit, film = wn
        p = make_proxy(key, src, a, b, film)
        sw, sh, n = probe_size(p)
        w4, h4 = G._even(sw / 4), G._even(sh / 4)
        dest = PREP / f"mov_{key}.npy"
        if not dest.exists():
            raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(p), "-vf", f"scale={w4}:{h4}:flags=area,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
            np.save(dest, np.frombuffer(raw, np.uint8).reshape(-1, h4, w4))
        g = np.load(dest).astype(np.int16)
        mark = MOV / f"{key}.dedup"
        if not film and not mark.exists():                 # сток: повторы кадров (24→25/30 при выкладке) — выкинуть,
            d0 = np.abs(np.diff(g, axis=0)).mean((1, 2))   # иначе каждый 5-й/25-й кадр «застывает»
            drop = [i + 1 for i in range(len(d0)) if d0[i] < 0.25]
            if drop:
                sel = "+".join(f"eq(n,{i})" for i in drop)
                (MOV / f"{key}.sel.txt").write_text(f"select='not({sel})',setpts=N/(24000/1001)/TB", encoding="utf-8")
                tmp = MOV / f"{key}.dd.mp4"
                with ENC_SEM:
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "4", "-i", str(p), "-filter_script:v",
                                    str(MOV / f"{key}.sel.txt"), "-r", "24000/1001", "-c:v", "h264_nvenc", "-preset", "p5",
                                    "-rc", "vbr", "-cq", "15", "-g", "12", "-bf", "0", "-pix_fmt", "yuv420p", "-an",
                                    "-map_metadata", "-1", str(tmp)], check=True)
                tmp.replace(p)
                raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(p), "-vf",
                                      f"scale={w4}:{h4}:flags=area,format=gray", "-f", "rawvideo", "-"],
                                     capture_output=True, check=True).stdout
                np.save(dest, np.frombuffer(raw, np.uint8).reshape(-1, h4, w4))
                g = np.load(dest).astype(np.int16)
            mark.write_text(json.dumps(drop), encoding="utf-8")
        sw, sh, n = probe_size(p)
        sc = face_scan(key, film)
        if len(sc) != len(g):
            raise RuntimeError(f"{key}: оценки лиц {len(sc)} ≠ кадров {len(g)}")
        hits = [k for k, v in enumerate(sc) if is_face(v, film)]
        bad = np.zeros(len(g), bool)
        for k in hits:
            bad[max(0, k - 3):k + 4] = True
        d = np.abs(np.diff(g, axis=0)).mean((1, 2))               # движение: застывшие куски (≥ 6 кадров) — не брать
        still = np.zeros(len(g), bool)
        low = np.r_[d < 0.12, False]                              # почти ноль разницы = стоп-кадр
        r0 = None
        for i, v in enumerate(low):
            if v and r0 is None:
                r0 = i
            if not v and r0 is not None:
                if i - r0 >= 6:
                    still[r0:i + 1] = True
                r0 = None
        bad[-1] = True                                            # хвост окна — без кадра-повтора
        if key in USE_FR:
            a_, b_ = USE_FR[key]
            bad[:a_] = True
            bad[b_:] = True
        lum = g.mean((1, 2))                                      # тёмные кадры (огонь гаснет в черноту) — не брать
        bad |= lum < max(14.0, 0.3 * float(np.percentile(lum, 90)))
        runs, s = [], None
        for i in range(len(g) + 1):
            ok = i < len(g) and not bad[i] and not still[i]
            if ok and s is None:
                s = i
            if not ok and s is not None:
                if i - s >= MIN_RUN:
                    runs.append([s, i])
                s = None
        return key, dict(n=int(len(g)), w=sw, h=sh, cat=cat, hit=hit, film=film, faces=len(hits),
                         still=int(still.sum()), runs=runs)

    with ThreadPoolExecutor(int(os.environ.get("K_PREP_JOBS", "12"))) as ex:
        for key, v in ex.map(one, wins):
            meta[key] = v
            print(f"  {key}: кадров {v['n']}, с лицом {v['faces']}, застывших {v['still']}, куски {v['runs']}", flush=True)
    print(f"окна части 1: {len(meta)}, годных кадров {sum(b - a for v in meta.values() for a, b in v['runs'])} "
          f"({time.time() - t0:.0f} с)", flush=True)
    return meta


def prep() -> None:
    PREP.mkdir(parents=True, exist_ok=True)
    mov = prep_mov()
    meta = {"mov": mov, "game": {}}
    while not all((FAST / f"{k}.mp4").exists() for k in GAME):     # заготовки игры (prep_fast.py) ещё пишутся
        time.sleep(10)

    def game_one(key):
        p = FAST / f"{key}.mp4"
        dest = PREP / f"{key}_g6.npy"
        if not dest.exists():
            np.save(dest, _gray(p, W // 6, H // 6))
        return key, int(np.load(dest, mmap_mode="r").shape[0])

    with ThreadPoolExecutor(2) as ex:
        for key, n in ex.map(game_one, list(GAME)):
            meta["game"][key] = n
    print("игра:", meta["game"], flush=True)
    pool = json.loads((ROOT / "downloads" / "calibri2" / "game_pool.json").read_text(encoding="utf-8"))
    world = {k: [] for k in WORLD}
    by_file = {GAME[k][0]: k for k in WORLD}
    for g in pool:
        k = by_file.get(g["file"])
        lo_, hi_ = RANGES_K2[g["file"]]
        if k is None or not (lo_ <= g["start"] and g["start"] + g["max_src"] <= hi_):
            continue
        t0_, st = GAME[k][1], STEP_S(k)
        a = math.ceil((g["start"] + 0.05 - t0_) / st)
        b = math.floor((g["start"] + g["max_src"] - 0.05 - t0_) / st)
        if a >= 0 and b <= meta["game"][k] and b - a >= 24:
            world[k].append([a, b])
    fa = np.load(PREP / "FA3_g6.npy").astype(np.int16)
    d = np.abs(np.diff(fa, axis=0)).mean((1, 2))
    cut = int(np.argmax(d[:14])) + 1                      # смена вида (мост → хранилище) около 560.35
    ix = lambda key, t: int(round((t - GAME[key][1]) / STEP_S(key)))  # noqa: E731
    pools = dict(world=world,
                 FN=dict(dialog=[ix("FN3", 843.7), ix("FN3", 846.95)], map_end=[ix("FN8", 853.45), ix("FN8", 853.95)],
                         map_lo=ix("FN8", 849.3)),
                 FM=dict(run=[ix("FM3", 602.2), ix("FM3", 604.0)]),
                 FA=dict(run=[cut + 1, min(meta["game"]["FA3"], ix("FA3", 562.2))]))
    print("финалы:", {k: v for k, v in pools.items() if k != "world"}, f"FA склейка на кадре {cut} (diff {d[cut - 1]:.0f})",
          flush=True)
    print("мир:", {k: (len(v), sum(b - a for a, b in v)) for k, v in world.items()}, flush=True)
    (PREP / "pools.json").write_text(json.dumps(dict(meta=meta, pools=pools)), encoding="utf-8")
    L = N_MOV / FPS
    ref = WORK / "ref_part.wav"
    if not ref.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{REF_T0:.3f}", "-i", str(REF_SOUND), "-t", f"{L + 0.4:.3f}",
                        "-af", f"atrim=0:{L:.5f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
                               f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,afade=t=out:st={L - 0.04:.4f}:d=0.04",
                        "-c:a", "pcm_s16le", str(ref)], check=True)
    for k, (tr, hit) in enumerate(HITS):                  # YT: удар трейлера ровно на склейке + хвост 0.6 с
        dest = WORK / f"yt_hit{k}.wav"
        if dest.exists():
            continue
        ln = L + TAIL
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{hit - 0.02 - L:.3f}", "-i", str(MUS / tr), "-t", f"{ln + 0.3:.3f}",
                        "-af", f"atrim=0:{ln:.4f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
                               f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,afade=t=in:d=0.1,"
                               f"afade=t=out:st={L + 0.08:.4f}:d={TAIL - 0.08:.3f}",
                        "-c:a", "pcm_s16le", str(dest)], check=True)
    sheet_finals()
    sheet_windows(mov)


def sheet_finals() -> None:
    from PIL import ImageDraw
    tiles = []
    for key in ("FN3", "FN8", "FM3", "FA3"):
        g = np.load(PREP / f"{key}_g6.npy", mmap_mode="r")
        for f in range(0, len(g), 2):
            tiles.append((Image.fromarray(np.asarray(g[f])).convert("RGB").resize((90, 160)), f"{key}:{f}"))
    cols = 24
    sheet = Image.new("RGB", (cols * 90, math.ceil(len(tiles) / cols) * 160), "black")
    dr = ImageDraw.Draw(sheet)
    for i, (im, lab) in enumerate(tiles):
        x, y = (i % cols) * 90, (i // cols) * 160
        sheet.paste(im, (x, y))
        dr.text((x + 2, y + 2), lab, fill=(255, 255, 0))
    sheet.save(WORK / "finals_sheet.jpg", quality=85)


def sheet_windows(mov: dict) -> None:
    """QA: каждое окно части 1 — кадры через 4 (годные куски — зелёная рамка, с лицом/застывшие — красная)."""
    from PIL import ImageDraw
    rows = []
    for key, v in mov.items():
        g = np.load(PREP / f"mov_{key}.npy", mmap_mode="r")
        ok = np.zeros(v["n"], bool)
        for a, b in v["runs"]:
            ok[a:b] = True
        row = []
        for f in range(0, v["n"], 4):
            im = Image.fromarray(np.asarray(g[f])).convert("RGB")
            im.thumbnail((96, 96))
            t = Image.new("RGB", (100, 100), (0, 160, 0) if ok[f] else (200, 0, 0))
            t.paste(im, ((100 - im.width) // 2, (100 - im.height) // 2))
            row.append(t)
        rows.append((key, row))
    cols = max(len(r) for _, r in rows) + 2
    sheet = Image.new("RGB", (min(cols, 60) * 100, len(rows) * 100), "black")
    dr = ImageDraw.Draw(sheet)
    for y, (key, row) in enumerate(rows):
        dr.text((4, y * 100 + 40), key, fill=(255, 255, 0))
        for x, t in enumerate(row[:58]):
            sheet.paste(t, ((x + 2) * 100, y * 100))
    sheet.save(WORK / "windows_sheet.jpg", quality=80)


# ======================= текст и поле света =======================
TEXT_LOCK = threading.Lock()
_TXT: dict = {}


def plate(kind: str) -> tuple[Image.Image, int]:
    with TEXT_LOCK:
        if kind not in _TXT:
            import build_drops_beats_reels as DB
            _TXT[kind] = DB.plate(HOOK if kind == "hook" else ENDING, HOOK_PX if kind == "hook" else END_PX)
        return _TXT[kind]


def plate_pos(kind: str, cy: int) -> tuple[int, int, tuple[int, int, int, int]]:
    im, q = plate(kind)
    x, y = (W - im.width) // 2, cy - im.height // 2
    pad = int(0.42 * q)
    return x, y, (x + pad, y + pad // 2, x + im.width - pad, y + im.height - pad // 2)


FQ = 4
BAR_LO, BAR_CELL, BAR_WAVE = float(os.environ.get("K_BAR_LO", "0.012")), float(os.environ.get("K_BAR_CELL", "0.03")), \
    float(os.environ.get("K_BAR_WAVE", "0.012"))
FIELD_W, FIELD_C = float(os.environ.get("K_FIELD_W", "0.035")), float(os.environ.get("K_FIELD_C", "0.04"))


def wave_field(rng: random.Random) -> np.ndarray:
    w4, h4 = W // FQ, H // FQ
    x = np.linspace(0, 1, w4, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, h4, dtype=np.float32)[:, None]
    ph = (rng.uniform(0, 6.28) + y * rng.uniform(-6, 6)
          + np.sin(y * rng.uniform(2, 5) + rng.uniform(0, 6.28)) * rng.uniform(0.5, 1.5))
    return (0.6 * np.sin(2 * math.pi * rng.uniform(1.2, 2.6) * x + ph)
            + 0.4 * np.sin(2 * math.pi * rng.uniform(2.5, 4.5) * x + ph * 1.7 + rng.uniform(0, 6.28))).astype(np.float32)


def cell_field(rng: random.Random) -> np.ndarray:
    r = np.random.default_rng(rng.randrange(2 ** 32)).random((16, 17), dtype=np.float32)
    im = Image.fromarray(r, "F").resize((W // FQ, H // FQ), Image.Resampling.BICUBIC)
    return np.clip(np.asarray(im, np.float32), 0, 1)


# ======================= видеокарта =======================
import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

GDEV = HW.device()
if GDEV == "cuda":                                          # COMMON_RULES 14: видеопамять общая (7,96 из 8 ГБ 22.11)
    torch.cuda.set_per_process_memory_fraction(float(os.environ.get("K_VRAM_FRAC", "0.10")))   # п. 19
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("K_GPU_SEM", "1")))   # одна подгонка на видеокарте за раз (память 0.14)
BANK_LOCK = threading.Lock()


class Bank:
    """Прямые отпечатки ±1 (half), место выделяется кусками ≤ 64 МБ. (Копия build_1633_kolibri.Bank.)"""
    CH = 131072

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=torch.int8, device=GDEV)   # ±1 int8: п. 19 (≤ 0.10)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=GDEV)
        self.n = 0
        self.nv = 0

    def add(self, h01: np.ndarray) -> None:
        h01 = np.asarray(h01)
        k = len(h01)
        if self.n + k > len(self.buf):
            cap = max(int(len(self.buf) * 1.25), self.n + k)
            nb = torch.empty((cap, 256), dtype=torch.int8, device=GDEV)
            nv = torch.empty(cap, dtype=torch.int64, device=GDEV)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            nv[:self.n] = self.vid[:self.n]
            self.buf, self.vid = nb, nv
            HW.empty_cache()
        for i in range(0, k, self.CH):
            c = torch.from_numpy(h01[i:i + self.CH].astype(np.int8) * 2 - 1).to(GDEV)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.vid[self.n:self.n + k] = self.nv
        self.n += k
        self.nv += 1


def pair_hits(q: torch.Tensor, bank: Bank, thr: int, limit: int, rev: bool = True) -> tuple[np.ndarray, int]:
    """Схожесть ПО ПАРАМ (как check_uniq_allframes). q (2n,256) ±1: прямые, затем зеркальные."""
    n = len(q) // 2
    if not bank.n:
        return np.zeros(n, bool), 0
    js, vs = [], []
    rv = torch.zeros(bank.nv, device=GDEV)
    with torch.no_grad():
        for i in range(0, bank.n, 32768):                 # куски ~30 МБ (память процесса 0.14 от 8 ГБ)
            b = bank.buf[i:min(i + 32768, bank.n)].to(q.dtype)
            m = (256 - q @ b.T) / 2 <= thr
            ma = m[:n] | m[n:]
            del m
            if bool(ma.any()):
                nz = ma.nonzero()
                js.append(nz[:, 0])
                vs.append(bank.vid[i + nz[:, 1]])
                if rev:
                    rv.index_add_(0, bank.vid[i:i + len(b)], ma.any(0).float())
            del ma
    if not js:
        return np.zeros(n, bool), 0
    j, v = torch.cat(js), torch.cat(vs)
    key = torch.unique(v * n + j)
    score = torch.bincount(key // n, minlength=bank.nv).float() + rv
    worst = int(score.max().item())
    badv = score > limit
    bad = torch.zeros(n, dtype=torch.bool, device=GDEV)
    bad[j[badv[v]]] = True
    return bad.cpu().numpy(), worst


def bits_t(cells: torch.Tensor) -> torch.Tensor:
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return torch.cat([h, m]).to(BDT) * 2 - 1


def hash01(H_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


def _area_mat(n_out: int, n_in: int) -> torch.Tensor:
    m = np.zeros((n_out, n_in), np.float32)
    s = n_in / n_out
    for o in range(n_out):
        a, b = o * s, (o + 1) * s
        for i in range(int(a), min(n_in, math.ceil(b))):
            m[o, i] = max(0.0, min(b, i + 1) - max(a, i))
        m[o] /= m[o].sum()
    return torch.from_numpy(m).to(GDEV)


RY, RX = _area_mat(16, H // 4), _area_mat(17, W // 4)


class Store:
    """Кадры: окна части 1 (серые 1/4) и игра (серые 1/6) — mmap, в видеокарту только нужные куски."""

    def __init__(self):
        d = json.loads((PREP / "pools.json").read_text(encoding="utf-8"))
        self.meta, self.pools = d["meta"], d["pools"]
        self.mv = {k: np.load(PREP / f"mov_{k}.npy", mmap_mode="r") for k in self.meta["mov"]}
        self.g = {k: np.load(PREP / f"{k}_g6.npy", mmap_mode="r") for k in GAME}
        self.by_cat = {c: [k for k, v in self.meta["mov"].items() if v["cat"] == c and v["runs"]] for c in ("money", "lux", "boom")}
        self.hits = [k for k, v in self.meta["mov"].items() if v["hit"] and any(b - a >= 24 for a, b in v["runs"])]


# ======================= план ролика =======================
def _pick(rng: random.Random, runs: list, n: int) -> int | None:
    cand = [(a, b) for a, b in runs if b - a >= n]
    if not cand:
        return None
    a, b = rng.choices(cand, weights=[b - a - n + 1 for a, b in cand])[0]
    return rng.randint(a, b - n)


def src_of(st: Store, key: str) -> str:
    """Один исходник (фильм/сток) — не больше одного плана в ролике («срывы»)."""
    for k, fid, *_ in FILM_WIN:
        if k == key:
            return fid
    return key


def cut_shots(st: Store, rng: random.Random) -> list[dict]:
    """Нарезка 114 кадров «что обещала реклама»: 3–4 плана из разных исходников; первый — деньги/роскошь, последний —
    ударный (взрыв/снос/дождь денег/лучи/обломки) ровно на ударе трека; длины 18–44 кадра."""
    M = st.meta["mov"]
    for _ in range(200):
        k = rng.choice((3, 3, 4, 4, 4))
        last = rng.choice(st.hits)
        first_cat = rng.choice(("money", "money", "lux"))
        cats = [first_cat] + [rng.choice(("money", "lux", "boom", "money")) for _ in range(k - 2)]
        used = {src_of(st, last)}
        keys = []
        for c in cats:
            opts = [x for x in st.by_cat[c] if src_of(st, x) not in used]
            if not opts:
                break
            x = rng.choice(opts)
            used.add(src_of(st, x))
            keys.append(x)
        if len(keys) != k - 1:
            continue
        keys.append(last)
        lens = [rng.randint(20, 32) for _ in range(k - 1)]
        lens.append(N_MOV - sum(lens))
        if not 24 <= lens[-1] <= 48:
            continue
        shots = []
        for x, n in zip(keys, lens):
            f0 = _pick(rng, M[x]["runs"], n)
            if f0 is None:
                break
            shots.append(dict(src=x, kind="mov", f0=f0, n=n))
        if len(shots) == k:
            return shots
    raise RuntimeError("нарезка части 1 не собралась")


def roll_crop(rng: random.Random, p: dict, pl: dict) -> dict:
    """Кадрирование куска + медленный сдвиг внутри него (как 1633), зум фильма/стока 1.0–1.35."""
    kind = p["kind"]
    if kind == "mov":
        sw, sh = st_size(pl, p)
        ow, oh = W, pl["bh"]
        mx, my = 32, G._even(32 * oh / W)
        z = rng.uniform(1.0, 1.35)
    else:
        sw, sh = W, H
        ow, oh = W, H
        mx, my = 32, 56
        z = {"world": rng.uniform(1.0, 1.3), "dialog": rng.uniform(1.0, 1.4), "m220": rng.uniform(1.15, 1.3)}.get(kind, rng.uniform(1.0, 1.22))
    RW, RH = ow + 2 * mx, oh + 2 * my
    ch = sh / z
    cw = ch * RW / RH
    if cw > sw:
        cw, ch = sw / z, sw / z * RH / RW
    if kind == "mov":
        x = min(max(0.0, rng.uniform(0.3, 0.7) * sw - cw / 2), sw - cw)
        y = (sh - ch) * rng.uniform(0.15, 0.85)
    elif kind == "world":
        x, y = (sw - cw) * rng.random(), (sh - ch) * rng.random()
    else:
        x, y = (sw - cw) * rng.uniform(0.2, 0.8), (sh - ch) * rng.uniform(0.0, {"dialog": 0.3, "m220": 0.05}.get(kind, 0.1))
    cw_, ch_ = G._even(cw), G._even(ch)
    x_, y_ = min(G._even(x), sw - cw_), min(G._even(y), sh - ch_)
    p.update(crop=(x_, y_, cw_, ch_), rs=(RW, RH), out=(ow, oh), z=round(z, 3),
             pan=(rng.randint(0, 2 * mx), rng.randint(0, 2 * my), rng.randint(0, 2 * mx), rng.randint(0, 2 * my)))
    return p


def st_size(pl: dict, p: dict) -> tuple[int, int]:
    return tuple(pl["msz"][p["src"]])


def game_part(st: Store, rng: random.Random, fin: str) -> list[dict]:
    P = st.pools
    if fin == "new":
        d0, d1 = P["FN"]["dialog"]
        nd = rng.randint(8, 11)                            # диалог почти неподвижен — коротко (на нём сходились пары)
        e0, e1 = P["FN"]["map_end"]
        e = rng.randint(e0, e1)
        nm_ = rng.randint(30, min(35, e - P["FN"]["map_lo"]))   # карта с замком — анимация, длиннее
        finals = [dict(src="FN3", kind="dialog", f0=rng.randint(d0, d1 - nd), n=nd),
                  dict(src="FN8", kind="map", f0=e - nm_, n=nm_)]
    else:
        key = "FM3" if fin == "m220" else "FA3"
        a, b = P["FM" if fin == "m220" else "FA"]["run"]
        nn = rng.randint(min(26, b - a), min(34, b - a))
        finals = [dict(src=key, kind=fin, f0=rng.randint(a, b - nn), n=nn)]
    nw = N_GAME - sum(p["n"] for p in finals)
    n1 = int(round(nw * rng.uniform(0.55, 0.64)))
    n2 = nw - n1
    for _ in range(50):
        ks = sorted(rng.sample(WORLD, 2), key=WORLD.index)
        if all(any(b - a >= n for a, b in P["world"][k]) for k, n in zip(ks, (n1, n2))):
            break
    world = [dict(src=k, kind="world", f0=_pick(rng, P["world"][k], n), n=n) for k, n in zip(ks, (n1, n2))]
    return world + finals


def plan(st: Store, tag: str, i: int, seed: int) -> dict:
    rng = random.Random(seed)
    by = 4 * rng.randint(125, 160)                         # верх полосы 500–640
    bh = 8 * rng.randint(120, 140)                         # высота 960–1120
    while by + bh > 1720:
        bh -= 8
    shots = cut_shots(st, rng)
    fin = FINALS[(i + (2 if tag == "yt" else 0)) % len(FINALS)]
    pieces = shots + game_part(st, rng, fin)
    pl = dict(tag=tag, i=i, seed=seed, fin=fin, by=by, bh=bh, pieces=pieces, hit=rng.randrange(len(HITS)),
              fseed=rng.randrange(10 ** 9), msz={k: [st.meta["mov"][k]["w"], st.meta["mov"][k]["h"]] for k in st.meta["mov"]})
    for p in pl["pieces"]:
        roll_crop(rng, p, pl)
    ph = plate("hook")[0].height
    pl["hook_cy"] = by - 26 - ph // 2                      # стопка плашек: общий сдвиг по y вместе с полосой, x = центр
    pl["end_cy"] = pl["hook_cy"] + ph // 2 + 36 + plate("end")[0].height // 2
    assert sum(p["n"] for p in pl["pieces"]) == NF
    return pl


def layers_t(pl: dict) -> None:
    """Три слоя (видеокарта): A — часть 1 (поле на полосе + подсветка полей + плашка), B — игра (поле + плашка),
    C — конец игры (+ «…and i still can't put it down»)."""
    rng = random.Random(pl["fseed"])
    wv, cf = wave_field(rng), cell_field(rng)
    v = torch.from_numpy(FIELD_W * wv + FIELD_C * (cf * 2 - 1)).to(GDEV)[None, None]
    v = TF.interpolate(v, size=(H, W), mode="bilinear", align_corners=False)[0, 0]
    a0 = v.abs().clamp(0, 1)
    c0 = (v < 0).float()
    cb, wb = cell_field(rng), wave_field(rng)
    bar = torch.from_numpy(BAR_LO + BAR_CELL * cb + BAR_WAVE * (0.5 + 0.5 * wb)).to(GDEV)[None, None]
    pl["_bar"] = TF.interpolate(bar, size=(H, W), mode="bilinear", align_corners=False)[0, 0].clamp(0, 1)
    pl["_rgba"], pl["_a4"], pl["_c4"], boxes = [], [], [], []
    for L in range(3):
        a, col = a0.clone(), c0.clone()
        rgb = torch.zeros((H, W, 3), device=GDEV)
        if L == 0:
            bar = torch.ones(H, dtype=torch.bool, device=GDEV)
            bar[pl["by"]:pl["by"] + pl["bh"]] = False
            a[bar] = pl["_bar"][bar]
            col[bar] = 1.0
        rgb[:] = (col * 255)[..., None]
        for kind, cy in (("hook", pl["hook_cy"]),) + ((("end", pl["end_cy"]),) if L == 2 else ()):
            im, _q = plate(kind)
            x, y, box = plate_pos(kind, cy)
            if L == 2 or kind == "hook":
                boxes.append(box)
            t = torch.from_numpy(np.asarray(im, np.uint8).copy()).to(GDEV).float() / 255
            h, w = t.shape[:2]
            ta = t[..., 3]
            sl = (slice(y, y + h), slice(x, x + w))
            a_old = a[sl].clone()
            a[sl] = ta + a_old * (1 - ta)
            col_rgb = rgb[sl]
            rgb[sl] = torch.where(a[sl][..., None] > 0,
                                  (t[..., :3] * 255 * ta[..., None] + col_rgb * (a_old * (1 - ta))[..., None])
                                  / a[sl].clamp(min=1e-6)[..., None], col_rgb)
        rgba = torch.zeros((H, W, 4), dtype=torch.uint8, device=GDEV)
        rgba[..., :3] = rgb.round().clamp(0, 255).to(torch.uint8)
        rgba[..., 3] = (a * 255).round().to(torch.uint8)
        pl["_rgba"].append(rgba)
        gray = rgba[..., :3].float() @ torch.tensor([0.299, 0.587, 0.114], device=GDEV)
        A = rgba[..., 3].float() / 255
        pl["_a4"].append(TF.avg_pool2d((1 - A)[None, None], 4)[0, 0])
        pl["_c4"].append(TF.avg_pool2d((A * gray)[None, None], 4)[0, 0])
    pl["boxes"] = boxes


def seg_of(j: int) -> int:
    return 0 if j < N_MOV else (2 if j >= NF - N_END else 1)


def piece_pred(st: Store, pl: dict, p: dict, j0: int) -> None:
    n = p["n"]
    if p["kind"] == "mov":
        arr = st.mv[p["src"]]
        sw, sh = pl["msz"][p["src"]]
    else:
        arr = st.g[p["src"]]
        sw, sh = W, H
    sel = torch.from_numpy(np.array(arr[p["f0"]:p["f0"] + n])).to(GDEV)
    if len(sel) < n:
        raise RuntimeError(f"кусок за концом {p['src']} {p['f0']}+{n}")
    fy, fx = sel.shape[1] / sh, sel.shape[2] / sw
    x, y, cw, ch = p["crop"]
    RW, RH = p["rs"]
    ow, oh = p["out"]
    ax, ay, bx, byy = p["pan"]
    sx, sy = cw / RW, ch / RH
    bxs = []
    for j in range(n):
        t = j / (n - 1) if n > 1 else 0.0
        ox = int(round(ax + (bx - ax) * j / max(1, n - 1))) & ~1   # как crop в ffmpeg: lrint, потом до чётного
        oy = int(round(ay + (byy - ay) * j / max(1, n - 1))) & ~1
        bxs.append([j, (x + ox * sx) * fx, (y + oy * sy) * fy, (x + (ox + ow) * sx) * fx, (y + (oy + oh) * sy) * fy])
    b = torch.tensor(bxs, dtype=torch.float32, device=GDEV)
    img = roi_align(sel.float()[:, None], b, (oh // 4, ow // 4), spatial_scale=1.0, sampling_ratio=2, aligned=True)[:, 0]
    fr = torch.zeros((n, H // 4, W // 4), device=GDEV)
    if p["kind"] == "mov":
        fr[:, pl["by"] // 4:pl["by"] // 4 + oh // 4] = img
    else:
        fr[:] = img
    for j in range(n):
        s = seg_of(j0 + j)
        fr[j] = fr[j] * pl["_a4"][s] + pl["_c4"][s]
    p["_c"] = torch.einsum("rh,nhw,cw->nrc", RY, fr, RX)
    p["_r"] = TF.avg_pool2d(fr[:, None], 2)[:, 0]


def pred_all(st: Store, pl: dict, ks=None) -> None:
    j0 = 0
    for k, p in enumerate(pl["pieces"]):
        if ks is None or k in ks:
            piece_pred(st, pl, p, j0)
        j0 += p["n"]


def all_cells(pl: dict) -> torch.Tensor:
    return torch.cat([p["_c"] for p in pl["pieces"]])


def all_ref(pl: dict) -> np.ndarray:
    return torch.cat([p["_r"] for p in pl["pieces"]]).cpu().numpy()


# ======================= сборка и проверки =======================
def src_path(p: dict) -> Path:
    return MOV / f"{p['src']}.mp4" if p["kind"] == "mov" else FAST / f"{p['src']}.mp4"


def render(pl: dict, keep: Path, dest: Path) -> None:
    inputs, fc = [], []
    nv = HW.nvidia()
    share_pre = ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"] if nv else []
    share_in = ["-hwaccel", "cuda", "-hwaccel_device", "gpu"] if nv else []
    for i, p in enumerate(pl["pieces"]):
        gi = G.gpu_input(src_path(p), crop=p["crop"], resize=p["rs"], ss=max(0.0, (p["f0"] - 0.5) / FPS))
        if "h264_cuvid" in gi:                             # видеопамять (22.11: 7,9 ГБ из 8): заготовки без B-кадров —
            k_ = gi.index("h264_cuvid") + 1                # хватает нескольких поверхностей (по умолчанию 25 на вход)
            gi = gi[:k_] + ["-surfaces", os.environ.get("K_SURF", "6")] + gi[k_:]
        inputs += share_in + gi
        n = p["n"]
        ow, oh = p["out"]
        ax, ay, bx, byy = p["pan"]
        dn = max(1, n - 1)
        # без fps: старт куска — на полкадра раньше f0, и fps (round=near) на границе полукадра то повторял, то
        # пропускал кадр (тест 22.11: выход сдвигался на кадр посреди куска) → кадры подряд как есть, время — заново
        chain = (f"[{i}:v]trim=end_frame={n},setpts=N/(24000/1001)/TB,"
                 f"crop=w={ow}:h={oh}:x={ax}+({bx - ax})*n/{dn}:y={ay}+({byy - ay})*n/{dn}")
        if p["kind"] == "mov":
            chain += f",pad={W}:{H}:0:{pl['by']}:black"
        fc.append(chain + f",format=yuv420p,setsar=1[s{i}]")
    k = len(pl["pieces"])
    for L in range(3):
        inputs += ["-f", "rawvideo", "-video_size", f"{W}x{H}", "-framerate", FR, "-pixel_format", "rgba",
                   "-i", str(keep / f"layer{L}.rgba")]
        fc.append(f"[{k + L}:v]format=yuva420p,loop=loop={NF - 1}:size=1:start=0,settb={TB},setpts=N[l{L}]")
    fc.append("".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[b]")
    fc.append(f"[b][l0]overlay=0:0:format=yuv420:enable='lte(n,{N_MOV - 1})'[o0]")
    fc.append(f"[o0][l1]overlay=0:0:format=yuv420:enable='between(n,{N_MOV},{NF - N_END - 1})'[o1]")
    fc.append(f"[o1][l2]overlay=0:0:format=yuv420:enable='gte(n,{NF - N_END})':shortest=1,trim=end_frame={NF},"
              f"setpts=PTS-STARTPTS,format=yuv420p[v]")
    # звук: TT — трек рефа до удара; YT — удар трейлера Pixabay (без Content ID) на склейке + хвост 0.6 с;
    # дальше — звук игры с места первого куска мира (обычная скорость, −17 LUFS)
    w = next(p for p in pl["pieces"] if p["kind"] == "world")
    f_, t0, _s = GAME[w["src"]]
    g_len = N_GAME / FPS
    L1 = N_MOV / FPS
    mus = WORK / "ref_part.wav" if pl["tag"] != "yt" else WORK / f"yt_hit{pl['hit']}.wav"
    inputs += ["-i", str(mus), "-ss", f"{t0 + w['f0'] * STEP_S(w['src']):.3f}", "-t", f"{g_len + 0.5:.3f}",
               "-i", str(AUD / (Path(f_).stem + ".m4a"))]
    ia, ib = k + 3, k + 4
    fc.append(f"[{ia}:a]aresample=44100,aformat=channel_layouts=stereo[ma]")
    fc.append(f"[{ib}:a]atrim=0:{g_len:.4f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
              f"loudnorm=I=-17:TP=-1.5:LRA=11,aresample=44100,afade=t=out:st={g_len - 0.3:.3f}:d=0.3,"
              f"adelay={round(L1 * 1000)}|{round(L1 * 1000)}[ga]")
    fc.append("[ma][ga]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.89[a]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    total = NF / FPS
    cmd = ["ffmpeg", "-v", "error", "-y", *share_pre, *inputs, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", "[a]", "-frames:v", str(NF), "-r", FR, *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{total:.4f}", *G.CLEAN, str(dest)]
    with FF_SEM, gpu_slot():
        for attempt in range(2):
            try:
                subprocess.run(cmd, check=True, timeout=300, capture_output=True)
                return
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                if attempt == 1:
                    raise RuntimeError(f"ffmpeg: {getattr(e, 'stderr', b'')[-600:]!r}")


def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка готового ролика: серые 1/8 (сверка), RGB 54×96 (пустые/повторы), 17×16 (отпечатки)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    if os.environ.get("K_CHECK_GPU"):                     # по умолчанию проверка распаковывает процессором: 2 места
        with FF_SEM:                                       # видеокарты (COMMON_RULES 14) — сборке
            _decode3(path, ["-hwaccel", "cuda"] if HW.nvidia() else [], g, r, h)
    else:
        _decode3(path, ["-threads", "4"], g, r, h)
    return (np.fromfile(g, np.uint8).reshape(-1, H // Q8, W // Q8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def _decode3(path: Path, hw: list, g: Path, r: Path, h: Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *hw, "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]scale={W // Q8}:{H // Q8}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)


def frame_check(out: np.ndarray, ref: np.ndarray, pl: dict, margin: float = 1.0, junk: float = 18.0) -> list:
    """КАЖДЫЙ кадр против плана: ближайший из ±3 кадров своего куска — свой (не соседний) и не мусор."""
    if len(out) != NF:
        return [("кадров", len(out), NF)]
    flags, j0 = [], 0
    for k, p in enumerate(pl["pieces"]):
        for t in range(p["n"]):
            j = j0 + t
            d = {dk: float(np.abs(out[j] - ref[j + dk]).mean()) for dk in range(-3, 4) if 0 <= t + dk < p["n"]}
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((j, k, "мусор", round(d[best], 1)))
            elif best != 0 and d[0] - d[best] > (margin if p["kind"] == "mov" else 3 * margin):
                flags.append((j, k, best, round(d[0] - d[best], 2)))
        j0 += p["n"]
    return flags


def real_bad(bad: list, R_: np.ndarray, refg: np.ndarray) -> list:
    """bad_frames без ложных «повторов» (1633) + повтор там, где вокруг движения нет (диалог «NEXT BANK»: мерцание
    кнопки ≤ 2.5 на 54×96) — не виден, не брак. Пустые/зелёные/чёрные — всегда брак."""
    out = []
    Rg = R_.astype(np.float32).mean(3)
    dd = np.abs(np.diff(Rg, axis=0)).mean((1, 2))
    for b in bad:
        if 2 <= b < len(dd) - 1:
            m0 = R_[b].reshape(-1, 3).mean(0)
            dark_or_green = (m0[1] > 50 and m0[0] < 12 and m0[2] < 12) or m0.mean() < 8
            ctx_ = [x for x in dd[max(0, b - 4):b - 1]] + ([dd[b]] if dd[b] < 30 else [])   # склейка после — не движение
            if not dark_or_green and max(ctx_) < 2.5:
                continue
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or m.mean() < 8 or b == 0 or b >= len(refg):
            out.append(b)
        elif float(np.abs(refg[b] - refg[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


class Ctx:
    def __init__(self, st: Store, bank: Bank, old: Bank, out: dict, test: bool):
        self.st, self.bank, self.old, self.out, self.test = st, bank, old, out, test
        self.loaded: set[str] = set()
        self.done = 0
        self.stat = dict(pred=0, real=0, old=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0

    def sync(self, force: bool = True) -> None:
        if not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        for f in ACC.glob("*.npy"):
            if f.name not in self.loaded:
                try:
                    self.bank.add(np.unpackbits(np.load(f), axis=1)[:, :256])
                    self.loaded.add(f.name)
                except (OSError, ValueError, EOFError):
                    pass


def name_of(tag: str, i: int) -> str:
    return f"kolibri_{tag}_{i:04d}_{ID}.mp4"


def dest_of(ctx: Ctx, tag: str, i: int) -> Path:
    return ctx.out[tag] / name_of(tag, i)


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def fit(ctx: Ctx, pl: dict, rr: random.Random, rounds: int = 60) -> tuple[bool, torch.Tensor | None, int]:
    """Прогноз на видеокарте; перебор кадрирования/места совпавших кусков, пока пары ≤ ACC_MAX / OLD_MAX."""
    st = ctx.st
    ok, q = False, None
    layers_t(pl)
    pred_all(st, pl)
    fails = [0] * len(pl["pieces"])
    moves = [0] * len(pl["pieces"])
    _rnd = 0
    M = st.meta["mov"]
    for _rnd in range(rounds):
        q = bits_t(all_cells(pl))
        with BANK_LOCK:
            ctx.sync(force=False)
            bm, wn = pair_hits(q, ctx.bank, THR_PRED, ACC_MAX)
        om, wo = pair_hits(q, ctx.old, THR_PRED, OLD_MAX, rev=False)
        if wn <= ACC_MAX and wo <= OLD_MAX:
            ok = True
            break
        hm = bm | om
        bad, j0 = [], 0
        for k, p in enumerate(pl["pieces"]):
            if hm[j0:j0 + p["n"]].any():
                bad.append(k)
            j0 += p["n"]
        if not bad:
            bad = list(range(len(pl["pieces"])))
        with ctx.lock:
            for k in bad:
                kk = "k_" + pl["pieces"][k]["kind"]
                ctx.stat[kk] = ctx.stat.get(kk, 0) + 1
            ctx.stat["pred"] += 1
        for k in bad:
            p = pl["pieces"][k]
            fails[k] += 1
            if fails[k] >= 3:
                if p["kind"] == "mov":
                    p["f0"] = _pick(rr, M[p["src"]]["runs"], p["n"])
                elif p["kind"] == "world":
                    others = {q_["src"] for q_ in pl["pieces"] if q_["kind"] == "world" and q_ is not p}
                    f0 = _pick(rr, st.pools["world"][p["src"]], p["n"])
                    if f0 is not None and rr.random() < 0.7:
                        p["f0"] = f0
                    else:
                        wk = rr.choice([w for w in WORLD if w not in others and any(b - a >= p["n"] for a, b in st.pools["world"][w])])
                        p["src"], p["f0"] = wk, _pick(rr, st.pools["world"][wk], p["n"])
                elif p["kind"] == "dialog":
                    d0, d1 = st.pools["FN"]["dialog"]
                    p["f0"] = rr.randint(d0, d1 - p["n"])
                elif p["kind"] == "map":
                    e0, e1 = st.pools["FN"]["map_end"]
                    e = rr.randint(e0, e1)
                    p["f0"] = max(st.pools["FN"]["map_lo"], e - p["n"])
                elif p["kind"] in ("m220", "ad657"):
                    moves[k] += 1
                    if moves[k] >= 2:
                        alt = "ad657" if p["kind"] == "m220" else "m220"
                        a, b = st.pools["FM" if alt == "m220" else "FA"]["run"]
                        if b - a >= p["n"]:
                            p.update(kind=alt, src="FM3" if alt == "m220" else "FA3")
                            pl["fin"] = alt
                        moves[k] = 0
                    a, b = st.pools["FM" if p["kind"] == "m220" else "FA"]["run"]
                    p["f0"] = rr.randint(a, b - p["n"])
                fails[k] = 0
            roll_crop(rr, p, pl)
        pred_all(st, pl, set(bad))
    return ok, q, _rnd


def build_one(ctx: Ctx, tag: str, i: int) -> str:
    name = name_of(tag, i)
    dest = dest_of(ctx, tag, i)
    keep = JOBS_DIR / f"{tag}_{i:04d}"
    st = ctx.st
    for att in range(int(os.environ.get("K_ATT", "12"))):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        seed = ({"yt": 1, "tt": 2, "test": 3}[tag] * 100000 + i) * 100 + att + int(os.environ.get("K_SEED", "0")) * 7919
        pl = plan(st, "yt" if tag == "test" and i % 2 == 0 else tag, i, seed)
        rr = random.Random(seed * 7 + 1)
        try:
            with GPU_SEM, torch.no_grad():
                ok, _q, _r = fit(ctx, pl, rr)
                if ok:
                    refg = all_ref(pl)
                    for L in range(3):
                        pl["_rgba"][L].cpu().numpy().tofile(keep / f"layer{L}.rgba")
        except (torch.OutOfMemoryError, RuntimeError) as e:  # видеопамять общая: подождать и заново
            if "out of memory" not in str(e).lower():
                raise
            pl.clear()
            HW.empty_cache()
            with ctx.lock:
                ctx.stat["oom"] = ctx.stat.get("oom", 0) + 1
            print(f"  {name} попытка {att}: не хватило видеопамяти — жду 20 с", flush=True)
            time.sleep(20)
            continue
        for p in pl["pieces"]:
            p.pop("_c", None)
            p.pop("_r", None)
        for k_ in [k for k in pl if k.startswith("_")]:
            pl.pop(k_, None)
        HW.empty_cache()
        if not ok:
            print(f"  {name} попытка {att}: прогноз не сошёлся за 60 кругов", flush=True)
            continue
        for bx in pl["boxes"]:
            if bad := check_box(W, H, bx):
                raise RuntimeError(f"{name}: плашка вне безопасной зоны {bx}: {bad}")
        tmp = keep / "out.mp4"
        try:                                               # п. 19: сторож видеопамяти может закрыть ffmpeg — новая попытка
            render(pl, keep, tmp)
            G_, R_, H_ = decode_checks(tmp, keep)
            if len(G_) != NF:
                raise RuntimeError(f"кадров {len(G_)}")
        except Exception as e:  # noqa: BLE001
            with ctx.lock:
                ctx.stat["ff"] = ctx.stat.get("ff", 0) + 1
            print(f"  {name} попытка {att}: ffmpeg прерван/ошибка ({str(e)[:120]}) — заново", flush=True)
            time.sleep(5)
            continue
        bad = real_bad(G.bad_frames_arr(R_), R_, refg)
        fr = frame_check(G_, refg, pl)
        if bad or fr:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {name} попытка {att}: bad {bad[:4]} кадры {fr[:6]}", flush=True)
            if ctx.test and os.environ.get("K_KEEP_FAIL"):
                shutil.copy(tmp, ctx.out["test"] / f"FAIL_{name}")
                (ctx.out["test"] / f"FAIL_{name}.json").write_text(json.dumps(
                    dict({k: v for k, v in pl.items() if k != "msz"}, bad=bad, fr=fr), ensure_ascii=False), encoding="utf-8")
            continue
        hd, hm_ = hash01(H_)
        q = torch.from_numpy(np.concatenate([hd, hm_]).astype(np.float32) * 2 - 1).to(GDEV).to(BDT)
        part = Path(str(dest) + f".part_{NODE.HOST}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), str(part))
        with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, NODE.shared_lock(ACC / ".bank.lock"):
            ctx.sync()
            _, nn = pair_hits(q, ctx.bank, THR, ACC_MAX)
            _, no = pair_hits(q, ctx.old, THR, OLD_MAX, rev=False)
            if (nn > ACC_MAX or no > OLD_MAX) and not ctx.test:
                with ctx.lock:
                    ctx.stat["real" if nn > ACC_MAX else "old"] += 1
                print(f"  {name} попытка {att}: готовый похож (новые {nn}, прошлые {no})", flush=True)
                part.unlink(missing_ok=True)
                continue
            if not ctx.test:
                ctx.bank.add(hd)
            ACC.mkdir(parents=True, exist_ok=True)
            os.replace(part, dest)
            if not ctx.test:
                NODE.save_atomic(ACC / f"{name}.npy", lambda t: _save_npy(t, np.packbits(hd, axis=1)))
                ctx.loaded.add(f"{name}.npy")
        pj = json.dumps(dict({k: v for k, v in pl.items() if k != "msz"}, host=NODE.HOST), ensure_ascii=False)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{tag}_{i:04d}.json").write_text(pj, encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        HW.empty_cache()
        with ctx.lock:
            ctx.done += 1
        shots = "+".join(p["src"] for p in pl["pieces"] if p["kind"] == "mov")
        return f"{name} (попытка {att}, новые {nn}, прошлые {no}, {shots}, {pl['fin']}, {NODE.HOST})"
    raise RuntimeError(f"{name}: попытки кончились без приёмки")


def qa_sheet(files: list[Path], dest: Path, fps: int = 4) -> None:
    rows = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"fps={fps},scale=180:320", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 320, 180, 3)
        rows.append([draw_overlay(Image.fromarray(x)) for x in fr])
    if not rows:
        return
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 180, len(rows) * 320), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 180, y * 320))
    sheet.save(dest, quality=82)


def load_old(old: Bank) -> int:
    n = 0
    for f in OLD_FILES:
        if not f.exists():
            print(f"  нет банка прошлых: {f}", flush=True)
            continue
        d = np.load(f, allow_pickle=True)["d"].item()
        for v in d.values():
            old.add(np.asarray(v[0])[:, 0])
        n += len(d)
    return n


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", default="", help="через запятую: tag_i — собрать только эти (пересборка)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--probe", type=int, default=0, help="ёмкость: N планов (tt/yt по очереди) только прогнозом")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    if a.prep:
        prep()
        return 0
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}"
          + (" (из общей папки)" if NODE.REMOTE else ""), flush=True)
    t0 = time.time()
    prog("1691 Kolibri: подготовка — банк прошлых Kolibri", 0, None)
    st = Store()
    old = Bank(int(os.environ.get("K_OLD_CAP", "790000")))
    print(f"окна части 1: {len(st.mv)} (деньги {len(st.by_cat['money'])}, роскошь {len(st.by_cat['lux'])}, "
          f"удар {len(st.by_cat['boom'])}, ударных последних {len(st.hits)}); прошлых Kolibri: {load_old(old)} роликов, "
          f"{old.n} кадров ({time.time() - t0:.0f} с)", flush=True)
    bank = Bank(1000 * NF + 20000)
    if a.probe:
        ctx = Ctx(st, bank, old, {}, True)
        t1, acc, rounds, fails = time.time(), 0, [], 0
        for k in range(1, a.probe + 1):
            tag, i = ("tt", "yt")[(k - 1) % 2], (k + 1) // 2
            for att in range(6):
                seed = ({"yt": 1, "tt": 2}[tag] * 100000 + i) * 100 + att + 777
                pl = plan(st, tag, i, seed)
                with torch.no_grad():
                    ok, q, r = fit(ctx, pl, random.Random(seed * 7 + 1))
                if ok:
                    with BANK_LOCK:
                        bank.add((q[:len(q) // 2] > 0).cpu().numpy().astype(np.uint8))
                    acc += 1
                    rounds.append(r + att * 60)
                    break
                fails += 1
            if k % 50 == 0:
                print({kk: v for kk, v in ctx.stat.items() if kk.startswith("k_")}, flush=True)
                print(f"  {k}: принято {acc}, кругов в среднем {np.mean(rounds):.1f} (последние 50: "
                      f"{np.mean(rounds[-50:]):.1f}, макс {max(rounds[-50:])}), не сошлось {fails}, {time.time() - t1:.0f} с",
                      flush=True)
                prog(f"1691 Kolibri: замер ёмкости прогнозом, принято {acc}", k, a.probe)
            HW.empty_cache()
        return 0
    if a.test:
        out = {"test": WORK / "test"}
        out["test"].mkdir(parents=True, exist_ok=True)
        jobs = [("test", k) for k in range(1, a.test + 1)]
    else:
        out = {t: ROOT / "output" / f"{ID}_kolibri_{t.upper()}_500" for t in ("tt", "yt")}
        jobs = [(t, k) for t, n in (("tt", a.tt), ("yt", a.yt)) for k in range(1, n + 1)]
        jobs.sort(key=lambda j: (j[1], j[0]))
        if a.only:
            want = set(a.only.split(","))
            jobs = [j for j in jobs if f"{j[0]}_{j[1]}" in want]
    ctx = Ctx(st, bank, old, out, bool(a.test))
    if not a.test:
        ctx.sync()
        print(f"в банке принятых: {bank.n} кадров", flush=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else ("redo_" + str(abs(hash(a.only)) % 10 ** 6) if a.only else "1")))
    total = len(jobs)
    errors = []
    t_build = time.time()
    last_ec = time.time()

    def claimed(tag: str, i: int):
        key = f"{tag}_{i:04d}"
        if not claims.take(key):
            return None
        try:
            if not a.test and not a.only and dest_of(ctx, tag, i).exists() and (ACC / f"{name_of(tag, i)}.npy").exists():
                claims.done(key)
                return None
            msg = build_one(ctx, tag, i)
            claims.done(key)
            return msg
        except BaseException:
            claims.drop(key)
            time.sleep(10)
            raise
    left = list(jobs)
    tries: dict = {}
    while left:
        with ThreadPoolExecutor(a.jobs) as ex:
            futs = {ex.submit(claimed, *j): j for j in left}
            for f in as_completed(futs):
                j = futs[f]
                try:
                    msg = f.result()
                    if msg is None:
                        continue
                    el = time.time() - t_build
                    print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин "
                          f"{ctx.stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[j] = tries.get(j, 0) + 1
                    if tries[j] >= 2:
                        errors.append((j, repr(e)))
                    print(f"  ОШИБКА {j}: {e}\n{traceback.format_exc()[-800:]}", flush=True)
                prog(f"1691 Kolibri: сборка + проверка каждого кадра {ctx.stat}", ctx.done, total)
                if time.time() - last_ec > 10:
                    HW.empty_cache()
                    last_ec = time.time()
        left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:04d}") and tries.get(j, 0) < 2]
        if left and all(claims.busy_elsewhere(f"{t}_{k:04d}") for t, k in left):
            prog(f"жду соседа: {len(left)} роликов собирает другая машина", ctx.done, total)
            time.sleep(15)
    n_all = sum(claims.is_done(f"{t}_{k:04d}") for t, k in jobs)
    print(f"всего готово (все машины): {n_all} из {total}", flush=True)
    if a.test:
        files = sorted(out["test"].glob("kolibri_*.mp4"))
        qa_sheet(files, WORK / "test_qa.jpg")
        print(f"QA-лист: {WORK / 'test_qa.jpg'}", flush=True)
    prog("готово", ctx.done, total)
    print(f"ГОТОВО: {ctx.done} из {total}, ошибок {len(errors)}, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    for e in errors:
        print("  ", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
