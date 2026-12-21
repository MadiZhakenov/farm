#!/usr/bin/env python3
"""POST-2534: экраны Inspoy (output/_work/2534/app/app.html) → слои PNG для скринкаста.

data(kind, rng) — содержимое экрана (вещи с досок 1345, фото образов, проценты, тексты из бандла).
Renderer — один браузер (Edge через Playwright) на поток: render(kind, data) → (top, scroll, bottom) RGBA numpy, ширина 1080.

  python screens_2534.py --preview      # все экраны по одному → output/_work/2534/preview/*.png
"""
from __future__ import annotations

import argparse
import io
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
APP = ROOT / "output" / "_work" / "2534" / "app"
VW, VH, DSF = 375, 667, 1080 / 375
_LAB = json.loads((APP / "items.json").read_text(encoding="utf-8"))   # CLIP + ручная чистка: только одежда/обувь/сумки/аксессуары
ITEMS = sorted(k for k, v in _LAB.items() if v[0] != "junk")
GROUP = {k: _LAB[k][0] for k in ITEMS}
BYG = {g: [k for k in ITEMS if GROUP[k] == g] for g in ("top", "outer", "bottom", "shoes", "bag", "acc")}
MAIN = [k for k in ITEMS if GROUP[k] in ("top", "outer", "bottom", "shoes", "bag")]


def _nat(k: str) -> tuple[int, int]:
    bb = Image.open(APP / "items" / f"{k}.png").getbbox()
    return bb[2] - bb[0], bb[3] - bb[1]


NAT = {k: _nat(k) for k in ITEMS}                    # размер вещи на вырезке (px) — крупно показываем только чёткие
HERO = [k for k in MAIN if max(NAT[k]) >= 380]       # экран вещи / фото поиска: ≥ 380 px, иначе мыло при увеличении


def fit(k: str, bw: float, bh: float, up: float = 1.6) -> tuple[int, int]:
    """Размер картинки в CSS px: вписать в рамку, но не увеличивать больше чем в `up` раз (1 CSS px = 2,88 px кадра)."""
    w, h = NAT[k]
    s = min(bw / w, bh / h, up / 2.88)
    return round(w * s), round(h * s)
CATG = {"top": "Tops", "outer": "Outerwear", "bottom": "Bottoms", "shoes": "Footwear", "bag": "Bags", "acc": "Accessories"}
SUBK = [("Jeans", "Jeans"), ("Pants", "Pants"), ("Sneakers", "Sneakers"), ("Slingback", "Heels"), ("Heels", "Heels"), ("Mules", "Mules"),
        ("Slides", "Sandals"), ("Boots", "Boots"), ("Flats", "Flats"), ("Loafers", "Loafers"), ("Tote", "Totes"), ("Bag", "Shoulder Bags"),
        ("Hoodie", "Hoodies"), ("Jacket", "Jackets"), ("Coat", "Coats"), ("Tee", "T-Shirts"), ("Sweater", "Knitwear"), ("Knit", "Knitwear"),
        ("Turtleneck", "Knitwear"), ("Cap", "Hats"), ("Beanie", "Hats"), ("Sunglasses", "Sunglasses"), ("Necklace", "Jewelry"),
        ("Belt", "Belts"), ("Watch", "Watches"), ("Glasses", "Eyewear"), ("Top", "Tops")]


LOOKS = sorted(p.stem for p in (APP / "looks").glob("L*.jpg"))

OCC = ["Everyday", "Work", "Date Night", "Party", "Vacation", "Weekend", "Brunch", "Concert"]
STORIES = ["Archetypes", "Denim", "Summer inspo", "Date night", "Office", "Y2K", "Old money", "Street"]
SEASONS = [("True Summer", "#7bb6d9", "#f2a7c3"), ("Soft Autumn", "#b48a63", "#8a9a6b"), ("Deep Winter", "#2b2e5c", "#b0204a"),
           ("Light Spring", "#f5c38b", "#8fd3c1"), ("Soft Summer", "#9aa8c2", "#c79bb0"), ("True Autumn", "#c0662b", "#6b7a3a"),
           ("Bright Winter", "#1d4fd8", "#e0115f"), ("Warm Spring", "#f08a4b", "#53b36b")]
BODY = ["Bottom Hourglass", "Hourglass", "Rectangle", "Pear", "Inverted Triangle", "Top Hourglass"]
PAL = {"True Summer": ["#7fa7c9", "#a6bfd8", "#e6a6be", "#c77d9d", "#8a8fc4", "#5c6fa8", "#b3d0c9", "#6aa3a0", "#e8e2ef", "#9c7fb0",
                       "#d36f8b", "#4e7aa6", "#c9c3d9", "#7e93b0", "#f1c1cf"],
       "Soft Autumn": ["#b48a63", "#8a9a6b", "#c9a37e", "#a46a4e", "#6f7d5c", "#d6b892", "#9c6b5d", "#c08b6e", "#7b6a4f", "#b8a07a",
                       "#5f6b57", "#e0c7a6", "#8e5f4e", "#a99673", "#cf9f88"],
       "Deep Winter": ["#2b2e5c", "#b0204a", "#14532d", "#4b0f2a", "#1f3a8a", "#6b1d5e", "#0f172a", "#9f1239", "#155e75", "#e5e7eb",
                       "#7c2d12", "#3730a3", "#be123c", "#064e3b", "#111827"],
       "Light Spring": ["#f5c38b", "#8fd3c1", "#f7a7a0", "#ffd59e", "#a8d8a0", "#f4b6c2", "#9fd0e8", "#ffe0b5", "#e9a37a", "#c5e1a5",
                        "#ffcba4", "#b2dfdb", "#f8bbd0", "#ffecb3", "#d7ccc8"]}
PAL["Soft Summer"], PAL["True Autumn"], PAL["Bright Winter"], PAL["Warm Spring"] = (PAL["True Summer"], PAL["Soft Autumn"],
                                                                                   PAL["Deep Winter"], PAL["Light Spring"])
BRANDS = ["Mira Studio", "Arlo & Co", "Nordline", "Vela", "Common Thread", "Oslo Lane", "Maison Ré", "Kinfolk", "Rue 21st",
          "Sora", "Lune", "Halden", "Atelier Nine", "Bloom & Co", "Fable"]
VERDICTS = [
    "The relaxed proportions balance your frame well. A sharper shoe and one warm accent near the face would lift the whole look.",
    "Clean lines and a calm palette make this outfit easy to wear. Try a cropped layer to define the waist a little more.",
    "This combo feels effortless and on-trend. Swap the neutral top for a shade from your palette to brighten your complexion.",
    "Great everyday base with a cohesive color story. A structured bag would make it feel more polished for work.",
    "The silhouette is flattering and modern. Add a delicate piece of jewelry to bring attention up toward your face.",
]
WORKS = [["The color palette is cohesive and easy on the eye", "The proportions flatter your body shape",
          "Accessories add personality without overpowering"],
         ["Neutral tones create a calm, polished base", "The relaxed fit feels modern and comfortable",
          "Shoes tie the whole look together"],
         ["Shades from your palette brighten your face", "Layering adds depth and interest", "Clean lines keep the outfit sharp"]]
IMPROVE = [[(False, "A loose top hides the waistline — try tucking it in or adding a belt"),
            (True, "Add a slim, cool-toned top with a clean neckline to sharpen the frame")],
           [(False, "Too many dark shades close to the face make it look tired"),
            (True, "Bring in a lighter color from your palette near the face")],
           [(False, "The shoes feel heavy for this silhouette"),
            (True, "Try a sleeker sneaker or a loafer to lighten the look")]]
ANA_STEPS = ["Detecting clothing items", "Analyzing an outfit combo", "Comparing with your style", "Preparing your report"]
SEARCH_STEPS = ["Detecting clothing items", "Examining style details", "Searching our library", "Picking the best matches"]


CNAME = [("Navy", "#1f2a4d"), ("Dusty Blue", "#7fa7c9"), ("Powder Blue", "#a6c3dc"), ("Cobalt", "#1d4fd8"), ("Teal", "#2f7f7a"),
         ("Sage", "#9db8a0"), ("Olive", "#6b7a3a"), ("Forest", "#14532d"), ("Mint", "#a8d8c0"), ("Rose", "#e6a6be"), ("Blush", "#f1c1cf"),
         ("Mauve", "#b07d95"), ("Berry", "#9f1239"), ("Raspberry", "#d0346a"), ("Burgundy", "#6b1d2e"), ("Plum", "#6b3a6b"),
         ("Lavender", "#a99bd0"), ("Lilac", "#c9b6e0"), ("Coral", "#f08a6b"), ("Peach", "#ffcba4"), ("Apricot", "#f5b37b"),
         ("Terracotta", "#c0662b"), ("Rust", "#a3471f"), ("Camel", "#c19a6b"), ("Caramel", "#b4783c"), ("Chocolate", "#5c3a24"),
         ("Taupe", "#9c8a7a"), ("Beige", "#d9c4a6"), ("Cream", "#f2e6cc"), ("Ivory", "#f5f0e1"), ("Mustard", "#d4a017"),
         ("Butter", "#ffe08a"), ("Charcoal", "#2f3136"), ("Slate", "#6b7a90"), ("Steel", "#4e6a8a"), ("Soft White", "#eceae6"),
         ("Black", "#111827"), ("Emerald", "#047857"), ("Fuchsia", "#c026a3"), ("Red", "#c0202a")]


def cname(hx: str, used: set | None = None) -> str:
    """Ближайшее по цвету имя; в одной палитре имена не повторяются."""
    r, g, b = (int(hx[i:i + 2], 16) for i in (1, 3, 5))
    opts = [c for c in CNAME if not used or c[0] not in used] or CNAME
    n = min(opts, key=lambda c: sum((x - int(c[1][i:i + 2], 16)) ** 2 for x, i in zip((r, g, b), (1, 3, 5))))[0]
    if used is not None:
        used.add(n)
    return n


def nm(k: str, rng: random.Random) -> str:
    return _LAB[k][1]


def crumb(k: str) -> tuple[str, str]:
    n = _LAB[k][1]
    return CATG[GROUP[k]], next((v for kw, v in SUBK if kw in n), CATG[GROUP[k]])


def colors(k: str) -> list[str]:
    c = _LAB[k][2] if len(_LAB[k]) > 2 and isinstance(_LAB[k][2], list) else []
    return c or ["#11101a"]


def price(rng: random.Random) -> tuple[str, str | None]:
    p = rng.choice([19.99, 24.99, 29.99, 34.99, 39.99, 49.99, 59.99, 69.99, 79.99, 89.99, 119.0, 129.0])
    old = f"${p * rng.choice([1.3, 1.5, 1.6]):.2f}" if rng.random() < .3 else None
    return f"${p:.2f}", old


def prods(rng: random.Random, n: int, items: list[str] | None = None) -> list[dict]:
    its = items or rng.sample(ITEMS, n)
    out = []
    for f in its[:n]:
        pr, old = price(rng)
        out.append(dict(img=f, brand=rng.choice(BRANDS), name=nm(f, rng), price=pr, old=old, cat=crumb(f)[1]))
    return out


SHOE_IN = {"I005", "I013", "I122", "I141", "I153", "I160", "I226", "I293", "I303", "I310"}   # низ снят вместе с обувью


def boards(rng: random.Random, n: int, with_item: str | None = None) -> list[list]:
    """Доска образа по слотам [верх, низ, обувь, сумка, аксессуар]; with_item — вещь стоит в своём слоте.
    Вещи на экране не повторяются (кроме with_item): колоды тасуются, берутся по очереди."""
    slot = {"top": 0, "outer": 0, "bottom": 1, "shoes": 2, "bag": 3, "acc": 4}
    decks, lab = {}, {}
    cap = {"top": 1, "bottom": 2, "shoes": 2, "bag": 2, "acc": 2}     # почти одинаковые вещи (одно название) — не подряд

    def take(g: str) -> str:
        for _ in range(2):
            if not decks.get(g):
                decks[g] = [k for k in (BYG["top"] + BYG["outer"] if g == "top" else BYG[g]) if k != with_item]
                rng.shuffle(decks[g])
            while decks[g]:
                k = decks[g].pop()
                if lab.get(_LAB[k][1], 0) < cap[g]:
                    lab[_LAB[k][1]] = lab.get(_LAB[k][1], 0) + 1
                    return k
            cap[g] += 1
        return rng.choice(BYG[g] if g != "top" else BYG["top"] + BYG["outer"])

    out = []
    for _ in range(n):
        b = [take("top"), take("bottom"), take("shoes"), take("bag") if rng.random() < .85 else None,
             take("acc") if rng.random() < .8 else None]
        if with_item:
            b[slot[GROUP[with_item]]] = with_item
            if GROUP[with_item] == "shoes":
                while b[1] in SHOE_IN:
                    b[1] = take("bottom")
        if b[1] in SHOE_IN:
            b[2] = None                       # вторая пара обуви рядом с обутыми джинсами — фальшиво
        out.append(b)
    return out


def near_palette(pal: list[str], pool: list[str], k: int, rng: random.Random) -> list[str]:
    """Вещи, чей главный цвет ближе всего к палитре сезона (для «Best picks for your color type»)."""
    P = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in pal]

    def dist(it: str) -> float:
        c = colors(it)[0]
        x = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        return min(sum((a - b) ** 2 for a, b in zip(x, q)) for q in P)

    best = sorted(pool, key=dist)[:max(k + 3, k * 3 // 2)]
    rng.shuffle(best)
    return best[:k]


def found_items(rng: random.Random) -> list[str]:
    return [rng.choice(BYG[g]) for g in rng.choice([("bottom", "top", "shoes"), ("top", "bottom", "bag"), ("outer", "bottom", "shoes"),
                                                       ("shoes", "top", "bottom"), ("bag", "top", "bottom")])]


def wardrobe_items(rng: random.Random, n: int) -> list[str]:
    """Гардероб как у живого человека: в основном одежда и обувь, аксессуаров мало, одинаковых вещей не больше 2."""
    share = {"top": .26, "outer": .08, "bottom": .22, "shoes": .2, "bag": .14, "acc": .10}
    want = {g: max(1, round(n * w)) for g, w in share.items()}
    out, per = [], {}
    for g, k in want.items():
        pool = BYG[g][:]
        rng.shuffle(pool)
        for it in pool:
            if sum(GROUP[o] == g for o in out) >= k:
                break
            lab = _LAB[it][1]
            if per.get(lab, 0) >= 2:
                continue
            per[lab] = per.get(lab, 0) + 1
            out.append(it)
    rng.shuffle(out)
    while len(out) < n:
        it = rng.choice(ITEMS)
        if it not in out:
            out.append(it)
    return out[:n]


def data(kind: str, rng: random.Random, ctx: dict | None = None) -> dict:
    """ctx — общее для ролика (время, монеты, «я», выбранная вещь/фото), чтобы экраны цепочки сходились."""
    c = ctx or {}
    season, ca, cb = c.get("season") or rng.choice(SEASONS)
    base = dict(time=c.get("time", "9:41"), coins=c.get("coins", 480), bat=c.get("bat", .8), me=c.get("me", rng.choice(LOOKS)))
    occ = rng.sample(OCC, 5)
    if kind == "style":
        return {**base, "temp": rng.randint(9, 24), "stories": [(s, rng.choice(LOOKS)) for s in rng.sample(STORIES, 4)],
                "season": season, "ca": ca, "cb": cb, "body": rng.choice(BODY), "f1": rng.choice([k for k in HERO if GROUP[k] in ("top", "outer", "bottom")]), "f2": rng.choice(BYG["shoes"]),
                "f4": rng.choice(LOOKS), "pal": rng.sample(PAL[season], 15) + [PAL[season][0]], "boards": boards(rng, 9), "occ": occ}
    if kind == "wardrobe":
        return {**base, "items": wardrobe_items(rng, 3 * rng.randint(11, 15) - 1)}   # + ячейка «Add» = ровные ряды по 3
    if kind == "item":
        r = [("Color", rng.randint(1, 3)), ("Shape", rng.randint(2, 3)), ("Aesthetics", rng.randint(2, 3))]
        it = c.get("item") or rng.choice(HERO)
        iw, ih = fit(it, 265, 290)
        pairs = [k for k in ITEMS if GROUP[k] != GROUP[it] and not (GROUP[k] in ("top", "outer") and GROUP[it] in ("top", "outer"))]
        return {**base, "item": it, "iw": iw, "ih": ih, "pct": c.get("pct") or rng.choice(range(62, 97)),
                "ratings": r, "cat": crumb(it), "pairs": prods(rng, 4, rng.sample(pairs, 4)), "seasons": rng.sample(["Spring", "Summer", "Fall", "Winter"], rng.randint(1, 3)),
                "occ": occ[:4], "colors": colors(it)}
    if kind == "howto":
        it = c.get("item") or rng.choice(MAIN)
        return {**base, "item": it, "boards": boards(rng, rng.randint(5, 7), it), "occ": occ}
    if kind in ("analyzing", "searching"):
        an = kind == "analyzing"
        # Find Similar ищет по фото ОДНОЙ вещи: фото = вещь, найдено = она же (не образ с чужими вещами)
        it = c.setdefault("item", rng.choice(HERO))            # дальше (совпадения, вещь) — та же вещь
        if an:
            c.setdefault("photo", rng.choice(LOOKS))
        return {**base, "photo": c["photo"] if an else it, "title": "Analyzing" if an else "Searching...",
                "sub": "This may take 60 seconds or a bit more" if an else "Finding matches for",
                "steps": ANA_STEPS if an else SEARCH_STEPS, "done": 0, "p": 8, "found": None if an else [it]}
    if kind == "report":
        k = rng.randrange(3)
        return {**base, "photo": c.get("photo") or rng.choice(LOOKS), "pct": c.get("pct") or rng.choice(range(64, 96)),
                "ratings": [("Color", rng.randint(2, 3)), ("Shape", rng.randint(2, 3)), ("Aesthetics", rng.randint(1, 3)),
                            ("Outfit", rng.randint(2, 3))],
                "occ": occ[:3], "verdict": rng.choice(VERDICTS), "works": WORKS[k], "improve": IMPROVE[rng.randrange(3)],
                "prods": prods(rng, 4)}
    if kind == "matches":
        found = c.get("found") or [c.get("item") or rng.choice(MAIN)]
        f0 = found[0]
        same = [k for k in ITEMS if GROUP[k] == GROUP[f0] and k != f0]
        c0 = colors(f0)[0]

        def score(k: str) -> float:      # похожие: то же название и близкий цвет — выше
            ck = colors(k)[0]
            dc = sum((int(c0[i:i + 2], 16) - int(ck[i:i + 2], 16)) ** 2 for i in (1, 3, 5)) ** 0.5
            return dc + (0 if _LAB[k][1] == _LAB[f0][1] else 60) + rng.uniform(0, 25)

        same.sort(key=score)
        return {**base, "found": found, "prods": prods(rng, rng.choice([10, 12]), same[:12])}
    if kind == "palette":
        pal = PAL[season]
        return {**base, "season": season, "desc": {"Summer": "Cool, soft shades with gentle contrast suit you best. Go for colors that feel calm rather than loud.",
                         "Autumn": "Warm, earthy and muted shades bring out your glow. Think spice, olive and camel.",
                         "Winter": "Cool, deep and high-contrast shades suit you best. Clear jewel tones make your features pop.",
                         "Spring": "Warm, clear and light shades brighten your face. Go for fresh, sunny colors."}[season.split()[-1]], "pal": (lambda u: [(c, cname(c, u)) for c in pal[:15]])(set()),
                "prods": prods(rng, 6, near_palette(pal, BYG["top"] + BYG["outer"], 6, rng))}
    raise KeyError(kind)


class Renderer:
    def __init__(self) -> None:
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.br = self.pw.chromium.launch(channel="msedge")
        self.pg = self.br.new_page(viewport={"width": VW, "height": VH}, device_scale_factor=DSF)
        self.pg.goto((APP / "app.html").as_uri())

    def render(self, kind: str, d: dict) -> dict:
        k = "analyzing" if kind == "searching" else kind
        info = self.pg.evaluate("([k, d]) => render(k, d)", [k, d])
        out = {"bar": info["bar"], "taps": info["taps"], "bg": info.get("bg") or "#f4f4f4"}
        for part in ("top", "scroll", "bottom"):
            if info[part] < 1:
                out[part] = None
                continue
            png = self.pg.locator(f"#{part}").screenshot(omit_background=True, animations="disabled")
            a = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))
            if a.shape[1] != 1080:
                a = np.asarray(Image.fromarray(a).resize((1080, round(a.shape[0] * 1080 / a.shape[1])), Image.LANCZOS))
            out[part] = a
        return out

    def status(self, time: str, white: bool, bat: float) -> np.ndarray:
        """Строка состояния отдельным слоем (время в красной капсуле записи экрана) — поверх всего, не уезжает при переходах."""
        self.pg.evaluate("([t, w, b]) => statusOnly(t, w, b)", [time, white, bat])
        png = self.pg.locator("#top").screenshot(omit_background=True, animations="disabled")
        a = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))
        if a.shape[1] != 1080:
            a = np.asarray(Image.fromarray(a).resize((1080, round(a.shape[0] * 1080 / a.shape[1])), Image.LANCZOS))
        return a

    def close(self) -> None:
        self.br.close()
        self.pw.stop()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args()
    if a.preview:
        out = ROOT / "output" / "_work" / "2534" / "preview"
        out.mkdir(parents=True, exist_ok=True)
        rng = random.Random(1)
        R = Renderer()
        ctx = dict(time="2:21", coins=480, me=rng.choice(LOOKS))
        for kind in ["style", "wardrobe", "item", "howto", "analyzing", "searching", "report", "matches", "palette"]:
            d = data(kind, rng, ctx)
            if kind == "searching":
                d["done"], d["p"] = 2, 55
            if kind == "analyzing":
                d["done"], d["p"] = 1, 30
            L = R.render(kind, d)
            parts = [L[p] for p in ("top", "scroll") if L[p] is not None]
            full = np.concatenate(parts, 0)
            im = Image.fromarray(full)
            if L["bottom"] is not None:
                b = Image.fromarray(L["bottom"])
                im.alpha_composite(b, (0, min(full.shape[0], 1920) - b.height))
            im.convert("RGB").save(out / f"{kind}.png")
            print(kind, [None if L[p] is None else L[p].shape[0] for p in ("top", "scroll", "bottom")], L["bar"])
        R.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
