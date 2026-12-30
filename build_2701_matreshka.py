#!/usr/bin/env python3
"""POST-2701 Матрёшка (30.12): 700 «слив промокода» TOPCHIK × 9 с + 700 текстволлов ZANESLO × 12 с, свежий зимний футаж.

Повтор 2211/2393 (слив) и 2418 (текстволлы): тексты ТЗ дословно, раскладки приняты раньше. Новое:
  - вся игра — из последних записей клиента (2619/fixed/fix.mp4, куски 2701/seg): зима, кланы, дрифт, слёты с моста и обрыва;
  - событие (слёт, прыжок) всегда внутри куска: слив — на 5–7 с, текстволл — в середине куска;
  - слив D: первые 2,8 с — слёт машины крупно + КАПС-строка → 50/50 с вводом кода;
  - белых плашек нет, снег под текстом текстволлов притемнён (заготовки 2701/segw).

  python build_2701_matreshka.py --prep | --test [слово из имени] | --smoke N | --batch --jobs 6 [--reverse]   (ПК + ноутбук: заявки)
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import core.qos  # noqa: F401
import build_2393_matreshka as L          # слив
import build_2418_matr_walls as T         # текстволлы

B, R = L.B, L.R
ROOT = R.ROOT
WK = ROOT / "output" / "_work" / "2701"
SEG, SEGW = ROOT / "downloads" / "2701" / "seg", ROOT / "downloads" / "2701" / "segw"
SC = json.loads((SEG / "seg.json").read_text(encoding="utf-8"))          # имя: (от, до, событие) — секунды fix.mp4
BG = ROOT / "output" / "_work" / "2619" / "v2" / "game_bg.wav"            # звук игры без голосов, та же шкала
EV = {k: v[2] - v[0] for k, v in SC.items() if v[2]}                      # событие внутри куска, с
LEN = {k: v[1] - v[0] for k, v in SC.items()}
CX = 1170                                                                  # машина/герой — центр кадра 2340
N_LEAK = N_WALL = 700

# ---------------- слив промокода ----------------
TOP = ["fall220", "drift", "cliff", "ride", "snowjump", "sunset", "bridge", "drift2", "lot", "spin"]
FREE = ["drift", "ride", "sunset", "drift2", "lot", "spin"]               # езда без события — после слёта в D
OPEN = {"fall": ("fall220", 1.5), "cliff": ("cliff", 1.3), "bridge": ("bridge", 1.4), "jump": ("snowjump", 1.2)}   # событие на N-й с
R.SRCV.update({k: SEG / f"{k}.mp4" for k in SC})
R.SCENES.update({f"w_{k}": dict(src=k, lo=0.0, hi=LEN[k], cx=0.5) for k in SC})
_face = B.face_path
B.face_path = lambda k: WK / "open" / f"{k}.mp4" if isinstance(k, str) else _face(k)


def open_clip(name: str) -> None:
    """D: слёт квадратом 1080×1080 на размытом фоне того же кадра, 2,8 с."""
    d = WK / "open" / f"{name}.mp4"
    if d.exists():
        return
    d.parent.mkdir(parents=True, exist_ok=True)
    k, at = OPEN[name]
    n0 = round((EV[k] - at) * 30)
    fc = (f"[0:v]trim=start_frame={n0}:end_frame={n0 + 90},setpts=PTS-STARTPTS,crop=800:800:{CX - 400}:280,split[a][b];"
          "[a]scale=1080:1080:flags=lanczos[w];[b]crop=450:800,scale=108:192,boxblur=8:2,scale=1080:1920,"
          "eq=brightness=-0.22:saturation=0.85[g];[g][w]overlay=0:600,setsar=1,format=yuv420p[v]")
    tmp = d.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(SEG / f"{k}.mp4"), "-filter_complex", fc, "-map", "[v]", "-an", "-c:v",
                    "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "15", "-r", "30", str(tmp)], check=True)
    tmp.replace(d)


def dim_clip(k: str) -> None:
    """Игра под текстволл: снег темнее (белый текст читается), меню кланов — как есть."""
    d = SEGW / f"{k}.mp4"
    if d.exists():
        return
    SEGW.mkdir(parents=True, exist_ok=True)
    m = {"clan": 1.0, "terr": 1.0, "sunset": 0.86, "spin": 0.86, "bridge": 0.86}.get(k, 0.78)
    tmp = d.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(SEG / f"{k}.mp4"), "-vf", f"lutyuv=y=16+(val-16)*{m}", "-an", "-c:v",
                    "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "15", "-bf", "0", str(tmp)], check=True)
    tmp.replace(d)


def prep() -> None:
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(open_clip, OPEN))
        list(ex.map(dim_clip, SC))


def plan_leak(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"2701-l-{i}-{salt}")
    lay = "ADBADC"[i % 6]                                                  # поровну A и D, B и C — по одной шестой
    ti = (i // 6 + i % 6 * 3) % len(B.TEXTS)
    opn = list(OPEN)[(i // 6 + i % 6 // 3) % len(OPEN)] if lay == "D" else None
    pool = FREE if lay == "D" else TOP
    k = pool[(i * 5 + i // 6 + salt * 3) % len(pool)]
    if k in EV:                                                            # событие — на 5–7 с (C: до лица)
        S = EV[k] - (rng.uniform(4.0, 5.4) if lay == "C" else rng.uniform(5.0, 6.8))
        S = min(max(S, 0.1), LEN[k] - L.DUR - 0.5)
    else:
        S = rng.uniform(0.1, LEN[k] - L.DUR - 0.5)
    ch = B.ceil_even(1080 / rng.uniform(1.27, R.ZMAX))
    cw = B.even(ch * L.W / L.HT)
    x0 = B.even(CX - cw / 2 + rng.uniform(20, 80))
    track = L.MUSIC[rng.randrange(len(L.MUSIC))]
    return dict(i=i, lay="B" if lay == "D" else lay, kind=lay, style="outline", ti=ti, sid=f"w_{k}", src=k, S=round(R.snap(S, 30), 4),
                crop=[x0, B.even(1080 - ch), cw, ch], z=round(1080 / ch, 4), zi=rng.randrange(2),
                face=opn or 1 + (i // 6 + rng.randrange(3)) % len(B.FACES), fmir=lay != "D" and rng.random() < 0.5,
                track=str(track), m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-3, 3)), 2), wi=rng.randrange(2))


def game_audio(k: str, t0: float, dur: float) -> np.ndarray:
    a = R.load_audio(BG, SC[k][0] + t0, dur)
    lg = R.lufs(a)
    return a * 10 ** ((-17.0 - lg) / 20) if lg > -60 else a


def audio(v: dict, dest: Path) -> None:
    n = L.N * R.SR // L.FPS
    dur, t = n / R.SR, np.arange(n, dtype=np.float32) / R.SR
    game = game_audio(v["src"], v["S"], dur)
    lay, kind = v["lay"], v["kind"]
    if kind == "D":                                                        # открытие — звук самого слёта
        ek, at = OPEN[v["face"]]
        o = game_audio(ek, EV[ek] - at, L.FL + 0.1)
        g = np.clip((t - L.FL) / 0.05, 0, 1)[:, None]
        op = np.zeros_like(game)
        op[:min(len(o), n)] = o[:n]
        game = game * g + op * (1 - g)
    elif lay == "B":
        game *= (0.12 + 0.88 * np.clip((t - L.FL) / 0.12, 0, 1))[:, None]
    elif lay == "C":
        game *= (0.12 + 0.88 * np.clip((L.FS - t) / 0.12, 0, 1))[:, None]
    mu = R.load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    mu *= np.minimum(np.clip(t / 0.12, 0, 1), np.clip((dur - t) / 0.6, 0, 1))[:, None]
    sfx = np.zeros_like(game)
    hits = [(R.POP[v["wi"]], B.OK_AT["B" if lay == "B" else "A"], 0.5, -18.0)]
    if lay in "BC":
        hits.append((R.WHOOSH[v["wi"]], (L.FL if lay == "B" else L.FS) - 0.25, 0.9, -22.0))
    for path, t_, ln, db in hits:
        s = R.load_audio(path, 0.0, ln)
        s *= 10 ** ((db - R.loud_db(s)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s), n - i0)
        sfx[i0:i0 + k] += s[:k]
    mix = game + mu + sfx
    fo = int(0.4 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


L.audio = audio

# ---------------- текстволлы ----------------
T.ID, T.WORK, T.LAY, T.SEG = "2701", WK, WK / "layers", SEGW
T.GAME = {                                                                 # игра по смыслу каждой половины истории
    1: (("ride", "fall220", "drift", "spin"), ("bridge", "sunset", "drift2", "cliff")),
    2: (("lot", "snowball"), ("ride", "spin", "drift2", "sunset")),
    3: (("lot", "mall"), ("drift", "snowjump", "fall220")),
    4: (("snowjump", "drift", "cliff"), ("ride", "bridge", "drift2", "sunset")),
    5: (("clan", "lot", "mall"), ("terr", "snowball", "cliff")),
    6: (("snowball",), ("clan", "terr", "fall220", "ride")),
}
LIM = {"mall": 7.0, "snowball": 22.0}                                      # дальше — плашки «Двигатель выключен», «пожать руку»


def seg_game(rng, scene: str, nf: int, box: tuple[int, int]) -> dict:
    ch = 800
    cw = int(ch * box[0] / box[1]) // 2 * 2
    x = int(CX - cw / 2 + rng.uniform(-30, 50)) // 2 * 2
    last = int(LIM.get(scene, LEN[scene]) * 30) - nf - 3
    f0 = int((EV[scene] * 30) - nf * rng.uniform(0.35, 0.6)) if scene in EV else rng.randint(0, max(0, last))
    return dict(kind="game", path=str(SEGW / f"{scene}.mp4"), f0=min(max(f0, 0), last), nf=nf, crop=(x, 1080 - ch, cw, ch), out=box,
                z=1.35, scene=scene)


T.seg_game = seg_game


def wall_render(v: dict, dest: Path) -> None:
    """Как build_2418.render, но исходник читается с нужного места (-ss), а не с начала: декодер был занят на 99 %."""
    from build_2418_matr_walls import DUR, FPS, G, H, NF, CUT, W, WIN_Y, afx, check_frames, frame_png, layer, loud
    from core.farm_node import local_dir
    lay = v["lay"]
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        ins += ["-ss", f"{max(0.0, (s['f0'] - 0.25) / FPS):.4f}", "-t", f"{s['nf'] / FPS + 0.3:.3f}"]
        ins += G.gpu_input(Path(s["path"]), crop=s["crop"], resize=s["out"])
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    games = [i for i, s in enumerate(v["segs"]) if s["kind"] == "game"]
    fi = next(i for i, s in enumerate(v["segs"]) if s["kind"] == "face")
    if len(games) > 1:
        fc.append("".join(f"[s{i}]" for i in games) + f"concat=n={len(games)}:v=1:a=0[gm]")
    else:
        fc.append(f"[s{games[0]}]null[gm]")

    def full(src: str, out: str) -> str:                 # квадрат игры поверх размытого фона из того же кадра
        y = WIN_Y[lay]
        return (f"[{src}]split[w_{out}][b_{out}];[b_{out}]crop=608:1080:236:0,scale=108:192,boxblur={v['blur']}:2,"
                f"scale={W}:{H},eq=brightness={v['dim']}:saturation=0.85,setsar=1[bb_{out}];"
                f"[bb_{out}][w_{out}]overlay=0:{y},setsar=1[{out}]")
    if lay == "A":
        fc.append(f"[s{fi}][gm]vstack=inputs=2[bg]")
    elif lay == "B":
        fc.append(full("gm", "fg") + f";[s{fi}][fg]concat=n=2:v=1:a=0[bg]")
    elif lay == "D":
        fc.append(full("gm", "fg") + f";[fg][s{fi}]concat=n=2:v=1:a=0[bg]")
    else:
        ins += ["-i", str(WK / "layers" / "c_mask.png"), "-i", str(frame_png())]
        fc.append(full("gm", "fg") + f";[s{fi}]format=yuva420p[fa];[{n}:v]format=gray,loop=-1:1:0[mk];[fa][mk]alphamerge[fm];"
                  f"[fg][fm]overlay=350:220:shortest=1[g1];[g1][{n + 1}:v]overlay=344:214[bg]")
        n += 2
    if v["mode"] == "1":
        png, tx, ty = layer(v["k"], 0, "1", lay, v["dy"])
        ins += ["-i", str(png)]
        fc.append(f"[bg][{n}:v]overlay={tx}:{ty},trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
        n += 1
    else:
        (p1, x1, y1), (p2, x2, y2) = (layer(v["k"], p, "2", lay, v["dy"]) for p in (1, 2))
        ins += ["-i", str(p1), "-i", str(p2)]
        fc.append(f"[bg][{n}:v]overlay={x1}:{y1}:enable='lt(n,{CUT})'[t1];"
                  f"[t1][{n + 1}:v]overlay={x2}:{y2}:enable='gte(n,{CUT})',trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
        n += 2
    fc.append(f"[{n}:a]{afx()},{loud(v['music'], v['mss'])},aresample=44100[a]")
    tdir = local_dir(WK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['mss']:.2f}", "-i", v["music"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(","))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = check_frames(tmp, v)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


T.render = wall_render
# (текст, раскладка, режим, лица)
WT = [(4, "A", "1", "main"), (6, "B", "2", "main"), (1, "D", "2", "ours"), (3, "A", "2", "main"), (5, "B", "1", "ours")]
LT = [0, 1, 2, 5, 16]                                                      # слив: A, D, B, C, D


def plan_wall(i: int) -> dict:
    rng = random.Random(f"2701-w-{i}")
    return T.variant(rng, "ALL", i, i % 6 + 1, "ABD"[i // 6 % 3], "12"[i // 18 % 2], "main" if i % 10 < 7 else "ours")


def test(only: str = "") -> int:
    out = WK / "test"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    jobs = [("l", i, plan_leak(i)) for i in LT]
    jobs += [("w", j, T.variant(random.Random(f"2701-t-{j}"), "ALL", j, k, lay, m, fs)) for j, (k, lay, m, fs) in enumerate(WT)]

    def one(x):
        kind, i, v = x
        if kind == "l":
            d = out / f"2701_sliv_{v['kind']}_{i:02d}_{v['src']}.mp4"
            if only and only not in d.name:
                return ""
            L.render(v, d, WK / "keep" / d.stem)
            r = L.check(v, d)
            return f"{d.name}: ок={r['ok']} " + json.dumps({a: r[a] for a in r if a not in ("ok", "src_dup")})[:200]
        d = out / f"2701_wall_{v['lay']}_m{v['mode']}_t{v['k']}.mp4"
        if only and only not in d.name:
            return ""
        T.render(v, d)
        return f"{d.name}: {[s.get('scene') or Path(s['path']).stem for s in v['segs']]}"

    with ThreadPoolExecutor(4) as ex:
        for s in ex.map(one, jobs):
            if s:
                print(s, flush=True)
    print(f"{time.time() - t0:.0f} с")
    return 0


FOLD = {"l": ROOT / "output" / f"2701_matreshka_TOPCHIK_{N_LEAK}", "w": ROOT / "output" / f"2701_matreshka_ZANESLO_{N_WALL}"}
NAME = {"l": "2701_matreshka_topchik", "w": "2701_matreshka_zaneslo"}


@functools.lru_cache(maxsize=None)
def open_dups(name: str) -> frozenset:
    """Повторы кадров в самой записи клиента (слёты) — не брак сборки. Порог мягче, чем у проверки: после пересжатия
    повтор исходника то проходит её, то нет."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(WK / "open" / f"{name}.mp4"), "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt",
                          "gray", "-"], capture_output=True, check=True).stdout
    d = np.abs(np.diff(np.frombuffer(raw, np.uint8).reshape(-1, 96, 54).astype(np.float32), axis=0)).mean(axis=(1, 2))
    return frozenset(i + 1 for i in range(len(d)) if d[i] < 0.45 * max(d[max(0, i - 1)], d[min(len(d) - 1, i + 1)]))


def build(kind: str, i: int, dest: Path, tdir: Path, salt: int) -> None:
    """Сборка во временную папку машины → проверка → готовый файл одним шагом."""
    tmp = tdir / dest.name
    if kind == "l":
        v = plan_leak(i, salt)
        L.render(v, tmp, tdir / f"k_{i:04d}")
        res = L.check(v, tmp)
        bad = res["bad_frames"]
        if v["kind"] == "D":
            own = open_dups(v["face"])
            bad = [b for b in bad if not {b - 1, b, b + 1} & own]
        if res.get("error") or res["shifts"] or res["junk"] or res["own_rep"] or bad:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"сверка: {res.get('error', '')} сдвиги {len(res['shifts'])} чужие {len(res['junk'])} повторы {len(res['own_rep'])} {bad[:4]}")
    else:
        T.render(plan_wall(i) if not salt else T.variant(random.Random(f"2701-w-{i}-{salt}"), "ALL", i, i % 6 + 1, "ABD"[i // 6 % 3],
                                                        "12"[i // 18 % 2], "main" if i % 10 < 7 else "ours"), tmp)
    part = dest.with_suffix(".part")
    shutil.copyfile(tmp, part)
    os.replace(part, dest)
    tmp.unlink(missing_ok=True)


def batch(jobs: int, reverse: bool, upto: int, out: Path | None = None) -> int:
    from core.farm_node import Claims, Progress, local_dir
    cl = Claims(WK / ("claims" if out is None else "claims_smoke"))
    prog = Progress("build_2701_matreshka.py")
    B.prep()
    T.frame_png()
    fold = {k: out or p for k, p in FOLD.items()}
    for p in fold.values():
        p.mkdir(parents=True, exist_ok=True)
    tdir = local_dir(WK / "jobs")
    tdir.mkdir(parents=True, exist_ok=True)
    rows = [(k, i) for i in range(upto) for k in "lw"]
    made, t0 = [0], time.time()

    def one(x):
        kind, i = x
        key, dest = f"{kind}_{i:04d}", fold[kind] / f"{NAME[kind]}_{i + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        for salt in range(8):
            try:
                build(kind, i, dest, tdir, salt)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, str(e)[-260:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2701 Матрёшка: сборка и проверка ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", nargs="?", const="", default=None)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--smoke", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.batch:
        return batch(a.jobs, a.reverse, N_LEAK)
    if a.smoke:
        return batch(a.jobs, a.reverse, a.smoke, WK / "qa")
    if a.prep:
        prep()
    if a.test is not None:
        return test(a.test)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
