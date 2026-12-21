#!/usr/bin/env python3
"""Общий сборщик Vibe City POV (pt-BR) для 1833 / 1989 / 1990 (марафон 27→28.11, ТЗ output/_work/marathon_1128/TZ_ALL.md).

Формула 1835 (build_1835_vibecity.py): чёрный 1080×1920, окно игры 1:1 1080×1080 (верх y 420–480), тайтл pt-BR на
чёрном над окном (TikTok Sans Black, эмодзи Apple), плашка промокода «выпрыгивает» на 7–8 с ПОВЕРХ идущего видео
(без стоп-кадра и затемнения), звук игры + одобренная забавная музыка, громкость −14 LUFS (loudnorm).
Проект задаёт свой Cfg: тексты ТЗ (дословно, переносы — по смыслу), пулы моментов на каждый текст, режим монтажа,
стиль тайтла, цвет/место плашки.

Режимы монтажа (у каждого проекта свой — «немного другой концепт» от 1835/1693/1670):
  montage — 2–3 разных момента подряд (1833: жизнь банды);
  single  — один момент целиком + «удар» зумом (jump-cut punch-in) в середине, время идёт непрерывно (1989);
  pair    — завязка по тексту (покупка/тюнинг/колонна) → развязка (авария/дрифт) (1990).

Моменты: заготовки машин 1693 (downloads/night_1122/1693_proxy_v2, 1724×1180 30 к/с со звуком игры) + новые заготовки
из записей Vibe City (downloads/vc_pov/proxy, тот же формат; --prep режет их из исходников 2556×1180 59,94 к/с).
Рецепт видеокарты (CLAUDE.md): h264_cuvid -crop -resize → кадры в памяти → trim/concat/overlay обычными фильтрами →
NVENC. Уникализация выключена (по умолчанию): разнообразие — момент, окно, зум ≤ 1,35, тайминг, стиль тайтла.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("GPU_STAGGER", "1")
os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (TikTok Sans Black + эмодзи Apple + звук)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WIN = 1080
PW, PH = 1724, 1180                                          # заготовка: полоса по x полной высоты записи
CARS = ROOT / "downloads" / "night_1122" / "1693_proxy_v2"
PXD = ROOT / "downloads" / "vc_pov" / "proxy"
SRC_DIRS = [ROOT / "downloads" / "night_1122" / "1693_src", ROOT / "downloads" / "vibecity" / "src"]
MUSIC = [ROOT / "downloads" / "matryoshka" / "music_funny" / f
         for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3")]
ZMAX = 1.35
# статичные/меню-моменты — не дольше (с): «без сознания», звонок босса, меню автосалона и тюнинга
CAP = {"r_ko": 3.5, "m_ko": 3.5, "g_call": 6.0, "shop_menu": 6.0, "cu_wrap": 6.5, "cu_wrap2": 6.5}
YELLOW = (255, 224, 0)

# Новые моменты из записей (глазами по листам 4 с, 27.11): id → (запись, t0, t1, центр действия по x в долях 2556).
# Заготовка = [t0, t1] 30 к/с, полоса 1724 px вокруг центра, звук игры. Без рекламы «Oferta Especial», карты, меню,
# чёрных загрузок и шторки iOS «Game Overlay» (листы 1 к/с, 27.11).
RB, GM, MF, IP, PC, RN, SH_, HM = ("Vibe City_house_robbery_gone_wrong.mp4", "Vibe City_gang_1st_mission.mp4",
                                   "Vibe City_mafia_house.mp4", "Vibe City_in_police.mp4", "Vibe City_police_car_chase.mp4",
                                   "Vibe City_randome_1.mp4", "Vibe City_clothes_change_car_shopping.mp4", "Vibe City_home.mp4")
NEW: dict[str, tuple[str, float, float, float]] = {
    # ограбление «пошло не так»: из ламбо в дом → тёмная квартира → побег → трасса → разборка с LA MAFIA → без сознания → больница
    "r_enter": (RB, 44.0, 50.8, .5), "r_search": (RB, 56.0, 95.0, .5), "r_escape": (RB, 99.0, 127.0, .5),
    "r_stop": (RB, 127.0, 156.0, .5), "r_mafia": (RB, 156.0, 211.0, .5), "r_ko": (RB, 210.0, 222.5, .5),
    "r_hosp": (RB, 244.0, 280.4, .5),
    # первая миссия банды: звонок босса, бег к ламбо и разгон, дым из тачки, квартира, езда по территориям банд
    "g_call": (GM, 134.0, 150.0, .5), "g_lambo": (GM, 158.0, 187.0, .5), "g_smoke": (GM, 300.0, 322.0, .5),
    "g_apart": (GM, 497.0, 540.0, .5), "g_terr": (GM, 694.0, 738.0, .5),
    # дом мафии, улица + ламбо, «Você está inconsciente»
    "m_house": (MF, 4.0, 13.6, .5), "m_house2": (MF, 19.2, 28.0, .5), "m_street": (MF, 76.5, 110.0, .5),
    "m_ko": (MF, 110.5, 127.3, .5),
    # участок полиции (сотрудники, секретарь) и погоня копов
    "p_station": (IP, 11.0, 64.0, .5), "p_station2": (IP, 64.0, 102.0, .5),
    "pol_a": (PC, 106.0, 130.0, .5), "pol_b": (PC, 184.0, 224.0, .5),
    # случайное: туннель с розовым джипом на рельсах, мопед и падения, лестница; чужой дом, мопед в кусты
    "rnd_tunnel": (RN, 0.5, 30.0, .5), "rnd_scoot": (RN, 34.0, 62.0, .5), "rnd_scoot2": (RN, 62.0, 100.0, .5),
    "rnd_stairs": (RN, 159.5, 176.0, .5),
    "h_scoot": (HM, 0.5, 30.0, .5), "h_house": (HM, 35.0, 80.0, .5),
    # автосалон: проход между машинами и меню выбора машины (цвета/цены)
    "shop_walk": (SH_, 272.0, 299.0, .5), "shop_menu": (SH_, 299.0, 323.3, .5),
}

# Заготовки машин 1693 v2 (id = имя файла): категории для пулов
CAR_CRASH = ["rr_flip", "pc_crash4", "g_fence", "hr_barrier", "c3_climb", "c3_ram", "c3_push", "pc_ram1", "pc_ram2",
             "pc_ram3", "pc_post", "pc_box", "rr_hit", "hr_runover", "hr_stuck", "c3_stack"]
CAR_DRIFT = ["cl_drift1", "cl_drift2", "rr_donut", "rr_spin1", "pc_donut", "pc_drift", "pc_drift2", "rr_slide",
             "rr_smoke", "pc_spin", "rr_swerve", "rr_burn"]
CAR_SHOW = ["rr_show", "tu_neon", "dt_flames", "rr_flame", "ra_park", "g_smoke"]
CAR_TUNE = ["cu_wrap", "cu_wrap2", "tu_neon", "rr_flame", "dt_flames"]
CAR_CONVOY = ["c3_start", "c3_stack", "c3_push", "pc_cops", "pc_chase", "pc_block", "pc_pin"]
CAR_PARK = ["ra_park", "dt_park", "cl_plaza", "hr_stuck"]


@dataclass
class Text:
    lines: list[str]                                         # дословно ТЗ, разбито по смыслу
    stages: list[list[str]]                                  # моменты по смыслу: этапы сюжета (montage/pair) или пул
    group: str = ""

    @property
    def all(self) -> list[str]:
        return list(dict.fromkeys(m for st in self.stages for m in st))


@dataclass
class Cfg:
    id: str
    code: str
    n: int                                                   # объём на площадку (в имени папки)
    texts: list[Text]
    mode: str                                                # montage | single | pair
    dur: tuple[float, float]
    styles: list[str]                                        # стили тайтла: plate_white | plate_yellow | stroke_white |
                                                             # stroke_yellow | shadow_white
    pill_bg: tuple
    pill_fg: tuple
    pill_pos: str                                            # top | bottom (окна)
    promo_t: tuple[float, float] = (7.0, 7.6)
    promo_len: float = 1.5
    px: tuple[int, ...] = (78, 84, 90)
    wys: tuple[int, ...] = (420, 440, 460)

    @property
    def work(self) -> Path:
        return ROOT / "output" / "_work" / self.id

    @property
    def tests(self) -> Path:
        return ROOT / "output" / "_work" / "marathon_1128" / "tests" / self.id

    def folder(self, plat: str) -> str:
        return f"{self.id}_vibecity_{self.code}_{plat}_{self.n}"


# ---------------- заготовки ----------------
def _src(name: str) -> Path:
    for d in SRC_DIRS:
        if (d / name).exists():
            return d / name
    raise FileNotFoundError(name)


def prep(ids=None, threads: int = 3) -> None:
    """Новые заготовки 1724×1180 30 к/с (видеокарта: распаковка + NVENC), со звуком игры."""
    PXD.mkdir(parents=True, exist_ok=True)
    todo = [k for k in (ids or NEW) if k in NEW and not (PXD / f"{k}.mp4").exists()]

    def one(k):
        src, t0, t1, xc = NEW[k]
        x0 = int(min(max(xc * 2556 - PW / 2, 0), 2556 - PW)) // 2 * 2
        tmp = PXD / f"{k}.{os.getpid()}.part.mp4"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-hwaccel", "cuda",
                            "-i", str(_src(src)), "-vf", f"fps={FPS},crop={PW}:{PH}:{x0}:0", "-c:v", "h264_nvenc",
                            "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "15", "-bf", "0", "-c:a", "aac",
                            "-b:a", "256k", "-ar", str(SR), "-map_metadata", "-1", str(tmp)], capture_output=True, text=True)
        if r.returncode:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"{k}: {r.stderr[-600:]}")
        os.replace(tmp, PXD / f"{k}.mp4")
        return k
    with ThreadPoolExecutor(threads) as ex:
        for k in ex.map(one, todo):
            print("  заготовка", k, flush=True)
    _DUR.clear()
    cj = ROOT / "output" / "_work" / "vc_pov_clips.json"
    if todo and cj.exists():                                 # длительности перерезанных заготовок — заново
        d = {k: v for k, v in json.loads(cj.read_text()).items() if k not in todo}
        cj.write_text(json.dumps(d))


def clip_path(mid: str) -> Path:
    p = CARS / f"{mid}.mp4"
    return p if p.exists() else PXD / f"{mid}.mp4"


_DUR: dict = {}


def clip_dur(mid: str) -> float:
    if not _DUR:
        p = ROOT / "output" / "_work" / "vc_pov_clips.json"
        if p.exists():
            _DUR.update(json.loads(p.read_text()))
    if mid not in _DUR:
        f = clip_path(mid)
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                 capture_output=True, text=True).stdout)
        _DUR[mid] = round(d, 3)
        p = ROOT / "output" / "_work" / "vc_pov_clips.json"
        try:
            tmp = p.with_suffix(f".{os.getpid()}_{random.randrange(10 ** 6)}.json")
            tmp.write_text(json.dumps(_DUR))
            os.replace(tmp, p)
        except OSError:
            pass
    return _DUR[mid]


def _replace(tmp: Path, dest: Path) -> None:
    """Замена файла, безопасная к гонке ПК/ноутбука (на Windows цель может быть открыта другим процессом)."""
    for k in range(6):
        try:
            os.replace(tmp, dest)
            return
        except PermissionError:
            if dest.exists() and k >= 2:                    # другой уже положил такой же файл
                tmp.unlink(missing_ok=True)
                return
            time.sleep(0.3 * (k + 1))
    tmp.unlink(missing_ok=True)


# ---------------- слои ----------------
def _layers(c: Cfg) -> Path:
    d = c.work / "layers"
    d.mkdir(parents=True, exist_ok=True)
    return d


TOP, WY_MAX = 205, 540                                       # верх рамки 9:16; окно ниже — только под длинный тайтл


def _metrics(lines: list[str], px: int, plate: bool) -> tuple:
    f = I.font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.15)
    th = adv * (len(lines) - 1) + asc + desc
    tw = max(I.line_w(f, ln) for ln in lines)
    padx, pady = round(px * 0.45), round(px * 0.3)
    return f, asc, adv, th, tw, padx, pady, th + (2 * pady if plate else 12)


def title_fit(c: Cfg, ti: int, px: int, style: str) -> tuple[int, int]:
    """Размер после подгонки по ширине (текст на плашке ≤ 720, без плашки ≤ 780) и нужный верх окна."""
    lines, plate = c.texts[ti].lines, style.startswith("plate")
    while px > 40 and _metrics(lines, px, plate)[4] > (720 if plate else 780):
        px -= 2
    return px, TOP + _metrics(lines, px, plate)[7] + 26


def _save_layer(img: Image.Image, p: Path, meta: dict) -> None:
    tag = f".{os.getpid()}_{random.randrange(10 ** 6)}"
    tmp, mt = p.with_name(p.name + tag + ".png"), p.with_suffix(tag + ".json")
    img.save(tmp, compress_level=1)
    mt.write_text(json.dumps(meta))
    _replace(mt, p.with_suffix(".json"))                      # сначала описание, потом сам слой
    _replace(tmp, p)


def _title_px(c: Cfg, ti: int, px: int, style: str, wy: int) -> int:
    lines, plate = c.texts[ti].lines, style.startswith("plate")
    px = title_fit(c, ti, px, style)[0]
    while px > 40 and _metrics(lines, px, plate)[7] > wy - 24 - TOP:
        px -= 2
    return px


def title_png(c: Cfg, ti: int, px: int, style: str, wy: int) -> tuple[Path, int]:
    """Тайтл на чёрном над окном: блок по центру полосы y 205…wy−24, переносы — как в Cfg (по смыслу).
    Слой — только сам блок (обрезан), место по y считается здесь; рамка безопасной зоны проверяется на месте."""
    lines, plate = c.texts[ti].lines, style.startswith("plate")
    px = _title_px(c, ti, px, style, wy)
    f, asc, adv, th, tw, padx, pady, hh = _metrics(lines, px, plate)
    p = _layers(c) / f"t_{hashlib.md5(f'{c.id}|v3|{ti}|{px}|{style}'.encode()).hexdigest()[:12]}.png"
    if not (p.exists() and p.with_suffix(".json").exists()):
        M = 40
        CH = hh + 2 * M
        y0 = M + (pady if plate else 6)
        img = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
        if plate:
            bg = (255, 255, 255, 255) if style == "plate_white" else YELLOW + (255,)
            box = (round(W / 2 - tw / 2 - padx), y0 - pady, round(W / 2 + tw / 2 + padx), y0 + th + pady)
            ImageDraw.Draw(img).rounded_rectangle(box, radius=round(px * 0.42), fill=bg)
            for i, ln in enumerate(lines):
                I.draw_line(img, W / 2, y0 + i * adv + asc - round(px * 0.04), ln, f, (14, 14, 14, 255))
        elif style == "shadow_white":
            sh = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
            for i, ln in enumerate(lines):
                I.draw_line(sh, W / 2 + 4, y0 + i * adv + asc + 5, ln, f, (0, 0, 0, 170))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
            for i, ln in enumerate(lines):
                I.draw_line(img, W / 2, y0 + i * adv + asc, ln, f, (255, 255, 255, 255))
        else:                                                # stroke_white / stroke_yellow: обводка чёрным
            col = (255, 255, 255, 255) if style == "stroke_white" else YELLOW + (255,)
            txt = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
            for i, ln in enumerate(lines):
                I.draw_line(txt, W / 2, y0 + i * adv + asc, ln, f, col)
            ring = txt.getchannel("A").filter(ImageFilter.MaxFilter(2 * max(4, px // 12) + 1))
            stroke = Image.new("RGBA", (W, CH), (0, 0, 0, 255))
            stroke.putalpha(ring)
            img.alpha_composite(stroke)
            img.alpha_composite(txt)
        bb = img.getchannel("A").point(lambda a_: 255 if a_ > 10 else 0).getbbox()
        _save_layer(img.crop((0, bb[1], W, bb[3])), p, dict(off=bb[1] - M, x0=bb[0], x1=bb[2], h=bb[3] - bb[1]))
    m = json.loads(p.with_suffix(".json").read_text())
    y = TOP + (wy - 24 - TOP - hh) // 2 + m["off"]
    if bad := check_box(W, H, (m["x0"], y, m["x1"], y + m["h"])):
        raise SystemExit(f"{c.id}: тайтл вне безопасной зоны: {lines} {bad}")
    if y + m["h"] > wy - 8:
        raise SystemExit(f"{c.id}: тайтл заходит на окно: {lines} y {y}+{m['h']} wy {wy}")
    return p, y


PILL_SC = (0.55, 0.8, 1.06, 1.1, 1.0)                        # «выпрыгивание» за 5 кадров


def pill_cy(c: Cfg, wy: int) -> int:
    return wy + 150 if c.pill_pos == "top" else wy + WIN - 160


def promo_pngs(c: Cfg, wy: int) -> list[tuple[Path, int]]:
    """Плашка «<КОД> · Código na descrição 👇» — 5 кадров «выпрыгивания» (обрезанные слои + y на кадре),
    внутри рамки 9:16 (x 140–940, y ≤ 1540) — проверка на месте."""
    out = []
    cy = pill_cy(c, wy)
    for sc in PILL_SC:
        p = _layers(c) / f"promo_v3_{sc:.2f}.png"
        if not (p.exists() and p.with_suffix(".json").exists()):
            txt = f"{c.code} · Código na descrição 👇"
            px = round(44 * sc)
            while True:
                f = I.font(px)
                tw = I.line_w(f, txt)
                padx, pady = round(px * 0.55), round(px * 0.38)
                bw, bh = round(tw + 2 * padx), round(px + 2 * pady)
                if bw <= 740 * min(1.0, sc) or px < 20:
                    break
                px -= 1
            CH, cy0 = 200, 100
            img = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
            cx = W // 2
            sh = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((cx - bw // 2, cy0 - bh // 2 + 6, cx + bw // 2, cy0 + bh // 2 + 6),
                                                 radius=bh // 2, fill=(0, 0, 0, 120))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
            ImageDraw.Draw(img).rounded_rectangle((cx - bw // 2, cy0 - bh // 2, cx + bw // 2, cy0 + bh // 2),
                                                  radius=bh // 2, fill=tuple(c.pill_bg) + (255,))
            I.draw_line(img, cx, cy0 + round(px * 0.36), txt, f, tuple(c.pill_fg) + (255,))
            bb = img.getchannel("A").point(lambda a_: 255 if a_ > 10 else 0).getbbox()
            _save_layer(img.crop((0, bb[1], W, bb[3])), p, dict(off=bb[1] - cy0, x0=bb[0], x1=bb[2], h=bb[3] - bb[1]))
        m = json.loads(p.with_suffix(".json").read_text())
        y = cy + m["off"]
        if sc == 1.0 and (bad := check_box(W, H, (m["x0"], y, m["x1"], y + m["h"]))):
            raise SystemExit(f"{c.id}: плашка вне безопасной зоны: {bad}")
        out.append((p, y))
    return out


def wy_options(c: Cfg, ti: int, px0: int, style: str) -> tuple[int, list[int]]:
    px, need = title_fit(c, ti, px0, style)
    return px, sorted({min(WY_MAX, max(w, need + j)) // 2 * 2 for w in c.wys for j in (0, 10, 20)})


def prelayers(c: Cfg) -> None:
    """Все слои заранее (до потоков/второй машины)."""
    wys = set()
    for ti in range(len(c.texts)):
        for px0 in c.px:
            for st in dict.fromkeys(c.styles):
                px, ws = wy_options(c, ti, px0, st)
                for wy in ws:
                    title_png(c, ti, px0, st, wy)
                    wys.add(wy)
    for wy in sorted(wys):
        promo_pngs(c, wy)


# ---------------- план ролика ----------------
def _win(rng: random.Random, z: float, xj: float = 150) -> tuple[int, int, int, int]:
    side = G._even(PH / z)
    x0 = int(min(max((PW - side) / 2 + rng.uniform(-xj, xj), 0), PW - side)) // 2 * 2
    y0 = (PH - side) // 2 // 2 * 2
    return x0, y0, side, side


def _start(rng: random.Random, mid: str, n: int, lead: str = "any") -> float:
    room = clip_dur(mid) - n / FPS - 0.25
    if room <= 0:
        return 0.0
    s = rng.uniform(0, room) if lead == "any" else rng.uniform(0, min(room, 1.2))
    return round(s * FPS) / FPS


def variant(c: Cfg, rng: random.Random, ti: int) -> dict:
    t = c.texts[ti]
    nf = round(rng.uniform(*c.dur) * FPS)
    pieces: list[dict] = []
    if c.mode == "single":                                   # один момент целиком + «удар» зумом посередине
        pool = t.all
        ok = [m for m in pool if min(CAP.get(m, 99.0), clip_dur(m) - 0.3) >= nf / FPS]
        if not ok:                                           # все моменты короче — ролик по самому длинному (≥ мин.)
            m_ = max(pool, key=clip_dur)
            nf = max(round(c.dur[0] * FPS), min(nf, int((clip_dur(m_) - 0.3) * FPS)))
            ok = [m_]
        mid = rng.choice(ok)
        z1 = round(rng.uniform(1.0, 1.1), 3)
        punch = round(rng.uniform(1.14, 1.2), 3)
        k = round(nf * rng.uniform(0.38, 0.55))
        pieces.append(dict(clip=mid, s=_start(rng, mid, nf), n=nf, crop=_win(rng, z1), z=z1,
                           punch=dict(at=k, f=punch, z=round(z1 * punch, 3), dx=round(rng.uniform(-0.25, 0.25), 2))))
    else:
        st = t.stages
        for _ in range(50):
            if c.mode == "pair":                             # завязка → развязка, склейка на 5,2–6,6 с
                idx = [0, 1]
                cut = round(rng.uniform(5.2, 6.6) * FPS)
                want = [cut, nf - cut]
            else:                                            # montage: 3 этапа сюжета (иногда 2 — без первого/второго)
                idx = list(range(len(st)))
                if len(idx) >= 3 and rng.random() < 0.3:
                    idx.pop(rng.choice([0, 1]))
                w_ = [rng.uniform(0.85, 1.15) for _ in idx]
                want = [round(nf * x / sum(w_)) for x in w_]
                want[-1] = nf - sum(want[:-1])
            mids: list[str] = []
            for i in idx:
                pool = [m for m in st[i] if m not in mids] or st[i]
                mids.append(rng.choice(pool))
            cap = [int(min(CAP.get(m, 99.0), clip_dur(m) - 0.3) * FPS) for m in mids]
            n_ = [min(w, cp) for w, cp in zip(want, cap)]
            for _k in range(4):                              # излишек (короткий/статичный момент) — соседям с запасом
                extra = nf - sum(n_)
                room = [cp - x for cp, x in zip(cap, n_)]
                if extra <= 0 or sum(room) <= 0:
                    break
                for j in range(len(n_)):
                    n_[j] += min(room[j], round(extra * room[j] / sum(room)))
            n_[-1] += nf - sum(n_) if n_[-1] + nf - sum(n_) <= cap[-1] else 0
            if sum(n_) == nf and min(n_) >= 2 * FPS:
                break
        for mid, n in zip(mids, n_):
            z = round(rng.uniform(1.0, 1.15), 3)
            pieces.append(dict(clip=mid, s=_start(rng, mid, n), n=n, crop=_win(rng, z), z=z))
        nf = sum(p["n"] for p in pieces)
    style = rng.choice(c.styles)
    px, need = title_fit(c, ti, rng.choice(c.px), style)
    wy = min(WY_MAX, max(rng.choice(c.wys), need + rng.choice([0, 0, 10, 20]))) // 2 * 2
    pt = round(rng.uniform(*c.promo_t), 2)
    return dict(id=c.id, ti=ti, pieces=pieces, nf=nf, wy=wy, promo_t=pt, px=px, style=style,
                music=str(rng.choice(MUSIC)), mus_t=round(rng.uniform(3, 40), 2))


# ---------------- звук ----------------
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
    parts = []
    for p in v["pieces"]:
        m = p["n"] * SR // FPS
        a = I.load_audio(clip_path(p["clip"]), p["s"], p["n"] / FPS)[:m]
        if len(a) < m:
            a = np.concatenate([a, np.zeros((m - len(a), 2), np.float32)])
        fd = int(0.03 * SR)
        a[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
        a[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        parts.append(a)
    game = np.concatenate(parts)[:n]
    if len(game) < n:
        game = np.concatenate([game, np.zeros((n - len(game), 2), np.float32)])
    if I.loud_db(game) > -60:
        game *= 10 ** ((-21 - I.loud_db(game)) / 20)
    mu = I.load_audio(Path(v["music"]), v["mus_t"], n / SR)[:n]
    if len(mu) < n:
        mu = np.concatenate([mu, np.zeros((n - len(mu), 2), np.float32)])
    mu *= 10 ** ((-17 - I.loud_db(mu)) / 20)
    mix = game + mu
    fi, fo = int(0.1 * SR), int(0.5 * SR)
    mix[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    mix *= 10 ** ((-13.3 - lufs(mix)) / 20)                    # 27.11: громкость в numpy вместо ffmpeg loudnorm
    c = 10 ** (-2.0 / 20)
    mix = (c * np.tanh(mix / c)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def render(c: Cfg, v: dict, dest: Path, audit: bool = False) -> dict | None:
    from core.farm_node import local_dir
    from core.gpu_slots import gpu_slot
    keep = local_dir(c.work / "tmp") / f"{dest.stem}_{os.getpid()}"
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    ins, fc, labs = [], [], []
    for k, p in enumerate(v["pieces"]):
        ins += ["-ss", f"{p['s']:.4f}", "-t", f"{p['n'] / FPS + 0.3:.3f}",
                *G.gpu_input(clip_path(p["clip"]), crop=p["crop"], resize=(WIN, WIN))]
        base = f"[{k}:v]setpts=N/{FPS}/TB,setsar=1,tpad=stop_mode=clone:stop=6,trim=end_frame={p['n']},setpts=PTS-STARTPTS"
        if "punch" in p:                                    # «удар» зумом: та же распаковка, время непрерывно
            pu = p["punch"]
            cs = G._even(WIN / pu["f"])
            cx = int(min(max((WIN - cs) / 2 + pu["dx"] * (WIN - cs) / 2, 0), WIN - cs))
            cy = (WIN - cs) // 2
            fc.append(f"{base},split=2[pa{k}][pb{k}]")
            fc.append(f"[pa{k}]trim=end_frame={pu['at']},setpts=PTS-STARTPTS,format=yuv420p[pa2{k}]")
            fc.append(f"[pb{k}]trim=start_frame={pu['at']},setpts=PTS-STARTPTS,crop={cs}:{cs}:{cx}:{cy},"
                      f"scale={WIN}:{WIN}:flags=bicubic,setsar=1,format=yuv420p[pb2{k}]")
            fc.append(f"[pa2{k}][pb2{k}]concat=n=2:v=1:a=0[s{k}]")
        else:
            fc.append(f"{base},format=yuv420p[s{k}]")
        labs.append(f"[s{k}]")
    cat = ("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,") if len(labs) > 1 else f"{labs[0]}"
    fc.append(f"{cat}{'' if len(labs) > 1 else 'null,'}setpts=N/{FPS}/TB,pad={W}:{H}:0:{v['wy']}:black,setsar=1[bg]")
    tp, ty = title_png(c, v["ti"], v["px"], v["style"], v["wy"])
    pr = promo_pngs(c, v["wy"])
    ti = len(labs)
    ins += ["-i", str(tp)] + sum((["-i", str(p)] for p, _ in pr), [])
    fc.append(f"[{ti}:v]format=rgba[tt];[bg][tt]overlay=0:{ty}[o0]")
    cur, f0 = "o0", round(v["promo_t"] * FPS)
    f1 = min(f0 + round(c.promo_len * FPS), v["nf"] - 1)
    spans = [(f0, f0), (f0 + 1, f0 + 1), (f0 + 2, f0 + 2), (f0 + 3, f0 + 3), (f0 + 4, f1)]
    for j, ((a, b), (_, py)) in enumerate(zip(spans, pr)):
        fc.append(f"[{ti + 1 + j}:v]format=rgba[pp{j}];[{cur}][pp{j}]overlay=0:{py}:enable='between(n,{a},{b})'[o{j + 1}]")
        cur = f"o{j + 1}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(f"{dest.stem}.{os.getpid()}.part.mp4")
    ai = ti + 1 + len(pr)
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(keep / "a.wav"), "-filter_complex_script",
           str(keep / "graph.txt"), "-map", "[v]", "-map", f"{ai}:a", "-frames:v", str(v["nf"]), *G.NVENC,
           "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{v['nf'] / FPS:.3f}", *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(r.stderr[-1000:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(v["nf"]):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {v['nf']}")
    au = None
    if audit:                                                # каждый кадр ДО выкладки: брак сборки → не кладём
        au = frame_audit(v, tmp)
        if au["ours"] or au["frames"] != v["nf"]:
            tmp.unlink(missing_ok=True)
            shutil.rmtree(keep, ignore_errors=True)
            raise RuntimeError(f"брак кадров {au['ours'][:8]} ({au['frames']} из {v['nf']})")
    _replace(tmp, dest)
    shutil.rmtree(keep, ignore_errors=True)
    return au


# ---------------- проверки ----------------
def _small(path: Path, ss: float | None = None, t: float | None = None, crop: str | None = None) -> np.ndarray:
    vf = (f"{crop}," if crop else "") + "scale=54:96"
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{ss:.4f}"] if ss is not None else []) + \
        (["-t", f"{t:.3f}"] if t is not None else []) + ["-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    # NVDEC тут медленнее (27.11 под нагрузкой: 7,2 с против 2,6 с — запуск CUDA на каждый короткий кусок)
    raw = subprocess.run(cmd, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)


def frame_audit(v: dict, dest: Path) -> dict:
    """Каждый кадр готового (одна распаковка): bad_frames_arr + разбор по исходнику (тот же кусок по плану).
    Повтор кадра — наш брак, только если в исходнике в этом месте кадр явно меняется (сдвиг > 0,8 у всех ±1 кадров):
    записи игры идут < 30 к/с, их повторы — не наши. «Чёрный» кадр — наш, если окно тёмное, а исходник — нет."""
    fr = _small(dest)
    bad = G.bad_frames_arr(fr)
    n = len(fr)
    loc: list[tuple[int, int, np.ndarray]] = []               # (начало куска, кадров, сдвиги кадров исходника)
    src_m = np.zeros(n)
    off = 0
    for p in v["pieces"]:
        x0, y0, cw, ch = p["crop"]                           # то же окно, что в ролике; +2 кадра (сдвиг поиска ±1)
        sf = _small(clip_path(p["clip"]), p["s"], (p["n"] + 2) / FPS + 0.05, crop=f"crop={cw}:{ch}:{x0}:{y0}")[:p["n"] + 2]
        sf = sf.astype(np.int16)
        d = np.concatenate([[9.0], np.abs(np.diff(sf.mean(axis=3), axis=0)).mean(axis=(1, 2))]) if len(sf) > 1 else np.full(1, 9.0)
        loc.append((off, p["n"], d))                         # d[j] — сдвиг кадра j исходника от j−1
        m = sf.mean(axis=(1, 2, 3))[:p["n"]]
        src_m[off:off + min(len(m), n - off)] = m[:n - off]
        off += p["n"]

    def still(i: int) -> bool:
        for o_, n_, d in loc:
            if o_ <= i < o_ + n_:
                j = i - o_
                return j > 0 and d[max(1, j - 1):j + 2].min() <= 0.8
        return False
    rep = [i for i in bad if 0 < i < n and np.abs(fr[i].astype(np.int16) - fr[i - 1]).mean() < 0.5]
    dark = [i for i in bad if i not in rep]
    r0, r1 = v["wy"] // 20 + 1, (v["wy"] + WIN) // 20 - 1      # окно игры в кадре 54×96
    win_m = fr[:, r0:r1].astype(np.float32).mean(axis=(1, 2, 3))
    src_still = [i for i in rep if still(i)]
    ours = [i for i in rep if i not in src_still] + [i for i in dark if src_m[i] > 10 and src_m[i] - win_m[i] > 6]
    return dict(bad=bad, rep=len(rep), dark=len(dark), src_rep=len(src_still), ours=ours, frames=n)


def qa_sheet(c: Cfg, items: list[tuple[Path, dict]], dest: Path) -> None:
    """Лист: строка = тест, 8 кадров (вкл. промо); первый кадр строки — с рамкой безопасной зоны."""
    tw, th = 216, 384
    cols = 8
    S = Image.new("RGB", (cols * (tw + 4), len(items) * (th + 30)), (40, 40, 40))
    d = ImageDraw.Draw(S)
    for r, (f, v) in enumerate(items):
        dur = v["nf"] / FPS
        ts = sorted({0.4, dur * 0.2, dur * 0.38, v["promo_t"] + 0.25, v["promo_t"] + 0.9, dur * 0.62, dur * 0.82, dur - 0.3})
        ts = ts[:cols]
        for i, t in enumerate(ts):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            im = Image.frombytes("RGB", (W, H), raw[:W * H * 3])
            if i == 0:
                im = draw_overlay(im)
            S.paste(im.resize((tw, th)), (i * (tw + 4), r * (th + 30) + 26))
            d.text((i * (tw + 4) + 4, r * (th + 30) + 6), f"{f.stem[-28:]} {t:.1f}s", fill=(255, 255, 0))
    S.save(dest, quality=85)


def test(c: Cfg, picks: list[int], seed: int | None = None) -> int:
    from core.preflight import check_files, check_plans
    out = c.tests
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rng = random.Random(seed or int(c.id))
    plans = [(ti, variant(c, rng, ti)) for ti in picks]
    probs = check_plans([v for _, v in plans]) + check_plans([v["pieces"][0].get("punch", {}) for _, v in plans])
    if probs:
        raise SystemExit("\n".join(probs))
    for _, v in plans:                                        # слои — до потоков
        title_png(c, v["ti"], v["px"], v["style"], v["wy"])
        promo_pngs(c, v["wy"])
    times: dict = {}

    def one(a):
        k, (ti, v) = a
        clips = "_".join(p["clip"] for p in v["pieces"])
        dest = out / f"{c.id}_t{k + 1}_txt{ti + 1}_{clips}.mp4"
        t0 = time.time()
        render(c, v, dest)
        times[dest] = time.time() - t0
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, enumerate(plans)))
    wall = time.time() - t0
    lo, hi = c.dur[0] - 0.05, c.dur[1] + 0.05
    probs = check_files([d for d, _ in res], dur=(min(lo, min(v["nf"] for _, v in res) / FPS - 0.05), hi))
    rep = []
    for dest, v in res:
        au = frame_audit(v, dest)
        st = c.texts[v["ti"]]
        rep.append(dict(file=str(dest), text=" / ".join(st.lines), dur=round(v["nf"] / FPS, 2), promo_t=v["promo_t"],
                        style=v["style"], clips=[(p["clip"], p["s"], p["n"], p["z"]) for p in v["pieces"]],
                        render_s=round(times[dest], 1), bad_frames=au["bad"], src_repeats=au["src_rep"], ours=au["ours"]))
        print(f"{dest.name}: {au['frames']} кадров ({v['nf'] / FPS:.1f} с), промо {v['promo_t']} с, {v['style']}, "
              f"сборка {times[dest]:.1f} с; bad_frames {len(au['bad'])} (повторы {au['rep']}, тёмные {au['dark']}; "
              f"из них есть в исходнике {au['src_rep']}), наш брак: {au['ours'] or 'нет'}", flush=True)
    qa = out / f"{c.id}_QA.jpg"
    qa_sheet(c, res, qa)
    (out / "report.json").write_text(json.dumps(dict(wall_s=round(wall, 1), preflight=probs, items=rep),
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"тесты {len(res)} за {wall:.1f} с (3 потока), preflight: {probs or 'ок'}; QA {qa}", flush=True)
    return 0


def batch(c: Cfg, tt: int, yt: int, jobs: int, reverse: bool = False, script: str = "") -> int:
    from core.farm_node import Claims, Progress
    from core.preflight import check_folder
    probs = check_folder(c.folder("TT"), c.code) + check_folder(c.folder("YT"), c.code)
    if probs:
        raise SystemExit("\n".join(probs))
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(c.work / "claims")
    prog = Progress(script or f"build_{c.id}_vibecity.py")
    prog(f"{c.id} Vibe City: слои", 0, len(rows))
    prelayers(c)
    for t in c.texts:                                        # длительности заготовок — до потоков
        for m in t.all:
            clip_dur(m)
    made, t0 = [0], time.time()
    nt = len(c.texts)

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / c.folder(plat) / f"{c.id}_vibecity_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        ti = (i + (nt // 2 if plat == "YT" else 0)) % nt
        for k in range(4):
            try:
                v = variant(c, random.Random(f"{c.id}-{plat}-{i}-{k}"), ti)
                if not check_plans_ok(v):
                    continue
                render(c, v, dest, audit=True)               # каждый кадр проверен до выкладки
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
                dest.unlink(missing_ok=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog(f"{c.id} Vibe City: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def check_plans_ok(v: dict) -> bool:
    for p in v["pieces"]:
        if p["z"] > ZMAX + 1e-6 or p.get("punch", {}).get("z", 1.0) > ZMAX + 1e-6:
            return False
    return True


def main(c: Cfg, picks: list[int], script: str) -> int:
    import argparse
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=c.n)
    ap.add_argument("--yt", type=int, default=c.n)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    c.work.mkdir(parents=True, exist_ok=True)
    need = sorted({m for t in c.texts for m in t.all if not clip_path(m).exists()})
    if need:
        prep(need)
    if a.prep:
        return 0
    if a.test:
        return test(c, picks)
    if a.batch:
        return batch(c, a.tt, a.yt, a.jobs, a.reverse, script)
    return 0
