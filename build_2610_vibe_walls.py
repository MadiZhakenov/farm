#!/usr/bin/env python3
"""POST-2610 Vibe City — текстволлы pt-BR, правки к 2352 (25.12): 700 TT + 800 YT, промокод SALVE7.

ТЗ то же, что у 2352 (doc «вайб сити текстволы»): 3 истории клиента + наши вариации, лица — в первую очередь купленные
креаторы (парень с котом), также наши купленные лица 2143 и лица Влада; «попробовать разместить по-разному: лицо сверху
игру снизу, лицо затем игра и любые другие версии»; «ПРОМОКОД вставляем».

Правка к 2352: промокод — SALVE7, как в тексте ТЗ (в 2352 стоял ZANESLO); код в последней строке выделен жёлтым.
Раскладки (C и D юзер 25.12 убрал): A лицо сверху / игра снизу · F игра сверху / лицо снизу · B лицо 3 с → игра · E лицо → игра → лицо (развязка
на лице) · C игра + лицо в окошке (стример) · D игра 5 с → лицо.
  python build_2610_vibe_walls.py --test | --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import hashlib
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2352_vibe_walls as P  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID, CODE = "2610", "SALVE7"
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
P.WORK, P.LAY = WORK, LAY
P.TEXTS = {k: (g, t.replace("ZANESLO", CODE)) for k, (g, t) in P.TEXTS.items()}
W, H, FPS, NF, DUR = P.W, P.H, P.FPS, P.NF, P.DUR
SIZES = {"TT": 700, "YT": 800}
YEL = (255, 214, 10, 255)
P.AREA.update({"E": P.AREA["B"], "F": P.AREA["A"]})
P.WIN_Y.update({"E": 420})
E1, E2 = 75, 90                                     # E: лицо 2,5 с → игра 3 с → лицо (то же время + 5,5 с)


def layer(k: int, lay: str, dy: int) -> tuple[Path, int, int]:
    """Стена текста (как 2352) + слово SALVE7 жёлтым в последней строке."""
    LAY.mkdir(parents=True, exist_ok=True)
    px = P.px_for(lay)
    lines = P.pack(k, px)
    a, b = P.AREA[lay]
    hgt = len(lines) * P.adv(px)
    if lay in ("A", "F"):
        y = int(min(max(960 - hgt / 2, a), b - hgt))                 # центр на шве 50/50
    else:
        y = int(min(a + (b - a - hgt) / 2, b - hgt))
    y = int(min(max(y + dy, a), b - hgt))
    hid = hashlib.md5(("\n".join(lines) + f"|{lay}|{y}|y").encode()).hexdigest()[:10]
    png = LAY / f"L{k}_{lay}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x0, y0 = map(int, xy.read_text().split())
        return png, x0, y0
    font = P.R._load_font(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc = font.getmetrics()[0]
    for ln in lines:
        w_ = P.lw(ln, px)
        x = int((W - w_) / 2)
        P.A._draw_line_mixed(img, d, x, y, ln, font, px, P.STROKE)
        if CODE in ln:
            pre = ln[:ln.index(CODE)]
            xo = x + P.lw(pre + "x", px) - P.lw("x", px)
            d.text((xo, y + asc), CODE, font=font, fill=YEL, anchor="ls", stroke_width=P.STROKE, stroke_fill=(0, 0, 0, 255))
        y += P.adv(px)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k}/{lay} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


P.layer = layer


def variant(rng, plat: str, n: int, k: int, lay: str, fsrc: str) -> dict:
    if lay in "ABCD":
        return P.variant(rng, plat, n, k, lay, fsrc)
    face, game = P.pick_face(rng, k, fsrc), rng.choice(P.games())
    if lay == "F":
        segs = [P.seg(rng, "game", game, NF, (W, 960)), P.seg(rng, "face", face, NF, (W, 960))]
    else:                                                            # E
        for _ in range(20):                                          # лицо на весь ролик (короткие клипы — нет)
            if P.tlen(face) * FPS >= NF + 12:
                break
            face = P.pick_face(rng, k, fsrc)
        else:                                                        # у Влада все клипы короче 8 с → наше лицо
            face = P.pick_face(rng, k, "ours")
        f1 = P.seg(rng, "face", face, E1, (W, H))
        f1["f0"] = min(f1["f0"], int(P.tlen(face) * FPS) - NF - 4)
        f2 = dict(f1, f0=f1["f0"] + E1 + E2, nf=NF - E1 - E2)
        segs = [f1, P.seg(rng, "game", game, E2, (P.SQ, P.SQ)), f2]
    return dict(plat=plat, n=n, k=k, lay=lay, fsrc=fsrc, segs=segs, mirror=rng.random() < 0.5,
                dy=rng.choice([0, 0, -20, 20]), music=rng.choice(P.MUSIC), mss=round(rng.uniform(2, 40), 2),
                dim=round(rng.uniform(-0.22, -0.14), 3), blur=rng.choice([8, 10, 12]))


def check_frames(path: Path, v: dict) -> list[int]:
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", "scale=54:96", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16)
    m = fr.mean(axis=(1, 2))
    bad = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    lay = v["lay"]
    face = {"B": set(range(0, 90)), "D": set(range(150, NF)),
            "E": set(range(0, E1)) | set(range(E1 + E2, NF))}.get(lay, set())
    d = np.abs(np.diff(fr.mean(axis=3), axis=0)).mean(axis=(1, 2))
    rep = [i + 1 for i in range(1, len(d) - 1) if d[i] < 0.12 and d[i - 1] > 0.8 and d[i + 1] > 0.8
           and {i - 1, i, i + 1} <= face]
    return bad + rep


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    lay = v["lay"]
    png, tx, ty = layer(v["k"], lay, v["dy"])
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        # 25.12: перемотка в распаковщике (-ss), а не trim с начала файла — иначе каждый кусок распаковывает всё до f0
        ins += G.gpu_input(Path(s["path"]), crop=s["crop"], resize=s["out"], ss=s["f0"] / FPS)
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]fps={FPS},trim=end_frame={s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])

    def full(i: int) -> str:                             # квадрат игры поверх размытого фона из того же кадра
        y = P.WIN_Y[lay]
        return (f"[s{i}]split[w{i}][b{i}];[b{i}]crop=608:1080:236:0,scale=108:192,boxblur={v['blur']}:2,"
                f"scale={W}:{H},eq=brightness={v['dim']}:saturation=0.85,setsar=1[bb{i}];[bb{i}][w{i}]overlay=0:{y},setsar=1[f{i}]")
    if lay in ("A", "F"):
        fc.append("[s0][s1]vstack=inputs=2[bg]")
    elif lay == "B":
        fc.append(full(1) + ";[s0][f1]concat=n=2:v=1:a=0[bg]")
    elif lay == "D":
        fc.append(full(0) + ";[f0][s1]concat=n=2:v=1:a=0[bg]")
    elif lay == "E":
        fc.append(full(1) + ";[s0][f1][s2]concat=n=3:v=1:a=0[bg]")
    else:
        ins += ["-i", str(LAY / "c_mask.png"), "-i", str(P.frame_png())]
        fc.append(full(0) + f";[s1]format=yuva420p[fa];[{n}:v]format=gray,loop=-1:1:0[mk];[fa][mk]alphamerge[fm];"
                  f"[f0][fm]overlay=350:220:shortest=1[g1];[g1][{n + 1}:v]overlay=344:214[bg]")
        n += 2
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty},trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
    fc.append(f"[{n + 1}:a]{P.afx()},{P.loud(v['music'], v['mss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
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


def out_path(plat: str, i: int) -> Path:
    return ROOT / "output" / f"{ID}_vibecity_{CODE}_{plat}_{SIZES[plat]}" / f"{ID}_vibecity_{plat.lower()}_{i + 1:04d}_1.mp4"


LAYS = "ABEF"                                                  # юзер 25.12: C (окошко) и D (игра → лицо) не брать


def plan_rows() -> list[dict]:
    rows = []
    nt = len(P.TEXTS)
    for plat in ("TT", "YT"):
        for i in range(SIZES[plat]):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = (i + (3 if plat == "YT" else 0)) % nt + 1
            lay = LAYS[(i // nt + (2 if plat == "YT" else 0)) % len(LAYS)]
            fsrc = "main" if i % 5 else ("ours" if i % 10 else ("vlad" if P.TEXTS[k][0] == "n" else "ours"))
            rows.append(variant(rng, plat, i, k, lay, fsrc))
    return rows


TESTS = [  # (текст, раскладка, лица, площадка)
    (1, "A", "main", "TT"), (2, "B", "main", "YT"), (3, "E", "main", "TT"), (5, "F", "main", "YT"),
    (6, "C", "main", "TT"), (2, "D", "main", "YT"), (1, "E", "ours", "TT"), (4, "A", "vlad", "YT"),
]


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = [variant(random.Random(f"{ID}-t-{j}"), plat, j, k, lay, fs) for j, (k, lay, fs, plat) in enumerate(TESTS)]
    P.frame_png()
    for v in rows:
        layer(v["k"], v["lay"], v["dy"])

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1}_{v['lay']}_{v['fsrc']}_text{v['k']}.mp4"
        for att in range(4):
            try:
                render(v, dest)
                return dest, v
            except Exception as e:  # noqa: BLE001
                print("ошибка", dest.name, str(e)[-120:], flush=True)
                v = variant(random.Random(f"{ID}-t-{v['n']}-{att}"), v["plat"], v["n"], v["k"], v["lay"], v["fsrc"])
        raise RuntimeError(dest.name)
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, [(Path(s["path"]).stem, s["z"]) for s in v["segs"]], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_vibe_walls.py")
    P.frame_png()
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], v["lay"], v["fsrc"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Vibe City текстволлы SALVE7: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
