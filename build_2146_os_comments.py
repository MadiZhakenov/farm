#!/usr/bin/env python3
"""2146 OneState — повтор ТЗ OneState 5 целиком (реф YouTube 3ykYPO-gCXY = наш OneState 5 от 16.11), новые тексты.

Формат ТЗ: белый фон, полоса геймплея, карточка комментария как в X (аватар, имя, ник, текст), логотип в углу полосы,
плашка промокода STATE9CNL с 1-й с, 7 с, музыка рефа. Тексты — новые, по образцу 5 старых («мой папа/дядя/друг … irl,
а в этой игре …»), к каждому — свой исходник (такси, арест, погоня, квартира + новые: механик, медик, шахта, машины).
Новая вариация формулы: карточка то под полосой (как ТЗ), то над ней (как пост с видео); зум ≤ 1,35.
Уникализация не включена (по умолчанию) — только бесплатное разнообразие: кусок, окно, зум, раскладка, имя, аватар.

  python build_2146_os_comments.py --test                   # 8 тестовых → output/_work/2146/test
  python build_2146_os_comments.py --batch --jobs 4 [--reverse]   # 500 TT + 500 YT, заявки на две машины
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_onestate5 as O5  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID = "2146"
COUNTS = {"tt": 500, "yt": 500}
FOLDER = {"tt": "2146_onestate_STATE9CNL_TT_500", "yt": "2146_onestate_STATE9CNL_YT_500"}
WORK = ROOT / "output" / "_work" / "2146"
SEGN = WORK / "seg"                                    # новые заготовки (старые — output/_work/onestate5/seg)
ZMAX = 1.35

TEXTS = [  # (текст, вид) — новые, по образцу ТЗ OneState 5
    ("my dad drives a truck 10 hours a day and his idea of relaxing is driving a taxi in this game 😭🚕", "taxi"),
    ("my grandpa retired from driving cabs 20 years ago… now he's back on night shifts in this game 💀🚕", "taxi"),
    ("my sister failed her driving test twice but she's the best taxi driver in this game 😭", "taxi"),
    ("my dad won't drive me to the mall but picks up random strangers in this game all night 💀🚕", "taxi"),
    ("my uncle complains about traffic every day then logs on to sit in traffic as a cab driver in this game 😭", "taxi"),
    ("my brother has never even gotten a parking ticket irl but has a criminal record in this game 💀🚔", "arrest"),
    ("my roommate came home at 2am saying he “spent the night in jail”… in this game 😭🚔", "arrest"),
    ("my cousin got arrested in this game and asked our family group chat who's paying his bail 💀", "arrest"),
    ("my best friend texted me “i'm in handcuffs, don't tell mom”… bro was talking about this game 😭🚔", "arrest"),
    ("my dad is an accountant irl and spends his nights chasing criminals in this game 😭🚓", "chase"),
    ("my teacher gave us a 20 page essay and went home to chase criminals in this game 💀", "chase"),
    ("my girlfriend said she can't talk because she's “on patrol”… she's a cop in this game 😭🚓", "chase"),
    ("my neighbor is 64 and the most dangerous cop in this game 💀🚓", "chase"),
    ("my brother still lives with our parents but just bought a penthouse in this game 💀🏠", "home"),
    ("my mom said she was “redecorating the kitchen” all weekend… in this game 😭", "home"),
    ("my roommate hasn't cleaned his room in 3 months but his apartment in this game is spotless 💀", "home"),
    ("my friend still splits rent with 3 roommates irl but owns two apartments in this game 😭🏠", "home"),
    ("my dad pays a guy to change his oil but works as a mechanic in this game every night 😭🔧", "mech"),
    ("my boyfriend can't fix a leaking tap but runs a whole repair shop in this game 💀🔧", "mech"),
    ("my uncle said he was “at the garage all day”… he was fixing cars in this game 😭", "mech"),
    ("my mom is a nurse irl and comes home to do night shifts as a medic in this game 😭🚑", "medic"),
    ("my brother faints when he sees a needle but he's the best paramedic in this game 💀🚑", "medic"),
    ("my friend quit the gym because it was “too much”… now he mines rocks 6 hours a day in this game 💀⛏️", "mine"),
    ("my dad said he was “going to work” on a sunday… he was mining in this game 😭⛏️", "mine"),
    ("my dad drives the same 2009 minivan irl but has 7 cars in his garage in this game 😭🚗", "cars"),
    ("my uncle told the whole family he “bought a new car” at dinner… it was in this game 💀🚗", "cars"),
    ("my sister takes the bus to work but has a red sports car waiting for her in this game 😭", "cars"),
]

NEW_SPANS = {   # ключ → (источник, файл, t0, t1, место, правило окна); границы — по склейкам (scene > 0.3)
    "mc_k3": ("os3", "Mechanic_job", 0.05, 3.0, "mech_garage", "mid"),
    "mc_g1": ("os3", "Mechanic_job", 3.1, 6.3, "mech_tools", "hud"),
    "mc_k1": ("os3", "Mechanic_job", 7.45, 8.9, "mech_driver", "mid"),
    "mc_g2": ("os3", "Mechanic_job", 9.0, 10.8, "mech_drive", "hud"),
    "mc_g3": ("os3", "Mechanic_job", 13.8, 18.7, "mech_truck", "hud"),
    "mc_k2": ("os3", "Mechanic_job", 18.8, 20.15, "mech_hood", "mid"),
    "md_k1": ("os3", "Medics_job_1", 0.05, 4.6, "med_depot", "mid"),
    "md_g1": ("os3", "Medics_job_1", 4.7, 10.0, "med_drive", "hud"),
    "md_g2": ("os3", "Medics_job_1", 10.1, 18.6, "med_help", "hud"),
    "mn_k1": ("os3", "Mines_job", 0.05, 2.7, "mine_rock", "mid"),
    "mn_g1": ("os3", "Mines_job", 4.0, 9.5, "mine_game", "hud"),
    "mn_k2": ("os3", "Mines_job", 9.6, 17.5, "mine_tunnel", "mid"),
    "car_1": ("os3", "Cars", 0.05, 5.1, "car_silver", "mid"),
    "car_2": ("os3", "Cars", 8.3, 10.3, "car_white", "mid"),
    "car_3": ("os3", "Cars", 12.4, 17.9, "car_red_side", "mid"),
    "car_4": ("os3", "Cars", 18.0, 25.2, "car_red_front", "mid"),
    "car_5": ("os3", "Cars", 25.4, 34.2, "car_green", "mid"),
    "pj_k1": ("os3", "Police_job_1", 0.05, 3.3, "cop_city", "mid"),
    "pj_g1": ("os3", "Police_job_1", 3.4, 8.9, "cop_talk", "hud"),
    "pj_k2": ("os3", "Police_job_1", 13.1, 14.6, "cop_inside", "mid"),
    "pj_g2": ("os3", "Police_job_1", 14.7, 18.7, "cop_drive", "hud"),
}
POOLS = {"mech": ["mc_k1", "mc_k2", "mc_k3", "mc_g1", "mc_g2", "mc_g3"],
         "medic": ["md_g1", "md_g2"],                  # md_k1 (общий план склада) не похож на работу медика
         "mine": ["mn_k1", "mn_g1", "mn_k2"],
         "cars": ["car_1", "car_2", "car_3", "car_4", "car_5"]}


def patch() -> None:
    """Подменяем в OneState 5 тексты, виды, куски и правило окна (зум ≤ 1,35). Вызывается и в процессах-сборщиках."""
    O5.COMMENTS_RAW[:] = [t for t, _ in TEXTS]
    O5.KIND[:] = [k for _, k in TEXTS]
    O5.SPANS.update(NEW_SPANS)
    for k in ("pj_g1",):
        if k not in O5.ARREST:
            O5.ARREST.append(k)
    for k in ("pj_g2", "pj_k1", "pj_k2"):
        if k not in O5.CHASE:
            O5.CHASE.append(k)
    O5.geo = geo
    O5.WORK = WORK


def geo(rng: random.Random, rule: str, big: bool) -> dict:
    if rule == "hud":                                  # с интерфейсом игры: окно ниже, зум побольше (машина внизу)
        return dict(z=round(rng.uniform(1.18, ZMAX), 3), ox=round(rng.uniform(0.44, 0.56), 3),
                    oy=round(rng.uniform(0.55, 0.75), 3))
    return dict(z=round(rng.uniform(1.0, 1.3), 3), ox=round(rng.uniform(0.42, 0.58), 3),
                oy=round(rng.uniform(0.42, 0.58), 3))


patch()


def init_worker(font: str) -> None:
    patch()
    O5._init_font(font)


# ---------------- заготовки ----------------
def prep_segments() -> None:
    """Старые куски берём готовыми из onestate5/seg, новые режем из onestate3/src (h264 30 к/с без B-кадров)."""
    from concurrent.futures import ThreadPoolExecutor
    SEGN.mkdir(parents=True, exist_ok=True)

    def one(k):
        kind, name, t0, t1, _pl, _r = O5.SPANS[k]
        old = O5.SEGD / f"{k}.mp4"
        dest = old if old.exists() else SEGN / f"{k}.mp4"
        if not dest.exists():
            G.cut_segment(O5.OS3 / f"{name}.mp4", t0, t1, dest, 30)
        _c, sw, sh = G.probe(dest)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", f"scale={O5.CW}:{O5.CH}:flags=area,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, O5.CH, O5.CW)
        d = np.abs(np.diff(a.astype(np.int16), axis=0)).mean((1, 2))
        bad = set()
        for i in range(1, len(d)):                       # кадр-повтор посреди движения (сбой записи игры) — не берём
            if d[i] < 0.12 and (d[i - 1] > 0.5 or (i + 1 < len(d) and d[i + 1] > 0.5)):
                bad.add(i + 1)
        return k, dict(path=str(dest), sw=sw, sh=sh, n=len(a), bad=sorted(bad))
    cache = WORK / "segs.json"
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        if set(c) >= set(O5.SPANS) and all(Path(v["path"]).exists() for v in c.values()):
            O5.SEG.update({k: c[k] for k in O5.SPANS})
            return
    with ThreadPoolExecutor(8) as ex:
        for k, meta in ex.map(one, list(O5.SPANS)):
            O5.SEG[k] = meta
    cache.write_text(json.dumps(O5.SEG, ensure_ascii=False), encoding="utf-8")


# ---------------- план ----------------
def candidate(rng: random.Random, kind: str) -> list[dict] | None:
    if kind in ("taxi", "arrest", "chase", "home"):
        return O5.candidate(rng, kind)
    pool = POOLS[kind]
    n = 3 if kind == "cars" else 2 if len(pool) < 3 else rng.choice((2, 3, 3))
    fr = O5.split(rng, n, 2.3 if n == 2 else 1.4, 4.7 if n == 2 else 3.2)
    if not fr:
        return None
    keys: list[str] = []
    for i in range(n):                                 # соседние части — разные места; «кино» и игра чередуются
        prev = keys[-1] if keys else None
        fit = [k for k in pool if k not in keys and O5.SEG[k]["n"] - 2 > fr[i]]   # кусок влезает целиком
        opts = [k for k in fit if prev is None or O5.SPANS[k][5] != O5.SPANS[prev][5] or kind == "cars"]
        opts = opts or fit
        if not opts:
            return None
        keys.append(rng.choice(opts))
    out = []
    for k, f in zip(keys, fr):
        p = O5.piece(rng, k, f)
        if p is None:
            return None
        out.append(p)
    return out


def layout(rng: random.Random, tag: str, comment: int, above: bool) -> dict | None:
    if not above:
        lay = O5.layout(rng, tag, comment)
        return dict(lay, above=False) if lay else None
    ch = O5.TABLE[O5.FONT[tag]][str(comment)]
    for _ in range(40):                                # карточка сверху (как пост с видео), полоса под ней
        gap = rng.randint(24, 44)
        bh = rng.randrange(720, 900, 2)
        card_top = max(236, (O5.H - (ch + gap + bh)) // 2 + rng.randint(-60, 30))   # блок примерно по центру кадра
        card_top -= card_top % 2
        b0 = card_top + ch + gap
        b0 += b0 % 2
        if b0 + bh <= 1556:
            return dict(b0=b0, bh=bh, gap=gap, card_top=card_top, above=True,
                        card_lift=CARD_BOTTOM - ch - card_top)
    return None


CARD_BOTTOM = 0


def make_job(n: int, tag: str, comment: int, rng: random.Random, avatars: list, people: list, dest: Path,
             above: bool) -> dict:
    for _ in range(600):
        pcs = candidate(rng, O5.KIND[comment])
        lay = layout(rng, tag, comment, above)
        if pcs and lay:
            break
    else:
        raise RuntimeError(f"нет плана: {tag} {n} {comment}")
    keys = {p["k"] for p in pcs}
    return dict(n=n, tag=tag, comment=comment, kind=O5.KIND[comment], pieces=pcs, person=list(rng.choice(people)),
                avatar=str(rng.choice(avatars)), seed=rng.randrange(10 ** 9), shade=rng.randrange(10 ** 9),
                bg=rng.choice((255, 254, 253, 252, 251)), tint=rng.choice((0, 0, 1, -1, 2, -2)),
                pitch=round(rng.uniform(0.975, 1.025), 4), dest=str(dest),
                segs={k: O5.SEG[k] for k in keys}, **lay)


def plan(test: bool = False) -> list[dict]:
    B = O5._M["B"]
    avatars = [p for d in B.AVATAR_DIRS if d.is_dir() for p in sorted(d.glob("*.jpg")) if not p.name.startswith("_")]
    people = [tuple(p) for p in B.PEOPLE]
    rng = random.Random(2146)
    jobs = []
    if test:
        pick = [0, 5, 10, 13, 17, 20, 22, 24]          # такси, арест, погоня, квартира, механик, медик, шахта, машины
        for i, c in enumerate(pick):
            tag = "tt" if i % 2 == 0 else "yt"
            jobs.append(make_job(i + 1, tag, c, rng, avatars, people,
                                 WORK / "test" / f"2146_test_{i + 1}_{O5.KIND[c]}_{tag}.mp4", above=i % 2 == 1))
        return jobs
    order = list(range(len(TEXTS)))
    for tag in ("tt", "yt"):
        rng.shuffle(order)
        for n in range(COUNTS[tag]):
            c = order[n % len(order)]
            jobs.append(make_job(n + 1, tag, c, rng, avatars, people, out_path(tag, n), above=(n // len(order) + n) % 2 == 1))
    return jobs


def out_path(tag: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[tag] / f"2146_onestate_{tag}_{n + 1:03d}.mp4"


def qa(path: Path) -> tuple[str | None, list]:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                        "stream=nb_read_frames,width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    w, h, nf = (int(x) for x in r.stdout.strip().split(","))
    if (w, h, nf) != (O5.W, O5.H, O5.NF):
        return f"{w}x{h} {nf} кадров", []
    bad = G.bad_frames(path)
    return (f"плохие кадры {bad[:6]}", bad) if bad else (None, [])


def fix_job(job: dict, bad: list) -> None:
    """Повтор кадра в исходнике (сбой записи игры): помечаем кадр исходника и берём этот кусок с другого места."""
    rng = random.Random(job["seed"] + len(bad) + sum(bad))
    pos = 0
    for i, p in enumerate(job["pieces"]):
        hit = [b for b in bad if pos <= b < pos + p["frames"]]
        if hit:
            sg = job["segs"][p["k"]]
            sg["bad"] = sorted(set(sg["bad"]) | {p["f0"] + b - pos + d for b in hit for d in (-1, 0, 1)})
            O5.SEG[p["k"]] = sg
            np_ = None
            for _ in range(20):
                np_ = O5.piece(rng, p["k"], p["frames"])
                if np_:
                    break
            if np_:
                job["pieces"][i] = np_
        pos += p["frames"]


def render_one(job: dict) -> str:
    for attempt in range(4):
        name = O5.build(job)
        err, bad = qa(Path(job["dest"]))
        if not err:
            return name
        Path(job["dest"]).unlink(missing_ok=True)
        print(f"{name}: {err} — пересобираю", flush=True)
        if bad:
            fix_job(job, bad)
    raise RuntimeError(f"{job['dest']}: брак 4 раза")


def setup(jobs_n: int) -> dict:
    global CARD_BOTTOM
    WORK.mkdir(parents=True, exist_ok=True)
    O5._init_font("default")
    B = O5._M["B"]
    CARD_BOTTOM = B.CARD_BOTTOM
    B.banner_anim()
    prep_segments()
    pools = {tag: ProcessPoolExecutor(jobs_n, initializer=init_worker, initargs=(O5.FONT[tag],)) for tag in ("tt", "yt")}
    for tag in ("tt", "yt"):
        O5.TABLE[O5.FONT[tag]] = pools[tag].submit(O5._table).result()
    return pools


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    pools = setup(a.jobs)
    jobs = plan(test=a.test)
    print(f"план: {len(jobs)} роликов, {time.time() - t0:.0f} с", flush=True)
    if a.test:
        (WORK / "test").mkdir(parents=True, exist_ok=True)
        futs = [pools[j["tag"]].submit(render_one, j) for j in jobs]
        for f in futs:
            print(f.result(), flush=True)
    else:
        from core.farm_node import Claims, Progress
        cl = Claims(WORK / "claims")
        prog = Progress("build_2146_os_comments.py")
        made = [0]
        todo = jobs[::-1] if a.reverse else jobs
        live: list = []

        def finish(key, fut):
            try:
                fut.result()
                cl.done(key)
                made[0] += 1
            except Exception as e:  # noqa: BLE001
                cl.drop(key)
                print("ошибка", key, str(e)[-300:], flush=True)
            prog("2146 OneState: сборка", len(list(cl.d.glob("*.done"))), len(jobs))
            if made[0] and made[0] % 25 == 0:
                print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        for j in todo:
            key = f"{j['tag']}_{j['n']:03d}"
            if Path(j["dest"]).exists() or not cl.take(key):
                continue
            Path(j["dest"]).parent.mkdir(parents=True, exist_ok=True)
            live.append((key, pools[j["tag"]].submit(render_one, j)))
            while sum(not f.done() for _, f in live) >= a.jobs * 2:
                time.sleep(0.3)
            for key_, f in [x for x in live if x[1].done()]:
                finish(key_, f)
                live.remove((key_, f))
        for key_, f in live:
            finish(key_, f)
        prog.close()
        print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    for p in pools.values():
        p.shutdown()
    print(f"готово за {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
