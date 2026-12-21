#!/usr/bin/env python3
"""1695 Global Work: папка на каждого креатора (девушка A / B), в каждой 10 текстволлов на клипах только этой девушки.
Тексты, рендер и музыка — из build_1695_gw_walls.py; окна времени/зум/зеркало сдвинуты относительно сданных 36.

  python build_1695_creators.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1695_gw_walls as G  # noqa: E402

OUT = ROOT / "output" / "1695_globalwork_creators"
N = 10
GUY = ROOT / "downloads" / "gw_wall" / "proxy"           # парень: HLG → SDR 1080×1920 (hable npl=120)
CREATORS = {"A": G.FW.CLIPS["A"], "B": G.FW.CLIPS["B"], "guy": sorted(p.stem for p in GUY.glob("*.mp4"))}


def proxies() -> None:
    """Девушки и парень в одной папке прокси (жёсткие ссылки) — render() берёт клип из G.PROXY."""
    import os
    allp = G.WORK / "proxy_all"
    allp.mkdir(parents=True, exist_ok=True)
    for src in (G.PROXY, GUY):
        for p in src.glob("*.mp4"):
            if not (allp / p.name).exists():
                os.link(p, allp / p.name)
    G.PROXY = allp


def usable() -> dict[str, tuple[float, float]]:
    us = G.usable_all()
    cp = G.WORK / "usable_guy.json"
    if not cp.exists():
        import os
        lk = G.WORK / "proxy_mov"
        for c in CREATORS["guy"]:
            if not (lk / f"{c}.MOV").exists():
                os.link(GUY / f"{c}.mp4", lk / f"{c}.MOV")
        G.WL.SRC = lk
        cp.write_text(json.dumps({c: G.WL.usable_range(c) for c in CREATORS["guy"]}), encoding="utf-8")
    us.update({k: tuple(v) for k, v in json.loads(cp.read_text(encoding="utf-8")).items()})
    return us


def plan() -> list[dict]:
    us = usable()
    tx = G.texts()
    tids = sorted(tx)
    old = {(r["clip"], round(r["start"], 1)) for r in
           json.loads((G.OUT / "manifest.json").read_text(encoding="utf-8"))} if (G.OUT / "manifest.json").exists() else set()
    rows = []
    for c in CREATORS["guy"]:
        G.LOOK.setdefault(c, c)
    for gi, g in enumerate(CREATORS):
        clips = [c for c in CREATORS[g] if us[c][1] - us[c][0] >= G.DUR + 0.2]
        mine = tids[gi * 2:] + tids[:gi * 2]               # A и B берут немного разные наборы из 12 текстов
        uses = {c: 0 for c in clips}
        prev = None
        for k, tid in enumerate(mine[:N]):
            c = min(clips, key=lambda x: (x == prev, uses[x], G.LOOK[x] == G.LOOK.get(prev), clips.index(x)))
            prev = c
            u = uses[c]
            uses[c] += 1
            a, b = us[c]
            room = max(0.0, (b - a) - G.DUR)
            start = a + room * ((0.6 + 0.29 * u) % 1.0)
            if (c, round(start, 1)) in old:
                start = a + room * ((0.85 + 0.29 * u) % 1.0)
            fit = G.fit(tx[tid], *G.region(c, 1.0))
            txt, px, h = fit
            top, bot = G.region(c, 1.0)
            dv = round(min(G.DUR, G.ref_dur(G.SOUND) - 0.05), 3)
            rows.append(dict(name=f"{g}_{k + 1:02d}_{tid}", folder=f"1695_globalwork_creator_{g}_{N}", tid=tid, group=g,
                             clip=c, start=round(start, 2), zoom=(1.04, 1.1, 1.0)[u % 3], mirror=(u + k + 1) % 2,
                             track=G.SOUND, moff=0.0, dur=dv, px=px, y=int(top + (bot - top - h) / 2), wall=txt))
    return rows


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    proxies()
    rows = plan()
    if "--only" in sys.argv:
        rows = [r for r in rows if r["group"] == sys.argv[sys.argv.index("--only") + 1]]

    def one(r):
        d = G.render(r, OUT / r["folder"])
        return d

    with ThreadPoolExecutor(6) as ex:
        for r, d in zip(rows, ex.map(one, rows)):
            print(f"  {r['folder']}/{d.name}  {r['clip']} @{r['start']} z{r['zoom']}{' зерк' if r['mirror'] else ''} {r['px']}px",
                  flush=True)
    for f in {r["folder"] for r in rows}:
        (OUT / f / "manifest.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "wall"} for r in rows
                                                           if r["folder"] == f], indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"готово: {len(rows)} → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
