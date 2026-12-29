#!/usr/bin/env python3
"""POST-2676 (1000 TT + 1000 YT) и POST-2695 (+700) — Матрёшка RP · реакции стримеров · SWAGA. Тот же формат, что принятый
POST-2619 v3 (build_2619_v2.py), но 8 НОВЫХ сцен из других записей клиента + 8 прежних, и новая реакция (Зубарев).

Все окна сцен собраны в один файл scenes.mp4 (1920×886, 30 к/с, ключевой кадр каждые 15) + голоса/звуки игры отдельно —
сборщик 2619 берёт его вместо fix.mp4, времена сцен пересчитываются сами.

  python build_2676_matr.py prep                       один раз: scenes.mp4, голоса, звуки
  python build_2676_matr.py test  --id 2676            по ролику на новую сцену → output/_work/<ID>/qa
  python build_2676_matr.py batch --id 2676 --jobs 4 [--reverse]
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import build_2619_v2 as V
from core import gpu_ffmpeg as G

ROOT = Path(__file__).resolve().parent
W76 = ROOT / "output" / "_work" / "2676"
SC = W76 / "scenes"
SND = W76 / "snd"
SR = 48000
PROJ = {"2676": {"TT": 1000, "YT": 1000}, "2695": {"ALL": 700}}
G1 = ROOT / "downloads" / "matryoshka" / "src" / "gta_video_1.mp4"
F3 = ROOT / "downloads" / "night_1122" / "1738_mat" / "raw3" / "f3.mp4"
# окно сцены: (файл, начало, конец, начало файла звука, осветление ночных записей)
WIN = {"gflip": (G1, 1236.0, 1253.0, 1234, 0), "crash184": (G1, 1344.0, 1361.0, 1340, 0), "spin": (G1, 1414.0, 1431.0, 1412, 0),
       "carsteal": (G1, 566.0, 583.0, 564, 0), "chase": (G1, 3281.0, 3300.0, 3276, 0), "omon": (G1, 3295.0, 3317.0, 3294, 0),
       "njump": (F3, 243.0, 261.0, 243, 1), "nrail": (F3, 716.0, 735.0, 716, 1)}
OLD = {"fine": (193.5, 214.5), "jump": (1275.5, 1292.5), "van": (625.5, 644.0), "flip": (646.5, 664.0), "steal": (298.5, 319.0),
       "left1": (485.0, 496.5), "water": (1492.5, 1511.0), "repair": (847.5, 865.0)}
NEW = json.loads((W76 / "moments_new.json").read_text(encoding="utf-8")) if (W76 / "moments_new.json").exists() else {}
PLAN_NEW = {"gflip": ["K3", "K4", "K10", "P11", "K20"], "crash184": ["K3", "K4", "K10", "P11", "K11"], "spin": ["K3", "K4", "K10", "P11", "K20"],
            "njump": ["K3", "K4", "K10", "P11", "K20"], "nrail": ["K3", "K4", "K10", "K11", "K20"], "carsteal": ["K6", "K7", "K3L"], "chase": ["K6", "K7"],
            "omon": ["K7", "K4", "K6"]}


def offsets() -> dict[str, tuple[float, float]]:
    """Сцена → (её начало в scenes.mp4, начало окна в исходнике)."""
    t, out = 0.0, {}
    for k, w in [(k, (w[1], w[2])) for k, w in WIN.items()] + list(OLD.items()):
        out[k] = (t, w[0])
        t = round(t + w[1] - w[0], 3)
    return out


def shift_moment(m: dict, d: float) -> dict:
    m = copy.deepcopy(m)
    for k in ("e", "peak"):
        if k in m:
            m[k] = round(m[k] + d, 3)
    for k in ("g0", "end", "st_at", "g0_early"):
        if k in m:
            m[k] = tuple(round(x + d, 3) for x in m[k])
    m["lines"] = [(round(a + d, 3), round(b + d, 3), t, p) for a, b, t, p in m["lines"]]
    m["beep"] = [(round(a + d, 3), round(b + d, 3)) for a, b in m.get("beep", [])]
    m["cx"] = [(round(t + d, 3), x) for t, x in m["cx"]]
    return m


def prep() -> None:
    SC.mkdir(parents=True, exist_ok=True)
    jobs = [(k, w[0], w[1], w[2], w[4]) for k, w in WIN.items()] + [(k, V.DL / "fixed" / "fix.mp4", a, b, 0) for k, (a, b) in OLD.items()]
    parts = []
    for k, src, a, b, lit in jobs:
        n, p = round((b - a) * 30), SC / f"{k}.mp4"
        parts.append(p)
        if p.exists():
            continue
        eq = ",eq=gamma=1.35:brightness=0.02:saturation=1.12" if lit else ""
        tmp = SC / f"{k}.part.mp4"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-ss", f"{a:.3f}", "-t", f"{b - a + 0.2:.3f}", "-i", str(src), "-vf",
                            f"fps=30,scale=1920:886:flags=bicubic,setsar=1{eq},format=yuv420p,tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={n},setpts=N/30/TB",
                            "-an", "-r", "30", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-g", "15", "-bf", "0", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True, errors="replace")
        got = V.B.nframes(tmp) if tmp.exists() else 0
        if r.returncode or got != n:
            raise SystemExit(f"{k}: кадров {got} из {n} {r.stderr[-500:]}")
        tmp.replace(p)
        print(k, n, "кадров", flush=True)
    (SC / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(SC / "list.txt"), "-c", "copy", str(SC / "scenes.mp4")], check=True)
    vo, bg = [], []
    for k, w in WIN.items():
        for lst, nm in ((vo, "voc"), (bg, "bg")):
            lst.append(V.B.read_audio(SND / f"{k}_{nm}.wav", w[1] - w[3], w[2] - w[1]))
    for k, (a, b) in OLD.items():
        vo.append(V.B.read_audio(V.V2 / "game_voc.wav", a, b - a))
        bg.append(V.B.read_audio(V.V2 / "game_bg.wav", a, b - a))
    wins = [w[2] - w[1] for w in WIN.values()] + [b - a for a, b in OLD.values()]
    for nm, lst in (("voc", vo), ("bg", bg)):
        x = np.concatenate([np.pad(z[:round(d * SR)], ((0, max(0, round(d * SR) - len(z))), (0, 0))) for z, d in zip(lst, wins)]).astype(np.float32)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "pcm_f32le", str(SC / f"{nm}.wav")], input=x.tobytes(), check=True)
    print("scenes.mp4", sum(wins), "с, кадров", V.B.nframes(SC / "scenes.mp4"), "ждал", round(sum(wins) * 30))


def sub_frames(text: str, color: tuple, px: int) -> list:
    """Субтитр сборщика 2619, но длиннее 24 знаков — две ровные строки (растёт вверх, лицо не закрывает)."""
    from PIL import Image
    w, lines = text.split(), [text]
    if len(text) > 24:
        k = min(range(1, len(w)), key=lambda q: abs(len(" ".join(w[:q])) - len(" ".join(w[q:]))) - (6 if w[q - 1][-1] in ",.!?…" else 0))
        lines = [" ".join(w[:k]), " ".join(w[k:])]
    ims = V.X.text_block([(t, color) for t in lines], px, stroke=5, maxw=720)      # по картинке на строку
    base, step = ims[0], int(px * 1.16)
    if len(ims) > 1:                                                   # снизу поле в высоту строки — блок растёт вверх
        base = Image.new("RGBA", (max(q.width for q in ims), ims[0].height + 2 * step), (0, 0, 0, 0))
        for k, q in enumerate(ims):
            base.alpha_composite(q, ((base.width - q.width) // 2, k * step))
    cv = (int(base.width * 1.16) // 2 * 2, int(base.height * 1.16) // 2 * 2)
    return [V.X._scaled(base, sc, min(1.0, (i + 1) / 2), cv) for i, sc in enumerate([1.14, 1.07, 1.02, 1.0])]


# ------------------------------------------------------------------------------------------------- подмена данных сборщика 2619
def setup(pid: str) -> None:
    off = offsets()
    V.MOMENTS = {k: shift_moment(m, off[k][0] - off[k][1]) for k, m in {**NEW, **{k: V.MOMENTS[k] for k in OLD}}.items()}
    V.PLAN_M = {**PLAN_NEW, **{k: list(V.PLAN_M[k]) for k in OLD}}
    V.CLIPS["Z20"] = dict(f="20_zubarev_zeleniy_fon", look="zub", end=5.84, beep=[(0.0, 0.24)],
                          lines=[(0.0, 2.14, "Б***, она меня когда-нибудь доконает!"), (2.38, 5.74, "У меня и так осталось 12 волос, 11 из них будут седые.")])
    V.COMBOS["K20"] = [("Z20", 0, 0.9, 0.7, 2.6)]
    V.COMBOS["K3L"] = [("M01", 1, 2.0, 0.9, 3.6)]                       # «Хо-хо-хо!» → «Н***!» — после «он в неё сел»
    V.COMBOS["K4"], V.COMBOS["K10"] = [("M03", 0, 0.1, -0.1, 0.7)], [("M06", 0, 0.1, -0.1, 0.7)]
    V.COMBOS["P11"] = [("P11", 3, 0.1, -0.1, 0.7)]
    V.AFTER["Z20"] = ("Z20", 0.0, 0.0)
    V.FIX, V.BG_WAV, V.VOC_WAV = SC / "scenes.mp4", SC / "bg.wav", SC / "voc.wav"
    V.ID, V.COUNTS = pid, PROJ[pid]
    fill0, row0 = V.fill_track, V._row

    def fill(v, track):
        if track and track[0]["clip"] == "Z20":                        # молчащих кусков у клипа нет: выезжает на реплику и уходит
            return [dict(clip=s["clip"], a=s["a"], b=s["b"], c0=s["c0"], rev=False) for s in track]
        return fill0(v, track)

    def row(i, plat, n, alt, ck):
        v = row0(i, plat, n, alt, ck)
        m = V.MOMENTS[v["mid"]]
        if v["combo"] == "K20":                                        # обе фразы целиком
            v["L"] = round(max(v["L"], m["e"] - v["g0"] + 0.95 + 5.95), 3)
            v["side"] = "r"                                            # в исходнике он обрезан справа — срез прячем за край экрана
        rnd = random.Random(f"{pid}-hook-{i}-{alt}")
        v["hook"] = rnd.choice(m["hooks"])
        if "g0_early" in m and v["hook"].startswith("«только"):        # хук про реплику — начинаем с самой реплики
            g = round(rnd.uniform(*m["g0_early"]), 3)
            v["L"], v["g0"] = round(v["L"] + v["g0"] - g, 3), g
        o, w = off[v["mid"]][0], (WIN[v["mid"]][2] - WIN[v["mid"]][1]) if v["mid"] in WIN else OLD[v["mid"]][1] - OLD[v["mid"]][0]
        v["L"] = round(min(v["L"], o + w - 0.55 - v["g0"]), 3)         # не заезжать в соседнюю сцену файла
        return v
    V.fill_track, V._row = fill, row
    seq0 = V.X.seq                                                     # длинные реплики — в две строки, крупно
    V.X.sub_frames = sub_frames
    V.X.seq = lambda kind, key, make, d: seq0(kind + "_2s" if kind in ("gsub", "ssub") else kind, key, make, d)


def plan(pid: str) -> list[dict]:
    """Новые сцены — вдвое чаще прежних (прежние уже ушли в 2619); связки внутри сцены по кругу."""
    slots = [k for p in zip(list(NEW), list(OLD)) for k in (p[0], p[1])] + list(NEW)
    rows, cnt, i = [], collections.Counter(), 0 if pid == "2676" else 100000
    keys = list(V.MOMENTS)
    for pl, n in PROJ[pid].items():
        for k in range(n):
            mid = slots[len(rows) % len(slots)]
            cs = V.PLAN_M[mid]
            q = i                                                      # _row выбирает сцену по номеру — подбираем номер под сцену
            while keys[(q * 5 + q // len(keys)) % len(keys)] != mid:
                q += 1
            ck = cs[cnt[mid] % len(cs)]
            v = V.make_row(q, pl, k, 0, ck, strict=False)
            assert v["mid"] == mid
            cnt[mid] += 1
            rows.append(v)
            i += 17
    return rows


def out_path(pid: str, v: dict) -> Path:
    pl = v["plat"]
    n = PROJ[pid][pl]
    if pl == "ALL":
        return ROOT / "output" / f"{pid}_matreshka_{V.CODE}_{n}" / f"{pid}_matreshka_{v['n'] + 1:04d}.mp4"
    return ROOT / "output" / f"{pid}_matreshka_{V.CODE}_{pl}_{n}" / f"{pid}_matreshka_{pl.lower()}_{v['n'] + 1:04d}.mp4"


def test(pid: str, only: str | None, jobs: int) -> int:
    out = ROOT / "output" / "_work" / pid / "qa"
    out.mkdir(parents=True, exist_ok=True)
    rows = plan(pid)
    want = [tuple(x.split(":")) for x in only.split(",")] if only else [(m, None) for m in NEW]
    pick = [next(r for r in rows if r["mid"] == m and (c is None or r["combo"] == c)) for m, c in want]

    def one(v):
        dest = out / f"{pid}_test_{v['mid']}_{v['combo']}.mp4"
        t = time.time()
        try:
            info = V.build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-700:]}"
        g0 = v["g0"]
        return f"{dest.name}: {v['L']:.1f} с, собран за {time.time() - t:.0f} с | событие на {V.MOMENTS[v['mid']]['e'] - g0:.1f} | " + \
               " / ".join(f"{a:.1f}-{b:.1f} {t}" for a, b, t in sorted([*info["glines"], *[(a, b, "СТРИМЕР " + t) for a, b, t in info["slines"]]]))
    with ThreadPoolExecutor(jobs) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def batch(pid: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rr = plan(pid)
    cl = Claims(ROOT / "output" / "_work" / pid / "claims")
    prog = Progress(f"build_2676_matr.py --id {pid}")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(pid, v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for alt in (0, 0, 1, 2):
            try:
                V.build(v if not alt else V.make_row(v["i"], v["plat"], v["n"], alt), dest)
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        else:
            print("ОШИБКА", key, err, flush=True)
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog(f"POST-{pid} Матрёшка: сборка", made[0], len(rr))
        if made[0] % 20 == 0:
            print(f"{made[0]} готово, {made[0] / max(1, time.time() - t0) * 60:.1f}/мин", flush=True)
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr[::-1] if reverse else rr))
    print("готово", made[0], f"{(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["prep", "plan", "test", "batch"])
    ap.add_argument("--id", default="2676", choices=list(PROJ))
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.mode == "prep":
        prep()
        sys.exit(0)
    setup(a.id)
    if a.mode == "plan":
        rows = plan(a.id)
        print(len(rows), collections.Counter(r["mid"] for r in rows).most_common(), collections.Counter(r["combo"] for r in rows).most_common(), sep="\n")
        sys.exit(0)
    V.make_proxies()
    sys.exit(test(a.id, a.only, a.jobs) if a.mode == "test" else batch(a.id, a.jobs, a.reverse))
