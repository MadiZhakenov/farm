"""POST-2707 Inspoy (30.12): карусель «5 outfits for running into your ex in your 30s», 200 каруселей TT, 6 слайдов 3:4.

Текст ТЗ дословно, переносы по смыслу. Кадры — из Flow (output/2707_flow/f<слайд>.jpg): одна девушка,
один коридор с зеркалом, меняется одежда (v1 на пинах с Pinterest отклонена: разные женщины, качество и вайб). Слайд 4 — платье в экране Inspoy
«Outfit Report» (рендер 2534, как в 2612) + подпись о пробном периоде.

  python build_2707_inspoy.py sheet             → output/_work/2707/qa/pool_<слот>.jpg — все образы с текстом
  python build_2707_inspoy.py test              → output/_work/2707/test (2 карусели)
  python build_2707_inspoy.py batch [--procs N] → output/2707_inspoy_carousel_200
"""
from __future__ import annotations

import core.qos  # noqa: F401
import json
import random
import shutil
import sys
import time
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

import build_2384_inspoy as B
from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
ID, N, SEED = "2707", 200, 27070
WORK = ROOT / "output" / "_work" / ID
DL = ROOT / "downloads" / ID
OUT = ROOT / "output" / f"{ID}_inspoy_carousel_{N}"
W, H = 1080, 1440
MAXW = 716                                                            # вместе с тенью: рамка x 180–900
sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

TEXT = {
    1: [["5 outfits for running into", "your ex in your 30s"], ["(he’s bringing the girl", "he told you not to worry about)"]],
    2: [["1. “oh hey,", "i didn't see you there”"]],
    3: [["2. the one his new girlfriend", "will screenshot"]],
    4: [["3. the dress", "he always said", "was “too much”"],
        ["i tried all 5 outfits on in Inspoy", "before deciding which one", "would ruin his evening 😭"],
        ["(btw if you’ve been meaning to try Inspoy,", "do it this month. they have a trial rn)"]],
    5: [["4. his mother still likes", "my pictures"]],
    6: [["5. the reason he’ll be", "checking my stories from", "a fake account tonight"]],
}
FLOW = ROOT / "output" / "2707_flow"
# ключ «f<слайд>» — обычный кадр, «m<слайд>» — зеркально (вся карусель целиком в одну сторону); (верх окна кропа, центр x, наезд)
WIN = {1: (.80, .47, 1.0), 2: (.5, .49, 1.0), 3: (.5, .50, 1.0), 5: (.5, .48, 1.0), 6: (.5, .48, 1.0)}
POOL: dict[int, dict[str, tuple]] = {n: {f"{k}{n}": (y, cx if k == "f" else 1 - cx, z) for k in "fm"} for n, (y, cx, z) in WIN.items()}
# слайд 4 — платье в экране Inspoy: 6 чуть разных окон × 2 стороны
POOL[4] = {f"{k}4_{i}": (y, .48 if k == "f" else .52, z) for k in "fm"
           for i, (y, z) in enumerate(((.80, 1.0), (.72, 1.0), (.84, 1.015), (.78, 1.015), (.82, 1.03), (.76, 1.03)))}
APP_TOP = 176                                                         # низ шапки экрана Inspoy (фото начинается здесь)


@lru_cache(None)
def src(key: str) -> Path:
    return FLOW / f"f{key[1]}.jpg"


@lru_cache(60)
def load(key: str) -> Image.Image:
    im = Image.open(src(key)).convert("RGB")
    return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if key[0] == "m" else im


def crop(key: str, slot: int, size: tuple[int, int], rng: random.Random | None) -> Image.Image:
    im = load(key)
    y, cx, z = POOL[slot][key]
    w, h = size
    if rng:
        z *= rng.uniform(1.0, 1.06)
        y, cx = min(1, max(0, y + rng.uniform(-.06, .06))), cx + rng.uniform(-.012, .012)
    cw = min(im.width, im.height * w / h) / z
    ch = cw * h / w
    x0 = min(max(0, im.width * cx - cw / 2), im.width - cw)
    y0 = (im.height - ch) * y
    out = im.resize((w, h), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))
    if rng:
        for e in (ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color):
            out = e(out).enhance(rng.uniform(0.97, 1.03))
    return out


@lru_cache(400)
def layer(lines: tuple[str, ...], px: int):
    while True:
        lay = B.text_layer(list(lines), px)
        bb = lay.getchannel("A").getbbox()
        if bb[2] - bb[0] <= MAXW:
            return lay, bb
        px -= 2


def put(img: Image.Image, lines: list[str], px: int, top: int | None = None, bottom: int | None = None) -> tuple:
    lay, bb = layer(tuple(lines), px)
    x = round(W / 2 - (bb[0] + bb[2]) / 2)
    y = top - bb[1] if top is not None else bottom - bb[3]
    box = (x + bb[0], y + bb[1], x + bb[2], y + bb[3])
    bad = check_box(W, H, box)
    assert not bad, (lines, box, bad)
    img.alpha_composite(lay, (x, y))
    return box


# ── слайд 4: платье в экране Inspoy ─────────────────────────────────────────────────────────────────────
def app_file(key: str) -> Path:
    return WORK / "app" / f"{key.replace('/', '_')}.png"


def make_apps() -> None:
    """Экран Outfit Report с каждым платьем (Playwright, один процесс). Фото кладётся в looks под своим именем и потом убирается."""
    import screens_2534 as SC
    todo = [k for k in POOL[4] if not app_file(k).exists()]
    if not todo:
        return
    rd = SC.Renderer()
    try:
        for i, k in enumerate(todo):
            look = SC.APP / "looks" / f"P2707_{k.replace('/', '_')}.jpg"
            crop(k, 4, (1080, 1280), None).save(look, quality=96)
            pct = 88 + i % 9
            d = SC.data("report", random.Random(i), dict(time="7:42", coins=480, photo=look.stem, pct=pct))
            L = rd.render("report", d)
            full = np.concatenate([L[p] for p in ("top", "scroll") if L[p] is not None], 0)
            app_file(k).parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(full).convert("RGB").crop((0, 100, W, 100 + H)).save(app_file(k))   # без строки состояния — платью больше места
            look.unlink()
    finally:
        rd.close()


def slide(n: int, key: str, seed: int | None) -> Image.Image:
    rng = random.Random(seed * 31 + n) if seed is not None else None
    if n == 4:
        img = Image.open(app_file(key)).convert("RGBA")
        b1 = put(img, TEXT[4][0], 50, top=194)
        b3 = put(img, TEXT[4][2], 40, bottom=1118)
        b2 = put(img, TEXT[4][1], 48, bottom=b3[1] - 24)
        assert b2[1] - b1[3] > 200
        return img.convert("RGB")
    img = crop(key, n, (W, H), rng).convert("RGBA")
    if n == 1:
        put(img, TEXT[1][0], 58, top=98)
        put(img, TEXT[1][1], 48, bottom=1112)
    else:
        put(img, TEXT[n][0], 56, top=98)                               # над головой: наряд виден целиком
    return img.convert("RGB")


def plan() -> list[dict]:
    rng, out = random.Random(SEED), []
    for i in range(1, N + 1):
        k = "fm"[(i - 1) % 2]
        pk = {n: f"{k}{n}" for n in WIN} | {4: f"{k}4_{(i - 1) // 2 % 6}"}
        out.append(dict(i=i, picks=pk, seed=rng.randrange(1 << 30)))
    return out


def carousel(j: dict, dest: Path, i: int) -> str:
    dest.mkdir(parents=True, exist_ok=True)
    if (dest / f"sort_1_{i}_{ID}.jpg").exists():
        return ""
    for n in (2, 3, 4, 5, 6, 1):
        p = dest / f"sort_{n}_{i}_{ID}.jpg"
        tmp = p.with_name(p.stem + ".part.jpg")
        slide(n, j["picks"][n], j["seed"]).save(tmp, quality=94, subsampling=0)
        tmp.replace(p)
    return ""


def _one(j: dict) -> str:
    try:
        return carousel(j, OUT, j["i"])
    except Exception as e:  # noqa: BLE001
        return f"{j['i']}: {type(e).__name__}: {str(e)[-300:]}"


def sheet() -> None:
    q = WORK / "qa"
    q.mkdir(parents=True, exist_ok=True)
    for n in POOL:
        ks = list(POOL[n])
        S = Image.new("RGB", (min(4, len(ks)) * 400, -(-len(ks) // 4) * 548), "white")
        d = ImageDraw.Draw(S)
        for i, k in enumerate(ks):
            im = slide(n, k, None).resize((396, 528), Image.Resampling.LANCZOS)
            S.paste(im, (i % 4 * 400, i // 4 * 548))
            d.text((i % 4 * 400 + 4, i // 4 * 548 + 530), f"{k} {load(k).size}", fill="black")
        S.save(q / f"pool_{n}.jpg", quality=88)


def prog(done: int, total: int) -> None:
    p = ROOT / "output/_work/_qa_progress" / f"{ID}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(stage=f"POST-{ID} Инспой: карусели", done=done, total=total), ensure_ascii=False), encoding="utf-8")


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    procs = int(sys.argv[sys.argv.index("--procs") + 1]) if "--procs" in sys.argv else 12
    t0 = time.time()
    make_apps()
    if mode == "sheet":
        sheet()
        return 0
    pl = plan()
    if mode == "test":
        d = WORK / "test"
        for q, j in enumerate(pl[:2], 1):
            shutil.rmtree(d / f"carousel_{q}", ignore_errors=True)
            carousel(j, d / f"carousel_{q}", q)
        print(f"тесты за {time.time() - t0:.0f} с")
        return 0
    errs = []
    with Pool(procs) as pool:
        for q, e in enumerate(pool.imap_unordered(_one, pl, chunksize=1), 1):
            if e:
                errs.append(e)
                print("ошибка", e)
            if q % 20 == 0 or q == N:
                prog(q, N)
    print("ГОТОВО" if not errs else f"ОШИБОК {len(errs)}", f"{time.time() - t0:.0f} с")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
