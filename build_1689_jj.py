#!/usr/bin/env python3
"""
1689 June's Journey — уникализация нашей карусели JJ5 v2 «Signs I'm becoming a grandma before my time.»
(TikTok @sinclair.becca6934 7708770962027728158, реф: downloads/refs_1661_1689/1689_s1…s6.jpg).
ТЗ дословно: «уникалим … меняем лицо на первом кадре и делаем белую плашку; 1000 тт по 250 в папке».

- 6 слайдов 3:4 1080×1440, тексты v2 дословно (build_jj5_carousels.VERS["v2"]), переносы как там.
- Слайд 1: новые шок-селфи героини (downloads/1631/flow/P06F, 8 шт., по кругу поровну), заголовок — чёрный TikTok Sans
  на белых плашках TikTok (строки «лесенкой» со скруглением) + мягкая тень плашки (окно над головой белое — иначе плашку
  не видно); плашка целиком в рамке каруселей (x 180–900, y 6–78 %) и выше макушки (макушка измерена на каждом фото).
- Слайды 2–6 — как в JJ5/1631: белый TikTok Sans с чёрной обводкой сверху, фото downloads/1631/flow/P07–P10, P17;
  главный предмет (рука/сумка/тесто/цветок/книга/экран телефона) кадр не поднимает под подпись.
- Уникальность каждого слайда: кадр (зум 1.0–1.3 + сдвиг), свет/тёплость/насыщенность, волны света JJ5, зерно,
  мягкое знаковое поле света ±3–4 % по сетке отпечатка 16×17 (как 1685); у слайда 1 ещё размер/место плашки.
- Приём по слайдам (как build_1685_carousels, но пересобирается только не прошедший слайд): отпечаток dHash 16×17
  (+ зеркало) не ближе 40 бит ни к одному слайду сданных JJ5-каруселей (1631_junes_journey_TT_200,
  junes_journey_5_v1/v2/v3_50), ни к уже принятым слайдам этой партии.
- Только процессор (видеокарта занята партией видео).

  python build_1689_jj.py --test 6                 → output/_work/1689/test + test_qa.jpg
  python build_1689_jj.py -n 1000 --jobs 6         → output/1689_junes_journey_TT_250_p1..p4/sort_<слайд>_<n>_1689.jpg
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time
import types
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
# build_jj5_carousels тянет build_jj4 (ffmpeg/видеокарта) только ради пула скриншотов игры; в v2 его нет — заглушка
sys.modules.setdefault("build_jj4", types.SimpleNamespace(POOL=[]))
import build_jj5_carousels as C  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = 1689
W, H = C.W, C.H
X0, X1, Y0, Y1 = C.X0, C.X1, C.Y0, C.Y1
FLOW = ROOT / "downloads" / "1631" / "flow"
C.FLOW = FLOW
WORK = ROOT / "output" / "_work" / "1689"
OLD_DIRS = [ROOT / "output" / d for d in ("1631_junes_journey_TT_200", "junes_journey_5_v1_50",
                                          "junes_journey_5_v2_50", "junes_journey_5_v3_50")]
THR = 40
NSL = 6
LINES = C.VERS["v2"]
SLOTS = C.PHOTO["v2"]                                   # P06F, P07, P08, P09, P10, P17
F_TXT = C.F_TITLE                                       # TikTok Sans SemiBold
# макушка (верх волос) на каждом шок-селфи P06F, доля высоты (замер по сетке 1 %, с запасом 0.5 %)
HEAD_TOP = {"P06F_n37": 0.275, "P06F_n38": 0.285, "P06F_n39": 0.285, "P06F_n40": 0.29,
            "P06F_n41": 0.30, "P06F_n42": 0.29, "P06F_n43": 0.275, "P06F_n44": 0.285}
HEAD_GAP = 30                                           # плашка не ближе 30 px к макушке
# верх главного предмета на фото (доля высоты) → в карусели не выше 0.24 H (низ подписи ≈ 0.20 H)
OBJ_TOP = {"P07": 0.35, "P08": 0.37, "P09": 0.40, "P10": 0.40, "P17": C.PHONE_TOP["P17"][0]}
OBJ_MIN = 0.24
MAX_TRIES = 400


def out_dir(n: int) -> Path:
    return ROOT / "output" / f"{ID}_junes_journey_TT_250_p{(n - 1) // 250 + 1}"


def variants(slot: str) -> list[Path]:
    return sorted((FLOW / slot).glob("*.jpg"))


def prog(stage: str, done: int, total: int) -> None:
    p = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict(stage=stage, done=done, total=total), ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# ---------------- отпечатки ----------------
def hash_img(im: Image.Image) -> np.ndarray:
    """dHash 16×17 (как build_1685) → (2, 256) 0/1: прямой и зеркальный."""
    g = np.asarray(im.convert("L").resize((17, 16), Image.Resampling.BOX), np.int16)
    h = (g[:, 1:] > g[:, :-1]).reshape(-1)
    m = (g[:, ::-1][:, 1:] > g[:, ::-1][:, :-1]).reshape(-1)
    return np.stack([h, m]).astype(np.uint8)


def _hash_file(f: Path) -> np.ndarray:
    return hash_img(Image.open(f))[0]


def old_bank() -> tuple[np.ndarray, list[str]]:
    dirs = [d for d in OLD_DIRS if d.is_dir()]
    files = [f for d in dirs for f in sorted(d.rglob("*.jpg"))]
    cache = WORK / "old_slides.npy"
    if cache.exists():
        a = np.load(cache)
        if len(a) == len(files):
            return a, [d.name for d in dirs]
    with ThreadPoolExecutor(8) as ex:
        a = np.array(list(ex.map(_hash_file, files)), np.uint8)
    WORK.mkdir(parents=True, exist_ok=True)
    np.save(cache, a)
    return a, [d.name for d in dirs]


# ---------------- слой текста ----------------
def plate_block(lines: list[str], px: int, padk: float, rk: float) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Чёрный TikTok-текст на белых плашках строк, слитых «лесенкой» со скруглением (как фон текста в TikTok),
    + мягкая тень плашки. Возвращает RGBA и рамку самой плашки (без тени) в координатах картинки."""
    f = C.font(F_TXT, px)
    adv = round(1.24 * px)
    pad, r, ev = round(padk * px), max(6, round(rk * px)), round(0.09 * px)
    cap = -f.getbbox("H", anchor="ls")[1]
    widths = [f.getlength(s) for s in lines]
    cw = int(max(widths) + 2 * pad + 4 * r)
    ch = adv * len(lines) + 2 * ev + 4 * r
    mask = np.zeros((ch, cw), np.uint8)
    for k, w in enumerate(widths):
        x0 = int(round((cw - w) / 2 - pad))
        y0 = 2 * r + k * adv + (0 if k == 0 else ev)
        y1 = 2 * r + (k + 1) * adv + (2 * ev if k == len(lines) - 1 else ev)
        mask[y0:y1, x0:x0 + int(round(w + 2 * pad))] = 255
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kern), cv2.MORPH_OPEN, kern)
    img = Image.new("RGBA", (cw, ch), (255, 255, 255, 0))
    img.putalpha(Image.fromarray(mask))
    d = ImageDraw.Draw(img)
    for k, (s, w) in enumerate(zip(lines, widths)):
        base = 2 * r + ev + k * adv + adv / 2 + cap / 2
        d.text(((cw - w) / 2, base), s, font=f, anchor="ls", fill=(0, 0, 0, 255))
    bb = img.getchannel("A").point(lambda v: 255 if v > 96 else 0).getbbox()
    sh = add_shadow(img, blur=8, opacity=0.30, offset=(0, 4), grow=1, pad=20)
    return sh, (bb[0] + 20, bb[1] + 20, bb[2] + 20, bb[3] + 20)


def caption(lines: list[str], px: int) -> Image.Image:
    return C.text_block(lines, F_TXT, C.fit_px(lines, F_TXT, px), (255, 255, 255, 255), 1.18, False)


# ---------------- кадр ----------------
def light_field(seed: int, size: tuple[int, int]) -> np.ndarray:
    """Мягкое знаковое поле ±3–4.2 % (как build_1685): клетки сетки отпечатка 16×17 + волна; одно и то же поле
    в любом размере (прикидка в 1/4 и итоговый кадр)."""
    rng = random.Random(seed)
    cells = np.array([[rng.uniform(-1, 1) for _ in range(17)] for _ in range(16)], np.float32)
    f = np.asarray(Image.fromarray(cells, "F").resize(size, Image.Resampling.BICUBIC), np.float32)
    xs = np.linspace(0, 1, size[0], dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, size[1], dtype=np.float32)[:, None]
    wave = np.sin(2 * np.pi * rng.uniform(0.8, 2.0) * xs + ys * rng.uniform(-4, 4) + rng.uniform(0, 6.28))
    return np.clip(0.7 * f + 0.3 * wave, -1, 1) * rng.uniform(0.03, 0.042) * 255


def fy_max(t: float, need: float, z: float) -> float:
    """Наибольший сдвиг кадра вниз fy, при котором точка t·H фото остаётся не выше need (px) в карусели."""
    if z <= 1.0001:
        return 1.0
    return float(np.clip((t * H - need / z) / (H - H / z), 0.0, 1.0))


_SRC: dict = {}


def src_img(p: str) -> Image.Image:
    if p not in _SRC:
        from PIL import ImageOps
        _SRC[p] = ImageOps.fit(Image.open(p).convert("RGB"), (W, H), Image.Resampling.LANCZOS)
    return _SRC[p]


_LAYER: dict = {}


def layer(key: tuple) -> tuple[Image.Image, Image.Image, tuple[int, int, int, int]]:
    """Слой текста (полный, в 1/4, рамка непрозрачного) — кэш: плашка ('p', px, padk, rk) или подпись ('c', k, px)."""
    if key not in _LAYER:
        if key[0] == "p":
            im, bb = plate_block(LINES[0], key[1], key[2], key[3])
        else:
            im = caption(LINES[key[1]], key[2])
            bb = im.getchannel("A").point(lambda v: 255 if v > 96 else 0).getbbox()
        _LAYER[key] = (im, im.resize((max(1, im.width // 4), max(1, im.height // 4)), Image.Resampling.BOX), bb)
    return _LAYER[key]


def make_params(n: int, k: int, att: int, rng: random.Random) -> dict:
    """Все случайные решения слайда (кадр, свет, цвет, место/размер текста)."""
    slot = SLOTS[k]
    vs = variants(slot)
    # фото по кругу: слайд 1 — 8 лиц строго поровну (лицо не меняется и при пересборке); остальные — свой шаг
    # у слайда, после 6 неудач — любое
    var = (n - 1) % len(vs) if k == 0 else (n * (k + 1) + k + n // 4) % len(vs)
    if k and att >= 6:
        var = rng.randrange(len(vs))
    src = vs[var]
    pr = dict(var=var, z=round(rng.uniform(1.0, 1.3), 3), fx=round(rng.random(), 3), br=round(rng.uniform(0.95, 1.05), 3),
              warm=round(rng.uniform(-0.035, 0.035), 3), shade=rng.randrange(1 << 30), grain=rng.randrange(1 << 30))
    P = dict(src=str(src), pr=pr, sat=rng.uniform(0.9, 1.1), lf=rng.randrange(1 << 30), k=k)
    if k == 0:
        px = rng.randint(60, 67)
        padk, rk = round(rng.uniform(0.36, 0.46), 2), round(rng.uniform(0.24, 0.32), 2)
        while True:
            _im, _sm, bb = layer(("p", px, padk, rk))
            if bb[2] - bb[0] <= (X1 - X0) - 30 or px <= 44:
                break
            px -= 1
        ph = bb[3] - bb[1]
        t = HEAD_TOP[src.stem]
        need = Y0 + 6 + ph + HEAD_GAP                    # макушка не выше низа плашки + зазор
        pr["fy"] = round(rng.uniform(0, fy_max(t, need, pr["z"])), 3)
        head = (t * H - (H - H / pr["z"]) * pr["fy"]) * pr["z"]
        room = head - HEAD_GAP - ph - (Y0 + 6)           # свободно по высоте над головой
        top = Y0 + 6 + rng.uniform(0, max(0.0, min(room, 110)))
        cx = W / 2 + rng.uniform(-14, 14)
        P.update(key=("p", px, padk, rk), ox=int(round(cx - (bb[0] + bb[2]) / 2)), oy=int(round(top - bb[1])),
                 head=int(head))
    else:
        pr["fy"] = round(rng.uniform(0, fy_max(OBJ_TOP[slot], OBJ_MIN * H, pr["z"])), 3)
        key = ("c", k, rng.randint(50, 54))
        blk = layer(key)[0]
        cy = int(0.15 * H) + (rng.randint(960, 1030) - 995) // 2
        cy = max(Y0 + blk.height // 2, min(Y1 - blk.height // 2, cy))
        P.update(key=key, ox=(W - blk.width) // 2, oy=cy - blk.height // 2)
    return P


def compose(P: dict, small: bool = False) -> tuple[Image.Image, list]:
    """Слайд по параметрам: полный 1080×1440 или прикидка 270×360 (тот же кадр/свет/текст, без зерна)."""
    s = 4 if small else 1
    w, h = W // s, H // s
    img = C.photo_frame(src_img(P["src"]), P["pr"], (w, h), grain=not small)
    img = ImageEnhance.Color(img).enhance(P["sat"])
    a = np.asarray(img, np.float32) + light_field(P["lf"], (w, h))[..., None]
    can = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
    full, sm, bb = layer(P["key"])
    can.alpha_composite(sm if small else full, (round(P["ox"] / s), round(P["oy"] / s)))
    return can.convert("RGB"), [(bb[0] + P["ox"], bb[1] + P["oy"], bb[2] + P["ox"], bb[3] + P["oy"])]


_BANK: dict = dict(mt=None, M=None)


def bank_snapshot(path: str) -> np.ndarray | None:
    """Снимок банка (сданные + принятые) от главного процесса — для прикидки; перечитывается, когда обновился."""
    try:
        mt = os.path.getmtime(path)
        if mt != _BANK["mt"]:
            _BANK.update(M=np.load(path).astype(np.float32) * 2 - 1, mt=mt)
    except (OSError, ValueError, EOFError):
        pass
    return _BANK["M"]


PRE_MARGIN = 3                                          # прикидка в 1/4 строже на 3 бита (итог считается по полному)
PRE_TRIES = 300


def render(task: tuple) -> dict:
    """Один слайд: (n, k, попытка, seed, tmp_dir, банк) → прикидка случаев в 1/4 против снимка банка, лучший — в
    полный размер → jpg во временной папке + отпечаток + рамки текста."""
    n, k, att, seed, tmp, bank = task
    rng = random.Random(seed)
    M = bank_snapshot(bank) if bank else None
    best, tries = None, 0
    for tries in range(1, PRE_TRIES + 1):
        P = make_params(n, k, att, rng)
        if M is None:
            best = (256, P)
            break
        q = hash_img(compose(P, small=True)[0]).astype(np.float32) * 2 - 1
        d = int(((256 - q @ M.T) / 2).min())
        if best is None or d > best[0]:
            best = (d, P)
        if d > THR + PRE_MARGIN:
            break
    P = best[1]
    im, boxes = compose(P)
    bad = [b for b in boxes if check_box(W, H, b)]
    if k == 0 and boxes[0][3] + HEAD_GAP - 2 > P["head"]:
        bad.append(("плашка на голове", boxes[0], P["head"]))
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    f = tmp / f"{k + 1}_{att}.jpg"
    im.save(f, quality=92, optimize=True)
    return dict(n=n, k=k, att=att, f=str(f), h=hash_img(im), boxes=boxes, bad=bad, pre=tries, pre_d=best[0],
                info=dict(src=Path(P["src"]).name, head=P.get("head", 0)))


def fix_from_disk(total: int, old: np.ndarray, seed: int) -> int:
    """Итоговая проверка по готовым файлам (отпечаток с диска после JPEG чуть отличается от посчитанного в памяти):
    слайд ≤ THR бит к сданным или к более раннему слайду партии — пересобрать (тот же номер, новый случай), пока
    отпечаток уже сохранённого JPEG не станет дальше THR от всех. Возвращает число пересобранных слайдов."""
    import io
    files = [out_dir(n) / f"sort_{k + 1}_{n}_{ID}.jpg" for n in range(1, total + 1) for k in range(NSL)]
    with ThreadPoolExecutor(8) as ex:
        hs = np.array(list(ex.map(lambda f: hash_img(Image.open(f)), files)), np.float32) * 2 - 1   # (N, 2, 256)
    B = old.astype(np.float32) * 2 - 1
    h0 = hs[:, 0]

    def all_min(earlier_only: bool) -> np.ndarray:
        """Ближайший слайд для каждого: к сданным и к слайдам партии (всем или только более ранним)."""
        out = np.empty(len(files), np.int32)
        for i0 in range(0, len(files), 400):
            q = hs[i0:i0 + 400]
            c = len(q)
            d = ((256 - q.reshape(-1, 256) @ h0.T) / 2).reshape(c, 2, -1).min(1)
            dold = ((256 - q.reshape(-1, 256) @ B.T) / 2).reshape(c, -1).min(1)
            cols = np.arange(len(files))[None, :]
            rows = np.arange(i0, i0 + c)[:, None]
            d[(cols >= rows) if earlier_only else (cols == rows)] = 256
            out[i0:i0 + c] = np.minimum(d.min(1), dold)
        return out

    def dist(q: np.ndarray, skip: int) -> int:
        d = (256 - q @ h0.T) / 2
        d[:, skip] = 256
        return int(min(d.min(), ((256 - q @ B.T) / 2).min()))

    # из пары близких пересобираем более поздний
    redo = [int(i) for i in np.where(all_min(True) <= THR)[0]]
    for i in redo:
        n, k = i // NSL + 1, i % NSL
        for att in range(1, 400):
            rng = random.Random((seed * 7_777_777 + i * 1009 + att * 31) & 0x7FFFFFFF)
            P = make_params(n, k, 6 + att, rng)
            im, boxes = compose(P)
            if any(check_box(W, H, b) for b in boxes) or (k == 0 and boxes[0][3] + HEAD_GAP - 2 > P["head"]):
                continue
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=92, optimize=True)
            h2 = hash_img(Image.open(io.BytesIO(buf.getvalue()))).astype(np.float32) * 2 - 1
            if dist(h2, i) > THR:
                files[i].write_bytes(buf.getvalue())
                hs[i] = h2
                break
        else:
            raise SystemExit(f"не удалось пересобрать {files[i].name}")
        print(f"  пересобран {files[i].name} (попытка {att})", flush=True)
    worst = int(all_min(False).min())
    print(f"проверка по файлам: пересобрано {len(redo)}, ближайший слайд теперь {worst} бит (порог > {THR})", flush=True)
    return len(redo)


# ---------------- партия ----------------
def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1689)
    ap.add_argument("--fix-only", action="store_true", help="только проверка готовых файлов + пересборка близких слайдов")
    a = ap.parse_args()
    t0 = time.time()
    total = a.test or a.n
    assert total > 0
    for s in SLOTS:
        print(f"  {s}: фото {len(variants(s))}", flush=True)
    assert set(HEAD_TOP) == {p.stem for p in variants("P06F")}, "нет замера макушки для какого-то лица"
    prog("подготовка: отпечатки сданных JJ5", 0, total)
    old, names = old_bank()
    print(f"банк сданных слайдов: {len(old)} ({', '.join(names)}), {time.time() - t0:.0f} с", flush=True)
    if a.fix_only:
        prog("проверка готовых файлов", 0, total)
        fix_from_disk(total, old, a.seed)
        import strip_jpeg_meta
        sys.argv = ["strip", *sorted({str(out_dir(n)) for n in range(1, total + 1)})]
        strip_jpeg_meta.main()
        prog("готово", total, total)
        return 0
    B = old.astype(np.float32) * 2 - 1
    acc = np.zeros((0, 256), np.float32)
    tmp_root = WORK / ("test_tmp" if a.test else "tmp")
    shutil.rmtree(tmp_root, ignore_errors=True)

    # продолжение: целые карусели, уже лежащие в папках, — в банк и пропуск
    done_n: set[int] = set()
    if not a.test:
        have = []
        for n in range(1, total + 1):
            fs = [out_dir(n) / f"sort_{k + 1}_{n}_{ID}.jpg" for k in range(NSL)]
            if all(f.exists() for f in fs):
                have.append(fs)
                done_n.add(n)
        if have:
            with ThreadPoolExecutor(8) as ex:
                hs = list(ex.map(_hash_file, [f for fs in have for f in fs]))
            acc = np.array(hs, np.float32) * 2 - 1
            print(f"уже готово {len(done_n)} каруселей — в банк, пропускаю", flush=True)

    def nearest(h2: np.ndarray) -> int:
        q = h2.astype(np.float32) * 2 - 1                   # (2, 256)
        d = 256
        for M in (B, acc):
            if len(M):
                d = min(d, int(((256 - q @ M.T) / 2).min()))
        return d

    bank_path = WORK / ("bank_test.npy" if a.test else "bank_run.npy")

    def save_bank() -> None:
        """Снимок банка для прикидки в процессах сборки (атомарно; если файл сейчас читают — в следующий раз)."""
        tmpf = bank_path.with_suffix(".tmp.npy")
        try:
            np.save(tmpf, np.concatenate([old, (acc > 0).astype(np.uint8)]))
            os.replace(tmpf, bank_path)
        except OSError:
            pass

    save_bank()
    queue = deque((n, k, 0) for n in range(1, total + 1) if n not in done_n for k in range(NSL))
    slides_ok: dict[int, dict[int, dict]] = {}
    stat = dict(sim=Counter(), bad=0, tries=Counter(), pre=0, full=0)
    since_save = 0
    near_ok: list[int] = []
    finished = len(done_n)
    t_run = time.time()
    qa = []
    prog("сборка + приём по отпечаткам", finished, total)
    with ProcessPoolExecutor(a.jobs) as ex:
        futs: dict = {}

        def submit() -> None:
            n, k, att = queue.popleft()
            seed = (a.seed * 1_000_003 + n * 7919 + k * 104_729 + att * 15_485_863) & 0x7FFFFFFF
            futs[ex.submit(render, (n, k, att, seed, str(tmp_root / f"{n:04d}"), str(bank_path)))] = (n, k, att)

        while queue and len(futs) < a.jobs * 3:
            submit()
        while futs:
            dn, _ = wait(list(futs), return_when=FIRST_COMPLETED)
            for f in dn:
                n, k, att = futs.pop(f)
                r = f.result()
                stat["pre"] += r["pre"]
                stat["full"] += 1
                retry = False
                if r["bad"]:
                    stat["bad"] += 1
                    print(f"  ! {n} слайд {k + 1}: {r['bad']}", flush=True)
                    retry = True
                else:
                    d = nearest(r["h"])
                    if d <= THR:
                        stat["sim"][k + 1] += 1
                        retry = True
                if retry:
                    Path(r["f"]).unlink(missing_ok=True)
                    if att + 1 >= MAX_TRIES:
                        raise SystemExit(f"слайд {k + 1} карусели {n}: {MAX_TRIES} попыток без приёма")
                    queue.appendleft((n, k, att + 1))
                else:
                    acc = np.concatenate([acc, r["h"][:1].astype(np.float32) * 2 - 1])
                    near_ok.append(d)
                    since_save += 1
                    if since_save >= 24:
                        save_bank()
                        since_save = 0
                    stat["tries"][att + 1] += 1
                    slides_ok.setdefault(n, {})[k] = r
                    if len(slides_ok[n]) == NSL:
                        rs = slides_ok.pop(n)
                        if a.test:
                            dd = WORK / "test" / f"{n:03d}"
                            shutil.rmtree(dd, ignore_errors=True)
                            dd.mkdir(parents=True)
                            for kk in range(NSL):
                                shutil.move(rs[kk]["f"], dd / f"{kk + 1}.jpg")
                            qa.append((dd, [rs[kk]["boxes"] for kk in range(NSL)], rs[0]["info"]))
                        else:
                            od = out_dir(n)
                            od.mkdir(parents=True, exist_ok=True)
                            for kk in range(NSL):
                                shutil.move(rs[kk]["f"], od / f"sort_{kk + 1}_{n}_{ID}.jpg")
                        shutil.rmtree(tmp_root / f"{n:04d}", ignore_errors=True)
                        finished += 1
                        if finished % 25 == 0 or finished == total:
                            el = time.time() - t_run
                            new = finished - len(done_n)
                            print(f"  [{finished}/{total}] {el / 60:.1f} мин, {new / max(el / 60, 0.01):.1f}/мин, "
                                  f"отказов по слайдам {dict(sorted(stat['sim'].items()))}, вне рамки {stat['bad']}, "
                                  f"прикидок {stat['pre']}, полных {stat['full']}",
                                  flush=True)
                            prog("сборка + приём по отпечаткам", finished, total)
                while queue and len(futs) < a.jobs * 3:
                    submit()
    shutil.rmtree(tmp_root, ignore_errors=True)
    fixed = 0
    if not a.test:
        prog("проверка готовых файлов", finished, total)
        fixed = fix_from_disk(total, old, a.seed)

    import strip_jpeg_meta
    dirs = [str(WORK / "test")] if a.test else sorted({str(out_dir(n)) for n in range(1, total + 1)})
    sys.argv = ["strip", *dirs]
    strip_jpeg_meta.main()
    nr = np.array(near_ok) if near_ok else np.array([0])
    bank_path.unlink(missing_ok=True)
    rep = dict(total=total, finished=finished, rejected_by_slide=dict(stat["sim"]), out_of_zone=stat["bad"],
               prescreen_candidates=stat["pre"], full_renders=stat["full"], resumed=len(done_n), fixed_from_disk=fixed,
               attempts_hist=dict(sorted(stat["tries"].items())), bank_old=int(len(old)),
               nearest_min=int(nr.min()), nearest_median=float(np.median(nr)), minutes=round((time.time() - t0) / 60, 1))
    (WORK / ("test_report.json" if a.test else "report.json")).write_text(json.dumps(rep, ensure_ascii=False, indent=1),
                                                                         encoding="utf-8")
    if a.test:
        rows = []
        for dd, boxes, info in qa:
            row = Image.new("RGB", (NSL * 270, 360))
            for k in range(NSL):
                im = draw_overlay(Image.open(dd / f"{k + 1}.jpg"))
                dr = ImageDraw.Draw(im)
                for b in boxes[k]:
                    dr.rectangle(b, outline=(255, 200, 0), width=4)
                if k == 0:
                    dr.line([(0, info["head"]), (W, info["head"])], fill=(0, 200, 255), width=4)   # макушка
                row.paste(im.resize((270, 360)), (k * 270, 0))
            rows.append(row)
        sheet = Image.new("RGB", (NSL * 270, 360 * len(rows)))
        for i, r in enumerate(rows):
            sheet.paste(r, (0, i * 360))
        sheet.save(WORK / "test_qa.jpg", quality=86)
        s1 = Image.new("RGB", (len(qa) * 540, 720))
        for i, (dd, _b, _i) in enumerate(qa):
            s1.paste(Image.open(dd / "1.jpg").resize((540, 720)), (i * 540, 0))
        s1.save(WORK / "test_s1.jpg", quality=88)
        print("QA:", WORK / "test_qa.jpg", "|", WORK / "test_s1.jpg")
    print(f"ГОТОВО {finished} из {total}: {rep}", flush=True)
    prog("готово", finished, total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
