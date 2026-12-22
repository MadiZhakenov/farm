#!/usr/bin/env python3
"""POST-2547 DateMyAge — текстволлы «одиночество 50+» (ТЗ: AIGC-клип человека 50+ дома + блок текста, 6–12 с).

Юзер 22.12: два героя (Diane 58, Frank 62), один и тот же человек в разных бытовых ситуациях (Flow-фото → Veo 8 с).
  * фон — 2 или 3 сцены ОДНОГО героя под сюжет текста (кухня над раковиной → ужин на тарелке …), жёсткие склейки;
    у сцены свой кусок клипа, окно/зум (≤ 1,35 вместе с обрезкой интерфейса), зеркало (кроме кадров с надписями), цвет;
  * текст — 10 текстов ТЗ дословно (assert по каждому слову), переносы по смыслу, один кегль; стили 2360
    (белый с обводкой / с мягкой тенью), общий сдвиг по высоте; женские тексты — Diane, мужские — Frank;
  * звук: TT/IG — тихие трендовые звуки TikTok, YT — треки без Content ID; −14 LUFS;
  * Veo 720p 24 к/с → заготовка 1080×1920 30 к/с (minterpolate, без повторов кадров), плохие хвосты клипов отрезаны,
    в закусочной отрезан нарисованный Veo интерфейс камеры.
  python build_2547_datemyage_walls.py --px            → downloads/2547/px (заготовки)
  python build_2547_datemyage_walls.py --test          → output/_work/2547/test
  python build_2547_datemyage_walls.py --batch --jobs 6 [--reverse]  → output/2547_datemyage_{TT_600,YT_600,IG_50}
    (ПК + ноутбук: заявки output/_work/2547/claims; ноутбук копирует заготовки на свой диск)
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2360_inspoy_walls as I  # noqa: E402  (текст-слой, цвет, звук — одобрено в 2360/2549)
from core import gpu_ffmpeg as G  # noqa: E402

S = I.S
ID = "2547"
W, H, FPS = 1080, 1920, 30
DUR = 12.0
NF = int(DUR * FPS)
WORK = ROOT / "output" / "_work" / ID
RAW = ROOT / "downloads" / ID / "clips_raw"
PX = ROOT / "downloads" / ID / "px"
TZ = ROOT / "downloads" / ID / "tz" / "tz.txt"
ZMAX = 1.35
COUNTS = {"TT": 600, "YT": 600, "IG": 50}

# ключ → (файл Veo, годная длина с, обрезка (x, y, w, h) в 720×1280 или None, есть надписи — без зеркала)
CLIPS = {
    "d01": ("clips_raw/Woman_reading_message_in_bed_57e97cb7.mp4", 6.6, None, False),        # 6,8 с — камера уезжает
    "d02": ("clips_raw/Woman_eating_pasta_in_kitchen_ab6f992f.mp4", 6.8, None, False),       # 7,0 с — уходит, камера поворачивает
    "d03": ("clips_raw/Woman_reading_phone_at_table_fe54154d.mp4", 8.0, None, False),
    "d04": ("clips_raw/Woman_laughing_at_phone_message_f446c558.mp4", 8.0, None, False),
    "d05": ("clips_raw/Woman_typing_on_phone_in_162e62a2.mp4", 7.0, None, False),           # 7,2 с — камера съезжает
    "d06": ("clips_raw/Woman_eating_pancakes_in_diner_4c99e0e0.mp4", 8.0, (52, 0, 618, 1100), False),   # снизу кнопки камеры
    "d08": ("clips_raw/Woman_folding_towels_in_bedroom_ef9fd95f.mp4", 8.0, None, False),
    "d09": ("clips_raw/Woman_eating_popcorn_in_cinema_be8d69f2.mp4", 8.0, None, True),       # стакан Coca-Cola
    "d10": ("clips_raw/Woman_typing_on_phone_4dd22aa2.mp4", 8.0, None, False),
    "d11": ("clips_raw/Woman_stirring_soup_in_kitchen_db44cfbd.mp4", 8.0, None, True),       # коробка соли
    "d12": ("clips_raw/Woman_reading_message_on_phone_691fc509.mp4", 8.0, None, True),       # коврик «welcome»
    "f01": ("clips_raw_f/Man_pouring_and_drinking_coffee_28bdd7fb.mp4", 7.3, None, False),
    "f02": ("clips_raw_f/Man_stirring_soup_and_reading_943a6d0e.mp4", 8.0, None, True),     # пачка лапши
    "f03": ("clips_raw_f/Man_typing_on_phone_06a33c34.mp4", 6.0, None, True),               # 6,0 с — камера уезжает
    "f04": ("clips_raw_f/Man_eating_steak_at_table_0cf499db.mp4", 8.0, None, True),         # кетчуп Heinz
    "f05": ("clips_raw_f/Man_laughing_and_cat_watching_a39af13d.mp4", 8.0, None, False),
    "f06": ("clips_raw_f/Man_nodding_to_music_465c2026.mp4", 8.0, None, False),
    "f07": ("clips_raw_f/Man_reading_phone_in_bed_1286edea.mp4", 6.7, None, False),         # 6,8 с — садится, камера сдвигается
    "f08": ("clips_raw_f/Man_drinking_coffee_on_deck_b24695cd.mp4", 8.0, None, False),
}

# | — фразы можно склеить в строку, || — конец мысли (новая строка), ^ — запасной перенос внутри длинной фразы
PH = [
    "everyone said | “enjoy the peace and quiet” | when my youngest ^ moved out. || i did ^ for about a week. || "
    "then i started eating dinner | over the sink | because sitting down | felt like setting a table ^ for nobody. || "
    "lately there’s someone ^ on DateMyAge | who asks what i’m having. || last night i used a plate.",

    "i miss telling somebody | the stupid little things. || yesterday i saw a dog ^ in sunglasses | "
    "riding in a grocery cart | and reached for my phone | before i remembered | i didn’t have a person | "
    "i send those things to ^ anymore. || i told someone ^ on DateMyAge. || he asked if the dog | "
    "looked like he had a job. || i’m still laughing.",

    "i thought i’d miss the work ^ when i retired. || turns out i miss somebody ^ saying “morning” | "
    "before i’ve had coffee. || i still get up at six | and make a whole pot, | even though ^ it’s just me now. || "
    "i’ve been saying ^ good morning | to someone on DateMyAge ^ this week. || today she beat me to it.",

    "i still say “i’m home” ^ when i come in. || it’s been three years, | but apparently ^ that part of me | "
    "never got the memo. || i put my bag down | and listen for a second | before i turn on the radio. || "
    "last night i was messaging | someone on DateMyAge | when i unlocked the door. || i typed it out. || "
    "he wrote back, ^ “welcome home.”",

    "i moved closer to my daughter ^ at 58. || i love being ten minutes ^ from her. || i also miss walking ^ "
    "into a place | where someone ^ already knows my order. || six months in, | i was still eating breakfast ^ "
    "in the car on saturdays. || someone on DateMyAge | told me where ^ he gets pancakes. || "
    "today i took a seat ^ by the window.",

    "“but you’re always ^ doing something,” | my sister said. || she’s right. | i know how to fill ^ a saturday. || "
    "it’s coming home | after a perfectly good night | and having nobody to whisper | “did you see ^ what she did?” | "
    "to that gets me. || last night i told someone ^ on DateMyAge | the whole ridiculous story. || "
    "she wanted ^ the long version.",

    "i used to keep my phone ^ on silent | because everybody ^ wanted something. || now i leave the sound on, | "
    "even when i’m ^ folding laundry. || for a while | the only texts i got ^ after dinner | were reminders ^ "
    "about appointments. || yesterday someone ^ on DateMyAge | sent me a terrible joke. || i laughed so loud | "
    "i scared the cat.",

    "at 61, i sat staring | at “tell me about yourself” | for twenty minutes. || i could list ^ everyone’s birthdays | "
    "and what time the dog ^ needs his pills. || anything about me ^ felt harder. || i almost closed the app. || "
    "then someone ^ on DateMyAge asked | what i liked listening to ^ in the car. || i put on an album | "
    "i hadn’t played in years.",

    "i clicked two tickets ^ out of habit | and caught myself ^ at checkout. || i sat there debating | "
    "whether i wanted ^ to see the movie | badly enough ^ to go alone. || in the end i went | and got the popcorn | "
    "with too much butter. || i told someone ^ on DateMyAge about it. || he’d seen it too. || "
    "we argued about the ending | until midnight.",

    "i called my sister | to ask how to make her soup. || i’ve made that soup ^ for twenty years. || "
    "i just wanted to hear a voice ^ in the kitchen, | and i couldn’t think | of how to ask for that. || "
    "now someone on DateMyAge | checks in while i cook. || tonight i told her | the soup was getting better. || "
    "i meant the evenings.",
]
# ЧИСТЫЕ куски клипов, с (юзер 22.12: «странности ИИ типа летающая кружка — prohibited, пусть будут нормальные кадры»).
# Разбор каждого клипа по 24 кадрам + крупно (output/_work/2547/check/dense): вырезано всё, где ломается физика —
# кружка сама летит (f01 1,9–3,0), полотенце в воздухе и вытянутая рука (d08 2,2–3,2), кот плывёт (d08 6,7+, f05 4,0–5,3),
# лишняя рука (d01 5,9+, f06 4,0–4,9, f07 6,3+), нож из ниоткуда (d03 5,5+), телефон исчезает (f02 5,0+),
# вилка и нож у рта двумя руками (d06 2,4–3,9, f04 2,3–3,8), светящаяся рука и чёрный экран (f04 4,4–5,9, 7,3+),
# жест пальцем (f06 0,5–1,4), говорит в камеру (d11 до 1,2 и после 4,5).
OK = {
    "d01": [(0, 5.6)], "d02": [(0, 6.8)], "d03": [(0, 5.3)], "d04": [(0, 7.6)], "d05": [(0, 7.0)],
    "d06": [(0, 2.0), (4.1, 8.0)], "d08": [(3.4, 6.5)], "d09": [(0, 8.0)], "d10": [(0, 8.0)], "d11": [(1.2, 4.5)],
    "d12": [(0, 8.0)],
    "f01": [(0, 1.7), (3.1, 7.3)], "f02": [(0, 4.8)], "f03": [(0, 6.0)], "f04": [(0, 2.2), (6.0, 7.2)],
    "f05": [(0, 3.9), (5.4, 8.0)], "f06": [(1.6, 3.9), (5.1, 8.0)], "f07": [(0, 6.1)], "f08": [(0, 8.0)],
}
MIN_SC = 45                                                # сцена не короче 1,5 с

# где человек по ширине кадра (0…1): окно зума держит его в кадре, а не режет к краю
SX = {"d01": 0.5, "d02": 0.62, "d03": 0.22, "d04": 0.55, "d05": 0.5, "d06": 0.5, "d08": 0.5, "d09": 0.62,
      "d10": 0.5, "d11": 0.55, "d12": 0.5,
      "f01": 0.4, "f02": 0.42, "f03": 0.6, "f04": 0.5, "f05": 0.35, "f06": 0.35, "f07": 0.55, "f08": 0.5}
HERO = {0: "D", 1: "D", 2: "F", 3: "D", 4: "D", 5: "F", 6: "D", 7: "D", 8: "D", 9: "F"}
# сцены под сюжет текста: варианты из 2 и 3 сцен (порядок = порядок событий в тексте)
SEQS = {
    0: [("d02", "d03"), ("d02", "d11", "d03"), ("d02", "d10", "d03"), ("d05", "d02", "d03"), ("f02", "f04"), ("f07", "f02", "f04")],     # раковина → тарелка
    1: [("d12", "d04"), ("d01", "d04"), ("d10", "d04"), ("d01", "d12", "d04"), ("d12", "d03", "d04"),
        ("d10", "d01", "d04")],                                                                   # собака → смеётся
    3: [("d05", "d01"), ("d05", "d04"), ("d05", "d11", "d01"), ("d05", "d02", "d04"), ("d05", "d10", "d01")],  # i'm home
    4: [("d12", "d06"), ("d10", "d06"), ("d01", "d06"), ("d10", "d12", "d06"), ("d05", "d12", "d06"),
        ("d01", "d03", "d06")],                                                                   # блины у окна
    6: [("d08", "d04"), ("d03", "d08", "d04"), ("d01", "d08", "d04"), ("d08", "d03", "d04"), ("f07", "f03", "f05"), ("f02", "f07", "f05"), ("f04", "f03", "f05")],     # бельё, кот → шутка
    7: [("d10", "d01"), ("d10", "d12"), ("d10", "d01", "d12"), ("d10", "d12", "d01"), ("d10", "d04"), ("f07", "f06"), ("f03", "f06"), ("f07", "f03", "f06")],  # анкета
    8: [("d09", "d01"), ("d09", "d04"), ("d10", "d09", "d01"), ("d10", "d09", "d04")],            # кино одна → спор
    2: [("f01", "f08"), ("f07", "f08"), ("f07", "f01", "f08"), ("f01", "f07", "f08")],          # 6 утра кофе → «she beat me to it»
    5: [("f06", "f03"), ("f03", "f07"), ("f06", "f03", "f07"), ("f03", "f05"), ("f06", "f03", "f05")],  # вечер → рассказал всё
    9: [("f02", "f04", "f03"), ("f02", "f03"), ("f02", "f07"), ("f02", "f05", "f07"), ("f02", "f04", "f07"), ("f07", "f02", "f04")],          # суп → «i meant the evenings»
}
TT_TRACKS = {"piano_hush_7673184751242676258.mp3": None, "paper_moon_static_7684150368565250075.mp3": None,
             "far_apart_7354103379888769824.mp3": 20.048, "futile_devices_7498146795982228270.mp3": 9.786}
TT_DIRS = [ROOT / "downloads" / "drops_ghost" / "music", ROOT / "downloads" / "drops_ghost" / "music2"]
YT_TRACKS = ["sadpiano_575883.mp3", "piano_508963.mp3", "warm_acoustic_232912.mp3"]

# 2360-слой текста работает с I.PH / I.LAY — подменяем на тексты 2547
I.PH = PH
I.LAY = WORK / "layers"
I.DUR = DUR
I.pack.cache_clear()
I.px_all.cache_clear()
I.music_starts.cache_clear()

_tz = [ln.strip() for ln in TZ.read_text(encoding="utf-8-sig").splitlines() if len(ln.strip()) > 100]
assert len(_tz) == len(PH), len(_tz)
for _k in range(len(PH)):
    assert I.plain(_k).split() == _tz[_k].split(), (_k, [(a, b) for a, b in zip(I.plain(_k).split(), _tz[_k].split()) if a != b][:3])


# ---------------- заготовки ----------------
def base_zoom(c: str) -> float:
    cr = CLIPS[c][2]
    return 1280 / cr[3] if cr else 1.0


def px_one(c: str) -> str:
    f, end, cr, _ = CLIPS[c]
    dest = PX / f"{c}.mp4"
    if dest.exists():
        return f"{c}: есть"
    vf = (f"crop={cr[2]}:{cr[3]}:{cr[0]}:{cr[1]}," if cr else "") + \
        "minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1," \
        f"scale={W}:{H}:flags=lanczos,unsharp=5:5:0.5:5:5:0,format=yuv420p"
    tmp = dest.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(RAW.parent / f), "-t", f"{end:.2f}", "-an", "-vf", vf,
                    "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-g", "15", str(tmp)], check=True)
    bad = G.bad_frames(tmp)
    tmp.replace(dest)
    return f"{c}: готово, повторов посреди движения {len(bad)} {bad[:5]}"


def make_px() -> None:
    PX.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(CLIPS)) as ex:
        for s in ex.map(px_one, CLIPS):
            print(s, flush=True)


def wins(c: str) -> list[tuple[int, int]]:
    n = nframes(c)
    return [(int(a * FPS), min(n, int(b * FPS))) for a, b in OK[c]]


def cap(c: str) -> int:
    return max(b - a for a, b in wins(c))


def seqs_ok(k: int) -> list[tuple]:
    """Только сюжеты, которые помещаются в чистые куски (12 с)."""
    return [s for s in SEQS[k] if sum(cap(c) for c in s) >= NF + 6 and all(cap(c) >= MIN_SC for c in s)]


@functools.lru_cache(None)
def nframes(c: str) -> int:
    return int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                               "stream=nb_read_packets", "-of", "csv=p=0", str(PX / f"{c}.mp4")],
                              capture_output=True, text=True).stdout.strip())


# ---------------- план ----------------
def music_ss(plat: str, rng: random.Random, n: int) -> tuple[Path, float]:
    if plat == "YT":
        tr = S.NOCID / YT_TRACKS[(n + rng.randrange(len(YT_TRACKS))) % len(YT_TRACKS)]
        return tr, rng.choice(I.music_starts(str(tr))) + round(rng.uniform(0, 0.9), 2)
    names = list(TT_TRACKS)
    name = names[(n + rng.randrange(len(names))) % len(names)]
    tr = next(d / name for d in TT_DIRS if (d / name).exists())
    st = TT_TRACKS[name]
    return tr, (st if st is not None else rng.choice(I.music_starts(str(tr))) + round(rng.uniform(0, 0.9), 2))


def variant(rng: random.Random, plat: str, n: int, k: int, nsc: int | None = None, style: str | None = None,
            seq: list[str] | None = None) -> dict:
    if seq is None:
        nsc = nsc or rng.choice((2, 3))
        ok = seqs_ok(k)
        seq = list(rng.choice([s for s in ok if len(s) == nsc] or ok))
    nsc = len(seq)
    caps = [cap(c) for c in seq]
    nfs = [NF // nsc] * nsc
    nfs[-1] += NF - sum(nfs)
    j = rng.randint(-15, 15) if nsc == 2 else rng.randint(-10, 10)
    nfs[0] += j
    nfs[-1] -= j
    for _ in range(nsc * 2):                               # сцена не длиннее чистого куска клипа
        for i in range(nsc):
            if nfs[i] > caps[i]:
                d = nfs[i] - caps[i]
                nfs[i] = caps[i]
                jj = max((x for x in range(nsc) if x != i), key=lambda x: caps[x] - nfs[x])
                nfs[jj] += d
    assert sum(nfs) == NF and all(a <= b for a, b in zip(nfs, caps)) and min(nfs) >= MIN_SC, (seq, nfs, caps)
    mirror = rng.random() < 0.5 and not any(CLIPS[c][3] for c in seq)
    sc = []
    for i, (c, nf) in enumerate(zip(seq, nfs)):
        zx = ZMAX / base_zoom(c)
        z = rng.uniform(1.0, min(1.1, zx)) if i % 2 == 0 else rng.uniform(1.12, min(1.24, zx))
        w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
        x0 = int(max(0, min(W - w, SX.get(c, 0.5) * W - w / 2 + rng.uniform(-0.03, 0.03) * W))) // 2 * 2
        y0 = int((H - h) * rng.uniform(0.3, 0.6)) // 2 * 2
        sc.append(dict(clip=c, src=str(PX / f"{c}.mp4"), f0=(lambda w: rng.randint(w[0], w[1] - nf))(rng.choice([w for w in wins(c) if w[1] - w[0] >= nf])), nf=nf, z=round(z * base_zoom(c), 3),
                       x0=x0, y0=y0, w=w, h=h))
    tr, ss = music_ss(plat, rng, n)
    v = dict(plat=plat, n=n, k=k, sc=sc, mirror=mirror, style=style or rng.choice(("outline", "shadow")),
             dy=rng.choice((-60, -30, 0, 30, 60)),
             bri=round(rng.uniform(-0.04, 0.02), 3), con=round(rng.uniform(0.95, 1.07), 3),
             sat=round(rng.uniform(0.88, 1.1), 3), gam=round(rng.uniform(0.95, 1.05), 3),
             hue=round(rng.uniform(-5, 5), 1), rs=round(rng.uniform(-0.05, 0.05), 3), bs=round(rng.uniform(-0.05, 0.05), 3),
             grain=rng.choice((0, 4, 6)), vig=rng.random() < 0.3, track=tr.name, tdir=str(tr.parent), ss=round(ss, 2))
    assert all(s["z"] <= ZMAX + 1e-3 for s in sc), sc
    return v


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    v = dict(v, vig=False)                     # виньетка удваивала время сборки (22.12), разнообразие — цвет/зум/окно
    png, tx, ty = I.layer(v["k"], v["style"], v["dy"])
    ins, fc = [], []
    for i, s in enumerate(v["sc"]):
        ss = max(0.0, (s["f0"] - 0.25) / FPS)
        ins += G.gpu_input(PX / Path(s["src"]).name, crop=(s["x0"], s["y0"], s["w"], s["h"]), resize=(W, H), ss=ss or None)
        fc.append(f"[{i}:v]trim=end_frame={s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},{I.grade(v)},setsar=1{I.finish(v)},format=yuv420p[s{i}]")
    n = len(v["sc"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    wav = tmp.with_suffix(".wav")
    lu = I.audio_wav(Path(v["tdir"]) / v["track"], v["ss"], wav)
    if not -15.5 <= lu <= -12.5:
        wav.unlink(missing_ok=True)
        raise RuntimeError(f"громкость {lu:.1f} LUFS")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav),
                    "-filter_complex_threads", "3", "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{n + 1}:a", "-t", f"{DUR:.3f}",
                    "-r", str(FPS), *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k",
                    *G.CLEAN, str(tmp)], check=True, timeout=300)
    wav.unlink(missing_ok=True)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(25470)
    rows = [  # (текст, платформа, сцены, стиль)
        (0, "TT", ["d02", "d03"], "outline"),
        (1, "YT", ["d01", "d12", "d04"], "shadow"),
        (3, "TT", ["d05", "d01"], "shadow"),
        (4, "TT", ["d10", "d12", "d06"], "outline"),
        (6, "YT", ["d03", "d08", "d04"], "outline"),
        (8, "TT", ["d10", "d09", "d04"], "shadow"),
        (2, "YT", ["f01", "f08"], "outline"),
        (5, "TT", ["f06", "f03", "f05"], "shadow"),
        (9, "TT", ["f02", "f04", "f03"], "outline"),
    ]
    vs = [variant(rng, pl, i, k, style=st, seq=seq) for i, (k, pl, seq, st) in enumerate(rows)]
    names = [out / f"{ID}_test_{i + 1:02d}_t{v['k'] + 1}_{len(v['sc'])}sc_{v['plat'].lower()}.mp4" for i, v in enumerate(vs)]
    for v in vs:
        I.layer(v["k"], v["style"], v["dy"])
    todo = [(v, p) for v, p in zip(vs, names) if not p.exists()]
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda a: render(*a), todo))
    (out / "plan.json").write_text(json.dumps(vs, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in names:
        print(p.name, flush=True)
    return 0


def plan() -> list[dict]:
    rows = []
    for plat, sh in (("TT", 0), ("YT", 3), ("IG", 7)):
        rng = random.Random(f"2547{plat}")
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, (i + sh) % len(PH)))
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_datemyage_{pl}_{COUNTS[pl]}" / f"{ID}_datemyage_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


def layers_all() -> None:
    for k in range(len(PH)):
        for sty in ("outline", "shadow"):
            for dy in (-60, -30, 0, 30, 60):
                I.layer(k, sty, dy)


def batch(jobs: int, reverse: bool) -> int:
    global PX
    import shutil
    from core.farm_node import REMOTE, Claims, Progress, local_dir
    prog = Progress(f"build_{ID}_datemyage_walls.py")
    prog(f"POST-{ID} DateMyAge текстволлы: подготовка", 0, sum(COUNTS.values()))
    if REMOTE:                                             # ноутбук: заготовки — на свой диск один раз
        d = local_dir(WORK / "px")
        d.mkdir(parents=True, exist_ok=True)
        for c in CLIPS:
            if not (d / f"{c}.mp4").exists():
                shutil.copy2(PX / f"{c}.mp4", d / f"{c}.part")
                (d / f"{c}.part").replace(d / f"{c}.mp4")
        PX = d
    layers_all()
    rows = plan()
    cl = Claims(WORK / "claims")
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
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} DateMyAge текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        if reverse:                                        # юзер 22.12: «акцент на ТТ, потом ЮТ» — ноутбук тоже сначала TT (с конца), потом YT, IG
            rows = [r for pl in ("TT", "YT", "IG") for r in rows[::-1] if r["plat"] == pl]
        list(ex.map(one, rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--px", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--layers", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.px:
        make_px()
    if a.layers:
        layers_all()
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    sys.exit(main())
