#!/usr/bin/env python3
"""POST-2589 Kolibri · Idle Bank Tycoon — текстволлы (23.12): 7 историй ТЗ дословно, 6 с = 3 с лицо + 3 с игра; 600 TT + 20 IG.

ТЗ (Google Doc «инст 20»): «текстволлы — наши лица от Влада + контент с игрой от колибри (банк), 6 с».
Юзер 23.12 (голос): 3 с лицо, 3 с контент Колибри; разные форматы, «в углу лицо» (правый нижний) — но не уродливо;
музыка без Content ID, спокойная/вдохновляющая. Тестов не ждём («я ничего проверять не буду») — строгий отбор самому.

Рецепт — build_2187_ibt_walls.py (тот же клиент, те же b-roll с игрой и пул лиц Влада), новое:
  * 7 историй, вся история одним экраном, один кегль на все 7, переносы по смыслу (| фраза, || предложение, ^ запасной);
  * схемы (по кругу):
      A  лицо 3 с → b-roll с игрой 3 с
      B  лицо 3 с → b-roll с игрой 3 с + этот же человек БЕЗ ФОНА крупно в правом нижнем углу (реакция продолжается)
      C  b-roll 3 с + человек без фона в правом нижнем углу → лицо на весь экран 3 с
    вырез (юзер 24.12: «не кружок, а без бг, фул вырезанный, в правом нижнем углу крупно, как на скиниве») — маски RVM
    (output/_work/2589/matte_2589.py), низ — за краем кадра, лицо под текстом и левее колонки кнопок (правый край ≤ 930);
    для B/C b-roll сдвинут/отзеркален так, чтобы телефон ушёл влево от человека;
  * музыка — noCID (пианино / акустика / кинематографичная), −14 LUFS в два прохода.
Уникализация не включена.

  python build_2589_ibt_walls.py --sheet     → лист 7 текстов
  python build_2589_ibt_walls.py --test      → 9 тестов output/_work/2589/test
  python build_2589_ibt_walls.py --batch --jobs 8 [--reverse]      (ПК + ноутбук: заявки output/_work/2589/claims)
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

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2187_ibt_walls as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID = "2589"
W, H, FPS, DUR = 1080, 1920, 30, 6.0
NF = int(round(DUR * FPS))                                     # 180
HALF = NF // 2                                                  # 90 = 3 с
WORK = ROOT / "output" / "_work" / ID
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
FRESH = ROOT / "downloads" / "2589" / "music_fresh"            # юзер 24.12: «песни не оч, подбери свежие и нормальные»
TRACKS = [str(FRESH / f) for f in (                             # Pixabay 2026 г., популярные, без Content ID (проверено по ld+json)
    "hiphop_magic_628139.mp3", "partypop_624646.mp3", "indiepop_644527.mp3", "feelgood_vocal_634251.mp3",
    "funky_647887.mp3", "dreampop_vocal_613622.mp3", "lofi_strut_578499.mp3", "dancepop_611603.mp3",
    "hiphop_summer_567440.mp3", "indierock_592192.mp3")]
PARTS = [("TT", 600), ("IG", 20)]
PART = 1                                                        # 2 = добор 24.12 (Карина: «+ ещё 600/20», текст по центру):
#                                                                 свои сиды, папки …_p2, номера с 0601 / 0021, свои заявки
YLIM = 1130                                                     # низ текста: ниже — человек без фона и телефон с игрой
PIP_D = 250                                                     # (старый круг — больше не используется)
PIP_X, PIP_Y = 930 - PIP_D, 1535 - PIP_D
MATTE = WORK / "matte"                                          # маски RVM + лица (matte_2589.py)
CUT_FX = 768                                                    # центр лица выреза по x (правый край лица ≤ 940)
CUT_FWMAX = 345                                                 # ширина лица выреза, px — «крупно» (≈ треть кадра)
CUT_KC = 1.45                                                   # нижний край кадра = грудь: центр лица + 1,45 ширины лица
YC = 960                                                        # Карина 24.12: «текст прям на середину, не сверху» — центр блока
CENTER = True                                                   #   = центр кадра (± 14 px); вырез и b-roll — как в сданной версии

T = {
    1: "so i asked my coworker if she wanted tacos and she goes, “i can’t go right now, there’s a line out the door.” i actually got up and looked down the hallway. nobody. she goes, “can you just bring me two?” when i got back, she was still at her desk. she turned her phone around and there really was a line. at her bank in Idle Bank Tycoon. anyway i put her tacos down and told her the total was at the front of the line.",
    2: "my coworker put “at the bank” on his calendar. our manager asked if he’d be back for the 2 p.m., so i said, “i think he left a few minutes ago.” ten seconds later i hear a bag of chips open behind me. he’d been at his desk the entire time. i pointed at his calendar and he pointed at his phone. Idle Bank Tycoon. the worst part is he still asked if i could tell our manager the line was moving slowly.",
    3: "my coworker texted his mom “i’m running my own branch now.” she called him at lunch and i could hear his aunt in the background asking if he got his own office. he said, “actually, yeah.” i waited for him to hang up because now i wanted to know what bank hired him. he showed me his branch in Idle Bank Tycoon. his mom texted again five minutes later asking for the address so she could send flowers.",
    4: "our boss just followed me, so let me tell you about the leadership training my coworker did at lunch today 😊 she heated up a burrito, took one bite, and went “hold on, i think i can open a second branch.” twenty minutes later she had two banks in Idle Bank Tycoon and a cold burrito. then our boss walked by and asked how lunch was. she said, “busy. i’m expanding.”",
    5: "my boss followed me yesterday and replied to my lunch story with “what are you playing?” i panicked and said i was practicing my customer service skills. he hit me with “love the initiative.” so if he sees this, yes, that was my bank in Idle Bank Tycoon. and yes, five minutes after i sent that message i put a manager in charge because the customers were stressing me out. does that count as delegation?",
    6: "my coworker asked if i could cover for her while she got coffee. i moved my laptop closer to the front desk so i could answer the phone. she went “no, this one” and put her phone in my hand. her bank in Idle Bank Tycoon was open. i was still trying to figure out who was waiting for what when she came back, looked over my shoulder, and said, “oh good, you’ve got it. i’m gonna get a bagel too.”",
    7: "halfway through a meeting about why nobody reads the weekly update, my coworker leaned over and whispered “we’re getting slammed.” i opened our work chat. zero messages. then she tilted her phone toward me under the table. a whole line of tiny people at her bank in Idle Bank Tycoon. i’d just started asking her why she only had one person working when our manager went, “you two got something to add?” she said, “yeah, i think we’re understaffed.”",
}
PH = {
    1: "so i asked my coworker | if she wanted tacos | and she goes, | “i can’t go ^ right now, | there’s a line ^ out the door.” || i actually got up | and looked down ^ the hallway. || nobody. || she goes, | “can you just ^ bring me two?” || when i got back, | she was still ^ at her desk. || she turned her phone around | and there really ^ was a line. || at her bank ^ in Idle Bank Tycoon. || anyway | i put her tacos down | and told her the total | was at the front ^ of the line.",
    2: "my coworker put | “at the bank” | on his calendar. || our manager asked | if he’d be back ^ for the 2 p.m., | so i said, | “i think he left | a few minutes ago.” || ten seconds later | i hear a bag of chips ^ open behind me. || he’d been at his desk | the entire time. || i pointed at ^ his calendar | and he pointed at ^ his phone. || Idle Bank Tycoon. || the worst part | is he still asked | if i could tell ^ our manager | the line was ^ moving slowly.",
    3: "my coworker ^ texted his mom | “i’m running ^ my own branch now.” || she called him ^ at lunch | and i could hear his aunt | in the background | asking if he got ^ his own office. || he said, | “actually, yeah.” || i waited for him ^ to hang up | because now i wanted to know | what bank hired him. || he showed me his branch | in Idle Bank Tycoon. || his mom texted again | five minutes later | asking for the address | so she could ^ send flowers.",
    4: "our boss just followed me, | so let me tell you | about the leadership training | my coworker did | at lunch today 😊 || she heated up a burrito, | took one bite, | and went | “hold on, | i think i can open ^ a second branch.” || twenty minutes later | she had two banks ^ in Idle Bank Tycoon | and a cold burrito. || then our boss walked by | and asked ^ how lunch was. || she said, | “busy. | i’m expanding.”",
    5: "my boss followed me yesterday | and replied ^ to my lunch story | with “what are you playing?” || i panicked and said | i was practicing my ^ customer service skills. || he hit me with | “love the initiative.” || so if he sees this, | yes, | that was my bank ^ in Idle Bank Tycoon. || and yes, | five minutes after | i sent that message | i put a manager ^ in charge | because the customers | were stressing me out. || does that count ^ as delegation?",
    6: "my coworker asked | if i could cover for her | while she got coffee. || i moved my laptop | closer to the front desk | so i could answer ^ the phone. || she went | “no, this one” | and put her phone ^ in my hand. || her bank ^ in Idle Bank Tycoon ^ was open. || i was still trying ^ to figure out | who was waiting ^ for what | when she came back, | looked over my shoulder, | and said, | “oh good, | you’ve got it. | i’m gonna get ^ a bagel too.”",
    7: "halfway through a meeting | about why nobody reads | the weekly update, | my coworker leaned over | and whispered | “we’re getting slammed.” || i opened our work chat. || zero messages. || then she tilted her phone | toward me ^ under the table. || a whole line ^ of tiny people | at her bank ^ in Idle Bank Tycoon. || i’d just started ^ asking her | why she only had ^ one person working | when our manager went, | “you two got ^ something to add?” || she said, | “yeah, | i think we’re understaffed.”",
}

# подменяем тексты и папки в базовом сборщике (его функции читают свои глобальные имена при вызове)
B.T, B.PH, B.ID, B.WORK, B.LAY = T, PH, ID, WORK, WORK / "layers"
B.pack.cache_clear()
B.px_all.cache_clear()
for _k in T:                                                    # слова и знаки — ровно как в ТЗ
    assert " ".join(B.words(p) for s in B.sentences(_k) for p in s).split() == T[_k].split(), _k
PIP_OK = {"R09", "R11", "R12", "R13", "R15"}                    # b-roll под вырез: телефон небольшой и после зеркала/сдвига — слева
#                                                                 (R16/R17/R18 — телефон крупный по центру, голова закрывает экран)


# ---------------- круг с лицом ----------------
@functools.lru_cache(maxsize=None)
def pip_assets() -> tuple[Path, Path]:
    """Маска круга (серая, PIP_D×PIP_D) и обводка + мягкая тень (RGBA, с полями)."""
    WORK.mkdir(parents=True, exist_ok=True)
    s = 4
    mask = Image.new("L", (PIP_D * s, PIP_D * s), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, PIP_D * s - 1, PIP_D * s - 1), fill=255)
    mask = mask.resize((PIP_D, PIP_D), Image.LANCZOS)
    mp = WORK / "pip_mask.png"
    mask.save(mp)
    pad = 24
    ring = Image.new("RGBA", ((PIP_D + 2 * pad) * s,) * 2, (0, 0, 0, 0))
    d = ImageDraw.Draw(ring)
    d.ellipse((pad * s - 2 * s, pad * s - 2 * s, (pad + PIP_D) * s + 2 * s, (pad + PIP_D) * s + 2 * s), outline=(255, 255, 255, 255),
              width=5 * s)
    ring = ring.resize(((PIP_D + 2 * pad),) * 2, Image.LANCZOS)
    sh = Image.new("RGBA", ring.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((pad - 2, pad + 4, pad + PIP_D + 2, pad + PIP_D + 8), fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(9))
    out = Image.alpha_composite(sh, ring)
    rp = WORK / "pip_ring.png"
    out.save(rp)
    return mp, rp


def layer_center(k: int, dy: int) -> tuple[Path, int, int]:
    """Слой текста, блок по центру кадра: середина видимых букв = YC + (dy − 14)."""
    import hashlib
    B.LAY.mkdir(parents=True, exist_ok=True)
    px = B.PX
    lines = B.pack(k, px)
    hid = hashlib.md5("\n".join(lines).encode()).hexdigest()[:8]
    png = B.LAY / f"C{k}_{px}_{dy}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, a = B.R._load_font(px), B.adv(px)
    yc = YC + dy - 14

    def draw(y0: int) -> Image.Image:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        y = y0
        for ln in lines:
            lw = B.A._line_width_mixed(ln, font, px, B.STROKE)
            B.A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, B.STROKE)
            y += a
        return img
    y0 = yc - B.text_h(k, px) // 2
    img = draw(y0)
    bb = img.getbbox()
    shift = round(yc - (bb[1] + bb[3]) / 2)
    if abs(shift) > 1:
        img = draw(y0 + shift)
    if bad := B.check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = B.add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tmp.replace(png)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- план ----------------
def seg_face(rng: random.Random, use: dict) -> dict:
    """Лицо на весь экран 3 с (клипы пула — по 120 кадров)."""
    cs = sorted(B.faces(), key=lambda c: use.get(c, 0) + rng.random() * 2)
    c = cs[0]
    use[c] = use.get(c, 0) + 1
    n = B.META[c]["n"]
    return dict(kind="face", path=str(B.POOL / c), f0=rng.randint(0, max(0, n - HALF - 2)), nf=HALF, who=B.person(c),
                **face_box(rng))


def face_box(rng: random.Random) -> dict:
    """Кроп лица — от верха кадра (голова креатора вверху; центр по высоте срезал лоб и глаза)."""
    z = rng.uniform(1.0, 1.12)
    w, h = int(W / z) // 2 * 2, -int(-(H / z) // 2) * 2
    h = min(h, H)
    x0 = int(min(max((0.5 + rng.uniform(-0.04, 0.04)) * W - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(rng.uniform(0, 0.025) * H, H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(H / h, 4))


@functools.lru_cache(maxsize=None)
def face_db() -> dict:
    """Лицо клипа (центр x, y, ширина — доли кадра) из matte/<клип>.json; только клипы с готовой маской."""
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in MATTE.glob("v_*.json")
            if (MATTE / f"{f.stem}_a.mp4").exists()}


def even(v: float) -> int:
    return int(round(v / 2)) * 2


def seg_pip(rng: random.Random, face: dict, k: int, dy: int, mirror: bool) -> dict:
    """Человек без фона: тот же человек (та же съёмка), другой клип — реакция продолжается в правом нижнем углу.
    Масштаб — по ширине лица (крупно), лицо — сразу под текстом, низ выреза — за краем кадра."""
    fdb = face_db()
    who2 = (face["who"], Path(face["path"]).name.split("_IMG")[0])
    ok = [c for c in B.faces() if fdb.get(Path(c).stem) and (MATTE / f"{Path(c).stem}_a.mp4").exists()]
    same = [c for c in ok if (B.person(c), c.split("_IMG")[0]) == who2 and str(B.POOL / c) != face["path"]] or \
           [c for c in ok if B.person(c) == face["who"]] or ok
    c = rng.choice(same)
    n = B.META[c]["n"]
    fx, fy, fw = fdb[Path(c).stem]
    if mirror:
        fx = 1 - fx
    top = B.Y0 + dy + B.text_h(k, B.PX) + 26                     # верх головы — ниже текста
    # низ кадра режет по груди (диван/подушки/колени исходника — за краем), лицо как можно крупнее, макушка — под текстом
    fwo = min(CUT_FWMAX, (H - top) / (CUT_KC + 0.95)) * rng.uniform(0.95, 1.0)
    cs = min(1.15, max(0.36, fwo / (fw * W)))
    cw, ch = even(W * cs), even(H * cs)
    fwo = fw * cw
    ty = H - CUT_KC * fwo
    tx = CUT_FX + rng.uniform(-12, 8)
    x, y = even(tx - fx * cw), even(ty - fy * ch)
    if y + ch < H:                                                # низ выреза — всегда за краем кадра
        y = H - ch
    return dict(path=str(B.POOL / c), matte=str(MATTE / f"{Path(c).stem}_a.mp4"), f0=rng.randint(0, max(0, n - HALF - 2)),
                cw=cw, ch=ch, x=x, y=y, fw=round(fwo))


def seg_broll(rng: random.Random, use: dict, pip: bool) -> dict:
    old = B.GAME
    if pip:
        B.GAME = [g for g in old if g[0] in PIP_OK]
    try:
        s = B.seg_broll(rng, HALF, use)
    finally:
        B.GAME = old
    if pip:                                   # телефон — влево от человека (центр 0,28–0,34 кадра): зеркало + сдвиг кропа
        g = next(g for g in B.GAME if g[0] == s["clip"])
        tr = [x for x in phone_x()[s["clip"]][s["f0"]:s["f0"] + HALF] if x is not None]
        pxm = sorted(tr)[len(tr) // 2] if tr else g[3]          # где экран игры в этом куске (по розовому цвету игры)
        z = rng.uniform(1.10, 1.18)
        w, h = int(W / z) // 2 * 2, min(H, -int(-(H / z) // 2) * 2)
        bm = pxm > 0.5
        tgt = rng.uniform(0.28, 0.34) * W
        x0 = pxm * W - ((W - tgt) if bm else tgt) / (H / h)
        x0 = int(min(max(x0, 0), W - w)) // 2 * 2
        s.update(x0=x0, y0=0, w=w, h=h, z=round(H / h, 4), bmir=bm, phone=round(pxm, 3))   # кроп сверху: телефон ниже, под текстом
    return s


@functools.lru_cache(maxsize=None)
def phone_x() -> dict:
    """Центр экрана игры по x (доля кадра) в каждом кадре b-roll — output/_work/2589/phone_x.json."""
    return json.loads((WORK / "phone_x.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def good_starts(tr: str) -> tuple:
    """Старты музыки: окна 6 с с громкостью не ниже 60-го процентиля трека (припев/основная часть, не тихое вступление)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", tr, "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    sec = np.sqrt((x[:len(x) // 8000 * 8000].reshape(-1, 8000) ** 2).mean(1))
    n = len(sec) - int(DUR) - 1
    win = np.array([sec[i:i + int(DUR)].mean() for i in range(max(1, n))])
    thr = np.percentile(win, 60)
    st = tuple(float(i) + 0.5 for i in range(len(win)) if win[i] >= thr and i >= 1)
    return st or (0.5,)


def variant(rng: random.Random, plat: str, n: int, k: int, scheme: str, use: dict, track: str | None = None) -> dict:
    face = seg_face(rng, use)
    mirror, dy = rng.random() < 0.5, rng.choice([0, 14, 28])
    pip = seg_pip(rng, face, k, dy, mirror) if scheme in "BC" else None
    br = seg_broll(rng, use, scheme in "BC")
    assert face["z"] <= B.ZMAX + 1e-6 and br["z"] <= B.ZMAX + 1e-6
    tr = track or TRACKS[n % len(TRACKS)]
    return dict(plat=plat, n=n, k=k, scheme=scheme, face=face, pip=pip, broll=br, mirror=mirror, center=CENTER,
                bri=round(rng.uniform(-0.12, -0.06), 3), dy=dy, track=tr,
                ss=round(rng.choice(good_starts(tr)) + rng.uniform(-0.3, 0.3), 2))


def cut_fade(v: dict) -> Path:
    """Мягкий край выреза там, где край исходника внутри нашего кадра (руки/волосы упираются в край исходника) —
    без ровной вертикальной линии."""
    q = v["pip"]
    cw, ch, x = q["cw"], q["ch"], q["x"]
    sides = ("l" if x > 0 else "") + ("r" if x + cw < W else "")
    dst = WORK / "layers" / f"cutfade2_{cw}x{ch}_{sides or 'n'}.png"
    if not dst.exists():
        import numpy as np
        dst.parent.mkdir(parents=True, exist_ok=True)
        u = np.clip(np.arange(cw) / (0.14 * cw), 0, 1)
        u = u * u * (3 - 2 * u)
        row = np.ones(cw, np.float32)
        if "l" in sides:
            row *= u
        if "r" in sides:
            row *= u[::-1]
        tmp = dst.with_suffix(f".{random.randrange(10 ** 9)}.png")
        Image.fromarray(np.tile((row * 255).astype(np.uint8), (ch, 1)), "L").save(tmp)
        tmp.replace(dst)
    return dst


def plan_rows() -> list[dict]:
    rows = []
    for plat, cnt in PARTS:
        for i in range(cnt):
            rng = random.Random(f"{ID}-{plat}-{i}" if PART == 1 else f"{ID}-p{PART}-{plat}-{i}")
            k = (i + (3 if plat == "IG" else 0) + (PART - 1) * 2) % 7 + 1
            scheme = "ABC"[(i // 7 + (1 if plat == "IG" else 0)) % 3]
            rows.append(variant(rng, plat, i, k, scheme, {}))
    return rows


def out_path(plat: str, i: int) -> Path:
    cnt = dict(PARTS)[plat]
    suf = f"_p{PART}" if PART > 1 else ""
    return ROOT / "output" / f"{ID}_idlebank_{plat}_{cnt}{suf}" / f"{ID}_idlebank_{plat.lower()}_{i + 1 + (PART - 1) * cnt:04d}.mp4"


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = (layer_center if v.get("center") else B.layer)(v["k"], v["dy"])
    f, b = v["face"], v["broll"]
    ins, fc = [], []
    fcrop = (f["x0"], f["y0"], f["w"], f["h"]) if f["z"] > 1.001 else None
    ins += G.gpu_input(Path(f["path"]), crop=fcrop, resize=(W, H) if fcrop else None)            # 0: лицо
    bcrop = (b["x0"], b["y0"], b["w"], b["h"]) if b["z"] > 1.001 else None
    ins += G.gpu_input(Path(b["path"]), crop=bcrop, resize=(W, H) if bcrop else None)            # 1: b-roll
    mir = ",hflip" if v["mirror"] else ""
    bmir = ",hflip" if b.get("bmir", v["mirror"]) else ""
    sch = v["scheme"]
    fc.append(f"[0:v]fps={FPS},trim=start_frame={f['f0']}:end_frame={f['f0'] + HALF},setpts=PTS-STARTPTS{mir},"
              f"eq=brightness={v['bri']:.3f},format=yuv420p,setsar=1[ff]")
    fc.append(f"[1:v]fps={FPS},trim=start_frame={b['f0']}:end_frame={b['f0'] + HALF},setpts=PTS-STARTPTS{bmir},"
              f"eq=brightness={v['bri']:.3f},format=yuv420p,setsar=1[br]")
    fc.append("[br][ff]concat=n=2:v=1:a=0[bg0]" if sch == "C" else "[ff][br]concat=n=2:v=1:a=0[bg0]")
    n_in = 2
    if sch in "BC":                                               # человек без фона в правом нижнем углу
        q = v["pip"]
        ins += G.gpu_input(Path(q["path"]), resize=(q["cw"], q["ch"]))                                         # 2
        ins += G.gpu_input(Path(q["matte"]), resize=(q["cw"], q["ch"]))                                        # 3
        ins += ["-i", str(cut_fade(v))]                                                                        # 4
        n0 = HALF if sch == "B" else 0
        tl = f"trim=start_frame={q['f0']}:end_frame={q['f0'] + HALF},setpts=PTS-STARTPTS"
        st = f"settb=1/{FPS},setpts=N+{n0}"
        fc.append(f"[2:v]fps={FPS},{tl}{mir},eq=brightness={v['bri']:.3f},setsar=1,{st},format=yuva420p[cf]")
        fc.append(f"[3:v]fps={FPS},{tl}{mir},setsar=1,{st},format=gray[ca0]")
        fc.append(f"[4:v]format=gray,loop=loop={HALF}:size=1:start=0,trim=end_frame={HALF},{st}[gr]")
        fc.append("[ca0][gr]blend=all_mode=multiply[ca];[cf][ca]alphamerge[cut]")
        fc.append(f"[bg0][cut]overlay={q['x']}:{q['y']}:eof_action=pass:format=auto,format=yuv420p[bg]")
        n_in = 5
    else:
        fc.append("[bg0]null[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n_in}:v]overlay={tx}:{ty},trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
    B.DUR = DUR
    fc.append(f"[{n_in + 1}:a]{B.afx()},{B.loud(v['track'], v['ss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    got = B.nframes(str(tmp))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def text_sheet() -> Path:
    tiles = []
    for k in T:
        png, x, y = B.layer(k, 0)
        bg = Image.new("RGB", (W, H), (200, 200, 196))
        im = Image.open(png)
        bg.paste(im, (x, y), im)
        tiles.append(bg.resize((W // 3, H // 3)))
    sheet = Image.new("RGB", (len(T) * W // 3, H // 3), (20, 20, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * W // 3, 0))
    out = WORK / "text_sheet.jpg"
    sheet.save(out, quality=88)
    return out


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    old = list(out.glob("*.mp4"))
    if old:
        arch = out / "_old" / time.strftime("%m%d_%H%M")
        arch.mkdir(parents=True, exist_ok=True)
        for f in old + list(out.glob("plans.json")):
            f.replace(arch / f.name)
    use: dict = {}
    rows = []
    for j in range(7):
        rng = random.Random(f"{ID}-testc-{j}")
        rows.append(variant(rng, "TT", j, j + 1, "ABC"[j % 3], use))

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1}_{v['scheme']}_k{v['k']}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, Path(v["face"]["path"]).stem, v["pip"] and Path(v["pip"]["path"]).stem, v["broll"]["clip"], flush=True)
    (out / "plans.json").write_text(json.dumps([v for _, v in res], ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows()
    cl = Claims(WORK / ("claims" if PART == 1 else f"claims_p{PART}"))
    prog = Progress(f"build_{ID}_ibt_walls.py" + (f" p{PART}" if PART > 1 else ""))
    for k in T:
        for dy in (0, 14, 28):
            (layer_center if CENTER else B.layer)(k, dy)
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
                print("ошибка", key, str(e)[-200:], flush=True)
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
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--part", type=int, default=1)
    a = ap.parse_args()
    global PART
    PART = a.part
    WORK.mkdir(parents=True, exist_ok=True)
    B.PX = B.px_all(YLIM)
    if a.sheet:
        print("кегль", B.PX, "px; строк", {k: len(B.pack(k, B.PX)) for k in T},
              "низ блока", {k: B.Y0 + B.text_h(k, B.PX) for k in T})
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
