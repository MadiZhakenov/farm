#!/usr/bin/env python3
"""Millie Moon — 100 каруселей-историй (юзер 27.11 «делай»): 20 историй × 5 вариантов, 3:4 1080×1440.

Истории про людей (сестра, свекровь, мама, муж, коллега, подруга…), торт — подарок внутри истории; только их фото
(бриф: «supplied stills only for carousels»). Нативные плашки TikTok (build_millie_v2.tt_layer), текст в безопасной зоне.
Вариант = другие фото под ролями слайдов + своё кадрирование (зум ≤ 1.3) и высота текста. Без заявлений о свойствах,
без других брендов/магазинов. Сдача: одна плоская папка, sort_{слайд}_{карусель}_1.jpg; подписи — captions.txt.

  python build_millie_carousels.py   → output/millie_moon_carousel_100
"""
from __future__ import annotations

import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
STILLS = ROOT / "downloads" / "millie_moon" / "stills"
OUT = ROOT / "output" / "millie_moon_carousel_100"
CW, CH = 1080, 1440

# роль слайда → (фото, центр кадрирования x, y)
ROLES = {
    "cake": [("IMG_2286_2.jpg", .5, .55), ("IMG_2350.jpg", .5, .55), ("IMG_2263_2.jpg", .4, .5), ("MIL_DC_NPD-3.jpg", .45, .6)],
    "box": [("IMG_2258.jpg", .45, .45), ("MIL_DC_NPD-5.jpg", .5, .5), ("MIL_NPD-20.jpg", .5, .5), ("MIL_DC_NPD-2.jpg", .5, .5)],
    "owl": [("IMG_2288_2.jpg", .5, .5), ("IMG_2279_2.jpg", .75, .5), ("IMG_2263_2.jpg", .85, .55)],
    "wipes": [("IMG_2289_2.jpg", .5, .55), ("IMG_2279_2.jpg", .7, .75)],
    "books": [("IMG_2263_2.jpg", .7, .55), ("IMG_2279_2.jpg", .2, .55), ("IMG_2322.jpg", .35, .5)],
    "set": [("MIL_DC_NPD-4.jpg", .5, .6), ("IMG_2279_2.jpg", .5, .5), ("IMG_2263_2.jpg", .5, .5), ("IMG_2371.jpg", .5, .6)],
    "picnic": [("IMG_2371.jpg", .5, .6), ("IMG_2350.jpg", .5, .55), ("IMG_2322.jpg", .5, .55)],
    "person": [("MIL_NPD-20.jpg", .5, .5), ("MIL_DC_NPD-2.jpg", .5, .5), ("IMG_2322.jpg", .5, .55)],
}

STORIES = [
    ("sister banned onesies", [
        ("picnic", ["my sister banned onesies", "at her baby shower 😭"]), ("person", ["so I showed up with this"]),
        ("cake", ["half the guests thought", "it was the actual cake"]), ("cake", ["it’s 50 diapers"]),
        ("owl", ["she named the owl", "before she named the baby"]), ("set", ["send this to the friend", "who’s having a baby"])]),
    ("mom took the owl", [
        ("set", ["I got my sister a diaper cake", "for her baby shower"]), ("owl", ["my mom took the owl", "“just to hold it”"]),
        ("picnic", ["that was three days ago"]), ("books", ["now she reads it", "the storybooks"]),
        ("cake", ["the baby isn’t due", "until June"]), ("box", ["save this for", "the next baby shower 🤍"])]),
    ("office shower", [
        ("person", ["my coworker said", "“just get something small”", "for the office baby shower"]), ("box", ["so I got this"]),
        ("cake", ["three tiers"]), ("wipes", ["wipes"]), ("owl", ["and one very cute owl"]),
        ("set", ["now the whole office", "wants to know who brought it"]), ("set", ["gift guide for the mom-to-be:", "save this"])]),
    ("linda", [
        ("picnic", ["my mother-in-law asked", "who brought the cake 🎂"]), ("cake", ["I said me"]),
        ("set", ["she asked for a slice"]), ("set", ["Linda.", "it’s 50 diapers 😭"]),
        ("owl", ["she took the owl home instead"]), ("box", ["send this to the friend", "who’s having a baby"])]),
    ("registry sold out", [
        ("box", ["the baby registry was", "completely sold out 😭"]), ("person", ["so I panicked", "and grabbed this"]),
        ("cake", ["three tiers of diapers"]), ("wipes", ["wipes"]), ("owl", ["one very sleepy owl"]),
        ("set", ["the mom-to-be said it was", "her favorite gift 🤍"]), ("set", ["have a baby shower this season?", "save this"])]),
    ("fun aunt", [
        ("picnic", ["my little sister is having", "her first baby 🥹"]), ("person", ["so I had to be the fun aunt", "from day one"]),
        ("cake", ["three tiers, 50 diapers"]), ("books", ["three storybooks for bedtime"]),
        ("owl", ["and an owl she already named"]), ("set", ["she cried. happy tears."]),
        ("picnic", ["tag the friend who’s", "about to be an aunt"])]),
    ("husband picked", [
        ("box", ["my husband was in charge", "of the baby shower gift 😬"]), ("wipes", ["I was ready for the worst"]),
        ("cake", ["he came home with this"]), ("owl", ["he named the owl Kevin"]),
        ("set", ["honestly?", "he did good 🤍"]), ("set", ["gift guide for the mom-to-be:", "save this"])]),
    ("onesies vs dessert", [
        ("set", ["everyone at the baby shower", "brought onesies"]), ("cake", ["I brought dessert 🎂"]),
        ("cake", ["(it’s 50 diapers)"]), ("owl", ["the owl was a bonus"]),
        ("picnic", ["guess whose gift", "got the most photos 📸"]), ("box", ["save this for", "your next baby shower"])]),
    ("guess the price", [
        ("box", ["guess how much", "this diaper cake cost 👀"]), ("cake", ["three tiers"]), ("wipes", ["wipes"]),
        ("owl", ["an owl plushie"]), ("books", ["three storybooks"]), ("set", ["$26.99"]),
        ("set", ["have a baby shower this season?", "save this"])]),
    ("won the shower", [
        ("person", ["POV: you just won", "the baby shower"]), ("cake", ["walked in with this"]),
        ("picnic", ["and suddenly nobody", "cared about the onesies"]), ("owl", ["the owl stole the show"]),
        ("set", ["send this to the friend", "who’s having a baby"])]),
    ("look closer", [
        ("cake", ["this isn’t a cake"]), ("cake", ["look closer"]), ("picnic", ["it’s 50 diapers 😭"]),
        ("owl", ["and there’s an owl"]), ("books", ["and three storybooks"]),
        ("set", ["the cutest baby shower gift", "I’ve ever brought"])]),
    ("38 weeks bestie", [
        ("picnic", ["my best friend is 38 weeks", "and said “no more gifts”"]), ("person", ["I brought one anyway"]),
        ("cake", ["three tiers of diapers"]), ("owl", ["one sleepy owl"]),
        ("set", ["she said this one was", "actually useful 😂"]), ("box", ["send this to your", "pregnant best friend"])]),
    ("grandma and the cake", [
        ("set", ["my grandma asked if", "she could have a slice"]), ("cake", ["grandma… it’s diapers"]),
        ("owl", ["she kept the owl", "on her lap all afternoon"]), ("books", ["and read the storybooks", "out loud to everyone"]),
        ("set", ["best baby shower moment", "of the year 🤍"]), ("box", ["save this for", "the next baby shower"])]),
    ("bad at gifts", [
        ("box", ["I’m famously bad at gifts"]), ("person", ["so for my cousin’s baby shower", "I didn’t risk it"]),
        ("cake", ["three tiers"]), ("owl", ["one owl"]), ("set", ["zero stress"]),
        ("picnic", ["she still texts me", "about the owl 🦉"]), ("set", ["gift guide for the mom-to-be:", "save this"])]),
    ("gift table", [
        ("set", ["the gift table at", "every baby shower:"]), ("box", ["onesie"]), ("box", ["onesie"]),
        ("box", ["another onesie"]), ("cake", ["and this"]), ("owl", ["guess which one", "she opened first 👀"]),
        ("set", ["send this to the friend", "who’s having a baby"])]),
    ("brother takes credit", [
        ("person", ["my brother asked me what", "to get for his wife’s shower"]), ("box", ["I sent him this"]),
        ("cake", ["three tiers, 50 diapers"]), ("owl", ["plus an owl"]),
        ("set", ["now he tells everyone", "it was his idea 🙄"]), ("set", ["tag the sibling who", "always asks you for gift ideas"])]),
    ("no more stuffed animals", [
        ("picnic", ["my friend made me promise", "no more stuffed animals"]), ("cake", ["so I brought diapers"]),
        ("owl", ["the owl came with it 😇"]), ("books", ["so did the storybooks"]),
        ("set", ["technically I kept my promise"]), ("box", ["save this for", "the next baby shower"])]),
    ("forgot it was today", [
        ("box", ["forgot the baby shower", "was today 😳"]), ("person", ["grabbed this on the way"]),
        ("cake", ["three tiers of diapers"]), ("owl", ["one very cute owl"]),
        ("set", ["everyone thought I planned", "it for weeks"]), ("set", ["have a baby shower this season?", "save this"])]),
    ("nursery spot", [
        ("owl", ["the baby isn’t here yet"]), ("owl", ["but the owl already has", "a spot in the nursery"]),
        ("cake", ["it came with the diaper cake", "from her baby shower"]), ("books", ["and three bedtime storybooks"]),
        ("set", ["she says it’s the gift", "she uses most 🤍"]), ("box", ["send this to the friend", "who’s having a baby"])]),
    ("reaction", [
        ("set", ["she opened it and said"]), ("cake", ["“wait, is this a cake?”"]), ("cake", ["it’s 50 diapers"]),
        ("owl", ["and an owl"]), ("picnic", ["best reaction", "of the whole shower 😂"]),
        ("set", ["gift guide for the mom-to-be:", "save this"])]),
]
CAPTION_CTA = ["Send this to the friend who’s having a baby 🎀", "Save this for the next baby shower 🤍",
               "Gift guide for the mom-to-be — save this 🍼", "Have a baby shower this season? Save this ✨"]
TAGS = "@mymilliemoon #milliemoon #milliemoondiapers #diapercake #babyshowergift #babyshower #newbabygift #giftideas"


def slide(args):
    n, si, role_pick, lines, zoom, cyf, first = args
    import build_millie_v2 as V                          # в процессе пула (PIL-слои с эмодзи)
    f, cx, cy = role_pick
    im = ImageOps.exif_transpose(Image.open(STILLS / f)).convert("RGB")
    w, h = im.size
    tw, th = (w, w * CH // CW) if w * CH <= h * CW else (h * CW // CH, h)
    tw, th = int(tw / zoom), int(th / zoom)
    x0 = int(min(max(cx * w - tw / 2, 0), w - tw))
    y0 = int(min(max(cy * h - th / 2, 0), h - th))
    im = im.crop((x0, y0, x0 + tw, y0 + th)).resize((CW, CH), Image.LANCZOS).convert("RGBA")
    lay = V.tt_layer(lines, 60 if first else 54, int(CH * cyf), size=(CW, CH), wrap=720)
    dest = OUT / f"sort_{si}_{n}_1.jpg"
    Image.alpha_composite(im, lay).convert("RGB").save(dest, quality=93)
    return dest


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    jobs, caps = [], []
    for s_i, (title, slides) in enumerate(STORIES):
        for v in range(5):
            n = s_i * 5 + v + 1
            rng = random.Random(n * 7919)
            used = set()
            cyf = rng.choice((0.17, 0.2, 0.23))
            for k, (role, lines) in enumerate(slides, 1):
                pool = ROLES[role]
                order = pool[(v + k) % len(pool):] + pool[:(v + k) % len(pool)]
                pick = next((p for p in order if p[0] not in used), order[0])
                used.add(pick[0])
                jobs.append((n, k, pick, lines, round(rng.uniform(1.0, 1.3), 3), cyf, k == 1))
            hook = " ".join(slides[0][1])
            caps.append(f"{n}: {hook} {CAPTION_CTA[n % len(CAPTION_CTA)]} {TAGS}")
    with ProcessPoolExecutor(12) as ex:
        list(ex.map(slide, jobs, chunksize=8))
    (OUT / "captions.txt").write_text("\n".join(caps), encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "strip_jpeg_meta.py"), str(OUT)], check=True)
    print("каруселей", len(caps), "слайдов", len(jobs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
