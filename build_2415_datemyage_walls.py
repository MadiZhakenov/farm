#!/usr/bin/env python3
"""POST-2415 DateMyAge — простые текстволлы (17.12): 10 историй ТЗ дословно («i’m 50 … christmas … DateMyAge»),
600 TT + 600 YT + 30 IG × 12 с.

Шаблон — build_2185_gains_walls.py (длинные истории 70–87 слов, переносы по смыслу, один кегль на режим):
  * режим «1» — вся история одним экраном; «2» — два экрана по 6 с, смена ровно на склейке 6 с;
  * фон — 8 сцен Flow → Veo (героиня ~50 у ёлки, кухня, машина, окно, кошка, собака, ресторан; сток юзер забраковал),
    PROMPTS: output/_work/2415/PROMPTS_2415.md; прокси 1080×1920 30 к/с (output/_work/2415/proxy_ai.py),
    брак Veo вырезан окнами кадров (meta.json «win»);
  * 4 куска ~3 с из разных сцен (длина подстраивается под окно), наезд через раз (≤ 1,2 — исходник 720p), зеркало,
    сцена затемняется по своей яркости; текст белый, тонкая чёрная обводка + мягкая тень.
Звук: TT/IG — трендовые звуки из 2359 DateMyAge, YT — треки без Content ID. Громкость −14 LUFS в два прохода.
Уникализация не включена.

  python build_2415_datemyage_walls.py --test            → output/_work/2415/test (оба режима) + text_sheet.jpg
  python build_2415_datemyage_walls.py --batch --jobs 6  → output/2415_datemyage_{TT_600,YT_600,IG_30}
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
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
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 12.0
NF = int(round(DUR * FPS))                                     # 360
NSEG = 4                                                       # 4 куска ~3 с
PAGE_T = 6.0
SRC = ROOT / "downloads" / "2415" / "proxy_ai"
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8"))
WORK = ROOT / "output" / "_work" / "2415"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
MAXW = 780
ZMAX = 1.2                                                     # Veo 720p → 1080p, сильнее не зумим
STROKE = 3
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TREND = ROOT / "downloads" / "drops_ghost" / "music"
YT_TRACKS = [str(NOCID / f) for f in ("piano_508963.mp3", "sadpiano_575883.mp3", "lofi_568156.mp3", "lofi_568164.mp3",
                                      "lofi_573883.mp3", "warm_acoustic_232912.mp3")]
TT_TRACKS = [str(TREND / f) for f in ("piano_hush_7673184751242676258.mp3", "paper_moon_static_7684150368565250075.mp3",
                                      "wyw_sweetie_7693157397116799762.mp3")]
COUNTS = {"TT": 600, "YT": 600, "IG": 30}
FOLDER = {p: f"2415_datemyage_{p}_{n}" for p, n in COUNTS.items()}

T = dict(enumerate(json.loads((ROOT / "downloads" / "2415" / "texts.json").read_text(encoding="utf-8")), 1))

PH = {   # | — граница фразы (можно склеить в строку), || — конец фразы, ^ — запасной перенос, только если фраза не влезает
    1: 'i’m 50 and my daughter | asked me to come over ^ after christmas dinner | because her in-laws | “like to keep ^ dinner small.” || i said sure. || then she asked | if i could still ^ make the potatoes | and drop them off ^ by noon. || i mentioned it | to a man on DateMyAge | and he asked | what i was making ^ for myself. || i hadn’t bought ^ anything for one. || would you make ^ the potatoes | or let them figure out | their own dinner?',
    2: 'my son gave me ^ a key to his house | “so you never ^ feel alone.” || last night i asked | if i could use it | to drop off ^ his christmas gift. || he said to leave it ^ on the porch | because they were having ^ people over. || i’m 50. || i sat in my car | and replied to a man ^ on DateMyAge | who’d asked | if i wanted to get coffee ^ this week. || why was it easier | to say yes to a stranger | than to ask my son | if i could come inside?',
    3: 'last christmas | i ate dinner standing | at the kitchen counter | because setting one place | felt ridiculous. || this year | i booked a table for two | before i had anyone ^ to ask. || i’m 50 | and i’ve been talking | to a man on DateMyAge | for three weeks. || when i told my sister | i might invite him, | she said ^ it sounded desperate. || would you ask him anyway | or go enjoy the meal ^ by yourself?',
    4: 'i’m 50 and my daughter | just asked me to move | our christmas video call | because her ^ boyfriend’s family | is doing matching pajamas | at the same time. || fair enough. || then she said, | “you’re flexible, right? | you don’t have anyone ^ coming over.” || i’d actually made ^ coffee plans | with a man ^ from DateMyAge. || i almost canceled on him | before it hit me | that i do this ^ every year. || would you move ^ your plans | or tell her ^ you’re busy?',
    5: 'my ex asked | if i could host ^ christmas again | “so the kids don’t feel | like anything’s changed.” || the kids are 24 and 27. || he also asked | if his girlfriend ^ could come. || i’m 50 | and i know exactly ^ how it’ll go. || everyone will leave ^ at nine | and i’ll be eating pie | alone over the sink. || a man on DateMyAge | asked if i wanted | to see the christmas lights | that night. || would you host ^ and go after, | or let your ex ^ host for once?',
    6: 'my sister invited me ^ to christmas dinner, | then sent me ^ the seating chart. || she put me next to a man | i’ve turned down twice | because “it would be nice | if you both ^ had somebody.” || i’m 50. || i know exactly | how quiet my house gets | when i get home. || i’ve been talking ^ to someone | on DateMyAge | who actually asks me | what i want to do. || would you tell your sister | to move your seat | or make your own plans?',
    7: 'i’m 50 and my friend | told me to ^ “just ask for help” | if christmas felt lonely. || so for once i did. || i asked if i could ^ come over ^ for coffee | and she said | “of course, | can you watch the kids | while i wrap presents?” || i nearly said yes | because at least | the house would be loud. || then i remembered | i’d told a man ^ on DateMyAge | i’d let him know | if i was free. || would you take ^ the coffee invite | or tell your friend | what you actually meant?',
    8: 'my daughter caught me | wrapping a book ^ for myself | last christmas | and told me it was | “kind of sad.” || i’m 50. || i knew everyone else | would be ^ opening something | and i wanted one thing | under the tree | with my name on it. || this year a man | i’ve been chatting with ^ on DateMyAge | asked what i was reading, | then suggested ^ we swap books. || my daughter says | exchanging gifts | before a first date ^ is weird. || would you do it?',
    9: 'i’m 50 and my neighbor | asked if i’d feed her cat ^ on christmas | because ^ “you’re home anyway.” || she leaves a spare key ^ with me | every year. || last year i stayed ^ ten minutes | after putting ^ the food down | because her radio was on | and it felt like | somebody was home. || this year a man ^ on DateMyAge | invited me to lunch. || my neighbor asked | if i could move it. || would you tell her | why it matters | or just say ^ you’re busy?',
    10: 'my son asked | if i’d keep the dog ^ on christmas | because his in-laws | don’t allow pets. || i said yes | before he finished asking. || then he went | “good, | you’ll have ^ some company too.” || i’m 50 | and that was the first time | he’d acknowledged | i was spending ^ christmas alone. || i’d just made plans | with a man i met ^ on DateMyAge | and realized | i was about to cancel them | without even ^ telling my son. || would you take ^ the dog anyway | or call him back?',
}


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, STROKE)


def adv(px: int) -> int:
    return round(px * 1.2)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[tuple[str, ...], tuple[int, ...]] | None:
    lines, ends = [], []
    for s in sentences(k):
        units = []
        for ph in s:
            units += [words(ph)] if line_w(words(ph), px) <= MAXW else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if line_w(u, px) > MAXW:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and line_w(cand, px) > MAXW:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
        ends.append(len(lines))
    return tuple(lines), tuple(ends)


@functools.lru_cache(maxsize=None)
def pages(k: int, px: int, mode: int) -> tuple[tuple[str, ...], ...] | None:
    p = pack(k, px)
    if p is None:
        return None
    lines, ends = p
    if mode == 1:
        out = (lines,)
    else:
        cut = min(ends[:-1], key=lambda e: max(e, len(lines) - e))
        out = (lines[:cut], lines[cut:])
    if max(len(pg) for pg in out) * adv(px) > (Y1 - Y0) - 40:
        return None
    return out


@functools.lru_cache(maxsize=None)
def px_mode(mode: int) -> int:
    for px in range(72, 35, -1):
        if all(pages(k, px, mode) for k in T):
            return px
    raise SystemExit(f"режим {mode}: не влезает даже в 36 px")


def cys(k: int, mode: int) -> tuple[int, ...]:
    px = px_mode(mode)
    h = max(len(pg) for pg in pages(k, px, mode)) * adv(px)
    lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
    if hi <= lo:
        return (int((Y0 + Y1) / 2),)
    return tuple(sorted({int(lo + (hi - lo) * f) for f in (0.3, 0.5, 0.7)}))


def layer(k: int, mode: int, page: int, cy: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_mode(mode)
    hid = hashlib.md5(("\n".join(pages(k, px, mode)[page]) + f"s{STROKE}").encode()).hexdigest()[:8]
    png = LAY / f"L{k}_m{mode}p{page}_{px}_{cy}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, a = R._load_font(px), adv(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = pages(k, px, mode)[page]
    y = int(cy - len(lines) * a / 2)
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, STROKE)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, STROKE)
        y += a
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tmp.replace(png)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- фон ----------------
@functools.lru_cache(maxsize=None)
def luma() -> dict:
    """Средняя яркость каждого клипа (0…1) по 5 кадрам — чтобы затемнить светлые (снег, окно) сильнее."""
    cache = WORK / "luma.json"
    have = json.loads(cache.read_text()) if cache.exists() else {}
    for c, m in META.items():
        if c in have:
            continue
        vals = []
        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m['n'] / FPS * f:.2f}", "-i", str(SRC / c), "-frames:v", "1",
                                "-vf", "scale=54:96,format=gray", "-f", "rawvideo", "-"], capture_output=True)
            if r.stdout:
                vals.append(sum(r.stdout) / len(r.stdout) / 255)
        have[c] = round(sum(vals) / len(vals), 3)
    cache.write_text(json.dumps(have, indent=1))
    return have


def dim(c: str) -> float:
    """Множитель яркости: светлые клипы темнее (до 0,6), тёмные почти не трогаем."""
    return round(min(0.92, max(0.6, 0.40 / max(luma()[c], 0.05))), 3)


def rand_box(rng: random.Random, z: float) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.08, 0.08) * W
    cy = H / 2 + rng.uniform(-0.06, 0.06) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))




@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def lengths(caps: list[int], rng: random.Random) -> list[int] | None:
    """Длины 4 кусков: ~3 с (82–98 кадров), не длиннее окна; сумма ровно NF. None — не собрать."""
    ls = [min(c, rng.randint(82, 98)) for c in caps]
    while sum(ls) != NF:
        d = NF - sum(ls)
        room = [i for i in range(len(ls)) if (ls[i] < min(caps[i], 125) if d > 0 else ls[i] > 60)]
        if not room:
            return None
        i = rng.choice(room)
        ls[i] += 1 if d > 0 else -1
    return ls


def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, mode: int, first: str | None = None) -> dict:
    """4 разные сцены (реже использованные — первыми), из каждой — окно без брака."""
    while True:
        cs = sorted(META, key=lambda c: use.get(c, 0) + rng.random() * 2)[:NSEG]
        rng.shuffle(cs)
        if first in META:
            cs = [first] + [c for c in cs if c != first][:NSEG - 1]
        wins = [rng.choice([w for w in META[c]["win"] if w[1] - w[0] >= 60]) for c in cs]
        ls = lengths([w[1] - w[0] - 1 for w in wins], rng)
        if ls:
            break
    for c in cs:
        use[c] = use.get(c, 0) + 1
    za = rng.uniform(1.0, 1.06)
    zb = min(ZMAX, za + rng.uniform(0.08, 0.14))
    if rng.random() < 0.5:
        za, zb = zb, za
    segs = [dict(clip=c, f0=rng.randint(w[0], w[1] - nf - 1), nf=nf, dim=dim(c), **rand_box(rng, za if i % 2 == 0 else zb))
            for i, (c, w, nf) in enumerate(zip(cs, wins, ls))]
    cuts = [sum(ls[:i]) for i in range(1, NSEG)]
    tr = rng.choice(YT_TRACKS if plat == "YT" else TT_TRACKS)
    v = dict(plat=plat, n=n, k=k, mode=mode, segs=segs, mirror=rng.random() < 0.5, cy=rng.choice(cys(k, mode)),
             page_t=round(min(cuts, key=lambda c: abs(c - NF / 2)) / FPS, 3),   # смена экрана — на склейке у середины
             track=tr, ss=round(rng.uniform(0.5, max(0.6, tlen(tr) - DUR - 1.0)), 2))
    assert all(s["z"] <= ZMAX + 1e-6 for s in segs)
    return v


def plan(seed: int = 2415) -> list[dict]:
    """Площадки вперемешку; истории по кругу; режимы через один (1 экран / 2 экрана), каждая история — в обоих."""
    rng = random.Random(seed)
    use: dict = {}
    rows, cnt = [], {p: 0 for p in COUNTS}
    order = [p for p in ("TT", "YT") for _ in range(COUNTS[p])]
    order = [x for pair in zip(order[:COUNTS["TT"]], order[COUNTS["TT"]:]) for x in pair] + ["IG"] * COUNTS["IG"]
    for j, p in enumerate(order):
        rows.append(variant(rng, p, cnt[p], cnt[p] % 10 + 1, use, 1 + (cnt[p] + cnt[p] // 10) % 2))   # 1/2 экрана через один (юзер 17.12)
        cnt[p] += 1
    return rows


# ---------------- сборка ----------------
def afx() -> str:
    return f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                        f"{afx()},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    n_pg = len(pages(v["k"], px_mode(v["mode"]), v["mode"]))
    lays = [layer(v["k"], v["mode"], i, v["cy"]) for i in range(n_pg)]
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        ins += G.gpu_input(SRC / s["clip"], crop=crop, resize=(W, H) if crop else None)
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},format=yuv420p,lutyuv=y='(val-16)*{s['dim']:.3f}+16'[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    cur = "bg"
    for j, (png, tx, ty) in enumerate(lays):
        ins += ["-i", str(png)]
        pt = v.get("page_t", PAGE_T) - 0.01
        en = "" if n_pg == 1 else (f":enable='lt(t,{pt:.3f})'" if j == 0 else f":enable='gte(t,{pt:.3f})'")
        out = "v" if j == n_pg - 1 else f"o{j}"
        fc.append(f"[{cur}][{n + j}:v]overlay={tx}:{ty}{en}[{out}]")
        cur = out
    fc.append(f"[{n + n_pg}:a]{afx()},{loud(v['track'], v['ss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"2415_datemyage_{plat.lower()}_{n + 1:03d}_1.mp4"


def text_sheet() -> Path:
    tiles = []
    for mode in (1, 2):
        for k in T:
            for i in range(len(pages(k, px_mode(mode), mode))):
                png, x, y = layer(k, mode, i, cys(k, mode)[len(cys(k, mode)) // 2])
                bg = Image.new("RGB", (W, H), (70, 74, 80))
                im = Image.open(png)
                bg.paste(im, (x, y), im)
                tiles.append(bg.resize((W // 4, H // 4)))
    cols = 10
    rows = -(-len(tiles) // cols)
    sheet = Image.new("RGB", (cols * W // 4, rows * H // 4), (20, 20, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * W // 4, (i // cols) * H // 4))
    out = WORK / "text_sheet.jpg"
    sheet.save(out, quality=88)
    return out


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    print("кегль: 1 экран", px_mode(1), "px · 2 экрана", px_mode(2), "px", flush=True)
    for mode in (1, 2):
        print(f"режим {mode}: строк", {k: [len(pg) for pg in pages(k, px_mode(mode), mode)] for k in T}, flush=True)
    print(text_sheet(), flush=True)
    print("яркость:", {c: (luma()[c], dim(c)) for c in META}, flush=True)
    rng = random.Random(24150)
    use: dict = {}
    rows = [variant(rng, plat, k, k, use, mode, first)
            for mode, k, plat, first in ((1, 1, "TT", "s1.mp4"), (1, 3, "YT", "s8.mp4"), (1, 5, "TT", "s5.mp4"),
                                         (1, 8, "IG", "s4.mp4"), (2, 2, "TT", "s2.mp4"), (2, 4, "YT", "s3.mp4"),
                                         (2, 9, "TT", "s6.mp4"), (2, 10, "YT", "s7.mp4"))]

    def one(v):
        dest = out / f"2415_{v['mode']}ekr_t{v['k']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(one, rows):
            print(d.name, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2415_datemyage_walls.py")
    luma()
    for md in (1, 2):
        for k in T:
            for cy in cys(k, md):
                for i in range(len(pages(k, px_mode(md), md))):
                    layer(k, md, i, cy)
    made = [0]
    t0 = time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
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
                v = variant(rng, v["plat"], v["n"], v["k"], {}, v["mode"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2415 DateMyAge текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.sheet:
        print("кегль: 1 экран", px_mode(1), "px · 2 экрана", px_mode(2), "px")
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
