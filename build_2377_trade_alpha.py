"""POST-2377 Trade Alpha «Top 5 traders of all time» — карусель 6 слайдов 3:4 (1080×1440).

s1 старый торговый зал + «Top 5 traders of all time»; s2–s4 №5, №4, №3 — портрет + «Имя — факт»;
s5 №2 — скрин трейдера из Alpha + «The guy I'm copy trading on Alpha right now»; s6 №1 — портрет.
3 состава A/B/C (A — раскадровка клиента дословно; B, C — согласованы юзером 16.12). Уникальность — разные фото трейдеров
(скрины приложения и текст не меняются). Скрин №2 — только верх профиля (без «Long 40×» внизу), сверху/снизу чёрное.
Промокод STONKS (юзер 16.12). №2 — @alexuptop: ТЗ требует только присланные скрины, ИИ-скрин Тима не делаем.
  python build_2377_trade_alpha.py --test           → output/2377_test/<A|B|C>/1..6.jpg + review.html
"""
from __future__ import annotations

import argparse
import math
import subprocess
from concurrent.futures import ProcessPoolExecutor
import functools
import html
import random
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from build_2381_trade_alpha import H, W, cover, stroke_text  # noqa: E402

WEB = ROOT / "downloads" / "2377" / "web"
COM = ROOT / "downloads" / "2377" / "photos"
SHOT = ROOT / "downloads" / "2377" / "shot" / "x"
CODE = "STONKS"                             # промокод (юзер 16.12)
TWO_NAME = "alexuptop"                      # №2 = присланный скрин @alexuptop (юзер 16.12: «пусть алекс»), не Тим
TWO_SHOT = "Trader profile.png"
HOOK = "Top 5 traders of all time"
TWO = "The guy I'm copy trading\non Alpha right now"

# (номер, текст с переносами по смыслу, ключ фото)
LINEUPS = {
    "A": [(5, "Bill Ackman — Turned\na $27M hedge into $2.6B\nin March 2020", "ackman"),
          (4, "Michael Burry — Bet against\nhousing before 2008.\nThe Big Short is about him", "burry"),
          (3, "John Paulson — His fund\nmade ~$15B betting against\nsubprime in 2007.", "paulson"),
          (1, "Jesse Livermore —\nReportedly made $100M\nshorting the 1929 crash.", "livermore")],
    "B": [(5, "Paul Tudor Jones —\nCalled the 1987 crash\nbefore it happened", "ptj"),
          (4, "Stanley Druckenmiller —\n30 years without\na single losing year", "druck"),
          (3, "Jim Simons — A math\nprofessor who built\nthe Medallion fund", "simons"),
          (1, "George Soros —\nBroke the Bank of England\nin 1992", "soros")],
    "C": [(5, "Nicolas Darvas —\nA dancer who learned\nto trade while on tour", "darvas"),
          (4, "Richard Dennis —\nTaught total beginners\nto trade: the Turtles", "dennis"),
          (3, "Ed Seykota — Pioneered\ncomputer trend trading\nin the 1970s", "seykota"),
          (1, "Ray Dalio — Built\nBridgewater, the world's\nlargest hedge fund", "dalio")],
}
W2 = ROOT / "downloads" / "2377" / "web2"
# фото по трейдерам (отобраны вручную 16.12: один человек, без надписей/логотипов на пол-кадра, не рисунки)
PHOTOS = {
    "floor": [WEB / "floor_1.jpg", WEB / "floor_2.jpg", WEB / "floor_3.jpg", WEB / "floor_4.jpg",
              W2 / "floor_a.jpg", W2 / "floor_b.jpg", W2 / "floor_d.jpg", W2 / "floor_f.jpg"],
    "ackman": [WEB / "ackman_1.jpg", WEB / "ackman_3.jpg", W2 / "ackman_b.jpg", W2 / "ackman_g.jpg", W2 / "ackman_h.jpg",
               W2 / "ackman_c.jpg", COM / "ackman" / "ackman_01.jpg", COM / "ackman" / "ackman_03.jpg"],
    "burry": [W2 / "burry_a.jpg", W2 / "burry_d.jpg", W2 / "burry_h.jpg"],
    "paulson": [WEB / "paulson_2.jpg", WEB / "paulson_3.jpg", W2 / "paulson_a.jpg", W2 / "paulson_b.jpg",
                W2 / "paulson_c.jpg", W2 / "paulson_d.jpg"],
    "livermore": [WEB / "livermore_2.jpg", W2 / "livermore_b.jpg", W2 / "livermore_a.jpg"],
    "ptj": [WEB / "ptj_2.jpg", WEB / "ptj_3.jpg", W2 / "ptj_a.jpg", W2 / "ptj_h.jpg", W2 / "ptj_c.jpg"],
    "druck": [WEB / "druck_1.jpg", WEB / "druck_2.jpg", W2 / "druck_c.jpg", W2 / "druck_d.jpg", W2 / "druck_e.jpg",
              W2 / "druck_h.jpg", W2 / "druck_f.jpg"],
    "simons": [WEB / "simons_1.jpg", W2 / "simons_a.jpg", W2 / "simons_c.jpg", W2 / "simons_d.jpg"],
    "soros": [W2 / "soros_a.jpg", W2 / "soros_b.jpg", W2 / "soros_d.jpg", W2 / "soros_f.jpg", W2 / "soros_g.jpg",
              COM / "soros" / "soros_05.jpg", COM / "soros" / "soros_01.jpg"],
    "darvas": [WEB / "darvas_1.jpg", W2 / "darvas_c.jpg"],
    "dennis": [WEB / "dennis_1.jpg", W2 / "dennis_d.jpg"],
    "seykota": [WEB / "seykota_2.jpg", W2 / "seykota_b.jpg"],
    "dalio": [WEB / "dalio_2.jpg", W2 / "dalio_a.jpg", W2 / "dalio_b.jpg", W2 / "dalio_c.jpg", W2 / "dalio_d.jpg",
              W2 / "dalio_e.jpg", W2 / "dalio_f.jpg", W2 / "dalio_g.jpg"],
}
FLIP = {"darvas", "dennis", "seykota", "livermore", "burry"}   # мало фото → в партии зеркалим (в кадре нет надписей)
FRAMING = ROOT / "output" / "_work" / "2377" / "framing.json"
OVERRIDE: dict[str, tuple[float, float, float, float]] = {"burry_h.jpg": (0.5, 1.0, 1.3, 0.5)}   # имя файла → (cx, cy, z, низ лица 0..1) вручную


@functools.lru_cache(maxsize=None)
def _framing() -> dict:
    import json
    return json.loads(FRAMING.read_text(encoding="utf-8")) if FRAMING.exists() else {}


def detect_frame(f: Path) -> tuple[float, float, float, float, bool]:
    """Кадр 3:4 по лицу: лицо по центру по x, центр лица на 27 % высоты, лицо ~25 % высоты (зум ≤ 1,45).
    → (cx, cy, z, низ лица в долях кадра, нашли ли лицо)."""
    import cv2
    import numpy as np
    im = Image.open(f).convert("RGB")
    w, h = im.size
    k = min(1.0, 1400 / max(w, h))
    g = cv2.cvtColor(np.asarray(im.resize((round(w * k), round(h * k)))), cv2.COLOR_RGB2GRAY)
    g = cv2.equalizeHist(g)
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    fs = casc.detectMultiScale(g, 1.08, 6, minSize=(max(24, int(min(g.shape) * 0.06)),) * 2)
    if len(fs) == 0:
        return 0.5, 0.25, 1.0, 0.45, False
    x, y, fw, fh = (v / k for v in max(fs, key=lambda r: r[2] * r[3]))
    fx, fy = x + fw / 2, y + fh / 2
    s0 = max(W / w, H / h)
    z = min(1.45, max(1.0, 0.25 * H / (fh * s0)))
    s = s0 * z
    sw, sh = w * s, h * s
    x0 = min(max(fx * s - W / 2, 0), sw - W)
    y0 = min(max(fy * s - 0.27 * H, 0), sh - H)
    cx = x0 / (sw - W) if sw - W > 1 else 0.5
    cy = y0 / (sh - H) if sh - H > 1 else 0.5
    chin = ((y + fh) * s - y0) / H
    return round(cx, 3), round(cy, 3), round(z, 3), round(chin, 3), True


def frame_of(f: Path) -> tuple[float, float, float, float]:
    if f.name in OVERRIDE:
        return OVERRIDE[f.name]
    fr = _framing().get(f.name)
    if fr is None:
        fr = detect_frame(f)[:4]
    return tuple(fr)


def photo(key: str, rng: random.Random, k: int = 0, batch: bool = False) -> tuple[Image.Image, int]:
    """→ (слайд 1080×1440, центр текста по y): текст под подбородком, в рамке 6–78 %."""
    fs = PHOTOS[key]
    f = rng.choice(fs) if batch else fs[k % len(fs)]
    im = Image.open(f)
    if key == "floor":
        im = im.convert("L").convert("RGB")
        return cover(im, rng.uniform(1.0, 1.12), rng.uniform(0.3, 0.7), rng.uniform(0.3, 0.7)).convert("RGBA"), 0
    cx, cy, z, chin = frame_of(f)
    if batch and key in FLIP and rng.random() < 0.5:
        im, cx = im.transpose(Image.FLIP_LEFT_RIGHT), 1 - cx
    j = rng.uniform(1.0, 1.06) if batch else 1.0
    z2 = z * j
    assert z2 <= 1.6, (f.name, z2)  # карусели: зум ≤ 1,6
    if batch:
        cx = min(1, max(0, cx + rng.uniform(-0.06, 0.06)))
        cy = min(1, max(0, cy + rng.uniform(-0.04, 0.04)))
    im = cover(im, z2, cx, cy).convert("RGBA")
    tcy = int(min(0.645 * H, max(0.56 * H, chin * H + 230)))
    return im, tcy


@functools.lru_cache(maxsize=None)
def two_shot() -> Image.Image:
    """Окно 3:4 из скрина профиля: от аватара до плиток Performance (как в раскадровке); «Long N×» ниже — за кадром."""
    im = Image.open(SHOT / TWO_SHOT).convert("RGB")
    top = round(im.height * 0.118)
    h = round(im.width * H / W)
    return im.crop((0, top, im.width, top + h)).resize((W, H), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def dim_band(cy: int) -> Image.Image:
    from PIL import ImageDraw, ImageFilter
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle((120, cy - 250, W - 120, cy + 250), 120, fill=200)
    m = m.filter(ImageFilter.GaussianBlur(70))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.putalpha(m)
    return out


def make(lineup: str, k: int = 0, seed: int = 23770, batch: bool = False) -> list[Image.Image]:
    rng = random.Random(seed + k)
    sl = []
    im, _ = photo("floor", rng, k, batch)
    stroke_text(im, [(HOOK, 64)], cy=int(H * rng.uniform(0.27, 0.33)))
    sl.append(im)
    rows = LINEUPS[lineup]
    for num, txt, key in rows[:3]:
        im, tcy = photo(key, rng, k, batch)
        stroke_text(im, [(str(num), 136), (txt, 58)], cy=tcy, gap=8)
        sl.append(im)
    im = two_shot().convert("RGBA")
    im.alpha_composite(dim_band(int(H * 0.6)))          # мягкое затемнение под текстом: читается поверх цифр приложения
    stroke_text(im, [("2", 136), (f"{TWO_NAME}\n{TWO}", 58), (f"code {CODE}", 58)], cy=int(H * 0.6), gap=8)
    sl.append(im)
    num, txt, key = rows[3]
    im, tcy = photo(key, rng, k, batch)
    stroke_text(im, [(str(num), 136), (txt, 58)], cy=tcy, gap=8)
    sl.append(im)
    return sl


def qa_framing() -> Path:
    """Все фото: найти лицо, сохранить кадр в framing.json, лист проверки с текстом (рамка 180–900 × 6–78 %)."""
    import json
    from PIL import ImageDraw
    fr, items = {}, []
    for key, fs in PHOTOS.items():
        if key == "floor":
            continue
        txt = next(t for lu in LINEUPS.values() for n, t, kk in lu if kk == key)
        for f in fs:
            cx, cy, z, chin, ok = detect_frame(f)
            if f.name in OVERRIDE:
                cx, cy, z, chin = OVERRIDE[f.name]
            fr[f.name] = [cx, cy, z, chin]
            im = cover(Image.open(f), z, cx, cy).convert("RGBA")
            stroke_text(im, [("4", 136), (txt, 58)], cy=int(min(0.645 * H, max(0.56 * H, chin * H + 230))), gap=8)
            d = ImageDraw.Draw(im)
            d.rectangle((180, int(H * .06), 900, int(H * .78)), outline=(255, 0, 0), width=4)
            d.text((10, 10), f"{f.name} z{z} {'лицо' if ok else 'НЕТ ЛИЦА'}", fill="yellow" if ok else "red",
                   font=__import__("build_2381_trade_alpha").font(30), stroke_width=2, stroke_fill="black")
            items.append(im.convert("RGB").resize((270, 360)))
    FRAMING.write_text(json.dumps(fr, indent=1), encoding="utf-8")
    cols = 10
    S = Image.new("RGB", (cols * 274, ((len(items) + cols - 1) // cols) * 364), "white")
    for i, t in enumerate(items):
        S.paste(t, ((i % cols) * 274, (i // cols) * 364))
    out = FRAMING.with_name("framing_qa.jpg")
    S.save(out, quality=86)
    return out


def _job(args) -> int:
    n, dest = args
    for i, im in enumerate(make("ABC"[n % 3], n, batch=True), 1):
        im.convert("RGB").save(Path(dest) / f"sort_{i}_{n}_2377.jpg", quality=94)
    return n


def _ok(f: Path) -> bool:
    """файл есть и полностью раскодируется, 1080×1440."""
    try:
        with Image.open(f) as im:
            im.load()
            return im.size == (W, H)
    except Exception:
        return False


def run_batch(total: int, per: int = 500, jobs: int = 12, pub: bool = False) -> list[Path]:
    """total каруселей (A/B/C по кругу) → raw по 500 → output/<имя папки>. 2377 — БЕЗ PUB (юзер 16.12: «сделай без PUB, именно этот»)."""
    names = [f"2377_tradealpha_{CODE}_TT_carousel_{min(per, total - p * per)}_p{p + 1}" for p in range(math.ceil(total / per))]
    raws, tasks = [], []
    for p, name in enumerate(names):
        raw = ROOT / "output" / "_work" / "2377" / f"raw_{name}"
        raw.mkdir(parents=True, exist_ok=True)
        raws.append(raw)
        for n in range(p * per + 1, min(total, (p + 1) * per) + 1):
            if not all(_ok(raw / f"sort_{i}_{n}_2377.jpg") for i in range(1, 7)):
                tasks.append((n, str(raw)))
    print("собрать:", len(tasks), flush=True)
    with ProcessPoolExecutor(jobs) as ex:
        for i, _ in enumerate(ex.map(_job, tasks, chunksize=4), 1):
            if i % 100 == 0:
                print(f"  {i}/{len(tasks)}", flush=True)
    outs = []
    for raw, name in zip(raws, names):
        dest = ROOT / "output" / name
        if pub:
            subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
        else:
            import shutil
            dest.mkdir(parents=True, exist_ok=True)
            for f in raw.glob("sort_*_2377.jpg"):
                shutil.copy2(f, dest / f.name)
            subprocess.run([sys.executable, str(ROOT / "strip_jpeg_meta.py"), str(dest)], check=True)
        bad = [f.name for f in dest.glob("*.jpg") if not _ok(f)]
        assert not bad and len(list(dest.glob("*.jpg"))) == 6 * min(per, total - names.index(name) * per), (name, bad[:5])
        outs.append(dest)
    return outs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    a = ap.parse_args()
    if a.qa:
        print(qa_framing())
    if a.batch:
        print(run_batch(a.batch))
    if a.test:
        base = ROOT / "output" / "2377_test"
        rows = []
        for i, lu in enumerate("ABC"):
            d = base / lu
            d.mkdir(parents=True, exist_ok=True)
            ps = []
            for j, im in enumerate(make(lu, i), 1):
                p = d / f"{j}.jpg"
                im.convert("RGB").save(p, quality=93)
                ps.append(p)
            rows.append((lu, ps))
        cards = "".join(f'<h2>Состав {lu}</h2><div class="car">' + "".join(
            f'<img src="{html.escape(p.relative_to(base).as_posix())}">' for p in ps) + "</div>" for lu, ps in rows)
        (base / "review.html").write_text(
            '<!doctype html><meta charset="utf-8"><title>2377 тесты</title><style>body{font:15px system-ui;margin:16px;'
            'background:#f4f4f2}.car{display:flex;gap:8px;overflow-x:auto}.car img{width:260px;border-radius:8px}'
            '.n{max-width:1100px;color:#444}</style><h1>POST-2377 Trade Alpha «Top 5 traders of all time» — тесты</h1>'
            '<p class="n">6 слайдов 3:4. Состав A — текст раскадровки дословно; B и C — составы, которые вы одобрили. '
            '№2 — присланный скрин @alexuptop без изменений, только верх профиля — без «Long 40×». '
            'Промокод STONKS. В партии фото трейдеров разные в каждой карусели.</p>' + cards,
            encoding="utf-8")
        print(base / "review.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
