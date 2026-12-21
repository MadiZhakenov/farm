#!/usr/bin/env python3
"""POST-2211 Matreshka RP · «слив промокода» TOPCHIK (14.12): 500 TT + 500 YT × 9 с.

ТЗ (doc 1IIfApstsp8L…): ролик-«утечка» — сверху геймплей, снизу ввод кода; хук-кэпшн на русском (строка КАПСОМ + строка
маленькими), 10 текстов ТЗ дословно (переносы по смыслу). Реф — бразильский «слив» Vibe City (t1–t3): 3 с лицо в
балаклаве «тсс» + подпись сверху → 50/50: сверху езда, на шве текст с чёрной обводкой, снизу настоящая запись ввода кода.

Две раскладки (по очереди):
  A — как в ТЗ: 50/50 с первого до последнего кадра; КАПС-строка сверху, маленькая строка на шве;
  B — как реф: 2,8 с лицо «тсс» (пока из рефа t1/t2 — юзер 14.12: «потом сами сгенерим») + КАПС-строка → 50/50 +
      маленькая строка на шве.
Низ — запись юзера (downloads/2211/src/promo_entry.mp4, 14.12): пустое поле → набор TOPCHIK → поле «TOPCHIK ✓»,
финал на галочке (юзер: наград пока нет). Скорость кусков ровно 1, финал держим стоп-кадром.

  python build_2211_matreshka.py --prep          # заготовки низа и лица (один раз)
  python build_2211_matreshka.py --test
  python build_2211_matreshka.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import matreshka_rp as R

ROOT = R.ROOT
WK = ROOT / "output" / "_work" / "2211"
PROMO = ROOT / "downloads" / "2211" / "src" / "promo_entry.mp4"
REFD = Path(r"C:\Users\user\Downloads\Telegram Desktop")
FPS, W, H, HT = 30, 1080, 1920, 840       # верх (езда) 840, низ (ввод кода) 1080: «TOPCHIK ✓» выше подписи TikTok
HB = H - HT
DUR = 9.0
N = round(DUR * FPS)
FL = 2.8                                     # лицо «тсс» в B
CODE = "TOPCHIK"
SW, SH = 2556, 1180                          # запись юзера после поворота

TEXTS = [   # ТЗ дословно: (КАПС-строка, маленькая строка), «|» — перенос по смыслу
    ("ЧТООО КТО-ТО СЛИЛ|ПРОМОКОД В МАТРЁШКЕ РП", "щас проверим го"),
    ("В СМЫСЛЕ СЛИЛИ ПРОМИК|НА МАТРЁШКУ РП", "я уже игру открыл,|надеюсь вы не рофлите"),
    ("ЧЕЛ СКИНУЛ ПРОМИК|НА МАТРЁШКУ РП|В 3 НОЧИ", "и я как дурак|реально зашёл 💀"),
    ("В ЧАТЕ СЛИЛИ ПРОМИК|НА МАТРЁШКУ РП", "я уже набрал «фейк»,|пока не отправляю"),
    ("РЕБЯТ ЧТО ЗА ПРОМИК|ВЫ СКИНУЛИ|НА МАТРЁШКУ РП", "один пишет «работает»,|второй «не ведись»"),
    ("ЧТООО ЭТО ПРОМИК|НА МАТРЁШКУ РП??", "я думал кент мне|пароль от вайфая скинул"),
    ("МНЕ СКИНУЛИ ПРОМИК|НА МАТРЁШКУ РП|СО СЛОВАМИ «ВВЕДИ И ВСЁ»", "он так же говорил|перед тем как меня затроллить"),
    ("КТО-ТО СЛИЛ ПРОМИК|НА МАТРЁШКУ РП|И УДАЛИЛ СООБЩЕНИЕ", "а я успел скопировать ахах"),
    ("Я СКАЗАЛ «НЕ ВЕДИТЕСЬ»|НА СЛИТЫЙ ПРОМИК|В МАТРЁШКЕ РП", "и сам первый пошёл вводить"),
    ("ЧЕЛ СКАЗАЛ ЗАЙТИ|В МАТРЁШКУ РП|«НА СЕКУНДУ»", "теперь диктует мне|промик по буквам 😭"),
]

# сверху — езда (как в рефе: тачка + спидометр снизу)
DRIVE = ["drift", "highway", "traffic", "flip", "crash184", "spin", "bridge", "bridge2", "f3_nightdrift", "f6_drift",
         "f3_jump", "offroad", "donut"]

MUSIC_TT = sorted((ROOT / "downloads" / "2335" / "music").glob("*.mp3"))      # тренды TikTok 14.12
MUSIC_YT = sorted(R.FUNNY.glob("*.mp3"))                                     # Pixabay без Content ID

# низ: куски записи (вид, от, до) в секундах записи; p — панель (справа), k — клавиатура (слева)
SEG = {
    "A": [("p", 0.00, 1.45), ("k", 1.45, 1.90), ("k", 3.40, 8.00), ("p", 8.00, 9.55)],      # 9 с, код в середине
    "B": [("p", 0.90, 1.45), ("k", 3.85, 5.60), ("k", 6.20, 7.55), ("p", 8.00, 9.55)],      # 6,2 с после лица
}
OK_AT = {"A": 1.45 + 0.45 + 4.60, "B": FL + 0.55 + 1.75 + 1.35}                # когда в кадре «TOPCHIK ✓»
ZP = (1.33, 1.35)                            # зум панели (≤ 1,35): по низу — поле «TOPCHIK ✓» выше подписи TikTok
ZK = (1.27, 1.33)                            # зум клавиатуры


def even(v: float) -> int:
    return int(v) // 2 * 2


def ceil_even(v: float) -> int:
    return -int(-v // 2) * 2


def crop_p(z: float) -> tuple[int, int, int, int]:
    h = ceil_even(SH / z)
    w = even(h * W / HB)
    x = even(min(SW - w, 2090 - w / 2))                 # галочка поля левее колонки кнопок TikTok (x ≤ 920)
    return x, SH - h, w, h


def crop_k(z: float) -> tuple[int, int, int, int]:
    h = ceil_even(SH / z)
    w = even(h * W / HB)
    return 0, SH - h, w, h


def bottom_path(lay: str, zi: int) -> Path:
    return WK / "bottom" / f"{lay}_{zi}.mp4"


def face_path(k: int) -> Path:
    return WK / "face" / f"face_{k}.mp4"


# клиент 14.12: «в маске не можем делать, недавно увидели что банят» → лица в маске (flow/z1) убраны,
# B — парень без маски с жестом «тсс» (flow/z2, Flow/Veo 14.12)
LAYS = "AB"
FLOW = Path("downloads/2211/flow/z2")
# файл → с какой секунды (палец идёт к губам в первые ~0,3 с окна; дальше держит до конца окна)
FACES = {1: ("Man_gesturing_silence_2d21f761.mp4", 1.95),       # игровая, монитор
         2: ("Man_making_shh_gesture_ec63d3c4.mp4", 2.80),       # подъезд
         3: ("Man_making_shushing_gesture_f76904f4.mp4", 2.85)}  # комната, лампа


def prep() -> None:
    (WK / "bottom").mkdir(parents=True, exist_ok=True)
    (WK / "face").mkdir(parents=True, exist_ok=True)
    jobs = []
    for lay, segs in SEG.items():
        for zi in range(2):
            dest = bottom_path(lay, zi)
            if dest.exists():
                continue
            tot = DUR if lay == "A" else DUR - FL
            used = sum(b - a for _, a, b in segs)
            fc, labs = "", []
            for j, (kind, a, b) in enumerate(segs):
                x, y, w, h = crop_p(ZP[zi]) if kind == "p" else crop_k(ZK[zi])
                fc += (f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,crop={w}:{h}:{x}:{y},"
                       f"scale={W}:{HB}:flags=lanczos,fps={FPS},setsar=1,format=yuv420p[s{j}];")
                labs.append(f"[s{j}]")
            fc += (f"{''.join(labs)}concat=n={len(labs)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={tot - used + 0.5:.3f},"
                   f"trim=end_frame={round(tot * FPS)}[v]")
            jobs.append(["ffmpeg", "-v", "error", "-y", "-t", "10", "-i", str(PROMO), "-filter_complex", fc, "-map", "[v]",
                         "-c:v", "libx264", "-preset", "fast", "-crf", "10", "-pix_fmt", "yuv420p", "-r", str(FPS), str(dest)])
    for k, (name, st) in FACES.items():
        dest = face_path(k)
        if dest.exists():
            continue
        # Veo 24 к/с → кадр в кадр на 30 к/с (×1,25, без повторов), 720p → 1080p
        jobs.append(["ffmpeg", "-v", "error", "-y", "-ss", f"{st:.2f}", "-i", str(FLOW / name), "-vf",
                     f"setpts=N/{FPS}/TB,scale={W}:{H}:flags=lanczos,unsharp=5:5:0.35,setsar=1,format=yuv420p",
                     "-r", str(FPS), "-frames:v", str(round(FL * FPS) + 6), "-an",
                     "-c:v", "libx264", "-preset", "fast", "-crf", "10", str(dest)])
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda c: subprocess.run(c, check=True), jobs))
    R.scene_stems(DRIVE)
    for t in MUSIC_TT + MUSIC_YT:
        R.music_ss(t)
    print("заготовки:", sorted(p.name for p in (WK / "bottom").glob("*.mp4")), sorted(p.name for p in (WK / "face").glob("*.mp4")))


# ---------------- текст ----------------
def _block(text: str, px0: int, max_w: int, max_h: int, path: Path) -> tuple[int, list[str], int]:
    lines = R.split_lines(text)
    px = R._fit(lines, px0, max_w, max_h, 1.14, path)
    f = R.font(px, path)
    asc, desc = f.getmetrics()
    return px, lines, round(px * 1.14) * (len(lines) - 1) + asc + desc


def _draw(img: Image.Image, text: str, top: float, px0: int, max_w: int, max_h: int, style: str,
          path: Path = R.F_BLACK) -> float:
    px, lines, th = _block(text, px0, max_w, max_h, path)
    f = R.font(px, path)
    asc, _ = f.getmetrics()
    adv = round(px * 1.14)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    for i, s in enumerate(lines):
        R.draw_line(sh, W / 2, top + i * adv + asc + 4, s, f, (0, 0, 0, 210))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6 if style == "shadow" else 3)))
    st = max(3, px // 11) if style == "outline" else 2
    for i, s in enumerate(lines):
        R.draw_line(img, W / 2, top + i * adv + asc, s, f, (255, 255, 255, 255), stroke=st, sfill=(0, 0, 0, 255))
    return top + th


def fade_png() -> Path:
    """Затемнение верха кадра (остатки чата сервера в окне игры, как в 2335) — отдельный слой, не текст."""
    p = WK / "fade.png"
    if not p.exists():
        a = (245 * (1 - np.linspace(0, 1, 120)) ** 1.3).astype(np.uint8)
        g = np.zeros((120, W, 4), np.uint8)
        g[..., 3] = a[:, None]
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(g, "RGBA").save(p)
    return p


def seam(img: Image.Image, text: str) -> float:
    """Маленькая строка — ровно на шве; → верх её блока."""
    px, lines, th = _block(text, 54, 780, 190, R.F_BLACK)
    top = HT - th / 2 - 4
    _draw(img, text, top, 54, 780, 190, "outline")
    return top


def layer_a(ti: int) -> Image.Image:
    big, small = TEXTS[ti]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    top = seam(img, small)                               # юзер 14.12: КАПС — над нижней границей верхнего блока, как в рефе
    _, _, th = _block(big, 58, 770, 300, R.F_BLACK)
    _draw(img, big, top - 14 - th, 58, 770, 300, "outline")
    return img


def layer_face(ti: int) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _, _, th = _block(TEXTS[ti][0], 62, 760, 260, R.F_BLACK)
    _draw(img, TEXTS[ti][0], max(224, 420 - th / 2), 62, 760, 260, "shadow")     # над головой, глаза открыты
    return img


def layer_split(ti: int) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    seam(img, TEXTS[ti][1])
    return img


def layer(kind: str, ti: int) -> tuple[Path, int, int]:
    mk = {"a": layer_a, "f": layer_face, "s": layer_split}[kind]
    return R.cached_layer(f"2211v2|{kind}|{TEXTS[ti]}", lambda: mk(ti), f"2211 {kind} {ti}")


# ---------------- план ----------------
def starts(sid: str) -> list[float]:
    sc = R.SCENES[sid]
    _, _, sfps = R.src_info(sc.get("src", "g1"))
    a, b = sc["lo"] + 0.2, sc["hi"] - DUR - 0.3
    return [R.snap(a + k * 0.25, sfps) for k in range(int((b - a) / 0.25) + 1)] if b > a else []


def plan(i: int, plat: str, salt: int = 0) -> dict:
    rng = random.Random(f"2211-{plat}-{i}" + (f"-r{salt}" if salt else ""))   # salt: другой кусок, если сверка не прошла
    lay = LAYS[i % len(LAYS)]
    ti = (i // 2 + (5 if plat == "YT" else 0)) % len(TEXTS)
    pool = [s for s in DRIVE if s in R.SCENES and starts(s)]
    sid = pool[(i // 20 + i * 7) % len(pool)]
    sc = R.SCENES[sid]
    src = sc.get("src", "g1")
    sw, sh, _ = R.src_info(src)
    S = rng.choice(starts(sid))
    z = rng.uniform(1.27, R.ZMAX)                       # окно по низу записи: чат сверху срезан
    ch = ceil_even(sh / z)
    cw = even(ch * W / HT)
    z = round(sh / ch, 4)
    assert z <= R.ZMAX + 1e-6, z
    cx = sw * sc.get("cx", 0.5) + rng.uniform(-0.05, 0.05) * sw
    x0 = even(min(max(cx - cw / 2, 0), sw - cw))
    y0 = even(sh - ch)
    music = MUSIC_TT if plat == "TT" else MUSIC_YT
    track = music[rng.randrange(len(music))]
    return dict(i=i, plat=plat, lay=lay, ti=ti, sid=sid, src=src, S=round(S, 4), crop=[x0, y0, cw, ch], z=z,
                zi=rng.randrange(2), face=1 + (i // 2) % len(FACES), fmir=rng.random() < 0.5, track=str(track),
                m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-2, 2)), 2), wi=rng.randrange(2))


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    n = N * R.SR // FPS
    dur = n / R.SR
    sc = R.SCENES[v["sid"]]
    t = np.arange(n, dtype=np.float32) / R.SR
    game = R.load_audio(R.stem_path(v["sid"]), v["S"] - (sc["lo"] - 1.0), dur)
    lg = R.lufs(game)
    if lg > -60:
        game *= 10 ** ((-17.0 - lg) / 20)
    fl = FL if v["lay"] == "B" else 0.0
    if fl:                                               # на лице игра почти не слышна
        game *= (0.12 + 0.88 * np.clip((t - fl) / 0.12, 0, 1))[:, None]
    mu = R.load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    env = np.minimum(np.clip(t / 0.12, 0, 1), np.clip((dur - t) / 0.6, 0, 1))
    mu *= env[:, None]
    sfx = np.zeros_like(game)
    hits = [(R.POP[v["wi"]], OK_AT[v["lay"]], 0.5, -18.0)]
    if fl:
        hits.append((R.WHOOSH[v["wi"]], fl - 0.25, 0.9, -22.0))
    for path, t_, ln, db in hits:
        s_ = R.load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - R.loud_db(s_)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s_), n - i0)
        sfx[i0:i0 + k] += s_[:k]
    mix = game + mu + sfx
    fo = int(0.4 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
def render(v: dict, dest: Path, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    audio(v, keep / "a.wav")
    vin = R.G.gpu_input(R.SRCV[v["src"]], crop=tuple(v["crop"]), resize=(W, HT))
    bot = bottom_path(v["lay"], v["zi"])
    top = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
           f"pad={W}:{H}:0:0:black[base];")
    fd = str(fade_png())
    if v["lay"] == "A":
        lp, lx, ly = layer("a", v["ti"])
        ins = ["-i", str(bot), "-i", fd, "-i", str(lp)]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][2:v]overlay=0:0[s1];[s1][3:v]overlay={lx}:{ly},format=yuv420p[v]")
        ai = 4
    else:
        lf, fx, fy = layer("f", v["ti"])
        ls, sx, sy = layer("s", v["ti"])
        ins = ["-i", str(bot), "-i", str(face_path(v["face"])), "-i", fd, "-i", str(lf), "-i", str(ls)]
        fm = ",hflip" if v["fmir"] else ""
        fc = (top + f"[1:v]setpts=PTS-STARTPTS+{FL}/TB,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][3:v]overlay=0:0[s0f];"
              f"[2:v]trim=end_frame={round(FL * FPS)},setpts=PTS-STARTPTS{fm},setsar=1[f];"
              f"[s0f][f]overlay=0:0:eof_action=pass[s1];[s1][4:v]overlay={fx}:{fy}:enable='lt(t,{FL})'[s2];"
              f"[s2][5:v]overlay={sx}:{sy}:enable='gte(t,{FL})',format=yuv420p[v]")
        ai = 6
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{DUR + 0.4:.3f}", *vin, *ins,
           "-i", str(keep / "a.wav"), "-filter_complex", fc, "-map", "[v]", "-map", f"{ai}:a", "-frames:v", str(N),
           "-r", str(FPS), *R.G.NVENC, *R.LOUD, "-t", f"{DUR:.3f}", *R.G.CLEAN, str(tmp)]
    R.run_ff(cmd)
    tmp.replace(dest)


def frame_check(v: dict, dest: Path) -> dict:
    """Верхняя половина (езда) без надписей: каждый кадр = кадр исходника по плану (лучше соседних ±3)."""
    b0, b1 = (140, 520) if v["lay"] == "A" else (140, 770)
    f0 = 0 if v["lay"] == "A" else round(FL * FPS) + 1
    x, y, w, h = v["crop"]
    ref = R._gray(["-ss", f"{v['S']:.4f}", "-t", f"{DUR + 0.4:.3f}", *R.CHK_DEC, "-i", str(R.SRCV[v["src"]]), "-vf",
                   f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},crop={w}:{h}:{x}:{y},scale={W}:{HT}:flags=area,"
                   f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    out = R._gray([*R.CHK_DEC, "-i", str(dest), "-vf", f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    res = dict(frames=len(out), shifts=[], junk=[], own_rep=[])
    if len(out) != N or len(ref) < N:
        res["error"] = f"кадров {len(out)} / эталон {len(ref)} / план {N}"
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    for f in range(f0, N):
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            res["junk"].append(f)
        elif best != 0 and d[0] - d[best] > 0.8:
            res["shifts"].append((f, best))
    dr = np.abs(np.diff(ref, axis=0)).mean(axis=(1, 2))
    do = np.abs(np.diff(out, axis=0)).mean(axis=(1, 2))
    res["own_rep"] = [i + 1 for i, x_ in enumerate(do) if i + 1 > f0 and x_ < 0.35 and dr[i] > max(1.0, 4 * x_)]
    return res


def check(v: dict, dest: Path) -> dict:
    res = frame_check(v, dest)
    res["bad_frames"] = R.G.bad_frames(dest)
    res["ok"] = not res.get("error") and not res["shifts"] and not res["junk"] and not res["own_rep"]
    return res


def build_one(v: dict, dest: Path, keep_root: Path) -> dict:
    keep = keep_root / dest.stem
    for att in range(2):
        render(v, dest, keep)
        res = check(v, dest)
        if res["ok"]:
            return res
        R.log(f"брак {dest.name} (попытка {att + 1}): {json.dumps({k: res[k] for k in res if k != 'bad_frames'})[:300]}")
    dest.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: сверка не прошла")


def out_path(plat: str, i: int, n: int) -> Path:
    k = i // 200
    size = min(200, n - k * 200)
    return (ROOT / "output" / f"2211_matreshka_{CODE}_{plat}_{size}_p{k + 1}"
            / f"2211_matreshka_{plat.lower()}_{i + 1:03d}_1.mp4")


def test() -> int:
    d = R.MW / "tests" / "2211"
    d.mkdir(parents=True, exist_ok=True)
    picks = [(0, "TT"), (1, "TT"), (3, "TT"), (4, "TT"), (5, "TT"), (16, "TT")]      # B: лица 1, 2, 3
    t0 = time.time()

    def one(p):
        i, plat = p
        v = plan(i, plat)
        dest = d / f"2211_test_{i + 1}_{v['lay']}_t{v['ti']}_{v['sid']}.mp4"
        render(v, dest, WK / "keep" / dest.stem)
        res = check(v, dest)
        return dest, v, res

    with ThreadPoolExecutor(3) as ex:
        out = list(ex.map(one, picks))
    for dest, v, res in out:
        R.log(f"{dest.name}: зум {v['z']}, лицо {v['face'] if v['lay'] == 'B' else '-'}; сверка ок={res['ok']} "
              f"сдвигов {len(res['shifts'])} мусор {len(res['junk'])} свои повторы {len(res['own_rep'])}; "
              f"bad_frames {len(res['bad_frames'])} {res['bad_frames'][:8]} {res.get('error', '')}")
    (d / "plans.json").write_text(json.dumps([v for _, v, _ in out], ensure_ascii=False, indent=1), encoding="utf-8")
    R.log(f"2211: тестов {len(out)} за {time.time() - t0:.0f} с")
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i, n) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(R.MW / "claims" / "2211")
    prog = Progress("build_2211_matreshka.py")
    prep()
    keep_root = local_dir(WK / "jobs")
    made, t0 = [0], time.time()

    def one(row):
        plat, i, n = row
        key = f"{plat}_{i:04d}"
        dest = out_path(plat, i, n)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for salt in range(4):                           # брак сверки → другой кусок исходника той же строки
            try:
                build_one(plan(i, plat, salt), dest, keep_root)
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
        prog(f"2211 Matreshka слив: сборка + сверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    R.log(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.prep:
        prep()
        return 0
    if a.test:
        prep()
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
