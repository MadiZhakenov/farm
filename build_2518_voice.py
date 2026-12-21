#!/usr/bin/env python3
"""POST-2518 Матрёшка / POST-2519 Vibe City · «не рекламные» (21.12): по 100 роликов «без промокодов, без рекламы игры,
просто нарезки как кто-то где-то бегает, с субтитрами и музыкой».

Ролик = один непрерывный кусок игры (бежит / едет по городу), окно 1:1 или 4:5 поверх размытого того же кадра,
снизу субтитры-мысли героя (Матрёшка — RU, Vibe City — pt-BR; без названия игры и промо), музыка без Content ID.
Разнообразие бесплатное: свой момент/окно, кроп и зум ≤ 1,3 (статичный — без дрожи), раскладка, цвет субтитров,
цвет кадра, трек и место в треке, длительность 8–10 с.

Путь: cuvid crop+resize → кадры в памяти → размытый фон + слои субтитров обычным overlay → NVENC. Проверка каждого
ролика: число кадров, звук, громкость, зелёные/чёрные кадры и покадровая сверка окна с исходником.

  python build_2518_nopromo.py --game matr|vibe --test
  python build_2518_nopromo.py --game matr|vibe --batch --jobs 6 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
ZMAX = 1.30
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["drill_438398", "funk_503900", "funk_527077", "funk_614901", "hiphop90s_617537", "hiphop_525029",
          "house_538759", "house_614889", "house_618587", "lofi_568156", "lofi_568164", "lofi_573883",
          "phonk_633169", "trap_512482", "trap_591318", "trap_623043"]
GAMES = {
    "matr": dict(id="2518", name="matreshka", title="POST-2518 Матрёшка · не рекламные нарезки"),
    "vibe": dict(id="2519", name="vibecity", title="POST-2519 Vibe City · не рекламные нарезки"),
}
COUNT = 100

VIBE_CAT = {
    "moto": ("car_1",),                                    # в car_1 едет на скутере, не на машине
    "car": ("1st_car_roadrage", "1st_car_tuning", "car_3", "new_car_customisation_ride",
            "clothes_change_car_shopping"),
    "test": ("driving_test", "driving_test_carcrash"),
    "police": ("in_police", "police_car_chase", "ride_along_shootout"),
    "work": ("factory", "mine_1", "garden", "car_2_oil_well"),
    "crime": ("gang_1st_mission", "house_robbery_gone_wrong", "mafia_house"),
    "city": ("home", "hospital", "randome_1"),
}
VIBE_DIR = ROOT / "downloads" / "2352" / "gpx"
_SG = ROOT / "output" / "_work" / "2519" / "siglip.json"        # output/_work/2519/scan_menu.py: игра > 0, меню < 0
SIGLIP = json.loads(_SG.read_text(encoding="utf-8")) if _SG.exists() else {}

_lock = threading.Lock()


def log(*a) -> None:
    with _lock:
        print(time.strftime("%H:%M:%S"), *a, flush=True)


def ev(x: float) -> int:
    return int(round(x / 2)) * 2


def probe_wh_fps(p: Path) -> tuple[int, int, float]:
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True).stdout.strip().split(",")
    a, b = o[2].split("/")
    return int(o[0]), int(o[1]), float(a) / float(b)


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(p)], capture_output=True, text=True).stdout.strip())


# ---------------- моменты ----------------
def moments(game: str) -> list[dict]:
    """[{src, lo, hi, tags}] — отрезки, где идёт движение без меню/карты/загрузок."""
    out = []
    if game == "matr":
        import matreshka_rp as R
        for sid, sc in R.SCENES.items():
            src = R.SRCV[sc.get("src", "g1")]
            if sc.get("src") == "gon" or not src.exists():
                continue
            out.append(dict(key=sid, src=str(src), lo=sc["lo"] + 0.3, hi=sc["hi"] - 0.3, tags=list(sc["tags"])))
        return out
    import build_2352_vibe_walls as V
    for cat, names in VIBE_CAT.items():
        for nm in names:
            p = VIBE_DIR / f"{nm}.mp4"
            if not p.exists():
                continue
            st = V.live_starts(str(p), 10 * FPS)          # кусок ≥ 10 с целиком в движении
            sg = SIGLIP.get(nm, [])                          # каждая секунда — улица/дорога, не меню/карта/тюнинг
            st = [f0 for f0 in st if len(sg) > f0 // FPS + 11 and min(sg[f0 // FPS:f0 // FPS + 12]) > 0]
            if not st:
                continue
            # разреженные окна: начала не ближе 6 с друг к другу
            last = -1e9
            for f0 in st:
                t = f0 / FPS
                if t - last >= 6:
                    out.append(dict(key=f"{nm}@{int(t)}", src=str(p), lo=t, hi=t + 10.2, tags=[cat]))
                    last = t
    return out


STORIES = json.loads((ROOT / "output" / "_work" / "2518" / "stories.json").read_text(encoding="utf-8"))
VO_DIR = {"matr": ROOT / "downloads" / "2518" / "vo", "vibe": ROOT / "downloads" / "2519" / "vo"}
VOICES = {"matr": ("a", "c"), "vibe": ("a", "b")}
TAIL = 0.7                      # после последнего слова картинка ещё идёт, музыка затухает


def vo_meta(game: str, sid: str, vk: str) -> dict | None:
    j = VO_DIR[game] / f"{sid}_{vk}.json"
    return json.loads(j.read_text(encoding="utf-8")) if j.exists() else None


def plan(game: str, n: int = COUNT, seed: int | None = None, need_vo: bool = True) -> list[dict]:
    """Ролик = история с голосом (Chatterbox, клон голоса) + 2–3 куска игры по теме истории, кадры режутся на стыках
    фраз; у каждого ролика свои куски/кроп/раскладка/трек."""
    g = GAMES[game]
    rng = random.Random(seed if seed is not None else int(g["id"]))
    ms = moments(game)
    use: dict[str, int] = {}
    info: dict[str, tuple] = {}
    sts = list(STORIES[game])
    rng.shuffle(sts)
    rows = []
    for i in range(n):
        st = sts[i % len(sts)]
        vk = VOICES[game][(i // len(sts)) % 2]
        meta = vo_meta(game, st["id"], vk)
        if meta is None:
            if need_vo:
                continue
            meta = dict(dur=18.0, segs=[dict(text=st["text"], start=0.0, end=18.0)])
        D = round((meta["dur"] + TAIL) * FPS) / FPS
        # стыки кадров: около D/k, на паузе между фразами, если она рядом
        maxlen = 9.6 if game == "vibe" else 12.0
        k = max(2, int(np.ceil(D / maxlen)))
        gaps = [(a["end"] + b["start"]) / 2 for a, b in zip(meta["segs"], meta["segs"][1:])]
        cuts, prev = [], 0.0
        for c in range(1, k):
            tgt = D * c / k
            near = [x for x in gaps if abs(x - tgt) <= 1.6 and x - prev >= 3.0 and D - x >= 3.0]
            cut = min(near, key=lambda x: abs(x - tgt)) if near else tgt
            cuts.append(round(cut * FPS) / FPS)
            prev = cut
        bounds = [0.0] + cuts + [D]
        lay = rng.choice(("sq", "43"))
        grade = rng.choice(("none", "warm", "cool", "punch"))
        shots, used_keys = [], set()
        for a, b in zip(bounds, bounds[1:]):
            L = b - a
            cand = [m for m in ms if set(m["tags"]) & set(st["tags"]) and m["key"] not in used_keys
                    and m["hi"] - m["lo"] >= L + 0.1]
            if not cand:
                cand = [m for m in ms if m["key"] not in used_keys and m["hi"] - m["lo"] >= L + 0.1]
            m = min(cand, key=lambda m: (use.get(m["key"], 0), rng.random()))
            use[m["key"]] = use.get(m["key"], 0) + 1
            used_keys.add(m["key"])
            if m["src"] not in info:
                info[m["src"]] = probe_wh_fps(Path(m["src"]))
            sw, sh, _ = info[m["src"]]
            z = round(rng.uniform(1.18, ZMAX), 3)
            ch = sh / z
            cw = ch if lay == "sq" else ch * 4 / 3
            x = min(max(0, rng.uniform(0.35, 0.65) * sw - cw / 2), sw - cw)
            shots.append(dict(key=m["key"], src=m["src"], t0=round(rng.uniform(m["lo"], m["hi"] - L), 2),
                              nf=round(b * FPS) - round(a * FPS), crop=[ev(x), ev(sh - ch), ev(cw), ev(ch)], z=z))
        rows.append(dict(n=len(rows), game=game, story=st["id"], voice=vk, dur=D, lay=lay, grade=grade, shots=shots,
                         segs=meta["segs"], style=rng.choice(("white", "yellow")), px=rng.choice((58, 62)),
                         track=TRACKS[(len(rows) * 7 + rng.randrange(3)) % len(TRACKS)],
                         toff=rng.uniform(0.12, 0.45)))
    return rows


# ---------------- субтитры ----------------
_FC: dict = {}
WEAK = {"ru": set("в во на с со к ко и а но что по за из у о об до не ни от для про как же бы ли при над под через без "
                  "если чтобы когда где мне меня я ты он она мы это так ну его её их мой моя свою свой".split()),
        "pt": set("de da do das dos em no na nos nas pra pro pros e o a os as um uma que com por se me te eu não meu "
                  "minha seu sua mas quando até sem ao à já só é tava ele ela pelo pela todo toda nessa nesse".split())}


def font(px: int) -> ImageFont.FreeTypeFont:
    if px not in _FC:
        _FC[px] = ImageFont.truetype(str(F_BLACK), px)
    return _FC[px]


def sub_chunks(text: str, lang: str) -> list[str]:
    """Фраза → субтитры по 2–4 слова: рвём после знака препинания или на 3-м слове/18 знаках, но не после предлога,
    союза или местоимения (они остаются со следующим словом); одно слово в хвосте — к предыдущему."""
    words, out, cur = text.split(), [], []
    for i, w in enumerate(words):
        if w in ("—", "–") and cur:
            cur.append(w)
            out.append(" ".join(cur)); cur = []
            continue
        cur.append(w)
        nxt_dash = i + 1 < len(words) and words[i + 1] in ("—", "–")
        weak = re.sub(r"[^\w]", "", w.lower()) in WEAK[lang]
        punct = w[-1] in ",.!?:;"
        full = len(cur) >= 3 or len(" ".join(cur)) >= 18
        if nxt_dash:
            continue
        if punct or (full and not weak) or len(cur) >= 5:
            out.append(" ".join(cur)); cur = []
    if cur:
        if out and len(cur) == 1 and len(out[-1]) + len(cur[0]) <= 26 and out[-1][-1] not in ".!?":
            out[-1] += " " + cur[0]
        else:
            out.append(" ".join(cur))
    return out


def sub_timing(segs: list[dict], lang: str) -> list[tuple[str, float, float]]:
    """Внутри фразы время кусков — по числу букв (+ пауза на запятой); фраза — точно по голосу."""
    out = []
    for s in segs:
        cs = sub_chunks(s["text"], lang)
        wts = [len(c) + (4 if c[-1] in ",—" else 0) for c in cs]
        t, span = s["start"], s["end"] - s["start"]
        for c, wv in zip(cs, wts):
            dt = span * wv / sum(wts)
            out.append((c, round(t, 3), round(t + dt, 3)))
            t += dt
    # каждый субтитр держится до начала следующего (без мигания пустотой между фразами)
    return [(c, a, (out[i + 1][1] if i + 1 < len(out) else b + 0.4)) for i, (c, a, b) in enumerate(out)]


def sub_png(text: str, px: int, style: str, dest: Path) -> tuple[int, int]:
    f = font(px)
    sw = max(4, round(px * 0.11))
    while f.getbbox(text, stroke_width=sw)[2] > 790 and px > 40:
        px -= 2
        f, sw = font(px), max(4, round(px * 0.11))
    bb = f.getbbox(text, stroke_width=sw)
    w, h = bb[2] - bb[0] + 8, bb[3] - bb[1] + 8
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fill = (255, 255, 255, 255) if style == "white" else (255, 222, 40, 255)
    ImageDraw.Draw(im).text((4 - bb[0], 4 - bb[1]), text, font=f, fill=fill, stroke_width=sw,
                            stroke_fill=(0, 0, 0, 255))
    im.save(dest)
    return w, h


# ---------------- звук ----------------
_LUFS: dict = {}


def lufs_of(args: list[str]) -> float:
    m = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args, "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    try:
        return float(m[m.rindex("I:"):].split()[1])
    except ValueError:
        return -40.0


def audio(v: dict, dest: Path) -> None:
    """Голос −15 LUFS, музыка на 13 дБ тише, затухание в конце, лимитер."""
    vo = VO_DIR[v["game"]] / f"{v['story']}_{v['voice']}.wav"
    if vo not in _LUFS:
        _LUFS[vo] = lufs_of(["-i", str(vo)])
    tr = NOCID / f"{v['track']}.mp3"
    d = v["dur"]
    off = round(dur(tr) * v["toff"], 2)
    if off + d > dur(tr) - 1:
        off = max(0.0, dur(tr) - d - 1)
    ml = lufs_of(["-ss", f"{off}", "-t", f"{d}", "-i", str(tr)])
    gv, gm = -15 - _LUFS[vo], -28 - ml
    fc = (f"[0:a]aresample=48000,volume={gv:.2f}dB,apad=whole_dur={d}[v];"
          f"[1:a]aresample=48000,volume={gm:.2f}dB,afade=t=in:d=0.3,afade=t=out:st={d - 0.8:.2f}:d=0.8[m];"
          f"[v][m]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.89:level=false[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vo), "-ss", f"{off}", "-t", f"{d + 0.2}", "-i", str(tr),
                    "-filter_complex", fc, "-map", "[a]", "-t", f"{d}", "-ac", "2", str(dest)], check=True)


# ---------------- сборка ----------------
LAY = {"sq": dict(wh=(1080, 1080), y=330, suby=1478), "43": dict(wh=(1080, 810), y=470, suby=1372)}
GRADE = {"none": "", "warm": ",colorbalance=rs=0.04:bs=-0.04,eq=saturation=1.06",
         "cool": ",colorbalance=rs=-0.03:bs=0.04,eq=saturation=1.04",
         "punch": ",eq=contrast=1.06:saturation=1.12"}


def render(v: dict, dest: Path, tmp: Path) -> dict:
    tmp.mkdir(parents=True, exist_ok=True)
    L = LAY[v["lay"]]
    ww, wh = L["wh"]
    nf = round(v["dur"] * FPS)
    assert sum(s["nf"] for s in v["shots"]) == nf
    lang = "ru" if v["game"] == "matr" else "pt"
    subs = []
    for i, (c, a, b) in enumerate(sub_timing(v["segs"], lang)):
        p = tmp / f"s{i}.png"
        c = c[:-1] if c.endswith(".") and not c.endswith("..") else c      # точку в конце субтитра не ставим
        w, h = sub_png(c, v["px"], v["style"], p)
        x, y = (W - w) // 2, L["suby"] - h // 2
        bad = check_box(W, H, (x, y, x + w, y + h))
        if bad:
            raise ValueError(f"субтитр вне рамки: {c} {bad}")
        subs.append((p, x, y, a, min(b, v["dur"])))
    wav = tmp / "a.wav"
    audio(v, wav)
    ns = len(v["shots"])
    ins, fc = [], []
    for k, s in enumerate(v["shots"]):
        ins += G.gpu_input(Path(s["src"]), crop=tuple(s["crop"]), resize=(ww, wh), ss=s["t0"])
        fc.append(f"[{k}:v]fps={FPS},trim=end_frame={s['nf']},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[c{k}]")
    fc.append("".join(f"[c{k}]" for k in range(ns)) + f"concat=n={ns}:v=1:a=0,format=yuv420p{GRADE[v['grade']]},"
              f"split[w][b]")
    fc += [f"[b]scale=141:106,crop=60:106,boxblur=6:2,scale={W}:{H},eq=brightness=-0.10:saturation=1.08[bg]",
           f"[bg][w]overlay=0:{L['y']}[v0]"]
    cur = "v0"
    for i, (p, x, y, a, b) in enumerate(subs):
        fc.append(f"[{ns + 1 + i}:v]loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB,format=rgba[s{i}]")
        fc.append(f"[{cur}][s{i}]overlay={x}:{y}:enable='between(t,{a},{b - 0.001:.3f})':eof_action=pass[v{i + 1}]")
        cur = f"v{i + 1}"
    fc.append(f"[{cur}]format=yuv420p[vo]")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav), *sum((["-i", str(s[0])] for s in subs), []),
           "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", f"{ns}:a", "-frames:v", str(nf), "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return check(v, dest)


# ---------------- проверка ----------------
def frames(cmd: list[str], w: int, h: int) -> np.ndarray:
    """Яркость Y кадров (yuv420p без перевода диапазона: «gray» по-разному растягивает помеченный и непомеченный цвет)."""
    raw = subprocess.run(cmd + ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, w * h * 3 // 2)
    return fr[:, :w * h].reshape(-1, h, w).astype(np.int16)


def check(v: dict, dest: Path) -> dict:
    """Каждый кадр окна = кадр своего куска исходника (один постоянный сдвиг начала на кусок), число кадров, звук."""
    L = LAY[v["lay"]]
    ww, wh = L["wh"]
    nf = round(v["dur"] * FPS)
    cw, ch = 48, round(48 * wh / ww)
    out = frames(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", f"crop={ww}:{wh}:0:{L['y']},scale={cw}:{ch}"],
                 cw, ch)
    res = dict(frames=len(out), ok=True, why=[], match_max=0.0)
    if len(out) != nf:
        res["why"].append(f"кадров {len(out)} ≠ {nf}")
    pre, f0 = 6, 0
    for k, s in enumerate(v["shots"]):
        x, y, w, h = s["crop"]
        src = frames(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, s['t0'] - pre / FPS):.3f}", "-i", s["src"], "-vf",
                      f"fps={FPS},crop={w}:{h}:{x}:{y},format=yuv420p{GRADE[v['grade']]},scale={cw}:{ch}",
                      "-frames:v", str(s["nf"] + 2 * pre)], cw, ch)
        seg = out[f0:f0 + s["nf"]]
        f0 += s["nf"]
        n = len(seg)
        if len(src) < n + pre or n < s["nf"]:
            res["why"].append(f"кусок {k}: исходник/ролик короче {len(src)}/{n}")
            continue
        cand = [(np.abs(seg - src[o:o + n]).mean(axis=(1, 2)), o) for o in range(0, min(2 * pre, len(src) - n) + 1)]
        d, off = min(cand, key=lambda c: c[0].mean())
        res["match_max"] = max(res["match_max"], round(float(d.max()), 2))
        if d.max() > 3:
            res["why"].append(f"кусок {k}: кадры не совпадают с исходником, max {d.max():.1f}, "
                              f"кадры {np.where(d > 3)[0][:6].tolist()}")
    full = frames(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", "scale=54:96"], 54, 96)
    mean = full.mean(axis=(1, 2))
    if (mean < 8).any():
        res["why"].append(f"чёрные кадры {np.where(mean < 8)[0][:5].tolist()}")
    lufs = lufs_of(["-i", str(dest), "-vn"])
    res["lufs"] = lufs
    if not -17 <= lufs <= -12:
        res["why"].append(f"громкость {lufs} LUFS")
    res["ok"] = not res["why"]
    return res


# ---------------- запуск ----------------
def out_dir(game: str) -> Path:
    g = GAMES[game]
    return ROOT / "output" / f"{g['id']}_{g['name']}_{COUNT}"


def out_path(v: dict) -> Path:
    g = GAMES[v["game"]]
    return out_dir(v["game"]) / f"{g['id']}_{g['name']}_{v['n'] + 1:03d}_1.mp4"


def work(game: str) -> Path:
    return ROOT / "output" / "_work" / GAMES[game]["id"]


def test(game: str, k: int = 4) -> int:
    rows = [v for v in plan(game) if v["voice"] == VOICES[game][0]]
    pick, seen = [], set()
    for v in rows:
        if v["story"] not in seen:
            seen.add(v["story"])
            pick.append(v)
        if len(pick) >= k:
            break
    td = work(game) / "test"
    td.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def one(iv):
        i, v = iv
        dest = td / f"{GAMES[game]['id']}_t{i + 1}_{v['story']}_{v['lay']}.mp4"
        r = render(v, dest, work(game) / "tmp" / f"t{i}")
        log(dest.name, [s["key"] for s in v["shots"]], f"{v['dur']:.1f} с", r)
        return r["ok"]

    with ThreadPoolExecutor(4) as ex:
        ok = list(ex.map(one, enumerate(pick)))
    log(f"тестов {len(pick)} за {time.time() - t0:.0f} с, ok {sum(ok)}")
    return 0 if all(ok) else 1


def batch(game: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan(game)
    cl = Claims(work(game) / "claims")
    prog = Progress(f"build_2518_nopromo.py {game}")
    t0, made, bad = time.time(), [0], []
    out_dir(game).mkdir(parents=True, exist_ok=True)
    local = Path(os.environ.get("FARM_LOCAL_WORK", str(work(game) / "tmp")))

    def one(v):
        key = f"{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        tmpd = local / f"{GAMES[game]['id']}_{key}"
        part = tmpd / dest.name
        try:
            for attempt in range(2):
                r = render(v, part, tmpd)
                if r["ok"]:
                    break
                log("перепроверка", key, r["why"])
            if not r["ok"]:
                raise RuntimeError(f"брак: {r['why']}")
            os.replace(part, dest) if part.drive == dest.drive else (dest.write_bytes(part.read_bytes()),
                                                                       part.unlink())
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            bad.append(key)
            log("ошибка", key, str(e)[-300:])
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            log(f"{made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин")
        prog(f"{GAMES[game]['title']}: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    log(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, ошибок {len(bad)}")
    return 1 if bad else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=list(GAMES), required=True)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test(a.game) if a.test else batch(a.game, a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
