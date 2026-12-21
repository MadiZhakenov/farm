#!/usr/bin/env python3
"""POST-2185 Gains — UGC-текстволлы (11.12), повтор 2167 с новыми текстами: 9 историй ТЗ дословно, 500 TT + 500 YT + 20 IG.

Отличия от 2167 (build_2167_gains_walls.py):
  * тексты длиннее (82–95 слов) → ролик 12 с, 4 куска по 3 с одного человека в одной одежде (наезд через раз);
  * кегль ОДИН на все ролики режима (юзер 11.12: «главное чтоб везде размеры одинаковые были и не слишком маленькие»);
  * два режима на тест: «1» — вся история одним экраном; «2» — два экрана по 6 с, смена ровно на склейке 6 с, кегль крупнее;
  * переносы по смыслу: фразы размечены вручную (| — можно склеить в строку, || — конец фразы, не склеиваем),
    упаковка в строки по ширине кегля — только по этим границам; слова — ровно как в ТЗ (assert).
Фон — пул downloads/1781/pool: «наши от Влада» + хуки из Dropbox ТЗ (тот же, что в 2167). Истории 1, 4, 6, 7 — только девушки.
Звук: TT и IG — звук из ТЗ (@sbarrier_), YT — треки без Content ID. Громкость в два прохода −14 LUFS.
Уникализация не включена.

  python build_2185_gains_walls.py --test                     → тесты output/_work/2185/test (оба режима)
  python build_2185_gains_walls.py --batch --mode 1 --jobs 6  → output/2185_gains_{TT,YT}_500 + 2185_gains_IG_20
"""
from __future__ import annotations

import argparse
import functools
import json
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
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 12.0
NF = int(round(DUR * FPS))                                     # 360
SEG = (90, 90, 90, 90)                                         # 4 куска по 3 с
PAGE_T = 6.0                                                   # режим 2: смена экрана — на склейке 6 с
SRC = ROOT / "downloads" / "1781" / "pool"
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8"))
WORK = ROOT / "output" / "_work" / "2185"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
MAXW = 780
ZMAX = 1.35
SOUND = str(ROOT / "downloads" / "2185" / "music" / "sound.mp3")
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = [str(NOCID / f) for f in ("house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3",
                                      "funk_527077.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "warm_acoustic_232912.mp3")]
FEMALE = {1, 4, 6, 7}                                          # бойфренд / бывший «he» / соседка / «she used to make me»
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "2185_gains_TT_500", "YT": "2185_gains_YT_500", "IG": "2185_gains_IG_20"}

T = dict(enumerate(json.loads((ROOT / "downloads" / "2185" / "texts.json").read_text(encoding="utf-8")), 1))

PH = {   # | — граница фразы (можно склеить в строку), || — конец фразы, ^ — запасной перенос, только если фраза не влезает
    1: 'my boyfriend told ^ the whole table | i was ^ “terrible with money.” || i almost let it go | until the check came | and he slid it ^ under my napkin | like nobody ^ could see him 😭 || “can you get me again?” || i paid for my own food, | went home | and opened Gains | to practice reading ^ trading charts. || i could finally | make sense ^ of the candle | i’d circled in my notes. || at 8 the next morning | i got a text from him. || “can you help me ^ figure out ^ where my money goes?” || would you answer that?',
    2: 'my friend texted | “please stop inviting me” | and then showed up ^ at my door | an hour later | with a loaf of bread. || i thought she was there | to give me my stuff back. || she sat next to me, | saw me on Gains | with a trading chart open | and “what is a candlestick” | scribbled in my notebook. || then she went, | “okay, | if we’re admitting stuff… | i’ve been checking ^ the menu prices | before i answer ^ the group chat.” || we made toast that night. || now “toast at mine?” | gets more yeses | than any dinner reservation | we’ve ever made.',
    3: 'my mom texted | “we need to talk about ^ what you do every night” | and then refused ^ to elaborate. || by the time she came over | i had a whole speech ready | about why ^ i was learning to trade. || she saw Gains open, | set a mug next to my laptop | and pulled up ^ the other chair. || “remember when ^ you used to do homework ^ in the kitchen?” | she said. || “i used to make tea | so i’d have an excuse ^ to sit with you.” || anyway | she bought a longer charger ^ for the kitchen.',
    4: 'my ex accidentally sent me | a screenshot of himself ^ making fun of me. || the meme was ^ at the bottom. || right above it ^ he’d written | “she has a finance era ^ now apparently.” || my finance era ^ was literally me | learning to read charts ^ on Gains | and crossing things off ^ a list titled | “stuff i don’t get yet.” || two weeks later ^ he texted | “what’s that chart site ^ you were on?” || i sent the link. || he replied | “ty don’t tell ^ the group chat.” || same group chat btw 😭',
    5: 'my dad asked ^ for my trading notebook | and i put my hand ^ over page one | so fast he asked ^ what i was hiding. || it said ^ “what is a candle” | three times | with increasingly aggressive ^ question marks. || i pulled up ^ the trading chart on Gains | and showed him ^ the first candle | i’d figured out how to read. || after a minute he went, | “do you have ^ another notebook?” || i thought he was about ^ to tell me to start over. || he opened it to page one | and wrote ^ “what is a candle?”',
    6: 'my roommate left a note ^ on my laptop that said | “you can stop now.” || i’d spent three nights | learning to read ^ trading charts on Gains | and fully expected ^ a roommate intervention. || then i flipped the note over. || “your plate’s ^ in the microwave. | press 2.” || i ate, | came back | and found her in my chair | squinting at the screen. || “okay but ^ why is that one red?” | she asked. || i could actually answer that. || there was already ^ a second chair ^ pulled up beside mine.',
    7: 'my sister sent me a photo ^ from dinner | and said “zoom in.” || i went straight to my laptop | in the background ^ with Gains open | because i thought ^ she’d caught me ^ ignoring everyone. || she sent ^ a second screenshot. || it was the message ^ she’d sent our mom ^ with the photo. || “remember when ^ she used to make me ^ order for her? | she just spent ten minutes | showing uncle mike ^ how to read a trading chart | and told him to wait | because she ^ wasn’t finished.” || i was genuinely about ^ to apologize ^ for talking too much.',
    8: 'my friend said | “can you put that away ^ for one night” | right in the middle of me | showing her ^ how i read a trading chart ^ on Gains. || i closed the laptop | and started doing that thing | where you pretend ^ you didn’t care | about telling ^ the story anyway. || then she slid ^ her phone over. || she had a note open | with three questions, | and the first one ^ was underlined. || “i meant ^ put the laptop away | and come sit next to me. | what does the little stick ^ on top mean?” || she’d been listening harder ^ than i was talking.',
    9: 'i told my mom | i’d been learning to trade ^ on Gains | and she said “i know.” || which was weird | because she was ^ the first person i’d told. || she dug ^ a crumpled grocery list ^ out of her purse. || on the back i’d written | “ask someone ^ what a candlestick is.” || underneath, ^ in her handwriting, | was “ask me ^ when you figure it out.” || so i explained it ^ over dinner. || halfway through she went | “wait, let me get a pen.” || flip the list over now | and there are notes ^ in both our handwriting.',
}


def sentences(k: int) -> list[list[str]]:
    """Фразы по предложениям; внутри фразы « ^ » — запасные места переноса."""
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, 0)


def adv(px: int) -> int:
    return round(px * 1.2)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[tuple[str, ...], tuple[int, ...]] | None:
    """Строки по смыслу: фразы одной фразы-предложения склеиваются, пока влезают в MAXW. Возвращает строки и индексы
    строк, после которых кончается предложение (там можно резать на экраны). None — фраза сама не влезает."""
    lines, ends = [], []
    for s in sentences(k):
        units = []
        for ph in s:                                            # фраза целиком, а если не влезает — по запасным « ^ »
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
    else:                                                       # режем на конце предложения ближе к середине
        cut = min(ends[:-1], key=lambda e: max(e, len(lines) - e))
        out = (lines[:cut], lines[cut:])
    if max(len(pg) for pg in out) * adv(px) > (Y1 - Y0) - 40:
        return None
    return out


@functools.lru_cache(maxsize=None)
def px_mode(mode: int) -> int:
    """Один кегль на все 9 историй: самый крупный, при котором каждая влезает (1 экран или каждый из 2 экранов)."""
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
    import hashlib
    px = px_mode(mode)
    hid = hashlib.md5("\n".join(pages(k, px, mode)[page]).encode()).hexdigest()[:8]   # правка текста → новый слой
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
        lw = A._line_width_mixed(ln, font, px, 0)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, 0)
        y += a
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=6, opacity=0.6, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tmp.replace(png)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- люди и клипы ----------------
def person(c: str) -> str:
    """Кто в кадре (и в чём): как в 2167 — gw/gwB делим по серии IMG, хуки Gains — по автору и наряду."""
    s = c[2:] if c.startswith("v_") else c
    if " hook (" in s:
        who, num = s.split(" hook (")
        num = int(num.split(")")[0])
        return {"cody_willis": {3: "cody_grey", 6: "cody_grey", 7: "cody_grey", 9: "cody_grey", 10: "cody_grey",
                                153: "cody_black", 158: "cody_black", 168: "cody_black"},
                "ilianniaangel": {10: "ilia_blue", 14: "ilia_blue", 17: "ilia_blue", 18: "ilia_blue", 24: "ilia_blue",
                                  25: "ilia_blue", 56: "ilia_car", 57: "ilia_car", 61: "ilia_car"}}.get(who, {}).get(
            num, who if who in ("Edvard K", "Taryn Hall") else "")
    n = int(re.search(r"IMG_(\d+)", s).group(1))
    if 5663 <= n <= 5670:
        return "dark"
    if 5700 <= n <= 5799:
        return "fr2"
    if 8101 <= n <= 8103:
        return "bun_hoodie"
    if 8077 <= n <= 8108:
        return "bun_tank"
    return s.split("_")[0] + f"_{n}"


@functools.lru_cache(maxsize=None)
def people() -> dict:
    out: dict = {}
    for c, m in META.items():
        if m["src"] in ("vlad", "gains_hooks") and (SRC / c).exists() and m["n"] >= SEG[0] + 4 and person(c):
            out.setdefault(person(c), []).append(c)
    return {p: sorted(cs) for p, cs in out.items() if len(cs) >= len(SEG)}   # один клип — один кусок


def gender(p: str) -> str:
    return META[people()[p][0]]["g"]


def rand_box(rng: random.Random, z: float) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.08, 0.08) * W
    cy = H / 2 + rng.uniform(-0.06, 0.06) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, mode: int, who: str | None = None) -> dict:
    ps = [p for p in people() if k not in FEMALE or gender(p) == "f"]
    p = who if who in ps else rng.choices(ps, weights=[len(people()[q]) for q in ps])[0]
    pool = sorted(people()[p], key=lambda c: use.get(c, 0) + rng.random() * 2)
    cs = pool[:len(SEG)]
    rng.shuffle(cs)
    for c in cs:
        use[c] = use.get(c, 0) + 1
    za = rng.uniform(1.0, 1.12)
    zb = min(ZMAX, za + rng.uniform(0.12, 0.2))                 # наезд на склейке через раз
    if rng.random() < 0.5:
        za, zb = zb, za
    segs = [dict(clip=c, f0=rng.randint(0, max(0, META[c]["n"] - nf - 2)), nf=nf, **rand_box(rng, za if i % 2 == 0 else zb))
            for i, (c, nf) in enumerate(zip(cs, SEG))]
    tr = rng.choice(YT_TRACKS if plat == "YT" else [SOUND])
    v = dict(plat=plat, n=n, k=k, who=p, mode=mode, segs=segs, mirror=rng.random() < 0.5,
             bri=round(rng.uniform(-0.09, -0.03), 3), cy=rng.choice(cys(k, mode)), track=tr,
             ss=round(rng.uniform(0.5, max(0.6, tlen(tr) - DUR - 1.0)), 2))
    assert all(s["z"] <= ZMAX + 1e-6 for s in segs)
    return v


def order_rows() -> list[tuple[str, int]]:
    order, cnt = [], {"TT": 0, "YT": 0, "IG": 0}
    for i in range(sum(COUNTS.values())):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                               ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order


def plan(mode: int, seed: int = 2185) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    return [variant(rng, plat, n, j % 9 + 1, use, mode) for j, (plat, n) in enumerate(order_rows())]


# ---------------- сборка ----------------
@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def afx() -> str:
    return f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float) -> str:
    """Громкость в два прохода (однопроходный loudnorm на коротком куске гуляет −11…−16)."""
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
                  f"{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},format=yuv420p[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    cur = "bg"
    for j, (png, tx, ty) in enumerate(lays):
        ins += ["-i", str(png)]
        en = "" if n_pg == 1 else (f":enable='lt(t,{PAGE_T - 0.01:.2f})'" if j == 0 else f":enable='gte(t,{PAGE_T - 0.01:.2f})'")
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


MIX_CH = 200                                                   # микс без соцсети: папки по 200, остаток — отдельной


def mix_folder(n: int, total: int) -> str:
    i = n // MIX_CH
    size = min(MIX_CH, total - i * MIX_CH)
    return f"2185_gains_{size}_p{i + 1}"


def out_path(plat: str, n: int, total: int = 0) -> Path:
    if plat == "X":                                            # 11.12: «без надписи соц сети», 200 + 50
        return ROOT / "output" / mix_folder(n, total) / f"2185_gains_{n + 1:03d}_1.mp4"
    if total:                                                  # 11.12: микс по площадке одной папкой (TT 250, IG 50)
        return ROOT / "output" / f"2185_gains_{plat}_{total}" / f"2185_gains_{plat.lower()}_{n + 1:03d}_1.mp4"
    return ROOT / "output" / FOLDER[plat] / f"2185_gains_{plat.lower()}_{n + 1:03d}_1.mp4"


def plan_mix(total: int, plat: str = "X", start: int = 0) -> list[dict]:
    """Микс режимов (юзер 11.12): через один — 1 экран / 2 экрана; истории по кругу; звук: YT — без Content ID, иначе из ТЗ.
    start > 0 — добивка: продолжение того же плана (строки start…start+total), папка …_p2, номера файлов дальше."""
    rng = random.Random({"X": 21850, "TT": 21851, "IG": 21852, "YT": 21853}[plat])
    use: dict = {}
    rows = [variant(rng, plat, i, i % 9 + 1, use, 1 + i % 2) for i in range(start + total)][start:]
    if start and plat != "X":
        for v in rows:
            v["out"] = str(ROOT / "output" / f"2185_gains_{plat}_{total}_p{start // total + 1}" /
                           f"2185_gains_{plat.lower()}_{v['n'] + 1:03d}_1.mp4")
    return rows


def text_sheet() -> Path:
    """Все 9 историй в обоих режимах на сером фоне — проверить переносы и одинаковый кегль."""
    tiles = []
    for mode in (1, 2):
        for k in T:
            for i in range(len(pages(k, px_mode(mode), mode))):
                png, x, y = layer(k, mode, i, cys(k, mode)[len(cys(k, mode)) // 2])
                bg = Image.new("RGB", (W, H), (70, 74, 80))
                im = Image.open(png)
                bg.paste(im, (x, y), im)
                tiles.append(bg.resize((W // 4, H // 4)))
    cols = 9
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
    rng = random.Random(int(time.time()))
    use: dict = {}
    plats = ["TT", "YT", "IG", "TT", "YT", "TT", "YT", "TT", "IG"]
    who1 = {1: "ilia_blue", 2: "Edvard K", 3: "bun_hoodie", 4: "Taryn Hall", 5: "cody_grey", 6: "fr2", 7: "dark", 8: "bun_tank", 9: "dark"}
    who2 = {1: "dark", 2: "bun_tank", 3: "cody_grey", 4: "bun_hoodie", 5: "Edvard K", 6: "Taryn Hall", 7: "ilia_blue", 8: "fr2", 9: "Edvard K"}
    rows = [variant(rng, plat, k, k, use, mode, (who1 if mode == 1 else who2)[k])
            for mode in (1, 2) for k, plat in zip(range(1, 10), plats)]
    for v in rows:
        for i in range(len(pages(v["k"], px_mode(v["mode"]), v["mode"]))):
            layer(v["k"], v["mode"], i, v["cy"])

    def one(v):
        dest = out / f"2185_{v['mode']}ekr_t{v['k']}_{v['plat'].lower()}_{v['who'].replace(' ', '')}.mp4"
        render(v, dest)
        return dest
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(one, rows):
            print(d.name, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool, mode: int, mix: int = 0, plat: str = "X", start: int = 0) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_mix(mix, plat, start) if mix else plan(mode)
    cl = Claims(WORK / ((f"claims_mix_{plat}" if plat != "X" else "claims_mix") if mix else "claims"))
    prog = Progress("build_2185_gains_walls.py")
    for md in ((1, 2) if mix else (mode,)):                  # все слои заранее — заодно проверка безопасной зоны
        for k in T:
            for cy in cys(k, md):
                for i in range(len(pages(k, px_mode(md), md))):
                    layer(k, md, i, cy)
    made = [0]
    t0 = time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = Path(v["out"]) if "out" in v else out_path(v["plat"], v["n"], mix)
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
        prog("2185 Gains текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--mode", type=int, default=1, choices=(1, 2))
    ap.add_argument("--mix", type=int, default=0, help="N роликов вперемешку 1/2 экрана (без --plat — без соцсети, папки по 200)")
    ap.add_argument("--plat", default="X", choices=("X", "TT", "YT", "IG"))
    ap.add_argument("--start", type=int, default=0, help="добивка: с какой строки плана (папка _p2)")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.sheet:
        print("кегль: 1 экран", px_mode(1), "px · 2 экрана", px_mode(2), "px")
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.mode, a.mix, a.plat, a.start)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
