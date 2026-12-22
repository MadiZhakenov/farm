#!/usr/bin/env python3
"""POST-2555 OneState США мемы «…and that's your next 24 hours fr 😭» — 500 TT + 250 YT, промокод ONESTATE13.

По рефу клиента (instagram DdhTgUeNvGU, такса): циферблат на кремовом фоне с виньеткой, стрелка делает круг, на каждом
шаге выскакивает квадратный кадр той же работы в другое время (8 вокруг); потом кадр вылетает из центра — и бит-эдит этой
работы: склейка на каждую долю трека (0,49–0,70 с), на склейке — рывок зумом и смаз. Всё под бит трека (librosa).
  * 9:16: квадрат 1080×1080 с y=440 (как мемы 2169/2361), текст сверху на чёрном (белый с чёрной обводкой, переносы по
    смыслу), баннер ONESTATE13 800×198 внизу квадрата с 0,5 с до конца;
  * 28 текстов (2 от Карины + по их образцу) → работа: такси, коп, автобус, медик, механик, шахтёр, кристаллы, армия,
    дроп с дрона, машины; записи игры downloads/1806/newgp/16x9 (2560×1440) → заготовки 1920×1080 с ключом каждые 10 кадров;
  * куски без склеек записи внутри (сцена → сцена = «25 кадр») и без повторов кадров, с движением;
  * звук — треки без Content ID (YT тоже), громкость −14 LUFS в два прохода; длина = 20 долей трека (9,8–13,9 с).
  python build_2555_os_24h.py --prep                 → заготовки, движение, кадры циферблата (один раз)
  python build_2555_os_24h.py --smoke                → 3 ролика в output/_work/2555/smoke (своя проверка)
  python build_2555_os_24h.py --batch --jobs 8 [--reverse] [--wait]
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID, CODE = "2555", "ONESTATE13"
W, H, FPS, SQ, SQ_Y = 1080, 1920, 30, 1080, 440
CX, CY, RAD, SNAP = 540, 520, 290, 180           # циферблат в квадрате: центр, радиус кадров, сторона кадра
TXT_Y0, TXT_Y1 = 200, SQ_Y - 14
BN_X, BN_Y = 140, 1340
GP = ROOT / "downloads" / "1806" / "newgp" / "16x9"
WORK = ROOT / "output" / "_work" / ID
PROXY = WORK / "proxy"
BANNER = ROOT / "downloads" / "2555" / "banner" / "banner_800.mov"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["funk_503900", "funk_527077", "hiphop90s_617537", "hiphop_525029", "house_538759", "house_614889",
          "house_618587", "phonk_633169", "trap_512482"]          # доля 0,49–0,70 с (beats.json, librosa)
NB = 20                                          # долей в ролике: 8 — циферблат, 1 — вылет, 11 — эдит
COUNTS = {"TT": 500, "YT": 250}
FOLDER = {p: f"{ID}_onestate_{CODE}_{p}_{c}" for p, c in COUNTS.items()}

SRC = {"taxi": "Taxi_job_1", "pol_a": "Polic_job_a", "pol_1": "Police_job_1", "fight": "Police_job_fight_with_Gang",
       "medic": "Medics_job_1", "mech": "Mechanic_job", "mines": "Mines_job", "gems": "Crystals",
       "army": "Copy of Army_Protection_of_the_base", "drone": "Drone_drop_1", "cars": "Cars"}
# работа → куски записей (ключ SRC, с, по); границы 0 / None уточняет prep по склейкам записи
JOBS = {"taxi": [("taxi", 0.0, None)], "cop": [("pol_a", 0.0, "bus"), ("pol_1", 0.0, None), ("fight", 0.0, None)],
        "bus": [("pol_a", "bus", None)], "medic": [("medic", 0.0, None)], "mechanic": [("mech", 0.0, None)],
        "miner": [("mines", 0.0, None)], "gems": [("gems", 0.0, 25.0)], "army": [("army", 0.0, None)],
        "drone": [("drone", 0.0, None)], "cars": [("cars", 0.0, None)]}

T = [  # (работа, текст; \n — перенос по смыслу)
    ("taxi", "time when you decide to become\na taxi driver in-game\nand that's your next 24 hours fr 😭"),
    ("taxi", "niche experience when you decide\nto become a taxi driver in-game\nand that's your next 24 hours fr 💀"),
    ("taxi", "pov: you took one taxi order\n\"real quick\"\nand that's your next 24 hours fr 😭"),
    ("cop", "time when you decide to become\na cop in-game\nand that's your next 24 hours fr 😭"),
    ("cop", "niche experience when you pull over\none car in-game\nand that's your next 24 hours fr 💀"),
    ("cop", "when you start\none police chase in-game\nand that's your next 24 hours fr 😭"),
    ("bus", "time when you decide to become\na bus driver in-game\nand that's your next 24 hours fr 😭"),
    ("bus", "niche experience when you drive\nthe same bus route in-game\nand that's your next 24 hours fr 💀"),
    ("medic", "time when you decide to become\na paramedic in-game\nand that's your next 24 hours fr 😭"),
    ("medic", "niche experience when you revive\none guy in-game\nand that's your next 24 hours fr 💀"),
    ("mechanic", "time when you decide to become\na mechanic in-game\nand that's your next 24 hours fr 😭"),
    ("mechanic", "when you fix one car in-game\nand suddenly\nthat's your next 24 hours fr 💀"),
    ("miner", "time when you decide to become\na miner in-game\nand that's your next 24 hours fr 😭"),
    ("miner", "niche experience when you mine rocks\nfor your first car in-game\nand that's your next 24 hours fr 💀"),
    ("gems", "time when you put on\nthe hazmat suit in-game\nand that's your next 24 hours fr 😭"),
    ("gems", "niche experience when you become\na gem collector in-game\nand that's your next 24 hours fr 💀"),
    ("army", "time when you decide to join\nthe army in-game\nand that's your next 24 hours fr 😭"),
    ("army", "niche experience when you guard\nthe base in-game\nand that's your next 24 hours fr 💀"),
    ("drone", "time when\nthe drone drop lands in-game\nand that's your next 24 hours fr 😭"),
    ("drone", "niche experience when you fight\nfor one airdrop in-game\nand that's your next 24 hours fr 💀"),
    ("cars", "time when you decide to buy\nevery car in-game\nand that's your next 24 hours fr 😭"),
    ("cars", "niche experience when you grind\nfor one supercar in-game\nand that's your next 24 hours fr 💀"),
    ("taxi", "time when you become\na taxi driver in-game\nand that's your whole weekend fr 😭"),
    ("cop", "when you start the cop job\n\"for 5 minutes\" in-game\nand now it's 4 am 💀"),
    ("miner", "niche experience when you become\na miner in-game\nand that's your entire winter break fr 😭"),
    ("medic", "pov: you became\na paramedic in-game\nand that's your whole christmas break fr 😭"),
    ("bus", "me after \"one more shift\"\nas a bus driver in-game\n(24 hours later) 💀"),
    ("mechanic", "time when you become\na mechanic in-game\nand that's your next 3 days fr 😭"),
]


# ---------------- подготовка (один раз) ----------------
def proxy(key: str) -> Path:
    return PROXY / f"{key}.mp4"


def _make_proxy(key: str) -> None:
    dst = proxy(key)
    if dst.exists():
        return
    tmp = dst.with_name(dst.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(GP / f"{SRC[key]}.mp4", resize=(1920, 1080)),
                    "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "10", "-bf", "0", "-an",
                    "-map_metadata", "-1", str(tmp)], check=True)
    tmp.replace(dst)


def _motion(key: str) -> list[float]:
    """Разница соседних кадров заготовки (серый 96×96): d[i] — между кадрами i и i+1."""
    cache = WORK / f"motion_{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(proxy(key)), "-vf", "scale=96:96,format=gray",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 96).astype(np.int16)
    d = [round(float(x), 3) for x in np.abs(np.diff(f, axis=0)).mean((1, 2))]
    cache.write_text(json.dumps(d))
    return d


def _cuts(d: list[float]) -> list[int]:
    """Кадры, с которых начинается новая сцена записи (резкий скачок разницы)."""
    a = np.array(d)
    out = []
    for i, x in enumerate(a):
        loc = np.median(a[max(0, i - 15):i + 16])
        if x > max(14.0, 5 * loc):
            out.append(i + 1)
    return out


@functools.lru_cache(maxsize=None)
def meta() -> dict:
    return json.loads((WORK / "meta.json").read_text())


def prep() -> None:
    from concurrent.futures import ThreadPoolExecutor
    WORK.mkdir(parents=True, exist_ok=True)
    PROXY.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(_make_proxy, SRC))
    m = {"files": {}, "jobs": {}}
    for key in SRC:
        d = _motion(key)
        m["files"][key] = dict(n=len(d) + 1, cuts=_cuts(d), dups=[i + 1 for i, x in enumerate(d) if x < 0.08])
    cuts_a = [c for c in m["files"]["pol_a"]["cuts"] if 21.0 * FPS <= c <= 26.0 * FPS]
    bus0 = max(cuts_a, key=lambda c: _motion("pol_a")[c - 1]) if cuts_a else int(23.5 * FPS)   # коп → автобус
    print("склейки записей:", {k: [round(c / FPS, 2) for c in v["cuts"]] for k, v in m["files"].items()}, flush=True)
    print("автобус с", round(bus0 / FPS, 2), "с", flush=True)
    for job, parts in JOBS.items():
        segs = []
        for key, a, b in parts:
            n = m["files"][key]["n"]
            f0 = bus0 if a == "bus" else int(round(a * FPS)) + 3
            f1 = bus0 - 2 if b == "bus" else (n - 4 if b is None else int(round(b * FPS)))
            segs.append((key, f0, f1))
        m["jobs"][job] = segs
    (WORK / "meta.json").write_text(json.dumps(m))
    meta.cache_clear()
    for job in JOBS:                                  # кадры для циферблата: 40 на работу
        snaps(job)
    loud_all()
    (WORK / "prep.done").write_text(time.strftime("%d.%m %H:%M"))


@functools.lru_cache(maxsize=None)
def windows(job: str, nf: int) -> list[tuple[str, int]]:
    """Начала кусков nf кадров (шаг 3 кадра): без склейки записи и повтора кадра внутри, с движением."""
    out = []
    for key, f0, f1 in meta()["jobs"][job]:
        fm = meta()["files"][key]
        d = np.array(_motion(key))
        bad = set(fm["dups"])
        cs = fm["cuts"]
        cand = []
        for a in range(f0, f1 - nf - 2, 3):
            if any(a < c <= a + nf + 1 for c in cs) or any(a <= x <= a + nf for x in bad):
                continue
            cand.append((a, float(d[a:a + nf].mean())))
        if not cand:
            continue
        lo = max(0.8, float(np.percentile([x for _, x in cand], 25)))
        out += [(key, a) for a, x in cand if x >= lo]
    return out


def _server() -> socket.socket:
    """Кадры между ffmpeg и Python — через TCP 127.0.0.1, не через трубу: труба Windows ~60 МБ/с (1 с на 20 кадров
    1080²), TCP — почти даром (замер 22.12: 1,55 → 0,6 с, из них 0,5 — распаковка)."""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 24)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 24)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    s.settimeout(120)
    return s


def _read_frames(cmd: list, w: int, h: int, n: int | None = None) -> np.ndarray:
    """cmd — ffmpeg без выхода (выход rawvideo rgb24 добавляется сюда, по TCP). n — сколько кадров ждать (None — до конца)."""
    s = _server()
    p = subprocess.Popen([*cmd, f"tcp://127.0.0.1:{s.getsockname()[1]}"])
    try:
        c, _ = s.accept()
    except socket.timeout:
        p.kill()
        raise RuntimeError("ffmpeg не подключился")
    c.settimeout(120)
    fs = w * h * 3
    buf = bytearray()
    chunk = bytearray(1 << 22)
    mv = memoryview(chunk)
    while True:
        k = c.recv_into(mv)
        if not k:
            break
        buf += mv[:k]
    c.close()
    s.close()
    if p.wait():
        raise RuntimeError(f"ffmpeg {p.returncode}")
    arr = np.frombuffer(bytes(buf[:len(buf) // fs * fs]), np.uint8).reshape(-1, h, w, 3)
    return arr


def snaps(job: str) -> np.ndarray:
    """40 квадратных кадров работы (по времени) для циферблата, SNAP×SNAP."""
    cache = WORK / f"snaps_{job}.npy"
    if cache.exists():
        return np.load(cache)
    ws = windows(job, 12)
    pick = [ws[int(i * (len(ws) - 1) / 39)] for i in range(40)]
    out = []
    for key, a in pick:
        t = (a + 6) / FPS
        fr = _read_frames(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(proxy(key)), "-frames:v", "1", "-vf",
                           f"crop=1080:1080:420:0,scale={SNAP}:{SNAP}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24"],
                          SNAP, SNAP)
        out.append(fr[0])
    arr = np.stack(out)
    np.save(cache, arr)
    return arr


# ---------------- слои ----------------
@functools.lru_cache(maxsize=None)
def beats() -> dict:
    return json.loads((WORK / "beats.json").read_text())


def _wrap(text: str, px: int, width: int) -> list[str]:
    font = R._load_font(px)
    out = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            c = (cur + " " + w).strip()
            if cur and A._line_width_mixed(c, font, px, 0) > width:
                out.append(cur)
                cur = w
            else:
                cur = c
        out.append(cur)
    return out


@functools.lru_cache(maxsize=None)
def title(k: int) -> tuple[np.ndarray, int, int]:
    """Текст k над квадратом: белый с чёрной обводкой, по центру; кегль — крупнейший, что влезает в полосу."""
    text = T[k][1]
    paras = text.count("\n") + 1
    fit = None
    for px in range(50, 33, -2):                      # сначала — чтобы каждая смысловая строка влезла целиком (≥ 40 px)
        lines = _wrap(text, px, 790)
        lh = int(px * 1.22)
        if len(lines) * lh <= TXT_Y1 - TXT_Y0:
            fit = fit or (px, lines, lh)
            if len(lines) == paras or px <= 40:
                break
    px, lines, lh = (px, lines, lh) if len(lines) == paras else fit
    font = R._load_font(px)
    asc, desc = font.getmetrics()
    img = Image.new("RGBA", (W, TXT_Y1 - TXT_Y0 + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sw = max(3, round(px * 0.085))
    e_px = A._emoji_px(px)
    y = (img.height - len(lines) * lh) // 2
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, 0)
        cx, base = (W - lw) / 2, y + (lh - asc - desc) / 2 + asc
        for kind, chunk in A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
            else:
                d.text((cx, base), chunk, font=font, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                       stroke_fill=(0, 0, 0, 255))
            cx += A._chunk_width(chunk, kind, font, px, 0)
        y += lh
    bb = img.getbbox()
    oy = TXT_Y0 - 20
    if bad := check_box(W, H, (bb[0], bb[1] + oy, bb[2], bb[3] + oy)):
        raise SystemExit(f"2555 текст {k + 1} вне безопасной зоны: {bad}")
    if bb[3] + oy > SQ_Y - 4:
        raise SystemExit(f"2555 текст {k + 1} заходит на квадрат")
    a = np.array(img.crop(bb))
    return a, bb[0], bb[1] + oy


@functools.lru_cache(maxsize=None)
def base(k: int) -> np.ndarray:
    """Чёрный кадр 9:16 с текстом k (квадрат и баннер кладутся сверху на каждом кадре)."""
    b = np.zeros((H, W, 3), np.uint8)
    t, x, y = title(k)
    _over(b, t, x, y)
    return b


def _over(dst: np.ndarray, rgba: np.ndarray, x: int, y: int, op: float = 1.0) -> None:
    h, w = rgba.shape[:2]
    a = rgba[..., 3:4].astype(np.float32) * (op / 255)
    reg = dst[y:y + h, x:x + w].astype(np.float32)
    dst[y:y + h, x:x + w] = (reg * (1 - a) + rgba[..., :3].astype(np.float32) * a).astype(np.uint8)


@functools.lru_cache(maxsize=None)
def banner() -> list[np.ndarray]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(BANNER), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         capture_output=True, check=True).stdout
    return list(np.frombuffer(raw, np.uint8).reshape(-1, 198, 800, 4))


@functools.lru_cache(maxsize=None)
def dial_bg() -> np.ndarray:
    """Кремовый фон с тёмной виньеткой по краям (как в рефе)."""
    yy, xx = np.mgrid[0:SQ, 0:SQ].astype(np.float32)
    r = np.sqrt((xx - CX) ** 2 + (yy - CY) ** 2) / (SQ * 0.74)
    k = np.clip((r - 0.30) / 0.66, 0, 1) ** 1.35
    cream, dark = np.array([251, 245, 226], np.float32), np.array([44, 37, 28], np.float32)
    return (cream * (1 - k[..., None]) + dark * k[..., None]).astype(np.uint8)


@functools.lru_cache(maxsize=None)
def snap_shadow() -> np.ndarray:
    import cv2
    s = SNAP + 40
    m = np.zeros((s, s), np.float32)
    m[24:24 + SNAP, 22:22 + SNAP] = 1
    return (cv2.GaussianBlur(m, (0, 0), 7) * 0.35)[..., None]


def _ease_out(x: float) -> float:
    return 1 - (1 - x) ** 3


def _ease_in(x: float) -> float:
    return x ** 3


def _snap_xy(i: int) -> tuple[float, float]:
    a = np.deg2rad(45 * i)
    return CX + RAD * np.sin(a), CY - RAD * np.cos(a)


def _put_snap(img: np.ndarray, im: np.ndarray, i: int, p: float) -> None:
    """Кадр i (1..8) на циферблате; p — ход появления 0..1 (0,55 → 1,1 → 1,0, проявление)."""
    import cv2
    x, y = _snap_xy(i)
    if p >= 1:
        sh = snap_shadow()
        sx, sy = int(x - SNAP / 2) - 22, int(y - SNAP / 2) - 24
        reg = img[sy:sy + sh.shape[0], sx:sx + sh.shape[1]]
        reg[:] = (reg * (1 - sh)).astype(np.uint8)
        sc = 1.0
    else:
        sc = 0.55 + 0.55 * _ease_out(min(1.0, p / 0.7)) - 0.1 * max(0.0, (p - 0.7) / 0.3)
    s = max(8, int(SNAP * sc) // 2 * 2)
    if s != SNAP:
        im = cv2.resize(im, (s, s), interpolation=cv2.INTER_AREA)
    x0, y0 = int(x - s / 2), int(y - s / 2)
    al = min(1.0, p * 2.5)
    if al >= 1:
        img[y0:y0 + s, x0:x0 + s] = im
    else:
        reg = img[y0:y0 + s, x0:x0 + s]
        reg[:] = (reg * (1 - al) + im * al).astype(np.uint8)


def _hand(img: np.ndarray, ang: float) -> None:
    import cv2
    a = np.deg2rad(ang)
    ux, uy = np.sin(a), -np.cos(a)
    L = RAD - SNAP * 0.62
    S = 4                                                                     # сглаживание: координаты × 16
    P = lambda x, y: (int(round(x * (1 << S))), int(round(y * (1 << S))))   # noqa: E731
    col = (14, 12, 10)
    cv2.line(img, P(CX, CY), P(CX + ux * L, CY + uy * L), col, 7, cv2.LINE_AA, S)
    dx, dy = CX + ux * L * 0.72, CY + uy * L * 0.72                           # ромбик на стрелке, как в рефе
    px_, py_ = -uy, ux
    dia = np.array([P(dx + ux * 22, dy + uy * 22), P(dx + px_ * 11, dy + py_ * 11), P(dx - ux * 16, dy - uy * 16),
                    P(dx - px_ * 11, dy - py_ * 11)], np.int32)
    cv2.fillPoly(img, [dia], col, cv2.LINE_AA, S)
    cv2.circle(img, P(CX, CY), 13 << S, col, -1, cv2.LINE_AA, S)
    cv2.circle(img, P(CX, CY), 6 << S, (251, 245, 226), -1, cv2.LINE_AA, S)


class Dial:
    """Циферблат по кадрам: готовые кадры копятся в одном холсте, на каждом кадре рисуются только появляющийся кадр и
    стрелка (45° за долю, к 8-й доле — полный круг)."""

    def __init__(self, F: list[int], sn: np.ndarray):
        self.F, self.sn, self.done = F, sn, dial_bg().copy()
        self.n_done = 0

    def frame(self, f: int) -> np.ndarray:
        F = self.F
        while self.n_done < 8 and f >= F[self.n_done + 1] + 5:          # кадр допоявлялся — в общий холст
            self.n_done += 1
            _put_snap(self.done, self.sn[self.n_done - 1], self.n_done, 1.0)
        img = self.done.copy()
        for i in range(self.n_done + 1, 9):
            if f < F[i]:
                break
            _put_snap(img, self.sn[i - 1], i, (f - F[i]) / 5)
        if f >= F[8]:
            ang = 360.0
        else:
            i = max(j for j in range(8) if F[j] <= f)
            ang = 45 * (i + (f - F[i]) / max(1, F[i + 1] - F[i]))
        _hand(img, ang)
        return img


def _zoom(fr: np.ndarray, z: float) -> np.ndarray:
    import cv2
    if z <= 1.001:
        return fr
    s = int(round(SQ / z)) // 2 * 2
    o = (SQ - s) // 2
    return cv2.resize(fr[o:o + s, o:o + s], (SQ, SQ), interpolation=cv2.INTER_LINEAR)


def _whip(fr: np.ndarray, L: int, sign: int) -> np.ndarray:
    import cv2
    if L < 3:
        return fr
    return np.roll(cv2.blur(fr, (L, 1)), sign * L // 3, axis=1)


# ---------------- план ----------------
def plan() -> list[dict]:
    rows = []
    for plat, seed in (("TT", 25551), ("YT", 25552)):
        rng = random.Random(seed)
        for n in range(COUNTS[plat]):
            k = (n * 11 + (0 if plat == "TT" else 5)) % len(T)
            tr = TRACKS[(n * 5 + (0 if plat == "TT" else 3)) % len(TRACKS)]
            bt = beats()[tr]["beats"]
            ok = [i for i in range(len(bt) - NB - 1) if bt[i] >= 6.0 and bt[i + NB] + 1.0 <= beats()[tr]["dur"]]
            b0 = rng.choice(ok)
            rows.append(dict(plat=plat, n=n, k=k, job=T[k][0], track=tr, b0=b0, seed=rng.randrange(10 ** 9),
                             chrono=rng.random() < 0.5, zin=rng.random() < 0.35))
    return rows


def shot_plan(v: dict) -> tuple[list[int], list[tuple], list[int]]:
    """Доли → кадры; куски эдита (ключ, кадр начала, x кропа, кадров); 8 кадров циферблата."""
    rng = random.Random(v["seed"])
    bt = beats()[v["track"]]["beats"]
    ss = bt[v["b0"]]
    F = [int(round((bt[v["b0"] + i] - ss) * FPS)) for i in range(NB + 1)]
    lens = [F[9] - F[8] + F[10] - F[9]] + [F[i + 1] - F[i] for i in range(10, NB)]   # 1-й кусок: вылет + доля
    shots, used = [], []
    for j, nf in enumerate(lens):
        ws = windows(v["job"], (nf if j == 0 else max(lens[1:])) + 2)   # проверка на самый длинный кусок: можно переставлять
        far = [w for w in ws if all(w[0] != u[0] or abs(w[1] - u[1]) > 40 for u in used)] or ws
        key, a = rng.choice(far)
        used.append((key, a))
        x = int(np.clip(420 + rng.gauss(0, 150), 0, 840)) // 2 * 2
        shots.append((key, a, x, nf))
    if v["chrono"]:                                   # куски 2…11 по времени записи — как «день идёт»
        order = sorted(range(1, len(shots)), key=lambda i: (list(SRC).index(shots[i][0]), shots[i][1]))
        shots = shots[:1] + [(shots[i][0], shots[i][1], shots[i][2], lens[j + 1]) for j, i in enumerate(order)]
    sn = snaps(v["job"])
    idx = sorted(rng.sample(range(len(sn)), 8))
    return F, shots, idx


# ---------------- ролик ----------------
def shot_frames(shots: list[tuple]) -> np.ndarray:
    """Куски эдита: каждый — короткая распаковка заготовки 1080p (ключ каждые 10 кадров), кроп квадрата; кадры по TCP.
    (Видеодекодер тут медленнее: 11 запусков CUDA на ролик под нагрузкой — 2,3 с каждый.)"""
    out = []
    for key, a, x, nf in shots:
        fr = _read_frames(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{a / FPS:.4f}", "-i", str(proxy(key)), "-vf",
                           f"crop={SQ}:{SQ}:{x}:0", "-frames:v", str(nf), "-fps_mode", "passthrough", "-f", "rawvideo",
                           "-pix_fmt", "rgb24"], SQ, SQ)
        if len(fr) != nf:
            raise RuntimeError(f"кадров куска {len(fr)} из {nf} ({key} {a})")
        out.append(fr)
    return np.concatenate(out)


def loud_key(v: dict) -> str:
    return f"{v['track']}:{v['b0']}"


@functools.lru_cache(maxsize=None)
def loud_cache() -> dict:
    f = WORK / "loud.json"
    return json.loads(f.read_text()) if f.exists() else {}


def seg(v: dict) -> tuple[float, float]:
    bt = beats()[v["track"]]["beats"]
    F = [int(round((bt[v["b0"] + i] - bt[v["b0"]]) * FPS)) for i in range(NB + 1)]
    return bt[v["b0"]] - 0.02, F[NB] / FPS


def loud_all() -> None:
    """Громкость каждого куска трека (два прохода loudnorm) — заранее, пулом потоков: в сборке не тратим 1–4 с."""
    from concurrent.futures import ThreadPoolExecutor
    have = dict(loud_cache())
    need = {loud_key(v): v for v in plan() if loud_key(v) not in have}

    def one(v):
        ss, dur = seg(v)
        return loud_key(v), loudnorm(NOCID / f"{v['track']}.mp3", ss, dur)

    with ThreadPoolExecutor(8) as ex:
        for k, af in ex.map(one, need.values()):
            have[k] = af
    (WORK / "loud.json").write_text(json.dumps(have))
    loud_cache.cache_clear()


def loudnorm(mus: Path, ss: float, dur: float) -> str:
    afx = f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,afade=t=out:st={dur - 0.45:.3f}:d=0.45"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", str(mus), "-af",
                        f"{afx},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"{afx},loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
            f"aresample=44100")


@functools.lru_cache(maxsize=None)
def banner_masks() -> tuple[np.ndarray, np.ndarray]:
    """Баннер: пиксели, непрозрачные во всех кадрах (просто копируем), и остальные (смешиваем) — в 10 раз быстрее."""
    a = np.stack([b[..., 3] for b in banner()])
    full = (a == 255).all(0)
    return full, np.flatnonzero(~full)


def _banner(out: np.ndarray, f: int, op: float) -> None:
    b = banner()[f % len(banner())]
    reg = out[BN_Y:BN_Y + 198, BN_X:BN_X + 800]
    full, part = banner_masks()
    if op < 1:
        _over(out, b, BN_X, BN_Y, op)
        return
    np.copyto(reg, b[..., :3], where=full[..., None])
    r2, b2 = reg.reshape(-1, 3), b.reshape(-1, 4)
    al = b2[part, 3:4].astype(np.float32) / 255
    r2[part] = (r2[part] * (1 - al) + b2[part, :3] * al).astype(np.uint8)


def frames(v: dict):
    import cv2
    F, shots, idx = shot_plan(v)
    sn = snaps(v["job"])[idx]
    ed = shot_frames(shots)
    bk = base(v["k"])
    out = bk.copy()
    NF = F[NB]
    fly0, fly1 = F[8] + (F[9] - F[8]) // 2, F[9]
    starts = [F[8]] + [F[i] for i in range(10, NB)]        # начало каждого куска эдита (кадр ролика)
    off = np.cumsum([0] + [s[3] for s in shots])          # начало куска в массиве ed
    D = Dial(F, sn)
    last = None
    for f in range(NF):
        if f < fly0:
            sq = D.frame(f)
            op = min(1.0, 0.35 + f / 9)
            if op < 1:
                sq = (sq.astype(np.float32) * op + np.array([20, 17, 13], np.float32) * (1 - op)).astype(np.uint8)
            last = sq
        elif f < fly1:                                     # кадр вылетает из центра циферблата
            p = _ease_in((f - fly0 + 1) / (fly1 - fly0))
            s = max(16, int(SQ * (0.1 + 0.9 * p)) // 2 * 2)
            im = cv2.resize(ed[f - F[8]], (s, s), interpolation=cv2.INTER_AREA)
            sq = last.copy()
            x0 = (SQ - s) // 2
            y0 = min(max(int(CY - s / 2 + (SQ / 2 - CY) * p), 0), SQ - s)
            sq[y0:y0 + s, x0:x0 + s] = im
        else:
            j = max(i for i, st in enumerate(starts) if st <= f)
            fr = ed[off[j] + f - starts[j]]
            q = f - (fly1 if j == 0 else starts[j])        # кадр от склейки (первый кусок — от вылета)
            if q < 6:
                fr = _zoom(fr, 1.0 + 0.16 * (1 - _ease_out(q / 6)))
            elif v["zin"]:
                fr = _zoom(fr, 1.0 + 0.05 * (q - 6) / 20)
            if q < 3 and j > 0:
                fr = _whip(fr, (64, 34, 12)[q], 1 if j % 2 else -1)
            sq = fr
        out[SQ_Y:SQ_Y + SQ] = sq
        out[SQ_Y + SQ:BN_Y + 198] = bk[SQ_Y + SQ:BN_Y + 198]   # полоска под квадратом, куда заходит баннер
        if f >= 15:
            _banner(out, f, min(1.0, (f - 14) / 6))
        yield out


def build(v: dict, dest: Path) -> None:
    import cv2
    ss, dur = seg(v)
    af = loud_cache().get(loud_key(v)) or loudnorm(NOCID / f"{v['track']}.mp3", ss, dur)
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = _server()
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", f"tcp://127.0.0.1:{s.getsockname()[1]}", "-ss", f"{ss:.3f}", "-i", str(NOCID / f"{v['track']}.mp3"),
           "-map", "0:v", "-map", "1:a", "-af", af, "-t", f"{dur:.3f}", *G.NVENC, "-c:a", "aac", "-b:a", "192k", *G.CLEAN,
           str(dest)]
    p = subprocess.Popen(cmd)
    try:
        c, _ = s.accept()
    except socket.timeout:
        p.kill()
        raise RuntimeError("ffmpeg (кодирование) не подключился")
    try:
        for fr in frames(v):
            c.sendall(cv2.cvtColor(fr, cv2.COLOR_RGB2YUV_I420))
    finally:
        c.close()
        s.close()
    if p.wait():
        raise RuntimeError("ffmpeg")


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_onestate_{CODE}_{v['plat'].lower()}_{v['n'] + 1:04d}.mp4"


def smoke() -> int:
    rows = plan()
    out = WORK / "smoke"
    out.mkdir(parents=True, exist_ok=True)
    pick = [rows[0], rows[1], next(v for v in rows if v["plat"] == "YT")]
    for v in pick:
        d = out / f"smoke_{v['plat']}_{v['n']}_{v['job']}_{v['track']}.mp4"
        t0 = time.time()
        build(v, d)
        print(d.name, f"{time.time() - t0:.1f} с", "bad", G.bad_frames(d), flush=True)
    return 0


_W: dict = {}


def _winit() -> None:
    import os

    import cv2
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    cv2.setNumThreads(1)
    os.environ["GF_HWDEC"] = "1"


def _bad(p: Path, v: dict) -> list[int]:
    """bad_frames, но «повтор посреди движения» в циферблате не считаем: там рисованная стрелка двигается каждый кадр
    (в миниатюре 54×96 её не видно), а рядом — вспышки карточек; ложное [21] валило все 3 попытки (22.12).
    Пустые/зелёные/чёрные кадры ловим везде; повторы — с вылета (живые куски игры)."""
    import os
    hw = ["-hwaccel", "cuda"] if os.environ.get("GF_HWDEC") else []
    raw = subprocess.run(["ffmpeg", "-v", "error", *hw, "-i", str(p), "-vf", "scale=54:96", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if not raw:
        return G.bad_frames(p)
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    m = fr.astype(np.int16).mean(axis=(1, 2))
    hard = {i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8}
    bt = beats()[v["track"]]["beats"]
    F = [int(round((bt[v["b0"] + i] - bt[v["b0"]]) * FPS)) for i in range(10)]
    fly0 = F[8] + (F[9] - F[8]) // 2
    return [i for i in G.bad_frames_arr(fr) if i in hard or i >= fly0]


def _wone(v: dict) -> int:
    from core.farm_node import Claims
    cl = Claims(WORK / "claims")
    key = f"{v['plat']}_{v['n']:04d}"
    dest = out_path(v)
    if dest.exists() or not cl.take(key):
        return 0
    tmp = dest.with_name(dest.stem + ".part.mp4")
    for att in range(5):
        # 1-я попытка — по плану; дальше — случайное зерно: при перезапуске сборки те же 3 зерна снова дали бы
        # те же повторы кадров в кусках игры, и ролик не собрался бы никогда (22.12)
        sd = v["seed"] if att == 0 else v["seed"] + 7919 * random.randrange(1, 1 << 20)
        try:
            build(dict(v, seed=sd), tmp)
            bad = _bad(tmp, v)
            if bad:
                raise RuntimeError(f"плохие кадры {bad[:5]}")
            tmp.replace(dest)
            cl.done(key)
            return 1
        except Exception as e:  # noqa: BLE001
            print("ошибка", key, str(e)[-300:], flush=True)
    tmp.unlink(missing_ok=True)
    cl.drop(key)
    return 0


def batch(jobs: int, reverse: bool, wait: bool) -> int:
    from concurrent.futures import ProcessPoolExecutor

    from core.farm_node import Claims, Progress
    if wait:
        while not (WORK / "prep.done").exists():
            time.sleep(20)
    elif not (WORK / "prep.done").exists():
        prep()
    rows = plan()
    for k in range(len(T)):                          # рамка текста — до запуска
        title(k)
    print("роликов:", len(rows), flush=True)
    cl = Claims(WORK / "claims")
    prog = Progress("build_2555_os_24h.py")
    t0, made = time.time(), 0
    with ProcessPoolExecutor(jobs, initializer=_winit) as ex:
        for r in ex.map(_wone, rows[::-1] if reverse else rows, chunksize=1):
            made += r
            if r and made % 25 == 0:
                print(f"  {made} готово здесь, {made / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
            prog("POST-2555 OneState 24 часа: сборка", len(list(cl.d.glob("*.done"))), len(rows))
    prog.close()
    print(f"эта машина собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--wait", action="store_true")
    a = ap.parse_args()
    if a.prep:
        prep()
        return 0
    if a.smoke:
        return smoke()
    return batch(a.jobs, a.reverse, a.wait) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
