#!/usr/bin/env python3
"""POST-2167 Gains — UGC-текстволлы (10.12): 9 историй ТЗ дословно, 500 TT + 500 YT + 20 Instagram, 10 с.

Формат — как 1781 Drops (build_1781_drops_walls.py): обычное видео из жизни + большой текст по центру, лицо закрывать можно.
Фон: пул downloads/1781/pool — «наши от Влада» (девушки gw/gwB + Face reactions fr) и хуки из Dropbox ТЗ (Gains: Edvard K,
cody_willis — мужчины; Taryn Hall, ilianniaangel — девушки). В каждом ролике 3 куска одного человека (склейки с наездом
через раз), без реверса. Тексты 1 (boyfriend), 4 (ex … «finance girl»), 7 (sister … «she used to ask me») — только девушки.
Звук: TT и IG — звук из ТЗ (@sbarrier_ «original sound»), YT — треки без Content ID. Громкость в два прохода −14 LUFS.
Уникализация не включена (по умолчанию — только бесплатное разнообразие: человек, куски, кроп/зум ≤1,35, зеркало,
яркость, вёрстка текста, отрезок музыки).

  python build_2167_gains_walls.py --test            → тесты в output/_work/2167/test
  python build_2167_gains_walls.py --batch --jobs 6  → output/2167_gains_{TT,YT}_500 + 2167_gains_IG_20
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

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 10.0
NF = int(round(DUR * FPS))                                     # 300
SEG = (100, 100, 100)                                          # 3 куска по 3,33 с
SRC = ROOT / "downloads" / "1781" / "pool"
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8"))
WORK = ROOT / "output" / "_work" / "2167"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
ZMAX = 1.35
SOUND = str(ROOT / "downloads" / "2167" / "music" / "sound.mp3")
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = [str(NOCID / f) for f in ("house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3",
                                      "funk_527077.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "warm_acoustic_232912.mp3")]
FEMALE = {1, 4, 7}
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "2167_gains_TT_500", "YT": "2167_gains_YT_500", "IG": "2167_gains_IG_20"}

T = {   # ТЗ дословно (регистр, кавычки, эмодзи), переносы — по ширине
    1: "my boyfriend told the whole table i was bad with money. the server hadn’t even brought the check yet 😭 i didn’t say "
       "anything until he slid it toward me and whispered “can you get me again?” later i got home, opened Gains and went back "
       "to the chart i’d been trying to understand all week. guess who texted me asking for help with his budget the next "
       "morning. would you have answered?",
    2: "my friend texted “stop inviting me to stuff” and i thought we were done. she came over an hour later, saw me on Gains "
       "with “what is a candlestick” open in another tab, and went “oh. you’re allowed to ask questions you feel dumb asking?” "
       "then she told me she couldn’t afford the places we kept picking. we made toast. now toast night is the plan everybody "
       "actually makes it to.",
    3: "my mom texted “we need to talk about what you’re doing at night.” i was ready for a whole lecture about trading. she "
       "walked in, saw Gains open, and put a mug next to my laptop. there was another one in her hand. “you used to do your "
       "homework in the kitchen with me,” she said. “i miss that.” anyway guess where my laptop lives now.",
    4: "my ex sent me a screenshot of the group chat by accident. right above the meme he meant to send was “she thinks she’s "
       "a finance girl now.” yeah, me, with Gains open and a notebook full of questions. two weeks later he texted “what’s "
       "that chart site you were using?” i sent him the link. then i scrolled up to check if he’d ever even deleted the "
       "screenshot. still there.",
    5: "my dad asked to see my trading notes and i nearly closed the laptop. the first page literally said “figure out what a "
       "candle means” three times. i showed him the chart on Gains anyway. he looked at it for a while and asked if i had "
       "another notebook. i thought he wanted me to start over. he wanted one for himself.",
    6: "i found a note on my desk that said “you don’t have to do it all tonight” and immediately thought my roommate was "
       "telling me to close my laptop. then i saw the second line. “i saved you a plate.” she’d watched me try to understand "
       "the same chart on Gains for three nights in a row. after dinner she sat down next to me and asked what the little red "
       "bars meant.",
    7: "my sister sent me a photo from our family dinner and i zoomed in because my laptop was open to Gains in the background. "
       "i’d spent the whole night convinced everyone thought it was silly that i was learning to trade. then i read what "
       "she’d written under the photo. “she used to ask me to make phone calls for her.” why did that get me more than an "
       "actual compliment?",
    8: "my friend said “can you put that away for one night” when i opened Gains. i shut the laptop and got embarrassed "
       "because i’d just spent ten minutes trying to explain a chart. then she pulled out her phone. “your screen’s too small. "
       "can you send me the link so i can follow?” she’d been quiet because she was taking notes. i thought she was waiting "
       "for me to stop talking.",
    9: "i told my mom i’d been learning to trade on Gains and she said “oh, i know.” i hadn’t told anyone. then she handed me "
       "back a grocery list i’d left at her place. on the back i’d written “ask someone what a candlestick is.” underneath, "
       "in her handwriting, was “ask me when you figure it out.” anyway she made me explain it twice.",
}
STYLES = ("shadow", "stroke")                                   # тесты — оба; партия — что выберет юзер

# логические переносы (юзер: «логического переноса не забывай») — по фразе/придаточному на строку, слова ТЗ дословно
TL = {
    1: ["my boyfriend told the whole table", "i was bad with money.", "the server hadn’t even", "brought the check yet 😭",
        "i didn’t say anything", "until he slid it toward me", "and whispered", "“can you get me again?”", "later i got home,",
        "opened Gains", "and went back to the chart", "i’d been trying", "to understand all week.", "guess who texted me",
        "asking for help with his budget", "the next morning.", "would you have answered?"],
    2: ["my friend texted", "“stop inviting me to stuff”", "and i thought we were done.", "she came over an hour later,",
        "saw me on Gains", "with “what is a candlestick”", "open in another tab,", "and went “oh.", "you’re allowed to ask questions",
        "you feel dumb asking?”", "then she told me", "she couldn’t afford the places", "we kept picking.", "we made toast.",
        "now toast night is the plan", "everybody actually makes it to."],
    3: ["my mom texted", "“we need to talk about", "what you’re doing at night.”", "i was ready for a whole lecture",
        "about trading.", "she walked in,", "saw Gains open,", "and put a mug", "next to my laptop.", "there was another one",
        "in her hand.", "“you used to do your homework", "in the kitchen with me,”", "she said.", "“i miss that.”",
        "anyway guess where", "my laptop lives now."],
    4: ["my ex sent me a screenshot", "of the group chat by accident.", "right above the meme", "he meant to send was",
        "“she thinks she’s", "a finance girl now.”", "yeah, me,", "with Gains open", "and a notebook", "full of questions.",
        "two weeks later he texted", "“what’s that chart site", "you were using?”", "i sent him the link.",
        "then i scrolled up to check", "if he’d ever even deleted", "the screenshot.", "still there."],
    5: ["my dad asked to see", "my trading notes", "and i nearly closed the laptop.", "the first page literally said",
        "“figure out what a candle means”", "three times.", "i showed him the chart", "on Gains anyway.",
        "he looked at it for a while", "and asked if i had", "another notebook.", "i thought he wanted me", "to start over.",
        "he wanted one for himself."],
    6: ["i found a note on my desk", "that said “you don’t have to", "do it all tonight”", "and immediately thought",
        "my roommate was telling me", "to close my laptop.", "then i saw the second line.", "“i saved you a plate.”",
        "she’d watched me try", "to understand the same chart", "on Gains", "for three nights in a row.", "after dinner",
        "she sat down next to me", "and asked what", "the little red bars meant."],
    7: ["my sister sent me a photo", "from our family dinner", "and i zoomed in", "because my laptop was open",
        "to Gains in the background.", "i’d spent the whole night", "convinced everyone thought", "it was silly",
        "that i was learning to trade.", "then i read what she’d written", "under the photo.", "“she used to ask me",
        "to make phone calls for her.”", "why did that get me more", "than an actual compliment?"],
    8: ["my friend said", "“can you put that away", "for one night”", "when i opened Gains.", "i shut the laptop",
        "and got embarrassed", "because i’d just spent", "ten minutes", "trying to explain a chart.", "then she pulled out her phone.",
        "“your screen’s too small.", "can you send me the link", "so i can follow?”", "she’d been quiet",
        "because she was taking notes.", "i thought she was waiting", "for me to stop talking."],
    9: ["i told my mom", "i’d been learning to trade", "on Gains", "and she said “oh, i know.”", "i hadn’t told anyone.",
        "then she handed me back", "a grocery list", "i’d left at her place.", "on the back i’d written", "“ask someone",
        "what a candlestick is.”", "underneath,", "in her handwriting, was", "“ask me when you figure it out.”",
        "anyway", "she made me explain it twice."],
}
for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(TL[_k]).split() == T[_k].split(), _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int, sw: int = 0) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, sw)


@functools.lru_cache(maxsize=None)
def px_max(k: int) -> int:
    """Самый крупный кегль, при котором НИ одна строка не переносится (≤ 780 с обводкой) и блок влезает в рамку."""
    for px in range(64, 31, -1):
        if max(line_w(ln, px, max(2, round(px * 0.085))) for ln in TL[k]) <= 780 and \
                len(TL[k]) * round(px * 1.2) <= (Y1 - Y0) - 40:
            return px
    raise SystemExit(f"текст {k}: строки не влезают даже в 32 px")


@functools.lru_cache(maxsize=None)
def layouts(k: int) -> tuple:
    """(кегль, центр блока по y, wrap): 2 кегля × 3 высоты; строки — ручные, не переносятся."""
    out = []
    p0 = px_max(k)
    for px in (p0, p0 - 3):
        h = len(TL[k]) * round(px * 1.2)
        lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
        for f in (0.25, 0.5, 0.75):
            out.append((px, int(lo + (hi - lo) * f) if hi > lo else int((Y0 + Y1) / 2), 0))
    return tuple(sorted(set(out)))


def layer(k: int, px: int, cy: int, wrap: int, style: str) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"L{k}_{px}_{cy}_{style}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, adv = R._load_font(px), round(px * 1.2)
    sw = max(2, round(px * 0.085)) if style == "stroke" else 0
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = TL[k]
    y = int(cy - len(lines) * adv / 2)
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, sw)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, sw)
        y += adv
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    if style == "shadow":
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
    """Кто в кадре (и в чём): метки gw/gwB смешивают двух девушек — делим по серии IMG (контактный лист 10.12):
    IMG 5663–5670 — тёмные волосы, чёрный топ; 57xx — fr2, серый свитшот; 8101–8103 — пучок, розовое худи;
    8077–8099 и 8104–8108 — пучок, серая майка. Хуки Gains — по автору."""
    import re
    s = c[2:] if c.startswith("v_") else c
    if " hook (" in s:
        who, num = s.split(" hook (")
        num = int(num.split(")")[0])
        return {"cody_willis": {3: "cody_grey", 6: "cody_grey", 7: "cody_grey", 9: "cody_grey", 10: "cody_grey",
                                153: "cody_black", 158: "cody_black", 168: "cody_black"},
                "ilianniaangel": {10: "ilia_blue", 14: "ilia_blue", 17: "ilia_blue", 18: "ilia_blue", 24: "ilia_blue",
                                  25: "ilia_blue", 56: "ilia_car", 57: "ilia_car", 61: "ilia_car"}}.get(who, {}).get(
            num, who if who in ("Edvard K", "Taryn Hall") else "")       # без пары по наряду — не берём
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
    return {p: sorted(cs) for p, cs in out.items() if len(cs) >= 3}


def gender(p: str) -> str:
    return META[people()[p][0]]["g"]


def rand_box(rng: random.Random, z: float) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.08, 0.08) * W
    cy = H / 2 + rng.uniform(-0.06, 0.06) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def variant(rng: random.Random, plat: str, n: int, k: int, use: dict, style: str = "shadow") -> dict:
    ps = [p for p in people() if k not in FEMALE or gender(p) == "f"]
    wts = [len(people()[p]) for p in ps]
    p = rng.choices(ps, weights=wts)[0]
    pool = sorted(people()[p], key=lambda c: use.get(c, 0) + rng.random() * 2)
    cs = pool[:3] if len(pool) >= 3 else (pool * 3)[:3]
    rng.shuffle(cs)
    for c in cs:
        use[c] = use.get(c, 0) + 1
    za = rng.uniform(1.0, 1.12)
    zb = min(ZMAX, za + rng.uniform(0.12, 0.2))                 # наезд на склейке через раз
    if rng.random() < 0.5:
        za, zb = zb, za
    segs = []
    for i, (c, nf) in enumerate(zip(cs, SEG)):
        segs.append(dict(clip=c, f0=rng.randint(0, max(0, META[c]["n"] - nf - 2)), nf=nf,
                         **rand_box(rng, za if i % 2 == 0 else zb)))
    px, cy, wrap = rng.choice(layouts(k))
    tracks = YT_TRACKS if plat == "YT" else [SOUND]
    tr = rng.choice(tracks)
    v = dict(plat=plat, n=n, k=k, who=p, segs=segs, mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.09, -0.03), 3),
             px=px, cy=cy, wrap=wrap, style=style, track=tr, ss=round(rng.uniform(0.5, max(0.6, tlen(tr) - DUR - 1.0)), 2))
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


def plan(style: str = "shadow", seed: int = 2167) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    return [variant(rng, plat, n, j % 9 + 1, use, style) for j, (plat, n) in enumerate(order_rows())]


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
    png, tx, ty = layer(v["k"], v["px"], v["cy"], v["wrap"], v["style"])
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        ins += G.gpu_input(SRC / s["clip"], crop=crop, resize=(W, H) if crop else None)
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},format=yuv420p[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    fc.append(f"[{n + 1}:a]{afx()},{loud(v['track'], v['ss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(png), "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"2167_gains_{plat.lower()}_{n + 1:03d}_1.mp4"


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))
    use: dict = {}
    plats = ["TT", "YT", "IG", "TT", "YT", "TT", "YT", "TT", "IG"]
    rows = []
    want = {1: "ilia_blue", 2: "Edvard K", 3: "bun_hoodie", 4: "Taryn Hall", 5: "cody_grey", 6: "fr2", 7: "dark", 8: "bun_tank", 9: "ilia_car"}
    for k, plat in zip(range(1, 10), plats):
        st = "stroke" if k in (2, 6) else "shadow"
        for _ in range(500):                                   # в тестах — все люди, и мужчины на нейтральных текстах
            v = variant(rng, plat, k, k, use, st)
            if k not in want or v["who"] == want[k]:
                break
        rows.append(v)
    for v in rows:
        layer(v["k"], v["px"], v["cy"], v["wrap"], v["style"])

    def one(v):
        dest = out / f"2167_t{v['k']}_{v['plat'].lower()}_{v['style']}_{v['who'].replace(' ', '')}.mp4"
        render(v, dest)
        return dest
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        for d in ex.map(one, rows):
            print(d.name, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool, style: str) -> int:
    from core.farm_node import Claims, Progress
    rows = plan(style)
    cl = Claims(WORK / "claims")
    prog = Progress("build_2167_gains_walls.py")
    for k in T:                                              # все слои заранее — заодно проверка безопасной зоны
        for L in layouts(k):
            layer(k, *L, style)
    made = [0]
    t0 = time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], {}, style)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2167 Gains текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--style", default="shadow", choices=STYLES)
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.style)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
