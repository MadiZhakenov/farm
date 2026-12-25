#!/usr/bin/env python3
"""POST-2613 Inspoy — дубль ТЗ 2413 (рождественские образы: наши ИИ-лица B из Flow 18.12 + текст истории → Inspoy в
руке). 500 TT + 500 YT + 10 IG.

Реф instagram.com/reels/DhTtI0ORgS8 — это наш же ролик 2413 (лицо 5,5 с с историей, Inspoy в руке 1 с в конце).
Юзер 25.12: «пусть половина длительности будет югс и половина кадр с телефоном, а то щас всего на 1 секунду в конце»;
«там же нужно лицо наши иишные, а не пинтерест».
  * 7 с: 3,5 с ИИ-лицо (downloads/flow_1812 B1–B5, B8 — как в 2413, текст над головой) → 3,5 с телефон с Inspoy В РУКЕ
    (клиентские записи downloads/inspoy_what/px, только куски с образами на экране, зум ≤ 1,35);
  * текст истории — на весь ролик (и поверх телефона), чтобы успели дочитать;
  * тексты — 7 историй ТЗ 2413 дословно (downloads/tz_1812/2413.txt), переносы по смыслу;
  * звук: TT/IG — рождественский звук TikTok (winter wonderland), сильная доля на переходе к телефону; YT — свежие
    треки без Content ID (downloads/2589/music_fresh), громкий кусок.
  python build_2613_inspoy_xmas2.py --test
  python build_2613_inspoy_xmas2.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1812_walls as B  # noqa: E402

G = B.G
ID = "2613"
FPS, W, H = 30, 1080, 1920
DUR, FDUR = 7.0, 3.5
NF, NF_FACE = int(DUR * FPS), int(FDUR * FPS)
WORK = ROOT / "output" / "_work" / ID
XMAS = ROOT / "downloads" / "xmas_video" / "music" / "winter_wonderland_6754260567562651650.mp3"
FRESH = ROOT / "downloads" / "2589" / "music_fresh"
YT_FRESH = sorted(FRESH.glob("*.mp3"))
COUNTS = {"TT": 500, "YT": 500, "IG": 10}

B.PROJ[ID] = dict(brand="inspoy", dur=DUR, face_dur=FDUR, faces=["B1", "B2", "B3", "B4", "B5", "B8", "B8"],
                  counts=COUNTS, mus="inspoy")
_texts = B.texts
B.texts = lambda pid: _texts("2413" if pid == ID else pid)        # тексты ТЗ 2413 дословно

# телефон в руке: (клип, начало от, до — с; центр телефона по y; зум от, до) — куски с образами на экране (лист 1 к/с);
# в o1b/o2b/o3b телефон мелкий (как в рефе после зума 1,2–1,35), в o4/o4b/o6/o8 и так крупный
HANDS = [("o1b", 9.0, 14.7, 0.45, 1.2, 1.35), ("o1b", 22.0, 28.8, 0.45, 1.2, 1.35), ("o2b", 9.0, 14.7, 0.45, 1.2, 1.35),
         ("o2b", 21.6, 29.8, 0.45, 1.2, 1.35), ("o3b", 10.0, 19.0, 0.45, 1.2, 1.35), ("o3b", 19.0, 29.8, 0.45, 1.2, 1.35),
         ("o4", 3.0, 10.9, 0.55, 1.0, 1.06), ("o4b", 8.0, 15.0, 0.55, 1.0, 1.06), ("o6", 1.5, 7.4, 0.5, 1.0, 1.06),
         ("o6", 9.0, 14.6, 0.5, 1.0, 1.06)]                    # (клип, кусок с образами от–до, с; …); o8 — телефон на весь кадр
_HD: dict = {}


def hand_diffs(name: str) -> list[float]:
    if not _HD and (WORK / "hand_d.json").exists():
        _HD.update(json.loads((WORK / "hand_d.json").read_text(encoding="utf-8")))
    if name not in _HD:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(B.APPDIR / f"{name}.mp4"), "-vf", "scale=54:96", "-f",
                              "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16).mean(axis=3)
        _HD[name] = [round(float(x), 3) for x in np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))]
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "hand_d.json").write_text(json.dumps(_HD), encoding="utf-8")
    return _HD[name]


def window_ok(d: list[float], t0: int, n: int) -> bool:
    """Окно n кадров без одиночного повтора посреди движения (на склейке выглядит как «фриз»)."""
    dd = [9.0] + d[t0:t0 + n - 1] + [9.0]
    return len(dd) == n + 1 and not any(dd[k] < 0.12 and dd[k - 1] > 0.8 and dd[k + 1] > 0.8 for k in range(1, len(dd) - 1))


def hand_window(rng: random.Random, use: dict) -> dict:
    n = NF - NF_FACE
    for name, lo, hi, cy, z0, z1 in sorted(HANDS, key=lambda q: use.get(q[0] + str(q[1]), 0) + rng.random() * 1.5):
        d = hand_diffs(name)
        cands = [t for t in range(int(lo * FPS), int(hi * FPS) - n + 1) if window_ok(d, t, n)]
        if cands:
            use[name + str(lo)] = use.get(name + str(lo), 0) + 1
            t = rng.choice(cands)
            return dict(clip=name, t0=round(t / FPS, 3), **B.rand_box(rng, rng.uniform(z0, z1), cy, 0.02))
    raise RuntimeError("нет окна телефона")


@functools.lru_cache(maxsize=None)
def xmas_hooks(n: int = 6) -> tuple[float, ...]:
    """Сильные доли рождественского трека (после тихого места), разнесённые ≥ 2 с — момент перехода к телефону."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(XMAS), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    e = np.sqrt(np.convolve(a ** 2, np.ones(800) / 800, "same"))[::800]
    cand = sorted(((e[i:i + 3].mean() - e[i - 6:i - 1].mean(), i / 10) for i in range(40, min(len(e) - 60, 400))), reverse=True)
    out: list[float] = []
    for _j, t in cand:
        if all(abs(t - o) >= 2.0 for o in out):
            out.append(round(t, 2))
        if len(out) == n:
            break
    return tuple(sorted(out))


@functools.lru_cache(maxsize=None)
def loud_starts(tr: str) -> tuple[float, ...]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", tr, "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    sec = np.sqrt((x[:len(x) // 8000 * 8000].reshape(-1, 8000) ** 2).mean(1))
    win = np.array([sec[i:i + int(DUR) + 1].mean() for i in range(max(1, len(sec) - int(DUR) - 1))])
    thr = np.percentile(win, 60)
    return tuple(float(i) + 0.5 for i in range(len(win)) if win[i] >= thr and i >= 1) or (0.5,)


def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, face: str | None = None, style: str | None = None) -> dict:
    v = B.variant(rng, ID, plat, n, k, use, face, style)
    v["app"] = hand_window(rng, use)
    if plat == "YT":
        tr = YT_FRESH[(n * 7 + rng.randrange(3)) % len(YT_FRESH)]
        v.update(track=str(tr), ss=round(rng.choice(loud_starts(str(tr))) + rng.uniform(0, 0.8), 2))
    else:
        v.update(track=str(XMAS), ss=round(rng.choice(xmas_hooks()) - FDUR, 2))
    assert v["box"]["z"] <= 1.2 + 1e-6 and v["app"]["z"] <= 1.35 + 1e-6
    return v


def render(v: dict, dest: Path) -> None:
    """Как B.render (2413), но телефон — половина ролика и текст на весь ролик."""
    from core.farm_node import local_dir
    png, tx, ty = B.layer(ID, v)
    b = v["box"]
    ev = lambda x: int(round(x * 2 / 3)) // 2 * 2                    # окно 1080-координат → 720p-заготовка
    src = (B.PXT if v["face"] in B.TALK else B.PX720) / f"{v['face']}.mp4"
    ins = ["-threads", "3", "-i", str(src)]
    fc = [f"[0:v]fps={FPS},trim=start_frame={v['f0']}:end_frame={v['f0'] + NF_FACE},setpts=PTS-STARTPTS,"
          f"crop={ev(b['w'])}:{ev(b['h'])}:{ev(b['x0'])}:{ev(b['y0'])},scale={W}:{H}:flags=bicubic"
          f"{',hflip' if v['mirror'] else ''},format=yuv420p,lutyuv=y='(val-16)*{v['dim']:.3f}+16',"
          f"eq=saturation={v['sat']}:contrast={v['con']},setsar=1[f]"]
    a = v["app"]
    ins += ["-threads", "3", "-ss", f"{a['t0']:.3f}", "-i", str(B.APPDIR / f"{a['clip']}.mp4")]
    fc.append(f"[1:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={NF - NF_FACE},setpts=PTS-STARTPTS,"
              f"crop={a['w']}:{a['h']}:{a['x0']}:{a['y0']},scale={W}:{H}:flags=lanczos,"
              f"eq=saturation={v['sat']},setsar=1,format=yuv420p[ap];[f][ap]concat=n=2:v=1:a=0[fa]")
    ins += ["-i", str(png)]
    fc.append(f"[fa][2:v]overlay={tx}:{ty}[v]")
    fc.append(f"[3:a]{B.afx(DUR)},{B.loud(v['track'], v['ss'], DUR)},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                        "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                        *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {type(e).__name__}") from e
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(",") or 0)
    bad, gp = B.checks(tmp)
    if got != NF or bad or gp > 25:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} / плохие {bad[:5]} / зелёные точки {gp}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(v: dict) -> Path:
    return ROOT / "output" / f"{ID}_inspoy_{v['plat']}_{COUNTS[v['plat']]}" / f"{ID}_inspoy_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def plan() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 261331, "YT": 261332, "IG": 261333}[plat])
        use: dict = {}
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, (i + (3 if plat == "YT" else 0)) % 7 + 1, use))
    return rows


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_inspoy_xmas2.py")
    B.luma()
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Inspoy ИИ-лица + телефон: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


TESTS = [(3, "B8", "TT", "outline"), (1, "B5", "IG", "shadow"), (2, "B1", "TT", "outline"), (3, "B2", "YT", "shadow"),
         (5, "B3", "TT", "outline"), (7, "B4", "YT", "outline")]


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(26131)
    use: dict = {}
    rows = [variant(rng, plat, i, k, use, face, style) for i, (k, face, plat, style) in enumerate(TESTS)]

    def one(v):
        for _att in range(4):
            dest = out / f"{ID}_t{v['n'] + 1}_story{v['k']}_{v['face']}_{v['app']['clip']}_{v['plat'].lower()}.mp4"
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("пересборка", v["n"] + 1, str(e)[-160:], flush=True)
                r2 = random.Random(time.time_ns())
                v = variant(r2, v["plat"], v["n"], v["k"], {}, v["face"], v["style"])
        raise RuntimeError("тест не собрался")

    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, f"| кегль {v['px']} зум {v['box']['z']} | {Path(v['track']).name} {v['ss']}", flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
