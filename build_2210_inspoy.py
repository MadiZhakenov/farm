#!/usr/bin/env python3
"""POST-2210 Inspoy «can do WHAT?» — повтор ТЗ 2133 (тот же реф @simply.mealplan, те же 13 текстов и реакции).

Повтор ТЗ → новая подача той же формулы «эмоция → приложение», 6 с (правило 27.11). Три монтажа:
  A «outline»  — белый текст с тонкой чёрной обводкой сверху (без полосы 2133); реакция 2,5 с → Inspoy 3,5 с,
                 на тапе — наезд-скачок внутри того же дубля (зум +0,12, ≤ 1,35);
  B «plates»   — TikTok classic: чёрный текст на белых плашках строк; реакция → Inspoy сдвигом вверх 0,27 с;
  C «sandwich» — обводка + слова капсом жёлтым; реакция 2 с → Inspoy 3 с → снова её лицо 1 с (реакция на результат).
Тексты ТЗ дословно, переносы по смыслу (ручные « / » из 2133, длинная строка делится на 2 по ширине).
Звук как в одобренном 2133: живой звук реакции + тапы из записи + трек без Content ID, −14 LUFS.
Исходники: downloads/inspoy_what/px (реакции r*, Inspoy в руке o*/bd* — восстановлены из архива NAS).
Уникализация не включена.

  python build_2210_inspoy.py --test          → output/_work/2210/test (A/B/C × площадки)
  python build_2210_inspoy.py --batch --jobs 8 → output/2210_inspoy_TT_200_p1…p10, YT_200_p1…p5, IG_50
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
import build_inspoy_what as B  # noqa: E402   (тексты, реакции, моменты приложения, громкость)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
PX = B.PX
WORK = ROOT / "output" / "_work" / "2210"
LAY = WORK / "layers"
TX0, TX1, TY0 = 150, 930, 214
COUNTS = {"TT": 2000, "YT": 1000, "IG": 50}
TEXTS = B.TEXTS
REACT, APP = B.REACT, B.APP
STY = {"A": dict(px=58, lh=1.18, box=False, caps=False),
       "B": dict(px=52, lh=1.32, box=True, caps=False),
       "C": dict(px=58, lh=1.18, box=False, caps=True)}
YELLOW = (255, 214, 10, 255)
CAPS_RE = re.compile(r"^[“\"(]*([A-Z]{2,}[A-Z’']*)[”\".,?!…)]*$")


@functools.lru_cache(maxsize=None)
def font(px: int):
    return R._load_font(px)


@functools.lru_cache(maxsize=None)
def lw(s: str, px: int) -> float:
    return A._line_width_mixed(s, font(px), px, 0)


def stroke(px: int) -> int:
    return max(2, round(px * 0.05))


def maxw(st: str) -> float:
    s = STY[st]
    return (TX1 - TX0) - (2 * round(s["px"] * 0.4) if s["box"] else 2 * stroke(s["px"]))


@functools.lru_cache(maxsize=None)
def lines(ti: int, st: str) -> tuple[str, ...]:
    """Ручные переносы 2133; строка шире рамки — делим по словам на две примерно равные (не после служебного слова)."""
    px, mw = STY[st]["px"], maxw(st)
    out = []
    for ln in TEXTS[ti].split(" / "):
        if lw(ln, px) <= mw:
            out.append(ln)
            continue
        ws = ln.split()
        best = None
        for k in range(1, len(ws)):
            a, b = " ".join(ws[:k]), " ".join(ws[k:])
            if lw(a, px) > mw or lw(b, px) > mw:
                continue
            pen = abs(lw(a, px) - lw(b, px)) + (300 if ws[k - 1].lower().strip("“”,.") in B.WEAK else 0)
            if best is None or pen < best[0]:
                best = (pen, a, b)
        if best is None:
            raise SystemExit(f"текст {ti} стиль {st}: строка не влезает: {ln}")
        out += [best[1], best[2]]
    return tuple(out)


def block_bottom(ti: int, st: str) -> int:
    s = STY[st]
    return TY0 + len(lines(ti, st)) * round(s["px"] * s["lh"]) + (round(s["px"] * 0.2) if s["box"] else 0) + 30


def react_ok(ti: int, st: str) -> list[int]:
    """Реакции, где текст кончается выше глаз (нижняя граница из разметки 2133)."""
    return [k for k, r in enumerate(REACT) if r[2] >= block_bottom(ti, st) and not (r[0] == "r1" and ti not in (0,))]


def layer(ti: int, st: str) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    s = STY[st]
    px, a = s["px"], round(s["px"] * s["lh"])
    ls = lines(ti, st)
    hid = hashlib.md5(("\n".join(ls) + f"|{st}|{px}|{s}|v1").encode()).hexdigest()[:12]
    png = LAY / f"L{ti}_{st}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(px)
    e_px = A._emoji_px(px)
    rows = []
    y = TY0 + (round(px * 0.17) if s["box"] else 0)
    for ln in ls:
        w = lw(ln, px)
        rows.append(((W - w) / 2, y, ln, w))
        y += a
    if s["box"]:
        padx, pady, rad = round(px * 0.4), round(px * 0.17), round(px * 0.42)
        for x0, ty, _, w in rows:
            d.rounded_rectangle((round(x0 - padx), ty - pady, round(x0 + w + padx), ty + a + pady - round(px * 0.12)),
                                radius=rad, fill=(255, 255, 255, 255))
    for x0, ty, ln, _ in rows:
        base = ty + f.getmetrics()[0] + (round(px * 0.06) if s["box"] else 0)
        cx = x0
        for kind, chunk in A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
                cx += A._chunk_width(chunk, kind, f, px, 0)
                continue
            if s["box"]:
                d.text((cx, base), chunk, font=f, anchor="ls", fill=(0, 0, 0, 255))
                cx += A._chunk_width(chunk, kind, f, px, 0)
                continue
            for wd in re.split(r"( )", chunk):                  # по словам: капс — жёлтым (стиль C)
                if not wd:
                    continue
                col = YELLOW if s["caps"] and CAPS_RE.match(wd) else (255, 255, 255, 255)
                d.text((cx, base), wd, font=f, anchor="ls", fill=col, stroke_width=stroke(px), stroke_fill=(0, 0, 0, 255))
                cx += f.getlength(wd)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {ti} {st} вне безопасной зоны: {bad}")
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


# ---------------- план ----------------
def variant(rng: random.Random, plat: str, n: int, ti: int, st: str, ri: int, ai: int) -> dict:
    r, a = REACT[ri], APP[ai]
    rk, rlen = r[0], B_len(r[0])
    rs = round(r[1] + rng.uniform(-0.08, 0.12), 3)
    v = dict(plat=plat, n=n, ti=ti, st=st, rk=rk, rs=max(0.0, rs), rz=round(rng.uniform(1.0, 1.08), 3),
             rflip=rng.random() < 0.5, ak=a[0], as_=round(a[1] + rng.uniform(-0.12, 0.12), 3),
             az=round(min(1.3, a[2] * rng.uniform(0.97, 1.03)), 3), ay=a[3], track=rng.choice(B.TRACKS),
             moff=round(rng.uniform(0, 20), 2), tr=rng.choice(["slideup", "smoothup"]))
    v["az2"] = round(min(1.35, v["az"] + rng.uniform(0.1, 0.14)), 3)
    late = v["rs"] + 5.0                                       # C: её лицо через 3 с «реального» времени
    v["rs2"] = round(min(late if late + 1.15 <= rlen else v["rs"] + 2.0, rlen - 1.2), 3)   # хвост дубля: ≥ 1 с кадров
    return v


@functools.lru_cache(maxsize=None)
def B_len(rk: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(PX / f"{rk}.mp4")], capture_output=True, text=True).stdout)


STY_MIX = ["A", "B", "C"]


def plan() -> list[dict]:
    rows = []
    for pi, plat in enumerate(("TT", "YT", "IG")):
        rng = random.Random(22100 + pi)
        used: dict = {}
        for i in range(COUNTS[plat]):
            ti = i % len(TEXTS)
            st = STY_MIX[(i // len(TEXTS)) % len(STY_MIX)]
            ok = react_ok(ti, st) or [k for k, r in enumerate(REACT) if r[2] >= 600]
            combos = [(ri, ai) for ri in ok for ai in range(len(APP))]
            ri, ai = min(combos, key=lambda c: used.get((ti, st) + c, 0) + rng.random())
            used[(ti, st, ri, ai)] = used.get((ti, st, ri, ai), 0) + 1
            rows.append(variant(rng, plat, i, ti, st, ri, ai))
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    if pl == "IG":
        return ROOT / "output" / "2210_inspoy_IG_50" / f"2210_inspoy_ig_{v['n'] + 1:03d}_1.mp4"
    i = v["n"] // 200 + 1
    size = min(200, COUNTS[pl] - (i - 1) * 200)
    return ROOT / "output" / f"2210_inspoy_{pl}_{size}_p{i}" / f"2210_inspoy_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


# ---------------- сборка ----------------
def gin(path: str, z: float, cy: float, ss: float, t: float) -> list:
    """Вход: видеокарта распаковывает и сразу режет/масштабирует (h264_cuvid -crop -resize, кадры — в обычную память).
    11.12 ночью: кроп + lanczos на процессоре держали ПК на 100 % при видеокарте 13 % (ноутбук собирал больше ПК)."""
    cw, ch = G._even(W / z), G._even(H / z)
    x = (W - cw) // 2
    y = int(min(max(H * cy - ch / 2, 0), H - ch)) // 2 * 2
    a = G.gpu_input(Path(path), crop=(x, y, cw, ch), resize=(W, H), ss=ss)
    return ["-surfaces", "8"] + a[:-2] + ["-t", f"{t:.3f}"] + a[-2:]


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = layer(v["ti"], v["st"])
    rp, ap, mp = str(PX / f"{v['rk']}.mp4"), str(PX / f"{v['ak']}.mp4"), str(B.MUSIC / v["track"])
    ra = B.has_audio(rp)
    st = v["st"]
    zr = ("hflip," if v["rflip"] else "") + "setsar=1"           # кроп/масштаб уже сделал распаковщик
    za = "setsar=1"
    ins = gin(rp, v["rz"], 0.5, v["rs"], 3.2) + gin(ap, v["az"], v["ay"], v["as_"], 3.9)
    if st == "A":
        nr, na = 75, 105
        cut = 36
        ins += gin(ap, v["az2"], v["ay"], v["as_"] + cut / FPS, 2.6)     # наезд на тапе — тот же дубль дальше
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr}[r];"
              f"[1:v]trim=end_frame={cut},setpts=PTS-STARTPTS,{za}[a1];"
              f"[2:v]trim=end_frame={na - cut},setpts=PTS-STARTPTS,{za}[a2];"
              f"[r][a1][a2]concat=n=3:v=1:a=0,fps={FPS}[c]")
        segs_a = [(0.0, nr / FPS)]                               # (начало в ролике, длительность) — звук реакции
        app_at = nr / FPS
    elif st == "B":
        nr, na, xd = 83, 105, 8
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr},fps={FPS},format=yuv420p[r];"
              f"[1:v]trim=end_frame={na},setpts=PTS-STARTPTS,{za},fps={FPS},format=yuv420p[a];"
              f"[r][a]xfade=transition={v['tr']}:duration={xd / FPS:.4f}:offset={(nr - xd) / FPS:.4f}[c]")
        segs_a = [(0.0, (nr - xd / 2) / FPS)]
        app_at = (nr - xd) / FPS
    else:
        nr, na, nr2 = 60, 90, 30
        ins += gin(rp, min(1.35, v["rz"] + 0.1), 0.47, v["rs2"], 1.4)
        vf = (f"[0:v]trim=end_frame={nr},setpts=PTS-STARTPTS,{zr}[r];"
              f"[1:v]trim=end_frame={na},setpts=PTS-STARTPTS,{za}[a];"
              f"[2:v]trim=end_frame={nr2},setpts=PTS-STARTPTS,{zr}[r2];"
              f"[r][a][r2]concat=n=3:v=1:a=0,fps={FPS}[c]")
        segs_a = [(0.0, nr / FPS)]
        app_at = nr / FPS
    k = len([x for x in ins if x == "-i"])
    ins += ["-i", str(png), "-ss", f"{v['moff']:.2f}", "-t", "6.5", "-i", mp]
    li, mi = k, k + 1
    # текст: PNG → yuva420p один раз и повтор кадра (format=auto конвертировал на каждом кадре: 11 с процессора → 3,7 с)
    vf += (f";[{li}:v]format=yuva420p,loop=loop=-1:size=1:start=0[t];[c]format=yuv420p[m];"
           f"[m][t]overlay={tx}:{ty}:format=yuv420:shortest=1[v]")
    gr = B.gain(rp, v["rs"], segs_a[0][1], -12.5, -12, 8) if ra else 0.0
    ga = B.gain(ap, v["as_"], 3.0, -23.0, -30, 8)
    gm = B.gain(mp, v["moff"], 6.0, -14.5, -22, 14)
    rd = segs_a[0][1]
    af = (f"[0:a]atrim=0:{rd:.3f},asetpts=PTS-STARTPTS,volume={gr:.2f}dB,afade=t=out:st={rd - 0.06:.3f}:d=0.06[ra];"
          if ra else f"anullsrc=r=48000:cl=stereo,atrim=0:{rd:.3f}[ra];")
    app_d = 6.0 - app_at - (1.0 if st == "C" else 0.0)
    af += (f"[1:a]atrim=0:{app_d:.3f},asetpts=PTS-STARTPTS,volume={ga:.2f}dB,afade=t=in:d=0.05,afade=t=out:st={app_d - 0.05:.3f}:d=0.05,"
           f"adelay={int(app_at * 1000)}:all=1[aa];")
    mix = "[ra][aa]"
    n_in = 3
    if st == "C" and ra:
        g2 = B.gain(rp, v["rs2"], 1.0, -12.5, -12, 8)
        af += (f"[2:a]atrim=0:1.0,asetpts=PTS-STARTPTS,volume={g2:.2f}dB,afade=t=in:d=0.04,"
               f"adelay=5000:all=1[rb];")
        mix += "[rb]"
        n_in = 4
    af += (f"[{mi}:a]atrim=0:6.0,asetpts=PTS-STARTPTS,volume={gm:.2f}dB,afade=t=in:d=0.15,afade=t=out:st=5.6:d=0.4[ma];"
           f"{mix}[ma]amix=inputs={n_in}:normalize=0:duration=longest,atrim=0:6.0,alimiter=limit=0.89:level=false,"
           f"aresample=48000[ao]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[ao]",
                        "-frames:v", "180", *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "192k",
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
    out = WORK / ("test_gpu" if "--gpu-test" in sys.argv else "test")
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    for st in STY:
        print(st, STY[st]["px"], "px, строк:", [len(lines(t, st)) for t in range(len(TEXTS))],
              "реакций:", [len(react_ok(t, st)) for t in range(len(TEXTS))], flush=True)
    rng = random.Random(2210)
    grid = [("A", 1, "TT"), ("A", 8, "YT"), ("A", 4, "IG"), ("B", 2, "TT"), ("B", 9, "YT"), ("B", 6, "TT"),
            ("C", 3, "TT"), ("C", 11, "YT"), ("C", 0, "IG")]
    rows = []
    for i, (st, ti, plat) in enumerate(grid):
        ok = react_ok(ti, st) or [k for k, r in enumerate(REACT) if r[2] >= 600]
        rows.append(variant(rng, plat, i, ti, st, ok[i % len(ok)], (i * 5) % len(APP)))

    def one(v):
        dest = out / f"2210_{v['st']}_t{v['ti'] + 1}_{v['rk']}_{v['ak']}_{v['plat'].lower()}.mp4"
        for att in range(3):
            try:
                render(v, dest)
                return dest.name
            except Exception as e:  # noqa: BLE001
                if att == 2:
                    return f"ОШИБКА {dest.name}: {str(e)[-300:]}"
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        for s in ex.map(one, rows):
            print(s, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2210_inspoy.py")
    for t in range(len(TEXTS)):
        for st in STY:
            layer(t, st)
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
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
                ok = react_ok(v["ti"], v["st"]) or [0]
                v = variant(rng, v["plat"], v["n"], v["ti"], v["st"], rng.choice(ok), rng.randrange(len(APP)))
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2210 Inspoy can do WHAT: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--gpu-test", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
