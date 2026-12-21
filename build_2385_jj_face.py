#!/usr/bin/env python3
"""POST-2385 June's Journey (15.12) — текстволлы «лицо → мама играет», 6 с, 500 TT + 1000 YT.

ТЗ: «на первый кадр лицо, на второй играющую в игру женщину». 8 историй дословно, весь текст сразу, белый с чёрной
обводкой без тени (правило 2128). Кадр 1 — лицо (клиентская UGC «Video Nov 17», крупные планы с живой мимикой; текст
лицо закрывать может — исключение для текстволлов). Кадр 2 — Kristie играет в June's Journey (окна 2128/2186 с
положением телефона): стена текста — на стороне без телефона, телефон зумом/сдвигом уводится с текста.
Сборщик — на основе build_2186_jj_granny.py (раскладка текста, переносы по предложениям, музыка без Content ID).

  python build_2385_jj_face.py --test            → output/_work/2385/test (8 роликов, по одному на текст) + лист
  python build_2385_jj_face.py --batch --jobs 7  → output/2385_junes_journey_{TT,YT}_200_p*/…
"""
from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2186_jj_granny as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

M = B.M
W, H, FPS, DUR = B.W, B.H, B.FPS, 6.0
NF = int(DUR * FPS)
SRC = B.SRC
WORK = ROOT / "output" / "_work" / "2385"
COUNTS = {"TT": 500, "YT": 1000}

T = [  # ТЗ 15.12 дословно (номера убраны; перенос после первой фразы — пробел, строки режутся по предложениям)
    'it’s 4:38, my aunt’s coming for dinner at 5, and my mom is still on the couch. i go over to ask if she needs help and she’s playing June’s Journey. she goes “dinner’s in the oven. your brother said he’d set the table.” i look over and he’s watching football. mom goes “i’m waiting to see if you ask him or just do it yourself.” be honest, are you setting the table or calling him in?',
    'my mom just took paper plates out of a grocery bag and said “these are for christmas.” i think she means for the kids. nope. she’s playing June’s Journey while i unpack the groceries and she goes “last year you were all watching a movie while i washed fourteen plates.” i tell her i’ll do the dishes this year. she looks up and goes “you said that last year.” would you give her one more reason to trust you or just put the paper plates away for christmas?',
    'it’s the middle of december and my mom just put my dad’s unwrapped gifts on his side of the bed. he asks what they’re doing there. she’s on the couch playing June’s Journey and goes “you said you wanted to get everyone something this year. there it is.” he says he doesn’t know how to wrap. she points to the little gift bag she left on top. he looks at me like i’m supposed to help. would you wrap them with him or let him figure out the gift bags?',
    'i came over to help my mom plan christmas dinner and she handed me a pizza menu. i laugh because she makes the same dinner every year. she goes right back to June’s Journey and says “you can make the turkey if you want. i’d like to sit down before everyone’s done eating.” now my aunt’s texting me about what time she should come over to help “carve.” do i tell her we’re ordering pizza or offer to make the turkey myself?',
    'i’ve been waiting 20 minutes for my mom to help me untangle the christmas lights. i go looking for her and she’s playing June’s Journey with my grandma. i’m about to say “mom, you promised” when grandma holds up one finger and goes “i found the last thing yesterday. it’s her turn.” the lights are still in a knot on the floor. but grandma’s already got the phone angled so mom can see better. would you interrupt them or go untangle the lights yourself?',
    'my son found the christmas presents in my mom’s closet and she’s trying to negotiate with him. i hear “one hint, no touching” from the other room. she’s playing June’s Journey and he’s sitting next to her listing everything he thinks is in the bags. i ask why she’s giving him hints. she goes “because if he guesses wrong he’ll stop looking.” he just asked me if the biggest bag is a bike. it’s a sweater. do i let grandma keep this going or move the presents while he’s distracted?',
    'i brought cookies to my mom’s and she just told me “those are for christmas.” christmas is ten days away. i made them THIS MORNING. she’s on the couch playing June’s Journey with the tin next to her, explaining how we need to save them for company. then she opens it, picks the one with the most frosting and breaks it in half for us. i go “i thought we were saving them.” she goes “you want your half or not?” would you open the whole tin now or save the rest?',
    'we’re supposed to take our christmas card photo in ten minutes and my mom just took her shoes off. i ask what she’s doing. she’s playing June’s Journey with my aunt and goes “she only stopped by to drop off a bag. i haven’t seen her in three weeks.” from the hallway my brother yells that he has to leave soon. mom looks at the screen, then at me, and says “can we just take the picture in here?” are you making everyone get up for the photo or taking it on the couch?',
]
B.T = T                                                     # раскладка/переносы/слой текста — функциями 2186
B.WORK, B.LAY = WORK, WORK / "layers"
B.REGION = {"top": (215, 1150), "bottom": (740, 1530)}     # тексты длиннее 2186 → стена выше, телефон уводим зумом
B.AFX = f"atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.3,afade=t=out:st={DUR - 0.7}:d=0.7"
B.DUR = DUR

# лицо: клиентская UGC «Video Nov 17» — крупные планы с живой мимикой (лист output/_work/2385_faces.jpg)
FACE = [("4_33_39_PM", 0.0, 3.6), ("4_34_02_PM", 0.0, 6.6), ("4_34_34_PM", 0.2, 5.4), ("4_34_44_PM", 0.0, 4.2),
        ("5_29_01_PM", 0.0, 6.6)]
HALF = 0.09                                                 # полувысота телефона в кадре «играет» (доля высоты)


def face_clip(s: str) -> str:
    return f"broll_Video_Nov_17_2026,_{s}.mp4"


def plan(seed: int = 2385) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    rows = []

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.5)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    order = sorted([(p, n) for p, c in COUNTS.items() for n in range(c)], key=lambda r: ((r[1] + 0.5) / COUNTS[r[0]], r[0]))
    for j, (plat, n) in enumerate(order):
        k = j % len(T)
        width = rng.choice(B.WIDTHS["stroke"])
        sa = round(rng.uniform(2.7, 3.3), 2)
        seg = (sa, round(DUR - sa, 2))
        ok = []                                             # окна «играет», где телефон уходит со стены текста
        # текст снизу (сцены A, B: телефон в верхней половине) — тогда и лицо в кадре 1 остаётся открытым
        for w in [w for w in B.GRAN if B.SIDE[w[0]] == "bottom"] if k >= 0 else B.GRAN:
            if w[3] - w[2] < seg[1] + 0.3:
                continue
            side = B.SIDE[w[0]]
            pl = B.place(w[4], HALF, side, B.wall_frac(k, side, width, "stroke"), 1.0, 1.3, rng)
            if pl[2]:
                ok.append((w, side, pl))
        assert ok, f"нет кадра «играет» мимо текста {k}"
        w, side, (z2, y2, _, pos) = least(ok, lambda x: "g" + x[0][1] + str(x[0][2]))
        t2 = round(rng.uniform(w[2], w[3] - seg[1] - 0.2), 2)
        f = least(FACE, lambda x: "f" + x[0])
        t1 = round(rng.uniform(f[1], max(f[1], f[2] - seg[0] - 0.1)), 2)
        z1 = round(rng.uniform(1.0, 1.15), 3)
        y1 = int(H * (z1 - 1) * rng.uniform(0.2, 0.5)) // 2 * 2
        assert max(z1, z2) <= 1.35
        rows.append(dict(plat=plat, n=n, k=k, width=width, side=side, seg=seg,
                         face=dict(clip=face_clip(f[0]), t=t1, z=z1, yoff=y1),
                         play=dict(clip=B.clip(w[1]).name, t=t2, z=z2, yoff=y2, pos=pos, push=rng.random() < 0.5),
                         grade=rng.choice(list(B.GRADES)), track=j % len(M.TRACKS),
                         mss=round(rng.uniform(3.0, 40.0), 1), mirror=rng.random() < 0.4))
    return rows


def out_path(v: dict) -> Path:
    """Папки по 200 (юзер 24.11): TT 200_p1, 200_p2, 100_p3; YT 200_p1…p5."""
    k = v["n"] + 1
    i = (k - 1) // 200 + 1
    size = min(200, COUNTS[v["plat"]] - (i - 1) * 200)
    return ROOT / "output" / f"2385_junes_journey_{v['plat']}_{size}_p{i}" / f"2385_jj_{v['plat'].lower()}_{k:04d}.mp4"


def render(v: dict, dest: Path) -> None:
    a, b = int(round(v["seg"][0] * FPS)), NF - int(round(v["seg"][0] * FPS))
    grade = B.GRADES[v["grade"]]

    def gin(sg: dict, d: float) -> list:
        z = sg["z"]
        crop = (int(round((W * z - W) / 2 / z)), int(round(sg["yoff"] / z)), int(round(W / z)), int(round(H / z)))
        crop = tuple(x // 2 * 2 for x in crop)
        return ["-ss", f"{sg['t']:.2f}", "-t", f"{d:.2f}", *G.gpu_input(SRC / sg["clip"], crop=crop, resize=(W, H))]

    def chain(i: int, nfr: int, mirror: str, push: float | None = None) -> str:
        c = f"[{i}:v]fps={FPS},setsar=1{mirror}"
        if push is not None:                               # лёгкий наезд к телефону: точка телефона стоит на месте
            c += (f",scale={int(W * 1.25)}:{int(H * 1.25)},zoompan=z='1+{B.PUSH}*on/{nfr}':d=1:"
                  f"x='iw/2-(iw/zoom/2)':y='{push:.3f}*ih*(1-1/zoom)':s={W}x{H}:fps={FPS}")
        return (c + f",{grade},tpad=stop_mode=clone:stop_duration=0.5,format=yuv420p,trim=end_frame={nfr},"
                f"setpts=PTS-STARTPTS[s{i}];")

    pl = v["play"]
    push = pl["pos"] if pl["push"] and pl["z"] * (1 + B.PUSH) <= 1.35 and os.environ.get("JJ2385_PUSH", "1") == "1" else None
    ins = gin(v["face"], v["seg"][0] + 0.4) + gin(pl, v["seg"][1] + 0.4)
    fc = chain(0, a, ",hflip" if v["mirror"] else "") + chain(1, b, "", push) + "[s0][s1]concat=n=2:v=1:a=0[bg];"
    png, x, y = B.wall_png(v["k"], v["side"], v["width"], "stroke")
    ins += ["-i", str(png)]
    fc += f"[bg][2:v]overlay={x}:{y}[v];"
    mus = M.TRACKS[v["track"]]
    mss = min(v["mss"], max(0.0, B.dur(mus) - DUR - 1))
    ins += ["-ss", f"{mss:.1f}", "-i", mus]
    fc += f"[3:a]{B.AFX},{B.loud(mus, round(mss, 1))},aresample=44100[a]"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(3):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "128k", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True)
        err = r.stderr[-300:]
        if r.returncode == 0 and B.nframes(tmp) == NF:
            bad = G.bad_frames(tmp)
            if not bad:
                tmp.replace(dest)
                return
            err = f"bad_frames {bad[:5]}"
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick, used = [], set()
    for k in range(len(T)):
        cand = [v for v in rows if v["k"] == k]
        v = min(cand, key=lambda v: (v["play"]["clip"] in used, v["face"]["clip"] in used, v["n"]))
        used |= {v["play"]["clip"], v["face"]["clip"]}
        pick.append(v)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"2385_t{i + 1}_{v['side']}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in (1.0, 4.5):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 8) * 240}_{(i // 8) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        px = B.layout(v["k"], v["side"], v["width"], "stroke")[0]
        print(d.name, px, "px", v["face"]["clip"][24:34], "→", v["play"]["clip"][10:14], v["play"]["z"], v["seg"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    for k in range(len(T)):                                 # слои заранее (и проверка безопасной зоны)
        for side in ("top", "bottom"):
            for wd in B.WIDTHS["stroke"]:
                B.wall_png(k, side, wd, "stroke")
    cl = Claims(WORK / "claims")
    prog = Progress("build_2385_jj_face.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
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
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2385 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def ig(n: int) -> int:
    """15.12: +N для Instagram (на NAS не кладём — юзер сам на драйв): свой план (другой seed), 8 потоков."""
    global COUNTS
    COUNTS = {"IG": n}
    out = ROOT / "output" / f"2385_junes_journey_IG_{n}"
    out.mkdir(parents=True, exist_ok=True)
    rows = plan(seed=23851)
    jobs = [(v, out / f"2385_jj_ig_{v['n'] + 1:03d}.mp4") for v in rows]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: j[1].exists() or render(*j), jobs))
    print("готово", len(list(out.glob("2385_jj_ig_*.mp4"))), out)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--ig", type=int, default=0)
    a = ap.parse_args()
    if a.ig:
        return ig(a.ig)
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
