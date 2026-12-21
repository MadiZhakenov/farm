#!/usr/bin/env python3
"""POST-2361 OneState · повтор мема «POV: Your teammate with no mic is trying to communicate 💀💀» (14.12).

Образец клиента — наш 2169/2183 «no mic» (TikTok 7718656725317913886, #onestatemove12). ТЗ: «докручиваем, оставляем
как есть, мемы накладываем, но на фон больше процесса игры, до 7 с»; 700 TT + 700 YT, без тестов, в ночную очередь.
Сборка — build_2169_nomic.render (одобрена 10.12) с изменениями:
  * 7 с вместо 6 (сцена мема и её звук идут до 8,3 с — герои и звук без обрыва), закрывающая — последние 2 с;
  * фон — только процесс игры OneState (работы: полиция, такси, механик, медики, шахта, кристаллы, армия, дроп с
    дрона, машины, драка с бандой) 2560×1440 → 9:16, без видовых пролётов; окна — с движением (средняя разница
    кадров не ниже медианы файла) и без повторов кадров записи; без зеркала (HUD игры читается);
  * подпись label/outline вперемешку, закрывающая — по кругу из трёх, баннер ONESTATE13 с 1 с.
  python build_2361_os_nomic.py --smoke          → 4 ролика в output/_work/2361/smoke (проверка, не для показа)
  python build_2361_os_nomic.py --batch --jobs 6 [--reverse]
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

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2169_cortisol as C  # noqa: E402
import build_2169_nomic as N  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID, CODE = "2361", "ONESTATE13"
DUR = 7.0
NF = round(DUR * N.FPS)
N.DUR, N.NF = DUR, NF
C.valid = lambda f: _valid(f)                      # N.render проверяет C.valid — у нас 210 кадров
WORK = ROOT / "output" / "_work" / ID
GP = ROOT / "downloads" / "1806" / "newgp" / "16x9"
N.BACK = {f"g_{p.stem.replace('Copy of ', '').lower()}": (p, 0.15, round(float(subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
    capture_output=True, text=True).stdout) - 0.15, 2)) for p in sorted(GP.glob("*.mp4"))}
COUNTS = {"TT": 700, "YT": 700}
CHUNK = 200


def _valid(f: Path) -> bool:
    if not f.exists() or f.stat().st_size < 200_000:
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.split()
    v = [int(x.split(",")[1]) for x in r if x.startswith("video,")]
    return bool(v) and v[0] == NF and any(x.startswith("audio,") for x in r)


def motion(name: str) -> list[float]:
    """Средняя разница соседних кадров (серый 96×96, 30 к/с от t0) — сколько «движа» в окне."""
    import numpy as np
    cache = WORK / f"motion_{name}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    src, t0, t1 = N.BACK[name]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i",
                          str(src), "-vf", f"fps={N.FPS},scale=96:96,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 96).astype(np.int16)
    d = [round(float(x), 3) for x in np.abs(np.diff(f, axis=0)).mean((1, 2))]
    WORK.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(d))
    return d


@functools.lru_cache(maxsize=None)
def windows(nf: int) -> dict:
    """Начала кусков фона длиной nf кадров (шаг 0,1 с): без повторов кадров записи и с движением — не ниже 40-го
    перцентиля окон этого файла и не меньше 1,0 (без стоячих кадров)."""
    import numpy as np
    out = {}
    for b, (_, t0, t1) in N.BACK.items():
        d = np.array(motion(b))
        dd = N.dupmap(b)
        ts = []
        for k in range(int((t1 - t0) * 10)):
            t = round(t0 + k / 10, 2)
            a0 = round((t - t0) * N.FPS)
            if t + nf / N.FPS + 0.3 > t1 or any(a0 - 1 <= x <= a0 + nf + 1 for x in dd):
                continue
            ts.append((t, float(d[a0:a0 + nf].mean())))
        if not ts:
            continue
        lo = max(1.0, float(np.percentile([m for _, m in ts], 40)))
        ok = [t for t, m in ts if m >= lo]
        if ok:
            out[b] = ok
    return out


def segs(rng: random.Random) -> list[tuple]:
    """Фон — 2 (70 %) или 3 куска процесса игры из разных записей, жёсткие склейки; итого ровно NF кадров."""
    k = 2 if rng.random() < 0.7 else 3
    if k == 2:
        a = rng.randint(90, 120)
        lens = [a, NF - a]
    else:
        a, b = rng.randint(62, 78), rng.randint(62, 78)
        lens = [a, b, NF - a - b]
    out, seen = [], set()
    for nf in lens:
        w = windows(nf)
        backs = [x for x in w if x not in seen]
        bk = rng.choices(backs, [len(w[x]) ** 0.5 for x in backs])[0]
        seen.add(bk)
        out.append((bk, rng.choice(w[bk]), round(rng.uniform(-0.3, 0.3), 2), nf))
    return out


def rows() -> list[dict]:
    out = []
    for plat, seed in (("TT", 23611), ("YT", 23612)):
        rng = random.Random(seed)
        for n in range(COUNTS[plat]):
            v = dict(segs=segs(rng), cap=("label", "outline")[n % 2], close=n % len(N.CLOSE))
            k = n // CHUNK
            size = min(CHUNK, COUNTS[plat] - k * CHUNK)
            dest = (ROOT / "output" / f"{ID}_onestate_{CODE}_{plat}_{size}_p{k + 1}" /
                    f"{ID}_onestate_{CODE}_{plat.lower()}_{n + 1:04d}.mp4")
            out.append(dict(key=f"{plat}_{n:04d}", arg=v, dest=dest))
    return out


def alt(r: dict, att: int) -> dict:
    return dict(r, arg=dict(r["arg"], segs=segs(random.Random(f"{r['key']}-{att}"))))


def render_nm(v: dict, dest: Path) -> None:
    """build_2169_nomic.render, но фон — несколько кусков игры подряд."""
    W, H, FPS = N.W, N.H, N.FPS
    ins, fc = [], []
    for i, (b, t, dx, nf) in enumerate(v["segs"]):
        src = N.BACK[b][0]
        _, sw, sh = G.probe(src)
        cw = round(sh * W / H / 2) * 2
        x0 = round((sw - cw) * (0.5 + dx / 2) / 2) * 2
        ins += ["-ss", f"{t:.3f}", "-t", f"{nf / FPS + 0.5:.2f}", *G.gpu_input(src, crop=(x0, 0, cw, sh), resize=(W, H))]
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={FPS},setsar=1,trim=start_frame=1:end_frame={nf + 1},"
                  f"setpts=PTS-STARTPTS[g{i}]")      # 1-й кадр после -ss бывает повтором
    k = len(v["segs"])
    o = k - 1
    ins += ["-t", f"{DUR + 0.4:.2f}", *G.gpu_input(N.BOX_V), "-t", f"{DUR + 0.4:.2f}", *G.gpu_input(N.BOX_A),
            "-i", str(N.LAY / "box_fade.png"), "-i", str(N.LAY / f"cap_{v['cap']}.png"),
            "-i", str(N.LAY / f"close{v['close']}.png"), "-i", str(N.BANNER), "-t", f"{DUR:.3f}", "-i", str(N.MEME)]
    tail = f"trim=end_frame={NF},setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N"
    fc.append("".join(f"[g{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,{tail}[bg]")
    fc.append(f"[{1 + o}:v]fps={FPS},setsar=1,{tail},format=yuva420p[bx];[{2 + o}:v]fps={FPS},setsar=1,{tail},format=gray[ba0];"
              f"[{3 + o}:v]format=gray,loop=loop={NF}:size=1:start=0,{tail}[bf];[ba0][bf]blend=all_mode=multiply[ba];"
              f"[bx][ba]alphamerge[hero];[bg][hero]overlay=0:{N.BOX_Y}[v0];[v0][{4 + o}:v]overlay=0:0[v1];"
              f"[{6 + o}:v]setpts=PTS-STARTPTS+{N.BAN_T}/TB[bn];[v1][bn]overlay=140:{N.BAN_Y}:eof_action=pass[v2];"
              f"[v2][{5 + o}:v]overlay=0:0:enable='gte(t,{DUR - 2})',format=yuv420p[v];"
              f"[{7 + o}:a]asetpts=PTS-STARTPTS,afade=t=out:st={DUR - 0.25}:d=0.25,loudnorm=I=-14:TP=-1.5:LRA=11,"
              f"aresample=48000[a]")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                        "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                        *G.CLEAN, str(dest)], capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stderr[-300:])


def render(r: dict) -> None:
    d = r["dest"]
    d.parent.mkdir(parents=True, exist_ok=True)
    part = d.with_name(d.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    render_nm(r["arg"], part)
    if not _valid(part):
        part.unlink(missing_ok=True)
        raise RuntimeError("не собрался целиком")
    if b := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"битые кадры {b[:6]}")
    part.replace(d)


def prep() -> None:
    if not (N.LAY / "close0.png").exists():
        N.layers()
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(motion, N.BACK))
        list(ex.map(N.dupmap, N.BACK))


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    prep()
    rs = rows()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_nomic.py")
    t0, made, bad = time.time(), [0], []

    def one(r):
        if r["dest"].exists() or not cl.take(r["key"]):
            return
        for att in range(4):
            try:
                render(r if att == 0 else alt(r, att))
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", r["key"], att, str(e)[-300:], flush=True)
                time.sleep(2)
        else:
            cl.drop(r["key"])
            bad.append(r["key"])
            return
        cl.done(r["key"])
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} OneState no mic: сборка", len(list(cl.d.glob("*.done"))), len(rs))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rs[::-1] if reverse else rs))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; ошибок {len(bad)} {bad[:10]}", flush=True)
    return 0


def smoke() -> int:
    prep()
    print({b: len(w) for b, w in windows(105).items()}, flush=True)
    out = WORK / "smoke"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rs = rows()
    pick = [dict(r, dest=out / f"{ID}_{r['key']}_{len(r['arg']['segs'])}seg_{r['arg']['cap']}.mp4") for r in rs[:4] + rs[700:704]]
    t0 = time.time()
    def safe(r):
        try:
            render(r)
            return "ok"
        except Exception as e:  # noqa: BLE001
            return str(e)[-80:]
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(safe, pick))
    for r, x in zip(pick, res):
        print(r["dest"].name, x, [(s[0], s[3]) for s in r["arg"]["segs"]], flush=True)
    print(f"{len(pick)} за {time.time() - t0:.0f} с:", [ (r["dest"].name, [s[0] for s in r["arg"]["segs"]]) for r in pick], flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.smoke:
        return smoke()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
