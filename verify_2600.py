#!/usr/bin/env python3
"""POST-2600: приёмка партии.
  1. Сходство всех пар по КАЖДОМУ кадру — check_uniq_allframes (целый кадр 0–1920, порог 40) по 400 + запасу.
     Пара > 1 % (общих кадров / меньший ролик) — один из пары заменяется запасным, который ни с кем не похож.
  2. Покадровая сверка с планом по тем же отпечаткам: настоящий кадр k против прогноза кадра k (plan_2600.compose).
     - сдвиг: ≥ 4 кадров подряд ближе к прогнозу k±1, чем к k;
     - повтор: кадр = предыдущему (≤ 2 бит), а по плану там движение (≥ 16 бит);
     - чужой/пустой кадр: расхождение с прогнозом > max(100, среднее + 60).
  python verify_2600.py            → output/_work/2600/verify.json (брак, замены)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2600_os_wraps as B  # noqa: E402

HC = B.WORK / "uniq" / "hc_full.npz"
PAIRS = B.WORK / "uniq" / "pairs_full.json"
LIMIT = 0.01                                                  # юзер: схожесть любой пары 0–1 %


def frame_check(rows: list[dict]) -> dict:
    import torch
    import plan_2600 as P
    hc = dict(np.load(HC, allow_pickle=True)["d"].item())
    st = P.Store()
    bad = {}
    for i, v in enumerate(rows, 1):
        f = B.out_path(v).resolve()
        c = hc.get(str(f))
        if c is None:
            bad[str(f)] = "нет отпечатка"
            continue
        R = torch.tensor(c[0][:, 0].astype(bool), device="cuda")
        L = {} if v["c"] == "F" else P.mk_layers_cached(v)
        Q = P.predict(st, v, L, sub=1)[0][0]
        if abs(len(R) - len(Q)) > 2:
            bad[str(f)] = f"кадров {len(R)}, по плану {len(Q)}"
            continue
        k = min(len(R), len(Q))
        R, Q = R[:k], Q[:k]
        e0 = (R != Q).sum(1).float()
        em = torch.full_like(e0, 999)
        ep = torch.full_like(e0, 999)
        em[1:] = (R[1:] != Q[:-1]).sum(1).float()
        ep[:-1] = (R[:-1] != Q[1:]).sum(1).float()
        sh = (torch.minimum(em, ep) + 8 < e0).cpu().numpy()
        run = worst = 0
        for x in sh:
            run = run + 1 if x else 0
            worst = max(worst, run)
        dr = (R[1:] != R[:-1]).sum(1)
        dq = (Q[1:] != Q[:-1]).sum(1)
        dup = torch.nonzero((dr <= 2) & (dq >= 16)).flatten().cpu().numpy() + 1
        far = torch.nonzero(e0 > max(100.0, float(e0.mean()) + 60)).flatten().cpu().numpy()
        why = []
        if worst >= 4:
            why.append(f"сдвиг {worst} кадров подряд")
        if len(dup):
            why.append(f"повтор кадра {dup[:8].tolist()}")
        if len(far):
            why.append(f"чужой кадр {far[:8].tolist()}")
        if why:
            bad[str(f)] = "; ".join(why)
        if i % 40 == 0:
            print(f"сверка кадров {i}/{len(rows)}, брак {len(bad)}", flush=True)
    return bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = B.rows()
    main_rows = [v for v in rows if v["plat"] != "RES"]
    res_rows = [v for v in rows if v["plat"] == "RES" and B.out_path(v).exists()]
    dirs = sorted({str(B.out_path(v).parent) for v in main_rows}) + ([str(B.WORK / "reserve")] if res_rows else [])
    r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "check_uniq_allframes.py"), *dirs, "--strip", "0", "1920",
                        "--hash-cache", str(HC), "--pairs-out", str(PAIRS)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(r.stdout[-1200:], r.stderr[-600:], flush=True)
    hc = dict(np.load(HC, allow_pickle=True)["d"].item())
    nfr = {k: len(v[0]) for k, v in hc.items()}
    fails = {}
    for a, b, cnt in json.loads(PAIRS.read_text(encoding="utf-8")).get("pairs", []):
        s = cnt / min(nfr[a], nfr[b])
        if s > LIMIT:
            fails.setdefault(a, {})[b] = s
            fails.setdefault(b, {})[a] = s
    main_f = {str(B.out_path(v).resolve()) for v in main_rows}
    res_f = [str(B.out_path(v).resolve()) for v in res_rows]
    # главные пары > 1 %: убираем того, у кого больше плохих пар, пока главные чисты
    drop = []
    live = set(main_f)
    while True:
        cnt = {f: sum(1 for g in fails.get(f, {}) if g in live) for f in live}
        worst = max(cnt, key=cnt.get) if cnt else None
        if not worst or cnt[worst] == 0:
            break
        live.discard(worst)
        drop.append(worst)
    repl = {}
    for f in drop:
        for g in res_f:
            if g in repl.values():
                continue
            if not any(h in live for h in fails.get(g, {})):
                repl[f] = g
                live.add(g)
                break
    worst_pair = max((s for f in live for g, s in fails.get(f, {}).items() if g in live), default=0.0)
    print(f"пар > 1 %: убрать {len(drop)}, замен из запаса {len(repl)}; худшая пара после замен {worst_pair * 100:.2f} %",
          flush=True)
    bad = frame_check(main_rows + res_rows)
    print(f"сверка кадров с планом: брак {len(bad)}", flush=True)
    for f, why in list(bad.items())[:20]:
        print(" ", Path(f).name, why, flush=True)
    out = dict(drop=drop, repl=repl, bad=bad, unreplaced=[f for f in drop if f not in repl],
               worst_after=worst_pair)
    (B.WORK / "verify.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
