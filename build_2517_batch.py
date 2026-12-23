#!/usr/bin/env python3
"""POST-2517 OneState США — партия 500 TT + 500 YT: 20 моментов × 50 вариантов монтажа, схожесть любых двух ≤ 1 %.

Юзер 21.12 (тесты 9 шт. одобрены): «20 моментов и для каждого по 50 штук разных монтажей и вариаций», схожесть 0–1 %.
Рендер и оформление — build_2517.render (раскладки sq / p45 / wide, заголовок сверху, субтитры, удар-наезд).

  python build_2517_batch.py --plan                 # ПК: кандидаты → прогноз отпечатков → отбор 1000 (план всего набора)
  python build_2517_batch.py --render --jobs 3      # ПК и ноутбук (farm_jobs): заявки, сборка, проверки, общий банк

Отпечаток (как check_uniq_allframes): полоса y 700–1180 готового кадра (внутри окна игры во всех раскладках, без
заголовка и субтитров) → 17×16 средних, серый → dHash 256 бит; кадр «узнан», если у другого ролика есть кадр ближе 40 бит.
Прогноз до рендера: клетки полосы = средние по прямоугольникам кадров исходного куска (интегральное изображение),
те же кроп/масштаб/удар, что в сборке. Отбор: все пары одного источника ≤ 0,5 % узнанных кадров с запасом в битах.
Готовый ролик: битые кадры (как у куска), покадровая сверка окна с куском, настоящий отпечаток против принятых роликов
того же источника под общим замком → принят.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2517 as B  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ROUND = int(os.environ.get("B2517_ROUND") or next((sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--round"), 1))             # 2 — повтор 23.12: +1000 из НОВЫХ моментов (round=2 в moments.json)
WORK = B.WORK / ("batch" if ROUND == 1 else f"batch{ROUND}")
PLANS = WORK / "plans.json"
ACC = WORK / "acc"                                           # принятые отпечатки (общий банк двух машин)
CLAIMS = WORK / "claims"
OLD_ACC = [B.WORK / "batch" / "acc"] if ROUND >= 2 else []   # прошлые партии: только читаем — новый ролик ≤ 1 % и с ними
NUM0 = 0 if ROUND == 1 else 500 * (ROUND - 1)                # номера файлов продолжают сданные (0501…1000)
_SUF = "" if ROUND == 1 else f"_p{ROUND}"
OUT = {"TT": ROOT / "output" / f"2517_onestate_TT_500{_SUF}", "YT": ROOT / "output" / f"2517_onestate_YT_500{_SUF}"}
STRIP = (700, 1180)
THR = 40
PAIR_MAX = float(os.environ.get("B2517_PAIR_MAX", "0.005"))                                            # прогноз: ≤ 0,5 % кадров (цель готовых ≤ 1 %)
MARGIN = 12                                                  # запас прогноза, бит (калибровка по 9 тестам: p99 ≈ 10–20)
REAL_MAX = 0.01
PER = {"TT": 25, "YT": 25}
FPS_P = 10                                                   # кадров/с для прогноза
# раскладки партии: к трём тестовым (sq / p45 / wide) — окно 4:3 (масштаб между wide и sq) и больше положений окна
B.LAYOUTS.update({
    "sq": dict(ww=1080, wh=1080, wys=(380, 400, 420, 440, 460, 480), subs="in"),
    "p45": dict(ww=1080, wh=1350, wys=(340, 360, 380, 400), subs="in"),
    "wide": dict(ww=1080, wh=608, wys=(600, 630, 660, 690), subs="below"),
    "w43": dict(ww=1080, wh=810, wys=(500, 530, 560), subs="below"),
})
LAYS = ["sq", "p45", "wide", "w43"]
B.LAYOUTS.update({
    "w32": dict(ww=1080, wh=720, wys=(520, 560, 600), subs="below"),
    "w54": dict(ww=1080, wh=864, wys=(440, 470, 500), subs="below"),
})
LAYS2 = LAYS + ["w32", "w54"]


def moments20() -> list[dict]:
    if ROUND >= 2:
        ms = [m for m in B.moments() if (m.get("round") == ROUND or m.get(f"r{ROUND}"))     # r2 — старый момент с запасом
              and (B.CLIPS / f"{m['id']}.words.json").exists()]
        return sorted(ms, key=lambda m: -m["score"])
    ms = [m for m in B.moments() if m.get("score", 0) >= 7.8 and len(m.get("titles", [])) >= 4 and not m.get("round")
          and (B.CLIPS / f"{m['id']}.words.json").exists()]
    return sorted(ms, key=lambda m: -m["score"])


def old_bank_src() -> dict:
    """Отпечатки прошлых партий по источнику (10 к/с, ±1) — для отбора плана."""
    if not OLD_ACC:
        return {}
    plans = {}
    for d in OLD_ACC:
        w = d.parent
        for p in json.loads((w / "plans.json").read_text(encoding="utf-8")):
            plans[p["key"]] = p
        for f in (w / "replans").glob("*.json"):
            q = json.loads(f.read_text(encoding="utf-8"))
            plans[q["key"]] = q
    out: dict = {}
    for d in OLD_ACC:
        for p in sorted(d.glob("*.npy")):
            pp = plans.get(p.stem)
            if pp is not None:
                src = pp.get("src") or next(m["src"] for m in B.moments() if m["id"] == pp["mid"])
                out.setdefault(src, []).append(np.load(p)[::3])
    return out


# ---------------- план: разнообразные варианты ----------------
def zmin_of(m: dict, lay: str) -> float:
    x0, x1, y0, y1 = B.CROP.get(m.get("crop_key", m["src"])) or m.get("crop") or (0, B.clip_w(m["id"]), 0, 1080)
    L_ = B.LAYOUTS[lay]
    ar = L_["ww"] / L_["wh"]
    return L_["wh"] / min(y1 - y0, int((x1 - x0) / ar))


def lays_of(m: dict) -> list[str]:
    """Раскладки, в которые момент влезает без зума > 1,30 (узкий кадр стримера — не во все)."""
    return [l for l in m.get("layouts", LAYS) if zmin_of(m, l) <= 1.30]


def plan_var(rng: random.Random, m: dict, lay: str) -> dict:
    """Как build_2517.plan, но окно гуляет шире (x ±220, y ±60) — варианты различимы по отпечатку; главное в кадре."""
    x0, x1, y0, y1 = B.CROP.get(m.get("crop_key", m["src"])) or m.get("crop") or (0, B.clip_w(m["id"]), 0, 1080)
    L_ = B.LAYOUTS[lay]
    ww, wh = L_["ww"], L_["wh"]
    ar = ww / wh
    hmax, wmax = y1 - y0, x1 - x0
    ch_max = min(hmax, int(wmax / ar))
    zmin = wh / ch_max
    zmax = 1.30 if L_["subs"] == "in" else max(zmin, min(1.30, zmin * 1.25))
    assert zmin <= 1.35 + 1e-6
    z = rng.uniform(zmin, max(zmin, zmax))
    ch = min(int(wh / z) // 2 * 2, ch_max // 2 * 2)
    cw = int(round(ch * ar)) // 2 * 2
    fx, fy = m.get("fx", 0.5), m.get("fy", 0.5)
    cx = x0 + fx * wmax + rng.uniform(-220, 220)
    cy = y0 + fy * hmax + rng.uniform(-60, 60)
    x = int(min(max(cx - cw / 2, x0), x1 - cw)) // 2 * 2
    y = int(min(max(cy - ch / 2, y0), y1 - ch)) // 2 * 2
    x, y = max(x, x0 + (x0 % 2)), max(y, y0 + (y0 % 2))
    zoom = wh / ch
    assert zoom <= 1.35 + 1e-6, ("зум > 1,35", zoom)
    pz = 1.0
    if m.get("punch") is not None:
        pz = round(min(rng.uniform(1.15, 1.34), 1.35 / max(zoom, 1.0)), 3)
        if pz < 1.08:
            pz = 1.0
    return dict(mid=m["id"], src=m["src"], lay=lay, sub_from=m.get("sub_from", 0), bleep=m.get("bleep", []),
                crop=(x, y, cw, ch), win=(ww, wh), zoom=round(zoom, 3), punch=m.get("punch"), pz=pz,
                pfx=rng.uniform(0.30, 0.70), pfy=rng.uniform(0.30, 0.65), wy=rng.choice(L_["wys"]),
                title=rng.choice(m["titles"]), title_px=rng.choice([74, 80, 86]) + (8 if L_["subs"] == "below" else 0),
                sub_px=rng.choice([68, 72, 76] if L_["subs"] == "below" else [54, 58, 62]),
                sub_col=rng.choice([(255, 255, 255), (255, 255, 255), (255, 220, 40)]),
                sub_up=rng.random() < 0.35, sub_dy=rng.choice([150, 175, 200]))


# ---------------- прогноз отпечатков ----------------
def clip_frames(mid: str) -> tuple[np.ndarray, float]:
    """Кадры куска (FPS_P/с), серые, четверть размера → интегральные изображения (n, H+1, W+1) float64; масштаб."""
    c = B.CLIPS / f"{mid}.mp4"
    w = B.clip_w(mid)
    W2, H2 = w // 4, 270
    step = 30 // FPS_P                                      # ровно кадры 0, 3, 6 … куска (= кадры готового ролика)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(c), "-vf",
                          f"select='not(mod(n\\,{step}))',scale={W2}:{H2}:flags=area,format=gray", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, H2, W2).astype(np.float64)
    ii = np.zeros((len(fr), H2 + 1, W2 + 1))
    ii[:, 1:, 1:] = fr.cumsum(1).cumsum(2)
    return ii, W2 / w


def _S(ii: np.ndarray, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Интеграл в дробных точках (билинейно по интегральному изображению) → (n, *X.shape)."""
    H1, W1 = ii.shape[1] - 1, ii.shape[2] - 1
    X = np.clip(X, 0, W1 - 1e-6)
    Y = np.clip(Y, 0, H1 - 1e-6)
    x0, y0 = np.floor(X).astype(int), np.floor(Y).astype(int)
    fx, fy = X - x0, Y - y0
    return (ii[:, y0, x0] * (1 - fx) * (1 - fy) + ii[:, y0, x0 + 1] * fx * (1 - fy) +
            ii[:, y0 + 1, x0] * (1 - fx) * fy + ii[:, y0 + 1, x0 + 1] * fx * fy)


def _cells(ii: np.ndarray, sc: float, pp: dict, punched: bool) -> np.ndarray:
    x, y, cw, ch = pp["crop"]
    ww, wh = pp["win"]
    r0 = STRIP[0] - pp["wy"] + np.arange(16) * (STRIP[1] - STRIP[0]) / 16
    r1 = r0 + (STRIP[1] - STRIP[0]) / 16
    c0 = np.arange(17) * ww / 17
    c1 = c0 + ww / 17
    if punched:
        pz = pp["pz"]
        cw2, ch2 = int(ww / pz) // 2 * 2, int(wh / pz) // 2 * 2
        px_ = int((ww - cw2) * pp["pfx"]) // 2 * 2
        py_ = int((wh - ch2) * pp["pfy"]) // 2 * 2
        r0, r1 = py_ + r0 * ch2 / wh, py_ + r1 * ch2 / wh
        c0, c1 = px_ + c0 * cw2 / ww, px_ + c1 * cw2 / ww
    sy0, sy1 = (y + r0 * ch / wh) * sc, (y + r1 * ch / wh) * sc
    sx0, sx1 = (x + c0 * cw / ww) * sc, (x + c1 * cw / ww) * sc
    Y0, X0 = np.meshgrid(sy0, sx0, indexing="ij")
    Y1, X1 = np.meshgrid(sy1, sx1, indexing="ij")
    s = _S(ii, X1, Y1) - _S(ii, X0, Y1) - _S(ii, X1, Y0) + _S(ii, X0, Y0)
    return s / ((X1 - X0) * (Y1 - Y0))[None]                  # (n, 16, 17)


def predict(ii: np.ndarray, sc: float, pp: dict, dur: float) -> np.ndarray:
    n = min(len(ii), int(dur * FPS_P))
    ii = ii[:n]
    m = _cells(ii, sc, pp, False)
    if pp.get("punch") is not None and pp.get("pz", 1) > 1:
        k = int(np.ceil(pp["punch"] * FPS_P))
        if k < n:
            m[k:] = _cells(ii[k:], sc, pp, True)
    return (m[:, :, 1:] > m[:, :, :-1]).reshape(n, 256)


def _pm(h: np.ndarray):
    import torch
    return torch.from_numpy(h.astype(np.float32) * 2 - 1)


def pair_frac(q, bank, owners, n_own: int, thr: int, chunk: int = 40000) -> np.ndarray:
    """Доля кадров (в обе стороны, худшая сторона) q, узнанных у каждого владельца банка; банк — кусками (память)."""
    import torch
    if bank is None or n_own == 0:
        return np.zeros(0)
    hit = torch.zeros(len(q), n_own)
    rev = torch.zeros(n_own)
    for c0 in range(0, len(bank), chunk):
        bk, ow = bank[c0:c0 + chunk], owners[c0:c0 + chunk]
        close = ((256 - q @ bk.T) / 2) <= thr
        hit.index_add_(1, ow, close.float())
        rev.index_add_(0, ow, close.any(0).float())
    fwd = (hit > 0).float().sum(0) / len(q)
    cnt = torch.bincount(owners, minlength=n_own).float().clamp(min=1)
    return torch.maximum(fwd, rev / cnt).numpy()


def _cands_moment(mid: str, k_cand: int, seed: int, lays_all: list | None = None, chosen: list | None = None):
    """Процесс-помощник: k_cand планов момента и их прогноз (упакованные биты); chosen — прогноз уже выбранных."""
    m = next(x for x in B.moments() if x["id"] == mid)
    rng = random.Random(f"{seed}_{mid}")
    ii, sc = clip_frames(mid)
    dur = m["b"] - m["a"]
    lays = [l for l in lays_of({**m, "layouts": lays_all or LAYS})]
    assert lays, ("момент не влезает ни в одну раскладку", mid)
    pps, hs = [], []
    for k in range(k_cand):
        pp = plan_var(rng, m, lays[k % len(lays)])
        pps.append(pp)
        hs.append(np.packbits(predict(ii, sc, pp, dur), axis=1))
    ch = [np.packbits(predict(ii, sc, pp, dur), axis=1) for pp in (chosen or [])]
    return pps, hs, ch


TOTAL = 1000
BASE = 50                                                    # на момент (юзер: 20 × 50)
CAP = int(os.environ.get("B2517_CAP", "80"))                 # момент с запасом ёмкости может добрать недостающее


def do_plan(k_cand: int, seed: int, workers: int = 6) -> None:
    import torch
    from concurrent.futures import ProcessPoolExecutor
    torch.set_num_threads(8)
    ms = moments20()
    print(f"моментов: {len(ms)}", [m["id"] for m in ms], flush=True)
    if ROUND == 1:
        assert len(ms) >= 20, "меньше 20 моментов"
        ms = ms[:20]
    global BASE
    BASE = max(BASE, -(-TOTAL // max(1, len(ms))))
    OB = old_bank_src()
    rng = random.Random(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    C: dict[str, tuple] = {}
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(_cands_moment, m["id"], k_cand, seed, LAYS2 if ROUND >= 2 else None): m["id"] for m in ms}
        for f in as_completed(futs):
            C[futs[f]] = f.result()[:2]
            print(f"  прогноз {futs[f]}: {k_cand} кандидатов ({time.time() - t0:.0f} с)", flush=True)
    by_src: dict[str, list] = {}
    for m in ms:
        by_src.setdefault(m["src"], []).append(m)
    sel_by: dict[str, list] = {}
    for src, group in by_src.items():
        queues = []
        for m in group:
            idx = list(range(len(C[m["id"]][0])))
            rng.shuffle(idx)
            queues.append((m["id"], idx))
        order = []                                            # по кругу между моментами источника
        for r in range(max(len(q) for _, q in queues)):
            for mid, q in queues:
                if r < len(q):
                    order.append((mid, q[r]))
        sel_h, sel_o, n_sel, rej = [], [], 0, 0
        for h in OB.get(src, []):                             # прошлые партии этого источника — как уже выбранные
            q = _pm(h)
            sel_o.append(torch.full((len(q),), n_sel, dtype=torch.long))
            sel_h.append(q)
            n_sel += 1
        for mid, i in order:
            if len(sel_by.get(mid, [])) >= CAP:
                continue
            hb = np.unpackbits(C[mid][1][i], axis=1)[:, :256].astype(bool)
            q = _pm(hb)
            if n_sel:
                f = pair_frac(q, torch.cat(sel_h), torch.cat(sel_o), n_sel, THR + MARGIN)
                if f.max() > PAIR_MAX:
                    rej += 1
                    continue
            sel_o.append(torch.full((len(q),), n_sel, dtype=torch.long))
            sel_h.append(q)
            n_sel += 1
            sel_by.setdefault(mid, []).append(C[mid][0][i])
        cnt = ", ".join(f"{m['id']}: {len(sel_by.get(m['id'], []))}" for m in group)
        print(f"  {src}: отказов {rej}, различимых {cnt}  ({time.time() - t0:.0f} с)", flush=True)
    # 50 на момент; где меньше — недостающее добирают моменты с запасом (по рейтингу, по одному по кругу)
    take = {m["id"]: min(BASE, len(sel_by.get(m["id"], []))) for m in ms}
    deficit = TOTAL - sum(take.values())
    while deficit > 0:
        moved = False
        for m in ms:                                          # ms по рейтингу
            if deficit > 0 and take[m["id"]] < len(sel_by.get(m["id"], [])):
                take[m["id"]] += 1
                deficit -= 1
                moved = True
        if not moved:
            break
    if deficit > 0:
        print(f"!!! не хватает {deficit} различимых вариантов — нужно больше кандидатов/моментов", flush=True)
    chosen = []
    for m in ms:
        mine = sel_by.get(m["id"], [])[:take[m["id"]]]
        for j, pp in enumerate(mine):
            pp["title"] = m["titles"][j % len(m["titles"])]
            chosen.append(pp)
    for j, pp in enumerate(chosen):                           # по моменту подряд → чередование даёт ровно 500/500
        pp["tag"] = "TT" if j % 2 == 0 else "YT"
    rng.shuffle(chosen)                                       # моменты вперемешку по ходу сборки
    n = {"TT": 0, "YT": 0}
    for p in chosen:
        n[p["tag"]] += 1
        p["file"] = f"onestate_usa_{p['tag'].lower()}_{NUM0 + n[p['tag']]:04d}_2517.mp4"
        p["key"] = f"{p['tag']}_{NUM0 + n[p['tag']]:04d}"
    for m in ms:
        B.clip_gain(B.CLIPS / f"{m['id']}.mp4")
    PLANS.write_text(json.dumps(chosen, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"ПЛАН: {len(chosen)} роликов (TT {n['TT']}, YT {n['YT']}), по моментам {take}, {time.time() - t0:.0f} с", flush=True)


def do_more(k_cand: int, seed: int, workers: int, pair_max: float) -> None:
    """Добор до 1000: новые кандидаты (больше раскладок) против уже выбранного плана; дописывает plans.json."""
    import torch
    from concurrent.futures import ProcessPoolExecutor
    torch.set_num_threads(8)
    plans = json.loads(PLANS.read_text(encoding="utf-8"))
    ms = moments20() if ROUND >= 2 else moments20()[:20]
    t0 = time.time()
    C = {}
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(_cands_moment, m["id"], k_cand, seed, LAYS2, [p for p in plans if p["mid"] == m["id"]]): m["id"]
                for m in ms}
        for f in as_completed(futs):
            C[futs[f]] = f.result()
            print(f"  прогноз {futs[f]}: {k_cand} кандидатов ({time.time() - t0:.0f} с)", flush=True)
    have = {m["id"]: sum(1 for p in plans if p["mid"] == m["id"]) for m in ms}
    need_total = TOTAL - len(plans)
    by_src: dict[str, list] = {}
    for m in ms:
        by_src.setdefault(m["src"], []).append(m)
    add: dict[str, list] = {}
    unpack = lambda x: _pm(np.unpackbits(x, axis=1)[:, :256].astype(bool))  # noqa: E731
    for src, group in by_src.items():
        sel_h, sel_o, n_sel = [], [], 0
        for h in old_bank_src().get(src, []):
            q = _pm(h)
            sel_o.append(torch.full((len(q),), n_sel, dtype=torch.long))
            sel_h.append(q)
            n_sel += 1
        for m in group:
            for h in C[m["id"]][2]:
                q = unpack(h)
                sel_o.append(torch.full((len(q),), n_sel, dtype=torch.long))
                sel_h.append(q)
                n_sel += 1
        queues = []
        for m in group:
            idx = list(range(len(C[m["id"]][0])))
            random.Random(seed).shuffle(idx)
            queues.append((m["id"], idx))
        order = [(mid, q[r]) for r in range(max(len(q) for _, q in queues)) for mid, q in queues if r < len(q)]
        rej = 0
        for mid, i in order:
            if have[mid] + len(add.get(mid, [])) >= CAP:
                continue
            q = unpack(C[mid][1][i])
            if n_sel:
                f = pair_frac(q, torch.cat(sel_h), torch.cat(sel_o), n_sel, THR + MARGIN)
                if f.max() > pair_max:
                    rej += 1
                    continue
            sel_o.append(torch.full((len(q),), n_sel, dtype=torch.long))
            sel_h.append(q)
            n_sel += 1
            add.setdefault(mid, []).append(C[mid][0][i])
        cnt = ", ".join(f"{m['id']}: +{len(add.get(m['id'], []))}" for m in group)
        print(f"  {src}: отказов {rej}, новых различимых {cnt}  ({time.time() - t0:.0f} с)", flush=True)
    # сначала до 50 на момент, потом остаток — по рейтингу
    take = {m["id"]: min(len(add.get(m["id"], [])), max(0, BASE - have[m["id"]])) for m in ms}
    rest = need_total - sum(take.values())
    while rest > 0:
        moved = False
        for m in ms:
            if rest > 0 and take[m["id"]] < len(add.get(m["id"], [])) and have[m["id"]] + take[m["id"]] < CAP:
                take[m["id"]] += 1
                rest -= 1
                moved = True
        if not moved:
            break
    n = {"TT": sum(1 for p in plans if p["tag"] == "TT"), "YT": sum(1 for p in plans if p["tag"] == "YT")}
    new = []
    for m in ms:
        for j, pp in enumerate(add.get(m["id"], [])[:take[m["id"]]]):
            pp["title"] = m["titles"][(have[m["id"]] + j) % len(m["titles"])]
            new.append(pp)
    random.Random(seed).shuffle(new)
    for pp in new:
        tag = "TT" if n["TT"] < 500 and (n["TT"] <= n["YT"] or n["YT"] >= 500) else "YT"
        n[tag] += 1
        pp["tag"] = tag
        pp["file"] = f"onestate_usa_{tag.lower()}_{NUM0 + n[tag]:04d}_2517.mp4"
        pp["key"] = f"{tag}_{NUM0 + n[tag]:04d}"
    cur = json.loads(PLANS.read_text(encoding="utf-8"))
    tmp = PLANS.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur + new, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, PLANS)
    tot = {m["id"]: have[m["id"]] + take[m["id"]] for m in ms}
    print(f"ДОБОР: +{len(new)} → {len(cur) + len(new)} (TT {n['TT']}, YT {n['YT']}), по моментам {tot}, "
          f"не хватает {max(0, TOTAL - len(cur) - len(new))}, {time.time() - t0:.0f} с", flush=True)


# ---------------- сборка и приёмка ----------------
S = 48
HWDEC = ["-hwaccel", "cuda"] if os.environ.get("B2517_HWDEC", "0") == "1" else []   # NVDEC для проверок медленнее процессора (замер 22.12: 8.7–16.9 с против 5.5–12.8 с)


def _raw(cmd: list[str]) -> bytes:
    return subprocess.run(cmd, capture_output=True).stdout


def punch_frame(punch: float) -> int:
    """Первый кадр с ударом так, как его считает ffmpeg: enable='gte(t,P)', t = i·(1/30) в double."""
    p_ = float(f"{punch:.3f}")
    i = max(0, int(p_ * 30) - 2)
    while i * (1.0 / 30) < p_:
        i += 1
    return i


def _ref(pp: dict, part: float) -> np.ndarray:
    """Эталон сверки из куска: та же цепочка, что в сборке (кроп → окно → удар), одна распаковка."""
    ww, wh = pp["win"]
    x, y, cw, ch = pp["crop"]
    clip = str(B.CLIPS / f"{pp['mid']}.mp4")
    if pp.get("punch") is not None and pp.get("pz", 1) > 1:
        pz = pp["pz"]
        cw2, ch2 = int(ww / pz) // 2 * 2, int(wh / pz) // 2 * 2
        px_ = int((ww - cw2) * pp["pfx"]) // 2 * 2
        py_ = int((wh - ch2) * pp["pfy"]) // 2 * 2
        fc = (f"[0:v]crop={cw}:{ch}:{x}:{y},scale={ww}:{wh},split[p][q];"
              f"[p]crop={ww}:{int(wh * part)}:0:0,scale={S}:{S},format=gray[o1];"
              f"[q]crop={cw2}:{ch2}:{px_}:{py_},scale={ww}:{wh},crop={ww}:{int(wh * part)}:0:0,scale={S}:{S},format=gray[o2]")
        td = NODE.local_dir(WORK / "tmp")
        td.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=td))
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", *HWDEC, "-i", clip, "-filter_complex", fc, "-fps_mode", "passthrough",
                            "-map", "[o1]", "-f", "rawvideo", str(tmp / "r1"), "-map", "[o2]", "-f", "rawvideo", str(tmp / "r2")],
                           check=True)
            b = np.fromfile(tmp / "r1", np.uint8).reshape(-1, S, S).astype(np.float32)
            bz = np.fromfile(tmp / "r2", np.uint8).reshape(-1, S, S).astype(np.float32)
        finally:
            for q in tmp.glob("*"):
                q.unlink()
            tmp.rmdir()
        k0 = punch_frame(pp["punch"])
        return np.concatenate([b[:k0], bz[k0:]])
    b = _raw(["ffmpeg", "-v", "error", *HWDEC, "-i", clip, "-vf", f"crop={cw}:{int(ch * part)}:{x}:{y},scale={S}:{S},format=gray",
              "-fps_mode", "passthrough", "-f", "rawvideo", "-"])
    return np.frombuffer(b, np.uint8).reshape(-1, S, S).astype(np.float32)


def checks(pp: dict, f: Path) -> tuple[list, int, np.ndarray]:
    """Одна распаковка готового: битые кадры (54×96), окно для сверки (48×48, верх 55 %), полоса отпечатка (17×16);
    эталон из куска — параллельно."""
    ww, wh = pp["win"]
    wy = pp["wy"]
    part = 0.55
    with ThreadPoolExecutor(1) as ex:
        fut = ex.submit(_ref, pp, part)
        td = NODE.local_dir(WORK / "tmp")
        td.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=td))
        try:
            fc = (f"[0:v]split=3[a][b][c];[a]scale=54:96,format=rgb24[o1];"
                  f"[b]crop={ww}:{int(wh * part)}:0:{wy},scale={S}:{S},format=gray[o2];"
                  f"[c]crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=17:16:flags=area,format=gray[o3]")
            subprocess.run(["ffmpeg", "-v", "error", "-y", *HWDEC, "-i", str(f), "-filter_complex", fc, "-fps_mode", "passthrough",
                            "-map", "[o1]", "-f", "rawvideo", str(tmp / "o1"), "-map", "[o2]", "-f", "rawvideo", str(tmp / "o2"),
                            "-map", "[o3]", "-f", "rawvideo", str(tmp / "o3")], check=True)
            o1 = np.fromfile(tmp / "o1", np.uint8).reshape(-1, 96, 54, 3)
            a = np.fromfile(tmp / "o2", np.uint8).reshape(-1, S, S).astype(np.float32)
            o3 = np.fromfile(tmp / "o3", np.uint8).reshape(-1, 16, 17).astype(np.int16)
        finally:
            for p in tmp.glob("*"):
                p.unlink()
            tmp.rmdir()
        b = fut.result()
    bad = G.bad_frames_arr(o1)
    # повтор кадра, который есть и в самом куске (запись стримера), — не брак сборки
    rd = np.r_[np.inf, np.abs(np.diff(b, axis=0)).mean((1, 2))]          # rd[i] = |b[i] − b[i−1]|

    def src_rep(i: int) -> bool:
        if not 1 <= i < len(b):
            return False
        nb = [rd[j] for j in (i - 2, i - 1, i + 1, i + 2) if 1 <= j < len(b)]
        return rd[i] < max(0.5, 0.15 * float(np.median(nb)) if nb else 0.5)
    bad = [i for i in bad if not src_rep(i)]
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    D = np.full((n, 7), np.inf, np.float32)                  # D[i, d+3] = |a[i] − b[i+d]|
    for d in range(-3, 4):
        lo, hi = max(0, -d), min(n, n - d)
        D[lo:hi, d + 3] = np.abs(a[lo:hi] - b[lo + d:hi + d]).mean((1, 2))
    j = D.argmin(1) - 3
    shifts = 0
    for i in np.nonzero((j != 0) & (D.min(1) + 0.3 < D[:, 3]))[0]:
        if not _src_dup(b, i, i + j[i]):
            shifts += 1
    h = (o3[:, :, 1:] > o3[:, :, :-1]).reshape(len(o3), -1)
    return bad, shifts, h


def _src_dup(b: np.ndarray, i: int, j: int) -> bool:
    """Кадры i и j почти одинаковы в самом куске (повтор в записи стримера) — не сдвиг сборки."""
    return np.abs(b[i] - b[j]).mean() < 0.6


_CLIP_BAD: dict = {}


def clip_bad(mid: str) -> set:
    if mid not in _CLIP_BAD:
        _CLIP_BAD[mid] = set(G.bad_frames(B.CLIPS / f"{mid}.mp4"))
    return _CLIP_BAD[mid]


import threading
_BANK: dict = {}
_BLOCK = threading.Lock()


def bank_check(pp: dict, h: np.ndarray) -> float:
    """Под общим замком двух машин: доля общих кадров (10 к/с) с КАЖДЫМ принятым роликом партии; ≤ 1 % → в банк."""
    import torch
    if os.environ.get("B2517_FULL") == "1":                 # добивка: все кадры (30 к/с), на видеокарте
        return bank_check_full(pp, h)
    q = _pm(h[::3])
    ACC.mkdir(parents=True, exist_ok=True)
    with _BLOCK, NODE.shared_lock(ACC / ".bank.lock", timeout=900):
        for p in [*sorted(ACC.glob("*.npy")), *(f for d in OLD_ACC for f in sorted(d.glob("*.npy")))]:
            k = p.name if p.parent == ACC else f"old{p.parent.parent.name}_{p.name}"
            if k not in _BANK:
                try:
                    _BANK[k] = _pm(np.load(p)[::3])
                except (OSError, ValueError):
                    continue
        worst = 0.0
        names = [k for k in _BANK if k != f"{pp['key']}.npy"]
        if names:
            hs = [_BANK[k] for k in names]
            own = torch.cat([torch.full((len(x),), i, dtype=torch.long) for i, x in enumerate(hs)])
            f = pair_frac(q, torch.cat(hs), own, len(hs), THR)
            worst = float(f.max())
        if worst > REAL_MAX:
            return worst
        dst = ACC / f"{pp['key']}.npy"
        tmp = dst.with_suffix(".tmp.npy")
        np.save(tmp, h.astype(bool))
        os.replace(tmp, dst)
        _BANK[dst.name] = q
    return worst


_FULL: dict = {}


def bank_check_full(pp: dict, h: np.ndarray) -> float:
    import torch
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    dt = torch.float16 if dev == "cuda" else torch.float32
    q = torch.from_numpy(h.astype(np.float32) * 2 - 1).to(dev, dt)
    with _BLOCK, NODE.shared_lock(ACC / ".bank.lock", timeout=900):
        for p in [*sorted(ACC.glob("*.npy")), *(f for d in OLD_ACC for f in sorted(d.glob("*.npy")))]:
            k = p.name if p.parent == ACC else f"old{p.parent.parent.name}_{p.name}"
            if k not in _FULL and k != f"{pp['key']}.npy":
                _FULL[k] = torch.from_numpy(np.load(p).astype(np.float32) * 2 - 1).to(dev, dt)
        names = [k for k in _FULL if k != f"{pp['key']}.npy"]
        hs = [_FULL[k] for k in names]
        own = torch.cat([torch.full((len(x),), i, dtype=torch.long, device=dev) for i, x in enumerate(hs)])
        bank = torch.cat(hs)
        hit = torch.zeros(len(q), len(hs), device=dev)
        rev = torch.zeros(len(hs), device=dev)
        for c0 in range(0, len(bank), 40000):
            close = ((256 - q @ bank[c0:c0 + 40000].T) / 2) <= THR
            hit.index_add_(1, own[c0:c0 + 40000], close.float())
            rev.index_add_(0, own[c0:c0 + 40000], close.any(0).float())
        cnt = torch.bincount(own, minlength=len(hs)).float().clamp(min=1)
        worst = float(torch.maximum((hit > 0).float().mean(0), rev / cnt).max())
        del bank, hit
        if worst > REAL_MAX:
            return worst
        dst = ACC / f"{pp['key']}.npy"
        tmp = dst.with_suffix(".tmp.npy")
        np.save(tmp, h.astype(bool))
        os.replace(tmp, dst)
        _FULL[dst.name] = q
    return worst


def build_one(pp: dict, stat: dict) -> str:
    if str(B.WORK) not in sys.path:
        sys.path.insert(0, str(B.WORK))
    from fix_titles import fix                               # заголовок влезает в зону над окном
    fix(pp, next(m for m in B.moments() if m["id"] == pp["mid"])["titles"])
    dest = OUT[pp["tag"]] / pp["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    B.render(pp, dest)
    t1 = time.time()
    bad, shifts, h = checks(pp, dest)
    extra = [i for i in bad if not ({i - 1, i, i + 1} & clip_bad(pp["mid"]))]
    if extra or shifts:
        dest.unlink(missing_ok=True)
        stat["брак"] = stat.get("брак", 0) + 1
        raise RuntimeError(f"{pp['file']}: битых {len(extra)}, сдвигов {shifts}")
    worst = bank_check(pp, h)
    if worst > REAL_MAX:
        dest.unlink(missing_ok=True)
        stat["похож"] = stat.get("похож", 0) + 1
        raise RuntimeError(f"{pp['file']}: похож {worst:.1%}")
    stat["ok"] = stat.get("ok", 0) + 1
    return f"{pp['file']} {pp['mid']} {pp['lay']} сборка {t1 - t0:.0f} с, проверка {time.time() - t1:.0f} с, худшая пара {worst:.2%}"


SPARE = os.environ.get("B2517_SPARE", "")                  # добивка: моменты с запасом различимых вариантов


def _replan(pp: dict, m: dict, t: int) -> dict:
    rng = random.Random(f"{pp['key']}_{t}_{SPARE}")
    if SPARE and t >= 2:                                     # тесный момент не проходит — другой момент с запасом
        pick = rng.choice(SPARE.split(","))
        m = next(x for x in B.moments() if x["id"] == pick)
    q = plan_var(rng, m, rng.choice(lays_of(m)))
    for k in ("tag", "file", "key"):
        q[k] = pp[k]
    q["title"] = pp["title"] if q["mid"] == pp["mid"] else rng.choice(m["titles"])
    return q


def _save_replan(q: dict) -> None:
    d = WORK / "replans"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{q['key']}.json").write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")


LAPTOP_SKIP = {"wj_bribe", "wj_drunk", "pablo_robcop"}


def do_render(jobs: int, only: str | None) -> int:
    plans = json.loads(PLANS.read_text(encoding="utf-8"))
    if only:
        plans = [p for p in plans if p["tag"] == only]
    claims = NODE.Claims(CLAIMS)
    prog = NODE.Progress(Path(__file__).name)
    stat: dict = {}
    total = len(plans)
    t0 = time.time()
    done = [0]

    def one(pp):
        key = pp["key"]
        if NODE.REMOTE and pp["mid"] in LAPTOP_SKIP:            # у ноутбука на этих кусках сдвиги/битые — их собирает ПК
            return None
        if not claims.take(key):
            return None
        try:
            if (OUT[pp["tag"]] / pp["file"]).exists() and (ACC / f"{key}.npy").exists():
                claims.done(key)
                return None
            M = {m["id"]: m for m in B.moments()}
            last = None
            for t in range(5):
                q = pp if t == 0 else _replan(pp, M[pp["mid"]], t)
                try:
                    msg = build_one(q, stat)
                    if t:
                        _save_replan(q)
                    claims.done(key)
                    return msg + (f" (вариант {t + 1})" if t else "")
                except RuntimeError as e:
                    last = e
                    print(f"  {key}: {e} → новый вариант", flush=True)
            raise RuntimeError(f"{key}: 5 вариантов не прошли: {last}")
        except BaseException:
            claims.drop(key)
            raise

    tries: dict = {}
    left = list(plans)
    while left:
        with ThreadPoolExecutor(jobs) as ex:
            futs = {ex.submit(one, p): p for p in left}
            for f in as_completed(futs):
                p = futs[f]
                try:
                    msg = f.result()
                    if msg is None:
                        continue
                    done[0] += 1
                    el = (time.time() - t0) / 60
                    print(f"  [{done[0]}] {msg}  {el:.1f} мин, {done[0] / max(el, 0.01):.1f}/мин (эта машина) {stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[p["key"]] = tries.get(p["key"], 0) + 1
                    print(f"  ОШИБКА {p['key']}: {e}\n{traceback.format_exc()[-600:]}", flush=True)
                n_all = sum(1 for q in plans if claims.is_done(q["key"]))
                prog(f"2517 OneState США: сборка + проверка {stat}", n_all, total)
        plans = json.loads(PLANS.read_text(encoding="utf-8"))     # план мог пополниться (добор вариантов)
        if only:
            plans = [p for p in plans if p["tag"] == only]
        total = len(plans)
        left = [p for p in plans if not claims.is_done(p["key"]) and tries.get(p["key"], 0) < 2]
        if NODE.REMOTE:
            left = [p for p in left if p["mid"] not in LAPTOP_SKIP]
        if left and all(claims.busy_elsewhere(p["key"]) for p in left):
            prog(f"2517: жду соседа ({len(left)})", total - len(left), total)
            time.sleep(15)
    n_all = sum(1 for q in plans if claims.is_done(q["key"]))
    print(f"всего готово (все машины): {n_all} из {total}; эта машина {done[0]}, {stat}", flush=True)
    prog("готово", n_all, total)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--cand", type=int, default=140)
    ap.add_argument("--seed", type=int, default=25170)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--more", action="store_true")
    ap.add_argument("--pair-max", type=float, default=PAIR_MAX)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--only", default=None)
    ap.add_argument("--round", type=int, default=1)
    a = ap.parse_args()
    if a.plan:
        do_plan(a.cand, a.seed, a.workers)
    if a.more:
        do_more(a.cand, a.seed, a.workers, a.pair_max)
    if a.render:
        return do_render(a.jobs, a.only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
