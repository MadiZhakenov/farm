#!/usr/bin/env python3
"""1830 June's Journey v2 (юзер 27.11): новые вариации на те же 6 текстов, 500 TT + 500 YT + 20 Instagram, 7 с.
Только UGC клиента (Kristie / Arwen, Dropbox June's Journey) — лица Влада не берём («не знаем, насколько норм…
от джунс это сто проц норм»). «Монтаж немного другой» чем у 1815 (лицо 3 с → со стороны 4 с, текст по центру):
  A «застукали»       со стороны 4.0 → лицо 3.0
  B «три кадра»       лицо 2.0 → со стороны 2.5 → телефон крупно 2.5
  C «крупно первым»   телефон крупно 2.5 → лицо 2.0 → со стороны 2.5
Текст ТЗ дословно, белый с тенью, держится все 7 с, но не по центру: сверху или снизу — с другой стороны от экрана
телефона главного кадра игры (экран не закрываем; положение экрана — phone_pos.json), кадр игры сдвигается кропом
от текста. Окна — разбор output/_work/1830 (BlazeFace + SigLIP каждые 0.25 с, листы проверены, curated.json).
Без банков уникальности (правило 24.11): своё окно/момент/кроп (зум ≤ 1.25) в каждом кадре, раскладка, трек.

  python build_1830_jj_face_side.py --test             → 6 тестов (2 на схему) в output/_work/1830/test + лист
  python build_1830_jj_face_side.py --batch --jobs 6   → output/1830_junes_journey_{TT_500,YT_500,INSTA_20}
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
import build_1831_jj_walls as B  # noqa: E402  (тексты ТЗ, слой текста)
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "1830"
B.WORK, B.LAY = WORK, WORK / "layers"
W, H, FPS = B.W, B.H, B.FPS
DUR = 7.0
NF = int(DUR * FPS)
SRC = ROOT / "downloads" / "1815" / "pool"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
CALM = [NOCID / n for n in ("piano_508963.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "warm_acoustic_232912.mp3")]
CALM += sorted((ROOT / "downloads" / "junes_journey_5" / "music").glob("*.mp3"))   # Pixabay без Content ID (JJ5)
TRACKS = [str(p) for p in CALM if p.exists()]
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "1830_junes_journey_TT_500", "YT": "1830_junes_journey_YT_500", "IG": "1830_junes_journey_INSTA_20"}
ZMAX = 1.25
SCHEMES = {"A": [("wide", 4.0), ("face", 3.0)],
           "B": [("face", 2.0), ("wide", 2.5), ("close", 2.5)],
           "C": [("close", 2.5), ("face", 2.0), ("wide", 2.5)]}
MAIN = {"A": "wide", "B": "close", "C": "close"}              # по какому кадру игры решаем, где текст
_CLOSE = ("IMG_8176", "IMG_8177", "IMG_8346", "IMG_8347", "IMG_8348", "IMG_8171", "4_38_36", "4_45_04", "4_46_05",
          "4_54_32", "4_54_56", "4_55_41", "5_47_04", "5_47_44", "5_48_20")   # телефон с игрой крупно в руках (по листам)
TOP_Y, BOT_Y, BLOCK_MAX = 232, 1518, 640


@functools.lru_cache(maxsize=None)
def pools() -> dict:
    """face / wide / close: окна (clip, a, b, phone_y) из segments.json + curated.json + phone_pos.json."""
    seg = json.loads((WORK / "segments.json").read_text(encoding="utf-8"))
    cur = json.loads((WORK / "curated.json").read_text(encoding="utf-8"))
    pyc = cur["phone_y"]                     # центр экрана по листам (автопоиск путал оранжевые подушки с экраном)

    def bad(lst: dict, c: str, a: float, b: float) -> bool:
        r = lst.get(c)
        return r == "all" or (isinstance(r, list) and [a, b] in r)
    out = {"face": [], "wide": [], "close": []}
    for c, s in seg.items():
        if s["src"] != "client" or c in cur["drop_clips"]:
            continue
        side = [(a, b) for a, b in s["side"] if not bad(cur["reject_side"], c, a, b)]
        if c in cur["face_to_side"]:
            side += [(a, b) for a, b in s["face"]]
        else:
            out["face"] += [dict(clip=c, a=a, b=b, py=None) for a, b in s["face"]
                            if not bad(cur["reject_face"], c, a, b) and b - a >= 3.1]
        for a, b in side:
            if b - a < 4.1:
                continue
            py = next(v for k, v in pyc.items() if k in c)
            out["close" if any(k in c for k in _CLOSE) else "wide"].append(dict(clip=c, a=a, b=b, py=py))
    return out


@functools.lru_cache(maxsize=None)
def layouts(k: int, side: str) -> tuple:
    """Компактный блок (высота ≤ BLOCK_MAX) прижат к верху или низу безопасной зоны: (px, cy, wrap)."""
    out = []
    for wrap in (800, 760, 720):
        ok = [px for px in range(50, 37, -1) if B.block_h(B.T[k], px, wrap) <= BLOCK_MAX]
        for px in ok[:2]:
            h = B.block_h(B.T[k], px, wrap)
            out.append((px, int(TOP_Y + h / 2) if side == "top" else int(BOT_Y - h / 2), wrap))
    return tuple(out)


def crop(rng: random.Random, anchor: str | None) -> tuple:
    """Кроп с зумом ≤ ZMAX. anchor top → кадр прижат к верху исходника (содержимое уезжает вниз), bottom — наоборот."""
    z = rng.uniform(1.0, ZMAX)
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    x0 = int(rng.uniform(0, W - w)) // 2 * 2
    slack = H - h
    f = rng.uniform(0, 0.25) if anchor == "top" else rng.uniform(0.75, 1.0) if anchor == "bottom" else rng.uniform(0, 1)
    y0 = int(slack * f) // 2 * 2
    assert z <= 1.35 + 1e-6
    return (x0, y0, w, h, round(z, 3))


def order_rows() -> list[tuple[str, int]]:
    order, cnt = [], {"TT": 0, "YT": 0, "IG": 0}
    for i in range(sum(COUNTS.values())):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                               ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order


def plan(seed: int = 1830) -> list[dict]:
    rng = random.Random(seed)
    P = pools()
    use = {k: [0] * len(v) for k, v in P.items()}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(B.T) + 1
        sch = "ABC"[(j // len(B.T)) % 3]                     # все тексты проходят через все схемы
        used_clips, side = set(), None
        picked = {}
        # главный кадр игры первым → сторона текста; второй кадр игры — только с телефоном на другой стороне
        for idx in sorted(range(len(SCHEMES[sch])), key=lambda q: SCHEMES[sch][q][0] != MAIN[sch]):
            kind, d = SCHEMES[sch][idx]
            cand = [i for i, w in enumerate(P[kind]) if w["clip"] not in used_clips and w["b"] - w["a"] >= d + 0.1]
            if side and kind != "face":
                ok = [i for i in cand if (P[kind][i]["py"] >= 0.5) == (side == "top")]
                cand = ok or cand
            i = min(cand, key=lambda q: use[kind][q] + rng.random() * 2)
            use[kind][i] += 1
            w = P[kind][i]
            used_clips.add(w["clip"])
            if kind == MAIN[sch]:
                side = "top" if w["py"] >= 0.5 else "bottom"        # телефон внизу → текст сверху, и наоборот
            picked[idx] = dict(kind=kind, clip=w["clip"], t=round(rng.uniform(w["a"], w["b"] - d - 0.05), 2), d=d,
                               py=w["py"], bri=round(rng.uniform(-0.07, -0.02), 3))
        shots = [picked[q] for q in range(len(SCHEMES[sch]))]
        anchor = "top" if side == "top" else "bottom"
        for s in shots:
            s["box"] = crop(rng, anchor if s["kind"] != "face" else None)
        px, cy, wrap = rng.choice(layouts(k, side))
        rows.append(dict(plat=plat, n=n, k=k, sch=sch, side=side, px=px, cy=cy, wrap=wrap, shots=shots,
                         track=rng.randrange(len(TRACKS)), seed=rng.randrange(10 ** 6)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1830_jj_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    png, tx, ty = B.layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(v["seed"])
    mus = TRACKS[v["track"]]
    ss = round(rng.uniform(1.0, max(1.0, B.tlen(mus) - DUR - 1.0)), 2)
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(6):
        ins, fc, labs = [], "", ""
        for i, s in enumerate(v["shots"]):
            x0, y0, w, h, z = s["box"]
            nf = int(round(s["d"] * FPS))
            t = max(0.0, s["t"] - 0.25 * att)               # повтор: другой момент (в исходнике бывает повторённый кадр)
            ins += G.gpu_input(SRC / s["clip"], crop=(x0, y0, w, h) if z > 1.001 else None,
                               resize=(W, H) if z > 1.001 else None, ss=t or None)
            fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,eq=brightness={s['bri']:.3f},tpad=stop_mode=clone:stop_duration=0.3,"
                   f"trim=end_frame={nf},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[s{i}];")
            labs += f"[s{i}]"
        n = len(v["shots"])
        fc += (f"{labs}concat=n={n}:v=1:a=0[bg];[bg][{n}:v]overlay={tx}:{ty}[v];"
               f"[{n + 1}:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4,"
               f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
        cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-filter_complex", fc,
               "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
               *G.CLEAN, str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-300:]
        if r.returncode == 0 and nframes(tmp) == NF and not G.bad_frames(tmp):
            tmp.replace(dest)
            return
        bad = G.bad_frames(tmp) if r.returncode == 0 else []
        err = err or f"кадров {nframes(tmp)}, повторы {bad[:5]}"
        if bad:                                              # повтор кадра в исходнике → этот кадр — из другого окна
            v = json.loads(json.dumps(v))
            edge, k = 0, 0
            for k, s in enumerate(v["shots"]):
                edge += int(round(s["d"] * FPS))
                if bad[0] < edge:
                    break
            s = v["shots"][k]
            rr = random.Random(v["seed"] + att)
            alt = [w for w in pools()[s["kind"]] if w["clip"] != s["clip"] and w["b"] - w["a"] >= s["d"] + 0.1
                   and (s["kind"] == "face" or (w["py"] >= 0.5) == (v["side"] == "top"))]
            w = rr.choice(alt)
            s.update(clip=w["clip"], t=round(rr.uniform(w["a"], w["b"] - s["d"] - 0.05), 2), py=w["py"])
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick, seen = [], {}
    for v in rows:                                     # по 2 на схему, разные тексты, одна — Instagram
        if seen.get(v["sch"], 0) < 2 and v["k"] not in {p["k"] for p in pick if p["sch"] == v["sch"]}:
            seen[v["sch"]] = seen.get(v["sch"], 0) + 1
            pick.append(v)
        if len(pick) == 6:
            break
    pick[-1] = next(v for v in rows if v["plat"] == "IG" and v["sch"] == pick[-1]["sch"])
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    jobs = [(v, out / f"1830_{v['sch']}_t{v['k']}_{v['plat'].lower()}.mp4") for v in pick]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for _, d in jobs:                                  # лист: середина каждого кадра ролика
        v = _
        t = 0.0
        for s in v["shots"]:
            ins += ["-ss", f"{t + s['d'] / 2:.2f}", "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=216:384[x{len(fl)}]")
            t += s["d"]
    n = len(fl)
    per = 8
    lay = "|".join(f"{(i % per) * 216}_{(i // per) * 384}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["side"], " | ".join(f"{s['kind']} {s['clip'][6:30]} {s['t']}" for s in v["shots"]))
    return 0


def batch(jobs: int, reverse: bool) -> int:
    """ПК + ноутбук: план одинаковый (seed), ролики делятся заявками (core.farm_node.Claims) в общей папке."""
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1830_jj_face_side.py")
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
        prog("1830 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
