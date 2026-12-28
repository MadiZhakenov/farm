#!/usr/bin/env python3
"""POST-2665 «переводчик» (28.12, ClickUp: «карусели которые мы согласовали · 700 каруселей · YT 300 · TT 200 · IG 20»).
Юзер: «бери там про POST-2559 переводчик · карусель от лица эксперта v2 (Корея, одна героиня) — НЕ ПРО 2560».

Формат 2559 v2 как есть: Лили в Сеуле перечисляет свои приложения, переводчик в середине — страница App Store
(с 28.12 — с красным овалом вокруг «Разработчик QAS DOO») + блок из двух строк «бери от QAS DOO — другие не работали».
Свой сид (другие сочетания фото/заголовков/приложений, чем в сданном 2559 v2). Ролики — слайд-шоу 9:16 по тем же
правилам, но из своих строк плана (каруселей 1–700, ролики — 701–1220), не копии каруселей.

ПК + ноутбук: общие заявки output/_work/2665/claims, план считает ПК (plan.json, пути от корня проекта).
  python build_2665_translator.py plan
  python build_2665_translator.py test
  python build_2665_translator.py batch [--threads 6] [--reverse]
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2559_translator as V1  # noqa: E402
import build_2559_v2 as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID = "2665"
WORK = ROOT / "output" / "_work" / ID
CAR_N = 700
VIDS = [("YT", 300), ("TT", 200), ("IG", 20)]
OUT_CAR = ROOT / "output" / f"{ID}_translator_carousel_{CAR_N}"
SEED = 26650
DEV = [["get the one by QAS DOO —", "other translators i tried didn't work"],          # клиент 25.12 (Карина)
       ["only the one by developer QAS DOO.", "the other apps honestly didn't work"],
       ["look for developer QAS DOO.", "i tried other translators, none worked"],
       ["make sure it's by QAS DOO —", "the other translator apps failed me"],
       ["search developer QAS DOO.", "other translators didn't work for me"]]
_lock = threading.Lock()


def out_vid(plat: str) -> Path:
    return ROOT / "output" / f"{ID}_translator_{plat}_{dict(VIDS)[plat]}"


def setup() -> None:
    V1.APPS, V1.GROUP = B.APPS, B.GROUP
    V1._render_v1 = V1.render
    V1.render = B.render
    V1.slides_obj = lambda fmt: B.slides_for(fmt, "outline")


def make_plan() -> list[dict]:
    total = CAR_N + sum(n for _, n in VIDS)
    cars = B.plan(total, seed=SEED)
    for c in cars:
        rng = random.Random(c["seed"] + 2512)
        for s in c["slides"]:
            s["photo"] = Path(s["photo"]).resolve().relative_to(ROOT).as_posix()
            if s["kind"] == "tr":
                s["lines2"] = rng.choice(DEV)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "plan.json").write_text(json.dumps(cars, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"план: {len(cars)} строк, общих фото у пары max {max(c['shared'] for c in cars)}", flush=True)
    return cars


def load_plan() -> list[dict]:
    cars = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    for c in cars:
        for s in c["slides"]:
            s["photo"] = str(ROOT / s["photo"])
    return cars


def units(cars: list[dict]) -> list[tuple[str, int, dict]]:
    """(площадка, номер в папке 1.., строка плана): карусели 1–700, дальше ролики YT/TT/IG."""
    u = [("CAR", i + 1, cars[i]) for i in range(CAR_N)]
    k = CAR_N
    for plat, n in VIDS:
        u += [(plat, j + 1, cars[k + j]) for j in range(n)]
        k += n
    return u


def car_files(out: Path, n: int) -> list[Path]:
    return [out / f"sort_{k}_{n}_1.jpg" for k in range(1, 7)]


def build_car(c: dict, n: int, out: Path) -> None:
    S = B.slides_for("34", c["style"])
    ts = B.render(S, c, "34")
    assert len(ts) == 6, len(ts)
    for k, t in enumerate(ts, 1):
        V1.save_ok(S, t, out / f"sort_{k}_{n}_1.jpg", quality=94, grain=1.2, seed=c["seed"] + k)


def vframes(c: dict, stem: str) -> Path:
    """Этап 1 (ПК, torch): 6 слайдов 9:16 → JPEG + meta.json (длительности, песня, старт). Ноутбуку torch не нужен."""
    d = WORK / "vframes" / stem
    if (d / "meta.json").exists():
        return d
    d.mkdir(parents=True, exist_ok=True)
    S = B.slides_for("916", c["style"])
    rng = random.Random(c["seed"] + 7)
    ts = B.render(S, c, "916")
    durs = [rng.uniform(2.6, 3.0)] + [rng.uniform(2.0, 2.4) for _ in ts[1:]]
    for k, t in enumerate(ts, 1):
        V1.save_ok(S, t, d / f"{k}.jpg", quality=96, grain=1.0, seed=c["seed"] + k)
    del ts
    meta = {"durs": durs, "track": rng.choice(V1.TRACKS), "ss": rng.uniform(0, 20)}
    (d / "meta.json.tmp").write_text(json.dumps(meta), encoding="utf-8")
    (d / "meta.json.tmp").replace(d / "meta.json")
    return d


def encode(stem: str, dest: Path, tmp_root: Path) -> None:
    """Этап 2 (ПК и ноутбук): JPEG concat → NVENC/Quick Sync, музыка noCID −16 LUFS, проверка, в папку сдачи."""
    import shutil
    d = WORK / "vframes" / stem
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    durs = meta["durs"]
    tdir = tmp_root / stem
    tdir.mkdir(parents=True, exist_ok=True)
    lst = [f"file '{(d / f'{k}.jpg').as_posix()}'\nduration {durs[k - 1]:.3f}" for k in range(1, len(durs) + 1)]
    lst.append(f"file '{(d / f'{len(durs)}.jpg').as_posix()}'")
    (tdir / "list.txt").write_text("\n".join(lst) + "\n", encoding="utf-8")
    total = sum(durs)
    tmp = tdir / "out.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tdir / "list.txt"),
           "-ss", f"{meta['ss']:.2f}", "-i", str(V1.NOCID / meta["track"]),
           "-filter_complex", f"[0:v]fps=30,trim=duration={total:.3f},setpts=PTS-STARTPTS,"
           f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v];"
           f"[1:a]atrim=0:{total:.3f},asetpts=N/SR/TB,afade=t=in:d=0.3,"
           f"afade=t=out:st={total - 0.6:.3f}:d=0.6,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100[a]",
           "-map", "[v]", "-map", "[a]", *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}",
           *G.CLEAN, str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg {dest.name}: {r.stderr[-400:]}")
    bad = V1.check_vids([tmp])
    if bad:
        raise RuntimeError(f"проверка {dest.name}: {bad}")
    part = dest.with_suffix(".part.mp4")
    shutil.copyfile(tmp, part)
    part.replace(dest)
    shutil.rmtree(tdir, ignore_errors=True)


def build_vid(c: dict, dest: Path, tmp_root: Path) -> None:
    vframes(c, dest.stem)
    encode(dest.stem, dest, tmp_root)


def vname(plat: str, n: int) -> str:
    return f"{ID}_translator_{plat.lower()}_{n:04d}.mp4"


def test() -> int:
    setup()
    cars = make_plan()
    d = WORK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in list(d.glob("*.jpg")) + list(d.glob("*.mp4")):
        arch = d / "_old" / time.strftime("%m%d_%H%M")
        arch.mkdir(parents=True, exist_ok=True)
        f.replace(arch / f.name)
    cars = load_plan()
    pick = [next(c for c in cars[:CAR_N] if c["layout"] == lay and c["style"] == st)
            for lay, st in (("top", "outline"), ("bottom", "soft"), ("split", "outline"))]
    for n, c in enumerate(pick, 1):
        sub = d / f"carousel_{n}"
        sub.mkdir(exist_ok=True)
        build_car(c, n, sub)
    from core.farm_node import local_dir
    tmp = local_dir(WORK / "vtmp")
    for plat, n in (("YT", 1), ("TT", 1)):
        c = cars[CAR_N + (0 if plat == "YT" else 300)]
        build_vid(c, d / vname(plat, n), tmp)
    print("тесты готовы", flush=True)
    return 0


def batch(threads: int, reverse: bool, encode_only: bool) -> int:
    """ПК: карусели → кадры всех роликов (torch, 3 потока) → кодирование по заявкам. Ноутбук (--encode-only):
    только кодирование тех роликов, у которых уже есть кадры."""
    from core.farm_node import Claims, Progress, local_dir
    if not encode_only:
        setup()
    cars = load_plan()
    us = units(cars)
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_translator.py" + (" (кодирование)" if encode_only else ""))
    tmp = local_dir(WORK / "vtmp")
    OUT_CAR.mkdir(parents=True, exist_ok=True)
    for plat, _ in VIDS:
        out_vid(plat).mkdir(parents=True, exist_ok=True)
    made, t0 = [0], time.time()

    def dest_of(u):
        plat, n, _ = u
        return out_vid(plat) / vname(plat, n)

    def one(u):
        plat, n, c = u
        key = f"{plat}_{n:04d}"
        done = (all(f.exists() for f in car_files(OUT_CAR, n)) if plat == "CAR" else dest_of(u).exists())
        if done:
            return
        if plat != "CAR" and not (WORK / "vframes" / dest_of(u).stem / "meta.json").exists():
            return
        if not cl.take(key):
            return
        for att in range(3):
            try:
                if plat == "CAR":
                    build_car(c, n, OUT_CAR)
                else:
                    encode(dest_of(u).stem, dest_of(u), tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        with _lock:
            made[0] += 1
            if made[0] % 25 == 0:
                print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} переводчик: карусели + ролики", len(list(cl.d.glob("*.done"))), len(us))

    vids = [u for u in us if u[0] != "CAR"]
    if not encode_only:
        with ThreadPoolExecutor(threads) as ex:                      # карусели
            list(ex.map(one, [u for u in us if u[0] == "CAR"]))
        nf = [0]

        def fr(u):
            if not dest_of(u).exists():
                vframes(u[2], dest_of(u).stem)
            with _lock:
                nf[0] += 1
                if nf[0] % 50 == 0:
                    print(f"  кадры роликов {nf[0]}/{len(vids)}", flush=True)
                    prog(f"POST-{ID} переводчик: кадры роликов", nf[0], len(vids))
        with ThreadPoolExecutor(3) as ex:                            # кадры: 3 потока (6 — видеопамять до 7,8 ГБ)
            list(ex.map(fr, vids))
        import torch
        torch.cuda.empty_cache()
        print(f"кадры всех роликов готовы за {(time.time() - t0) / 60:.1f} мин", flush=True)
    while True:                                                      # кодирование, пока есть что брать
        left = [u for u in vids if not dest_of(u).exists()]
        if not left:
            break
        with ThreadPoolExecutor(threads) as ex:
            list(ex.map(one, left[::-1] if reverse else left))
        if encode_only and all((cl.d / f"{u[0]}_{u[1]:04d}.done").exists() or dest_of(u).exists() for u in vids):
            break
        if not encode_only:
            break
        time.sleep(10)
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    if mode == "plan":
        setup()
        make_plan()
        return 0
    if mode == "test":
        return test()
    if mode == "batch":
        th = int(sys.argv[sys.argv.index("--threads") + 1]) if "--threads" in sys.argv else 6
        return batch(th, "--reverse" in sys.argv, "--encode-only" in sys.argv)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
