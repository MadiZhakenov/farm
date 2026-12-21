"""Вечерняя очередь 10.12: OneState мемы ONESTATE13 — POST-2183 и остаток POST-2169 (ПК + ноутбук, заявки).

  2183: 2000 TT + 2000 YT, мемы вперемешку (кортизол / «teammate with no mic»), папки по 250
        2183_onestate_ONESTATE13_{TT,YT}_250_p1..p8
  2169: кортизол +2250 (9 папок по 250: 2169_onestate_ONESTATE13_250_p2..p10, номера 251–2500 — продолжение
        первой папки 2169_onestate_ONESTATE13_250), «no mic» 500 TT + 500 YT (2169_onestate_ONESTATE13_nomic_{TT,YT}_250_p1..p2)
Сборщики — build_2169_cortisol.render / build_2169_nomic.render (одобрены 10.12), подписи no mic: label/outline вперемешку.

  python build_onestate_memes_q.py --proj 2183 --jobs 6            (ПК)
  python farm_jobs.py run --hosts ttshop --copies 1 build_onestate_memes_q.py --proj 2183 --jobs 3 --reverse   (ноутбук)
"""
from __future__ import annotations

import argparse
import functools
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2169_cortisol as C  # noqa: E402
import build_2169_nomic as N  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

CODE = "ONESTATE13"
OUT = ROOT / "output"
WORK = ROOT / "output" / "_work" / "onestate_memes_q"
CORT_DONE = 250                       # первые 250 кортизола уже сданы (2169_onestate_ONESTATE13_250)
CORT_2169, CORT_2183 = 2250, 2000      # строки плана кортизола: [250:2500] → 2169, [2500:4500] → 2183


def plan_fast(total: int, seed: int) -> list[tuple]:
    """Ровно C.plan (тот же порядок случайных чисел → первые 250 строк те же, что уже сданы), но списки допустимых
    окон считаются один раз на (клип, длина) — в C.plan они пересчитывались на каждый вызов (минуты на 4500)."""
    info = {}
    for n in C.OLD + C.STRESS + list(C.MOVE):
        pth = C.proxy(n, C.TRASH.get(n) or C.LOW[n])
        info[n] = (C.nfr(pth), C.dups(pth))
    okc: dict = {}

    def oks(n: int, frames: int) -> list[int]:
        if (n, frames) not in okc:
            tot, dd = info[n]
            bad = bytearray(tot + 2)
            for k in dd:
                if 0 <= k < len(bad):
                    bad[k] = 1
            pre = [0]
            for x in bad:
                pre.append(pre[-1] + x)
            # s допустимо, если нет повтора k: s < k < s + frames
            okc[(n, frames)] = [s for s in range(0, tot - frames + 1) if pre[min(s + frames, len(bad))] - pre[s + 1] == 0]
        return okc[(n, frames)]

    def window(n: int, frames: int, rng: random.Random):
        tot, _ = info[n]
        ok = oks(n, frames)
        return max(0, min(rng.choice(ok), tot - frames - 3)) if ok else None

    out, used = [], set()
    T, L = round(C.SW * C.FPS), round((C.DUR - C.SW) * C.FPS)
    moves = [m for m, w in C.MOVE.items() for _ in range(w)]
    for i in range(total):
        rng = random.Random(seed * 1000 + i)
        for _ in range(200):
            if i % 2 == 0:
                a, b = rng.sample(C.OLD, 2)
                fa = min(info[a][0], rng.randint(24, 46))
                fb = T - fa
                if fb > info[b][0] or fb < 18:
                    continue
                trash = [(a, window(a, fa, rng), fa), (b, window(b, fb, rng), fb)]
            else:
                if rng.random() < 0.5:
                    a = rng.choice(C.STRESS)
                    trash = [(a, window(a, T, rng), T)]
                else:
                    a, b = rng.sample(C.STRESS, 2)
                    fa = rng.randint(30, 42)
                    trash = [(a, window(a, fa, rng), fa), (b, window(b, T - fa, rng), T - fa)]
            m = rng.choice(moves)
            ms = window(m, L, rng)
            if ms is None or any(t[1] is None for t in trash):
                continue
            key = (tuple((t[0], t[1] // 6) for t in trash), m, ms // 6)
            if key in used:
                continue
            used.add(key)
            out.append(([(t[0], t[1] / C.FPS, t[2] / C.FPS) for t in trash], (m, ms / C.FPS), i % len(C.CLOSE)))
            break
        else:
            raise RuntimeError(f"не нашлось варианта для {i}")
    return out


@functools.lru_cache(maxsize=None)
def cort_plan() -> list:
    cache = WORK / "cort_plan.pkl"
    if cache.exists():
        import pickle
        return pickle.loads(cache.read_bytes())
    pl = plan_fast(CORT_DONE + CORT_2169 + CORT_2183, 2169)
    import pickle
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(pl))
    tmp.replace(cache)
    return pl


@functools.lru_cache(maxsize=None)
def nomic_windows() -> dict:
    """Окна фона без повторов кадров, шаг 0,1 с."""
    out = {}
    for b, (_, t0, t1) in N.BACK.items():
        out[b] = [round(t0 + k / 10, 2) for k in range(int((t1 - t0) * 10)) if N.ok_window(b, round(t0 + k / 10, 2))]
    return out


def nomic_rows(n: int, seed: int, used: set) -> list[dict]:
    win = nomic_windows()
    backs = [b for b in win if win[b]]
    wts = [len(win[b]) ** 0.7 for b in backs]
    rng, out, tries = random.Random(seed), [], 0
    while len(out) < n:
        tries += 1
        if tries > n * 50:
            raise RuntimeError(f"no mic: не хватает вариантов ({len(out)} из {n})")
        b = rng.choices(backs, wts)[0]
        v = dict(back=b, t=rng.choice(win[b]), dx=round(rng.uniform(-0.4, 0.4), 2), flip=rng.random() < 0.4,
                 cap=("label", "outline")[len(out) % 2], close=len(out) % len(N.CLOSE))
        key = (b, round(v["t"] * 5) / 5, round(v["dx"] * 10) / 10, v["flip"])
        if key in used:
            continue
        used.add(key)
        out.append(v)
    return out


@functools.lru_cache(maxsize=None)
def rows(proj: str) -> list[dict]:
    """Все ролики проекта: dict(key, kind, arg, dest)."""
    cp = cort_plan()
    used: set = set()
    nom_2169 = nomic_rows(1000, 21691, used)
    nom_2183 = nomic_rows(2000, 21831, used)
    out = []
    if proj == "2169":
        for i in range(CORT_2169):
            k = CORT_DONE + i                                   # 250..2499 → файлы 251..2500
            folder = f"2169_onestate_{CODE}_250_p{k // 250 + 1}"
            out.append(dict(key=f"c{k + 1:04d}", kind="cort", arg=cp[k],
                            dest=OUT / folder / f"2169_onestate_{CODE}_{k + 1:03d}.mp4"))
        for pi, plat in enumerate(("TT", "YT")):
            for i in range(500):
                folder = f"2169_onestate_{CODE}_nomic_{plat}_250_p{i // 250 + 1}"
                out.append(dict(key=f"n{plat}{i + 1:03d}", kind="nomic", arg=nom_2169[pi * 500 + i],
                                dest=OUT / folder / f"2169_onestate_nomic_{CODE}_{plat.lower()}_{i + 1:03d}.mp4"))
    elif proj == "2183":
        ci = ni = 0
        for plat in ("TT", "YT"):
            for i in range(2000):
                folder = f"2183_onestate_{CODE}_{plat}_250_p{i // 250 + 1}"
                dest = OUT / folder / f"2183_onestate_{CODE}_{plat.lower()}_{i + 1:04d}.mp4"
                if i % 2 == 0:                                  # мемы вперемешку (юзер 10.12)
                    out.append(dict(key=f"{plat}{i + 1:04d}", kind="cort", arg=cp[CORT_DONE + CORT_2169 + ci], dest=dest))
                    ci += 1
                else:
                    out.append(dict(key=f"{plat}{i + 1:04d}", kind="nomic", arg=nom_2183[ni], dest=dest))
                    ni += 1
    else:
        raise SystemExit(f"нет проекта {proj}")
    return out


@functools.lru_cache(maxsize=None)
def spare_cort() -> list:
    """Запасные строки кортизола (за пределами 4500 плана) — для роликов, где склейка даёт битый кадр."""
    return plan_fast(CORT_DONE + CORT_2169 + CORT_2183 + 400, 2169)[CORT_DONE + CORT_2169 + CORT_2183:]


def alt(r: dict, att: int) -> dict:
    """Повтор после брака: другой вариант того же ролика (кортизол — запасная строка плана, no mic — сдвиг окна)."""
    h = sum(map(ord, r["key"])) * 7 + att * 131
    if r["kind"] == "cort":
        sp = spare_cort()
        return dict(r, arg=sp[h % len(sp)])
    a = dict(r["arg"])
    a["t"] = round(a["t"] + 0.5 * att, 2)
    if not N.ok_window(a["back"], a["t"]):
        a["t"] = round(max(N.BACK[a["back"]][1], a["t"] - 1.5 * att), 2)
    return dict(r, arg=a)


def render(r: dict) -> None:
    d = r["dest"]
    d.parent.mkdir(parents=True, exist_ok=True)
    part = d.with_name(d.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    if r["kind"] == "cort":
        C.render(*r["arg"], part)
    else:
        N.render(r["arg"], part)
    if not C.valid(part):
        part.unlink(missing_ok=True)
        raise RuntimeError("не собрался целиком")
    if b := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"битые кадры {b[:6]}")
    part.replace(d)


def batch(proj: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rs = rows(proj)
    if not (N.LAY / "close0.png").exists():
        N.layers()
    cl = Claims(WORK / "claims" / proj)
    prog = Progress(f"build_onestate_memes_q {proj}")
    t0, made, bad = time.time(), [0], []

    def one(r):
        if r["dest"].exists() or not cl.take(r["key"]):
            return
        for att in range(4):
            try:
                render(r if att == 0 else alt(r, att))
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", r["key"], att, str(e)[-300:], flush=True)
                time.sleep(3)
        else:
            cl.drop(r["key"])
            bad.append(r["key"])
            return
        cl.done(r["key"])
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{proj} OneState мемы: сборка", len(list(cl.d.glob("*.done"))), len(rs))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rs[::-1] if reverse else rs))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; ошибок {len(bad)} {bad[:10]}", flush=True)
    print(f"всего готово: {sum(r['dest'].exists() for r in rs)} из {len(rs)}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--proj", required=True)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--plan", action="store_true")
    a = ap.parse_args()
    if a.plan:
        rs = rows(a.proj)
        from collections import Counter
        print(a.proj, len(rs), Counter(r["kind"] for r in rs), Counter(r["dest"].parent.name for r in rs).most_common(3))
        return 0
    return batch(a.proj, a.jobs, a.reverse)


if __name__ == "__main__":
    raise SystemExit(main())
