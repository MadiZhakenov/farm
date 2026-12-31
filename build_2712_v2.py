#!/usr/bin/env python3
"""POST-2712 Колибри v2 (правка юзера 31.12): игра Idle Bank Tycoon — на ВЕСЬ экран, поверх только вырезанный мем или
вырезанная девушка без фона. Ни чёрных полос, ни комнат, ни белых контуров; мем внизу, игра и кнопка UPGRADE видны.
  python build_2712_v2.py --test | --batch --jobs 6 [--reverse]     (ПК + ноутбук: заявки)     вырезки — prep_2712_cut.py"""
from __future__ import annotations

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

import build_2712_kolibri as K
from core import gpu_ffmpeg as G
from core.farm_node import Claims, Progress, local_dir

WK, CUT, FPS, W, H = K.WK, K.WK / "cut", 30, 1080, 1920
NAME = "2712_kolibri_IdleBankTycoon_500"
OUT = WK / "v2" / NAME                                              # готовая партия встаёт на место старой одним шагом
DIM = 0.86                                                          # ТЗ: «gameplay full screen and a bit darker»
HAPPY = ["scuba", "bdog", "kit", "clap"]
MEMES = {1: ["tired", "scream", "crunch", "stare", "goat"], 2: ["scuba", "bdog", "kit", "clap"], 3: ["goat", "scuba", "stare", "crunch"],
         4: ["stare", "goat", "scream", "crunch", "tired"], 5: ["stare", "clap", "bdog", "scuba"], 6: ["scream", "tired", "stare", "goat"]}
LAYS = {1: "M", 2: "MMMG", 3: "M", 4: "MG", 5: "MG", 6: "M"}
FACES = {1: ["P4", "P5", "P6"], 2: ["I1", "I3", "I5", "I6", "P4", "P6"], 4: ["P4", "P5", "P6"], 5: ["I2", "I4", "I7", "I6", "P4", "P5"]}
GAME = {1: ("map", None), 2: ("map", None), 3: ("up", None), 4: ("map", None), 5: ("map", ("bank-06", "bank-11")), 6: ("map", ("new-account.mp4",))}


@functools.lru_cache(maxsize=None)
def info(name: str) -> dict:
    return json.loads((CUT / f"{name}.json").read_text())


def spot(rng, name: str, kind: str, mir: bool) -> tuple[int, int]:
    """Верхний левый угол вырезки: срезанные края записи — ровно к краю экрана, целый зверь — над подписью приложения."""
    j = info(name)
    l, r = (j["r"], j["l"]) if mir else (j["l"], j["r"])
    free = W - j["w"]
    if l and r:
        x = free // 2
    elif l:
        x = 0
    elif r:
        x = free
    elif kind == "up":                                              # справа — кнопка UPGRADE и цена
        x = rng.randint(0, 24)
    else:
        x = round(free * rng.choice((0.22, 0.4, 0.5, 0.6, 0.78)))
    y = H - j["h"] if j["b"] else (1610 - j["h"] + rng.choice((-30, -10, 10, 30)) if kind == "map" else 1830 - j["h"])
    return x, y


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"2712v2b-{i}-{salt}{'x' if i == 389 else ''}")          # 389 совпадал с 317
    ti, j = i % 6 + 1, i // 6
    L = LAYS[ti]
    lay = L[j % len(L)]
    rank = j // len(L) * L.count(lay) + L[:j % len(L)].count(lay)
    v = dict(i=i, ti=ti, lay=lay, mir=rng.random() < 0.5)
    n = rng.randint(200, 240)
    kind, only = GAME[ti]
    if lay == "M" and ti in (2, 4, 5) and rng.random() < 0.3:
        kind = "up"                                                 # крупно прокачка — тоже приятно смотреть
    if lay == "G":
        f = FACES[ti][rank % len(FACES[ti])]
        v["who"], v["f0"] = f"{f}_map", rng.randint(*K.F0.get(f, (0, 8)))
        s, r = K.SOUND[rng.randrange(len(K.SOUND))]
        v["snd"] = (str(s), round(rng.uniform(*r), 2))
        n = min(n, info(v["who"])["n"] - v["f0"])
    else:
        m = MEMES[ti][rank % len(MEMES[ti])]
        if m == "clap":
            kind = "map"                                            # чёрный кот на тёмной панели прокачки не виден
        if kind == "up":
            v["mir"] = bool(info(f"{m}_up")["r"])                   # мем всегда слева, под текстом карточки
        v["who"], v["f0"] = f"{m}_{kind}", 0
        v["snd"] = (str(K.PAN / f"{m}.wav"), 0.0)
        if ti == 1:                                                 # «8:59» — улыбка или весёлый зверь, «9:05» — срыв
            v["split"] = rng.randint(62, 74)
            v["intro"] = (f"{FACES[1][j // 2 % 3]}_map", rng.randint(0, 8)) if j % 2 == 0 else (f"{HAPPY[j // 2 % 4]}_map", 0)
            v["xy0"] = spot(rng, v["intro"][0], "map", v["mir"])
            n = min(n, v["split"] + info(v["who"])["n"])
        else:
            n = min(n, info(v["who"])["n"])
    v["xy"] = spot(rng, v["who"], kind, v["mir"])
    v["n"], v["kind"], v["dy"] = n, kind, rng.choice((-24, -12, 0, 12))
    rr = K.runs(kind, only)
    k, a, b = rng.choices(rr, [max(b - a - n / FPS, 0.01) for _, a, b in rr])[0]
    v["game"] = (k, round(rng.uniform(a, max(a + 0.01, b - n / FPS)), 2))
    return v


def text(v: dict, first: bool) -> Path:
    y0, y1 = (352, 672) if v["kind"] == "map" else (236, 640)       # под карточками заданий / над панелью прокачки
    y0, y1 = y0 + v["dy"], y1 + v["dy"]
    p = local_dir(WK / "txt") / f"v2_{v['kind']}_{v['ti']}_{v['dy']}_{int(first)}.png"
    with K._TL:
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f"{p.stem}.{os.getpid()}.tmp.png")
            K.text_png(K.TXT[v["ti"]], tmp, y0, y1, True, hi=64, **(dict(keep=1) if first else {}))
            os.replace(tmp, p)
    return p


def render(v: dict, tmp: Path) -> None:
    from core.gpu_slots import gpu_slot
    n, dur, cut = v["n"], v["n"] / FPS, v.get("split", 0)
    ins, fc, cnt = [], [], [0]

    def add(a: list) -> int:
        ins.extend(a)
        cnt[0] += 1
        return cnt[0] - 1
    g = add(["-t", f"{dur + 0.3:.2f}", *G.gpu_input(K.gsrc(v["game"][0]), ss=v["game"][1])])
    fc.append(f"[{g}:v]fps=30,trim=end_frame={n},setpts=N/(30*TB),colorchannelmixer=rr={DIM}:gg={DIM}:bb={DIM},setsar=1,format=yuv420p,settb=1/30[g]")
    mir = ",hflip" if v["mir"] else ""

    def cutout(name, f0, k, xy, src, dst, start):
        w = info(name)["w"]
        c = add(["-i", str(CUT / f"{name}.mp4")])
        fc.append(f"[{c}:v]trim=start_frame={f0}:end_frame={f0 + k},setpts=N/(30*TB)+{start}/(30*TB),split[c{c}][m{c}];[c{c}]crop={w}:ih:0:0{mir},format=yuv420p[cc{c}];"
                  f"[m{c}]crop={w}:ih:{w}:0{mir},format=gray[mm{c}];[cc{c}][mm{c}]alphamerge[st{c}];"
                  f"[{src}][st{c}]overlay={xy[0]}:{xy[1]}:eof_action=pass:enable='between(n,{start},{start + k - 1})'[{dst}]")
    if cut:
        cutout(*v["intro"], cut, v["xy0"], "g", "g1", 0)
        cutout(v["who"], v["f0"], n - cut, v["xy"], "g1", "b", cut)
    else:
        cutout(v["who"], v["f0"], n, v["xy"], "g", "b", 0)
    t = add(["-i", str(text(v, False))])
    if cut:
        t2 = add(["-i", str(text(v, True))])
        fc.append(f"[b][{t2}:v]overlay=0:0:enable='lt(n,{cut})'[b2];[b2][{t}:v]overlay=0:0:enable='gte(n,{cut})'[v]")
    else:
        fc.append(f"[b][{t}:v]overlay=0:0[v]")
    fade = f"afade=t=out:st={dur - .25:.3f}:d=0.25"
    s, ss = v["snd"]
    if cut:
        c = cut / FPS
        who = v["intro"][0].rsplit("_", 1)[0]
        i0, is0 = (K.TREND / "paper_moon_static_7684150368565250075.mp3", 20.0) if who[0] in "PI" else (K.PAN / f"{who}.wav", 0.0)
        a0, a1 = add(["-ss", f"{is0}", "-i", str(i0)]), add(["-i", s])
        fc += [f"[{a0}:a]{K.norm(c)},apad,atrim=0:{c:.3f},{K.loud(i0, is0, c, -16)}[x]", f"[{a1}:a]{K.norm(dur - c)},apad,atrim=0:{dur - c:.3f},{K.loud(Path(s), 0, dur - c, -14.5)}[y]",
               f"[x][y]concat=n=2:v=0:a=1,{fade}[a]"]
    else:
        a0 = add(["-ss", f"{ss}", "-i", s])
        fc.append(f"[{a0}:a]{K.norm(dur)},apad,atrim=0:{dur:.3f},{K.loud(Path(s), ss, dur, -14.5)},{fade}[a]")
    with gpu_slot():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-t", f"{dur:.3f}",
                            "-r", "30", *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])


def verify(v: dict, f: Path) -> None:
    """Каждый кадр: число, пустые; полоса игры между текстом и мемом — кадр в кадр с исходником; мем на месте; громкость."""
    n = v["n"]
    o = K.gray(["-i", str(f), "-vf", "crop=1080:170:0:704,scale=60:10:flags=area"], 10)
    if len(o) != n:
        raise RuntimeError(f"кадров {len(o)} из {n}")
    e = K.gray(["-ss", f"{v['game'][1]}", "-t", f"{n / FPS + .4:.2f}", "-i", str(K.gsrc(v["game"][0])), "-vf", "fps=30,crop=1080:170:0:704,scale=60:10:flags=area"], 10) * DIM
    z = lambda x: x - x.mean(axis=(1, 2), keepdims=True)  # noqa: E731
    k = min(n, len(e))
    d = abs(z(o)[:k] - z(e)[:k]).mean(axis=(1, 2))
    if k < n - 1 or (d > 9).sum() > 2:
        raise RuntimeError(f"игра не совпала с исходником: {int((d > 9).sum())} кадров, макс {d.max():.1f}")
    j = info(v["who"])                                              # мем: ни один кадр не пропал — область отличается от чистой игры
    cx, cy = v["xy"][0] + j["w"] // 2 - 90, v["xy"][1] + j["h"] // 2 - 60
    a = [K.gray([*q, "-vf", f"{p}crop=180:120:{cx}:{cy},scale=60:40:flags=area"], 40) for q, p in
         ((["-i", str(f)], ""), (["-ss", f"{v['game'][1]}", "-t", f"{n / FPS + .4:.2f}", "-i", str(K.gsrc(v["game"][0]))], "fps=30,"))]
    lost = [x for x in range(v.get("split", 0), k) if abs(a[0][x] - a[1][x] * DIM).mean() < 4]
    if len(lost) > n * 0.3:
        raise RuntimeError(f"мема не видно на {len(lost)} кадрах")
    bad = G.bad_frames(f)
    if [x for x in bad if x < 3] or len(bad) > 12:
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    lu = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    if not -17 <= lu <= -12:
        raise RuntimeError(f"громкость {lu}")


def batch(jobs: int, rev: bool, rows: list[int], out: Path, cd: str) -> None:
    cl, prog = Claims(WK / cd), Progress("build_2712_v2.py")
    out.mkdir(parents=True, exist_ok=True)
    td = local_dir(WK / "jobs2")
    td.mkdir(parents=True, exist_ok=True)
    made, t0 = [0], time.time()

    def one(i):
        key, dest = f"{i:04d}", out / f"2712_kolibri_{i + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        tmp = td / dest.name
        for salt in range(6):
            v = plan(i, salt)
            try:
                render(v, tmp)
                verify(v, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, v["lay"], v["ti"], v["who"], v["game"], str(e)[-260:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        part = dest.with_suffix(".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, .01)
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2712 Колибри, правка: игра на весь экран ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if rev else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 6
    P = [plan(i) for i in range(500)]
    keys = {(p["ti"], p["who"], p["game"], p.get("intro", (0,))[0]) for p in P}
    assert len(keys) == 500, f"повторы планов: {500 - len(keys)}"
    if "--batch" in sys.argv:
        batch(jobs, "--reverse" in sys.argv, list(range(500)), OUT, "claims_v2")
    else:
        shutil.rmtree(WK / "claims_v2t", ignore_errors=True)
        batch(jobs, False, [int(a) for a in sys.argv[1:] if a.isdigit()] or list(range(24)), WK / "v2" / "test", "claims_v2t")
