#!/usr/bin/env python3
"""POST-2395 Inspoy · повтор рефа @elizabethcaraway_ 7718654342642945294 (17.12): 500 + 500, без привязки к соцсети.

Реф = наша формула 2133/2210 «реакция → Inspoy в руке» (его подпись — текст 8 из 2133). ТЗ: «длиннее, со второй
частью, чтобы людям было за чем понаблюдать, и больше контекста» → 10 с:
  реакция 2,5 с → Inspoy 7,5 с одним дублем (палец снимает вещь → тап → результат → листает образы);
  C — реакция 2 с → Inspoy 6,5 с → снова её лицо 1,5 с.
Подписи — длинные истории с контекстом (пример ТЗ дословно + 14 моих в том же голосе), весь ролик сверху.
Стили 2210 A/B/C + D — тёмная полоса как в рефе. Звук как 2133: реакция + звук записи + трек без Content ID, −14 LUFS.
Сборка — функции build_2210_inspoy (слои, gin, проверка кадров), исходники downloads/inspoy_what/px.

  python build_2395_inspoy.py --test
  python build_2395_inspoy.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import functools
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
import build_2210_inspoy as T  # noqa: E402
import build_inspoy_what as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
DUR, NF = 10.0, 300
PX = B.PX
WORK = ROOT / "output" / "_work" / "2395"
PARTS = [500, 500]
TOTAL = sum(PARTS)

TEXTS = [  # « / » — перенос по смыслу; 0 — пример ТЗ дословно
    'we\'re already late for dinner / and my friend goes "wait, let me show you / something on Inspoy / before you change again." / '
    'i said "yeah okay, ONE look." / tell me why i grabbed her phone / the second i saw THIS 😭',
    "i had 3 outfits on the floor / and my roommate goes / “just put it in Inspoy.” / i said “it’s not that deep.” / it was that deep 😭",
    "my sister watched me try on / the same jeans 4 times / and goes “give me your phone.” / i was about to argue / and then Inspoy did THIS",
    "we’re in the fitting room / and my best friend goes / “don’t buy it yet, check Inspoy first.” / i rolled my eyes. / "
    "then i saw what came up 😭",
    "i said i have “nothing to wear” / for the party tonight. / my friend opened Inspoy, / took ONE photo / "
    "and now i’m not allowed / to say that anymore",
    "me: “i’ll just wear / the black top again.” / my friend: “absolutely not. / give me 10 seconds.” / 10 seconds later on Inspoy:",
    "my roommate was getting ready / for a first date and panicking. / i said “wait, let me show you / something on Inspoy.” / "
    "she stopped doing her makeup / to watch THIS",
    "i was about to return these shoes / because i had nothing / to wear them with. / my friend took ONE pic on Inspoy / "
    "and now i’m keeping them 😭",
    "we were literally walking out the door / and my friend goes / “wait, take a pic of your jacket / for Inspoy.” / "
    "i said “we’re LATE.” / we were later. worth it.",
    "my mom asked what app / i’m always on in the morning. / i showed her Inspoy for like 5 seconds / and now she wants me / "
    "to do HER closet 😭",
    "i bought this shirt 2 years ago / and never wore it once. / my friend put it in Inspoy and goes / "
    "“so you just… never thought of this?” / no. no i did not.",
    "my friend said “you’re gonna be mad / you didn’t know about this.” / i said “i doubt it.” / i was mad. / "
    "Inspoy did THIS in like 3 seconds 😭",
    "it’s 7:40, class starts at 8 / and i’m just standing at my closet. / my roommate grabs my phone, / "
    "opens Inspoy and goes “just watch.”",
    "i was complaining about my closet / for the 100th time / and my friend goes “okay, send me a photo.” / "
    "she opened Inspoy / and i had to sit down 😭",
    "my boyfriend asked why / i’m never late anymore. / i showed him THIS on Inspoy / and now he wants me / to do his outfits too 😭",
]
STY = {"A": dict(px=46, lh=1.2, box=False, caps=False),
       "B": dict(px=42, lh=1.34, box=True, caps=False),
       "C": dict(px=46, lh=1.2, box=False, caps=True),
       "D": dict(px=40, lh=1.3, box=False, caps=False, band=True)}
STY_MIX = "DB"          # 17.12 самопроверка: обводка (A/C) по белому экрану телефона не читается → только полоса/плашки
MONT = "ABC"            # монтаж: A наезд на тапе, B сдвиг вверх, C сэндвич с лицом в конце

# build_2210 берёт тексты/стили/папку слоёв из своих глобалов — подменяем до первого вызова
T.TEXTS, T.STY, T.LAY = TEXTS, STY, WORK / "layers"


def band_layer(ti: int) -> tuple[Path, int, int]:
    """D: тёмная полупрозрачная полоса на всю ширину, белый текст по центру (как в рефе)."""
    T.LAY.mkdir(parents=True, exist_ok=True)
    s = STY["D"]
    px, a = s["px"], round(s["px"] * s["lh"])
    ls = T.lines(ti, "D")
    hid = hashlib.md5(("\n".join(ls) + f"|D|{px}|v1").encode()).hexdigest()[:12]
    png = T.LAY / f"L{ti}_D_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    pad = round(px * 0.45)
    hgt = len(ls) * a + 2 * pad
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((0, T.TY0, W, T.TY0 + hgt), fill=(18, 18, 18, 165))
    f = T.font(px)
    e_px = T.A._emoji_px(px)
    y = T.TY0 + pad
    for ln in ls:
        w = T.lw(ln, px)
        cx = (W - w) / 2
        base = y + f.getmetrics()[0] - round(px * 0.06)
        for kind, chunk in T.A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = T.A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
            else:
                d.text((cx, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255))
            cx += T.A._chunk_width(chunk, kind, f, px, 0)
        y += a
    txt = img.crop((140, T.TY0, 940, T.TY0 + hgt))          # проверка рамки — по тексту (полоса на всю ширину — фон)
    if txt.getbbox() is None:
        raise SystemExit("пустой слой")
    for ln in ls:
        if T.lw(ln, px) > 790:
            raise SystemExit(f"текст {ti} D: строка шире рамки: {ln}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


def layer(ti: int, st: str) -> tuple[Path, int, int]:
    return band_layer(ti) if st == "D" else T.layer(ti, st)


def block_bottom(ti: int, st: str) -> int:
    s = STY[st]
    n = len(T.lines(ti, st))
    if st == "D":
        return T.TY0 + n * round(s["px"] * s["lh"]) + 2 * round(s["px"] * 0.45) + 20
    return T.block_bottom(ti, st)


def react_ok(ti: int, st: str) -> list[int]:
    ok = [k for k, r in enumerate(T.REACT) if r[2] >= block_bottom(ti, st) and r[0] != "r1"]
    return ok or [k for k, r in enumerate(T.REACT) if r[2] >= 640]     # длинный текст: лица с глазами ниже всех


@functools.lru_cache(maxsize=None)
def app_len(ak: str) -> float:
    return T.B_len(ak)


def variant(rng: random.Random, n: int, ti: int, st: str, ri: int, ai: int, mo: str = "A") -> dict:
    r, a = T.REACT[ri], T.APP[ai]
    rk, rlen = r[0], T.B_len(r[0])
    rs = max(0.0, round(r[1] + rng.uniform(-0.08, 0.12), 3))
    alen = app_len(a[0])
    as_ = round(max(0.0, min(a[1] + rng.uniform(-0.12, 0.12), alen - 7.75)), 3)   # окно 2133 (до тапа — экран доступа)
    v = dict(n=n, ti=ti, st=st, mo=mo, rk=rk, rs=min(rs, rlen - 2.7), rz=round(rng.uniform(1.0, 1.08), 3),
             rflip=rng.random() < 0.5, ak=a[0], as_=as_, tap=round(a[1] - as_, 3),
             az=round(min(1.3, a[2] * rng.uniform(0.97, 1.03)), 3), ay=a[3], track=rng.choice(B.TRACKS),
             moff=round(rng.uniform(0, 20), 2), tr=rng.choice(["slideup", "smoothup"]))
    v["az2"] = round(min(1.35, v["az"] + rng.uniform(0.1, 0.14)), 3)
    late = v["rs"] + 8.0
    v["rs2"] = round(min(late if late + 1.65 <= rlen else v["rs"] + 2.1, rlen - 1.7), 3)
    return v


def plan() -> list[dict]:
    rng = random.Random(23950)
    used: dict = {}
    rows = []
    for i in range(TOTAL):
        ti = i % len(TEXTS)
        st = STY_MIX[(i // len(TEXTS)) % len(STY_MIX)]
        mo = MONT[(i // (2 * len(TEXTS))) % len(MONT)]
        combos = [(ri, ai) for ri in react_ok(ti, st) for ai in range(len(T.APP))]
        ri, ai = min(combos, key=lambda c: used.get(c, 0) + rng.random())
        used[(ri, ai)] = used.get((ri, ai), 0) + 1
        rows.append(variant(rng, i, ti, st, ri, ai, mo))
    return rows


def out_path(v: dict) -> Path:
    k, j = v["n"] // 500 + 1, v["n"] % 500
    return ROOT / "output" / f"2395_inspoy_500_p{k}" / f"2395_inspoy_{k}_{j + 1:03d}_1.mp4"


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = layer(v["ti"], v["st"])
    rp, ap, mp = str(PX / f"{v['rk']}.mp4"), str(PX / f"{v['ak']}.mp4"), str(B.MUSIC / v["track"])
    ra = B.has_audio(rp)
    st = v["mo"]
    zr = ("hflip," if v["rflip"] else "") + "setsar=1"
    za = "setsar=1"
    if st == "C":
        nr, na, nr2 = 60, 195, 45
    elif st == "B":
        nr, na = 83, 225
    else:
        nr, na = 75, 225
    ins = T.gin(rp, v["rz"], 0.5, v["rs"], nr / FPS + 0.5) + T.gin(ap, v["az"], v["ay"], v["as_"], na / FPS + 0.5)
    if st in ("A", "D"):
        cut = max(15, min(90, round((v["tap"] + 0.35) * FPS)))      # наезд сразу после тапа — тот же дубль дальше
        ins += T.gin(ap, v["az2"], v["ay"], v["as_"] + cut / FPS, (na - cut) / FPS + 0.5)
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr}[r];"
              f"[1:v]trim=end_frame={cut},setpts=PTS-STARTPTS,{za}[a1];"
              f"[2:v]trim=end_frame={na - cut},setpts=PTS-STARTPTS,{za}[a2];"
              f"[r][a1][a2]concat=n=3:v=1:a=0,fps={FPS}[c]")
        rd, app_at = nr / FPS, nr / FPS
    elif st == "B":
        xd = 8
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr},fps={FPS},format=yuv420p[r];"
              f"[1:v]trim=end_frame={na},setpts=PTS-STARTPTS,{za},fps={FPS},format=yuv420p[a];"
              f"[r][a]xfade=transition={v['tr']}:duration={xd / FPS:.4f}:offset={(nr - xd) / FPS:.4f}[c]")
        rd, app_at = (nr - xd / 2) / FPS, (nr - xd) / FPS
    else:
        ins += T.gin(rp, min(1.35, v["rz"] + 0.1), 0.47, v["rs2"], nr2 / FPS + 0.5)
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr}[r];"
              f"[1:v]trim=end_frame={na},setpts=PTS-STARTPTS,{za}[a];"
              f"[2:v]trim=end_frame={nr2},setpts=PTS-STARTPTS,{zr}[r2];"
              f"[r][a][r2]concat=n=3:v=1:a=0,fps={FPS}[c]")
        rd, app_at = nr / FPS, nr / FPS
    k = len([x for x in ins if x == "-i"])
    ins += ["-i", str(png), "-ss", f"{v['moff']:.2f}", "-t", f"{DUR + 0.5:.1f}", "-i", mp]
    li, mi = k, k + 1
    vf += (f";[{li}:v]format=yuva420p,loop=loop=-1:size=1:start=0[t];[c]format=yuv420p[m];"
           f"[m][t]overlay={tx}:{ty}:format=yuv420:shortest=1[v]")
    gr = B.gain(rp, v["rs"], rd, -12.5, -12, 8) if ra else 0.0
    app_d = DUR - app_at - (nr2 / FPS if st == "C" else 0.0)
    ga = B.gain(ap, v["as_"], min(app_d, 6.0), -23.0, -30, 8)
    gm = B.gain(mp, v["moff"], 8.0, -14.5, -22, 14)
    af = (f"[0:a]atrim=0:{rd:.3f},asetpts=PTS-STARTPTS,volume={gr:.2f}dB,afade=t=out:st={rd - 0.06:.3f}:d=0.06[ra];"
          if ra else f"anullsrc=r=48000:cl=stereo,atrim=0:{rd:.3f}[ra];")
    af += (f"[1:a]atrim=0:{app_d:.3f},asetpts=PTS-STARTPTS,volume={ga:.2f}dB,afade=t=in:d=0.05,"
           f"afade=t=out:st={app_d - 0.05:.3f}:d=0.05,adelay={int(app_at * 1000)}:all=1[aa];")
    mix, n_in = "[ra][aa]", 3
    if st == "C" and ra:
        t2 = DUR - nr2 / FPS
        g2 = B.gain(rp, v["rs2"], nr2 / FPS, -12.5, -12, 8)
        af += (f"[2:a]atrim=0:{nr2 / FPS:.3f},asetpts=PTS-STARTPTS,volume={g2:.2f}dB,afade=t=in:d=0.04,"
               f"adelay={int(t2 * 1000)}:all=1[rb];")
        mix, n_in = mix + "[rb]", 4
    af += (f"[{mi}:a]atrim=0:{DUR:.1f},asetpts=PTS-STARTPTS,volume={gm:.2f}dB,afade=t=in:d=0.15,"
           f"afade=t=out:st={DUR - 0.5:.2f}:d=0.5[ma];"
           f"{mix}[ma]amix=inputs={n_in}:normalize=0:duration=longest,atrim=0:{DUR:.1f},alimiter=limit=0.89:level=false,"
           f"aresample=48000[ao]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[ao]",
                        "-frames:v", str(NF), *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "192k",
                        "-ar", "48000", "-ac", "2", *G.CLEAN, str(tmp)], capture_output=True, text=True, timeout=300)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg: " + r.stderr[-500:])
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    for st in STY:
        print(st, STY[st]["px"], "px, строк:", [len(T.lines(t, st)) for t in range(len(TEXTS))],
              "реакций:", [len(react_ok(t, st)) for t in range(len(TEXTS))], flush=True)
    rng = random.Random(2395)
    grid = [("D", 0, "A"), ("B", 1, "A"), ("D", 3, "B"), ("B", 5, "C"), ("D", 8, "C"), ("B", 10, "B"), ("D", 12, "A"), ("B", 14, "C")]
    rows = []
    for i, (st, ti, mo) in enumerate(grid):
        ok = react_ok(ti, st)
        rows.append(variant(rng, i, ti, st, ok[i % len(ok)], (i * 5 + 2) % len(T.APP), mo))

    def one(v):
        dest = out / f"2395_{v['st']}{v['mo']}_t{v['ti'] + 1}_{v['rk']}_{v['ak']}.mp4"
        for att in range(3):
            try:
                render(v, dest)
                return dest.name
            except Exception as e:  # noqa: BLE001
                if att == 2:
                    return f"ОШИБКА {dest.name}: {str(e)[-300:]}"
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for s in ex.map(one, rows):
            print(s, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2395_inspoy.py")
    for t in range(len(TEXTS)):
        for st in STY_MIX:
            layer(t, st)
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["n"], v["ti"], v["st"], rng.choice(react_ok(v["ti"], v["st"])), rng.randrange(len(T.APP)), v["mo"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2395 Inspoy длинная история: сборка", len(list(cl.d.glob("*.done"))), TOTAL)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    import argparse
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
