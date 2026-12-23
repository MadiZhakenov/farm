#!/usr/bin/env python3
"""POST-2564 «тест англ текстволлы» (23.12): 20 английских историй со Skip-Bo из ТЗ дословно → 20 TT + 20 IG.

Шаблон — build_2185_gains_walls.py (длинные истории на UGC, 4 куска одного человека в одной одежде, наезд через раз):
  * фон — ТОЛЬКО UGC Влада (gw/gwB/fr, src=vlad в downloads/1781/pool), люди сгруппированы по серии IMG;
  * текст — белый TikTok Sans + чёрная обводка + мягкая тень, без плашек; хук (жирное начало в ТЗ) — Bold и отступ после;
  * переносы по смыслу: | — граница фразы, || — конец предложения, ^ — запасной перенос; слова — ровно как в ТЗ (assert);
  * кегль один на все ролики режима; режим 1 — вся история одним экраном, режим 2 — два экрана, смена на склейке;
    TT и IG одной истории — разные режим, человек, клипы, кроп, музыка;
  * длина — по числу слов (≈ 6,3 слова/с), 10,5–13,5 с; звук — спокойные треки без Content ID, −14 LUFS в два прохода.
Проверка каждого ролика: G.bad_frames + покадровая сверка с эталоном, собранным тем же графом на процессоре (без cuvid).

  python build_2564_skipbo.py --test          → output/_work/2564/test (4 ролика)
  python build_2564_skipbo.py --batch         → output/2564_skipbo_TT_20 + output/2564_skipbo_IG_20
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS = 1080, 1920, 30
NSEG = 4
SRC = ROOT / "downloads" / "1781" / "pool"
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8"))
WORK = ROOT / "output" / "_work" / "2564"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
MAXW = 780
ZMAX = 1.35
BOLD = ROOT / "fonts" / "TikTokSans-Bold.ttf"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(NOCID / f) for f in ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3",
                                   "warm_acoustic_232912.mp3", "house_538759.mp3", "house_614889.mp3", "house_618587.mp3")]
PLATS = ("TT", "IG")
FOLDER = {"TT": "2564_skipbo_TT_20", "IG": "2564_skipbo_IG_20"}

T = dict(enumerate(json.loads((ROOT / "downloads" / "2564" / "texts.json").read_text(encoding="utf-8")), 1))

PH = {   # | — граница фразы, || — конец предложения, ^ — запасной перенос (только если фраза не влезает)
    1: 'the hotel said | it was a five-minute walk ^ from the station. || they left out ^ the 96 stairs. || halfway up, | my sister sat on her suitcase | and opened Skip-Bo. || i thought ^ she was taking a break. || she said, | “i’m waiting for you ^ to admit | i was right ^ about taking a cab.” || a woman walked past ^ with groceries | and showed us the sidewalk | around the other side. || five minutes. | zero stairs. || anyway, | look up ^ the actual front door | before you book.',
    2: 'my aunt made a rule ^ at family dinner. || win at Skip-Bo | and you get to ask ^ one question | everybody has to answer. || my dad won | and asked ^ who really wrote | the first love letter | he got from my mom. || my aunt raised her hand. || mom goes, | “i wrote the second one.” || dad said, | “oh, i knew. | you spelled my name wrong.” || they’ve been married 34 years. || my aunt is currently asking | if she gets credit ^ for the marriage.',
    3: 'my boyfriend texted | “we need to talk tonight” | at 9 a.m. || by lunch i knew | which friend i’d stay with | and who was keeping ^ the air fryer. || when i got home, | he pulled up Skip-Bo ^ and said, | “i want a rematch. | you keep winning | when i’m half asleep.” || this man let me | mentally move out | over a card game. || next time ^ he can lead with | “this is about the cards.”',
    4: 'my little sister heard | the way i talk to myself | and gave me ^ my own advice back. || i was teaching her Skip-Bo. || every time she messed up | i’d say, | “you’re figuring it out.” || ten minutes later | i made a bad move | and called myself an idiot. || she looked up and went, | “you’re figuring it out.” || then she went back ^ to her turn | like she hadn’t just | rearranged my brain.',
    5: 'my mom has ^ a whole other name | and i found out ^ at an estate sale. || i brought home ^ an old record | because the woman ^ on the cover | looked exactly like her. || later we were ^ playing Skip-Bo | and i showed her the sleeve. || she barely looked up. || “oh, that picture ^ was taken | at the bowling alley.” || turns out | she used to sing at weddings | under a stage name. || i asked ^ why she never told me. || she said, | “you never asked | if i had a record.”',
    6: 'my boyfriend took me ^ to christmas dinner | and my ex opened the door. || they’re stepbrothers. || i dated one | before their parents ^ got married, | so i’d only met his side. || we pulled off | “nice to meet you” | for almost an hour. || then, | halfway through ^ a game of Skip-Bo, | his mom set down ^ a casserole | in a dish | with MY NAME ^ taped to the bottom. || i’d left it ^ at my ex’s place | two years ago. || anyway, | i got my dish back.',
    7: 'i called it ^ a cheap weekend trip | until my friend showed me | her side ^ of the spreadsheet. || i’d counted the flight. || she’d counted | two unpaid shifts, | a dog sitter, | and a bus to the airport ^ at 4 a.m. || we spent that saturday | at her place instead. || takeout, | Skip-Bo, | and a walk to the diner | she’d been telling me about ^ for years. || i’d been trying | to get us ^ somewhere new. || she had ^ a whole weekend planned | three blocks from home.',
    8: 'my boyfriend’s family said | we had to stay up ^ until santa came. || the youngest person there ^ was 24. || they put out cookies | and started ^ playing Skip-Bo. || i figured ^ they were waiting | for the kids next door ^ or something. || at midnight, | his grandma won, | ate a cookie, | and pulled ^ a bag of presents | out from under her chair. || apparently | whoever wins ^ gets to be santa. || she’s won ^ six years in a row. || nobody’s had the nerve | to ask ^ if she practices.',
    9: 'my six-year-old ^ told his teacher | that we charge him rent. || he’d made himself ^ a blanket fort | under the dining table | while his dad and i ^ played Skip-Bo. || i jokingly told him | the rent was ^ two strawberries. || apparently | he took that to school | as his fun fact ^ about our house. || at pickup, | his teacher handed him | three strawberries ^ from snack time | and said, | “tell your mom | you’re paid ^ through friday.”',
    10: 'my mother-in-law ^ barely spoke to me | for three years. || then she found out | i could beat her son ^ at Skip-Bo. || halfway through the game, | she moved her chair ^ next to mine | and whispered, | “he always saves ^ his wild card too long.” || he lost. || she handed me ^ the good slice of cake | and asked ^ what i was doing sunday. || i said i was free. || she said, | “great. | he can stay home ^ this time.”',
    11: 'a client asked for | the best-friend discount. || we’ve never met. || she sent the message | halfway through ^ a round of Skip-Bo | with my actual best friend, | who read it and goes, | “do i get ^ this discount too?” || anyway, | here’s what ^ i write down now. || the price, | the deadline, | how many edits ^ are included, | and what happens | when the “tiny change” | becomes ^ a whole new project. || my best friend’s ^ current rate | is one pizza. || she negotiated that herself.',
    12: 'my mom said my aunt | cut off the whole family | twelve years ago. || then grandma asked me | how to send her ^ a Skip-Bo invite. || turns out | they’ve been ^ playing together | on sundays ^ for months. || i asked my aunt ^ what happened. || she told me | she’d been sending me ^ birthday cards | every year. || grandma pulled them out | of the drawer | where she keeps ^ the spare batteries. || all twelve. || my aunt’s coming over ^ this sunday. || i’m picking the cake.',
    13: 'my cousins spent two years | fixing up a lake house | because each thought | he’d inherit it. || one did the kitchen. | the other built a deck. || i went up there | for dinner | and a game of Skip-Bo, | and their uncle’s neighbor | let me in ^ with her own key. || she put down her phone | and said, | “oh, i own the place. | he’s rented it from me | since 2011.” || the cousins are ^ currently arguing | about who owes who ^ for the deck. || she’s delighted ^ with the kitchen.',
    14: 'i drive rideshare. || last night a woman got in | and gave me ^ my own address. || she said ^ she was going | to see her boyfriend | and that they were | “picking up ^ where they left off.” || my husband and my dad | were both home. || i spent the entire drive | trying to act normal. || we pull up | and my dad walks out | holding his phone. || she goes, | “ready to lose again?” || they play Skip-Bo together | every thursday. || my dad has apparently | had a girlfriend | for four months.',
    15: 'my sister brought ^ her boyfriend | to thanksgiving | and my mom ^ went completely quiet. || later we sat down | to play Skip-Bo, | and he did ^ this very specific laugh | when he won. || my mom asked | what his dad’s name was. || he said “gary.” || she put her phone down. || gary was the guy | she almost married | before my dad. || then grandma ^ reached for the pie | and said, | “i was wondering | when you’d figure out | why i introduced them.”',
    16: 'i stayed up ^ with my roommate | until 2 a.m. | after her breakup. || at 8, | her ex was in our kitchen | feeding something. || we’d ordered pizza | and played Skip-Bo | until she felt like ^ going to bed. || so you can imagine my face | when i walked in | and saw him ^ stirring a jar. || apparently | they’re figuring out | shared custody | of their sourdough starter. || she gets weekdays. | he gets weekends. || somehow the jar | is the only one ^ with a clear plan.',
    17: 'i accidentally became | the president ^ of a book club | and i’ve read one book ^ this year. || my neighbor said | there’d be bagels, | so i went. || everyone started ^ discussing a novel | and i quietly ^ played Skip-Bo | on my phone. || then someone asked | if i could make ^ the group chat. || five months later | i’m booking rooms | and sending reminders. || i finally admitted | i hadn’t finished ^ this month’s book. || three people ^ looked relieved. || one asked | if we could just make it | a bagel club.',
    18: 'my manager said | there was zero budget ^ for a raise. || my coworker asked him | to cover her inbox | for one afternoon. || she spent her lunch break | playing Skip-Bo with me | and watching his status | go from green | to red | to offline. || at 4:40 | he finally messaged, | “what do you do | when all three departments | need something at once?” || she said, | “that’s what i wanted | to talk about ^ in our meeting.” || he put it back ^ on the calendar himself.',
    19: 'i thought my cat ^ disappeared every afternoon | because he liked ^ going outside. || turns out | he had a second lunch. || my upstairs neighbor | invited me over ^ to play Skip-Bo | and said, | “hang on, | i have to feed ^ biscuit first.” || biscuit walked out ^ of her bedroom. || it was my cat. || apparently | he’s been answering ^ to biscuit | for six months. || we compared feeding times. || he’s getting lunch ^ at my place ^ at noon | and upstairs ^ at 12:20. || he’s the only one ^ in this building | with a schedule.',
    20: 'three weeks ^ before my wedding, | someone kept texting ^ my fiancé | “we need to rehearse.” || he said ^ he was busy every thursday, | so i spent those nights | at my sister’s | playing Skip-Bo | and trying to act | like i wasn’t curious. || at the reception, | a woman in the front row | gave him ^ a little thumbs-up. || she was his dance teacher. || he’d practiced ^ our first dance | for two months. || he forgot the whole thing | when i looked at him. || we danced anyway.',
}
HN = {1: 2, 2: 2, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1, 8: 2, 9: 1, 10: 2, 11: 2, 12: 2, 13: 1, 14: 2, 15: 1, 16: 2, 17: 1,
      18: 2, 19: 2, 20: 1}                                      # сколько первых предложений — хук (жирный в ТЗ)
HOOK = {   # хук из ТЗ (жирный) — сверка разметки
    1: "the hotel said it was a five-minute walk from the station. they left out the 96 stairs.",
    3: "my boyfriend texted “we need to talk tonight” at 9 a.m.",
    13: "my cousins spent two years fixing up a lake house because each thought he’d inherit it.",
    14: "i drive rideshare. last night a woman got in and gave me my own address.",
    20: "three weeks before my wedding, someone kept texting my fiancé “we need to rehearse.”",
}


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k
    assert " ".join(T[_k].split()).startswith(" ".join(" ".join(words(p) for s in sentences(_k)[:HN[_k]] for p in s).split())), _k
for _k, _h in HOOK.items():
    assert " ".join(words(p) for s in sentences(_k)[:HN[_k]] for p in s).split() == _h.split(), _k


def nwords(k: int) -> int:
    return len(T[k].split())


def dur_of(k: int) -> float:
    return min(13.5, max(10.5, round(nwords(k) / 6.3 * 2) / 2))


def nf_of(k: int) -> int:
    return int(round(dur_of(k) * FPS))


def segs_of(k: int) -> tuple[int, ...]:
    nf = nf_of(k)
    b = [round(nf * i / NSEG) for i in range(NSEG + 1)]
    return tuple(b[i + 1] - b[i] for i in range(NSEG))


# ---------------- текст ----------------
def stroke(px: int) -> int:
    return max(2, round(px * 0.06))


@functools.lru_cache(maxsize=None)
def font(px: int, bold: bool):
    return ImageFont.truetype(str(BOLD), px) if bold else R._load_font(px)


@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int, bold: bool = False) -> float:
    return A._line_width_mixed(line, font(px, bold), px, stroke(px))


def adv(px: int) -> int:
    return round(px * 1.2)


def gap(px: int) -> int:
    return round(adv(px) * 0.45)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int):
    """Строки по смыслу. → (строки, концы предложений, сколько строк хука) или None, если фраза не влезает."""
    lines, ends, nh = [], [], 0
    for si, s in enumerate(sentences(k)):
        bold = si < HN[k]
        units = []
        for ph in s:
            units += [words(ph)] if line_w(words(ph), px, bold) <= MAXW else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if line_w(u, px, bold) > MAXW:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and line_w(cand, px, bold) > MAXW:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
        ends.append(len(lines))
        if si == HN[k] - 1:
            nh = len(lines)
    return tuple(lines), tuple(ends), nh


def page_h(n_lines: int, has_gap: bool, px: int) -> int:
    return n_lines * adv(px) + (gap(px) if has_gap else 0)


@functools.lru_cache(maxsize=None)
def pages(k: int, px: int, mode: int):
    """→ кортеж страниц; страница = кортеж (строка, жирная?, отступ после?)."""
    p = pack(k, px)
    if p is None:
        return None
    lines, ends, nh = p
    marked = tuple((ln, i < nh, i == nh - 1) for i, ln in enumerate(lines))
    if mode == 1:
        out = (marked,)
    else:                                                       # режем на конце предложения ближе к середине, не внутри хука
        cands = [e for e in ends[:-1] if e >= nh]
        if not cands:
            return None
        cut = min(cands, key=lambda e: max(e, len(lines) - e))
        out = (marked[:cut], marked[cut:])
    for pg in out:
        if page_h(len(pg), any(g for _, _, g in pg), px) > (Y1 - Y0) - 40:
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
    h = max(page_h(len(pg), any(g for _, _, g in pg), px) for pg in pages(k, px, mode))
    lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
    if hi <= lo:
        return (int((Y0 + Y1) / 2),)
    return tuple(sorted({int(lo + (hi - lo) * f) for f in (0.35, 0.5, 0.65)}))


def layer(k: int, mode: int, page: int, cy: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_mode(mode)
    pg = pages(k, px, mode)[page]
    hid = hashlib.md5(repr(pg).encode()).hexdigest()[:8]
    png = LAY / f"L{k}_m{mode}p{page}_{px}_{cy}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    a, st = adv(px), stroke(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = int(cy - page_h(len(pg), any(g for _, _, g in pg), px) / 2)
    for ln, bold, g in pg:
        f = font(px, bold)
        lw = A._line_width_mixed(ln, f, px, st)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, f, px, st)
        y += a + (gap(px) if g else 0)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=6, opacity=0.5, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tmp.replace(png)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- люди и клипы (только Влад) ----------------
def person(c: str) -> str:
    n = int(re.search(r"IMG_(\d+)", c).group(1))
    if 5663 <= n <= 5670:
        return "dark"
    if 5700 <= n <= 5799:
        return "fr2"
    if 8101 <= n <= 8103:
        return "bun_hoodie"
    if 8077 <= n <= 8108:
        return "bun_tank"
    return ""


@functools.lru_cache(maxsize=None)
def people() -> dict:
    need = max(max(segs_of(k)) for k in T) + 4
    out: dict = {}
    for c, m in META.items():
        if m["src"] == "vlad" and c.startswith(("v_gw", "v_fr")) and (SRC / c).exists() and m["n"] >= need and person(c):
            out.setdefault(person(c), []).append(c)
    return {p: sorted(cs) for p, cs in out.items() if len(cs) >= NSEG}


def rand_box(rng: random.Random, z: float) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.08, 0.08) * W
    cy = H / 2 + rng.uniform(-0.06, 0.06) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def variant(rng: random.Random, plat: str, k: int, use: dict, mode: int, who: str, track: str) -> dict:
    pool = sorted(people()[who], key=lambda c: use.get(c, 0) + rng.random() * 2)
    cs = pool[:NSEG]
    rng.shuffle(cs)
    for c in cs:
        use[c] = use.get(c, 0) + 1
    za = rng.uniform(1.0, 1.12)
    zb = min(ZMAX, za + rng.uniform(0.12, 0.2))                 # наезд на склейке через раз
    if rng.random() < 0.5:
        za, zb = zb, za
    segs = [dict(clip=c, f0=rng.randint(0, max(0, META[c]["n"] - nf - 2)), nf=nf, **rand_box(rng, za if i % 2 == 0 else zb))
            for i, (c, nf) in enumerate(zip(cs, segs_of(k)))]
    v = dict(plat=plat, n=k - 1, k=k, who=who, mode=mode, segs=segs, mirror=rng.random() < 0.5,
             bri=round(rng.uniform(-0.09, -0.03), 3), cy=rng.choice(cys(k, mode)), track=track,
             ss=round(rng.uniform(0.5, max(0.6, tlen(track) - dur_of(k) - 1.0)), 2))
    assert all(s["z"] <= ZMAX + 1e-6 for s in segs)
    return v


def plan(seed: int = 2564) -> list[dict]:
    """Каждая история: TT и IG — разные режим (через один), человек, клипы и трек."""
    rng = random.Random(seed)
    use: dict = {}
    ppl = sorted(people())
    rows = []
    for k in T:
        who_tt = ppl[(k - 1) % len(ppl)]
        who_ig = ppl[(k + 1) % len(ppl)]
        tt_tr, ig_tr = rng.sample(TRACKS, 2)
        m_tt = 1 if k % 2 else 2
        rows.append(variant(rng, "TT", k, use, m_tt, who_tt, tt_tr))
        rows.append(variant(rng, "IG", k, use, 3 - m_tt, who_ig, ig_tr))
    return rows


# ---------------- сборка ----------------
@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def afx(dur: float) -> str:
    return f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.4:.3f}:d=0.4"


@functools.lru_cache(maxsize=None)
def loud(mus: str, ss: float, dur: float) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                        f"{afx(dur)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def graph(v: dict, gpu: bool) -> tuple[list, list]:
    """Входы и фильтры видео. gpu=True — распаковка cuvid с кропом в распаковщике; False — эталон на процессоре."""
    k, mode = v["k"], v["mode"]
    n_pg = len(pages(k, px_mode(mode), mode))
    lays = [layer(k, mode, i, v["cy"]) for i in range(n_pg)]
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        if gpu:
            ins += G.gpu_input(SRC / s["clip"], crop=crop, resize=(W, H) if crop else None)
            pre = ""
        else:
            ins += ["-i", str(SRC / s["clip"])]
            pre = f"crop={s['w']}:{s['h']}:{s['x0']}:{s['y0']},scale={W}:{H}," if crop else ""
        fc.append(f"[{i}:v]{pre}fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    nf = nf_of(k)
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={nf},setpts=PTS-STARTPTS[bg]")
    t_pg = sum(segs_of(k)[:NSEG // 2]) / FPS                    # режим 2: смена экрана на средней склейке
    cur = "bg"
    for j, (png, tx, ty) in enumerate(lays):
        ins += ["-i", str(png)]
        en = "" if n_pg == 1 else (f":enable='lt(t,{t_pg - 0.01:.3f})'" if j == 0 else f":enable='gte(t,{t_pg - 0.01:.3f})'")
        out = "v" if j == n_pg - 1 else f"o{j}"
        fc.append(f"[{cur}][{n + j}:v]overlay={tx}:{ty}{en}[{out}]")
        cur = out
    return ins, fc


SW, SH = 270, 480


def gray_frames(args: list) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", *args, "-f", "rawvideo", "-pix_fmt", "gray", "-fps_mode", "passthrough", "-"],
                       capture_output=True, check=True, timeout=300)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, SH, SW).astype(np.float32)


def frame_check(v: dict, path: Path) -> list[str]:
    """Каждый кадр готового = кадр эталона (тот же граф на процессоре) с тем же номером; сдвиг ±3 кадра — ошибка."""
    ins, fc = graph(v, gpu=False)
    nf = nf_of(v["k"])
    ref = gray_frames([*ins, "-filter_complex", ";".join(fc) + f";[v]scale={SW}:{SH}[g]", "-map", "[g]", "-frames:v", str(nf)])
    got = gray_frames(["-i", str(path), "-vf", f"scale={SW}:{SH}", "-map", "0:v"])
    errs = []
    if len(got) != nf or len(ref) != nf:
        return [f"кадров {len(got)} / эталон {len(ref)} / план {nf}"]
    for i in range(nf):
        d = {j: float(np.abs(got[i] - ref[j]).mean()) for j in range(max(0, i - 3), min(nf, i + 4))}
        if d[i] > 7.0 or d[i] > min(d.values()) + 0.2:
            errs.append(f"кадр {i}: {d[i]:.1f} (мин {min(d, key=d.get)}: {min(d.values()):.1f})")
    return errs


def probe_ok(path: Path, dur: float) -> list[str]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    j = json.loads(r.stdout)
    vs = [s for s in j["streams"] if s["codec_type"] == "video"]
    au = [s for s in j["streams"] if s["codec_type"] == "audio"]
    errs = []
    if not vs or (vs[0]["width"], vs[0]["height"], vs[0]["r_frame_rate"]) != (W, H, "30/1"):
        errs.append(f"видео {vs[:1]}")
    if not au or au[0]["sample_rate"] not in ("44100", "48000"):
        errs.append("звук")
    if abs(float(j["format"]["duration"]) - dur) > 0.15:
        errs.append(f"длительность {j['format']['duration']}")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if not m or not -17 <= float(m[-1]) <= -12:
        errs.append(f"громкость {m[-1] if m else '?'}")
    return errs


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    k = v["k"]
    dur = dur_of(k)
    ins, fc = graph(v, gpu=True)
    n_in = len(v["segs"]) + len(pages(k, px_mode(v["mode"]), v["mode"]))
    fc.append(f"[{n_in}:a]{afx(dur)},{loud(v['track'], v['ss'], dur)},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                        "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", "-r", str(FPS),
                        *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    errs = [f"плохие кадры {b[:5]}" for b in [G.bad_frames(tmp)] if b] + frame_check(v, tmp)[:5] + probe_ok(tmp, dur)
    if errs:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("; ".join(errs))
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"2564_skipbo_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def text_sheet() -> Path:
    tiles = []
    for mode in (1, 2):
        for k in T:
            for i in range(len(pages(k, px_mode(mode), mode))):
                png, x, y = layer(k, mode, i, cys(k, mode)[len(cys(k, mode)) // 2])
                bg = Image.new("RGB", (W, H), (110, 100, 92))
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


def run(rows: list[dict], dest_of, jobs: int) -> int:
    for v in rows:
        for i in range(len(pages(v["k"], px_mode(v["mode"]), v["mode"]))):
            layer(v["k"], v["mode"], i, v["cy"])
    t0 = time.time()
    fails = []

    def one(v):
        dest = dest_of(v)
        if dest.exists():
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for att in range(4):
            try:
                render(v, dest)
                print("ok", dest.name, flush=True)
                return
            except Exception as e:  # noqa: BLE001
                print("ошибка", dest.name, str(e)[-300:], flush=True)
                v = variant(rng, v["plat"], v["k"], {}, v["mode"], v["who"], v["track"])
        fails.append(dest.name)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows))
    print(f"готово за {time.time() - t0:.0f} с, сбоев {len(fails)} {fails}", flush=True)
    return 1 if fails else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--one", action="store_true", help="правка 23.12: ролики «2 экрана» → вся история одним экраном")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    print("кегль: 1 экран", px_mode(1), "px · 2 экрана", px_mode(2), "px; люди", {p: len(c) for p, c in people().items()}, flush=True)
    print("длины", {k: dur_of(k) for k in T}, flush=True)
    if a.sheet:
        print(text_sheet())
        return 0
    rows = plan()
    if a.test:
        pick = [rows[0], rows[3], rows[12], rows[29]]           # TT k1 (1 экр), IG k2 (1 экр), TT k7, IG k15 (2 экр)
        out = WORK / "test"
        return run(pick, lambda v: out / f"2564_skipbo_{v['plat'].lower()}_k{v['k']:02d}_{v['mode']}ekr.mp4", a.jobs)
    if a.one:   # юзер 23.12: «без разделения текста, а фулл на экране» — те же девушка, клипы, трек; текст одним экраном
        rng = random.Random(25641)
        fix = [dict(v, mode=1, cy=rng.choice(cys(v["k"], 1))) for v in rows if v["mode"] == 2]
        out = WORK / "one"
        return run(fix, lambda v: out / out_path(v).name, a.jobs)
    if a.batch:
        return run(rows, out_path, a.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
