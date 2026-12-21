#!/usr/bin/env python3
"""1991 Drops · «моя песня — это игра?!» (ТЗ 28.11): 500 TT + 500 YT + 500 Instagram, 6 с.

  0.00–2.70  селфи-реакция (Drive «первый кадр лицо» = база 1983: downloads/1983/proxy); последние 0.33 с кадр
             замирает — фронталка переключается
  2.70       смена камеры как на айфоне (SETTLE из 1983, юзер одобрил): жёсткая склейка, задняя камера первые 0.3 с
             тёмная/синяя, не в фокусе, смазана поворотом — и «встаёт»
  2.70–6.00  задняя камера: ноутбук с сайтом Drops в кафе (Drive «второй дропсы», IMG_7817–7822 → downloads/1991/drops_px)
Текст — плашка Snapchat (build_1818_cafe.snap_bar), пары ТЗ дословно: КАПС на селфи → строчная фраза после смены
камеры. Плашка снизу (экран ноутбука — в верхней половине кадра), на одной высоте через склейку.
Музыка — треки Drops (игровые записи 1831 → downloads/1991/music/*.wav), громкость numpy BS.1770 → −13.6 LUFS.
Без банков уникальности (правило 24.11): своё окно/кроп (≤ 1.3)/зеркало селфи, окно и кроп ноутбука, трек, высота плашки.

  python build_1991_drops_snap.py --test            → output/_work/1991/test (6) + лист
  python build_1991_drops_snap.py --batch --jobs 8  → output/1991_drops_{TT_500,YT_500,INSTA_500} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1818_cafe as C  # noqa: E402  (плашка Snapchat)
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "1991"
LAY = WORK / "layers"
FACE = ROOT / "downloads" / "1983" / "proxy"               # 1080×1920 30 к/с h264
DROPS = ROOT / "downloads" / "1991" / "drops_px"           # 1080×1920 30 к/с h264 из 4K HEVC 60 к/с
MUS = ROOT / "downloads" / "1991" / "music"                # 48 кГц стерео wav
W, H, FPS = 1080, 1920, 30
DUR = 6.0
NF = int(DUR * FPS)                                        # 180
NSEL, NFRZ = 71, 10                                        # селфи: 71 живой + 10 замерших (= 2.7 с)
NM = NF - NSEL - NFRZ                                      # ноутбук: 99 кадров (3.3 с)
# смена камеры (замер рефа 1983): (каналы r, g, b, расфокус sigma, смаз по горизонтали px, зум «поворота»)
SETTLE = [(0.45, 0.58, 0.82, 8, 24, 1.10), (0.61, 0.83, 1.10, 6, 14, 1.06), (0.84, 0.84, 0.84, 5, 7, 1.03),
          (0.82, 0.82, 0.82, 4, 3, 1.015), (0.81, 0.81, 0.81, 3, 0, 1.0), (0.95, 0.95, 0.95, 0, 0, 1.0),
          (0.97, 0.97, 0.97, 0, 0, 1.0), (0.98, 0.98, 0.98, 0, 0, 1.0), (0.99, 0.99, 0.99, 0, 0, 1.0)]
COUNTS = {"TT": 500, "YT": 500, "IG": 500}
FOLDER = {"TT": "1991_drops_TT_500", "YT": "1991_drops_YT_500", "IG": "1991_drops_INSTA_500"}
TRACKS = sorted(MUS.glob("*.wav"))

TEXTS = [  # ТЗ дословно: заголовок на селфи → фраза после смены камеры
    ("WAIT WHAT DO YOU MEAN I CAN TURN MY SONG INTO A GAME", "okay hold on i’m literally playing it rn"),
    ("WDYM I CAN MAKE A GAME OUT OF MY OWN MUSIC",
     "i uploaded my track to Drops and now i’m trying to beat my own high score"),
    ("YOU’RE TELLING ME MY DEMO COULD’VE BEEN A GAME THIS WHOLE TIME???", "anyway here’s what Drops made from it"),
    ("NO WAY THAT’S MY SONG IN A GAME I CAN ACTUALLY PLAY", "i just uploaded my track to Drops and this is what came out"),
    ("SORRY WHAT DO YOU MEAN I CAN SEND MY FRIENDS A GAME INSTEAD OF MY DEMO", "same track. now they can play it."),
]

# селфи-реакции (как в 1983): (файл-подстрока, начало окна)
SELFIE = [("Man_Reacts", 0.2), ("Man_Reacts", 3.0), ("Man_Reacts", 6.6),
          ("Woman_Reacts_with_Shock", 0.2), ("Woman_Reacts_with_Shock", 2.8), ("Woman_Reacts_with_Shock", 6.0),
          ("While_Gaming", 1.6), ("While_Gaming", 4.6), ("While_Gaming", 8.4), ("While_Gaming", 10.6),
          ("covers_mouth", 0.1), ("covers_mouth", 3.6), ("covers_mouth", 6.4), ("covers_mouth", 7.9)]
# ноутбук: (клип, начало окна от, до) — без стакана перед экраном и без резких поворотов (лист downloads/1991/sheet)
# (+ центр экрана ноутбука по горизонтали — зум держит экран целиком)
DWIN = [("IMG_7817", 0.0, 0.7, 0.62), ("IMG_7818", 2.0, 12.9, 0.6), ("IMG_7819", 0.0, 13.4, 0.58),
        ("IMG_7820", 0.0, 4.0, 0.52), ("IMG_7822", 0.0, 6.0, 0.5), ("IMG_7822", 13.5, 16.2, 0.5)]
BAR_Y = (1340, 1390)


def face_clip(key: str) -> Path:
    return next(p for p in FACE.glob("*.mp4") if key in p.name)


def wrap_upper(text: str, maxch: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and len(c) > maxch:
            out.append(cur)
            cur = w
        else:
            cur = c
    return out + [cur]


def wrap_bal(text: str, maxch: int) -> list[str]:
    """Столько же строк, сколько у жадного переноса, но строки ровные (без одинокого слова внизу)."""
    n = len(wrap_upper(text, maxch))
    lo = max(len(w) for w in text.split())
    while lo < maxch and len(wrap_upper(text, lo)) > n:
        lo += 1
    return wrap_upper(text, lo)


def bar_png(text: str, y: int) -> Path:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"bar_{hashlib.md5(text.encode()).hexdigest()[:10]}_{y}.png"   # одно имя на всех машинах
    if not png.exists():
        tmp = png.with_suffix(f".{time.time_ns()}.png")
        C.snap_bar(wrap_bal(text, 30 if text.isupper() else 34), y, tmp)
        try:
            tmp.replace(png)
        except (PermissionError, FileNotFoundError):
            tmp.unlink(missing_ok=True)
    return png


# ---------------- громкость: BS.1770-4 в numpy (без loudnorm — он ресемплит в 192 кГц и ест процессор) ----------------
def lufs(x: np.ndarray, sr: int = 48000) -> float:
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


@functools.lru_cache(maxsize=None)
def track_pcm(i: int) -> np.ndarray:
    with wave.open(str(TRACKS[i])) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2)
    return a.astype(np.float32) / 32768


def pick_music(rng: random.Random, i: int) -> tuple[float, float]:
    """Начало куска трека и усиление до −13.6 LUFS (тихие куски — интро/паузы — пропускаем)."""
    a = track_pcm(i)
    n = int(DUR * 48000)
    best = (3.0, -70.0)
    for _ in range(6):
        ss = round(rng.uniform(3.0, len(a) / 48000 - DUR - 1.0), 1)
        lv = lufs(a[int(ss * 48000):int(ss * 48000) + n])
        if lv > best[1]:
            best = (ss, lv)
        if lv > -24:
            break
    return best[0], float(np.clip(-13.6 - best[1], -20, 12))


def box(rng: random.Random, z: float, yfrac: float, cx: float | None = None) -> tuple[int, int, int, int]:
    """Кроп-окно зума z (≤ 1.3) в 1080×1920; по вертикали — ближе к верху (лицо/экран ноутбука);
    cx — центр по горизонтали (экран ноутбука ≈ 0.58 ширины), чтобы зум не срезал экран."""
    assert z <= 1.35 + 1e-6
    w, h = G._even(W / z), G._even(H / z)
    x = rng.uniform(0, W - w) if cx is None else min(max(cx * W - w / 2 + rng.uniform(-40, 40), 0), W - w)
    return (G._even(x), G._even(rng.uniform(0, (H - h) * yfrac)), w, h)


def order_rows() -> list[tuple[str, int]]:
    order, cnt, keys = [], {k: 0 for k in COUNTS}, list(COUNTS)
    for i in range(sum(COUNTS.values())):
        for p in keys[i % len(keys):] + keys[:i % len(keys)]:
            if cnt[p] < COUNTS[p]:
                break
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order


def plan(seed: int = 1991) -> list[dict]:
    rng = random.Random(seed)
    su: dict = {}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        s = min(SELFIE, key=lambda x: su.get(x, 0) + rng.random() * 2)
        su[s] = su.get(s, 0) + 1
        d = rng.choices(DWIN, weights=[b - a + 1.5 for _, a, b, _ in DWIN])[0]
        tr = j % len(TRACKS)
        mss, gain = pick_music(rng, tr)
        rows.append(dict(plat=plat, n=n, k=j % len(TEXTS), sclip=s[0], st=round(s[1] + rng.uniform(0, 0.25), 2),
                         sbox=box(rng, rng.uniform(1.0, 1.12), 0.35), mir=rng.random() < 0.5,
                         dclip=d[0], dt=round(rng.uniform(d[1], d[2]), 2), dbox=box(rng, rng.uniform(1.0, 1.22), 0.5, d[3]),
                         track=tr, mss=mss, gain=round(gain, 2), by=rng.choice(BAR_Y)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1991_drops_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def gin(path: Path, bx: tuple, ss: float, t: float) -> list[str]:
    """Распаковка на видеокарте: кроп + масштаб прямо в h264_cuvid, кадры — в обычную память."""
    x, y, w, h = bx
    a = ["-c:v", "h264_cuvid"]
    if w < W:
        a += ["-crop", f"{y}x{H - y - h}x{x}x{W - x - w}", "-resize", f"{W}x{H}"]
    return a + ["-ss", f"{ss:.3f}", "-t", f"{t:.2f}", "-i", str(path)]


def render(v: dict, dest: Path) -> None:
    head, tail = TEXTS[v["k"]]
    hf = ",hflip" if v["mir"] else ""
    fc = (f"[0:v]settb=1/{FPS},setpts=N,setsar=1{hf},tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={NSEL},"
          f"setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={NFRZ / FPS + 0.2:.3f},"
          f"trim=end_frame={NSEL + NFRZ},format=yuv420p[A];"
          f"[1:v]settb=1/{FPS},setpts=N,setsar=1,tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={NM},"
          f"setpts=PTS-STARTPTS,format=yuv420p,split=2[m0][m1];"
          f"[m0]trim=end_frame={len(SETTLE)},split={len(SETTLE)}" + "".join(f"[s{i}]" for i in range(len(SETTLE))) + ";"
          f"[m1]trim=start_frame={len(SETTLE)},setpts=PTS-STARTPTS[mm];")
    segs = "[A]"
    for i, (r, g, b, sig, mot, z) in enumerate(SETTLE):
        f = f"[s{i}]trim=start_frame={i}:end_frame={i + 1},setpts=PTS-STARTPTS"
        if z > 1:                                          # кадр ещё «доворачивается»: крупнее и сдвинут вправо
            sw, sh = int(W * z) // 2 * 2, int(H * z) // 2 * 2
            f += f",scale={sw}:{sh},crop={W}:{H}:{(sw - W) // 5}:{(sh - H) // 2}"
        if mot:
            f += f",avgblur=sizeX={mot}:sizeY=1"
        if sig:
            f += f",gblur=sigma={sig}"
        fc += f + f",colorchannelmixer=rr={r}:gg={g}:bb={b},format=yuv420p,setsar=1[g{i}];"
        segs += f"[g{i}]"
    cut = (NSEL + NFRZ) / FPS - 0.01
    fc += (f"{segs}[mm]concat=n={len(SETTLE) + 2}:v=1:a=0,settb=1/{FPS},setpts=N,format=yuv420p[bg];"
           f"[bg][2:v]overlay=0:0:enable='lt(t,{cut:.3f})'[o1];"
           f"[o1][3:v]overlay=0:0:enable='gte(t,{cut:.3f})',format=yuv420p[v];"
           f"[4:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,volume={v['gain']:.2f}dB,afade=t=in:d=0.12,"
           f"afade=t=out:st={DUR - 0.4}:d=0.4,alimiter=limit=0.84:level=0,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *gin(face_clip(v["sclip"]), v["sbox"], v["st"], 2.8),
           *gin(DROPS / f"{v['dclip']}.mp4", v["dbox"], v["dt"], 3.6),
           "-i", str(bar_png(head, v["by"])), "-i", str(bar_png(tail, v["by"])),
           "-ss", f"{v['mss']:.1f}", "-t", f"{DUR + 0.2:.1f}", "-i", str(TRACKS[v["track"]]),
           "-filter_complex", fc, "-map", "[v]", "-map", "[aud]",
           "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


def prep_bars() -> None:
    for head, tail in TEXTS:                                # плашки заранее — без гонки потоков/машин
        for y in BAR_Y:
            bar_png(head, y), bar_png(tail, y)


def test() -> int:
    rows = plan()
    prep_bars()
    pick, seen = [], set()
    for v in rows:                                         # 6 тестов: все 5 пар + разные окна ноутбука/селфи
        key = (v["k"], v["dclip"])
        if v["k"] not in {p["k"] for p in pick} or (len(pick) >= 5 and key not in seen):
            pick.append(v)
            seen.add(key)
        if len(pick) == 6:
            break
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"1991_t{v['k'] + 1}_{v['sclip'][:12]}_{v['dclip']}_{v['plat'].lower()}.mp4") for v in pick]
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    print(f"6 тестов за {time.time() - t0:.1f} с")
    ins, fl = [], []
    for _, d in jobs:
        for t in (1.2, 2.6, 2.72, 2.8, 2.95, 4.5):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=180:320[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 6) * 180}_{(i // 6) * 320}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["dt"], v["dbox"], v["track"], v["mss"], v["gain"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    prep_bars()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1991_drops_snap.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("1991 Drops: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
