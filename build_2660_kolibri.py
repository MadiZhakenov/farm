"""POST-2660 Kolibri · карусели «Work POV» A1 (одна фотка) · 1000.

ТЗ (Google Doc «колибри»): слайды 1–3 — по шутке про работу, слайд 4 — перерыв с игрой на телефоне, слайды 5–6 — по шутке.
Телефон с игрой всегда в кадре рядом с компьютером, экраном вверх; игру в хуке не называть. Белый текст по центру.
Визуал свой (не готовые слайдшоу клиента), тексты — из готовых слайдшоу, видоизменённые.

Версия без лица (ТЗ: «faceless»): кадры B-roll клиента downloads/2660/broll_game —
слайды 1–3, 5–6 — один кадр «стол: ноутбук + телефон с игрой экраном вверх», слайд 4 — тот же стол, телефон в руках
(игра читается). Формат 3:4 1080×1440, текст в рамке каруселей (x 180–900, y 6–78 %).

  python build_2660_kolibri.py test [--n 4]
  python build_2660_kolibri.py batch [--n 1000]
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (эмодзи Apple)
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2660"
WORK = ROOT / "output" / "_work" / ID
FR = WORK / "frames"
FONT = ROOT / "fonts" / "TikTokSans-SemiBold.ttf"
W, H = 1080, 1440

# стол: ноутбук + телефон экраном вверх (слайды 1–3, 5–6); y0 — верх окна 3:4 в кадре 1080×1920
DESK = {
    **{f"c08_{t}": 480 for t in ("001.2", "003.5", "006.0", "009.2", "011.5", "013.5", "017.2")},
    **{f"c10_{t}": 480 for t in ("001.8", "004.0", "006.0", "008.0", "010.5", "012.8")},
    **{f"c11_{t}": 420 for t in ("000.0", "002.0", "005.2", "008.0", "010.0", "012.8", "015.5")},
    **{f"c12_{t}": 420 for t in ("001.5", "004.5")},
    **{f"c14_{t}": 420 for t in ("001.2", "004.2")},
    **{f"c15_{t}": 480 for t in ("000.5", "004.2")},
    **{f"c16_{t}": 480 for t in ("000.2", "002.2")},
    **{f"c17_{t}": 480 for t in ("000.0", "002.2", "005.8", "010.8", "012.8")},
}
# тот же стол, телефон в руках, игра читается (слайд 4): (y0 окна 3:4, центр текста над телефоном)
HANDS = {
    # часы на экране ноутбука ниже подписи (верх часов > 180 px) — только эти кадры
    **{f"h09_{t}": (0, 0.082) for t in ("00.25", "02.75", "03.00", "04.75", "06.00")},
    **{f"h02_{t}": (150, 0.12) for t in ("01.75", "02.00")},
    **{f"h03_{t}": (330, 0.08) for t in ("01.00", "02.00")},
}

# шутки — из готовых слайдшоу клиента, переписанные под офис (стол с ноутбуком); «|» — перенос по смыслу
JOKES = [
    "pov: it's monday|and your coffee is still loading",
    "pov: it's 2:07pm and you're|already counting down to 5",
    "pov: payday is in 9 days|and you have $14",
    "pov: you finally sit down|and teams starts ringing",
    'pov: your manager says|"quick sync" at 4:56',
    'pov: "can you cover my shift?"|(it\'s your day off)',
    "pov: you asked for a raise|and got a pizza friday",
    'pov: "we\'re a family here"|and you\'re doing 3 jobs again',
    "pov: your coworker microwaves fish.|again",
    "pov: your 15 min break got|interrupted at minute 3",
    'pov: you called in sick and they said|"ok but can you hop on at 2"',
    "pov: 40 unread emails|and the system freezes",
    'pov: someone walks up with|"i just have a quick question"',
    "pov: you smile in the meeting|while dying inside",
    'pov: "i\'d like to speak to your manager"|(you\'re the only one here)',
    'pov: it\'s 4:59 and someone says|"one more thing"',
    'pov: your boss replies|"per my last email"',
    'pov: you said "sounds good"|and have no idea what you agreed to',
    "pov: the printer jams|the second you're in a hurry",
    'pov: "just circling back"|for the 4th time today',
    'pov: "can you stay 10 more minutes?"|(it\'s never 10)',
    "pov: you talked for 2 minutes|on mute",
    "pov: lunch break at your desk.|again",
    "pov: the wifi drops|right before you hit send",
    'pov: "this could\'ve been an email"|(it was 2 hours)',
    'pov: "quick chat?"|no context. just "quick chat?"',
    "pov: it's only tuesday|and you're already done",
    "pov: you open your laptop|and 12 people message you at once",
    'pov: "i\'m not mad at you"|(they\'re mad at you)',
    "pov: the meeting starts at 9|and the dial-in link doesn't work",
]
BREAK = [
    "finally on break 🫠",
    "finally on break 🫠",
    "my 15 min break 🫠",
    "break time. don't text me 🫠",
    "15 minutes of peace 🫠",
    "on break. running my own bank 🫠",
    "the only meeting i like 🫠",
]


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), px)


FLOW = ROOT / "downloads" / "2660" / "flow"
# версия с лицом (Flow юзера 29.12): (кадр слайдов 1–3/5–6, кадр слайда 4, y0 окна 3:4, центр текста стола, центр текста перерыва)
# одна героиня, одна одежда, один стол (юзер 29.12: «карактер менять нельзя… даж другую одежду»); меняется ракурс и поза
# юзер 29.12: «500 с этой парой и 500 с той что я отдал — пусть в разных папках» → --pair 1 / --pair 2
PAIRS = {1: [(("f1_desk",), "f1_break", 200, 0.27, 0.15)],
         2: [(("f2_desk_a", "f2_desk_b"), "f2_break", 200, 0.30, 0.17)]}
FACE = PAIRS[1] + PAIRS[2]


def photo(name: str, y0: int, rng: random.Random, zmax: float = 1.10) -> Image.Image:
    f = FLOW / f"{name}.jpg" if name.startswith("f") else FR / f"{name}.jpg"
    im = Image.open(f).convert("RGB")
    if im.size != (1080, 1920):
        im = im.resize((1080, 1920), Image.Resampling.LANCZOS)
    z = rng.uniform(1.0, zmax)                     # зум ≤ 1,6 (карусели); здесь не больше 1,1
    cw, ch = round(W / z), round(H / z)
    cx = W / 2 + rng.uniform(-1, 1) * (W - cw) / 2
    cy = y0 + H / 2 + rng.uniform(-0.6, 0.6) * (H - ch) / 2
    cy = min(max(cy, ch / 2), 1920 - ch / 2)
    box = (round(cx - cw / 2), round(cy - ch / 2), round(cx - cw / 2) + cw, round(cy - ch / 2) + ch)
    im = im.crop(box).resize((W, H), Image.Resampling.LANCZOS)
    im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.96, 1.04))
    return ImageEnhance.Contrast(im).enhance(rng.uniform(0.97, 1.05))


def text_layer(text: str, cy: float, px: int = 48) -> Image.Image:
    lines = text.split("|")
    while max(I.line_w(font(px), ln) for ln in lines) > 700:
        px -= 2
    f = font(px)
    adv = round(px * 1.22)
    top = round(cy * H - (adv * len(lines)) / 2)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, ln in enumerate(lines):
        base = top + i * adv + round(px * 0.9)
        x = W / 2 - I.line_w(f, ln) / 2
        for e, t in I.runs(ln):
            if e:
                lay.alpha_composite(I.emoji_img(t, px), (round(x + px * 0.05), round(base - px * 0.84)))
                x += px * 1.1
            else:
                d.text((x, base), t, font=f, anchor="ls", fill=(255, 255, 255, 255),
                       stroke_width=3, stroke_fill=(0, 0, 0, 255))
                x += f.getlength(t)
    tw = max(I.line_w(f, ln) for ln in lines)
    box = (round(W / 2 - tw / 2), top, round(W / 2 + tw / 2), top + adv * len(lines))
    if bad := check_box(W, H, box):
        raise SystemExit(f"текст вне безопасной зоны: {text} {bad}")
    return add_shadow(lay, blur=4, opacity=0.55, offset=(0, 2))


def carousel(n: int, out: Path, seed: int, face: bool = False, pair: int = 0) -> list[Path]:
    rng = random.Random(seed * 7919 + n)
    jokes = rng.sample(JOKES, 5)
    brk = rng.choice(BREAK)
    if face:                                              # Flow: она за столом (лицо в ладонях) → на перерыве с телефоном
        fl = PAIRS[pair] if pair else FACE
        desks, hand, fy0, cy, tcy = fl[n % len(fl)]       # пары по очереди / одна пара
        desk = rng.choice(desks)
        base = photo(desk, fy0, rng, zmax=1.06)
        y0 = fy0
    else:
        desk = rng.choice(sorted(DESK))
        hand = rng.choice(sorted(HANDS))
        base = photo(desk, DESK[desk], rng)
        cy = 0.26 if desk[:3] in ("c11", "c12", "c14") else 0.30   # средняя часть кадра, над телефоном
        y0, tcy = HANDS[hand]
    slides = []
    for k, txt in zip((1, 2, 3, 5, 6), jokes):
        im = base.convert("RGBA")
        im.alpha_composite(text_layer(txt, cy))
        slides.append((k, im))
    h = photo(hand, y0, rng, zmax=1.03).convert("RGBA")
    h.alpha_composite(text_layer(brk, tcy))                 # над телефоном: игра читается
    slides.append((4, h))
    paths = []
    for k, im in sorted(slides):
        p = out / f"sort_{k}_{n}_{ID}.jpg"
        im.convert("RGB").save(p, quality=97)
        paths.append(p)
    return paths


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["test", "batch"])
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--seed", type=int, default=2660)
    ap.add_argument("--face", action="store_true", help="версия с лицом (кадры Flow)")
    ap.add_argument("--pair", type=int, default=0, choices=[0, 1, 2], help="только пара кадров 1 или 2")
    ap.add_argument("--name", default="", help="имя папки партии в output/")
    a = ap.parse_args()
    out = WORK / "test" if a.mode == "test" else ROOT / "output" / (a.name or f"{ID}_kolibri_workpov_TT_{a.n}")
    out.mkdir(parents=True, exist_ok=True)
    if a.mode == "test":
        for n in range(1, a.n + 1):
            carousel(n, out, a.seed, a.face, a.pair)
    else:
        import json, os, time
        from concurrent.futures import ProcessPoolExecutor, as_completed
        prog = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
        prog.parent.mkdir(parents=True, exist_ok=True)
        t0, done = time.time(), 0
        todo = [n for n in range(1, a.n + 1) if not (out / f"sort_6_{n}_{ID}.jpg").exists()]
        with ProcessPoolExecutor(12) as ex:
            for fu in as_completed([ex.submit(carousel, n, out, a.seed, a.face, a.pair) for n in todo]):
                fu.result(); done += 1
                if done % 50 == 0 or done == len(todo):
                    prog.write_text(json.dumps({"stage": f"POST-2660 Kolibri: карусели {done}/{len(todo)}",
                                                "done": done, "total": len(todo)}, ensure_ascii=False), encoding="utf-8")
        print(f"{len(todo)} каруселей за {time.time() - t0:.0f} с")
    print(f"{a.n} каруселей → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
