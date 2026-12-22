#!/usr/bin/env python3
"""POST-2360 Inspoy — новые текстволлы (14.12): лицо креатора 4,5 с → Inspoy в руке 1,5 с, трендовая музыка.
800 TT + 800 YT + 20 IG × 6 с. NAS кусками по 200: 2360_inspoy_{TT,YT}_200_p1…p4 + 2360_inspoy_IG_20.

ТЗ: «уникализируем на максимум исходные видосы от креаторов, т.к. есть гипотеза, что их банит» — уникализация
ВКЛЮЧЕНА (по команде), но без банков: каждый ролик меняет сам кадр креатора, а не только тексты.
  * лицо — «наши от Влада» (downloads/1781/pool): 2–3 куска одного человека из разных мест клипа, наезд на склейке;
  * на каждый ролик своё: зеркало, окно и зум (≤ 1,35 вместе с поворотом), поворот 0,6–2°, цвет (яркость, контраст,
    насыщенность, гамма, оттенок, тёплый/холодный баланс), зерно, иногда виньетка; 35 % — раскладка «окно»: кадр
    креатора 84–92 % поверх своего размытого фона (другая геометрия кадра — то, что ловят системы поиска копий);
  * Inspoy — записи «телефон в руке» (2133), момент «тап → результат», 1,5 с, без зеркала;
  * текст — 6 историй ТЗ дословно (assert по каждому слову против ТЗ), переносы по смыслу, один кегль; два стиля:
    белый с тонкой обводкой (как одобренный 2312) и белый с мягкой тенью; общий сдвиг по высоте;
  * звук: TT/IG — трендовые звуки TikTok; YT — треки без Content ID (трендовые звуки на YouTube ловят претензии).
  python build_2360_inspoy_walls.py --test                → output/_work/2360/test
  python build_2360_inspoy_walls.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
import build_2312_inspoy_story as S  # noqa: E402  (шрифт, пул Влада, Inspoy, музыка — проверено в 2312)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2360"
W, H, FPS = 1080, 1920, 30
FACE_NF, APP_NF = 135, 45                       # 4,5 с лица + 1,5 с приложения
NF = FACE_NF + APP_NF
DUR = NF / FPS
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
TZ = ROOT / "downloads" / ID / "tz" / "tz.txt"
Y0, Y1 = 214, 1530
TX0, TX1 = 150, 930
ZMAX = 1.35
LH = 1.18
COUNTS = {"TT": 800, "YT": 800, "IG": 20}
CHUNK = 200
TREND = ROOT / "downloads" / "drops_ghost" / "music"
TREND_TRACKS = ["wyw_sweetie_7693157397116799762.mp3", "paper_moon_static_7684150368565250075.mp3",
                "piano_hush_7673184751242676258.mp3", "housewife_7697010651306838068.mp3"]
NOCID_TRACKS = ["sadpiano_575883.mp3", "piano_508963.mp3", "drama_491632.mp3", "lofi_568156.mp3", "lofi_573883.mp3"]

# | — фразы можно склеить в строку, || — конец мысли (новая строка), ^ — запасной перенос внутри длинной фразы
PH = [
    "btw my coworker ^ asked for a raise | and her manager said | “you’d need to be doing ^ more than sales.” || "
    "she said okay | and went back ^ to folding jeans. || the next morning | she came in ^ with four screenshots. || "
    "one was her manager | asking her ^ to dress the mannequins. | one was her manager | asking her ^ to style a shoot. || "
    "one was an outfit | she’d put together on Inspoy | and sent to the team chat. || the last one was | that exact outfit | "
    "on the store’s homepage | with the caption | “styled by our ^ creative director.” || her manager goes | "
    "“i wouldn’t call ^ that styling.” | she goes | “then why did you call it that | on the website?” || "
    "anyway she has ^ a new job title.",

    "my boyfriend said | he shouldn’t have to | “run every little thing ^ by me” | after he volunteered me | "
    "to style his sister’s ^ engagement shoot. | fair enough. || i spent two nights on Inspoy | putting looks together, | "
    "lent her my blazer, | and showed up early ^ to help. || then his mom thanked HIM | for organizing it all. | "
    "he said “anything ^ for my sister.” | so i let it go. || tell me why he just texted me | “what time are we ^ "
    "getting there saturday?” | i asked what was saturday. | ANOTHER SHOOT. || i sent him ^ the photographer’s number | "
    "and said “anything ^ for your sister ❤️” || would you have warned her | or let him handle it?",

    "my roommate broke up | with her boyfriend yesterday | and made me swear | i’d help her get rid | of every shirt ^ "
    "he ever left here. || we put them all in a bag, | ate pizza, | and picked her ^ a going-out look on Inspoy. || "
    "this morning | there’s a man in our kitchen | wearing one of the shirts. | IT’S HIM. || i look at her and she goes | "
    "“oh yeah, | he came to pick up his stuff.” | his stuff is in a bag ^ by the door. | HE IS MAKING COFFEE | "
    "IN OUR FRENCH PRESS. || then he hands me a mug ^ and says | “she told me you said | i was emotionally unavailable. | "
    "was that before ^ or after the pizza?” || girl how much of last night | did you tell him 😭",

    "my best friend called me crying | because her boyfriend said | her birthday outfit was “a lot.” || so i went over, | "
    "opened Inspoy with her, | and helped her put together | a second look. || she puts it on, | loves it, | "
    "sends him a picture. | he says “yeah ^ that’s way better.” || then i get to the restaurant | and she’s wearing ^ "
    "the FIRST outfit. || his sister sees her and goes | “wait, you wore it anyway? | he told me you hated | "
    "when people looked at you.” || my friend goes | “no, HE hates | when people look at me.” || then she turns to me | "
    "and asks if i’ll take her picture. || be honest, | would you have wanted him | at the table after that?",

    "i went to my friend’s pop-up | to help her carry ^ two garment bags. || i had Inspoy open | because i was still trying | "
    "to figure out ^ what to wear to dinner after. || someone saw me ^ holding a jacket | and asked if i worked there. || "
    "i said “no, | but i think ^ that would look cute | with the skirt ^ you’re holding.” | she bought both. || "
    "twenty minutes later ^ my friend says | “can you help the woman ^ by the mirror too?” || by closing, | "
    "three people had asked | when MY next pop-up was. || today my friend forwarded me | an email from the venue. | "
    "they want me to come back | and host a styling night. || i’m trying to figure out | how to say yes | "
    "without admitting ^ i was only there | because my friend ^ promised me fries.",

    "i’ve been sending my boyfriend | two outfit options ^ before every date | for six months. | "
    "he picks the second one ^ EVERY time. || yesterday i’m on Inspoy ^ getting ready | and decide to send him | "
    "the same photo twice. || he replies ^ “second one, easy.” | i ask why. | he goes “you always send | "
    "the one you actually ^ want to wear | second.” || i’m halfway through typing | “you don’t even ^ look at them??” | "
    "when he sends another text. || “also those are the earrings | i got you in march. | did you find the other one?” || "
    "i lost it three weeks ago. | i’d swapped in a tiny hoop | and thought nobody could tell. || chat, | "
    "did he pass the test | or did i just fail mine?",
]


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


def plain(k: int) -> str:
    return " ".join(words(p) for s in sentences(k) for p in s)


if TZ.exists():                                  # слова и знаки — ровно как в ТЗ
    _tz = [ln.strip() for ln in TZ.read_text(encoding="utf-8-sig").splitlines() if len(ln.strip()) > 200]
    assert len(_tz) == len(PH), len(_tz)
    for _k in range(len(PH)):
        assert plain(_k).split() == _tz[_k].split(), (_k, [(a, b) for a, b in zip(plain(_k).split(), _tz[_k].split()) if a != b][:3])


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[str, ...] | None:
    lines = []
    mw = (TX1 - TX0) - 2 * S.stroke(px) - 8
    for s in sentences(k):
        units = []
        for ph in s:
            units += [words(ph)] if S.line_w(words(ph), px) <= mw else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if S.line_w(u, px) > mw:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and S.line_w(cand, px) > mw:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
    if len(lines) * round(px * LH) > (Y1 - Y0) - 30:
        return None
    return tuple(lines)


@functools.lru_cache(maxsize=None)
def px_all() -> int:
    for px in range(70, 33, -1):
        if all(pack(k, px) for k in range(len(PH))):
            return px
    raise SystemExit("не влезает")


def layer(k: int, style: str, dy: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_all()
    lines = pack(k, px)
    a = round(px * LH)
    hid = hashlib.md5(("\n".join(lines) + f"|{px}|{style}|{dy}|v1").encode()).hexdigest()[:12]
    png = LAY / f"L{k}_{style}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = int((Y0 + Y1) / 2 - len(lines) * a / 2) + dy
    y = max(Y0, min(y, Y1 - len(lines) * a))
    f = S.font(px)
    sw = S.stroke(px) if style == "outline" else 0
    e_px = A._emoji_px(px)
    for ln in lines:
        cx = (W - S.line_w(ln, px)) / 2
        base = y + f.getmetrics()[0]
        for kind, chunk in A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
            else:
                d.text((cx, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                       stroke_fill=(0, 0, 0, 255))
            cx += A._chunk_width(chunk, kind, f, px, 0)
        y += a
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    if style == "shadow":
        img = add_shadow(img, blur=4, opacity=0.9, offset=(0, 3), grow=3, pad=0)
    else:
        img = add_shadow(img, blur=5, opacity=0.45, offset=(0, 3), grow=2, pad=0)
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


# ---------------- музыка ----------------
def tracks(plat: str) -> list[Path]:
    if plat == "YT":
        return [S.NOCID / t for t in NOCID_TRACKS]
    return [TREND / t for t in TREND_TRACKS]


@functools.lru_cache(maxsize=None)
def music_starts(path: str) -> tuple[float, ...]:
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    sec = len(x) // 8000
    db = 20 * np.log10(np.sqrt((x[:sec * 8000].reshape(sec, 8000) ** 2).mean(1)) + 1e-6)
    top = np.percentile(db, 90)
    out = [float(s) for s in range(0, int(sec - DUR - 1))
           if db[s:s + int(DUR) + 1].min() > top - 18 and db[s:s + int(DUR) + 1].mean() > top - 9]
    return tuple(out) or (0.0,)


def audio_wav(src: Path, ss: float, dest: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", str(src), "-vn",
                        "-af", f"{S.afx(DUR)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    a = dest.with_suffix(".a.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", str(src), "-vn",
                    "-af", f"{S.afx(DUR)},{ln},aresample=44100", "-ac", "2", str(a)], check=True)
    for _ in range(2):
        dd = -14.0 - S.lufs_of(a)
        if abs(dd) <= 0.6:
            break
        b = dest.with_suffix(".b.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-af",
                        f"volume={dd:.2f}dB,alimiter=limit=0.84:attack=3:release=60:level=false", str(b)], check=True)
        b.replace(a)
    a.replace(dest)
    return S.lufs_of(dest)


# ---------------- план: уникализация кадра креатора ----------------
def rot_need(deg: float) -> float:
    t = math.radians(abs(deg))
    return max(math.cos(t) + math.sin(t) * H / W, math.cos(t) + math.sin(t) * W / H)


def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, lay: str | None = None,
            style: str | None = None) -> dict:
    pp = S.people()
    p = min(pp, key=lambda q: use.get(q, 0) / len(pp[q]) + rng.random() * 0.6)
    use[p] = use.get(p, 0) + 1
    ncut = rng.choice((2, 2, 3))
    cs = sorted(pp[p], key=lambda c: use.get(c, 0) + rng.random() * 2)[:min(ncut, len(pp[p]))]
    while len(cs) < ncut:
        cs.append(cs[len(cs) % len(cs)])
    for c in cs:
        use[c] = use.get(c, 0) + 1
    nfs = [FACE_NF // ncut + (1 if i < FACE_NF % ncut else 0) for i in range(ncut)]
    deg = rng.choice((-1, 1)) * rng.uniform(0.6, 2.0)
    rn = rot_need(deg)
    zmax = ZMAX / rn
    face = []
    for i, (c, nf) in enumerate(zip(cs, nfs)):
        z = rng.uniform(1.02, zmax - 0.12) if i % 2 == 0 else rng.uniform(max(1.02, zmax - 0.14), zmax)
        face.append(dict(clip=c, f0=rng.randint(0, max(0, S.META[c]["n"] - nf - 2)), nf=nf,
                         **S.rand_box(rng, z, rng.uniform(0.42, 0.58), 0.07)))
    if rng.random() < 0.5:
        face[0], face[-1] = face[-1], face[0]
        face[0]["nf"], face[-1]["nf"] = face[-1]["nf"], face[0]["nf"]
    ok = [a for a in S.APP if S.tlen(str(S.APPDIR / f"{a[0]}.mp4")) >= a[1] + APP_NF / FPS]
    a = min(ok, key=lambda q: use.get(q[0], 0) + rng.random() * 1.5)
    use[a[0]] = use.get(a[0], 0) + 1
    t0 = max(0.0, a[1] - rng.uniform(0.15, 0.4))
    app = dict(clip=a[0], t0=round(t0, 3), **S.rand_box(rng, min(ZMAX, a[2] * rng.uniform(0.97, 1.05)), a[3], 0.02))
    trs = tracks(plat)
    tr = trs[(n + rng.randrange(len(trs))) % len(trs)]
    lay = lay or ("win" if rng.random() < 0.35 else "full")
    v = dict(plat=plat, n=n, k=k, who=p, face=face, app=app, lay=lay,
             style=style or rng.choice(("outline", "shadow")), dy=rng.choice((-60, -30, 0, 30, 60)),
             mirror=rng.random() < 0.5, deg=round(deg, 2), rn=round(rn, 4),
             bri=round(rng.uniform(-0.05, 0.02), 3), con=round(rng.uniform(0.94, 1.08), 3),
             sat=round(rng.uniform(0.86, 1.16), 3), gam=round(rng.uniform(0.94, 1.06), 3),
             hue=round(rng.uniform(-7, 7), 1), rs=round(rng.uniform(-0.06, 0.06), 3), bs=round(rng.uniform(-0.06, 0.06), 3),
             grain=rng.choice((0, 4, 6, 8)), vig=rng.random() < 0.4,
             win=round(rng.uniform(0.84, 0.92), 3), wy=rng.randint(-60, 60),
             abri=round(rng.uniform(-0.15, -0.1), 3), track=tr.name, tdir=str(tr.parent),
             ss=rng.choice(music_starts(str(tr))) + round(rng.uniform(0, 0.9), 2))
    assert all(s["z"] * rn <= ZMAX + 1e-3 for s in face) and app["z"] <= ZMAX + 1e-6, (face, rn)
    return v


# ---------------- сборка ----------------
def grade(v: dict) -> str:
    g = (f"eq=brightness={v['bri']}:contrast={v['con']}:saturation={v['sat']}:gamma={v['gam']},hue=h={v['hue']},"
         f"colorbalance=rs={v['rs']}:bs={v['bs']}:rm={v['rs'] / 2:.3f}:bm={v['bs'] / 2:.3f}")
    return g


def finish(v: dict) -> str:
    out = []
    if v["grain"]:
        # noise на gbrp (после colorbalance) при ширине 1080 оставляет справа полосу 8 px мусора (2549, 22.12) → сначала yuv
        out.append(f"format=yuv420p,noise=alls={v['grain']}:allf=t")
    if v["vig"]:
        out.append("vignette=PI/5")
    return ("," + ",".join(out)) if out else ""


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = layer(v["k"], v["style"], v["dy"])
    ins, fc = [], []
    sw, sh = math.ceil(W * v["rn"] / 2) * 2, math.ceil(H * v["rn"] / 2) * 2
    rot = (f",rotate={math.radians(v['deg']):.5f}:ow=iw:oh=ih:c=black,scale={sw}:{sh},"
           f"crop={W}:{H}:{(sw - W) // 2}:{(sh - H) // 2}")
    for i, s in enumerate(v["face"]):
        ins += G.gpu_input(S.POOL / s["clip"], crop=(s["x0"], s["y0"], s["w"], s["h"]), resize=(W, H))
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''}{rot},{grade(v)},setsar=1[g{i}]")
        if v["lay"] == "win":
            fw, fh = int(W * v["win"]) // 2 * 2, int(H * v["win"]) // 2 * 2
            fc.append(f"[g{i}]split[ga{i}][gb{i}];[gb{i}]scale=108:192,boxblur=6:2,scale={W}:{H},"
                      f"eq=brightness=-0.14:saturation=0.8[bb{i}];[ga{i}]scale={fw}:{fh}[fa{i}];"
                      f"[bb{i}][fa{i}]overlay={(W - fw) // 2}:{(H - fh) // 2 + v['wy']}{finish(v)},setsar=1,format=yuv420p[s{i}]")
        else:
            fc.append(f"[g{i}]null{finish(v)},format=yuv420p[s{i}]")
    a = v["app"]
    j = len(v["face"])
    ins += ["-ss", f"{a['t0']:.3f}", "-i", str(S.APPDIR / f"{a['clip']}.mp4")]
    fc.append(f"[{j}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={APP_NF},setpts=PTS-STARTPTS,"
              f"crop={a['w']}:{a['h']}:{a['x0']}:{a['y0']},scale={W}:{H}:flags=lanczos,"
              f"eq=brightness={v['abri']}:saturation=0.95,hue=h={v['hue'] / 2:.1f}{finish(v)},setsar=1,format=yuv420p[s{j}]")
    n = j + 1
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    wav = tmp.with_suffix(".wav")
    lu = audio_wav(Path(v["tdir"]) / v["track"], v["ss"], wav)
    if not -15.5 <= lu <= -12.5:
        wav.unlink(missing_ok=True)
        raise RuntimeError(f"громкость {lu:.1f} LUFS")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav),
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{n + 1}:a", "-t", f"{DUR:.3f}",
                    "-r", str(FPS), *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k",
                    *G.CLEAN, str(tmp)], check=True, timeout=300)
    wav.unlink(missing_ok=True)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def plan() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 23601, "YT": 23602, "IG": 23603}[plat])
        use: dict = {}
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, i % len(PH), use))
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    if pl == "IG":
        return ROOT / "output" / f"{ID}_inspoy_IG_{COUNTS['IG']}" / f"{ID}_inspoy_ig_{v['n'] + 1:03d}_1.mp4"
    k = v["n"] // CHUNK
    size = min(CHUNK, COUNTS[pl] - k * CHUNK)
    return ROOT / "output" / f"{ID}_inspoy_{pl}_{size}_p{k + 1}" / f"{ID}_inspoy_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    px = px_all()
    print(f"кегль {px} px, строк:", [len(pack(k, px)) for k in range(len(PH))], flush=True)
    rng = random.Random(2360)
    use: dict = {}
    grid = [(0, "TT", "full", "outline"), (1, "TT", "win", "shadow"), (2, "TT", "full", "shadow"),
            (3, "TT", "win", "outline"), (4, "YT", "full", "outline"), (5, "IG", "win", "shadow"),
            (0, "YT", "win", "shadow"), (2, "TT", "full", "outline"), (5, "TT", "full", "shadow")]
    rows = [variant(rng, plat, i, k, use, lay, sty) for i, (k, plat, lay, sty) in enumerate(grid)]

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1}_ist{v['k'] + 1}_{v['lay']}_{v['style']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(9) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["who"], len(v["face"]), "куска", v["track"], f"поворот {v['deg']}",
                  f"зум {max(s['z'] for s in v['face']) * v['rn']:.2f}", flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_inspoy_walls.py")
    for k in range(len(PH)):
        for sty in ("outline", "shadow"):
            for dy in (-60, -30, 0, 30, 60):
                layer(k, sty, dy)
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
                v = variant(rng, v["plat"], v["n"], v["k"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Inspoy текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
