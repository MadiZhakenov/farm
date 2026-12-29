#!/usr/bin/env python3
"""POST-2679 «Уник» v2 · 7 историй × 10 ФОРМАТОВ = 70 роликов (юзер 29.12 про v1: «скучно и однообразно, придумай прям весомые
уникализации»). Каждый формат — свой вид, своя структура и свой звук (см. k2679_looks.py); озвучка — Qwen3-TTS
(output/_work/2679/narr_tts.py), тексты — k2679_data.py, сборщик кадра — k2679_eng.py.

  python build_2679_v2.py --test                      # 10 форматов одного ролика (dog) → output/_work/2679/test
  python build_2679_v2.py --batch [--keys bell,dog]   # все 70 → output/2679_loudhistory_70
  python build_2679_v2.py --still 3,7 --slug dog --at 2,10,30   # кадры без кодирования → output/_work/2679/still
  python build_2679_v2.py --sim [--test]              # схожесть по готовым файлам (с оригиналом и между версиями)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2679_uniq as B  # noqa: E402
import k2679_eng as E  # noqa: E402
from k2679_looks import KN, LOOKS  # noqa: E402
from core import farm_node  # noqa: E402

WORK, OUT, ID = B.WORK, B.OUT, B.ID
SLUGS = [B.META[k]["slug"] for k in B.KEYS]


def name_of(slug: str, k: int) -> str:
    return f"{ID}_loudhistory_{slug}_{k:02d}_{KN[k]}_1.mp4"


def dark_ok(S: dict, P: dict) -> np.ndarray:
    if "lum" not in S:
        S["lum"] = np.array([float(S["fr"][i, ::16, ::16].mean()) for i in range(len(S["fr"]))], np.float32)
    out = []
    for it in P["tl"].items:
        if it["kind"] == "card":
            out.append(np.ones(it["n"], bool))
        else:
            out.append(S["lum"][np.minimum(it["idx"], len(S["lum"]) - 1)] < 14)
    return np.concatenate(out)


def sim_report(dest: Path, hd: Path, slugs: list[str]) -> dict:
    from concurrent.futures import ThreadPoolExecutor

    def fh(path: Path) -> np.ndarray:
        c = hd / (path.name + ".npy")
        if c.exists() and c.stat().st_mtime >= path.stat().st_mtime:
            return np.load(c)
        h = B.file_hash(path)
        B.save_npy(c, h)
        return h

    rep = {}
    with ThreadPoolExecutor(3) as ex:
        for slug in slugs:
            fs = {"orig": next(B.SRC.glob(f"*_{E.KEY[slug]}.mp4"))}
            fs.update({f"k{k:02d}": dest / name_of(slug, k) for k in LOOKS if (dest / name_of(slug, k)).exists()})
            if len(fs) < 2:
                continue
            H_ = dict(zip(fs, ex.map(fh, fs.values())))
            sm = B.sims(H_)
            wo = max(v_ for (x, y), v_ in sm.items() if x == "orig")
            wp = max([v_ for (x, y), v_ in sm.items() if x != "orig"] or [0])
            over1 = {f"{x}-{y}": round(v_ * 100, 1) for (x, y), v_ in sm.items() if v_ > 0.01}
            print(f"== {slug} ({len(H_) - 1} версий): с оригиналом худшая {wo * 100:.2f} %, между версиями худшая {wp * 100:.2f} %"
                  + (f" | больше 1 %: {over1}" if over1 else ""), flush=True)
            rep[slug] = dict(n=len(H_) - 1, orig=wo, pair=wp, over=over1)
    return rep


def _prio() -> None:
    """Свой процесс и его ffmpeg — с приоритетом «выше обычного»: рядом идут чужие партии на 100 % процессора (29.12: ролик 213 с вместо 35)."""
    if os.name != "nt" or os.environ.get("FARM_PRIO", "above") != "above":
        return
    import ctypes
    import subprocess
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.SetPriorityClass(k.GetCurrentProcess(), 0x8000)
    orig = subprocess.Popen.__init__

    def init(self, *a_, **k_):
        k_["creationflags"] = k_.get("creationflags", 0) | 0x8000
        orig(self, *a_, **k_)

    subprocess.Popen.__init__ = init


def main() -> int:
    _prio()
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--sim", action="store_true")
    ap.add_argument("--still", default="")
    ap.add_argument("--sheet", default="")                # dog,bell — лист 10 форматов × 5 кадров на историю (проверка текстов и таймингов)
    ap.add_argument("--at", default="1,8,20,30,45,56")
    ap.add_argument("--slug", default="dog")
    ap.add_argument("--keys", default="")
    ap.add_argument("--ks", default="")
    ap.add_argument("--rot", type=int, default=0)
    a = ap.parse_args()
    if a.sheet:
        from k2679_looks import QUIZ
        from PIL import ImageDraw
        (WORK / "still").mkdir(exist_ok=True)
        for slug in a.sheet.split(","):
            S = B.load_src(E.KEY[slug])
            rows = []
            for k in [int(x) for x in a.ks.split(",") if x] or list(LOOKS):
                P = LOOKS[k](S)
                D = P["tl"].n / E.FPS
                ts = [1.2, D * 0.25, D * 0.5, D * 0.75, D - 0.7]
                if k == 5:
                    ts = [1.2, QUIZ[slug]["t"] - 0.6, QUIZ[slug]["t"] + 3.2, QUIZ[slug]["t"] + 5.7, D - 0.7]
                if k == 6:
                    ts = [1.2, 4.6, D * 0.4, D * 0.75, D - 0.7]
                if k == 2:
                    ts = [0.2, 1.6, D * 0.4, D * 0.75, D - 0.5]
                row = Image.new("RGB", (360 * 5, 640))
                for i, im in enumerate(E.stills(S, P, ts)):
                    row.paste(im.resize((360, 640), Image.LANCZOS), (360 * i, 0))
                ImageDraw.Draw(row).text((6, 4), f"{slug} {k:02d} {KN[k]} {D:.1f}s", fill=(255, 255, 0))
                rows.append(row)
            for j in range(0, len(rows), 4):
                sh = Image.new("RGB", (1800, 640 * len(rows[j:j + 4])))
                for i, r_ in enumerate(rows[j:j + 4]):
                    sh.paste(r_, (0, 640 * i))
                pth = WORK / "still" / f"sheet_{slug}_{j // 4}.jpg"
                sh.save(pth, quality=88)
                print(pth, flush=True)
            del S
        return 0
    if a.still:
        S = B.load_src(E.KEY[a.slug])
        (WORK / "still").mkdir(exist_ok=True)
        for k in [int(x) for x in a.still.split(",")]:
            P = LOOKS[k](S)
            D = P["tl"].n / E.FPS
            ts = [float(x) if float(x) >= 0 else D + float(x) for x in a.at.split(",")]
            ims = E.stills(S, P, ts)
            sheet = Image.new("RGB", (540 * len(ims), 960))
            for i, im in enumerate(ims):
                sheet.paste(im.resize((540, 960), Image.LANCZOS), (540 * i, 0))
            p = WORK / "still" / f"{a.slug}_{k:02d}.jpg"
            sheet.save(p, quality=90)
            print(p, f"{D:.1f} с", flush=True)
        return 0
    slugs = [x for x in a.keys.split(",") if x] or (["dog"] if a.test else SLUGS)
    slugs = slugs[a.rot % len(slugs):] + slugs[:a.rot % len(slugs)]
    ks = [int(x) for x in a.ks.split(",") if x] or list(LOOKS)
    dest = WORK / "test" if a.test else OUT
    hd = WORK / ("hash2_test" if a.test else "hash2")
    hd.mkdir(parents=True, exist_ok=True)
    if a.sim:
        rep = sim_report(dest, hd, slugs)
        (WORK / ("sim2_test.json" if a.test else "sim2.json")).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    cl = farm_node.Claims(WORK / ("claims2_test" if a.test else "claims2"))
    tmpd = farm_node.local_dir(WORK / "tmp")
    prog = farm_node.Progress("build_2679_v2.py")
    total, t0, made = len(slugs) * len(ks), time.time(), 0
    count = lambda: sum(1 for s in slugs for k in ks if cl.is_done(name_of(s, k)))  # noqa: E731
    for slug in slugs:
        S = None
        for k in ks:
            nm = name_of(slug, k)
            out = dest / nm
            if not cl.take(nm):
                continue
            try:
                if S is None:
                    prog(f"{ID} Уник v2: читаю исходник {slug}", count(), total)
                    S = B.load_src(E.KEY[slug])
                prog(f"{ID} Уник v2: {slug} · {KN[k]}", count(), total)
                P = LOOKS[k](S)
                B.vram_wait(limit=6300)
                t1 = time.time()
                r = E.render(S, P, out, tmpd / f"{os.getpid()}_{nm}")
                bad = B.check(out, r["n"], dark_ok(S, P))
                print(f"{nm} | {r['dur']:.1f} с | сборка {time.time() - t1:.0f} с | {'OK' if not bad else 'БРАК: ' + '; '.join(bad)}", flush=True)
                if bad:
                    out.unlink(missing_ok=True)
                    cl.drop(nm)
                    continue
                cl.done(nm)
                made += 1
            except Exception as e:                         # noqa: BLE001
                cl.drop(nm)
                import traceback
                print(f"{nm} | ОШИБКА {type(e).__name__}: {str(e)[-400:]}\n{traceback.format_exc()[-900:]}", flush=True)
        del S
    prog.close()
    print(f"готово: собрано {made}, всего готово {count()} из {total}, {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
