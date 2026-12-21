#!/usr/bin/env python3
"""POST-2418 Матрёшка РП — текстволлы (17.12): 500 TT + 500 YT + 20 IG, промокод ZANESLO; сначала тесты.

Тексты — 6 историй ТЗ дословно (Google Doc «текстволлы матрешка»), перенос строк по смыслу (фраза на строку; «^» —
запасной перенос длинной фразы, «//» — граница двух экранов). Один кегль во всех роликах. Белый текст, тонкая чёрная
обводка + мягкая тень (как 2352 Vibe City текстволлы ZANESLO — тот же клиент и промокод).

Режимы текста:  1 — вся история одним экраном;  2 — два экрана, смена на 6-й секунде (на склейке), кегль крупнее.
Раскладки (как 2352, 12 с):
  A  лицо сверху / игра снизу (50/50), текст по центру на шве
  B  лицо 3 с → игра (квадрат поверх размытого фона того же кадра)
  C  игра + лицо в окошке сверху (как стример), текст ниже окна
  D  игра 5 с → лицо (развязка «а я весь вечер просидел дома»)
Игра — моменты Матрёшки из matreshka_rp.SCENES, подобранные к истории (погоня/ДПС, лесопилка, парковка, бой кланов),
заготовки downloads/2418/seg (output/_work/2418/prep_seg.py). Склейка игры — на 6-й секунде (вместе со сменой текста).
Лица — парни: купленный креатор (парень с котом, 2352/px) и наши купленные 2143 F2/F3/F7.
  python build_2418_matr_walls.py --sheet | --test | --batch [--plat TT|YT|IG] [--start N] [--upto N] --jobs 8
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

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID, CODE = "2418", "ZANESLO"
W, H, FPS, DUR = 1080, 1920, 30, 12.0
NF = int(round(DUR * FPS))
CUT = 180                                                    # 6 с: смена экрана текста и склейка игры
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
SEG = ROOT / "downloads" / ID / "seg"                        # моменты игры 2340×1080, 30 к/с
Y0, Y1, MAXW, STROKE, ZMAX = 214, 1530, 790, 3, 1.35
MUSIC = [str(ROOT / "downloads" / "matryoshka" / "music_funny" / f)
         for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3", "bouncy_578469.mp3",
                   "comedy_625697.mp3", "humor_634990.mp3")]
SIZES = {"TT": 500, "YT": 500, "IG": 20}

# ---- тексты ТЗ (дословно), строка = фраза; «^» — запасной перенос; «//» — граница двух экранов ----
ORIG = {
    1: "Вечером мы с пацанами скинулись на одну тачку, потому что по отдельности на неё просто не хватало денег. Выехали на трассу погонять, и тут нас остановил ДПС, так что пришлось удирать. Вчера мы потеряли три машины и не выиграли ни одной гонки, а сегодня снова собрались и выехали уже на новой. В этот раз пацаны скинулись не только деньгами: один подкинул промик ZANESLO, и по нему взяли тачку и ещё 50 000 сверху. Откладываю телефон и понимаю: весь вечер я никуда не выезжал, вся эта погоня была в Матрёшке.",
    2: "В шесть утра вышел на первую смену на лесопилке и сразу порвал штаны об бревно. Получил 625 рублей за смену и побежал за шаурмой, а друг говорит: «Теперь на тачку копить». Я ему отвечаю: «Сначала шаурма, потом мечты». После смены друг всё-таки уговорил меня покататься на его старой шахе, и на выезде из двора нас остановил ДПС. «Документы», говорит, а у меня права, купленные у левых пацанов. Нас отпустили, мы доехали до дома, а копить на тачку так и не пришлось: кореш узнал о проблеме и закинул промик ZANESLO, и по нему я забрал тачку и 50 000. Смотрю в окно, а там уже темно: оказывается, и смена, и ДПС были в Матрёшке, а я весь вечер просидел дома.",
    3: "После работы сел на лавку у подъезда и ем шаурму. Рядом друг уже десять минут пытается припарковать жигули между двумя гаражами и собрал вокруг себя толпу. Он орёт «ну почти влез», а я ржу так, что шаурма выпадает из рук. Такого цирка я в жизни не видел, и уходить уже не хочется. Поднимаю глаза, а никакой лавки и друга рядом нет: весь этот цирк был в Матрёшке. После такого цирка свою тачку я взял без лишних заморочек, вспомнил, что у меня был сохранен промик ZANESLO в Матрёшку РП, по нему и BMW M5, и кэш забрал.",
    4: "Друзья написали, что собрали клан и через пять минут бой за район, так что я сразу поехал к своим. Там мы скинулись на шаху: денег было впритык, зато тачка теперь общая. Гоняем по дворам, ДПС уже висит на хвосте, кто-то орёт «газ!», и мы влетаем в сугроб. Выбрались, всё равно ушли от погони, а шаху на новую тачку клан поменял быстро. Один из друзей стрельнул у кореша промик ZANESLO, и мы забрали по нему тачку и 50 000 на всех. Сижу довольный, а за окном снег, и мамка из кухни кричит: «Иди кушать!» Оказывается, вся эта погоня была в Матрёшке, а я весь вечер просидел дома.",
    5: "Друг написал: «Давай сюда, мы собрали клан, через пять минут бой за район». Приезжаю, а они у дома делят одну шаху на всех и спорят, кто сядет за руль. Еле выехали, на районе уже ждёт чужой клан, и начался бой. Один из наших залез на крышу гаража и кричит «я прикрываю!», хотя его оттуда даже не видно. К концу боя на районе остались только наши, поэтому район наш, хотя по счёту мы почти проиграли. Зато после боя спорить, кто сядет за руль, больше не пришлось. Кто-то из наших увидел на стене дома текст: ZANESLO. Ввел его в Матрешке и залутал тачку и 50 000 сверху, теперь одна шаха на всех больше не нужна.",
    6: "Выхожу во двор, всё в снегу, а пацаны уже кидаются снежками у дома. Они как раз набирают людей в свой клан и говорят: «Залетай, у нас бой за район через пять минут». Выехали на общих тачках, на территории уже ждёт чужой клан, и начался бой. Кто-то орёт: «Держим территорию, не разбегаемся!», и мы досидели до конца и забрали район себе. Победу отметили новой тачкой: пацаны ввели промик ZANESLO, получили её и 50 000, так что на следующий бой выехали уже на ней. Сижу довольный, а за окном тоже снег, и мамка из кухни кричит: «Иди кушать!» Оказывается, весь этот снег и бой за район были в Матрёшке, а я весь вечер просидел дома.",
}
TEXTS = {
    1: """Вечером мы с пацанами ^ скинулись на одну тачку,
потому что по отдельности ^ на неё просто не хватало денег.
Выехали на трассу погонять,
и тут нас остановил ДПС,
так что пришлось удирать.
Вчера мы потеряли три машины
и не выиграли ни одной гонки,
а сегодня снова собрались
и выехали уже на новой.
//
В этот раз пацаны скинулись ^ не только деньгами:
один подкинул промик ZANESLO,
и по нему взяли тачку ^ и ещё 50 000 сверху.
Откладываю телефон и понимаю:
весь вечер я никуда не выезжал,
вся эта погоня была в Матрёшке.""",
    2: """В шесть утра вышел на первую смену ^ на лесопилке
и сразу порвал штаны об бревно.
Получил 625 рублей за смену
и побежал за шаурмой,
а друг говорит: ^ «Теперь на тачку копить».
Я ему отвечаю: ^ «Сначала шаурма, потом мечты».
После смены друг всё-таки уговорил меня
покататься на его старой шахе,
и на выезде из двора ^ нас остановил ДПС.
«Документы», говорит,
а у меня права, ^ купленные у левых пацанов.
//
Нас отпустили, ^ мы доехали до дома,
а копить на тачку ^ так и не пришлось:
кореш узнал о проблеме
и закинул промик ZANESLO,
и по нему я забрал тачку и 50 000.
Смотрю в окно, ^ а там уже темно:
оказывается, и смена, и ДПС ^ были в Матрёшке,
а я весь вечер просидел дома.""",
    3: """После работы сел на лавку у подъезда ^ и ем шаурму.
Рядом друг уже десять минут
пытается припарковать жигули ^ между двумя гаражами
и собрал вокруг себя толпу.
Он орёт «ну почти влез»,
а я ржу так, ^ что шаурма выпадает из рук.
Такого цирка я в жизни не видел,
и уходить уже не хочется.
//
Поднимаю глаза,
а никакой лавки и друга рядом нет:
весь этот цирк был в Матрёшке.
После такого цирка ^ свою тачку я взял ^ без лишних заморочек,
вспомнил, что у меня был сохранен ^ промик ZANESLO ^ в Матрёшку РП,
по нему и BMW M5, и кэш забрал.""",
    4: """Друзья написали, ^ что собрали клан
и через пять минут бой за район,
так что я сразу поехал к своим.
Там мы скинулись на шаху:
денег было впритык,
зато тачка теперь общая.
Гоняем по дворам,
ДПС уже висит на хвосте,
кто-то орёт «газ!»,
и мы влетаем в сугроб.
//
Выбрались, ^ всё равно ушли от погони,
а шаху на новую тачку ^ клан поменял быстро.
Один из друзей стрельнул у кореша ^ промик ZANESLO,
и мы забрали по нему тачку ^ и 50 000 на всех.
Сижу довольный, ^ а за окном снег,
и мамка из кухни кричит: ^ «Иди кушать!»
Оказывается, вся эта погоня ^ была в Матрёшке,
а я весь вечер просидел дома.""",
    5: """Друг написал: ^ «Давай сюда, мы собрали клан,
через пять минут бой за район».
Приезжаю, а они у дома ^ делят одну шаху на всех
и спорят, кто сядет за руль.
Еле выехали,
на районе уже ждёт чужой клан,
и начался бой.
Один из наших ^ залез на крышу гаража
и кричит «я прикрываю!»,
хотя его оттуда даже не видно.
//
К концу боя на районе ^ остались только наши,
поэтому район наш,
хотя по счёту мы почти проиграли.
Зато после боя спорить, ^ кто сядет за руль, ^ больше не пришлось.
Кто-то из наших ^ увидел на стене дома ^ текст: ZANESLO.
Ввел его в Матрешке
и залутал тачку и 50 000 сверху,
теперь одна шаха на всех ^ больше не нужна.""",
    6: """Выхожу во двор, всё в снегу,
а пацаны уже кидаются снежками ^ у дома.
Они как раз набирают людей ^ в свой клан
и говорят: «Залетай, ^ у нас бой за район ^ через пять минут».
Выехали на общих тачках,
на территории уже ждёт чужой клан,
и начался бой.
Кто-то орёт: ^ «Держим территорию, ^ не разбегаемся!»,
и мы досидели до конца ^ и забрали район себе.
//
Победу отметили новой тачкой:
пацаны ввели промик ZANESLO,
получили её и 50 000,
так что на следующий бой ^ выехали уже на ней.
Сижу довольный, ^ а за окном тоже снег,
и мамка из кухни кричит: ^ «Иди кушать!»
Оказывается, весь этот снег ^ и бой за район ^ были в Матрёшке,
а я весь вечер просидел дома.""",
}
TITLE = {1: "Первая тачка", 2: "Первая зарплата", 3: "Жигули между гаражами", 4: "А за окном снег",
         5: "Свой клан и первый бой за район", 6: "Зима и клан"}
# моменты игры под историю (ключи matreshka_rp.SCENES): (до смены экрана, после) — по смыслу каждой половины текста
GAME = {
    1: (("highway", "drift", "spin", "flip", "crash184", "police_run", "f6_drift"),
        ("highway", "traffic", "f3_nightdrift", "donut", "f3_jump")),
    2: (("a_lumber",), ("traffic", "highway", "donut", "parking2")),
    3: (("parking", "parking2", "carsteal"), ("donut", "pinkcar", "highway")),
    4: (("drift", "offroad", "bridge", "spin", "police_run", "f6_crash"), ("bridge2", "f3_rail", "highway", "traffic")),
    5: (("f1_brawl", "f6_street", "a_meet", "office"), ("f1_brawl2", "f6_brawl", "omon", "highway")),
    6: (("f6_street", "a_meet", "f1_brawl"), ("f1_brawl2", "f6_brawl", "omon2", "traffic")),
}


def rows_of(k: int) -> list[str]:
    return [r.strip() for r in TEXTS[k].strip().splitlines() if r.strip()]


def plain(r: str) -> str:
    return re.sub(r"\s*\^\s*", " ", r).strip()


for _k in TEXTS:                                             # дословно, как в ТЗ
    assert " ".join(plain(r) for r in rows_of(_k) if r != "//") == ORIG[_k], _k
    assert rows_of(_k).count("//") == 1, _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def lw(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, STROKE)


WEAK = {"в", "во", "на", "и", "а", "у", "с", "со", "по", "за", "об", "не", "ни", "из", "до", "к", "от", "что", "мы",
        "я", "он", "его", "её", "их", "так", "же", "то", "как", "уже", "ещё", "всё", "весь", "эта", "этот", "одну",
        "одна", "свой", "свою", "один", "из-за", "без", "для", "при", "под", "над"}


def split_phrase(u: str, px: int) -> list[str] | None:
    """Фраза шире строки → делим по словам в самом ровном месте, не оставляя в конце строки предлог/союз
    («на», «и», «у» …) — перенос по смыслу, а не посреди сочетания."""
    if lw(u, px) <= MAXW:
        return [u]
    ws = u.split()
    best = None
    for i in range(1, len(ws)):
        a, b = " ".join(ws[:i]), " ".join(ws[i:])
        if ws[i - 1].lower().strip("«»,.:!") in WEAK or len(ws[i - 1]) <= 1:
            continue
        cost = max(lw(a, px), lw(b, px)) + (0 if ws[i - 1][-1] in ",:;" else 40)
        if best is None or cost < best[0]:
            best = (cost, a, b)
    if best is None:
        return None
    l, r = split_phrase(best[1], px), split_phrase(best[2], px)
    return None if l is None or r is None else l + r


@functools.lru_cache(maxsize=None)
def pack(k: int, part: int, px: int) -> tuple[str, ...] | None:
    """part 0 — вся история, 1/2 — экран до/после «//»."""
    rows = rows_of(k)
    cut = rows.index("//")
    rows = [r for r in rows if r != "//"] if part == 0 else rows[:cut] if part == 1 else rows[cut + 1:]
    out = []
    for r in rows:
        if lw(plain(r), px) <= MAXW:
            out.append(plain(r))
            continue
        cur = ""
        us = []
        for u in (x.strip() for x in r.split("^")):
            sp = split_phrase(u, px)
            if sp is None:
                return None
            us += sp
        for u in us:
            cand = f"{cur} {u}" if cur else u
            if cur and lw(cand, px) > MAXW:
                out.append(cur)
                cur = u
            else:
                cur = cand
        out.append(cur)
    return tuple(out)


def adv(px: int) -> int:
    return round(px * 1.2)


AREA = {"A": (Y0, Y1), "B": (Y0, Y1), "C": (540, Y1), "D": (Y0, Y1)}   # где может стоять блок


@functools.lru_cache(maxsize=None)
def px_for(mode: str) -> int:
    """Один кегль на режим во всех раскладках (A/B/D — вся безопасная зона по высоте)."""
    a, b = AREA["A"]
    parts = (0,) if mode == "1" else (1, 2)
    for px in range(70, 30, -1):
        if all(pack(k, p, px) and len(pack(k, p, px)) * adv(px) <= b - a - 10 for k in TEXTS for p in parts):
            return px
    raise SystemExit("не влезает")


def layer(k: int, part: int, mode: str, lay: str, dy: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_for(mode)
    lines = pack(k, part, px)
    a, b = AREA[lay]
    hgt = len(lines) * adv(px)
    if lay == "A":
        y = int(min(max(960 - hgt / 2, a), b - hgt))          # центр на шве 50/50
    else:
        y = int(min(a + (b - a - hgt) / 2, b - hgt))
    y = int(min(max(y + dy, a), b - hgt))
    hid = hashlib.md5(("\n".join(lines) + f"|{lay}|{y}|{px}").encode()).hexdigest()[:10]
    png = LAY / f"L{k}_{part}_{lay}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x0, y0 = map(int, xy.read_text().split())
        return png, x0, y0
    font = R._load_font(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for ln in lines:
        w_ = lw(ln, px)
        A._draw_line_mixed(img, d, int((W - w_) / 2), y, ln, font, px, STROKE)
        y += adv(px)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k}/{part}/{lay} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=7, opacity=0.6, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


# ---------------- исходники ----------------
FACE_MAIN = [str(ROOT / "downloads" / "2352" / "px" / f) for f in ("Man_and_Cali.mp4", "Man_playfull.mp4")]
FACE_M = [str(p) for p in (ROOT / "downloads" / "2143" / "px" / f"F{i}.mp4" for i in (2, 3, 7)) if p.exists()]


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def crop_face(rng: random.Random, bw: int, bh: int) -> tuple[int, int, int, int, float]:
    """Окно лица (исходник 1080×1920) под область bw×bh: по центру, лёгкий зум ≤ 1,12 сверх подгонки."""
    z = rng.uniform(1.0, 1.12)
    if bw / bh > W / H:
        cw = int(W / z) // 2 * 2
        ch = -int(-(cw * bh / bw) // 2) * 2
    else:
        ch = -int(-(H / z) // 2) * 2
        cw = int(ch * bw / bh) // 2 * 2
    cw, ch = min(cw, W), min(ch, H)
    x = (W - cw) // 2 // 2 * 2
    y = int(min(max((H - ch) * rng.uniform(0.25, 0.45), 0), H - ch)) // 2 * 2
    full = max(bw / W, bh / H)
    return x, y, cw, ch, round(max(bw / cw, bh / ch) / full, 3)


GW, GH = 2340, 1080


def crop_game(rng: random.Random, aspect: float) -> tuple[int, int, int, int, float]:
    """Окно игры Матрёшки: зум 1,35 и низ кадра — сверху срезан чат сервера (y < 280); по ширине — мимо мини-карты и
    служебной надписи «FPS / ГЕО …» слева (x < 790) и денег/кнопок справа (x > 1960)."""
    ch = 800
    cw = int(ch * aspect) // 2 * 2
    x = int(rng.uniform(790, 1960 - cw)) // 2 * 2
    return x, GH - ch, cw, ch, round(GH / ch, 3)


def seg_face(rng, path: str, nf: int, box: tuple[int, int]) -> dict:
    n = int(tlen(path) * FPS) - 2
    x, y, cw, ch, z = crop_face(rng, *box)
    assert z <= ZMAX + 1e-3, z
    return dict(kind="face", path=path, f0=rng.randint(0, max(0, n - nf - 1)), nf=nf, crop=(x, y, cw, ch), out=box, z=z)


def seg_game(rng, scene: str, nf: int, box: tuple[int, int]) -> dict:
    path = str(SEG / f"{scene}.mp4")
    n = int(tlen(path) * FPS) - 3
    x, y, cw, ch, z = crop_game(rng, box[0] / box[1])
    assert z <= ZMAX + 1e-3, z
    return dict(kind="game", path=path, f0=rng.randint(0, max(0, n - nf - 1)), nf=nf, crop=(x, y, cw, ch), out=box, z=z,
                scene=scene)


def game_part(rng, k: int, f_from: int, f_to: int, box) -> list[dict]:
    """Игра на [f_from, f_to): до CUT — момент первой половины истории, после — второй (склейка на смене текста)."""
    out = []
    if f_from < CUT:
        out.append(seg_game(rng, rng.choice(GAME[k][0]), min(f_to, CUT) - f_from, box))
    if f_to > CUT:
        out.append(seg_game(rng, rng.choice(GAME[k][1]), f_to - max(f_from, CUT), box))
    return out


SQ = 1080                                                    # квадратное окно игры поверх размытого фона
WIN_Y = {"B": 420, "C": 560, "D": 420}


def variant(rng, plat: str, n: int, k: int, lay: str, mode: str, fsrc: str) -> dict:
    face = rng.choice(FACE_MAIN if fsrc == "main" else FACE_M)
    if lay == "A":
        segs = [seg_face(rng, face, NF, (W, 960))] + game_part(rng, k, 0, NF, (W, 960))
    elif lay == "B":
        segs = [seg_face(rng, face, 90, (W, H))] + game_part(rng, k, 90, NF, (SQ, SQ))
    elif lay == "C":
        segs = [seg_face(rng, face, NF, (380, 300))] + game_part(rng, k, 0, NF, (SQ, SQ))
    else:
        segs = game_part(rng, k, 0, 150, (SQ, SQ)) + [seg_face(rng, face, NF - 150, (W, H))]
    return dict(plat=plat, n=n, k=k, lay=lay, mode=mode, fsrc=fsrc, segs=segs, mirror=rng.random() < 0.5,
                dy=rng.choice([0, 0, -20, 20]), music=rng.choice(MUSIC), mss=round(rng.uniform(2, 40), 2),
                dim=round(rng.uniform(-0.22, -0.14), 3), blur=rng.choice([8, 10, 12]))


# ---------------- сборка ----------------
def afx() -> str:
    return f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4"


@functools.lru_cache(maxsize=None)
def loud(mus: str, ss: float) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-vn", "-af",
                        f"{afx()},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


@functools.lru_cache(maxsize=None)
def frame_png() -> Path:
    """Маска окошка лица (C): скруглённые углы + белая рамка."""
    LAY.mkdir(parents=True, exist_ok=True)
    p = LAY / "c_frame.png"
    if not p.exists():
        w, h, r = 380, 300, 34
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
        m.save(LAY / "c_mask.png")
        fr = Image.new("RGBA", (w + 12, h + 12), (0, 0, 0, 0))
        ImageDraw.Draw(fr).rounded_rectangle((0, 0, w + 11, h + 11), r + 6, outline=(255, 255, 255, 255), width=6)
        sh = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((0, 0, w + 11, h + 11), r + 6, fill=(0, 0, 0, 120))
        sh = sh.filter(ImageFilter.GaussianBlur(6))
        Image.alpha_composite(sh, fr).save(p)
    return p


def check_frames(path: Path, v: dict) -> list[int]:
    """Зелёные/чёрные кадры — везде; повтор посреди движения — только там, где на экране одно лицо
    (записи игры сами повторяют кадры)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", "scale=54:96", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16)
    m = fr.mean(axis=(1, 2))
    bad = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    lay = v["lay"]
    face = range(0, 90) if lay == "B" else range(150, NF) if lay == "D" else range(0)
    d = np.abs(np.diff(fr.mean(axis=3), axis=0)).mean(axis=(1, 2))
    rep = [i + 1 for i in range(1, len(d) - 1) if d[i] < 0.12 and d[i - 1] > 0.8 and d[i + 1] > 0.8
           and i in face and i + 1 in face and i - 1 in face]
    return bad + rep


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    lay = v["lay"]
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        ins += G.gpu_input(Path(s["path"]), crop=s["crop"], resize=s["out"])
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    games = [i for i, s in enumerate(v["segs"]) if s["kind"] == "game"]
    fi = next(i for i, s in enumerate(v["segs"]) if s["kind"] == "face")
    if len(games) > 1:
        fc.append("".join(f"[s{i}]" for i in games) + f"concat=n={len(games)}:v=1:a=0[gm]")
    else:
        fc.append(f"[s{games[0]}]null[gm]")

    def full(src: str, out: str) -> str:                 # квадрат игры поверх размытого фона из того же кадра
        y = WIN_Y[lay]
        return (f"[{src}]split[w_{out}][b_{out}];[b_{out}]crop=608:1080:236:0,scale=108:192,boxblur={v['blur']}:2,"
                f"scale={W}:{H},eq=brightness={v['dim']}:saturation=0.85,setsar=1[bb_{out}];"
                f"[bb_{out}][w_{out}]overlay=0:{y},setsar=1[{out}]")
    if lay == "A":
        fc.append(f"[s{fi}][gm]vstack=inputs=2[bg]")
    elif lay == "B":
        fc.append(full("gm", "fg") + f";[s{fi}][fg]concat=n=2:v=1:a=0[bg]")
    elif lay == "D":
        fc.append(full("gm", "fg") + f";[fg][s{fi}]concat=n=2:v=1:a=0[bg]")
    else:
        ins += ["-i", str(LAY / "c_mask.png"), "-i", str(frame_png())]
        fc.append(full("gm", "fg") + f";[s{fi}]format=yuva420p[fa];[{n}:v]format=gray,loop=-1:1:0[mk];[fa][mk]alphamerge[fm];"
                  f"[fg][fm]overlay=350:220:shortest=1[g1];[g1][{n + 1}:v]overlay=344:214[bg]")
        n += 2
    if v["mode"] == "1":
        png, tx, ty = layer(v["k"], 0, "1", lay, v["dy"])
        ins += ["-i", str(png)]
        fc.append(f"[bg][{n}:v]overlay={tx}:{ty},trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
        n += 1
    else:
        (p1, x1, y1), (p2, x2, y2) = (layer(v["k"], p, "2", lay, v["dy"]) for p in (1, 2))
        ins += ["-i", str(p1), "-i", str(p2)]
        fc.append(f"[bg][{n}:v]overlay={x1}:{y1}:enable='lt(n,{CUT})'[t1];"
                  f"[t1][{n + 1}:v]overlay={x2}:{y2}:enable='gte(n,{CUT})',trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
        n += 2
    fc.append(f"[{n}:a]{afx()},{loud(v['music'], v['mss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['mss']:.2f}", "-i", v["music"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(","))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = check_frames(tmp, v)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def out_path(plat: str, i: int) -> Path:                     # с 15.12 — одна папка на площадку
    return (ROOT / "output" / f"{ID}_matreshka_{CODE}_{plat}_{SIZES[plat]}" /
            f"{ID}_matreshka_{plat.lower()}_{i + 1:04d}_1.mp4")


LAYS, MODES = "ABD", "12"                                   # C (окошко лица сверху) — длинному тексту мало места


def plan_rows(plats: list[str], start: int, upto: int) -> list[dict]:
    rows = []
    for pi, plat in enumerate(plats):
        for i in range(start, min(upto, SIZES[plat])):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = (i + 2 * pi) % len(TEXTS) + 1
            lay = LAYS[(i // len(TEXTS) + pi) % len(LAYS)]
            mode = MODES[(i // (len(TEXTS) * len(LAYS)) + pi) % 2]
            fsrc = "main" if i % 10 < 7 else "ours"
            rows.append(variant(rng, plat, i, k, lay, mode, fsrc))
    return rows


def text_sheet() -> Path:
    tiles = []
    for k in TEXTS:
        for mode, parts in (("1", (0,)), ("2", (1, 2))):
            for p in parts:
                png, x, y = layer(k, p, mode, "B", 0)
                bg = Image.new("RGB", (W, H), (110, 120, 130))
                im = Image.open(png)
                bg.paste(im, (x, y), im)
                tiles.append(bg.resize((W // 3, H // 3)))
    cols = 9
    sheet = Image.new("RGB", (cols * W // 3, -(-len(tiles) // cols) * H // 3))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i % cols * W // 3, i // cols * H // 3))
    out = WORK / "text_sheet.jpg"
    sheet.save(out, quality=88)
    return out


TESTS = [  # (текст, раскладка, режим, лица, площадка)
    (1, "A", "1", "main", "TT"), (2, "B", "2", "main", "YT"), (3, "D", "1", "ours", "TT"), (4, "D", "2", "main", "TT"),
    (5, "A", "2", "ours", "YT"), (6, "B", "1", "main", "TT"), (1, "B", "2", "ours", "YT"), (5, "D", "1", "main", "TT"),
]


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rows = [variant(random.Random(f"{ID}-t-{j}"), plat, j, k, lay, mode, fs)
            for j, (k, lay, mode, fs, plat) in enumerate(TESTS)]
    frame_png()

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1:02d}_{v['lay']}_m{v['mode']}_{v['fsrc']}_text{v['k']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, [(s.get("scene") or Path(s["path"]).stem, s["z"]) for s in v["segs"]], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(plats: list[str], start: int, upto: int, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows(plats, start, upto)
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_matr_walls.py")
    frame_png()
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
                v = variant(rng, v["plat"], v["n"], v["k"], v["lay"], v["mode"], v["fsrc"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Матрёшка текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--plat", default="TT,YT,IG")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--upto", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.sheet:
        print({m: px_for(m) for m in MODES},
              {k: (len(pack(k, 0, px_for("1"))), len(pack(k, 1, px_for("2"))), len(pack(k, 2, px_for("2"))))
               for k in TEXTS})
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.plat.split(","), a.start, a.upto, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
