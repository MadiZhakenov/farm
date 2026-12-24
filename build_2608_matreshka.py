#!/usr/bin/env python3
"""POST-2608 Matreshka RP · «концепт со слитым кодом» TOPCHIK, +500/200 (24.12; юзер: «просто тот же концепт, новые видосы,
500 200 отдать и всё»).

Повтор 2393 (build_2393_matreshka.py: макеты A / B / C, запись ввода TOPCHIK юзера, лица «тсс» без маски, музыка без
Content ID, сверка каждого кадра) с новыми сидами — другие окна езды, тексты по кругу, лица, музыка. Подпись — только
обводка: белые плашки 2393 больше не используем (юзер 18.12 про плашки: «говно»). Без привязки к соцсети:
папки 2608_matreshka_TOPCHIK_500 и 2608_matreshka_TOPCHIK_200.

  python build_2608_matreshka.py --qa                       → 6 своих проверок в output/_work/2608/qa
  python build_2608_matreshka.py --batch --jobs 8 [--reverse]   (ПК + ноутбук: заявки output/_work/2608/claims)
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2393_matreshka as M  # noqa: E402

B, R = M.B, M.R
ID = "2608"
WK = ROOT / "output" / "_work" / ID
PARTS = [500, 200]
TOTAL = sum(PARTS)


def part_of(i: int) -> tuple[int, int, int]:
    a = 0
    for k, n in enumerate(PARTS):
        if i < a + n:
            return k + 1, i - a, n
        a += n
    raise IndexError(i)


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"{ID}-{i}" + (f"-r{salt}" if salt else ""))
    lay = M.LAYS[(i + 1) % 3]
    ti = (i // 3 + i % 3 * 3 + 5) % len(B.TEXTS)
    pool = [s for s in M.DRIVE if s in R.SCENES and B.starts(s)]
    sid = pool[(i * 7 + salt * 3 + i // 11 + 2) % len(pool)]
    sc = R.SCENES[sid]
    src = sc.get("src", "g1")
    sw, sh, _ = R.src_info(src)
    S = rng.choice(B.starts(sid))
    z = rng.uniform(1.27, R.ZMAX)
    ch = B.ceil_even(sh / z)
    cw = B.even(ch * M.W / M.HT)
    z = round(sh / ch, 4)
    assert z <= R.ZMAX + 1e-6, z
    cx = sw * sc.get("cx", 0.5) + rng.uniform(-0.06, 0.06) * sw
    x0 = B.even(min(max(cx - cw / 2, 0), sw - cw))
    track = M.MUSIC[rng.randrange(len(M.MUSIC))]
    return dict(i=i, lay=lay, style="outline", ti=ti, sid=sid, src=src, S=round(S, 4), crop=[x0, B.even(sh - ch), cw, ch],
                z=z, zi=rng.randrange(2), face=1 + (i // 3 + rng.randrange(3)) % len(B.FACES), fmir=rng.random() < 0.5,
                track=str(track), m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-3, 3)), 2), wi=rng.randrange(2))


def out_path(i: int) -> Path:
    k, j, n = part_of(i)
    return ROOT / "output" / f"{ID}_matreshka_TOPCHIK_{n}" / f"{ID}_matreshka_{k}_{j + 1:04d}_1.mp4"


def qa() -> int:
    d = WK / "qa"
    d.mkdir(parents=True, exist_ok=True)
    picks = [0, 1, 2, 503, 604, 699]
    t0 = time.time()

    def one(i):
        v = plan(i)
        dest = d / f"{ID}_qa_{i + 1:03d}_{v['lay']}_t{v['ti']}_{v['sid']}.mp4"
        res = M.build_one(v, dest, WK / "keep")
        return dest, v, res

    with ThreadPoolExecutor(3) as ex:
        out = list(ex.map(one, picks))
    for dest, v, res in out:
        R.log(f"{dest.name}: зум {v['z']}; сверка ок={res['ok']}")
    R.log(f"{ID}: проверок {len(out)} за {time.time() - t0:.0f} с")
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    cl = Claims(WK / "claims")
    prog = Progress(f"build_{ID}_matreshka.py")
    B.prep()
    keep_root = local_dir(WK / "jobs")
    made, t0 = [0], time.time()

    def one(i):
        key = f"{i:04d}"
        dest = out_path(i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for salt in range(16):
            try:
                M.build_one(plan(i, salt), dest, keep_root)
                break
            except Exception as e:  # noqa: BLE001
                R.log("ошибка", key, f"вариант {salt}:", str(e)[-300:])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 25 == 0:
            R.log(f"  {made[0]} готово, {rate:.1f}/мин")
        prog(f"{ID} Matreshka слив TOPCHIK: сборка + сверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), TOTAL)

    rows = list(range(TOTAL))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    R.log(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WK.mkdir(parents=True, exist_ok=True)
    if a.qa:
        B.prep()
        return qa()
    if a.batch:
        return batch(a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
