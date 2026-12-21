#!/usr/bin/env python3
"""POST-2373: пересборка роликов из пар «похожи по окну игры» (> 2 кадров из 270 при пороге 40).

Почему были пары: B.batch при браке кадров брал НОВЫЙ план без проверки отпечатков (make_job + пустой Planner) — такие
ролики совпали с другими. Здесь: минимальный набор роликов (по одному из каждой пары, жадно) → новые планы с проверкой
отпечатков против планов всех остальных (как plan_2373) → сборка; брак кадров — следующий проверенный кандидат, не
случайный план. Потом check_uniq_allframes с кэшем отпечатков (пересчитываются только новые файлы).

  python fix_2373.py --pairs output/_work/2373/pairs_game.json [--jobs 8]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2373 as M  # noqa: E402
import plan_2373 as PL  # noqa: E402

B = M.B


def key_of(p: str) -> str:
    m = re.search(r"onestate_(tt|yt)_(\d+)_2373", p)
    return f"{m.group(1)}{int(m.group(2))}"


def cover(pairs: list) -> list[str]:
    edges = [(key_of(a), key_of(b)) for a, b, c in pairs if c > 2]
    out = []
    while edges:
        cnt = Counter(k for e in edges for k in e)
        k = cnt.most_common(1)[0][0]
        out.append(k)
        edges = [e for e in edges if k not in e]
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default=str(M.WORK / "pairs_game.json"))
    ap.add_argument("--seed", type=int, default=23730)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--cands", type=int, default=40)
    ap.add_argument("--thr", type=int, default=48)
    a = ap.parse_args()
    redo = cover(json.loads(Path(a.pairs).read_text(encoding="utf-8"))["pairs"])
    print("пересобрать:", len(redo), redo, flush=True)
    if not redo:
        return 0
    plans_p = M.WORK / f"plans_{a.seed}.json"
    plans = json.loads(plans_p.read_text(encoding="utf-8"))
    srcs = B.sources()
    srcmap = {s["path"]: s for s in srcs}
    t0 = time.time()
    store, off = PL.load_store(srcs)
    print(f"исходники в видеокарте: {time.time() - t0:.0f} с", flush=True)
    keep = [k for k in plans if k not in redo]
    bank = torch.cat([PL.hashes(store, off, srcmap, [plans[k] for k in keep[i:i + 200]]).reshape(-1, 256).half()
                      for i in range(0, len(keep), 200)])
    bsum = bank.sum(1)
    planner = B.Planner(srcs, M.WORK / "used_fix_tmp.json")
    cands: dict[str, list] = {}
    for key in redo:
        tag, n = key[:2], int(key[2:])
        cs = []
        for c in range(a.cands * 3):
            planner.used = {}
            j = M.make_job(n, tag, f"{a.seed}fix{c}", planner)
            if j:
                cs.append(j)
            if len(cs) >= a.cands:
                break
        H = PL.hashes(store, off, srcmap, cs)
        Hh = H.reshape(-1, 256).half()
        hs = Hh.sum(1)
        best = torch.full((len(Hh),), 256.0, device=PL.DEV, dtype=torch.half)
        for b0 in range(0, len(bank), 32768):
            d = torch.addmm(hs[:, None] + bsum[None, b0:b0 + 32768], Hh, bank[b0:b0 + 32768].T, alpha=-2)
            best = torch.minimum(best, d.min(1).values)
        near = (best.reshape(len(cs), 90) <= a.thr).sum(1).tolist()
        ok = [(cs[i], H[i]) for i in sorted(range(len(cs)), key=lambda i: near[i]) if near[i] == 0]
        cands[key] = ok
        if ok:                                             # первый кандидат — сразу в банк (следующие его учтут)
            bank = torch.cat([bank, ok[0][1].half()])
            bsum = torch.cat([bsum, ok[0][1].half().sum(1)])
        print(f"{key}: чистых кандидатов {len(ok)}", flush=True)
    del store
    torch.cuda.empty_cache()

    def one(key: str) -> str:
        tag, n = key[:2], int(key[2:])
        dest = M.out_dir(tag, 500) / f"onestate_{tag}_{n:04d}_2373.mp4"
        for j, _ in cands[key][:6]:
            tmp = dest.with_name(dest.stem + ".fix.mp4")
            M.build(j, tmp)
            bad = M.check(tmp)
            if not bad:
                tmp.replace(dest)
                plans[key] = j
                return f"{key}: пересобран"
            tmp.unlink(missing_ok=True)
        return f"{key}: НЕ ВЫШЛО (брак у всех кандидатов)"

    with ThreadPoolExecutor(a.jobs) as ex:
        for msg in ex.map(one, redo):
            print(msg, flush=True)
    plans_p.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
    (M.WORK / "fixed_keys.json").write_text(json.dumps(redo), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
