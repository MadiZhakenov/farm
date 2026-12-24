#!/usr/bin/env python3
"""POST-2600: план всего набора ДО рендера (подход core/plan_first) — сходство пар 0–1 % (юзер 24.12).

Прогноз отпечатков каждого кандидата на видеокарте без рендера: кадры 3 роликов клиента и слаймов распакованы один
раз в видеопамять (серые, 1/4 размера), слои — те же lay_* сборщика, кадр складывается в torch → dHash 16×17 + зеркало
на трёх полосах (0–1920, 450–930, 200–1540), как check_uniq_allframes.
  1. calib  — прогноз против настоящих отпечатков тестов (ошибка в битах → запас порога);
  2. plan   — кандидаты × концепции × ролики → жадный отбор: с каждым уже выбранным общих кадров ≤ PAIR_MAX
              (в обе стороны, по каждой полосе), → output/_work/2600/plan.json.
  python plan_2600.py calib | plan [--target 440]
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2600_os_wraps as B  # noqa: E402

S = 4
W4, H4 = B.W // S, B.H // S
STRIPS = [(0, 1920), (450, 930), (200, 1540)]
CAND = B.WORK / "cand"
PROG = ROOT / "output" / "_work" / "_qa_progress"
SUB = 2                       # отбор — каждый 2-й кадр (≈ половина настоящих совпадений)


def prog(stage: str, done: int, total: int) -> None:
    import os
    try:
        PROG.mkdir(parents=True, exist_ok=True)
        (PROG / f"{os.getpid()}.json").write_text(json.dumps(dict(stage=f"POST-2600 план: {stage}", done=done, total=total),
                                                             ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# ---------------- слои (процессами) ----------------
def cid(v: dict) -> str:
    return f"{v['c']}{v['src']}_{v['seed']}"


def mk_layers(v: dict) -> dict:
    if v["c"] == "F":
        return {}
    d = CAND / cid(v)
    d.mkdir(parents=True, exist_ok=True)
    L = {"A": B.lay_A, "B": B.lay_B, "D": B.lay_D, "E": B.lay_E, "G": B.lay_G, "C": B.lay_C}[v["c"]](v, d)
    if "chat" in L:
        L["chat"] = [str(p) for p in L["chat"]]
    L["dir"] = str(d)
    return L


# ---------------- видеокарта ----------------
import torch  # noqa: E402
import torch.nn.functional as Fn  # noqa: E402

DEV = "cuda"


def decode_gray(path: Path) -> torch.Tensor:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf",
                          f"fps={B.FPS},scale={W4}:{H4}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    return torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, H4, W4).copy()).to(DEV)


GW, GH = 320, 180                                         # геймплей 16:9 — в 1/6 (1080p) и 1/8 (1440p)


def decode_gp(path: Path) -> torch.Tensor:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf",
                          f"fps={B.FPS},scale={GW}:{GH}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    return torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, GH, GW).copy())


class Store:
    """Исходники — в видеопамяти (1/4, серые); слаймы и геймплей — в обычной памяти (видеокарта делится с другими)."""

    def __init__(self):
        t0 = time.time()
        self.src = {k: decode_gray(p) for k, p in B.SRC0.items()}
        self.sl = {n: decode_gray(B.SLIME / n).cpu() for n in B.SLIMES}
        torch.cuda.empty_cache()
        self.gp = {n: decode_gp(B.GAMEPLAY / n) for n in B.GP}
        print("кадры в видеопамяти:", {k: len(v) for k, v in self.src.items()}, {k: len(v) for k, v in self.sl.items()},
              f"{time.time() - t0:.0f} с", flush=True)


def layer(path: str | Path) -> tuple[torch.Tensor, torch.Tensor]:
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    im = im.resize((max(1, round(w / S)), max(1, round(h / S))), Image.Resampling.BOX)
    a = np.asarray(im, np.float32)
    y = 16 + (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]) * 219 / 255
    return torch.tensor(y, device=DEV, dtype=torch.half), torch.tensor(a[..., 3] / 255, device=DEV, dtype=torch.half)


def paste(cv: torch.Tensor, im: torch.Tensor, x: float, y: float, al: torch.Tensor | None = None) -> None:
    """cv [T,H4,W4]; im [T,h,w] или [h,w]; x, y — в полных пикселях."""
    x, y = round(x / S), round(y / S)
    h, w = im.shape[-2:]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W4, x + w), min(H4, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    src = im[..., y0 - y:y1 - y, x0 - x:x1 - x]
    if al is None:
        cv[:, y0:y1, x0:x1] = src
    else:
        a = al[y0 - y:y1 - y, x0 - x:x1 - x]
        cv[:, y0:y1, x0:x1] = cv[:, y0:y1, x0:x1] * (1 - a) + src * a


def rs(fr: torch.Tensor, w: float, h: float) -> torch.Tensor:
    return Fn.interpolate(fr[:, None].half(), size=(max(1, round(h / S)), max(1, round(w / S))), mode="area")[:, 0]


def blur_bg(part: torch.Tensor, dark: float) -> torch.Tensor:
    """Как граф: кадр → 288×512 → boxblur 6 → весь кадр → темнее (в 1/4: 72×128, окно 3)."""
    sm = Fn.interpolate(part[:, None], size=(128, 72), mode="area")
    sm = Fn.avg_pool2d(sm, 3, 1, 1, count_include_pad=False)
    cv = Fn.interpolate(sm, size=(H4, W4), mode="bilinear", align_corners=False)[:, 0]
    return (cv - dark).clamp(16, 235)


def gp_bg(st: Store, v: dict, idx: np.ndarray, dark: float) -> torch.Tensor:
    g = st.gp[v["gp"]]
    gw0, gh0, _ = B.GP[v["gp"]]
    f = GW / gw0
    gi = np.minimum(math.ceil(v["gss"] * B.FPS) + idx, len(g) - 1)
    part = g[torch.from_numpy(gi)][:, :, round(v["gx"] * f):round((v["gx"] + gh0 * 9 / 16) * f)].to(DEV).half()
    return blur_bg(part, dark)


def compose(st: Store, v: dict, L: dict, idx: np.ndarray) -> torch.Tensor:
    """Кадры idx готового ролика (серые, 1/4) — как граф ffmpeg в B.build()."""
    c, src = v["c"], st.src[v["src"]]
    n = len(idx)
    if c == "F":
        segs, out = B.RECUT[v["src"]], []
        starts = np.cumsum([0] + [round((b - a) * B.FPS) for a, b in segs])
        for k in idx:
            i = int(np.searchsorted(starts, k, side="right") - 1)
            out.append(min(len(src) - 1, round(segs[i][0] * B.FPS) + int(k - starts[i])))
        fr = src[torch.tensor(out, device=DEV)].half()
        seg_of = np.searchsorted(starts, idx, side="right") - 1
        cv = torch.empty_like(fr)
        for i, (z, side) in enumerate(v["zooms"]):
            m = torch.tensor(np.nonzero(seg_of == i)[0], device=DEV)
            if not len(m):
                continue
            cwz, chz = B.even(B.W / z), B.even(B.H / z)
            xo = {"c": (B.W - cwz) // 2, "l": int((B.W - cwz) * 0.18), "r": int((B.W - cwz) * 0.82)}[side]
            yo = (B.H - chz) // 2
            part = fr[m][:, round(yo / S):round((yo + chz) / S), round(xo / S):round((xo + cwz) / S)]
            cv[m] = Fn.interpolate(part[:, None], size=(H4, W4), mode="bilinear", align_corners=False)[:, 0]
        return cv
    fi = torch.tensor(np.minimum(idx, len(src) - 1), device=DEV)
    if c in "ACG":
        if v.get("bg") == "gp":
            cv = gp_bg(st, v, idx, 48)
        else:
            bg, _ = layer(Path(L["dir"]) / "bg.png")
            cv = bg[None].repeat(n, 1, 1)
        x, y, cw, ch = L["card"]
        paste(cv, rs(src[fi], cw, ch), x, y)
        tp, ta = layer(Path(L["dir"]) / "top.png")
        paste(cv, tp, L["top"][0], L["top"][1], ta)
        if c == "G":
            t = idx / B.FPS
            st_i = np.floor((t - 1.0) / v["step"]).astype(int)
            cx, cy = L["chat_xy"]
            for k in np.unique(st_i):
                if k < 0 or k >= len(L["chat"]):
                    continue
                m = torch.tensor(np.nonzero(st_i == k)[0], device=DEV)
                sub = cv[m]
                cp, ca = layer(L["chat"][k])
                paste(sub, cp, cx, cy, ca)
                cv[m] = sub
        return cv
    if c == "D":
        sx, sy, sw, sh = L["screen"]
        if "bgz" in v:
            bx, by, bw, bh = v["bgx"], v["bgy"], B.even(B.W / v["bgz"]), B.even(B.H / v["bgz"])
        else:
            bx, by = v["bgdx"], v["bgdy"]
            bw, bh = B.W - 2 * abs(bx) - 2, B.H - 2 * abs(by) - 2
        if v.get("bg") == "gp":
            cv = gp_bg(st, v, idx, 35)
        else:
            part = src[fi][:, round(by / S):round((by + bh) / S), round(bx / S):round((bx + bw) / S)].half()
            cv = blur_bg(part, 35)
        sp_, sa = layer(Path(L["dir"]) / "shadow.png")
        paste(cv, sp_, 0, 0, sa)
        paste(cv, rs(src[fi], sw, sh), sx, sy)
        pp, pa = layer(Path(L["dir"]) / "phone.png")
        paste(cv, pp, L["phone"][0], L["phone"][1], pa)
        tp, ta = layer(Path(L["dir"]) / "title.png")
        paste(cv, tp, L["title"][0], L["title"][1], ta)
        return cv
    if c in "BE":
        sp = v["split"]
        band = B.H - sp if c == "B" else sp
        ay, sy = (sp, 0) if c == "B" else (0, sp)
        sh_ = B.H - band
        sly = (B.H - sh_) // 2 + v["sldy"]
        y0, rh = v["rows"]
        aw = v["aw"]
        sl = st.sl[v["slime"]]
        si = torch.from_numpy(np.minimum(math.ceil(v["slss"] * B.FPS) + idx, len(sl) - 1))   # -ss: первый кадр — следующий
        cv = torch.full((n, H4, W4), 16.0, device=DEV, dtype=torch.half)
        paste(cv, sl[si][:, round(sly / S):round((sly + sh_) / S)].to(DEV).half(), 0, sy)
        rows = src[fi][:, round(y0 / S):round((y0 + rh) / S)].half()
        if aw < B.W:
            fl = Fn.interpolate(rows[:, None], size=(round(band / S), W4), mode="area")
            fl = Fn.avg_pool2d(fl, 11, 1, 5, count_include_pad=False)[:, 0]
            paste(cv, (fl - 40).clamp(16, 235), 0, ay)
        paste(cv, rs(rows, aw, band), (B.W - aw) // 2, ay)
        tp, ta = layer(Path(L["dir"]) / "top.png")
        paste(cv, tp, L["top"][0], L["top"][1], ta)
        return cv
    raise ValueError(c)


def n_frames(v: dict) -> int:
    if v["c"] == "F":
        return sum(round((b - a) * B.FPS) for a, b in B.RECUT[v["src"]])
    return round(B.DUR[v["src"]] * B.FPS)


def dhash(fr: torch.Tensor) -> list[tuple[torch.Tensor, torch.Tensor]]:
    """→ по полосам (h, m) [T, 256] bool — как core.uniq_fast.real_hash."""
    out = []
    for s0, s1 in STRIPS:
        x = fr[:, round(s0 / S):round(s1 / S)].float()
        p = Fn.adaptive_avg_pool2d(x[:, None], (16, 17))[:, 0]
        h = (p[:, :, 1:] > p[:, :, :-1]).reshape(len(p), -1)
        q = p.flip(-1)
        m = (q[:, :, 1:] > q[:, :, :-1]).reshape(len(p), -1)
        out.append((h, m))
    return out


def predict(st: Store, v: dict, L: dict, sub: int = SUB) -> list[tuple[torch.Tensor, torch.Tensor]]:
    idx = np.arange(0, n_frames(v), sub)
    res = None
    for a in range(0, len(idx), 300):                         # кусками: память видеокарты
        hs = dhash(compose(st, v, L, idx[a:a + 300]))
        res = hs if res is None else [(torch.cat([r[0], h[0]]), torch.cat([r[1], h[1]])) for r, h in zip(res, hs)]
    return res


# ---------------- калибровка ----------------
def calib() -> int:
    from core.uniq_fast import real_hash
    plans = {v["c"]: v for v in json.loads((B.WORK / "test_plans.json").read_text(encoding="utf-8"))}
    st = Store()
    rows = []
    for c in "ABDEFG":
        v = plans[c]
        L = mk_layers(v)
        pred = predict(st, v, L, sub=1)
        f = B.TEST / f"2600_test_{c}_v{v['src']}.mp4"
        for (s0, s1), (ph, _pm) in zip(STRIPS, pred):
            rh, _ = real_hash(f, (s0, s1))
            k = min(len(rh), len(ph))
            e = (torch.tensor(rh[:k], device=DEV).bool() != ph[:k]).sum(1).float().cpu().numpy()
            rows.append((c, f"{s0}-{s1}", len(rh), len(ph), float(np.mean(e)), float(np.percentile(e, 90)),
                         float(np.percentile(e, 99)), float(e.max())))
            print(*rows[-1], flush=True)
    (B.WORK / "calib.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


# ---------------- отбор ----------------
def pm1(h: torch.Tensor) -> torch.Tensor:
    return h.half() * 2 - 1


def counts(qh: torch.Tensor, qm: torch.Tensor, bank: torch.Tensor, own: torch.Tensor, n_own: int, t: float) -> torch.Tensor:
    """Общих кадров с каждым выбранным (сумма двух сторон): кадр кандидата близок к кадру выбранного (прямо или
    зеркально) + кадр выбранного близок к кадру кандидата."""
    rev = torch.zeros(n_own, device=DEV)
    hits = torch.zeros(len(qh), n_own, device=DEV)
    for s in range(0, len(bank), 16384):
        b = bank[s:s + 16384]
        ow = own[s:s + 16384]
        d = torch.minimum(256 - qh @ b.T, 256 - qm @ b.T) / 2
        close = d <= t
        rev.index_add_(0, ow, close.any(0).float())
        hits.index_add_(1, ow, close.float())
    return (hits > 0).float().sum(0) + rev


VER = "v2"
PRED = B.WORK / "pred2"


def cid(v: dict) -> str:                                   # noqa: F811 — версия параметров в имени
    return f"{v['c']}{v['src']}_{v['seed']}_{'v3' if v['c'] == 'G' else VER}"


def candidates(per: dict) -> list[dict]:
    return [B.variant(c, s, 100_000 * "ABDEFG".index(c) + 1000 * s + k) for c in "ABDEFG" for s in (1, 2, 3)
            for k in range(per[c])]


def mk_layers_cached(v: dict) -> dict:
    j = CAND / cid(v) / "L.json"
    if j.exists():
        return json.loads(j.read_text(encoding="utf-8"))
    L = mk_layers(v)
    if L:
        j.write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8")
    return L


def predict_all(cands: list[dict]) -> list:
    """Прогноз всех кандидатов (кэш PRED/<cid>.npz: упакованные биты по полосам)."""
    t0 = time.time()
    PRED.mkdir(parents=True, exist_ok=True)
    todo = [v for v in cands if not (PRED / f"{cid(v)}.npz").exists()]
    if todo:
        prog("слои кандидатов", 0, len(todo))
        with ProcessPoolExecutor(12) as ex:
            Ls = list(ex.map(mk_layers_cached, todo, chunksize=4))
        print(f"слои {len(todo)} за {time.time() - t0:.0f} с", flush=True)
        st = Store()
        for i, (v, L) in enumerate(zip(todo, Ls), 1):
            if v["c"] == "F":
                L = {}
            hs = predict(st, v, L)
            np.savez(PRED / f"{cid(v)}.npz", **{f"h{k}": np.packbits(h.cpu().numpy(), 1) for k, (h, _) in enumerate(hs)},
                     **{f"m{k}": np.packbits(m.cpu().numpy(), 1) for k, (_, m) in enumerate(hs)})
            if i % 50 == 0:
                prog("прогноз отпечатков", i, len(todo))
        del st
        torch.cuda.empty_cache()
        print(f"прогноз {len(todo)} за {time.time() - t0:.0f} с", flush=True)
    out = []
    for v in cands:
        z = np.load(PRED / f"{cid(v)}.npz")
        out.append([(np.unpackbits(z[f"h{k}"], 1).astype(bool), np.unpackbits(z[f"m{k}"], 1).astype(bool))
                    for k in range(len(STRIPS))])
    return out


def select(cands: list[dict], H: list, target: int, thr: float, pair_max: int, strips: list[int],
           quota: dict | None = None) -> list[int]:
    t0 = time.time()
    groups: dict = {}
    for i, v in enumerate(cands):
        groups.setdefault((v["c"], v["src"]), []).append(i)
    ptr = {g: 0 for g in groups}
    bank = {s: [] for s in strips}
    own = {s: [] for s in strips}
    chosen, rej = [], 0
    per_c: dict = {}
    live = list(groups)
    while live and len(chosen) < target:
        for g in list(live):
            if quota and per_c.get(g[0], 0) >= quota.get(g[0], 10 ** 6):
                live.remove(g)
                continue
            ok = False
            while ptr[g] < len(groups[g]):
                i = groups[g][ptr[g]]
                ptr[g] += 1
                bad = False
                if chosen:
                    for s in strips:
                        qh, qm = pm1(torch.from_numpy(H[i][s][0]).to(DEV)), pm1(torch.from_numpy(H[i][s][1]).to(DEV))
                        if counts(qh, qm, torch.cat(bank[s]), torch.cat(own[s]), len(chosen), thr).max().item() > pair_max:
                            bad = True
                            break
                if bad:
                    rej += 1
                    continue
                k = len(chosen)
                chosen.append(i)
                per_c[g[0]] = per_c.get(g[0], 0) + 1
                for s in strips:
                    hh = pm1(torch.from_numpy(H[i][s][0]).to(DEV))
                    bank[s].append(hh)
                    own[s].append(torch.full((len(hh),), k, dtype=torch.long, device=DEV))
                ok = True
                break
            if not ok and g in live:
                live.remove(g)
            if len(chosen) >= target:
                break
        prog("отбор набора", len(chosen), target)
    gl = {f"{c}{s}": sum(1 for i in chosen if (cands[i]["c"], cands[i]["src"]) == (c, s)) for c, s in groups}
    print(f"полосы {[STRIPS[s] for s in strips]} порог {thr} пар ≤ {pair_max}: выбрано {len(chosen)} из {len(cands)} "
          f"(отказов {rej}); {per_c}; {gl}; {time.time() - t0:.0f} с", flush=True)
    del bank, own
    torch.cuda.empty_cache()
    return chosen


def plan(target: int, per: dict, thr: float, pair_max: int, strips: list[int], save: bool) -> int:
    cands = candidates(per)
    print(f"кандидатов {len(cands)}", flush=True)
    H = predict_all(cands)
    chosen = select(cands, H, target, thr, pair_max, strips)
    if save:
        (B.WORK / "plan.json").write_text(json.dumps(dict(thr=thr, pair_max=pair_max, sub=SUB, strips=strips,
                                                          plan=[cands[i] for i in chosen]), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    return 0


def _drop_prog() -> None:
    import os
    (PROG / f"{os.getpid()}.json").unlink(missing_ok=True)


def main() -> int:
    import atexit
    atexit.register(_drop_prog)                            # дашборд: без зависших «отбор набора»
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["calib", "plan"])
    ap.add_argument("--target", type=int, default=440)
    ap.add_argument("--per", default="A60,B120,D80,E120,F15,G50")
    ap.add_argument("--thr", type=float, default=46)
    ap.add_argument("--pair-max", type=int, default=4)
    ap.add_argument("--strips", default="0,1,2")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    if a.cmd == "calib":
        return calib()
    per = {x[0]: int(x[1:]) for x in a.per.split(",")}
    return plan(a.target, per, a.thr, a.pair_max, [int(x) for x in a.strips.split(",")], a.save)


if __name__ == "__main__":
    raise SystemExit(main())
