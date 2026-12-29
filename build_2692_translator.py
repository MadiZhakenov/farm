#!/usr/bin/env python3
"""POST-2692 «Переводчик» (29.12). ТЗ: «POST-2560 переводчик · карусель-история «он сказал по-французски» v2 · 500 × 10 —
финальный вариант генерим: 700 каруселей + 200 + 200 + 20» (= как 2665: 700 каруселей + YT 200 + TT 200 + IG 20).

Финальный вариант 2560 v2 как есть: те же 10 кадров Flow (Mia + Julien), текст ТЗ дословно, слайд 7 — вставка про
QAS DOO + карточка App Store до ряда значков с «Разработчик QAS DOO» в красном овале. Свой сид + бесплатное
разнообразие (кроп/наезд ≤ 1,15, зеркало всей карусели — кроме слайдов с экраном телефона 5 и 7, лёгкий цвет/яркость),
без банков уникальности. Ролики — та же история слайд-шоу 9:16 (кроп из 3:4 по месту героя), музыка noCID.

  python build_2692_translator.py test                 # 2 карусели + YT + TT → output/_work/2692/test
  python build_2692_translator.py car [--threads 3]    # 700 каруселей → output/2692_translator_carousel_700
  python build_2692_translator.py vid [--threads 6] [--encode-only]   # кадры (ПК) + кодирование (ПК и ноутбук)
"""
from __future__ import annotations

import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401  (процессы Claude не на одних E-ядрах)

ID = "2692"
WORK = ROOT / "output" / "_work" / ID
CAR_N = 700
VIDS = [("YT", 200), ("TT", 200), ("IG", 20)]
SEED = 26920
OUT_CAR = ROOT / "output" / f"{ID}_translator_carousel_{CAR_N}"
MIRROR = {1, 2, 3, 4, 6, 8, 9, 10}              # 5 и 7 — экран телефона с текстом: не зеркалим
CX916 = {1: 0.5, 2: 0.3, 3: 0.6, 4: 0.6, 5: 0.9, 6: 0.7, 7: 0.3, 8: 0.5, 9: 0.5, 10: 0.5}   # кроп 9:16 по месту главного
CROP_H = 1060                                    # страница App Store — до ряда значков с овалом вокруг QAS DOO
_lock = threading.Lock()


def out_vid(plat: str) -> Path:
    return ROOT / "output" / f"{ID}_translator_{plat}_{dict(VIDS)[plat]}"


def vname(plat: str, n: int) -> str:
    return f"{ID}_translator_{plat.lower()}_{n:04d}.mp4"


def _mods():
    sys.path.insert(0, str(ROOT / "output" / "_work" / "2560"))
    import redo_qas as R  # noqa: E402  (перенос «\n» в абзацах, варианты вставки про QAS DOO)
    import build_2560_v2 as V2
    import build_2560_v5 as V5
    V2.ZONE = V5.ZONE
    return R, R.B, V2, V5


def plan() -> list[dict]:
    """Строки 0..699 — карусели, дальше ролики YT/TT/IG (свои строки, не копии каруселей)."""
    R, B, V2, V5 = _mods()
    pools = {s: sorted(str(f) for f in (V5.FINAL / str(s)).glob("*.jpg")) for s in range(1, 11)}
    assert all(pools.values()), {s: len(v) for s, v in pools.items()}
    total = CAR_N + sum(n for _, n in VIDS)
    out = []
    for n in range(total):
        rng = random.Random(SEED * 1000 + n)
        out.append({"ph": {s: rng.choice(pools[s]) for s in pools}, "style": "outline" if n % 2 == 0 else "soft",
                    "seed": SEED * 1000 + n, "mir": rng.random() < 0.5, "aside": rng.choice(R.V2A),
                    "card_w": rng.choice([410, 420, 430]), "card_v": rng.choice([470, 490, 510])})
    return out


def units(pl: list[dict]) -> list[tuple[str, int, dict]]:
    u = [("CAR", i + 1, pl[i]) for i in range(CAR_N)]
    k = CAR_N
    for plat, n in VIDS:
        u += [(plat, j + 1, pl[k + j]) for j in range(n)]
        k += n
    return u


class Maker:
    """Слайды 3:4 (карусель) или 9:16 (кадры ролика) на видеокарте, как в 2560 v2 + правки клиента."""

    def __init__(self, fmt: str):
        from PIL import Image
        from core.carousel_gpu import Slides
        self.R, self.B, self.V2, self.V5 = _mods()
        import build_2559_translator as V1               # save_ok: JPEG на процессоре — nvjpeg (Slides.save) портит ~0,4–2,5 %
        self.V1 = V1                                     # файлов (29.12: 29 из 7000 слайдов не читались ffmpeg)
        self.fmt = fmt
        B, V2 = self.B, self.V2
        B.W, B.H = 1080, (1920 if fmt == "916" else 1440)   # overlay/слой текста режут по B.W/B.H (в процессе один формат)
        if fmt == "916":
            V2.H, V2.TOP, V2.END = 1920, 0.11, 0.80       # рамка 9:16: y 200–1540
            self.S = Slides(W=1080, H=1920, safe=(140, 940, 200, 0.80))
        else:
            V2.H, V2.TOP, V2.END = 1440, 0.065, 0.78
            self.S = Slides(W=1080, H=1440, safe=(184, 896, 90, 0.78))
        st = Image.open(B.APP / "store_top_light.png").convert("RGB")
        page = st.crop((0, 0, st.width, CROP_H))
        ws = (470, 490, 510) if fmt == "916" else (410, 420, 430)
        self.cards = {w: B.card_with_shadow(page, w, 36) for w in ws}

    def slide(self, p: dict, s: int):
        import torch
        B, V2, S = self.B, self.V2, self.S
        rng = random.Random(p["seed"] * 31 + s)
        uniq = dict(rng=rng, zoom=(1.0, 1.0), sat=0.06, con=0.04, bri=0.04, warm=5.0)
        cx = CX916[s] if self.fmt == "916" else 0.5
        zoom = (1.0, 1.08) if self.fmt == "916" else (1.0, 1.15)
        t = S.photo(p["ph"][s], cx=cx, cy=0.5, rng=rng, zoom=zoom, uniq=uniq)
        if p["mir"] and s in MIRROR:
            t = torch.flip(t, dims=[2])
        B.dim(t, 0.9)
        self.R.style_on(S, p["style"])
        if s == 7:                                       # текст ТЗ + вставка про QAS DOO + карточка App Store
            par = B.STORY[6]
            V2.put(S, t, [par[0], p["aside"], par[1]], 46, p["style"], ("top", 0.215 if self.fmt == "34" else 0.20))
            c = self.cards[p["card_v"] if self.fmt == "916" else p["card_w"]]
            pad = 60
            x, y = (S.W - c.width) // 2, round(V2.END * S.H) - 4 - (c.height - 2 * pad) - pad
            from core.safe_zones import check_box
            if bad := check_box(S.W, S.H, (x + pad, y + pad, x + c.width - pad, y + c.height - pad)):
                raise SystemExit(f"карточка вне рамки: {bad}")
            B.overlay(S, t, c, x, y)
        else:
            V2.put(S, t, B.STORY[s - 1], 60 if s == 1 else 46, p["style"], V2.ZONE[s])
        return t

    def carousel(self, p: dict, n: int, out: Path) -> None:
        for s in range(1, 11):
            t = self.slide(p, s)
            self.V1.save_ok(self.S, t, out / f"sort_{s}_{n}_{ID}.jpg", quality=94, grain=2.0, seed=p["seed"] + s)
        self.S._photos.clear()

    def vframes(self, p: dict, stem: str) -> Path:
        import json
        d = WORK / "vframes" / stem
        if (d / "meta.json").exists():
            return d
        d.mkdir(parents=True, exist_ok=True)
        rng = random.Random(p["seed"] + 7)
        durs = []
        for s in range(1, 11):
            t = self.slide(p, s)
            self.V1.save_ok(self.S, t, d / f"{s}.jpg", quality=95, grain=1.5, seed=p["seed"] + s)
            words = sum(len(x.split()) for x in self.B.STORY[s - 1]) + (8 if s == 7 else 0)
            durs.append(round(min(4.2, max(2.8, 1.6 + 0.06 * words)) + rng.uniform(-0.15, 0.15), 3))
        self.S._photos.clear()
        import build_2559_translator as V1
        meta = {"durs": durs, "track": rng.choice(V1.TRACKS), "ss": rng.uniform(0, 20)}
        (d / "meta.json.tmp").write_text(json.dumps(meta), encoding="utf-8")
        (d / "meta.json.tmp").replace(d / "meta.json")
        return d


def encode(stem: str, dest: Path, tmp_root: Path) -> None:
    import build_2665_translator as T                    # тот же путь: JPEG concat → NVENC/QSV + noCID −16 LUFS + проверка
    T.WORK = WORK
    T.encode(stem, dest, tmp_root)


def test() -> int:
    pl = plan()
    d = WORK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in list(d.glob("*.jpg")) + list(d.glob("*.mp4")) + [x for x in d.iterdir() if x.is_dir() and x.name != "_old"]:
        arch = d / "_old" / time.strftime("%m%d_%H%M")
        arch.mkdir(parents=True, exist_ok=True)
        f.replace(arch / f.name)
    m = Maker("34")
    pick = [next(p for p in pl[:CAR_N] if p["style"] == st and p["mir"] == mi) for st, mi in (("outline", False), ("soft", True))]
    for n, p in enumerate(pick, 1):
        sub = d / f"carousel_{n}"
        sub.mkdir(exist_ok=True)
        m.carousel(p, n, sub)
    m = Maker("916")
    from core.farm_node import local_dir
    tmp = local_dir(WORK / "vtmp")
    for plat, k in (("YT", CAR_N), ("TT", CAR_N + 200)):
        p = pl[k]
        stem = "test_" + vname(plat, 1)[:-4]
        m.vframes(p, stem)
        encode(stem, d / vname(plat, 1), tmp)
    print("тесты готовы", flush=True)
    return 0


def batch(mode: str, threads: int, encode_only: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    pl = plan() if not encode_only else None
    if encode_only:                                      # ноутбуку план без torch: только имена роликов
        us = []
        for plat, n in VIDS:
            us += [(plat, j + 1, None) for j in range(n)]
    else:
        us = units(pl)
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_translator.py {mode}" + (" (кодирование)" if encode_only else ""))
    t0, made = time.time(), [0]
    if mode == "car":
        OUT_CAR.mkdir(parents=True, exist_ok=True)
        cars = [u for u in us if u[0] == "CAR"]
        tl = threading.local()

        def one(u):
            _, n, p = u
            if (OUT_CAR / f"sort_10_{n}_{ID}.jpg").exists():
                return
            if not hasattr(tl, "m"):
                with _lock:
                    tl.m = Maker("34")
            tl.m.carousel(p, n, OUT_CAR)
            with _lock:
                made[0] += 1
                if made[0] % 50 == 0:
                    print(f"  {made[0]} каруселей, {made[0] / ((time.time() - t0) / 60):.0f}/мин", flush=True)
                prog(f"POST-{ID} переводчик: карусели", len(list(OUT_CAR.glob("sort_10_*.jpg"))), CAR_N)
        with ThreadPoolExecutor(threads) as ex:
            list(ex.map(one, cars))
        prog.close()
        print(f"карусели: {len(list(OUT_CAR.glob('sort_10_*.jpg')))}/{CAR_N} за {(time.time() - t0) / 60:.1f} мин", flush=True)
        return 0
    vids = [u for u in us if u[0] != "CAR"]
    for plat, _ in VIDS:
        out_vid(plat).mkdir(parents=True, exist_ok=True)
    tmp = local_dir(WORK / "vtmp")

    def dest_of(u):
        return out_vid(u[0]) / vname(u[0], u[1])

    if not encode_only:                                  # кадры: один Maker на поток (видеопамять — 3 потока)
        tl = threading.local()
        nf = [0]

        def fr(u):
            if dest_of(u).exists():
                return
            if not hasattr(tl, "m"):
                with _lock:
                    tl.m = Maker("916")
            tl.m.vframes(u[2], dest_of(u).stem)
            with _lock:
                nf[0] += 1
                if nf[0] % 40 == 0:
                    print(f"  кадры роликов {nf[0]}/{len(vids)}", flush=True)
                prog(f"POST-{ID} переводчик: кадры роликов", nf[0], len(vids))
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(fr, vids))
        print(f"кадры готовы за {(time.time() - t0) / 60:.1f} мин", flush=True)

    def enc(u):
        key = f"{u[0]}_{u[1]:04d}"
        d = dest_of(u)
        if d.exists() or not (WORK / "vframes" / d.stem / "meta.json").exists() or not cl.take(key):
            return
        for _ in range(3):
            try:
                encode(d.stem, d, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        with _lock:
            made[0] += 1
            if made[0] % 25 == 0:
                print(f"  {made[0]} роликов, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} переводчик: ролики", sum(len(list(out_vid(pl_).glob("*.mp4"))) for pl_, _ in VIDS), len(vids))

    while True:
        left = [u for u in vids if not dest_of(u).exists()]
        if not left:
            break
        with ThreadPoolExecutor(threads) as ex:
            list(ex.map(enc, left))
        if all((cl.d / f"{u[0]}_{u[1]:04d}.done").exists() or dest_of(u).exists() for u in vids):
            break
        time.sleep(10)
    prog.close()
    print(f"эта машина: {made[0]} роликов за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    if mode == "test":
        return test()
    th = int(sys.argv[sys.argv.index("--threads") + 1]) if "--threads" in sys.argv else (3 if mode == "car" else 6)
    return batch(mode, th, "--encode-only" in sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
