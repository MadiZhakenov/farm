#!/usr/bin/env python3
"""
1669 Korean OneState — «топ-3 мобильных игры, которые закончат вашу дружбу» (ТЗ 22.11, формат Korean OneState 2:
build_korea_onestate2_batch / build_korea_onestate2 / build_korea_onestate2_fast), новые игры.

  Заголовок (дословно): 친구랑 하면 우정 박살나는 / 모바일 게임 / TOP 3 (1위는 끝까지)
  №3 игра 3 с → №2 игра 3 с (полоса 16:9 на размытом фоне, над ней «N위 — название») → №1 OneState 5 с (на весь кадр)
  + промо-баннер STATEDQVH. 11 с, 330 кадров. 8 пар игр (№3 / №2), по 25 TT + 25 YT на пару (ролик i → пара (i−1) % 8).
  Звук игр выключен. TT — 4 звука Карины s1–s4 по кругу; YT — Pixabay без Content ID (правило ночи 22.11, п. 7).

Быстрый рецепт (build_korea_onestate2_fast + приёмка build_1632_ko_onestate):
  1. --prep: заготовки 30 к/с (-g 10, без B) + серые 1/6. Stumble/Among Us/OneState — заготовки партии 2
     (korea2/fast/px с NAS-архива), новые игры — окна помощника (1669_sources.json, t … t+3 с) с запасом ±0,6 с;
     частота: 60 к/с → каждый 2-й кадр, ~30 к/с → кадр в кадр (скорость ≤ 1,09, без повторов/выкидываний).
  2. План — прогноз на видеокарте (torch): полоса/фон/надписи/баннер/поле света в 1/4 → отпечатки полосы 450–930
     (как check_uniq_allframes) → ПОПАРНО против банка (800 korean_onestate_2 + b2, принятые обеих машин), меняются
     только совпавшие куски.
  3. Сборка: куски cuvid crop/resize → кадры в памяти → обычные overlay → NVENC (одновременно ≤ 3 ffmpeg на видеокарте).
  4. Одна распаковка готового: bad_frames + чистый зелёный, покадровая сверка с эталоном плана, отпечатки → приёмка
     (≤ 2 кадров на пару, прямые и зеркальные) → acc/*.npy под общим замком двух машин (docs/TWO_MACHINES.md).

  python build_1669_ko_top3.py --prep
  python build_1669_ko_top3.py --test 6 [--test-from 1]
  python build_1669_ko_top3.py --capacity 200
  python build_1669_ko_top3.py --tt 200 --yt 200 --jobs 6
  python farm_jobs.py run --hosts ttshop --copies 3 build_1669_ko_top3.py --tt 200 --yt 200 --jobs 1
  python build_1669_ko_top3.py --final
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
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GPU_VRAM_MAX_MB", "5500")             # п. 18: старт сборки при видеопамяти < 5500 МБ
import build_korea_onestate2 as K  # noqa: E402  (заголовок, text_png, полоса)
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

ID, NAME = "1669", "korean_onestate"
W, H, FPS = 1080, 1920, 30
NF = [90, 90, 150]                                        # №3, №2, №1
TOT = sum(NF)                                             # 330 = 11 с
SEGS = (("s3", 0, NF[0]), ("s2", NF[0], NF[0] + NF[1]), ("s1", NF[0] + NF[1], TOT))
WORK = ROOT / "output" / "_work" / "k1669"
PX = WORK / "px"
ACC = WORK / "acc"
ASSET = WORK / "assets"
OLD_ASSET = WORK / "assets_old"                           # korea2/batch_assets (NAS-архив): баннер, звуки s1–s4
JOBS_DIR = NODE.local_dir(WORK / "jobs")
NIGHT = ROOT / "output" / "_work" / "night_1122"
SRC_JSON = NIGHT / "1669_sources.json"
ANA = NIGHT / "1669_ana"
GAMES_DIR = ROOT / "downloads" / "night_1122" / "1669_games"
OLD_KO = ROOT / "output" / "_work" / "k1632" / "old_ko_hash30.npz"   # отпечатки каждого кадра прошлых KO-партий
OLD_KO2 = WORK / "old_ko2_hash.npz"                       # из него — только korean_onestate_2 + b2 (800)
STRIP = (450, 930)                                        # полоса отпечатков (check_uniq_allframes по умолчанию)
BAND_Y = K.BAND_Y                                         # 716
TITLE_TOP = 206                                           # безопасная рамка 9:16: текст с y ≥ 200
BANNER_Y = int(os.environ.get("K69_BANNER_Y", "436"))
MUSIC_YT = [ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / n for n in
            ("phonk_633169.mp3", "funk_503900.mp3", "funk_614901.mp3", "hiphop_525029.mp3")]
PX_ENC = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "19", "-g", "10", "-bf", "0"]
Q = 6                                                     # серые заготовки 1/6
PAD0, PAD1 = 0.6, 0.6                                     # окно помощника t … t+3 с → заготовка t−0,6 … t+3,6

GAMES = {"stumble": "스텀블 가이즈", "amongus": "어몽어스", "gooseduck": "구스구스덕", "brawlstars": "브롤스타즈",
         "coc": "클래시 오브 클랜", "pokeunite": "포켓몬 유나이트", "minecraft": "마인크래프트", "roblox": "로블록스",
         "pubgm": "배틀그라운드 모바일", "clashroyale": "클래시 로얄", "wildrift": "와일드 리프트", "pokego": "포켓몬 GO",
         "cookierun": "쿠키런: 킹덤", "uno": "우노", "genshin": "원신", "mhnow": "몬스터 헌터 나우"}
PAIRS_DEFAULT = [("stumble", "amongus"), ("gooseduck", "brawlstars"), ("coc", "pokeunite"), ("minecraft", "roblox"),
                 ("pubgm", "clashroyale"), ("wildrift", "pokego"), ("cookierun", "uno"), ("genshin", "mhnow")]
OS_DULL = {"Crystals", "Mines_job_1", "Mines_job"}            # шахта/кристаллы — скучно (реже)
OS_V = ["Army_job", "Police_job_1", "Police_fighting_with_gang", "Mechanic_job_1", "Crystals", "Mines_job_1"]
OS_L = ["Army_Protection_of_the_base", "Cars", "Crystals", "Drone_drop_1", "Mechanic_job", "Medics_job_1", "Mines_job",
        "Polic_job", "Police_job_1", "Police_job_fight_with_Gang", "Taxi_job_1"]


def pairs() -> list[tuple[str, str]]:
    """Пары №3/№2 (замена пары без исходника — WORK/pairs.json, решение в docs/NIGHT_QUEUE_2026-11-22.md)."""
    f = WORK / "pairs.json"
    if f.exists():
        return [tuple(p) for p in json.loads(f.read_text(encoding="utf-8"))]
    return list(PAIRS_DEFAULT)


# ───────────────────────── 1. заготовки ─────────────────────────
CUVID = {"h264": "h264_cuvid", "hevc": "hevc_cuvid", "av1": "av1_cuvid", "vp9": "vp9_cuvid"}


def _fps(src: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split("/")
    return float(r[0]) / float(r[1] if len(r) > 1 else 1)


def _content_crop(stem: str, sw: int, sh: int) -> tuple[int, int, int, int]:
    """Картинка без чёрных полей (cropdetect разбора помощника 1669_ana/<файл>.json)."""
    x, y, w, h = 0, 0, sw, sh
    f = ANA / f"{stem}.json"
    if f.exists():
        cd = json.loads(f.read_text(encoding="utf-8")).get("cropdetect")
        if cd:
            w, h, x, y = (int(v) for v in str(cd).split(":"))
    x, y = G._even(x), G._even(y)
    w, h = min(G._even(w), sw - x), min(G._even(h), sh - y)
    return x, y, w, h


def _rate(fps: float) -> tuple[str, float]:
    """Фильтр частоты: кадр заготовки = кадр исходника (без повторов и выкидываний), скорость ≈ 1."""
    if fps > 45:
        step = max(1, round(fps / FPS))
        return f"select=not(mod(n\\,{step})),setpts=N/{FPS}/TB,fps={FPS}", fps / step / FPS
    return f"setpts=N/{FPS}/TB,fps={FPS}", fps / FPS


def _px_one(job: dict) -> dict:
    """Окно игры → px/<id>.mp4 (30 к/с, -g 10) + серые 1/6 → px/<id>.npy; движение, повторы, склейки."""
    out, npy = PX / f"{job['id']}.mp4", PX / f"{job['id']}.npy"
    src = Path(job["src"])
    if not (out.exists() and npy.exists()):
        codec, sw, sh = G.probe(src)
        x, y, w, h = job["crop"]
        sw_, sh_ = G._even(w / Q), G._even(h / Q)
        raw = PX / f"{job['id']}.raw"
        flt = f"[0:v]{job['rate']},split[p][s];[s]scale={sw_}:{sh_}:flags=area,format=gray[g]"
        tail = ["-map", "[p]", "-an", *PX_ENC, "-map_metadata", "-1", str(out), "-map", "[g]", "-f", "rawvideo", str(raw)]
        r = None
        # видеопамять общая на ночь (п. 13): видеокарта — только если занято < GPU_VRAM_MAX_MB, иначе процессор
        gate = gpu_slot(wait=False) if (HW.nvidia() and codec in CUVID) else contextlib.nullcontext([])
        with gate as hw:
            if hw:
                inp = ["-c:v", CUVID[codec]]
                if (x, y, w, h) != (0, 0, sw, sh):
                    inp += ["-crop", f"{y}x{sh - y - h}x{x}x{sw - x - w}"]
                inp += ["-ss", f"{job['ss']:.3f}", "-t", f"{job['t']:.3f}", "-i", str(src)]
                r = subprocess.run(["ffmpeg", "-v", "error", "-y", *inp, "-filter_complex", flt, *tail],
                                   capture_output=True, text=True)
        if r is None or r.returncode or not raw.exists() or raw.stat().st_size == 0:   # процессор
            crop = f"crop={w}:{h}:{x}:{y}," if (x, y, w, h) != (0, 0, sw, sh) else ""
            tail_cpu = ["-map", "[p]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "10",
                        "-bf", "0", "-pix_fmt", "yuv420p", "-map_metadata", "-1", str(out),
                        "-map", "[g]", "-f", "rawvideo", str(raw)]
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{job['ss']:.3f}", "-t", f"{job['t']:.3f}",
                                "-i", str(src), "-filter_complex", flt.replace("[0:v]", f"[0:v]{crop}", 1), *tail_cpu],
                               capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"{job['id']}: {r.stderr[-600:]}")
        a = np.fromfile(raw, np.uint8).reshape(-1, sh_, sw_)
        np.save(npy, a)
        raw.unlink()
    _dedup(job["id"])
    return dict(_meta_of(job), dedup=True)


def _bad_of(a: np.ndarray) -> list[int]:
    d = np.abs(np.diff(np.asarray(a, np.int16), axis=0)).mean((1, 2))
    return [i + 1 for i in range(len(d)) if d[i] < 0.25 and ((i and d[i - 1] > 0.6) or (i + 1 < len(d) and d[i + 1] > 0.6))]


def _dedup(sid: str) -> int:
    """Повторы кадра посреди движения (запись ~28–29 к/с в контейнере 30/60 к/с) — выкидываем из заготовки, остальные
    кадры идут по 30 к/с (как Among Us партии 1: «повторы выкидываем»; скорость +2–8 %, без фризов)."""
    out, npy = PX / f"{sid}.mp4", PX / f"{sid}.npy"
    a = np.load(npy)
    bad = _bad_of(a)
    if not bad:
        return 0
    tmp = PX / f"{sid}.dd.mp4"
    sel = "+".join(f"eq(n\\,{b})" for b in bad)        # «\,» — запятая внутри выражения фильтра
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-vf",
                        f"select=not({sel}),setpts=N/{FPS}/TB,fps={FPS}", "-an", "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "16", "-g", "10", "-bf", "0", "-pix_fmt", "yuv420p", "-map_metadata", "-1",
                        str(tmp)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{sid} dedup: {r.stderr[-400:]}")
    b2 = np.delete(a, bad, axis=0)
    n2 = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_read_frames", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True).stdout)
    if n2 != len(b2):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{sid} dedup: кадров {n2} ≠ {len(b2)}")
    os.replace(tmp, out)
    np.save(npy, b2)
    return len(bad)


def _meta_of(job: dict) -> dict:
    a = np.load(PX / f"{job['id']}.npy", mmap_mode="r")
    _c, pw, ph = G.probe(PX / f"{job['id']}.mp4")
    d = np.abs(np.diff(np.asarray(a, np.int16), axis=0)).mean((1, 2))
    # повтор кадра посреди движения (сбой записи / «замирание») и склейка (резкая смена картинки) — кусок через них не берём
    bad = [i + 1 for i in range(len(d)) if d[i] < 0.25 and ((i and d[i - 1] > 0.6) or (i + 1 < len(d) and d[i + 1] > 0.6))]
    med = float(np.median(d)) if len(d) else 0.0
    cuts = [i + 1 for i in range(len(d)) if d[i] > max(25.0, 6 * med)]
    return dict(id=job["id"], kind=job["kind"], slug=job.get("slug", ""), src=str(job.get("src", "")),
                t0=job.get("ss"), n=len(a), small=list(a.shape[1:]), dims=[pw, ph], bad=bad, cuts=cuts,
                motion=[round(float(v), 2) for v in d], speed=round(job.get("speed", 1.0), 4),
                crop=list(job["crop"]) if job.get("crop") else None,
                old=bool(job.get("old")), mo_min=job.get("mo_min", 0.3))


def _prep_one(j: dict) -> dict:
    if not j.get("old"):
        return _px_one(j)
    if j["kind"] in ("ov", "ol"):                         # записи OneState клиента: повторы кадра (Army 22, механик 12…)
        _dedup(j["id"])                                   # выкидываем — иначе зрелищные клипы без целых окон 5 с
        return dict(_meta_of(j), dedup=True)
    return _meta_of(j)


def old_jobs() -> list[dict]:
    """Заготовки партии 2 (korea2/fast/px → k1669/px): Stumble st*, Among Us am*, OneState ov_*/ol_*."""
    f = WORK / "old_sources.json"
    if not f.exists():
        return []
    m = json.loads(f.read_text(encoding="utf-8"))
    out = []
    for sid, v in m.items():
        if not NODE.REMOTE and not (PX / f"{sid}.npy").exists():
            continue
        kind = {"st": "game", "am": "game"}.get(v["kind"], v["kind"])
        slug = {"st": "stumble", "am": "amongus"}.get(v["kind"], "")
        if kind == "ov" and v["f"] not in OS_V or kind == "ol" and v["f"] not in OS_L:
            continue
        out.append(dict(id=sid, kind=kind, slug=slug, src=v["f"], ss=v["a"], old=True, mo_min=0.3))
    return out


def win_id(slug: str, src: Path, t: float) -> str:
    """Имя заготовки окна — по файлу и секунде (помощник может менять список окон — имена не съезжают)."""
    return f"g_{slug}_{Path(src).stem.split('_', 1)[1][:8]}_{int(round(float(t) * 10)):05d}"


def new_jobs(light: bool = False) -> list[dict]:
    """Окна новых игр из 1669_sources.json: {slug: [{file, fps, w, h, windows: [t, …]}]} (окно = t … t+3 с)."""
    if not SRC_JSON.exists():
        return []
    js = json.loads(SRC_JSON.read_text(encoding="utf-8"))
    out = []
    for slug, items in js.items():
        if slug not in GAMES or slug in ("stumble", "amongus"):
            continue
        k = 0
        for it in items:
            src = Path(it["file"])
            if not src.is_absolute():
                src = GAMES_DIR / src.name
            if not src.suffix:
                src = src.with_suffix(".mp4")
            if light:                                     # ноутбук: только имена окон (заготовки делает ПК)
                for t in it["windows"]:
                    out.append(dict(id=win_id(slug, src, t), kind="game", slug=slug, src=str(src)))
                continue
            if not src.exists():
                print(f"  нет файла {src}", flush=True)
                continue
            _c, sw, sh = G.probe(src)
            if it.get("crop"):                            # помощник: картинка телефона внутри кадра (x, y, w, h)
                x, y, w, h = (int(v) for v in it["crop"])
                x, y = G._even(x), G._even(y)
                crop = (x, y, min(G._even(w), sw - x), min(G._even(h), sh - y))
            else:
                crop = _content_crop(src.stem, sw, sh)
            fps = _fps(src)
            rate, speed = _rate(fps)
            for t in it["windows"]:
                ss = max(0.0, float(t) - PAD0)
                out.append(dict(id=win_id(slug, src, t), kind="game", slug=slug, src=str(src), ss=round(ss, 3),
                                t=round(float(t) + 3.0 + PAD1 - ss, 3), crop=crop, rate=rate, speed=speed, mo_min=0.12))
                k += 1
    return out


def prep() -> dict:
    """Все заготовки (кэш WORK/sources.json). Ноутбук только читает (заготовки делает ПК)."""
    PX.mkdir(parents=True, exist_ok=True)
    mf = WORK / "sources.json"
    jobs = old_jobs() + new_jobs(light=NODE.REMOTE)
    meta = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
    if NODE.REMOTE:                                       # ноутбук: по общей папке медленно — верим списку ПК
        miss = [j["id"] for j in jobs if j["id"] not in meta]
        if miss:
            raise SystemExit(f"заготовки не готовы ({len(miss)}) — сначала --prep на ПК")
        return {j["id"]: meta[j["id"]] for j in jobs}
    todo = [j for j in jobs if j["id"] not in meta or not (PX / f"{j['id']}.npy").exists()
            or (j.get("crop") and meta[j["id"]].get("crop") != list(j["crop"]))
            or ((not j.get("old") or j["kind"] in ("ov", "ol")) and not meta[j["id"]].get("dedup"))]
    if todo:
        if NODE.REMOTE:
            raise SystemExit(f"заготовки не готовы ({len(todo)}) — сначала --prep на ПК")
        t0 = time.time()
        with ThreadPoolExecutor(2) as ex:                 # ≤ 2 распаковок на видеокарте (правило ночи 22.11, п. 14)
            for i, r in enumerate(ex.map(_prep_one, todo), 1):
                meta[r["id"]] = r
                if i % 20 == 0 or i == len(todo):
                    NODE.save_atomic(mf, lambda t: Path(t).write_text(json.dumps(meta), encoding="utf-8"))
                    print(f"  заготовки {i}/{len(todo)}, {time.time() - t0:.0f} с", flush=True)
        print(f"заготовки: +{len(todo)} за {time.time() - t0:.0f} с", flush=True)
    ids = {j["id"] for j in jobs}
    return {k: v for k, v in meta.items() if k in ids}


# ───────────────────────── надписи, баннер, звуки ─────────────────────────
def _lab(rank: int, slug: str) -> str:
    return f"{3 - rank}위 — {GAMES[slug]}" if rank < 2 else "1위 — 원스테이트."


def make_assets(prs: list) -> dict:
    """Слои «заголовок + подпись места» (по игре), их обрезка, звуки TT/YT. Положения слоёв → assets/layers.json."""
    ASSET.mkdir(parents=True, exist_ok=True)
    tp = ASSET / "title.png"
    if not tp.exists():
        cy = 300
        for _ in range(5):                                # верх заголовка — в безопасной рамке (y ≥ 200)
            K.text_png(K.TITLE, 70, cy, tp)
            top = Image.open(tp).getchannel("A").getbbox()[1]
            if abs(top - TITLE_TOP) <= 1:
                break
            cy += TITLE_TOP - top
    lf = ASSET / "layers.json"
    lxy = json.loads(lf.read_text(encoding="utf-8")) if lf.exists() else {}
    keys = {(0, a) for a, _ in prs} | {(1, b) for _, b in prs} | {(2, "onestate")}
    for rank, slug in sorted(keys):
        key = f"{rank}_{slug}"
        full, cut = ASSET / f"layer_{key}.png", ASSET / f"layerc_{key}.png"
        if not (full.exists() and cut.exists() and key in lxy):
            lab = ASSET / f"lab_{key}.png"
            K.text_png([(_lab(rank, slug), (255, 255, 255))], 64, BAND_Y - 70 if rank < 2 else 720, lab)
            im = Image.open(tp).convert("RGBA")
            im.alpha_composite(Image.open(lab).convert("RGBA"))
            im.save(full)
            x0, y0, x1, y1 = im.getbbox()
            x0, y0 = x0 // 2 * 2, y0 // 2 * 2
            x1, y1 = min(W, (x1 + 1) // 2 * 2), min(H, (y1 + 1) // 2 * 2)
            im.crop((x0, y0, x1, y1)).save(cut)
            lxy[key] = [x0, y0]
        for part in (tp, ASSET / f"lab_{key}.png"):       # каждый блок текста — в безопасной рамке
            bb = Image.open(part).getchannel("A").getbbox()
            bad = check_box(W, H, bb)
            if bad:
                raise SystemExit(f"текст вне безопасной рамки: {part.name} {bb} {bad}")
    NODE.save_atomic(lf, lambda t: Path(t).write_text(json.dumps(lxy), encoding="utf-8"))
    bb = banner_bbox()
    bad = check_box(W, H, (bb[0], BANNER_Y + bb[1], bb[2], BANNER_Y + bb[3]))
    if bad:
        raise SystemExit(f"баннер вне рамки: {bad}")
    ttl = Image.open(tp).getchannel("A").getbbox()
    if ttl[3] > BANNER_Y + bb[1] - 4:
        raise SystemExit(f"заголовок {ttl} заходит на баннер (видимый верх {BANNER_Y + bb[1]})")
    T = TOT / FPS
    for k in range(1, 5):                                 # TT: звуки Карины (готовые 11 с партии 1)
        o = ASSET / f"snd_tt{k}.wav"
        if not o.exists():
            shutil.copy(OLD_ASSET / f"snd_s{k}.wav", o)
    for k, src in enumerate(MUSIC_YT, 1):                 # YT: Pixabay без Content ID, с громкого места
        o = ASSET / f"snd_yt{k}.wav"
        if o.exists():
            continue
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                             capture_output=True).stdout
        x = np.frombuffer(raw, np.float32)
        hop = 2000
        rms = np.sqrt(np.add.reduceat(x[: len(x) // hop * hop] ** 2, np.arange(0, len(x) // hop * hop, hop)) / hop)
        win = int(T * 4)
        sc = np.array([rms[i:i + win].mean() for i in range(0, max(1, min(len(rms) - win, 240)))])
        st = int(np.nonzero(sc >= 0.92 * sc.max())[0][0]) * 0.25
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{st:.2f}", "-t", f"{T}", "-i", str(src), "-af",
                        f"asetpts=PTS-STARTPTS,aresample=48000,afade=t=in:st=0:d=0.03,afade=t=out:st={T - 0.4}:d=0.4,"
                        f"loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-ac", "2", str(o)], check=True)
        print(f"  YT звук {k}: {src.name} с {st:.2f} с", flush=True)
    return {tuple(k.split("_", 1)): v for k, v in lxy.items()}


_BN: dict = {}


def banner_frames() -> np.ndarray:
    if "f" not in _BN:
        bn = OLD_ASSET / "banner_small.mov"
        _c, bw, bh = G.probe(bn)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(bn), "-vf", f"fps={FPS}", "-f", "rawvideo",
                              "-pix_fmt", "rgba", "-"], capture_output=True).stdout
        _BN["f"] = np.frombuffer(raw, np.uint8).reshape(-1, bh, bw, 4)
    return _BN["f"]


def banner_bbox() -> tuple[int, int, int, int]:
    """Видимая часть баннера (по всем кадрам) в координатах кадра по x и баннера по y."""
    f = banner_frames()
    al = f[..., 3].max(0)
    ys, xs = np.nonzero(al > 16)
    x0 = (W - f.shape[2]) // 2
    return x0 + int(xs.min()), int(ys.min()), x0 + int(xs.max()) + 1, int(ys.max()) + 1


# ───────────────────────── 2. прогноз на видеокарте ─────────────────────────
import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

if "--torch-cpu" in sys.argv:                            # ноутбук: память Arc общая с другими сборщиками (22.11 21:55 —
    os.environ["FARM_TORCH"] = "cpu"                     # «XPU out of memory») → прогноз на процессоре
GDEV = HW.device()
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("K69_SEM", "2" if GDEV == "cpu" else "1")))   # п. 19: torch ≤ 0,10
VRAM_MAX = int(os.environ.get("GPU_VRAM_MAX_MB", "5500"))   # п. 18: новая сборка — при видеопамяти < 5500 МБ
START_LOCK = threading.Lock()                            # п. 18: старт сборки не чаще раза в 3 с
_LAST_START = [0.0]


class Tokens:
    """Распаковок cuvid/hwaccel разом на сборщик (п. 17: до 6): сборка берёт 3 (три куска), проверка — 1."""

    def __init__(self, n: int):
        self.n, self.c = n, threading.Condition()

    @contextlib.contextmanager
    def take(self, k: int):
        with self.c:
            while self.n < k:
                self.c.wait()
            self.n -= k
        try:
            yield
        finally:
            with self.c:
                self.n += k
                self.c.notify_all()


DEC = Tokens(int(os.environ.get("K69_DEC", "4")))         # п. 18: ≤ 4 распаковок на сборщик


def vram_wait(stage: str = "") -> None:
    """Перед тяжёлым шагом на видеокарте: занято > 5500 МБ — ждать (проверка раз в 30 с)."""
    if not HW.nvidia():
        return
    from core.gpu_slots import vram_used_mb
    while vram_used_mb() > VRAM_MAX:
        time.sleep(10)


def start_gate() -> None:
    """Новая сборка на видеокарте: видеопамять < 5500 МБ и не чаще раза в 3 с (п. 18)."""
    if not HW.nvidia():
        return
    with START_LOCK:
        while time.time() - _LAST_START[0] < 3.0:
            time.sleep(0.5)
        vram_wait("старт")
        _LAST_START[0] = time.time()
BANK_LOCK = threading.Lock()
CW, CH = W // 4, H // 4                                  # склейка в 1/4: 270×480
BY4 = BAND_Y // 4                                         # 179
S0, S1 = STRIP[0] // 4, (STRIP[1] + 3) // 4               # строки полосы отпечатков в 1/4: 112..233
THR_PRED, THR, ACC_MAX = 44, 40, 2
FIELD = (float(os.environ.get("K69_WAVE", "0.04")), float(os.environ.get("K69_CELL", "0.06")))
BAND_Z = (1.0, 1.4)
BAND_O = (0.15, 0.85)
P_LAND = 0.75
CHK8_OS = (125, 230)                                     # сверка в 1/8: низ кадра OneState (без баннера и надписей)
EQ_B = -34.0                                             # eq=brightness=-0.12 размытого фона в серой шкале


def band_h(dims) -> int:
    """Высота полосы: 16:9 и шире — 608 (как партии 1–2); уже — по пропорциям картинки, не ниже 4:3 (808)."""
    a = dims[0] / dims[1]
    if a >= 16 / 9 - 0.02:
        return K.BAND_H
    return int(round(W / max(a, 4 / 3) / 8)) * 8


def wave_field(rng: random.Random) -> np.ndarray:
    x = np.linspace(0, 1, CW, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, CH, dtype=np.float32)[:, None]
    ph = (rng.uniform(0, 6.28) + y * rng.uniform(-6, 6)
          + np.sin(y * rng.uniform(2, 5) + rng.uniform(0, 6.28)) * rng.uniform(0.5, 1.5))
    return (0.6 * np.sin(2 * math.pi * rng.uniform(1.2, 2.6) * x + ph)
            + 0.4 * np.sin(2 * math.pi * rng.uniform(2.5, 4.5) * x + ph * 1.7 + rng.uniform(0, 6.28))).astype(np.float32)


def cell_field(rng: random.Random) -> np.ndarray:
    r = np.random.default_rng(rng.randrange(2 ** 32)).random((16, 17), dtype=np.float32)
    im = Image.fromarray(r, "F").resize((CW, CH), Image.Resampling.BICUBIC)
    return np.clip(np.asarray(im, np.float32), 0, 1)


def field_v(seed: int) -> torch.Tensor:
    rng = random.Random(seed)
    v = FIELD[0] * wave_field(rng) + FIELD[1] * (cell_field(rng) * 2 - 1)
    return torch.from_numpy(v).to(GDEV)


def _rgba_down(a: np.ndarray) -> tuple[torch.Tensor, torch.Tensor]:
    """RGBA полного кадра → (1−α, α·яркость) в 1/4 (площадью)."""
    t = torch.from_numpy(np.asarray(a, np.float32)).to(GDEV)
    al = t[..., 3] / 255
    lu = (t[..., 0] * 0.299 + t[..., 1] * 0.587 + t[..., 2] * 0.114) * al
    st = TF.avg_pool2d(torch.stack([1 - al, lu])[None], 4)[0]
    return st[0], st[1]


def shake_frames(a: np.ndarray) -> list[int]:
    """23.11 юзер: «кадры, где видео геймплея трясётся». В записях с YouTube есть кадры туда-обратно (CoC, Clash
    Royale: камера дёргается вперёд-назад), стоп-кадры посреди движения (Roblox: лаг записи) и рывки. Серые 1/6 →
    номера таких кадров; окна через них не берём (output/_work/k1669/shake: разбор 48 роликов NAS)."""
    a = np.asarray(a, np.float32)
    d1 = np.abs(np.diff(a, axis=0)).mean((1, 2))
    d2 = np.abs(a[2:] - a[:-2]).mean((1, 2)) if len(a) > 2 else np.zeros(0)
    out = {t for t in range(1, len(d1)) if d1[t - 1] > 1.5 and d1[t] > 1.5 and d2[t - 1] < 0.55 * d1[t - 1]}
    t = 0
    while t < len(d1):
        if d1[t] < 0.8:
            s0 = t
            while t < len(d1) and d1[t] < 0.8:
                t += 1
            if 1 <= t - s0 <= 6 and s0 >= 1 and t < len(d1) and d1[s0 - 1] > 5 and d1[t] > 5:
                out |= set(range(s0, t + 1))
        t += 1
    for t in range(len(d1)):
        nb = np.concatenate([d1[max(0, t - 5):t], d1[t + 1:t + 6]])
        if len(nb) and 15 < d1[t] < 25 and d1[t] > 4 * np.median(nb):
            out.add(t + 1)
    # встряска камеры (удар в бою Pokémon GO и т. п.): сдвиг кадра меняет знак ≥ 3 раз за 8 кадров, каждый > 0,8 px в 1/6
    import cv2
    hh, ww = a.shape[1:]
    win = cv2.createHanningWindow((ww, hh), cv2.CV_32F)
    sh = [cv2.phaseCorrelate(a[i - 1], a[i], win) for i in range(1, len(a))]
    flip = []
    for i in range(1, len(sh)):
        (u0, v0), r0 = sh[i - 1]
        (u1, v1), r1 = sh[i]
        if min(r0, r1) > 0.2 and any(abs(x) > 0.8 and abs(y) > 0.8 and x * y < 0 for x, y in ((u0, u1), (v0, v1))):   # 23.11 вечер: встряска боя Pokémon GO (вспышки ударов снижают отклик)
            flip.append(i)
    for i in flip:
        if sum(1 for j in flip if abs(j - i) <= 4) >= 3:
            out |= set(range(i - 1, i + 3))
    return sorted(int(v) for v in out if 0 <= v < len(a))


def attach_shake(meta: dict) -> None:
    """meta[sid]["shake"] — кадры дрожи (кэш WORK/shake.json; ноутбук берёт кэш ПК)."""
    f = WORK / "shake.json"
    cache = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    new = [sid for sid in meta if sid not in cache]
    if new and not NODE.REMOTE:
        with ThreadPoolExecutor(8) as ex:
            for sid, v in zip(new, ex.map(lambda s: shake_frames(np.load(PX / f"{s}.npy")), new)):
                cache[sid] = v
        NODE.save_atomic(f, lambda t: Path(t).write_text(json.dumps(cache), encoding="utf-8"))
    for sid, m in meta.items():
        m["shake"] = cache.get(sid, [])


def ok_starts(m: dict, n: int) -> list[int]:
    # склейки в записях OneState клиента — его монтаж (партии 1–2 брали их как есть); в окнах чужих игр — не берём
    bad, cuts = set(m["bad"]) | set(m.get("shake", [])), set(m.get("cuts", []) if m["kind"] == "game" else [])
    mo = np.asarray(m["motion"])
    return [k for k in range(3, m["n"] - n - 3)
            if not any(b in bad for b in range(k - 1, k + n + 2)) and not any(c in cuts for c in range(k + 1, k + n))
            and mo[k:k + n].mean() > m.get("mo_min", 0.3)]


class Assets:
    def __init__(self, meta: dict, prs: list, lxy: dict):
        self.meta, self.prs, self.lxy = meta, prs, lxy
        self.mm: dict = {}                                # серые заготовки — открываются при первом обращении
        self.mm_lock = threading.Lock()
        self.ok = {sid: ok_starts(m, NF[2] if m["kind"] in ("ov", "ol") else NF[0]) for sid, m in meta.items()}
        self.pool: dict = {}
        for sid, m in meta.items():
            if self.ok[sid]:
                self.pool.setdefault(m["slug"] if m["kind"] == "game" else m["kind"], []).append(sid)
        self.bh = {sid: band_h(m["dims"]) for sid, m in meta.items() if m["kind"] == "game"}
        self.lay = {}
        for rank, slug in {(0, a) for a, _ in prs} | {(1, b) for _, b in prs} | {(2, "onestate")}:
            self.lay[(rank, slug)] = _rgba_down(np.asarray(Image.open(ASSET / f"layer_{rank}_{slug}.png").convert("RGBA")))
        bn = banner_frames()
        bh, bw = bn.shape[1:3]
        x0 = (W - bw) // 2
        r0, r1 = BANNER_Y // 4, (BANNER_Y + bh + 3) // 4
        self.bn = []                                      # кадр баннера → (1−α, α·яркость) на строках r0..r1 в 1/4
        for i in range(NF[2]):
            can = np.zeros(((r1 - r0) * 4, W, 4), np.float32)
            can[BANNER_Y - r0 * 4:BANNER_Y - r0 * 4 + bh, x0:x0 + bw] = bn[min(i, len(bn) - 1)]
            self.bn.append(_rgba_down(can))
        self.bn_a = torch.stack([a for a, _ in self.bn])
        self.bn_c = torch.stack([c for _, c in self.bn])
        self.bn_rows = (r0, r1)

    def frames(self, sid: str, kf: int, n: int) -> torch.Tensor:
        if sid not in self.mm:
            with self.mm_lock:
                if sid not in self.mm:
                    self.mm[sid] = np.load(_local_npy(sid), mmap_mode="r")
        a = np.array(self.mm[sid][kf:kf + n])
        return torch.from_numpy(a).to(GDEV).float()


def _local_npy(sid: str) -> Path:
    """Ноутбук: серые заготовки — копия на своём диске (чтение кусков по общей папке — главный тормоз прогноза)."""
    src = PX / f"{sid}.npy"
    if not NODE.REMOTE:
        return src
    dst = NODE.local_dir(PX) / f"{sid}.npy"
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f"{dst.name}.{os.getpid()}_{threading.get_ident()}.part")
        shutil.copyfile(src, tmp)
        try:
            os.replace(tmp, dst)
        except OSError:                                   # соседняя копия успела раньше
            tmp.unlink(missing_ok=True)
    return dst


def roll_band(rng: random.Random, A: Assets, slug: str, sid: str | None = None) -> dict:
    ids = A.pool[slug]
    if sid is None:
        sid = rng.choices(ids, weights=[len(A.ok[s]) ** 0.5 for s in ids])[0]
    d = A.meta[sid]["dims"]
    if d[0] < d[1]:                                       # вертикальный экран телефона: окно 4:3 ближе к центру
        return dict(sid=sid, kf=rng.choice(A.ok[sid]), z=round(rng.uniform(1.0, 1.25), 3),
                    ox=round(rng.uniform(0.3, 0.7), 3), oy=round(rng.uniform(0.3, 0.7), 3))
    return dict(sid=sid, kf=rng.choice(A.ok[sid]), z=round(rng.uniform(*BAND_Z), 3),
                ox=round(rng.uniform(*BAND_O), 3), oy=round(rng.uniform(*BAND_O), 3))


def roll_os(rng: random.Random, A: Assets, sid: str | None = None) -> dict:
    if sid is None:
        kind = "ol" if rng.random() < P_LAND else "ov"
        sid = rng.choices(A.pool[kind], weights=[len(A.ok[s]) ** 0.5 * (0.3 if A.meta[s]["src"] in OS_DULL else 1.0)
                                                 for s in A.pool[kind]])[0]
    if A.meta[sid]["kind"] == "ol":                       # верх записи (уведомления игры, ~110 px) — за краем окна
        z = round(rng.uniform(1.18, 1.42), 3)               # верхние ~200 px записи (часы, уведомления) — за краем
        ch = A.meta[sid]["dims"][1]
        lo = max(0.5, min(0.95, 200 / max(1.0, ch - ch / z)))
        return dict(sid=sid, kf=rng.choice(A.ok[sid]), z=z, ox=round(rng.uniform(0.3, 0.7), 3),
                    oy=round(rng.uniform(lo, 1.0), 3))
    return dict(sid=sid, kf=rng.choice(A.ok[sid]), z=round(rng.uniform(1.36, 1.56), 3), ox=round(rng.uniform(0.2, 0.8), 3))


def band_rect(A: Assets, p: dict) -> tuple:
    """Окно с пропорциями полосы (1080×bh) в заготовке, зум z, положение ox/oy."""
    cw, ch = A.meta[p["sid"]]["dims"]
    asp = W / A.bh[p["sid"]]
    bw, bh = (ch * asp, ch) if cw / ch > asp else (cw, cw / asp)
    w, h = bw / p["z"], bh / p["z"]
    return G._even((cw - w) * p["ox"]), G._even((ch - h) * p["oy"]), G._even(w), G._even(h)


def os_rect(A: Assets, p: dict) -> tuple:
    cw, ch = A.meta[p["sid"]]["dims"]
    if A.meta[p["sid"]]["kind"] == "ol":
        h = G._even(ch / p["z"])
        w = G._even(h * 9 / 16)
        return G._even((cw - w) * p["ox"]), G._even((ch - h) * p["oy"]), w, h
    w, h = G._even(cw / p["z"]), G._even(ch / p["z"])
    return G._even((cw - w) * p["ox"]), ch - h, w, h


def _roi(A: Assets, sid: str, fr: torch.Tensor, rect: tuple, size: tuple) -> torch.Tensor:
    """Кадры (n, h, w) серые 1/6 → обрезка rect (в координатах заготовки) + масштаб в size (roi_align ≈ площадью)."""
    m = A.meta[sid]
    n = len(fr)
    sh, sw = m["small"]
    fx, fy = sw / m["dims"][0], sh / m["dims"][1]
    x, y, w, h = rect
    if GDEV == "cpu":                                     # процессор: обрезка по сетке 1/6 + масштаб со сглаживанием
        x0, y0 = int(round(x * fx)), int(round(y * fy))   # (roi_align на процессоре в разы медленнее)
        x1, y1 = max(x0 + 1, int(round((x + w) * fx))), max(y0 + 1, int(round((y + h) * fy)))
        return TF.interpolate(fr[:, None, y0:y1, x0:x1], size=size, mode="bilinear", antialias=True,
                              align_corners=False)[:, 0]
    b = torch.tensor([x * fx, y * fy, (x + w) * fx, (y + h) * fy], dtype=torch.float32, device=GDEV)
    bx = torch.cat([torch.arange(n, device=GDEV, dtype=torch.float32)[:, None], b[None].expand(n, 4)], 1)
    return roi_align(fr[:, None], bx, size, spatial_scale=1.0, sampling_ratio=2, aligned=True)[:, 0]


def _blur13(x: torch.Tensor) -> torch.Tensor:
    x = TF.pad(x[:, None], (6, 6, 6, 6), mode="replicate")
    return TF.avg_pool2d(x, 13, stride=1)[:, 0]


def seg_frames(A: Assets, pl: dict, key: str) -> torch.Tensor:
    """Кусок в 1/4 (серый 0–255) как в ffmpeg: полоса на размытом фоне (№3/№2) или OneState на весь кадр (№1),
    слой надписей, баннер (№1), поле света."""
    p = pl[key]
    i = ("s3", "s2", "s1").index(key)
    n = NF[i]
    fr = A.frames(p["sid"], p["kf"], n)
    if key in ("s3", "s2"):
        r = band_rect(A, p)
        bh4 = A.bh[p["sid"]] // 4
        fg = _roi(A, p["sid"], fr, r, (bh4, CW))
        sm = _roi(A, p["sid"], fr, r, (108, 192))[:, :, 65:126]
        bg = TF.interpolate(_blur13(_blur13(sm))[:, None], size=(CH, CW), mode="bilinear", align_corners=False)[:, 0]
        x = (bg + EQ_B).clamp(0, 255)
        x[:, BY4:BY4 + bh4] = fg
        slug = pl["g3"] if key == "s3" else pl["g2"]
    else:
        x = _roi(A, p["sid"], fr, os_rect(A, p), (CH, CW))
        slug = "onestate"
    del fr
    a, c = A.lay[(i, slug)]
    x = x * a + c
    if key == "s1":
        r0, r1 = A.bn_rows
        x[:, r0:r1] = x[:, r0:r1] * A.bn_a[:n] + A.bn_c[:n]
    v = pl["_v"]
    fa = v.abs().clamp(0, 1)
    return x * (1 - fa) + fa * (v < 0).float() * 255


def seg_pred(A: Assets, pl: dict, key: str) -> None:
    x = seg_frames(A, pl, key)
    pl["_c"][key] = TF.adaptive_avg_pool2d(x[:, None, S0:S1], (16, 17))[:, 0]   # отпечатки полосы 450–930
    pl["_r"][key] = TF.avg_pool2d(x[:, None], 2)[:, 0]                          # эталон сверки 1/8
    del x


def bits(cells: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Клетки (N,16,17) → прямые и зеркальные ±1 (N,256)."""
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return h.to(BDT) * 2 - 1, m.to(BDT) * 2 - 1


class Bank:
    """Прямые отпечатки уникальных кадров каждого ролика (+ номер ролика и вес), куски ≤ 64 МБ, half
    (как build_1632_ko_onestate.Bank)."""
    CH = 131072
    PCH = 32768                                           # сравнение кусками ~20 МБ (видеопамять ≤ 0,10, п. 19)

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.n = 0
        self.vid = np.zeros(0, np.int32)
        self.w = np.zeros(0, np.float32)
        self.names: list[str] = []
        self.index: dict[str, int] = {}

    def add(self, name: str, h01: np.ndarray, weight: float = 1.0) -> None:
        if name in self.index:
            return
        u, cnt = np.unique(np.asarray(h01, np.uint8), axis=0, return_counts=True)
        v = len(self.names)
        self.names.append(name)
        self.index[name] = v
        k = len(u)
        if self.n + k > len(self.buf):
            nb = torch.empty((max(int(len(self.buf) * 1.25), self.n + k), 256), dtype=BDT, device=GDEV)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            self.buf = nb
            HW.empty_cache()
        for i in range(0, k, self.CH):
            c = torch.from_numpy(u[i:i + self.CH].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.n += k
        self.vid = np.concatenate([self.vid, np.full(k, v, np.int32)])
        self.w = np.concatenate([self.w, cnt.astype(np.float32) * weight])

    def pairs(self, qd: torch.Tensor, qm: torch.Tensor, wq: np.ndarray, thr: int) -> tuple[int, set, str]:
        """Худшая пара (кадров кандидата, узнанных в ролике банка, + кадров ролика, узнанных в кандидате; прямые и
        зеркальные), строки кандидата из-за пар > ACC_MAX и имя худшего ролика банка."""
        n = self.n
        if not n:
            return 0, set(), ""
        lim = 256 - 2 * thr
        ii, jj = [], []
        with torch.no_grad():
            for i in range(0, n, self.PCH):
                b = self.buf[i:min(i + self.PCH, n)]
                m = ((qd @ b.T) >= lim) | ((qm @ b.T) >= lim)
                nz = m.nonzero()
                del m
                if len(nz):
                    if len(nz) > 200000:
                        return 10 ** 6, set(range(len(qd))), "?"
                    nz = nz.cpu().numpy()
                    ii.append(nz[:, 0])
                    jj.append(nz[:, 1] + i)
        if not ii:
            return 0, set(), ""
        ii, jj = np.concatenate(ii), np.concatenate(jj)
        vv = self.vid[jj]
        worst, rows, wname = 0, set(), ""
        for v in np.unique(vv):
            sel = vv == v
            ci, cj = np.unique(ii[sel]), np.unique(jj[sel])
            c = int(math.ceil(float(wq[ci].sum() + self.w[cj].sum()) - 1e-6))
            if c > worst:
                worst, wname = c, self.names[v]
            if c > ACC_MAX:
                rows |= set(ci.tolist())
        return worst, rows, wname


def load_old(bank: Bank) -> int:
    """Банк прошлых партий этого формата: korean_onestate_2 (400) + korean_onestate_2_b2 (400), каждый кадр."""
    if not OLD_KO2.exists():
        d = np.load(OLD_KO, allow_pickle=True)["d"].item()
        sel = {Path(k).name: np.packbits(np.asarray(v[0][:, 0], np.uint8), axis=1) for k, v in d.items()
               if "korean_onestate_2" in k}
        del d
        def _w(t):
            with open(t, "wb") as fh:
                np.savez(fh, d=np.array(sel, dtype=object))
        NODE.save_atomic(OLD_KO2, _w)
    d = np.load(OLD_KO2, allow_pickle=True)["d"].item()
    for k, v in d.items():
        bank.add("old:" + k, np.unpackbits(v, axis=1)[:, :256])
    return len(d)


def plan(A: Assets, seed: int, pair: int, snd: str) -> dict:
    rng = random.Random(seed)
    a, b = A.prs[pair]
    return dict(seed=seed, fseed=rng.randrange(10 ** 9), snd=snd, pair=pair, g3=a, g2=b,
                s3=roll_band(rng, A, a), s2=roll_band(rng, A, b), s1=roll_os(rng, A))


def converge(A: Assets, pl: dict, bank: Bank, ctx, rounds: int = 80) -> bool:
    """Прогноз → попарно с банком → меняем только совпавшие куски (4 неудачи подряд — другой исходник; всё совпадает
    3 круга подряд — новое поле света)."""
    rng = random.Random(pl["seed"] * 7 + 1)
    pl["_v"] = field_v(pl["fseed"])
    pl["_c"], pl["_r"] = {}, {}
    for k, _, _ in SEGS:
        seg_pred(A, pl, k)
    fails = {k: 0 for k, _, _ in SEGS}
    allbad = 0
    wq = np.ones(TOT, np.float32)
    for _ in range(rounds):
        qd, qm = bits(torch.cat([pl["_c"][k] for k, _, _ in SEGS]))
        with BANK_LOCK:
            if ctx is not None:
                ctx.sync(force=False)
            worst, rows, _wn = bank.pairs(qd, qm, wq, THR_PRED)
        del qd, qm
        if worst <= ACC_MAX:
            return True
        bad = [k for k, a, b in SEGS if any(a <= r < b for r in rows)] or [k for k, _, _ in SEGS]
        allbad = allbad + 1 if len(bad) == 3 else 0
        if allbad >= 3:
            pl["fseed"] = rng.randrange(10 ** 9)
            pl["_v"] = field_v(pl["fseed"])
            allbad = 0
            bad = [k for k, _, _ in SEGS]
            if ctx is not None:
                ctx.stat["field"] = ctx.stat.get("field", 0) + 1
        for k in bad:
            fails[k] += 1
            if ctx is not None:
                ctx.stat[k] = ctx.stat.get(k, 0) + 1
            sid = pl[k]["sid"] if fails[k] < 4 else None
            if fails[k] >= 4:
                fails[k] = 0
            pl[k] = roll_os(rng, A, sid) if k == "s1" else roll_band(rng, A, pl["g3"] if k == "s3" else pl["g2"], sid)
        for k in (bad if len(bad) < 3 else [k for k, _, _ in SEGS]):
            seg_pred(A, pl, k)
        if ctx is not None:
            ctx.stat["rounds"] = ctx.stat.get("rounds", 0) + 1
    return False


def pred_hash01(pl: dict) -> np.ndarray:
    cells = torch.cat([pl["_c"][k] for k, _, _ in SEGS])
    return (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1).cpu().numpy().astype(np.uint8)


# ───────────────────────── 3. сборка ─────────────────────────
def write_field(pl: dict, keep: Path) -> None:
    v = TF.interpolate(pl["_v"][None, None], size=(H, W), mode="bilinear", align_corners=False)[0, 0]
    rgba = torch.zeros((H, W, 4), dtype=torch.uint8, device=GDEV)
    rgba[..., :3] = ((v < 0).to(torch.uint8) * 255)[..., None]
    rgba[..., 3] = (v.abs().clamp(0, 1) * 255).round().to(torch.uint8)
    rgba.cpu().numpy().tofile(keep / "field.rgba")


def _cuvid_in(path: Path, crop: tuple, resize: tuple, ss: float) -> list:
    a = G.gpu_input(path, crop=crop, resize=resize, ss=ss)
    if HW.nvidia():                                       # меньше поверхностей распаковщика — меньше видеопамяти
        a = a[:-2] + ["-surfaces", "8"] + a[-2:]
    return a


def render(A: Assets, pl: dict, keep: Path, dest: Path) -> None:
    """Куски — cuvid crop/resize (правило ночи п. 17: сборка на NVIDIA), кадры в памяти; слои — обычный overlay; NVENC."""
    ins, fc = [], []
    for i, key in enumerate(("s3", "s2")):
        p = pl[key]
        bh = A.bh[p["sid"]]
        ins += _cuvid_in(PX / f"{p['sid']}.mp4", band_rect(A, p), (W, bh), max(0.0, (p["kf"] - 0.5) / FPS))
        fc.append(f"[{i}:v]fps={FPS},trim=end_frame={NF[i]},setpts=PTS-STARTPTS,setsar=1,split[fg{i}][s{i}];"
                  f"[s{i}]scale=192:108,crop=61:108,boxblur=6:2,eq=brightness=-0.12,scale={W}:{H}:flags=bilinear,"
                  f"setsar=1[bg{i}];[bg{i}][fg{i}]overlay=0:{BAND_Y}[c{i}]")
    p = pl["s1"]
    ins += _cuvid_in(PX / f"{p['sid']}.mp4", os_rect(A, p), (W, H), max(0.0, (p["kf"] - 0.5) / FPS))
    fc.append(f"[2:v]fps={FPS},trim=end_frame={NF[2]},setpts=PTS-STARTPTS,setsar=1[c2]")
    keys = [f"0_{pl['g3']}", f"1_{pl['g2']}", "2_onestate"]
    for k in keys:
        ins += ["-i", str(ASSET / f"layerc_{k}.png")]
    ins += ["-i", str(OLD_ASSET / "banner_small.mov")]
    ins += ["-f", "rawvideo", "-video_size", f"{W}x{H}", "-pixel_format", "rgba", "-framerate", str(FPS),
            "-i", str(keep / "field.rgba")]
    ins += ["-i", str(ASSET / f"snd_{pl['snd']}.wav")]
    for i, k in enumerate(keys):
        lx, ly = A.lxy[tuple(k.split("_", 1))]
        fc.append(f"[{3 + i}:v]loop=loop={NF[i] - 1}:size=1:start=0,setpts=N/{FPS}/TB,format=yuva420p[l{i}];"
                  f"[c{i}][l{i}]overlay={lx}:{ly}:format=yuv420[d{i}]")
    fc.append(f"[6:v]fps={FPS},setpts=PTS-STARTPTS,format=yuva420p[bn];"
              f"[d2][bn]overlay=(W-w)/2:{BANNER_Y}:eof_action=repeat:format=yuv420[e2];"
              f"[d0][d1][e2]concat=n=3:v=1:a=0,format=yuv420p[vc];"
              f"[7:v]format=yuva420p,loop=loop={TOT - 1}:size=1:start=0,settb=1/{FPS},setpts=N[fl];"
              f"[vc][fl]overlay=0:0:format=yuv420:shortest=1,format=yuv420p[v]")
    (keep / "g.txt").write_text(";".join(fc), encoding="utf-8")
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin", *ins, "-filter_complex_script", str(keep / "g.txt"),
           "-map", "[v]", "-map", "8:a", "-frames:v", str(TOT), "-t", f"{TOT / FPS}", *G.NVENC,
           "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(part)]
    with DEC.take(3), contextlib.ExitStack() as es:
        start_gate()
        es.enter_context(gpu_slot())
        for attempt in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            if r.returncode == 0:
                break
            if attempt == 1:
                part.unlink(missing_ok=True)
                (WORK / "fail").mkdir(parents=True, exist_ok=True)
                (WORK / "fail" / f"{dest.stem}.txt").write_text(subprocess.list2cmdline(cmd) + "\n\n" + r.stderr,
                                                               encoding="utf-8")
                raise RuntimeError(r.stderr[-800:])
            time.sleep(2)
    part.replace(dest)


# ───────────────────────── 4. проверка готового ─────────────────────────
def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка: серые 1/8 (сверка), RGB 54×96 (пустые/повторы/зелёное), полоса 450–930 → 17×16 (отпечатки —
    как core.uniq_fast.real_hash / check_uniq_allframes)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    with DEC.take(1), gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(path), "-filter_complex",
                        f"[0:v]split=2[a][c];[a]scale={W // 4}:{H // 4}:flags=area,split=2[a1][b];"
                        f"[a1]scale={W // 8}:{H // 8}:flags=area,format=gray[g];[b]scale=54:96,format=rgb24[r];"
                        f"[c]crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=17:16:flags=area,format=gray[h]",
                        "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                        "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    if not (g.exists() and r.exists() and h.exists()) or g.stat().st_size % ((H // 8) * (W // 8))             or r.stat().st_size % (96 * 54 * 3) or h.stat().st_size % (16 * 17):
        raise RuntimeError("распаковка проверки оборвалась")
    return (np.fromfile(g, np.uint8).reshape(-1, H // 8, W // 8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def frame_check(out: np.ndarray, ref: dict, A: Assets, pl: dict, margin: float = 1.0, junk: float = 30.0) -> tuple:
    """Каждый кадр готового = кадр плана (ближайший из ±3 своего куска; общий сдвиг куска на кадр — безвреден,
    скачок от него — флаг). Места без надписей: полоса №3/№2, низ кадра №1."""
    if len(out) != TOT:
        return [("кадров", len(out), TOT)], []
    flags, offs = [], []
    for k, a, b in SEGS:
        if k == "s1":
            r0, r1 = CHK8_OS
        else:
            r0, r1 = (BAND_Y + 20) // 8, (BAND_Y + A.bh[pl[k]["sid"]] - 28) // 8
        o = out[a:b, r0:r1]
        s = ref[k][:, r0:r1]
        n = b - a
        ds = [{dk: float(np.abs(o[j] - s[j + dk]).mean()) for dk in range(-3, 4) if 0 <= j + dk < n} for j in range(n)]
        g = min((-1, 0, 1), key=lambda dk: sum(d.get(dk, 1e3) for d in ds[3:n - 3]))
        offs.append(g)
        for j, d in enumerate(ds):
            if g not in d:
                continue
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((a + j, "мусор", round(d[best], 1)))
            elif best != g and d[g] - d[best] > margin:
                flags.append((a + j, best - g, round(d[g] - d[best], 2)))
    return flags, offs


def green_arr(rr: np.ndarray) -> list:
    """Пустые места кадра видеокарты (Y=U=V=0 → чистый зелёный ≈ 0,135,0) — только «чистый» зелёный декодера."""
    fr = rr.astype(np.int16)
    gm = (fr[..., 1] >= 120) & (fr[..., 1] <= 150) & (fr[..., 0] < 8) & (fr[..., 2] < 8)
    return [f"зелёное {i}" for i in np.nonzero(gm.mean((1, 2)) > 0.03)[0][:5]]


def hash01(H_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


# ───────────────────────── партия ─────────────────────────
_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](f"1669 KO top-3: {stage}", done, total)


def out_dir(tag: str) -> Path:
    return ROOT / "output" / f"{ID}_{NAME}_STATEDQVH_{tag.upper()}_200"          # промокод в имени папки (юзер 23.11)


def out_name(tag: str, i: int) -> str:
    return f"{NAME}_{tag}_{i:04d}_{ID}.mp4"


def pair_of(i: int) -> int:
    return (i - 1) % 8


def snd_of(tag: str, i: int) -> str:
    return f"{tag}{(i - 1) // 8 % 4 + 1}"                 # в паре звуки идут по кругу; всего по 50 на звук


class Ctx:
    def __init__(self, A: Assets, bank: Bank, test: bool):
        self.A, self.bank, self.test = A, bank, test
        self.done = 0
        self.stat: dict = dict(bad=0, fr=0, real=0, no_conv=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0
        self.worst: list = []

    def sync(self, force: bool = True) -> None:
        """Ролики, принятые соседними процессами и другой машиной (acc/*.npy) → банк."""
        if self.test or not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        for f in ACC.glob("*.npy"):
            if f.name not in self.bank.index:
                try:
                    u = np.unpackbits(np.load(f), axis=1)[:, :256]
                    self.bank.add(f.name, u[: len(u) // 2])
                except (OSError, ValueError):
                    pass


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def build_one(ctx: Ctx, tag: str, i: int, dest: Path, pair: int, snd: str) -> str:
    A = ctx.A
    keep = JOBS_DIR / f"{tag}_{i:04d}"
    base = {"tt": 1, "yt": 2, "test": 3}[tag]
    for att in range(12):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        seed = (base * 100000 + i) * 100 + att + int(os.environ.get("K69_SEED", "0")) * 7919
        pl = plan(A, seed, pair, snd)
        vram_wait("прогноз")
        t0 = time.time()
        with GPU_SEM, torch.no_grad():
            ok = converge(A, pl, ctx.bank, ctx)
            if ok:
                write_field(pl, keep)
                ref = {k: pl["_r"][k].cpu().numpy() for k, _, _ in SEGS}
            for k_ in ("_c", "_r", "_v"):
                pl.pop(k_, None)
        HW.empty_cache()
        if not ok:
            with ctx.lock:
                ctx.stat["no_conv"] += 1
            print(f"  {dest.name} попытка {att}: прогноз не сошёлся", flush=True)
            continue
        tmp = keep / "out.mp4"
        t1 = time.time()
        try:
            render(A, pl, keep, tmp)
        except Exception as e:                            # noqa: BLE001
            print(f"  {dest.name} попытка {att}: ffmpeg {str(e)[-300:]}", flush=True)
            continue
        t2 = time.time()
        try:                                              # п. 19: сторож может закрыть ffmpeg — новая попытка
            G_, R_, H_ = decode_checks(tmp, keep)
        except Exception as e:                            # noqa: BLE001
            print(f"  {dest.name} попытка {att}: проверка не распаковалась ({str(e)[-200:]})", flush=True)
            continue
        bad = G.bad_frames_arr(R_) + green_arr(R_)
        fr, offs = frame_check(G_, ref, A, pl)
        if bad or fr:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {dest.name} попытка {att}: брак {bad[:4]} сверка {len(fr)} {fr[:4]} сдвиги {offs}", flush=True)
            continue
        hd, hm = hash01(H_)
        u, inv, cnt = np.unique(hd, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        first = np.zeros(len(u), np.int64)
        first[inv[::-1]] = np.arange(len(inv))[::-1]
        qd = torch.from_numpy(u.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        qm = torch.from_numpy(hm[first].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = Path(str(dest) + f".part_{NODE.HOST}")
        shutil.move(str(tmp), str(part))
        with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, \
                (NODE.shared_lock(ACC / ".bank.lock") if not ctx.test else contextlib.nullcontext()):
            ctx.sync()
            worst, _rows, wname = ctx.bank.pairs(qd, qm, cnt.astype(np.float32), THR)
            if worst > ACC_MAX:
                with ctx.lock:
                    ctx.stat["real"] += 1
                print(f"  {dest.name} попытка {att}: готовый похож (пара {worst} кадров с {wname})", flush=True)
                part.unlink(missing_ok=True)
                continue
            os.replace(part, dest)
            if not ctx.test:
                ACC.mkdir(parents=True, exist_ok=True)
                NODE.save_atomic(ACC / f"{dest.name}.npy",
                                 lambda t: _save_npy(t, np.packbits(np.concatenate([hd, hm]).astype(bool), axis=1)))
                ctx.bank.add(f"{dest.name}.npy", hd)
            else:
                ctx.bank.add(f"test:{dest.name}", hd)
        del qd, qm
        HW.empty_cache()                                  # п. 19: после каждого ролика
        pj = {k: v for k, v in pl.items() if not k.startswith("_")}
        pj.update(host=NODE.HOST, worst=worst, worst_with=wname, offs=offs, att=att,
                  bh=[A.bh[pl["s3"]["sid"]], A.bh[pl["s2"]["sid"]]])
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{dest.stem}.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
        if not ctx.test:
            shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
            ctx.worst.append(worst)
        return (f"{dest.name} ({pl['g3']}/{pl['g2']}, {pl['snd']}, попытка {att}, пара ≤ {worst} кадров, "
                f"сдвиги {offs}, {NODE.HOST}; прогноз {t1 - t0:.0f} с, сборка {t2 - t1:.0f} с, "
                f"проверка {time.time() - t2:.0f} с)")
    raise RuntimeError(f"{dest.name}: попытки кончились без приёмки")


def qa_sheet(path: Path, pl: dict, A: Assets, dest: Path) -> None:
    """QA: 6 кадров (№3, №2, №1) + безопасная рамка, полоса отпечатков; ниже — кадр каждые 0,5 с."""
    def grab(t: float, w: int, h: int) -> Image.Image:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-vf",
                              f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        return Image.frombuffer("RGB", (w, h), raw)
    big = []
    for t in (0.2, 2.8, 3.2, 5.8, 6.3, 10.8):
        im = draw_overlay(grab(t, W, H))
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, STRIP[0], W - 1, STRIP[1]), outline=(0, 160, 255), width=3)
        dr.text((20, 1560), f"{t:.1f} s", fill=(255, 255, 0), font=ImageFont.truetype("arialbd.ttf", 60))
        big.append(im.resize((360, 640)))
    small = [grab(t, 135, 240) for t in np.arange(0.0, TOT / FPS - 0.05, 0.5)]
    cols = 11
    rows = (len(small) + cols - 1) // cols
    sh = Image.new("RGB", (max(360 * 6, 135 * cols), 640 + 240 * rows + 40), "white")
    for k, q in enumerate(big):
        sh.paste(q, (k * 360, 0))
    for k, q in enumerate(small):
        sh.paste(q, ((k % cols) * 135, 640 + (k // cols) * 240))
    dr = ImageDraw.Draw(sh)
    dr.text((10, sh.height - 36), f"{path.name}  {pl['g3']} / {pl['g2']} / OneState {pl['s1']['sid']}  звук {pl['snd']}  "
            f"полосы {A.bh[pl['s3']['sid']]}/{A.bh[pl['s2']['sid']]}", fill=(0, 0, 0),
            font=ImageFont.truetype("arial.ttf", 24))
    sh.save(dest, quality=86)


def capacity(A: Assets, bank: Bank, n: int) -> None:
    """Прогноз всей партии без сборки: n роликов (пары по кругу), принятые прогнозы — в банк."""
    t0, fails = time.time(), 0

    class _C:
        lock = threading.Lock()
        stat: dict = {}

        def sync(self, force=True):
            pass
    c = _C()
    per = {}
    for i in range(1, n + 1):
        pr = pair_of(i)
        pl = plan(A, 900000 + i, pr, "tt1")
        r0 = c.stat.get("rounds", 0)
        with torch.no_grad():
            ok = converge(A, pl, bank, c)
            if ok:
                bank.add(f"cap:{i}", pred_hash01(pl))
            else:
                fails += 1
        per.setdefault(pr, []).append(c.stat.get("rounds", 0) - r0 if ok else -1)
        for k_ in ("_c", "_r", "_v"):
            pl.pop(k_, None)
        if i % 25 == 0:
            HW.empty_cache()
            print(f"  ёмкость: {i}/{n}, не сошлось {fails}, перебор {c.stat}, {time.time() - t0:.0f} с", flush=True)
    print(f"ёмкость: {n} роликов, не сошлось {fails}, перебор {c.stat}, {time.time() - t0:.0f} с", flush=True)
    for pr, v in sorted(per.items()):
        print(f"  пара {pr} {A.prs[pr]}: кругов {v}", flush=True)


BATCH_LOCK = NIGHT / "batch.lock"


@contextlib.contextmanager
def night_lock():
    """Замок полной партии на ПК (видеокарта общая на ночь): mkdir атомарно, занят — ждать (проверка раз в 60 с)."""
    t0 = time.time()
    while True:
        try:
            BATCH_LOCK.mkdir()
            break
        except FileExistsError:
            try:
                who = (BATCH_LOCK / "owner.txt").read_text(encoding="utf-8").strip()
            except OSError:
                who = "?"
            prog(f"жду замок партии (занят: {who}), {(time.time() - t0) / 60:.0f} мин")
            print(f"  замок партии занят ({who}) — жду", flush=True)
            time.sleep(60)
    (BATCH_LOCK / "owner.txt").write_text(f"1669 KO top-3 (build_1669_ko_top3.py, pid {os.getpid()}, "
                                          f"{time.strftime('%H:%M')})", encoding="utf-8")
    try:
        yield
    finally:
        shutil.rmtree(BATCH_LOCK, ignore_errors=True)


def final_check() -> int:
    """Итог: отпечатки каждого кадра из acc/*.npy → check_uniq_allframes (новые × новые + против кэша прошлых) и
    попарно новые × 800 korean_onestate_2 (как приёмка)."""
    dirs = [out_dir("tt"), out_dir("yt")]
    files = [f.resolve() for d in dirs for f in sorted(d.glob("*.mp4"))]
    print({d.name: len(list(d.glob("*.mp4"))) for d in dirs}, "всего", len(files), flush=True)
    hc, miss = {}, []
    for f in files:
        a = ACC / f"{f.name}.npy"
        if not a.exists():
            miss.append(f.name)
            continue
        u = np.unpackbits(np.load(a), axis=1)[:, :256]
        n = len(u) // 2
        hc[str(f)] = (np.stack([u[:n], u[n:]], 1).astype(np.float16), f.stat().st_mtime)
    print("без отпечатка (будут распакованы):", miss, flush=True)
    hcf = WORK / "final_hash30.npz"
    np.savez(hcf, d=np.array(hc, dtype=object))
    subprocess.run([sys.executable, str(ROOT / "check_uniq_allframes.py"), *map(str, dirs), "--strip", "450", "930",
                    "--hash-cache", str(hcf), "--refs-cache", str(WORK / "refs_ko2_800.npz"), "--pairs-out", str(WORK / "final_pairs.json")])
    bank = Bank(cap=300000)
    n_old = load_old(bank)
    worst_all, bad = 0, []
    for f in files:
        h = hc[str(f)][0] if str(f) in hc else None
        if h is None:
            continue
        hd, hm = h[:, 0].astype(np.uint8), h[:, 1].astype(np.uint8)
        u, inv, cnt = np.unique(hd, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        first = np.zeros(len(u), np.int64)
        first[inv[::-1]] = np.arange(len(inv))[::-1]
        qd = torch.from_numpy(u.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        qm = torch.from_numpy(hm[first].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        w, _r, wn = bank.pairs(qd, qm, cnt.astype(np.float32), THR)
        if w > worst_all:
            worst_all = w
        if w > ACC_MAX:
            bad.append((f.name, w, wn))
    res = dict(old_videos=n_old, new_videos=len(files), worst_pair_vs_old_frames=worst_all,
               worst_pct=round(100 * worst_all / TOT, 2), over=bad)
    (WORK / "final_vs_old.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("новые × 800 korean_onestate_2:", res, flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--test-from", type=int, default=1)
    ap.add_argument("--capacity", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--no-lock", action="store_true", help="партия без замка ночи (только если замок уже взят)")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--torch-cpu", action="store_true", help="прогноз и банк на процессоре (ноутбук)")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    full_pc = False                                      # п. 17 (22:45): замки партий больше не нужны
    with (night_lock() if full_pc else contextlib.nullcontext()):   # замок — до того, как занять видеопамять
        if GDEV == "cuda":                                # правило ночи п. 14: ≤ ~1,1 ГБ видеопамяти на процесс
            torch.cuda.set_per_process_memory_fraction(float(os.environ.get("K69_VRAM_FRAC", "0.10")))   # п. 19
        if a.final:
            return final_check()
        return run_main(a)


def run_main(a) -> int:
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}", flush=True)
    t0 = time.time()
    prog("подготовка: заготовки", 0, None)
    meta = prep()
    attach_shake(meta)                                    # 23.11: окна с дрожью/туда-обратно/стоп-кадрами не берём
    prs = pairs()
    lxy = make_assets(prs) if not NODE.REMOTE else {tuple(k.split("_", 1)): v for k, v in json.loads(
        (ASSET / "layers.json").read_text(encoding="utf-8")).items()}
    A = Assets(meta, prs, lxy)
    need = {s for p in prs for s in p}
    miss = [s for s in need if s not in A.pool]
    print(f"заготовок {len(meta)}; кусков по играм "
          f"{ {k: (len(v), sum(len(A.ok[s]) for s in v)) for k, v in sorted(A.pool.items())} } ({time.time() - t0:.0f} с)",
          flush=True)
    if a.prep:
        if miss:
            print(f"НЕТ кусков для игр: {miss}", flush=True)
        return 0
    bank = Bank(cap=420000)
    prog("подготовка: банк прошлых партий", 0, None)
    print(f"банк прошлых: korean_onestate_2 + b2 {load_old(bank)} роликов, строк {bank.n} ({time.time() - t0:.0f} с)",
          flush=True)
    HW.empty_cache()
    if a.capacity:
        capacity(A, bank, a.capacity)
        return 0
    ctx = Ctx(A, bank, bool(a.test))
    if a.test:
        out = WORK / "test"
        out.mkdir(parents=True, exist_ok=True)
        jobs = [("test", k) for k in range(a.test_from, a.test_from + a.test)
                if not set(prs[pair_of(k)]) & set(miss)]          # тесты — только пары, для которых есть куски
    else:
        jobs = [(t, k) for k in range(1, max(a.tt, a.yt) + 1) for t in ("tt", "yt") if k <= (a.tt if t == "tt" else a.yt)]
        ctx.sync()
        print(f"в банке с принятыми: {bank.n} строк, роликов {len(bank.names)}", flush=True)
    if miss and any(pair_of(k) in [i for i, p in enumerate(prs) if set(p) & set(miss)] for _t, k in jobs):
        raise SystemExit(f"нет кусков для игр {miss} — заменить пару (WORK/pairs.json)")
    total = len(jobs)
    if a.test:
        shutil.rmtree(WORK / "claims" / "test", ignore_errors=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else "batch"))
    errors: list = []
    t_build = time.time()
    last_ec = [time.time()]

    def spec(tag: str, k: int) -> tuple[str, Path, int, str]:
        if tag == "test":
            tg = "tt" if k % 2 else "yt"
            return "test", WORK / "test" / f"{NAME}_test{k:02d}_{tg}_{ID}.mp4", pair_of(k), snd_of(tg, k)
        return tag, out_dir(tag) / out_name(tag, k), pair_of(k), snd_of(tag, k)

    def claimed(tag: str, k: int):
        key = f"{tag}_{k:04d}"
        tg, dest, pr, snd = spec(tag, k)
        if not a.test and dest.exists() and (ACC / f"{dest.name}.npy").exists():
            return None
        if not claims.take(key):
            return None
        try:
            msg = build_one(ctx, tg, k, dest, pr, snd)
            claims.done(key)
            if a.test:
                pl = json.loads((WORK / "plans" / f"{dest.stem}.json").read_text(encoding="utf-8"))
                qa_sheet(dest, pl, A, dest.with_name(f"_qa_{dest.stem}.jpg"))
            return msg
        except BaseException:
            claims.drop(key)
            raise

    def run_all() -> None:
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
                        print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин  "
                              f"{ctx.stat}", flush=True)
                    except Exception as e:  # noqa: BLE001
                        tries[j] = tries.get(j, 0) + 1
                        if tries[j] >= 2:
                            errors.append((j, repr(e)))
                        print(f"  ОШИБКА {j}: {e}\n{traceback.format_exc()[-800:]}", flush=True)
                    prog(f"сборка + проверка каждого кадра {ctx.stat}", ctx.done, total)
                    if time.time() - last_ec[0] > 10:
                        HW.empty_cache()
                        last_ec[0] = time.time()
            left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:04d}") and tries.get(j, 0) < 2]
            if left and all(claims.busy_elsewhere(f"{t}_{k:04d}") for t, k in left):
                prog(f"жду соседа: {len(left)} роликов собирает другая машина", ctx.done, total)
                time.sleep(15)

    run_all()
    prog("готово", ctx.done, total)
    print(f"ГОТОВО ({NODE.HOST}): {ctx.done} из {total}, ошибок {len(errors)}, худшая пара при приёмке "
          f"{max(ctx.worst or [0])} кадров, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    for e in errors:
        print("  ", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
