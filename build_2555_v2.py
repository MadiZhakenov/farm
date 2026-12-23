#!/usr/bin/env python3
"""POST-2555 v2 — правки юзера 23.12 к «…and that's your next 24 hours fr» (OneState США мемы, ONESTATE13).

Что поменялось против build_2555_os_24h.py (оттуда берём текст, циферблат, баннер, заготовки):
  * музыка — звук инсты-рефа DdhTgUeNvGU («в этом вся суть»), и тайминг ровно как в рефе: 8 кадров на циферблате на
    кадрах 25…165 (каждые 20), вылет 175 → склейка 185, дальше 16 кусков по склейкам рефа до конца звука (517 кадров);
  * кадры циферблата — одна вещь крупно (машина, скорая, бур…), а не общий план/столб/человек вдали: кандидаты
    размечает SigLIP на видеокарте (кроп-квадрат с зумом ≤ 1,25 там, где предмет), потом ручной отсев по листам;
  * в эдите у каждого куска своё движение камеры — наезд, отъезд, проезд влево/вправо (стоячие кадры механика/шахтёра
    «оживают»), рывок и смаз на склейке остаются; общий зум ≤ 1,35.
  python build_2555_v2.py --cands            → кандидаты кадров циферблата + листы v2/cand_<job>.jpg
  python build_2555_v2.py --test             → тесты (по ролику на работу) в output/_work/2555/test_build
  python build_2555_v2.py --batch --jobs 8   → партия
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2555_os_24h as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID, CODE = B.ID, B.CODE
W, H, FPS, SQ, SQ_Y, SNAP = B.W, B.H, B.FPS, B.SQ, B.SQ_Y, B.SNAP
WORK = B.WORK
V2 = WORK / "v2"
REF = ROOT / "downloads" / "2555" / "ref" / "DdhTgUeNvGU.mp4"
REF_WAV = V2 / "ref" / "ref_audio.wav"
COUNTS = {"TT": 500, "YT": 250}
FOLDER = {p: f"{ID}_onestate_{CODE}_v2_{p}_{c}" for p, c in COUNTS.items()}

# тайминг рефа (кадры 30 к/с, замер 23.12 по разнице кадров): F[0] — стрелка трогается, F[1..8] — кадры на циферблате,
# F[9] — склейка после вылета, F[10..] — склейки эдита, последний — конец звука
F_REF = [5, 25, 45, 65, 85, 105, 125, 145, 165, 185, 206, 225, 245, 265, 285, 305, 325, 345, 367, 385, 405, 427, 446,
         466, 486, 517]
NB = len(F_REF) - 1
FLY0 = F_REF[8] + (F_REF[9] - F_REF[8]) // 2
Z_MOVE, Z_PUNCH = 0.20, 0.12                     # наезд/отъезд куска до 1,20 и рывок на склейке до 1,12 → ≤ 1,344
assert (1 + Z_MOVE) * (1 + Z_PUNCH) <= 1.35

PROMPTS = {
    "taxi": ["a close-up of a yellow taxi car", "a taxi car on a city street"],
    "cop": ["a close-up of a police car", "a police officer standing close to the camera", "a police car with sirens"],
    "bus": ["a close-up of a city bus", "a big bus on the road"],
    "medic": ["a close-up of an ambulance", "an ambulance van on the road"],
    "mechanic": ["a close-up of a pickup truck", "a mechanic repairing a car", "a tow truck close-up"],
    "miner": ["a miner hitting a big rock with a hammer", "a large boulder close-up", "a miner in a helmet close-up"],
    "gems": ["a person in a yellow hazmat suit close-up", "glowing crystals close-up", "a man in a protective suit"],
    "army": ["a soldier with a rifle close-up", "a military truck close-up", "an armed soldier"],
    "drone": ["a drone flying in the sky close-up", "an airdrop supply crate", "a quadcopter drone"],
    "cars": ["a close-up of a sports car", "a shiny supercar", "a luxury car close-up"],
}
# куски записей не для эдита (кадры): стоячие общие планы в начале — переход у медика, столб у механика, далёкая
# машина у копов (юзер 23.12: «непонятно что это», «со столбом какого фига»)
SKIP = [("medic", 0, 152), ("mech", 0, 105), ("pol_a", 0, 240), ("pol_1", 0, 100),
        ("mech", 300, 350)]                         # облёт пикапа (колесо → борт): своя камера сильнее любого проезда
NEG = ["an empty street", "a utility pole", "a blurry image", "a tiny distant person far away", "a game menu screen",
       "a car interior dashboard", "a wall", "the sky"]


# ---------------- кадры циферблата: кандидаты (SigLIP на видеокарте) ----------------
def _dec_small(key: str) -> np.ndarray:
    """Каждый 6-й кадр заготовки 640×360 (распаковка на видеокарте)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(B.proxy(key)), "-vf",
                          "select=not(mod(n\\,6)),scale=640:360", "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 360, 640, 3)


def _crops360() -> list[tuple[int, int, int]]:
    """Квадраты в кадре 640×360: (x, y, сторона) — без зума (360) и с зумом 1,25 (288)."""
    out = [(x, 0, 360) for x in range(0, 281, 56)]
    out += [(x, y, 288) for x in range(0, 353, 88) for y in (0, 36, 72)]
    return out


def cands() -> None:
    import torch
    from PIL import Image, ImageDraw
    from torchvision.ops import roi_align
    from transformers import AutoModel, AutoProcessor
    V2.mkdir(parents=True, exist_ok=True)
    name = "google/siglip-base-patch16-224"
    model = AutoModel.from_pretrained(name, dtype=torch.float16).cuda().eval()
    proc = AutoProcessor.from_pretrained(name)
    crops = _crops360()
    boxes0 = torch.tensor([[x, y, x + s, y + s] for x, y, s in crops], dtype=torch.float32, device="cuda")
    mean = torch.tensor([0.5, 0.5, 0.5], device="cuda").view(1, 3, 1, 1)
    out_all = {}
    small = {}
    for job, segs in B.meta()["jobs"].items():
        texts = PROMPTS[job] + NEG
        with torch.no_grad():
            ti = proc(text=texts, padding="max_length", return_tensors="pt").to("cuda")
            te = model.get_text_features(**ti)
            te = getattr(te, "pooler_output", te)
            te = te / te.norm(dim=-1, keepdim=True)
        rows = []
        for key, f0, f1 in segs:
            if key not in small:
                small[key] = _dec_small(key)
            fr = small[key]
            idx = [i for i in range(len(fr)) if f0 + 6 <= i * 6 <= f1 - 6]
            for b in range(0, len(idx), 16):
                ii = idx[b:b + 16]
                x = torch.from_numpy(fr[ii]).cuda().permute(0, 3, 1, 2).float() / 255
                bx = torch.cat([torch.cat([torch.full((len(crops), 1), float(n), device="cuda"), boxes0], 1)
                                for n in range(len(ii))])
                im = roi_align(x, bx, (224, 224), aligned=True)
                im = ((im - mean) / 0.5).half()
                with torch.no_grad():
                    ie = model.get_image_features(pixel_values=im)
                    ie = getattr(ie, "pooler_output", ie)
                    ie = ie / ie.norm(dim=-1, keepdim=True)
                    sim = (ie @ te.T).float()
                pos = sim[:, :len(PROMPTS[job])].max(1).values
                neg = sim[:, len(PROMPTS[job]):].max(1).values
                sc = (pos - 0.6 * neg).view(len(ii), len(crops))
                best = sc.max(1)
                for n, i in enumerate(ii):
                    c = int(best.indices[n])
                    rows.append(dict(key=key, f=i * 6, c=c, s=float(best.values[n])))
                del x, im, ie, sim
            torch.cuda.empty_cache()
        # отбор: по убыванию оценки, без почти одинаковых (dHash 8×8) и не ближе 0,4 с к уже взятому
        rows.sort(key=lambda r: -r["s"])
        took, hashes = [], []
        for r in rows:
            x, y, s = crops[r["c"]]
            im = small[r["key"]][r["f"] // 6][y:y + s, x:x + s]
            g = np.asarray(Image.fromarray(im).convert("L").resize((9, 8)), np.int16)
            h = (g[:, 1:] > g[:, :-1]).ravel()
            if any(int((h != h2).sum()) < 12 for h2 in hashes):
                continue
            if any(t["key"] == r["key"] and abs(t["f"] - r["f"]) < 12 for t in took):
                continue
            took.append(r)
            hashes.append(h)
            if len(took) >= 40:
                break
        out_all[job] = took
        n = len(took)
        sheet = Image.new("RGB", (10 * 184, ((n + 9) // 10) * 200), "white")
        d = ImageDraw.Draw(sheet)
        for i, r in enumerate(took):
            x, y, s = crops[r["c"]]
            im = Image.fromarray(small[r["key"]][r["f"] // 6][y:y + s, x:x + s]).resize((180, 180))
            sheet.paste(im, ((i % 10) * 184 + 2, (i // 10) * 200 + 18))
            d.text(((i % 10) * 184 + 4, (i // 10) * 200 + 2), f"{i} {r['s']:.3f}", fill="black")
        sheet.save(V2 / f"cand_{job}.jpg", quality=86)
        print(job, n, flush=True)
    (V2 / "cands.json").write_text(json.dumps(out_all))


@functools.lru_cache(maxsize=None)
def snaps(job: str) -> np.ndarray:
    """Кадры циферблата работы: кандидаты минус ручной отсев (v2/snap_drop.json), SNAP×SNAP из заготовки 1080p."""
    cache = V2 / f"snaps2_{job}.npy"
    if cache.exists():
        return np.load(cache)
    cs = json.loads((V2 / "cands.json").read_text())[job]
    drop = set(json.loads((V2 / "snap_drop.json").read_text()).get(job, []))
    crops = _crops360()
    out = []
    for i, r in enumerate(cs):
        if i in drop:
            continue
        x, y, s = (v * 3 for v in crops[r["c"]])                       # 640×360 → 1920×1080
        fr = B._read_frames(["ffmpeg", "-v", "error", "-ss", f"{r['f'] / FPS:.4f}", "-i", str(B.proxy(r["key"])),
                             "-frames:v", "1", "-vf", f"crop={s}:{s}:{x}:{y},scale={SNAP}:{SNAP}:flags=area",
                             "-f", "rawvideo", "-pix_fmt", "rgb24"], SNAP, SNAP)
        out.append(fr[0])
    if len(out) < 10:
        raise SystemExit(f"2555 v2: у {job} всего {len(out)} кадров циферблата")
    arr = np.stack(out)
    np.save(cache, arr)
    return arr


# автобус: одна поездка 10 с со спины + 1,5 с морды автобуса — соседи чередуют эти две сцены, повтор момента допустим
# уже через кусок (иначе подряд шла бы одна и та же поездка)
REUSE = {"bus": 1}


def other_scene(w, pv, T30: float) -> bool:
    """Соседний кусок из другой сцены записи; у одной длинной сцены (автобус — 10 с одной поездки) — не ближе 3 с и
    заметно другой кадр (≤ T30)."""
    if scene(*w) != scene(*pv):
        return True
    return w[0] == pv[0] and abs(w[1] - pv[1]) >= 90 and float(wemb(*w) @ wemb(*pv)) <= T30


def plan_bad(sh: list, job: str) -> float:
    """Нарушения плана (0 — идеально): проезд перебит своей камерой (×10), соседи из одной сцены (×10) или похожи
    (на сколько выше порога), повтор момента ближе 3 кусков (×10)."""
    T50, _ = sim_thr(job, 22)
    bad = 0.0
    for j, x in enumerate(sh):
        if _pan_speed(x[0], x[1], x[2], x[3]["whip"], 0) is None:
            bad += 10
        if j:
            y = sh[j - 1]
            bad += 10 * (not other_scene((x[0], x[1]), (y[0], y[1]), sim_thr(job, 22)[1]))
            bad += max(0.0, float(wemb(x[0], x[1]) @ wemb(y[0], y[1])) - T50) * 10
        g = REUSE.get(job, 3)
        bad += 10 * any(y[0] == x[0] and abs(y[1] - x[1]) < 24 for y in sh[max(0, j - g):j])
    return bad


# ---------------- план ----------------
@functools.lru_cache(maxsize=None)
def plan() -> list[dict]:
    cache = V2 / "plan.json"
    if cache.exists():
        return json.loads(cache.read_text())
    rows = plan_calc()
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows))
    tmp.replace(cache)
    return rows


def plan_calc() -> list[dict]:
    rows = []
    for plat, seed in (("TT", 25561), ("YT", 25562)):
        rng = random.Random(seed)
        for n in range(COUNTS[plat]):
            k = (n * 11 + (0 if plat == "TT" else 5)) % len(B.T)
            row = dict(plat=plat, n=n, k=k, job=B.T[k][0], seed=rng.randrange(10 ** 9), chrono=False)
            best = None                               # проезд перебит / соседи похожи — другое зерно, берём лучшее
            for _ in range(30):
                b = plan_bad(shot_plan(row)[0], row["job"])
                if best is None or b < best[0]:
                    best = (b, row["seed"])
                if b == 0:
                    break
                row["seed"] = rng.randrange(10 ** 9)
            row["seed"], row["bad"] = best[1], round(best[0], 2)
            rows.append(row)
    return rows


@functools.lru_cache(maxsize=None)
def drift(key: str) -> np.ndarray:
    """Свой сдвиг картинки записи по горизонтали, px/кадр в масштабе 1080 (+ — картинка едет вправо, камера — влево).
    Нужен, чтобы своя камера записи не перебивала наш проезд: замер 23.12 — у механика 3 куска подряд «влево»."""
    cache = V2 / f"drift_{key}.npy"
    if cache.exists():
        return np.load(cache)
    import cv2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(B.proxy(key)), "-vf",
                          "scale=320:180,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 180, 320).astype(np.float32)
    d = np.array([cv2.phaseCorrelate(f[i], f[i + 1])[0][0] * 6 for i in range(len(f) - 1)], np.float32)
    np.save(cache, d)
    return d


@functools.lru_cache(maxsize=None)
def windows2(job: str, nf: int) -> list[tuple[str, int]]:
    """Начала кусков nf кадров (шаг 3): без склейки записи и стоп-кадра внутри, без SKIP. Фильтра «стоячих» кусков, как в
    v1, нет — движение камеры теперь даём сами, а записей мало (медик ~13 с): иначе кадры повторялись бы."""
    out = []
    for key, f0, f1 in B.meta()["jobs"][job]:
        fm = B.meta()["files"][key]
        bad, cs = set(fm["dups"]), fm["cuts"]
        for a in range(f0, f1 - nf - 2, 3):
            if any(a < c <= a + nf + 1 for c in cs) or any(a <= x <= a + nf for x in bad):
                continue
            if any(key == k and a0 <= a + nf and a < a1 for k, a0, a1 in SKIP):
                continue
            out.append((key, a))
    return out


@functools.lru_cache(maxsize=None)
def emb(key: str) -> np.ndarray:
    """SigLIP-отпечаток каждого 6-го кадра записи (среднее трёх квадратов кадра), нормированный — чтобы соседние куски
    эдита были ЗАМЕТНО разными (юзер 23.12: «странно когда анимация есть, а кадр не меняется … ещё хуже тот же видос»)."""
    cache = V2 / f"emb_{key}.npy"
    if cache.exists():
        return np.load(cache)
    import torch
    from torchvision.ops import roi_align
    from transformers import AutoModel
    model = AutoModel.from_pretrained("google/siglip-base-patch16-224", dtype=torch.float16).cuda().eval()
    fr = _dec_small(key)
    boxes = [[x, 0, x + 360, 360] for x in (0, 140, 280)]
    out = []
    for b in range(0, len(fr), 32):
        x = torch.from_numpy(fr[b:b + 32]).cuda().permute(0, 3, 1, 2).float() / 255
        n = x.shape[0]
        bx = torch.tensor([[i, *bb] for i in range(n) for bb in boxes], dtype=torch.float32, device="cuda")
        im = ((roi_align(x, bx, (224, 224), aligned=True) - 0.5) / 0.5).half()
        with torch.no_grad():
            e = model.get_image_features(pixel_values=im)
            e = getattr(e, "pooler_output", e).float()
        e = e / e.norm(dim=-1, keepdim=True)
        e = e.view(n, 3, -1).mean(1)
        out.append((e / e.norm(dim=-1, keepdim=True)).cpu().numpy())
    arr = np.concatenate(out).astype(np.float32)
    np.save(cache, arr)
    del model
    torch.cuda.empty_cache()
    return arr


@functools.lru_cache(maxsize=None)
def wemb(key: str, a: int, nf: int = 22) -> np.ndarray:
    e = emb(key)
    v = e[[min(len(e) - 1, (a + o) // 6) for o in (0, nf // 2, nf - 1)]].mean(0)
    return v / np.linalg.norm(v)


def scene(key: str, f: int) -> tuple[str, int]:
    """Сцена записи (между склейками записи) — соседние куски эдита всегда из разных сцен."""
    import bisect
    return key, bisect.bisect_right(B.meta()["files"][key]["cuts"], f)


@functools.lru_cache(maxsize=None)
def sim_thr(job: str, nf: int) -> tuple[float, float]:
    """Порог «заметно другой кадр» для работы: медиана и 30-й процентиль похожести кусков из разных сцен."""
    ws = windows2(job, nf)
    E = np.stack([wemb(k, a, nf) for k, a in ws])
    sc = [scene(k, a) for k, a in ws]
    S = E @ E.T
    vals = [S[i, j] for i in range(len(ws)) for j in range(i + 1, len(ws)) if sc[i] != sc[j]]
    t50, t30 = float(np.percentile(vals, 50)), float(np.percentile(vals, 30))
    return min(t50, 0.86), min(t30, 0.82)          # у такси/кристаллов «сцены» похожи (0,94) — порог не выше 0,86


SP_MIN, SP_MAX = 5.0, 20.0                     # итоговый сдвиг картинки за кадр (своя камера + наш проезд) и предел проезда


def _pan_speed(key: str, a: int, nf: int, sgn: int, base: float) -> float | None:
    """Скорость нашего проезда (px/кадр), чтобы итоговое движение шло в сторону sgn (+1 — картинка вправо) не слабее
    SP_MIN; None — своя камера записи едет против слишком сильно."""
    own = float(np.median(drift(key)[a:a + nf - 1]))
    sp = max(base, SP_MIN - sgn * own + 1.5)
    return sp if sp <= SP_MAX and sp * (nf - 1) <= 820 else None


def shot_plan(v: dict) -> tuple[list[tuple], list[int]]:
    """Куски эдита (ключ, кадр начала, кадров, движение) и 8 кадров циферблата.
    Юзер 23.12: проезд строго через одно — влево, вправо, влево… («лефт лефт райт райт ужасно смотрится»), и это —
    по ИТОГОВОМУ движению картинки (своя камера записи + наш проезд); зум тоже никогда не как у соседа («зум ин зум ин /
    аут аут не оч — комбинируй»): наезд / отъезд / без зума, каждый раз другой; смаз на склейке — по движению."""
    rng = random.Random(v["seed"])
    F = F_REF
    lens = [F[10] - F[8]] + [F[i + 1] - F[i] for i in range(10, NB)]   # 1-й кусок: вылет + доля
    first = rng.choice((1, -1))
    sg = [first if j % 2 == 0 else -first for j in range(len(lens))]  # +1 — картинка вправо (камера влево)
    base = [11 * rng.uniform(0.8, 1.0) for _ in lens]

    def pool(j: int) -> list[tuple[str, int]]:
        return windows2(v["job"], (lens[j] if j == 0 else max(lens[1:])) + 2)

    def ok(w, j):
        return _pan_speed(w[0], w[1], lens[j], sg[j], base[j]) is not None

    def gap(w, others) -> int:                        # до ближайшего куска той же записи, кадров
        return min([abs(w[1] - o[1]) for o in others if o[0] == w[0]] or [10 ** 6])

    T50, T30 = sim_thr(v["job"], 22)

    # соседние куски: ВСЕГДА другая сцена записи и непохожий кадр (≤ T50, где можно ≤ T30); момент записи может
    # вернуться позже в ролике (записи короткие: автобус 2 сцены, 14 с), но не ближе чем через 3 куска
    shots = []
    for j, nf in enumerate(lens):
        base_ws = [w for w in pool(j) if ok(w, j)] or pool(j)
        used = [(x[0], x[1]) for x in shots]
        fresh = [w for w in base_ws if gap(w, used) >= 24]
        near_ok = [w for w in base_ws if gap(w, used[-REUSE.get(v["job"], 3):]) >= 24]
        c = None
        if shots:
            pv = (shots[-1][0], shots[-1][1])
            pe, ps = wemb(*pv), scene(*pv)
            for S in (fresh, near_ok):
                dif = [w for w in S if other_scene(w, pv, T30)]
                c = [w for w in dif if float(wemb(*w) @ pe) <= T30] or [w for w in dif if float(wemb(*w) @ pe) <= T50]
                if c:
                    break
            if not c:
                S = [w for w in near_ok if other_scene(w, pv, T30)] or near_ok or base_ws
                c = [min(S, key=lambda w: float(wemb(*w) @ pe))]
        else:
            c = fresh or base_ws
        key, st = rng.choice(c)
        shots.append([key, st, nf])
    zm_prev = None
    for j, s in enumerate(shots):
        key, a, nf = s
        own = float(np.mean(B._motion(key)[a:a + nf]))
        amp = 1.0 if own < 6 else 0.8 if own < 12 else 0.65          # своя камера уже двигается — зум меньше
        sp = _pan_speed(key, a, nf, sg[j], base[j]) or min(SP_MAX, 820 / (nf - 1))
        d = min(820, int(round(sp * (nf - 1)))) // 2 * 2
        x0 = rng.randrange(0, 840 - d + 1) // 2 * 2
        kind = "L" if sg[j] > 0 else "R"                               # камера влево — картинка вправо
        path = (x0 + d, x0) if kind == "L" else (x0, x0 + d)
        zm = rng.choice([z for z in ("in", "out", "none") if z != zm_prev])
        zm_prev = zm
        s.append(dict(kind=kind, amp=amp, x=path, zoom=zm, whip=sg[j]))
    sn = snaps(v["job"])
    idx = sorted(rng.sample(range(len(sn)), 8))
    return shots, idx


GPU_DEC = "--gpu-dec" in sys.argv          # 23.12: NVDEC на кусок 1–2 с запуска — дольше, чем CPU (кадры те же, разница цвета 0,8)


def _read_into(cmd: list, w: int, h: int, n: int) -> np.ndarray:
    """Как B._read_frames, но кадры ложатся сразу в готовый массив (recv_into без склейки bytearray и копий bytes):
    профиль 23.12 — склейка и копии были 60 % времени ролика (39 из 83 с), ~1,6 ГБ сырых кадров на ролик."""
    import socket
    srv = B._server()
    pr = subprocess.Popen([*cmd, f"tcp://127.0.0.1:{srv.getsockname()[1]}"])
    try:
        c, _ = srv.accept()
    except socket.timeout:
        pr.kill()
        raise RuntimeError("ffmpeg не подключился")
    c.settimeout(120)
    arr = np.empty((n, h, w, 3), np.uint8)
    mv = memoryview(arr).cast("B")
    pos, tot = 0, arr.nbytes
    while pos < tot:
        k = c.recv_into(mv[pos:], min(1 << 22, tot - pos))
        if not k:
            break
        pos += k
    while c.recv(1 << 16):                             # хвост, если ffmpeg прислал больше
        pass
    c.close()
    srv.close()
    if pr.wait():
        raise RuntimeError(f"ffmpeg {pr.returncode}")
    return arr[:pos // (w * h * 3)]


def shot_frames(shot: list, q_cut: int, whip_sign: int, whip: bool) -> list[np.ndarray]:
    """Кадры куска с движением камеры: распаковка нужной полосы заготовки 1080p, на каждом кадре — сдвиг/зум
    (warpAffine) + рывок зумом на склейке (q_cut — кадр куска, где склейка) + смаз первых 3 кадров."""
    import cv2
    key, a, nf, mv = shot
    xa, xb = mv["x"]
    lo, hi = min(xa, xb), max(xa, xb) + SQ
    wr = hi - lo
    if GPU_DEC:                                   # распаковка куска на видеокарте (NVDEC режет окно сам), кадры — в память
        src = ["-threads", "1", *G.gpu_input(B.proxy(key), crop=(lo, 0, wr, SQ), ss=a / FPS)]
        vf = []
    else:
        src = ["-threads", "2", "-ss", f"{a / FPS:.4f}", "-i", str(B.proxy(key))]
        vf = ["-vf", f"crop={wr}:{SQ}:{lo}:0"]
    fr = _read_into(["ffmpeg", "-v", "error", *src, *vf, "-frames:v", str(nf), "-fps_mode", "passthrough",
                     "-f", "rawvideo", "-pix_fmt", "rgb24"], wr, SQ, nf)
    if len(fr) != nf:
        raise RuntimeError(f"кадров куска {len(fr)} из {nf} ({key} {a})")
    out = []
    for i in range(nf):
        t = i / max(1, nf - 1)
        cx = xa + (xb - xa) * t + SQ / 2 - lo                     # центр окна в полосе
        zm = 1 + Z_MOVE * mv["amp"] * {"in": t, "out": 1 - t, "none": 0.0}[mv["zoom"]]
        q = i - q_cut
        zp = 1 + Z_PUNCH * (1 - B._ease_out(q / 6)) if 0 <= q < 6 else 1.0
        z = zm * zp
        M = np.float32([[1 / z, 0, cx - SQ / (2 * z)], [0, 1 / z, SQ / 2 - SQ / (2 * z)]])
        im = cv2.warpAffine(fr[i], M, (SQ, SQ), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                            borderMode=cv2.BORDER_REPLICATE)
        if whip and 0 <= q < 3:
            im = B._whip(im, (64, 34, 12)[q], whip_sign)
        out.append(im)
    return out


def _mdx(fr: list, i0: int) -> float:
    """Итоговый сдвиг картинки куска за кадр — так же, как dir_repeats по готовому ролику (строки 440–1300 кадра =
    0–860 квадрата, 270×215, медиана phaseCorrelate); знак = sg (+ — картинка вправо)."""
    import cv2
    g = [cv2.resize(cv2.cvtColor(f[:860], cv2.COLOR_RGB2GRAY), (270, 215), interpolation=cv2.INTER_AREA).astype(np.float32)
         for f in fr[i0:]]
    return float(np.median([cv2.phaseCorrelate(g[i], g[i + 1])[0][0] for i in range(len(g) - 1)]))


def _move(key: str, a: int, nf: int, t: int, zoom: str, rng: random.Random, base: float = 11.0) -> dict | None:
    sp = _pan_speed(key, a, nf, t, base)
    if sp is None:
        return None
    own = float(np.mean(B._motion(key)[a:a + nf]))
    amp = 1.0 if own < 6 else 0.8 if own < 12 else 0.65
    d = min(820, int(round(sp * (nf - 1)))) // 2 * 2
    x0 = rng.randrange(0, 840 - d + 1) // 2 * 2
    path = (x0 + d, x0) if t > 0 else (x0, x0 + d)
    return dict(kind="L" if t > 0 else "R", amp=amp, x=path, zoom=zoom, whip=t)


FIXES: list = []
MDX_MIN = 0.6          # |сдвиг| в кадрах 270 px: меньше — после сжатия знак может «поплыть»


def fix_piece(v: dict, shots: list, j: int, t: int, q_cut: int, i0: int, whip: bool):
    """Кусок j поехал не туда (или почти стоит) по ИТОГОВЫМ кадрам — до сжатия, без пересборки ролика: тот же момент с
    проездом в нужную сторону быстрее, потом другие окна с теми же правилами соседей (другая сцена, непохожий кадр,
    момент не ближе 3 кусков). Возвращает (кадры, кусок, сдвиг) — лучший из пробованных."""
    rng = random.Random(v["seed"] * 31 + j)
    key, a, nf, mv = shots[j]
    job = v["job"]
    T50, T30 = sim_thr(job, 22)
    nb = [shots[k] for k in (j - 1, j + 1) if 0 <= k < len(shots)]
    near = [x for k, x in enumerate(shots) if k != j and abs(k - j) <= REUSE.get(job, 3)]
    cands = [(key, a, 11.0), (key, a, 16.0)]
    ws = [w for w in windows2(job, nf + 2)
          if all(other_scene(w, (x[0], x[1]), T30) and float(wemb(*w) @ wemb(x[0], x[1])) <= T50 for x in nb)
          and all(not (x[0] == w[0] and abs(x[1] - w[1]) < 24) for x in near)]
    rng.shuffle(ws)
    cands += [(w[0], w[1], 11.0) for w in ws[:6]]
    best = None
    for k2, a2, base in cands:
        m2 = _move(k2, a2, nf, t, mv["zoom"], rng, base)
        if m2 is None:
            continue
        sh = [k2, a2, nf, m2]
        fr = shot_frames(sh, q_cut, t, whip)
        m = _mdx(fr, i0)
        if best is None or t * m > t * best[2]:
            best = (fr, sh, m)
        if t * m >= MDX_MIN:
            break
    return best


def frames(v: dict):
    import cv2
    shots, idx = shot_plan(v)
    sn = snaps(v["job"])[idx]
    F = F_REF
    bk = B.base(v["k"])
    out = bk.copy()
    NF = F[NB]
    fly1 = F[9]
    starts = [F[8]] + [F[i] for i in range(10, NB)]
    D = B.Dial(F, sn)
    last = None
    cur_j, cur = -1, None
    prev_dir = None
    FIXES.clear()
    for f in range(NF):
        j = max(i for i, st in enumerate(starts) if st <= f) if f >= F[8] else -1
        if j != cur_j and j >= 0:
            q_cut = fly1 - F[8] if j == 0 else 0
            i0 = (fly1 - F[8] if j == 0 else 0) + 7          # как dir_repeats: с 7-го кадра после склейки
            cur = shot_frames(shots[j], q_cut, shots[j][3]["whip"], j > 0)
            m = _mdx(cur, i0)
            t = shots[j][3]["whip"] if prev_dir is None else -prev_dir
            if t * m < MDX_MIN:                                # поехал не туда / почти стоит — чиним кусок до сжатия
                best = fix_piece(v, shots, j, t, q_cut, i0, j > 0)
                if best is not None and t * best[2] > t * m:
                    cur, shots[j], m = best
                    FIXES.append(j)
            prev_dir = 1 if m > 0 else -1
            cur_j = j
        if f < FLY0:
            sq = D.frame(max(f, F[0]))         # до F[0] стрелка стоит на 12, как в рефе
            op = min(1.0, 0.35 + f / 9)
            if op < 1:
                sq = (sq.astype(np.float32) * op + np.array([20, 17, 13], np.float32) * (1 - op)).astype(np.uint8)
            last = sq
        elif f < fly1:                                     # кадр вылетает из центра циферблата
            p = B._ease_in((f - FLY0 + 1) / (fly1 - FLY0))
            s = max(16, int(SQ * (0.1 + 0.9 * p)) // 2 * 2)
            im = cv2.resize(cur[f - F[8]], (s, s), interpolation=cv2.INTER_AREA)
            sq = last.copy()
            x0 = (SQ - s) // 2
            y0 = min(max(int(B.CY - s / 2 + (SQ / 2 - B.CY) * p), 0), SQ - s)
            sq[y0:y0 + s, x0:x0 + s] = im
        else:
            sq = cur[f - starts[j]]
        out[SQ_Y:SQ_Y + SQ] = sq
        out[SQ_Y + SQ:B.BN_Y + 198] = bk[SQ_Y + SQ:B.BN_Y + 198]
        if f >= 15:
            B._banner(out, f, min(1.0, (f - 14) / 6))
        yield out


# ---------------- звук рефа ----------------
@functools.lru_cache(maxsize=None)
def audio_filter() -> str:
    cache = V2 / "loud.json"
    if cache.exists():
        return json.loads(cache.read_text())["af"]
    dur = F_REF[NB] / FPS
    afx = f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={dur - 0.35:.3f}:d=0.35"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(REF_WAV), "-af",
                        f"{afx},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    af = (f"{afx},loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
          f"aresample=44100")
    cache.write_text(json.dumps({"af": af}))
    return af


def build(v: dict, dest: Path) -> None:
    import cv2
    dur = F_REF[NB] / FPS
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = B._server()
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", f"tcp://127.0.0.1:{s.getsockname()[1]}", "-i", str(REF_WAV), "-map", "0:v", "-map", "1:a",
           "-af", audio_filter(), "-t", f"{dur:.3f}", *G.NVENC, "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(dest)]
    p = subprocess.Popen(cmd)
    try:
        c, _ = s.accept()
    except Exception:
        p.kill()
        raise RuntimeError("ffmpeg (кодирование) не подключился")
    try:
        for fr in frames(v):
            c.sendall(cv2.cvtColor(fr, cv2.COLOR_RGB2YUV_I420))
    finally:
        c.close()
        s.close()
    if p.wait():
        raise RuntimeError("ffmpeg")


def _bad(p: Path) -> list[int]:
    """bad_frames; повторы до вылета не считаем (рисованная стрелка в миниатюре не видна — см. v1 _bad)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(p), "-vf", "scale=54:96", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    if len(fr) != F_REF[NB]:
        return [-1]
    m = fr.astype(np.int16).mean(axis=(1, 2))
    hard = {i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8}
    return [i for i in G.bad_frames_arr(fr) if i in hard or i >= FLY0]


def dir_repeats(p: Path) -> int:
    """Сколько раз два куска эдита подряд едут в одну сторону — по готовым кадрам (без баннера и рывка на склейке).
    Юзер 23.12: «лефт лефт райт райт ужасно смотрится» — у роликов с повтором другое зерно."""
    import cv2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(p), "-vf",
                          "crop=1080:860:0:440,scale=270:215,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 215, 270).astype(np.float32)
    cut = F_REF[9:]
    d = []
    for j in range(len(cut) - 1):
        dx = [cv2.phaseCorrelate(a[i], a[i + 1])[0][0] for i in range(cut[j] + 7, cut[j + 1] - 1)]
        d.append(np.median(dx) > 0)
    return sum(x == y for x, y in zip(d, d[1:]))


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_onestate_{CODE}_v2_{v['plat'].lower()}_{v['n'] + 1:04d}.mp4"


def _good_seed(v: dict) -> int:
    """Зерно для пересборки: план с теми же правилами (соседи разные, проезд через одно), не хуже исходного."""
    sd = v["seed"]
    for _ in range(30):
        sd = random.randrange(10 ** 9)
        if plan_bad(shot_plan(dict(v, seed=sd))[0], v["job"]) <= v.get("bad", 0):
            break
    return sd


def _one(args: tuple) -> str:
    v, dest = args
    t0 = time.time()
    for att in range(4):
        sd = v["seed"] if att == 0 else _good_seed(v)
        try:
            build(dict(v, seed=sd), dest)
            bad = _bad(dest)
            rep = 0 if bad else dir_repeats(dest)
            if not bad and not rep:
                return f"{dest.name} {time.time() - t0:.0f} с"
            print("плохие кадры" if bad else "направление повторяется", dest.name, bad[:5] or rep, flush=True)
        except Exception as e:  # noqa: BLE001
            print("ошибка", dest.name, str(e)[-300:], flush=True)
    return f"ПРОВАЛ {dest.name}"


def _winit() -> None:
    import cv2
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    cv2.setNumThreads(1)


def test() -> int:
    from concurrent.futures import ProcessPoolExecutor
    out = WORK / "test_build"
    out.mkdir(parents=True, exist_ok=True)
    rows = plan()
    order = list(dict.fromkeys(j for j, _ in B.T))
    want = {"medic": 9, "mechanic": 10, "miner": 12}           # тексты t10, t11, t13 — про них отзыв юзера
    pick = []
    for job in order:
        k = want.get(job, next(i for i, (jj, _) in enumerate(B.T) if jj == job))
        v = next(r for r in rows if r["k"] == k)
        pick.append((v, out / f"{len(pick) + 1:02d}_{job}_t{k + 1:02d}.mp4"))
    for job in order:
        snaps(job)
    audio_filter()
    with ProcessPoolExecutor(len(pick), initializer=_winit) as ex:
        for r in ex.map(_one, pick):
            print(r, flush=True)
    return 0


def _wone(v: dict) -> int:
    from core.farm_node import Claims
    cl = Claims(V2 / "claims")
    key = f"{v['plat']}_{v['n']:04d}"
    dest = out_path(v)
    if dest.exists() or not cl.take(key):
        return 0
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = _one((v, tmp))
    if r.startswith("ПРОВАЛ"):
        tmp.unlink(missing_ok=True)
        cl.drop(key)
        print(r, flush=True)
        return 0
    tmp.replace(dest)
    cl.done(key)
    return 1


def batch(jobs: int, reverse: bool, wait: bool) -> int:
    from concurrent.futures import ProcessPoolExecutor

    from core.farm_node import Claims, Progress
    if wait:
        while not (V2 / "plan.json").exists():
            time.sleep(20)
    rows = plan()
    for k in range(len(B.T)):
        B.title(k)
    audio_filter()
    for f in FOLDER.values():
        (ROOT / "output" / f).mkdir(parents=True, exist_ok=True)
    print("роликов:", len(rows), flush=True)
    cl = Claims(V2 / "claims")
    prog = Progress("build_2555_v2.py")
    t0, made = time.time(), 0
    if "--yt-first" in sys.argv:                     # юзер 23.12: «сначала ют потом тт»
        rows = [v for v in rows if v["plat"] == "YT"] + [v for v in rows if v["plat"] != "YT"]
    with ProcessPoolExecutor(jobs, initializer=_winit) as ex:
        for r in ex.map(_wone, rows[::-1] if reverse else rows, chunksize=1):
            made += r
            if r and made % 20 == 0:
                print(f"  {made} готово здесь, {made / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
            prog("POST-2555 v2 OneState 24 часа: сборка", len(list(cl.d.glob("*.done"))), len(rows))
    prog.close()
    print(f"эта машина собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0



def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--cands", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--yt-first", action="store_true")
    ap.add_argument("--gpu-dec", action="store_true")
    a = ap.parse_args()
    if a.batch:
        return batch(a.jobs, a.reverse, a.wait)
    if a.cands:
        cands()
        return 0
    if a.test:
        return test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
