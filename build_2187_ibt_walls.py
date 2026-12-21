#!/usr/bin/env python3
"""POST-2187 Kolibri · Idle Bank Tycoon — UGC-текстволлы (14.12): 9 историй ТЗ дословно, 7 с; 2500 TT + 2500 YT,
сейчас 250 + 250 (после тестов), остальное — в очередь; папки по 200 (_200_p1 + _50_p2, добор — новые _p3…).

Формула (как 2185 Gains, своя вариация под IBT):
  * вся история одним экраном, один кегль на все 9 (самый крупный, при котором влезает каждая), переносы по смыслу:
    | — граница фразы, || — конец предложения (с новой строки), ^ — запасной перенос, если фраза не влезает;
  * текст белый с тонкой чёрной обводкой и мягкой тенью (b-roll светлый: белый стол, экран телефона);
  * фон — 2 куска по сюжету «коллега играет в банк»:
      A  лицо креатора от Влада 3 с → b-roll «телефон с Idle Bank Tycoon на рабочем столе» 4 с
      B  b-roll 3,5 с → лицо 3,5 с
      C  два разных b-roll по 3,5 с (POV со стороны соседа по столу)
    b-roll — human b-rolls из ТЗ (Alexandra, downloads/2143/px R01–R19), лица — пул Влада (downloads/1781/pool, src=vlad);
  * текст — верхняя часть рамки; в b-roll берём окна, где телефон в нижней части кадра (игру видно под текстом);
  * зум ≤ 1,35, зеркало только у лиц (у игры — нет: буквы интерфейса), музыка без Content ID, −14 LUFS в два прохода.
Уникализация не включена.

  python build_2187_ibt_walls.py --sheet            → лист всех 9 текстов (кегль, переносы)
  python build_2187_ibt_walls.py --test             → 9 тестов output/_work/2187/test
  python build_2187_ibt_walls.py --batch --upto 250 --jobs 8 [--reverse] [--start 250]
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

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2187"
W, H, FPS, DUR = 1080, 1920, 30, 7.0
NF = int(round(DUR * FPS))                                     # 210
POOL = ROOT / "downloads" / "1781" / "pool"
META = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))
BROLL = ROOT / "downloads" / "2143" / "px"
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
Y0, Y1 = 214, 1530
MAXW = 790
ZMAX = 1.35
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(NOCID / f) for f in ("house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3",
                                   "funk_527077.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "warm_acoustic_232912.mp3")]
CHUNKS = [(0, 200), (200, 250)] + [(250 + 200 * j, 450 + 200 * j) for j in range(11)] + [(2450, 2500)]   # _p1 … _p14

# ---- тексты ТЗ дословно ----
T = {
    1: "my coworker just said “i can’t leave with this many people waiting.” i’m standing there with my coat on because we said tacos at 12. there’s nobody at reception. there’s nobody in the hallway. i ask who’s waiting and they go “hang on, the line’s getting worse.” then they turn their phone around. it’s their bank in Idle Bank Tycoon. anyway i’m eating tacos alone because someone opened a bank on their lunch break and forgot to hire enough cashiers 😭",
    2: "my coworker declined our 2pm meeting because they were “at the bank.” our manager asked where they were, so i said they’d stepped out. then i hear “how is the line STILL that long” from the desk directly behind me. i turn around and they’re running a branch in Idle Bank Tycoon. then they look me dead in the eye and go “can you tell her it’s taking longer than i thought?”",
    3: "my coworker’s mom just put “our baby runs a bank now!!” in the family group chat. i asked when they got promoted and they went “oh, i didn’t.” then they showed me what they’d sent her. “first day running my own branch” over a screenshot from Idle Bank Tycoon. in tiny letters at the top it said LEVEL 4. their aunt’s already asking if they can help her refinance 😭",
    4: "our boss just followed us, so if you see this, yes, my coworker is using their lunch break for professional development. they’ve been looking at staffing, wait times and whether they can afford a second location. if you’re wondering why none of this came up in our team meeting, it’s because the bank is in Idle Bank Tycoon. they just asked if i’d eat their sandwich before it goes soggy. apparently they’re in the middle of a growth phase.",
    5: "my boss just followed me so hi 😊 when i said i was working on my customer service skills at lunch, i meant it. i opened another counter, got the line moving and even hired somebody. then my manager asked if i was ready to get back to work and i almost said “give me five, i just got the other branch under control.” anyway here’s the branch i almost told her about. it’s in Idle Bank Tycoon.",
    6: "my boss just followed me and commented “love the initiative” on the video where i said i’d been training someone all week. so now i have a decision to make. do i tell her the employee in question is a tiny cashier in Idle Bank Tycoon or do i wait and see how far “he’s really come out of his shell” gets me in my performance review",
    7: "my coworker just asked if i could cover for them while they grab coffee. i said sure and reached for their headset. they handed me their PHONE. Idle Bank Tycoon was open. “just open another counter if the line gets bad.” i’m thinking this is a two-minute favor. tell me why they just came back with an iced latte and i’m asking where the money for a second cashier is supposed to come from. i’ve been at this bank for four minutes and i already have notes.",
    8: "my coworker leaned over in the middle of our meeting and whispered “look how busy we are.” i looked at the six people on zoom. two cameras were off and andrew was eating a banana. then my coworker tilted their phone toward me. they meant the line at their bank in Idle Bank Tycoon. the meeting ended twelve minutes ago. i’m still sitting here because they said “wait, i want you to see what happens when i open another counter.”",
    9: "my coworker just held up their phone and went “would you wait in a line this long?” i said “depends what it’s for.” they said “the bank” and i went “oh god no, i’d leave.” anyway they got really quiet and started tapping the screen. i lean over and realize i’ve just given customer feedback to a bank in Idle Bank Tycoon. they’re opening another counter right now. why did i just ask if they want me to come back and test it again 😭",
}

PH = {
    1: "my coworker just said | “i can’t leave ^ with this many people waiting.” || i’m standing there ^ with my coat on | because we said ^ tacos at 12. || there’s nobody ^ at reception. || there’s nobody ^ in the hallway. || i ask who’s waiting | and they go | “hang on, | the line’s getting worse.” || then they turn ^ their phone around. || it’s their bank ^ in Idle Bank Tycoon. || anyway | i’m eating tacos alone | because someone opened a bank | on their lunch break | and forgot to hire ^ enough cashiers 😭",
    2: "my coworker declined ^ our 2pm meeting | because they were ^ “at the bank.” || our manager asked ^ where they were, | so i said ^ they’d stepped out. || then i hear | “how is the line ^ STILL that long” | from the desk ^ directly behind me. || i turn around | and they’re running a branch | in Idle Bank Tycoon. || then they look me ^ dead in the eye | and go | “can you tell her | it’s taking longer ^ than i thought?”",
    3: "my coworker’s mom just put | “our baby runs a bank now!!” | in the family group chat. || i asked ^ when they got promoted | and they went ^ “oh, i didn’t.” || then they showed me | what they’d sent her. || “first day running ^ my own branch” | over a screenshot ^ from Idle Bank Tycoon. || in tiny letters ^ at the top | it said LEVEL 4. || their aunt’s already asking | if they can help her refinance 😭",
    4: "our boss just followed us, | so if you see this, | yes, | my coworker is using ^ their lunch break | for professional development. || they’ve been looking at staffing, | wait times | and whether they can afford ^ a second location. || if you’re wondering | why none of this came up | in our team meeting, | it’s because the bank | is in Idle Bank Tycoon. || they just asked | if i’d eat their sandwich | before it goes soggy. || apparently | they’re in the middle ^ of a growth phase.",
    5: "my boss just followed me | so hi 😊 || when i said | i was working on ^ my customer service skills ^ at lunch, | i meant it. || i opened another counter, | got the line moving | and even hired somebody. || then my manager asked | if i was ready ^ to get back to work | and i almost said | “give me five, | i just got ^ the other branch ^ under control.” || anyway | here’s the branch | i almost told her about. || it’s in Idle Bank Tycoon.",
    6: "my boss just followed me | and commented ^ “love the initiative” | on the video | where i said | i’d been training someone ^ all week. || so now | i have a decision to make. || do i tell her | the employee in question | is a tiny cashier ^ in Idle Bank Tycoon | or do i wait and see | how far | “he’s really come out ^ of his shell” | gets me ^ in my performance review",
    7: "my coworker just asked | if i could cover for them | while they grab coffee. || i said sure | and reached for ^ their headset. || they handed me ^ their PHONE. || Idle Bank Tycoon was open. || “just open ^ another counter | if the line gets bad.” || i’m thinking | this is a two-minute favor. || tell me why | they just came back ^ with an iced latte | and i’m asking | where the money ^ for a second cashier | is supposed to come from. || i’ve been at this bank ^ for four minutes | and i already have notes.",
    8: "my coworker leaned over | in the middle ^ of our meeting | and whispered | “look how busy we are.” || i looked at ^ the six people on zoom. || two cameras were off | and andrew ^ was eating a banana. || then my coworker | tilted their phone ^ toward me. || they meant the line | at their bank ^ in Idle Bank Tycoon. || the meeting ended ^ twelve minutes ago. || i’m still sitting here | because they said | “wait, | i want you to see | what happens | when i open ^ another counter.”",
    9: "my coworker just held up ^ their phone | and went | “would you wait ^ in a line this long?” || i said ^ “depends what it’s for.” || they said ^ “the bank” | and i went | “oh god no, | i’d leave.” || anyway | they got really quiet | and started tapping ^ the screen. || i lean over | and realize | i’ve just given ^ customer feedback | to a bank ^ in Idle Bank Tycoon. || they’re opening ^ another counter ^ right now. || why did i just ask | if they want me ^ to come back | and test it again 😭",
}


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k

# ---- b-roll (human b-rolls ТЗ): клип, окно (с), центр телефона x, y, полувысота телефона (доли кадра) — из 2143 ----
GAME = [("R09", 0.0, 17.5, .22, .72, .14), ("R11", 0.0, 13.5, .52, .80, .13), ("R12", 0.0, 15.5, .55, .66, .10),
        ("R13", 0.0, 4.6, .58, .62, .10), ("R15", 0.0, 4.6, .58, .72, .11), ("R17", 0.0, 4.6, .45, .80, .14),
        ("R16", 5.0, 7.6, .52, .70, .17), ("R18", 0.0, 15.8, .45, .72, .14)]
STROKE = 3


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, STROKE)


def adv(px: int) -> int:
    return round(px * 1.2)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[str, ...] | None:
    lines = []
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
    return tuple(lines)


def text_h(k: int, px: int) -> int:
    return len(pack(k, px)) * adv(px)


@functools.lru_cache(maxsize=None)
def px_all(ylim: int = Y1) -> int:
    """Один кегль на все 9: самый крупный, при котором каждая влезает в Y0…ylim."""
    for px in range(72, 33, -1):
        if all(pack(k, px) and text_h(k, px) <= ylim - Y0 - 20 for k in T):
            return px
    raise SystemExit("не влезает даже в 34 px")


PX = None                                                       # задаётся в main (после --sheet / замера)


def layer(k: int, dy: int) -> tuple[Path, int, int]:
    """Слой текста: блок от верха рамки (Y0 + dy)."""
    LAY.mkdir(parents=True, exist_ok=True)
    px = PX
    lines = pack(k, px)
    hid = hashlib.md5("\n".join(lines).encode()).hexdigest()[:8]
    png = LAY / f"L{k}_{px}_{dy}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, a = R._load_font(px), adv(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = Y0 + dy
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


# ---------------- люди (пул Влада) ----------------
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
    return c[2:].split("_")[0] + f"_{n}"


@functools.lru_cache(maxsize=None)
def faces() -> list[str]:
    return sorted(c for c, m in META.items() if m["src"] == "vlad" and (POOL / c).exists() and m["n"] >= 110)


@functools.lru_cache(maxsize=None)
def nframes(p: str) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", p], capture_output=True, text=True)
    return int(r.stdout.strip().strip(","))


def box(rng: random.Random, z: float, cx: float, bottom: bool) -> dict:
    w, h = int(W / z) // 2 * 2, -int(-(H / z) // 2) * 2
    h = min(h, H)
    x0 = int(min(max(cx * W - w / 2, 0), W - w)) // 2 * 2
    y0 = (H - h) if bottom else int(min(max(H / 2 - h / 2 + rng.uniform(-0.05, 0.05) * H, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(H / h, 4))


def seg_face(rng: random.Random, nf: int, use: dict) -> dict:
    cs = sorted(faces(), key=lambda c: use.get(c, 0) + rng.random() * 2)
    c = cs[0]
    use[c] = use.get(c, 0) + 1
    n = META[c]["n"]
    return dict(kind="face", path=str(POOL / c), f0=rng.randint(0, max(0, n - nf - 1)), nf=nf, who=person(c),
                **box(rng, rng.uniform(1.0, 1.15), 0.5 + rng.uniform(-0.05, 0.05), False))


def seg_broll(rng: random.Random, nf: int, use: dict, avoid: str = "") -> dict:
    gs = sorted([g for g in GAME if g[0] != avoid and
                 min(g[2], tlen(str(BROLL / f"{g[0]}.mp4")) - 0.15) - g[1] >= nf / FPS + 0.1],   # окно не короче куска
                key=lambda g: use.get(g[0], 0) + rng.random() * 2)
    clip, a, b, px_, py, ph = gs[0]
    b = min(b, tlen(str(BROLL / f"{clip}.mp4")) - 0.15)          # окно — не дальше конца файла
    use[clip] = use.get(clip, 0) + 1
    t0 = rng.uniform(a, max(a, b - nf / FPS - 0.05))
    return dict(kind="broll", path=str(BROLL / f"{clip}.mp4"), clip=clip, f0=int(t0 * FPS), nf=nf,
                **box(rng, rng.uniform(1.0, 1.12), px_, True))


def variant(rng: random.Random, plat: str, n: int, k: int, scheme: str, use: dict) -> dict:
    if scheme == "A":
        segs = [seg_face(rng, 90, use), seg_broll(rng, 120, use)]
    elif scheme == "B":
        segs = [seg_broll(rng, 105, use), seg_face(rng, 105, use)]
    else:
        s1 = seg_broll(rng, 105, use)
        segs = [s1, seg_broll(rng, 105, use, avoid=s1["clip"])]
    assert all(s["z"] <= ZMAX + 1e-6 for s in segs), [s["z"] for s in segs]
    tr = rng.choice(TRACKS)
    return dict(plat=plat, n=n, k=k, scheme=scheme, segs=segs, mirror=rng.random() < 0.5,
                bri=round(rng.uniform(-0.12, -0.06), 3), dy=rng.choice([0, 16, 32]), track=tr,
                ss=round(rng.uniform(0.5, max(0.6, tlen(tr) - DUR - 1.0)), 2))


def plan_rows(start: int, upto: int) -> list[dict]:
    """Строка i площадки: история по кругу, схема A/B/C по кругу (сдвиг), всё детерминировано от (площадка, i)."""
    rows = []
    for i in range(start, upto):
        for plat in ("TT", "YT"):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = (i + (4 if plat == "YT" else 0)) % 9 + 1
            scheme = "ABC"[(i // 9 + (1 if plat == "YT" else 0)) % 3]
            rows.append(variant(rng, plat, i, k, scheme, {}))
    return rows


# ---------------- сборка ----------------
@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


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
    png, tx, ty = layer(v["k"], v["dy"])
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        ins += G.gpu_input(Path(s["path"]), crop=crop, resize=(W, H) if crop else None)
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},eq=brightness={v['bri']:.3f},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    fc.append(f"[{n + 1}:a]{afx()},{loud(v['track'], v['ss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    got = nframes(str(tmp))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(plat: str, i: int) -> Path:
    k = next(j for j, (a, b) in enumerate(CHUNKS) if a <= i < b)
    a, b = CHUNKS[k]
    return ROOT / "output" / f"{ID}_idlebank_{plat}_{b - a}_p{k + 1}" / f"{ID}_idlebank_{plat.lower()}_{i + 1:04d}_1.mp4"


def text_sheet() -> Path:
    tiles = []
    for k in T:
        png, x, y = layer(k, 0)
        bg = Image.new("RGB", (W, H), (200, 200, 196))
        im = Image.open(png)
        bg.paste(im, (x, y), im)
        tiles.append(bg.resize((W // 3, H // 3)))
    sheet = Image.new("RGB", (9 * W // 3, H // 3), (20, 20, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * W // 3, 0))
    out = WORK / "text_sheet.jpg"
    sheet.save(out, quality=88)
    return out


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    use: dict = {}
    rows = []
    for k in range(1, 10):
        rng = random.Random(f"{ID}-test-{k}")
        rows.append(variant(rng, "TT" if k % 2 else "YT", k - 1, k, "ABC"[(k - 1) % 3], use))
    for v in rows:
        layer(v["k"], v["dy"])

    def one(v):
        dest = out / f"{ID}_t{v['k']}_{v['scheme']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, [(Path(s["path"]).stem, s["z"]) for s in v["segs"]], flush=True)
    (out / "plans.json").write_text(json.dumps([v for _, v in res], ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(start: int, upto: int, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows(start, upto)
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_ibt_walls.py")
    for k in T:
        for dy in (0, 16, 32):
            layer(k, dy)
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
                v = variant(rng, v["plat"], v["n"], v["k"], v["scheme"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} IBT текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    global PX
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--upto", type=int, default=250)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    PX = px_all(YLIM)
    if a.sheet:
        print("кегль", PX, "px; строк", {k: len(pack(k, PX)) for k in T}, "низ блока", {k: Y0 + text_h(k, PX) for k in T})
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.start, a.upto, a.jobs, a.reverse)
    return 0


YLIM = 1300                                                     # низ текста: ниже — телефон с игрой в b-roll

if __name__ == "__main__":
    raise SystemExit(main())
