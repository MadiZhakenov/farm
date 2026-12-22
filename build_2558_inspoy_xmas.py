#!/usr/bin/env python3
"""POST-2558 Inspoy — рождественские текстволлы, повтор «залетевшей» идеи (рефы downloads/2558/ref: селфи + длинная
история про Рождество и Inspoy). 500 TT + 500 YT + 20 IG × 7,5 с.

ТЗ: «копируем залетевшую айди, текста можно немного менять; рождественская музыка в инст и тикток + побольше приложения
и текст прямо поверх приложухи».
  * основа — build_2549_inspoy_walls.py (фон — девушки Pinterest, запись экрана Inspoy генератором 2534, текст 2360);
  * больше приложения: 2,5 с лицо → 5 с запись экрана (в 2549 было 3 + 4), текст истории на весь ролик — и поверх приложения;
  * тексты: 3 истории рефов дословно + по 2 варианта с парой изменённых слов (9 текстов);
  * звук: TT/IG — рождественский звук TikTok (winter wonderland), хук — на переходе в приложение; YT — без Content ID.
  python build_2558_inspoy_xmas.py --test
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
import build_2549_inspoy_walls as Wl  # noqa: E402

I = Wl.I
ID = "2558"
FPS = 30
WORK = ROOT / "output" / "_work" / ID

# | — фразы можно склеить в строку, || — конец мысли (новая строка), ^ — запасной перенос внутри длинной фразы
PH = [
    # 1 — реф DhF3efaPrsa дословно
    "my boyfriend’s mom told me ^ to dress up | for christmas dinner | because they were | “finally taking ^ a family photo | "
    "with everyone.” || i sent her the outfit | i picked on Inspoy | and she said “perfect, | navy won’t reflect ^ in the glass.” || "
    "i thought she meant ^ the windows. || no. | she’s handing me ^ the camera. || my boyfriend says | that’s actually a compliment | "
    "because she never trusts ^ anyone with that camera. || anyway, | am i taking the picture | or handing it to him | and getting in it?",
    # 2 — реф DhNnCCAxmkL дословно
    "my boyfriend broke up with me | on monday | and his mom just texted | “you’re still coming ^ for christmas though, | right?” || "
    "i thought she was ^ being polite. || then she asked | if i was still wearing | the outfit we picked ^ on Inspoy | "
    "because she’d bought earrings | to go with it. || i told her | it might be awkward ^ for him | and she said “oh, | "
    "he’s coming on the 26th. | i moved him.” || SHE MOVED ^ HER OWN SON. || do i go to dinner | or ask her to come over | "
    "and bring the earrings?",
    # 3 — реф DhPELsnxZDB дословно
    "my boyfriend asked me | to wear something nice | to his parents’ ^ christmas dinner | and then said | “just don’t ask me why.” || "
    "so naturally | i spent an hour on Inspoy | picking an outfit | i’d be okay ^ getting proposed to in. || last night | "
    "he finally told me why. || his mom has been ^ sending pictures | of me in hoodies ^ to his grandma | and his grandma thinks | "
    "i own ONE SHIRT. || do i wear the nice outfit | or buy his grandma | the same hoodie?",
    # 1b
    "my boyfriend’s mom asked me ^ to dress up | for christmas dinner | because they’re | “finally doing ^ a family photo | "
    "with everyone.” || i sent her the outfit | i found on Inspoy | and she said “perfect, | navy won’t reflect ^ in the glass.” || "
    "i assumed she meant ^ the windows. || nope. | she’s handing me ^ the camera. || my boyfriend swears | that’s a compliment | "
    "because she never lets anyone ^ touch that camera. || so, | do i take the picture | or hand it to him | and get in it?",
    # 2b
    "my boyfriend dumped me | on monday | and his mom just texted | “you’re still coming ^ for christmas though, | right?” || "
    "i thought she was ^ just being nice. || then she asked | if i was still wearing | the outfit we picked ^ together on Inspoy | "
    "because she’d bought earrings | to match it. || i said | it might be weird ^ for him | and she said “oh, | "
    "he’s coming on the 26th now. | i moved him.” || SHE MOVED ^ HER OWN SON. || do i go to dinner | or ask her to come over | "
    "with the earrings?",
    # 3b
    "my boyfriend asked me | to dress up | for his parents’ ^ christmas dinner | and then said | “just don’t ask why.” || "
    "so obviously | i spent an hour on Inspoy | picking an outfit | i’d be fine ^ getting proposed to in. || last night | "
    "he finally explained. || his mom keeps ^ sending pictures | of me in hoodies ^ to his grandma | and now his grandma thinks | "
    "i own ONE SHIRT. || do i wear the nice outfit | or get his grandma | the same hoodie?",
    # 1c
    "my boyfriend’s mom told me | to wear something nice | to christmas dinner | because they were | “finally taking ^ a family photo | "
    "with everyone.” || i showed her the outfit | i picked on Inspoy | and she said “perfect, | navy won’t reflect ^ in the glass.” || "
    "i thought she meant ^ the windows. || no. | she’s giving me ^ the camera. || my boyfriend says | it’s actually a compliment | "
    "because nobody else ^ gets to touch that camera. || anyway, | am i taking the picture | or handing it to him | and getting in it?",
    # 2c
    "my boyfriend broke up with me | on monday | and his mom texted me | “you’re still coming ^ for christmas, | right?” || "
    "i figured she was ^ being polite. || then she asked | if i was still wearing | the outfit we found ^ on Inspoy | "
    "because she got me earrings | to go with it. || i told her | it could be awkward ^ for him | and she said “oh, | "
    "he’s coming on the 26th. | i moved him.” || SHE MOVED ^ HER OWN SON. || do i go to dinner | or invite her over | "
    "and ask her to bring the earrings?",
    # 3c
    "my boyfriend asked me | to wear something nice | to his parents’ ^ christmas dinner | and said | “please don’t ask me why.” || "
    "so naturally | i spent an hour on Inspoy | finding an outfit | i’d be okay ^ getting proposed to in. || last night | "
    "he told me why. || his mom has been ^ sending his grandma | pictures of me in hoodies | and his grandma is convinced | "
    "i own ONE SHIRT. || do i wear the nice outfit | or buy his grandma | the matching hoodie?",
]
REF = [   # тексты рефов как на экране (проверка: 1–3 совпадают слово в слово)
    "my boyfriend’s mom told me to dress up for christmas dinner because they were “finally taking a family photo with "
    "everyone.” i sent her the outfit i picked on Inspoy and she said “perfect, navy won’t reflect in the glass.” i thought "
    "she meant the windows. no. she’s handing me the camera. my boyfriend says that’s actually a compliment because she "
    "never trusts anyone with that camera. anyway, am i taking the picture or handing it to him and getting in it?",
    "my boyfriend broke up with me on monday and his mom just texted “you’re still coming for christmas though, right?” i "
    "thought she was being polite. then she asked if i was still wearing the outfit we picked on Inspoy because she’d bought "
    "earrings to go with it. i told her it might be awkward for him and she said “oh, he’s coming on the 26th. i moved him.” "
    "SHE MOVED HER OWN SON. do i go to dinner or ask her to come over and bring the earrings?",
    "my boyfriend asked me to wear something nice to his parents’ christmas dinner and then said “just don’t ask me why.” so "
    "naturally i spent an hour on Inspoy picking an outfit i’d be okay getting proposed to in. last night he finally told me "
    "why. his mom has been sending pictures of me in hoodies to his grandma and his grandma thinks i own ONE SHIRT. do i "
    "wear the nice outfit or buy his grandma the same hoodie?",
]

# ---- подмена параметров 2549
Wl.ID = ID
Wl.WORK = WORK
Wl.NF, Wl.APP_NF = 225, 150                       # 2,5 с лицо → 5 с приложение («побольше приложения»)
Wl.BG_NF = Wl.NF - Wl.APP_NF
Wl.DUR = Wl.NF / FPS
Wl.APP_AT = {"end": Wl.BG_NF}
Wl.COUNTS = {"TT": 500, "YT": 500, "IG": 20}
Wl.PH = PH
Wl.MUSIC2 = ROOT / "downloads" / "xmas_video" / "music"
Wl.TT_TRACKS = {"winter_wonderland_6754260567562651650.mp3": 0.0}   # хук ставится ниже (по громкости)
I.PH = PH
I.LAY = WORK / "layers"
I.DUR = Wl.DUR
I.pack.cache_clear()
I.px_all.cache_clear()
I.music_starts.cache_clear()
TXT_PX = 42                                       # как в рефах: ~40 px, 13–16 строк шириной в безопасную рамку
I.px_all = lambda: TXT_PX                         # noqa: E731
for _k in range(3):
    assert I.plain(_k).split() == REF[_k].split(), (_k, [(a, b) for a, b in zip(I.plain(_k).split(), REF[_k].split()) if a != b][:3])


import functools  # noqa: E402


@functools.lru_cache(maxsize=None)
def xmas_hooks(n: int = 6) -> tuple[float, ...]:
    """Несколько сильных долей трека (3–40 с), разнесённых ≥ 2 с: каждая — момент перехода в приложение."""
    import subprocess

    import numpy as np
    tr = Wl.MUSIC2 / next(iter(Wl.TT_TRACKS))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tr), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    e = np.sqrt(np.convolve(a ** 2, np.ones(800) / 800, "same"))[::800]
    cand = sorted(((e[i:i + 3].mean() - e[i - 6:i - 1].mean(), i / 10) for i in range(30, min(len(e) - 60, 400))), reverse=True)
    out: list[float] = []
    for _j, t in cand:
        if all(abs(t - o) >= 2.0 for o in out):
            out.append(round(t, 2))
        if len(out) == n:
            break
    return tuple(sorted(out))


def xmas_hook() -> float:
    """Момент звука, который придётся на переход в приложение: сильная доля после тихого места (по громкости 0,1 с)."""
    import subprocess

    import numpy as np
    tr = Wl.MUSIC2 / next(iter(Wl.TT_TRACKS))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tr), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    e = np.sqrt(np.convolve(a ** 2, np.ones(800) / 800, "same"))[::800]       # 0,1 с
    best, bt = -1.0, 12.0
    for i in range(30, min(len(e) - 60, 400)):                                 # 3–40 с: хватает и до, и после
        jump = e[i:i + 3].mean() - e[i - 6:i - 1].mean()
        if jump > best:
            best, bt = jump, i / 10
    return round(bt, 2)


def tune(v: dict, rng: random.Random) -> dict:
    """Как в рефах: текст сверху (у верхнего края безопасной рамки); приложение притемнено сильнее, чтобы белый текст
    с обводкой читался прямо поверх экрана."""
    v["dy"] = -999
    v["adim"] = round(rng.uniform(0.74, 0.82), 3)
    if v["track"] in Wl.TT_TRACKS:                       # TT/IG: своя сильная доля трека на переходе в приложение
        v["ss"] = round(rng.choice(xmas_hooks()) - Wl.BG_NF / FPS, 3)
    return v


FOLDER = {p: f"{ID}_inspoy_{p}_{c}" for p, c in Wl.COUNTS.items()}   # одна папка на площадку


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_inspoy_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4"


def plan() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 255821, "YT": 255822, "IG": 255823}[plat])
        use: dict = {}
        for i in range(Wl.COUNTS[plat]):
            rows.append(tune(Wl.variant(rng, plat, i, i % len(PH), use, "pin", "end"), rng))
    return rows


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_inspoy_xmas.py")
    for k in range(len(PH)):
        I.layer(k, "outline", -999)
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                Wl.render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = tune(Wl.variant(rng, v["plat"], v["n"], v["k"], {}, "pin", "end"), rng)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Inspoy рождество: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def test() -> int:
    hook = xmas_hook()
    Wl.TT_TRACKS = {next(iter(Wl.TT_TRACKS)): hook}
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        (out / "_old").mkdir(exist_ok=True)
        f.replace(out / "_old" / f.name)
    px = I.px_all()
    print(f"хук звука {hook} с; кегль {px} px, строк:", [len(I.pack(k, px)) for k in range(len(PH))], flush=True)
    rng = random.Random(2558)
    use: dict = {}
    grid = [(0, "TT", "full"), (1, "TT", "full"), (2, "IG", "win"), (3, "TT", "win"), (4, "YT", "full"), (8, "TT", "full")]
    rows = [tune(Wl.variant(rng, plat, i, k, use, "pin", "end", lay, "outline"), rng) for i, (k, plat, lay) in enumerate(grid)]

    def one(v):
        for _att in range(4):
            dest = out / f"{ID}_t{v['n'] + 1}_text{v['k'] + 1}_{v['lay']}_{v['plat'].lower()}.mp4"
            try:
                Wl.render(v, dest)
                return dest, v
            except Exception as e:  # noqa: BLE001
                print("пересборка", v["n"] + 1, str(e)[-160:], flush=True)
                r2 = random.Random(time.time_ns())
                v = tune(Wl.variant(r2, v["plat"], v["n"], v["k"], {}, "pin", "end", v["lay"], "outline"), r2)
        raise RuntimeError("тест не собрался")

    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["who"], v["app"]["name"], v["track"], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
