#!/usr/bin/env python3
"""POST-2373: план всего набора ДО рендера — куски игры так, чтобы любая пара роликов совпадала ≤ 1 % кадров.

Отпечаток кадра игры — dHash 16×16 (17×16 средних, как core.uniq_fast.real_hash) по ОКНУ ИГРЫ (кроп исходника):
в ролике окно игры = этот кроп, растянутый на карточку/полосу, поэтому прогноз по кропу строже проверки готового кадра.
Кадры исходников (10 к/с, 192×192 серые) — один раз в видеокарту; кандидаты считаются пачкой (roi_align).
Отбор жадный по слотам: кандидат принимается, если ни один его кадр не ближе THR бит ни к одному кадру принятых.

  python plan_2373.py --tt 500 --yt 500 [--cands 24] [--thr 48]
→ output/_work/2373/plans_<seed>.json (читает build_2373.py --batch) + отчёт ёмкости.
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from torchvision.ops import roi_align

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2373 as M  # noqa: E402

B = M.B
S, FPS_S = 192, 10
DEV = "cuda"


def load_store(srcs: list[dict]) -> tuple[torch.Tensor, dict]:
    """Все исходники: 10 к/с, 192×192 серые → один тензор uint8 на видеокарте; off[path] = (первый кадр, кадров)."""
    def one(s):
        p = ROOT / s["path"]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", f"{S}x{S}", "-i", str(p),
                              "-t", f"{s.get('lo', 0) + s['dur']:.3f}", "-vf", f"fps={FPS_S},format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        return s["path"], np.frombuffer(raw, np.uint8).reshape(-1, S, S)
    parts, off, n = [], {}, 0
    with ThreadPoolExecutor(4) as ex:
        for path, a in ex.map(one, srcs):
            off[path] = (n, len(a))
            parts.append(a)
            n += len(a)
    return torch.from_numpy(np.concatenate(parts)).to(DEV), off


def hashes(store: torch.Tensor, off: dict, srcmap: dict, jobs: list[dict]) -> torch.Tensor:
    """[кандидатов, 90, 256] (bool) — кадры каждые 0,1 с по кускам плана."""
    idx, boxes = [], []
    for j in jobs:
        k = 0
        for sg in j["segs"]:
            s = srcmap[sg["src"]]
            o, cnt = off[sg["src"]]
            sx, sy = S / s["w"], S / s["h"]
            x, y, w, h = sg["crop"]
            nfr = round(sg["dur"] * FPS_S)
            for f in range(nfr):
                if k >= 90:
                    break
                fi = min(cnt - 1, round((sg["t0"] + f / FPS_S) * FPS_S))
                idx.append(o + fi)
                boxes.append((x * sx, y * sy, (x + w) * sx, (y + h) * sy))
                k += 1
        while k < 90:                                   # округление границ — повторить последний кадр
            idx.append(idx[-1])
            boxes.append(boxes[-1])
            k += 1
    out = []
    gi = torch.tensor(idx, device=DEV)
    bx = torch.tensor(boxes, dtype=torch.float32, device=DEV)
    for s0 in range(0, len(idx), 2400):
        q = gi[s0:s0 + 2400]
        u, inv = torch.unique(q, return_inverse=True)
        img = store[u].float()[:, None]
        b = torch.cat([inv.float()[:, None], bx[s0:s0 + 2400]], 1)
        cells = roi_align(img, b, (16, 17), spatial_scale=1.0, sampling_ratio=-1, aligned=True)[:, 0]
        out.append(cells[:, :, 1:] > cells[:, :, :-1])
    h = torch.cat(out).reshape(len(jobs), 90, 256)
    return h


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--seed", type=int, default=23730)
    ap.add_argument("--cands", type=int, default=24)
    ap.add_argument("--thr", type=int, default=48)
    ap.add_argument("--allow", type=int, default=0, help="сколько кадров (из 90) кандидата могут быть ближе thr")
    ap.add_argument("--zmax", type=float, default=1.35)
    a = ap.parse_args()
    M.ensure_sources()
    srcs = B.sources()
    srcmap = {s["path"]: s for s in srcs}
    t0 = time.time()
    store, off = load_store(srcs)
    print(f"исходники: {len(srcs)} файлов, {len(store)} кадров 10 к/с, {store.numel() / 1e9:.2f} ГБ, "
          f"{time.time() - t0:.0f} с", flush=True)
    planner = B.Planner(srcs, M.WORK / "used_plan_tmp.json")
    planner.used = {}                                   # занятость решает банк отпечатков, а не пересечение кропов
    bank = torch.zeros((0, 256), dtype=torch.half, device=DEV)
    bsum = torch.zeros((0,), dtype=torch.half, device=DEV)
    plans, slots = {}, [("tt", n) for n in range(1, a.tt + 1)] + [("yt", n) for n in range(1, a.yt + 1)]
    rng_order = random.Random(a.seed)
    rng_order.shuffle(slots)                            # TT и YT вперемешку: хвост не достаётся одной площадке
    fails, tried = [], 0
    for si, (tag, n) in enumerate(slots):
        cands = []
        for c in range(a.cands * 3):
            j = M.make_job(n, tag, f"{a.seed}c{c}", planner)
            planner.used = {}
            if j:
                cands.append(j)
            if len(cands) >= a.cands:
                break
        tried += len(cands)
        H = hashes(store, off, srcmap, cands)                       # [K, 90, 256]
        Hh = H.reshape(-1, 256).half()
        hs = Hh.sum(1)
        if len(bank):
            best = torch.full((len(Hh),), 256.0, device=DEV, dtype=torch.half)
            for b0 in range(0, len(bank), 32768):
                d = torch.addmm(hs[:, None] + bsum[None, b0:b0 + 32768], Hh, bank[b0:b0 + 32768].T, alpha=-2)
                best = torch.minimum(best, d.min(1).values)
            near = (best.reshape(len(cands), 90) <= a.thr).sum(1)
            # внутри своего ролика кадры не считаем: в банке только принятые
            order = torch.argsort(near.float() * 1000 + torch.arange(len(cands), device=DEV).float())
            k = int(order[0])
            if int(near[k]) > a.allow:
                fails.append(f"{tag}{n}")
                continue
        else:
            k = 0
        j = cands[k]
        plans[f"{tag}{n}"] = j
        hk = H[k].half()
        bank = torch.cat([bank, hk])
        bsum = torch.cat([bsum, hk.sum(1)])
        if (si + 1) % 50 == 0:
            print(f"{si + 1}/{len(slots)}: принято {len(plans)}, не сложилось {len(fails)}, "
                  f"{time.time() - t0:.0f} с", flush=True)
            B.prog("2373 OneState: план уникальности", si + 1, len(slots))
    pth = M.WORK / f"plans_{a.seed}.json"
    pth.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    print(f"ИТОГ: принято {len(plans)} из {len(slots)}, не сложилось {len(fails)} (порог {a.thr} бит, допуск {a.allow} "
          f"кадров из 90, кандидатов на слот {a.cands}), {time.time() - t0:.0f} с → {pth}")
    (M.WORK / f"plan_fails_{a.seed}.json").write_text(json.dumps(fails), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
