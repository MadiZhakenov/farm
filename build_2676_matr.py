#!/usr/bin/env python3
"""POST-2676 (1000 TT + 1000 YT) и POST-2695 (+700) — Матрёшка RP · реакции стримеров · SWAGA. Тот же формат, что принятый
POST-2619 v3 (build_2619_v2.py), но 8 НОВЫХ сцен из других записей клиента + 8 прежних, и новая реакция (Зубарев).

Все окна сцен собраны в один файл scenes.mp4 (1920×886, 30 к/с, ключевой кадр каждые 15) + голоса/звуки игры отдельно —
сборщик 2619 берёт его вместо fix.mp4, времена сцен пересчитываются сами.

  python build_2676_matr.py prep                       один раз: scenes.mp4, голоса, звуки
  python build_2676_matr.py test  --id 2676            по ролику на новую сцену → output/_work/<ID>/qa
  python build_2676_matr.py batch --id 2676 --jobs 4 [--reverse]
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import build_2619_v2 as V
from core import gpu_ffmpeg as G

ROOT = Path(__file__).resolve().parent
W76 = ROOT / "output" / "_work" / "2676"
SC = W76 / "scenes"
SND = W76 / "snd"
SR = 48000
PROJ = {"2676": {"TT": 1000, "YT": 1000}, "2695": {"ALL": 700}}
G1 = ROOT / "downloads" / "matryoshka" / "src" / "gta_video_1.mp4"
F3 = ROOT / "downloads" / "night_1122" / "1738_mat" / "raw3" / "f3.mp4"
# окно сцены: (файл, начало, конец, начало файла звука, осветление ночных записей)
WIN = {"gflip": (G1, 1236.0, 1253.0, 1234, 0), "crash184": (G1, 1344.0, 1361.0, 1340, 0), "spin": (G1, 1414.0, 1431.0, 1412, 0),
       "carsteal": (G1, 566.0, 583.0, 564, 0), "chase": (G1, 3281.0, 3300.0, 3276, 0), "omon": (G1, 3295.0, 3317.0, 3294, 0),
       "njump": (F3, 243.0, 261.0, 243, 1), "nrail": (F3, 716.0, 735.0, 716, 1)}
OLD = {"fine": (193.5, 214.5), "jump": (1275.5, 1292.5), "van": (625.5, 644.0), "flip": (646.5, 664.0), "steal": (298.5, 319.0),
       "left1": (485.0, 496.5), "water": (1492.5, 1511.0), "repair": (847.5, 865.0)}
NEW = json.loads((W76 / "moments_new.json").read_text(encoding="utf-8")) if (W76 / "moments_new.json").exists() else {}
PLAN_NEW = {"gflip": ["K3", "K4", "K10", "P11", "K20"], "crash184": ["K3", "K4", "K10", "P11", "K11"], "spin": ["K3", "K4", "K10", "P11", "K20"],
            "njump": ["K3", "K4", "K10", "P11", "K20"], "nrail": ["K3", "K4", "K10", "K11", "K20"], "carsteal": ["K6", "K7", "K3L"],
            "omon": ["K7", "K4", "K6"]}


# --- строгий разбор тестов 30.12 (юзер: «относись жёстко»)
DROP = {"chase"}                                        # погоня без развязки; та же история с шуткой — в omon
FIX_M = {                                               # правки сцен поверх moments_new.json
    "omon": {"gsub_y": 900, "lines": [[3302.57, 3303.9, "Давай! Мы идём за тобой!", 3], [3303.95, 3305.13, "Мы уже выехали!", 2], [3307.85, 3310.05, "Опа! Ой-ой-ой-ой!", 2],
                                      [3310.22, 3312.2, "Что-то мы куда-то не туда пришли!", 3], [3312.35, 3313.95, "Ой-ой-ой…", 1]]},
    "carsteal": {"lines": [[569.3, 570.53, "Ты не можешь продать эту тачку.", 2], [571.22, 572.49, "Он в неё сел!", 3]]},
    "crash184": {"hooks": ["друг сказал «едь жёстко».|ну я и поехал", "разогнался на пустой трассе|и забыл про тормоза", "вся трасса свободна,|кроме одной красной тачки"]},
}
HOOKS = {                                               # длиннее 28 знаков хук сжимался в мелкий текст — те же мысли короче
    "spin": {"встал посреди трассы поболтать.|через 5 секунд снесли": "встал поболтать на трассе.|через 5 секунд снесли"},
    "omon": {"хотел поговорить с одним полицейским,|а там его друзья": "хотел поговорить с одним,|а там весь ОМОН"},
    "fine": {"разогнался до 200,|а штраф прилетел прямо в воздухе": "разогнался до 200.|штраф прилетел в воздухе"},
    "jump": {"прыгнули с трамплина,|а античит решил, что летать нельзя": "прыгнули с трамплина,|а античит против", "выпрыгнул из тачки на 120 км/ч|ради красивого кадра": "выпрыгнул на 120 км/ч|ради красивого кадра"},
    "van": {"хотел красиво объехать газель,|а газель решила полетать": "хотел объехать газель,|а она решила полетать"},
    "flip": {"дрифт закончился немного не так,|как я планировал": "дрифт закончился|немного не по плану"},
    "steal": {"попросил друга открыть тачку|и сразу решил, что она моя": "попросил открыть тачку|и решил, что она моя"},
    "repair": {"купил ремонт, а он не работает.|ладно, покупаю новую": "ремонт не помог.|ладно, покупаю новую"},
}
G0_HOOK = {("gflip", "«ты меня"): (1241.3, 1241.9), ("crash184", "разогнался"): (1349.1, 1349.4), ("crash184", "вся трасса"): (1349.1, 1349.4)}   # хук не про первую реплику — ближе к событию
OLD_FIX = {"left1": {"hsub_y": 800}}                      # реплика ложилась на игровое «Есть новое сообщение!»
G0_OLD = {"fine": (200.6, 201.4), "flip": (651.2, 652.0), "water": (1498.0, 1498.9)}     # прежние сцены: было 8–10 с до события


def offsets() -> dict[str, tuple[float, float]]:
    """Сцена → (её начало в scenes.mp4, начало окна в исходнике)."""
    t, out = 0.0, {}
    for k, w in [(k, (w[1], w[2])) for k, w in WIN.items()] + list(OLD.items()):
        out[k] = (t, w[0])
        t = round(t + w[1] - w[0], 3)
    return out


def shift_moment(m: dict, d: float) -> dict:
    m = copy.deepcopy(m)
    for k in ("e", "peak"):
        if k in m:
            m[k] = round(m[k] + d, 3)
    for k in ("g0", "end", "st_at", "g0_early"):
        if k in m:
            m[k] = tuple(round(x + d, 3) for x in m[k])
    m["lines"] = [(round(a + d, 3), round(b + d, 3), t, p) for a, b, t, p in m["lines"]]
    m["beep"] = [(round(a + d, 3), round(b + d, 3)) for a, b in m.get("beep", [])]
    m["cx"] = [(round(t + d, 3), x) for t, x in m["cx"]]
    return m


def prep() -> None:
    SC.mkdir(parents=True, exist_ok=True)
    jobs = [(k, w[0], w[1], w[2], w[4]) for k, w in WIN.items()] + [(k, V.DL / "fixed" / "fix.mp4", a, b, 0) for k, (a, b) in OLD.items()]
    parts = []
    for k, src, a, b, lit in jobs:
        n, p = round((b - a) * 30), SC / f"{k}.mp4"
        parts.append(p)
        if p.exists():
            continue
        eq = ",eq=gamma=1.35:brightness=0.02:saturation=1.12" if lit else ""
        tmp = SC / f"{k}.part.mp4"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-ss", f"{a:.3f}", "-t", f"{b - a + 0.2:.3f}", "-i", str(src), "-vf",
                            f"fps=30,scale=1920:886:flags=bicubic,setsar=1{eq},format=yuv420p,tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={n},setpts=N/30/TB",
                            "-an", "-r", "30", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-g", "15", "-bf", "0", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True, errors="replace")
        got = V.B.nframes(tmp) if tmp.exists() else 0
        if r.returncode or got != n:
            raise SystemExit(f"{k}: кадров {got} из {n} {r.stderr[-500:]}")
        tmp.replace(p)
        print(k, n, "кадров", flush=True)
    (SC / "list.txt").write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(SC / "list.txt"), "-c", "copy", str(SC / "scenes.mp4")], check=True)
    vo, bg = [], []
    for k, w in WIN.items():
        for lst, nm in ((vo, "voc"), (bg, "bg")):
            lst.append(V.B.read_audio(SND / f"{k}_{nm}.wav", w[1] - w[3], w[2] - w[1]))
    for k, (a, b) in OLD.items():
        vo.append(V.B.read_audio(V.V2 / "game_voc.wav", a, b - a))
        bg.append(V.B.read_audio(V.V2 / "game_bg.wav", a, b - a))
    wins = [w[2] - w[1] for w in WIN.values()] + [b - a for a, b in OLD.values()]
    for nm, lst in (("voc", vo), ("bg", bg)):
        x = np.concatenate([np.pad(z[:round(d * SR)], ((0, max(0, round(d * SR) - len(z))), (0, 0))) for z, d in zip(lst, wins)]).astype(np.float32)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "pcm_f32le", str(SC / f"{nm}.wav")], input=x.tobytes(), check=True)
    print("scenes.mp4", sum(wins), "с, кадров", V.B.nframes(SC / "scenes.mp4"), "ждал", round(sum(wins) * 30))


def sub_frames(text: str, color: tuple, px: int) -> list:
    """Субтитр сборщика 2619, но длиннее 24 знаков — две ровные строки (растёт вверх, лицо не закрывает)."""
    from PIL import Image
    w, lines = text.split(), [text]
    if len(text) > 24:
        k = min(range(1, len(w)), key=lambda q: abs(len(" ".join(w[:q])) - len(" ".join(w[q:]))) - (6 if w[q - 1][-1] in ",.!?…" else 0))
        lines = [" ".join(w[:k]), " ".join(w[k:])]
    ims = V.X.text_block([(t, color) for t in lines], px, stroke=5, maxw=720)      # по картинке на строку
    base, step = ims[0], int(px * 1.16)
    if len(ims) > 1:                                                   # снизу поле в высоту строки — блок растёт вверх
        base = Image.new("RGBA", (max(q.width for q in ims), ims[0].height + 2 * step), (0, 0, 0, 0))
        for k, q in enumerate(ims):
            base.alpha_composite(q, ((base.width - q.width) // 2, k * step))
    cv = (int(base.width * 1.16) // 2 * 2, int(base.height * 1.16) // 2 * 2)
    return [V.X._scaled(base, sc, min(1.0, (i + 1) / 2), cv) for i, sc in enumerate([1.14, 1.07, 1.02, 1.0])]


def mix_audio(v: dict, track: list[dict], glines: list, slines: list) -> np.ndarray:
    """Как в 2619, но громкость голосов меряется по самим репликам (короткий выкрик не вылетает на 10 дБ над остальным), писк тише."""
    m = V.MOMENTS[v["mid"]]
    g0, L = v["g0"], v["L"]
    n = int(round(L * SR))
    bg, vo, st = V.read_wav(V.BG_WAV, g0, L), V.read_wav(V.VOC_WAV, g0, L), np.zeros((n, 2), np.float32)
    rms = lambda x, sp: 20 * np.log10(np.sqrt(np.mean(np.concatenate([x[int(max(0, a) * SR):int(b * SR)] for a, b in sp]) ** 2)) + 1e-6)  # noqa: E731
    vo *= V.env(n, [(a - 0.06, b + 0.12) for a, b, _ in glines])[:, None]
    if glines:
        for a, b, _ in glines:                                         # каждый игрок — к одной громкости
            i0, i1 = int(max(0, a - 0.06) * SR), min(n, int((b + 0.12) * SR))
            vo[i0:i1] *= 10 ** (np.clip(-17.5 - rms(vo, [(a, b)]), -12, 14) / 20)
        soft_beep(vo, [(t0 - g0, t1 - g0) for t0, t1 in m.get("beep", [])])
    for s in track:
        x = V.read_wav(V.DL / "streamers" / f"{V.CLIPS[s['clip']]['f']}.mp4", s["c0"], s["b"] - s["a"])
        mine = [(a, b) for a, b, _ in slines if s["a"] - 0.01 <= a < s["b"]]
        x *= V.env(len(x), [(a - s["a"] - 0.08, b - s["a"] + 0.2) for a, b in mine])[:, None]
        i0 = int(round(s["a"] * SR))
        k = min(len(x), n - i0)
        if k > 0:
            st[i0:i0 + k] += x[:k]
    if slines:
        st *= 10 ** ((-15.0 - rms(st, [(a, b) for a, b, _ in slines])) / 20)
        for a, b, _ in slines:                                         # тише других реплик клипа больше чем на 4 дБ — подтянуть
            r = rms(st, [(a, b)])
            up = np.clip(-17.5 - r, 0, 6) if r < -15 else np.clip(-12.5 - r, -8, 0)      # и не громче их больше чем на 2,5
            st[int(max(0, a - 0.08) * SR):int((b + 0.2) * SR)] *= 10 ** (up / 20)
    for s in track:
        soft_beep(st, s["beep"])
    bg *= 10 ** ((-23.0 - rms(bg, [(0, L)])) / 20)
    duck = V.env(n, [(a - 0.05, b + 0.1) for a, b, _ in [*glines, *slines]], 0.12)
    bed, sp = bg * (1 - 0.35 * duck)[:, None], vo + st
    for _ in range(3):                                                 # одно короткое слово на весь ролик после выравнивания не бьёт по ушам
        over = rms(sp, [(a, b) for a, b, _ in [*glines, *slines]]) - 14.0 - V.B.lufs(bed + sp) + 11.5 if glines or slines else 0
        if over <= 0.2:
            break
        sp = sp * 10 ** (-over / 20)
    au = bed + sp
    au *= 10 ** ((-14.0 - V.B.lufs(au)) / 20)
    au = V.B.limiter(au, 0.84)
    au *= 10 ** (np.clip(-14.0 - V.B.lufs(au), -1, 2) / 20)
    fo = int(0.25 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    return V.B.limiter(au, 0.84)


def soft_beep(a: np.ndarray, spans: list) -> None:
    for t0, t1 in spans:
        i0, i1 = max(0, int(t0 * SR)), min(len(a), int(t1 * SR))
        if i1 - i0 < 480:
            continue
        lv = float(np.sqrt((a[i0:i1] ** 2).mean()))
        if lv < 1e-3:                                                  # реплику заглушил выбор «один голос» — писка тоже нет
            continue
        w = np.ones(i1 - i0, np.float32)
        r = 240
        w[:r], w[-r:] = np.linspace(0, 1, r), np.linspace(1, 0, r)
        a[i0:i1] *= (1 - w)[:, None]
        a[i0:i1] += (np.sin(2 * np.pi * 1000 * np.arange(i1 - i0) / SR) * min(0.13, lv * 0.9) * w).astype(np.float32)[:, None]


def frame_check(part: Path, q: dict, thr: float = 38.0) -> list:
    """Каждый кадр готового ролика = кадр игры по плану: тот же граф до слоёв (игра распакована процессором) против готового файла,
    блоками 10×10 при 270×480, мимо стримера и надписей. Ловит битые распаковщиком кадры и сдвиги (тесты 29.12: рассыпанная машина)."""
    rd = lambda a: np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", *a, "-frames:v", str(q["nf"]), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout, np.uint8).reshape(-1, 480, 270, 3)  # noqa: E731
    with ThreadPoolExecutor(2) as ex:
        a = ex.submit(rd, ["-threads", "2", "-i", str(part), "-vf", "scale=270:480:flags=area"])
        b = ex.submit(rd, ["-filter_complex_threads", "2", *q["ins"], "-filter_complex", ";".join(q["fc"]) + f";[{q['out']}]scale=270:480:flags=area[z]", "-map", "[z]"])
        a, b = a.result(), b.result()
    if len(a) != q["nf"] or len(b) != q["nf"]:
        return [f"кадров {len(a)}/{len(b)} из {q['nf']}"]
    ok = np.ones((q["nf"], 480, 270), bool)
    ok[:, :q["y0"] // 4] = False
    for x0, x1, y0, y1, t0, t1 in q["box"]:
        f0, f1 = max(0, int(t0 * 30) - 2), min(q["nf"], int(t1 * 30) + 3)
        ok[f0:f1, max(0, int(y0) // 4 - 3):int(y1) // 4 + 4, max(0, int(x0) // 4 - 3):int(x1) // 4 + 4] = False
    d = np.abs(a.astype(np.int16) - b).max(3) * ok
    blk = d.reshape(q["nf"], 48, 10, 27, 10).mean((2, 4)).max((1, 2))
    q["worst"] = round(float(blk.max()), 1)
    return [int(k) for k in np.nonzero(blk > thr)[0]]


# ------------------------------------------------------------------------------------------------- подмена данных сборщика 2619
def setup(pid: str) -> None:
    off = offsets()
    src = {**{k: {**m, **FIX_M.get(k, {})} for k, m in NEW.items() if k not in DROP}, **{k: {**V.MOMENTS[k], **({"g0": G0_OLD[k]} if k in G0_OLD else {}), **OLD_FIX.get(k, {})} for k in OLD}}
    for k, h in HOOKS.items():
        assert set(h) <= set(src[k]["hooks"]), (k, set(h) - set(src[k]["hooks"]))
        src[k]["hooks"] = [h.get(x, x) for x in src[k]["hooks"]]
    assert all(max(map(len, x.split("|"))) <= 28 for m in src.values() for x in m["hooks"])
    V.MOMENTS = {k: shift_moment(m, off[k][0] - off[k][1]) for k, m in src.items()}
    V.GAME_DEC, V.STK_TAIL, V.SOFT_CHAT, V.FRAME_CHECK, V.mix_audio = ["-threads", "2"], 0.35, 620, frame_check, mix_audio
    V.PLAN_M = {**PLAN_NEW, **{k: list(V.PLAN_M[k]) for k in OLD}}
    V.CLIPS["Z20"] = dict(f="20_zubarev_zeleniy_fon", look="zub", end=5.84, beep=[(0.0, 0.24)],
                          lines=[(0.0, 2.14, "Б***, она меня когда-нибудь доконает, отвечаю!"), (2.38, 5.74, "У меня и так осталось 12 волос, 11 из них будут седые.")])
    V.COMBOS["K20"] = [("Z20", 0, 0.9, 0.7, 2.6)]
    V.COMBOS["K3L"] = [("M01", 1, 2.0, 0.9, 3.6)]                       # «Хо-хо-хо!» → «Н***!» — после «он в неё сел»
    V.COMBOS["K4"], V.COMBOS["K10"] = [("M03", 0, 0.1, -0.1, 0.7)], [("M06", 0, 0.1, -0.1, 0.7)]
    V.COMBOS["P11"] = [("P11", 3, 0.1, -0.1, 0.7)]
    V.AFTER["Z20"] = ("Z20", 0.0, 0.0)
    V.FIX, V.BG_WAV, V.VOC_WAV = SC / "scenes.mp4", SC / "bg.wav", SC / "voc.wav"
    V.ID, V.COUNTS = pid, PROJ[pid]
    fill0, row0 = V.fill_track, V._row

    def fill(v, track):
        if track and track[0]["clip"] == "Z20":                        # молчащих кусков у клипа нет: выезжает на реплику и уходит
            return [dict(clip=s["clip"], a=s["a"], b=s["b"], c0=s["c0"], rev=False) for s in track]
        out = fill0(v, track)
        if v["split"] or not track or out[-1]["b"] >= v["L"] - 0.04 or len(out) == 0 or "c1" not in out[-1]:
            return out
        z = [p for p in out if p["a"] >= track[-1]["b"] - 1e-6 and "c1" in p]      # тишина после реплики короче хвоста — стример дослушивает до конца (туда-обратно)
        r0, r1, t, rv = min(p["c0"] for p in z), max(p["c1"] for p in z), z[-1]["b"], z[-1]["rev"]
        x = z[-1]["c0"] if rv else z[-1]["c1"]
        while t < v["L"] - 1e-3:
            d = min(x - r0 if rv else r1 - x, v["L"] - t)
            if d > 0.03:
                out.append(dict(clip=z[-1]["clip"], a=t, b=t + d, c0=x - d if rv else x, c1=x if rv else x + d, rev=rv))
                t, x = t + d, x - d if rv else x + d
            rv = not rv
        return out

    def row(i, plat, n, alt, ck):
        v = row0(i, plat, n, alt, ck)
        m = V.MOMENTS[v["mid"]]
        if v["combo"] == "K20":                                        # обе фразы целиком
            v["L"] = round(max(v["L"], m["e"] - v["g0"] + 0.95 + 5.95), 3)
        if v["combo"] in ("K20", "K4"):
            v["side"] = "r"                                            # в исходнике рука обрезана справа — срез прячем за край экрана
        rnd = random.Random(f"{pid}-hook-{i}-{alt}")
        v["hook"] = rnd.choice(m["hooks"])
        if "g0_early" in m and v["hook"].startswith("«только"):        # хук про реплику — начинаем с самой реплики
            g = round(rnd.uniform(*m["g0_early"]), 3)
            v["L"], v["g0"] = round(v["L"] + v["g0"] - g, 3), g
        g_h = next((r for (mk, h), r in G0_HOOK.items() if mk == v["mid"] and v["hook"].startswith(h)), None)
        if g_h:
            g = round(rnd.uniform(*g_h) + off[v["mid"]][0] - off[v["mid"]][1], 3)
            v["L"], v["g0"] = round(v["L"] + v["g0"] - g, 3), g
        o, w = off[v["mid"]][0], (WIN[v["mid"]][2] - WIN[v["mid"]][1]) if v["mid"] in WIN else OLD[v["mid"]][1] - OLD[v["mid"]][0]
        v["L"] = round(min(v["L"], o + w - 0.55 - v["g0"]), 3)         # не заезжать в соседнюю сцену файла
        g1, s1 = V.voice_lines(v, V.streamer_track(v))                 # хвост: кончаем сразу после последней реплики
        te = m.get("peak", m["e"]) - v["g0"]
        L = round(max([b for _, b, _ in g1 + s1] + [0]) + (rnd.uniform(0.5, 0.7) if v["combo"] == "K20" else rnd.uniform(0.9, 1.4)), 3)
        L = max(L, round(te + rnd.uniform(2.6, 3.2), 3), 6.5)
        if L < v["L"]:
            w2 = dict(v, L=L)
            g2, s2 = V.voice_lines(w2, V.streamer_track(w2))
            if [x[2] for x in g1 + s1] == [x[2] for x in g2 + s2] and all(abs(p_[0] - q_[0]) < 0.02 for p_, q_ in zip(s1, s2)):
                v = w2
        return v
    V.fill_track, V._row = fill, row
    seq0 = V.X.seq                                                     # длинные реплики — в две строки, крупно
    V.X.sub_frames = sub_frames
    V.X.seq = lambda kind, key, make, d: seq0(kind + "_2s" if kind in ("gsub", "ssub") else kind, key, make, d)


def plan(pid: str) -> list[dict]:
    """Новые сцены — вдвое чаще прежних (прежние уже ушли в 2619); связки внутри сцены по кругу."""
    new, old = [k for k in NEW if k not in DROP], list(OLD)
    slots = [k for q in range(len(old)) for k in ([new[q], old[q]] if q < len(new) else [old[q]])] + new
    rows, cnt, i = [], collections.Counter(), 0 if pid == "2676" else 100000
    keys = list(V.MOMENTS)
    for pl, n in PROJ[pid].items():
        for k in range(n):
            mid = slots[len(rows) % len(slots)]
            cs = V.PLAN_M[mid]
            q = i                                                      # _row выбирает сцену по номеру — подбираем номер под сцену
            while keys[(q * 5 + q // len(keys)) % len(keys)] != mid:
                q += 1
            ck = cs[cnt[mid] % len(cs)]
            v = V.make_row(q, pl, k, 0, ck, strict=False)
            assert v["mid"] == mid
            cnt[mid] += 1
            rows.append(v)
            i += 17
    return rows


def out_path(pid: str, v: dict) -> Path:
    pl = v["plat"]
    n = PROJ[pid][pl]
    if pl == "ALL":
        return ROOT / "output" / f"{pid}_matreshka_{V.CODE}_{n}" / f"{pid}_matreshka_{v['n'] + 1:04d}.mp4"
    return ROOT / "output" / f"{pid}_matreshka_{V.CODE}_{pl}_{n}" / f"{pid}_matreshka_{pl.lower()}_{v['n'] + 1:04d}.mp4"


def test(pid: str, only: str | None, jobs: int) -> int:
    out = ROOT / "output" / "_work" / pid / "qa"
    out.mkdir(parents=True, exist_ok=True)
    rows = plan(pid)
    want = [(m, c) for m in V.MOMENTS for c in V.PLAN_M[m]] if only == "all" else [tuple(x.split(":")) for x in only.split(",")] if only else [(m, None) for m in NEW if m not in DROP]
    pick = [next(r for r in rows if r["mid"] == m and (c is None or r["combo"] == c)) for m, c in want]

    def one(v):
        dest = out / f"{pid}_test_{v['mid']}_{v['combo']}.mp4"
        t = time.time()
        try:
            info = V.build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-700:]}"
        g0 = v["g0"]
        return f"{dest.name}: {v['L']:.1f} с, собран за {time.time() - t:.0f} с | событие на {V.MOMENTS[v['mid']]['e'] - g0:.1f} | " + \
               " / ".join(f"{a:.1f}-{b:.1f} {t}" for a, b, t in sorted([*info["glines"], *[(a, b, "СТРИМЕР " + t) for a, b, t in info["slines"]]]))
    with ThreadPoolExecutor(jobs) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def batch(pid: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rr = plan(pid)
    cl = Claims(ROOT / "output" / "_work" / pid / "claims")
    prog = Progress(f"build_2676_matr.py --id {pid}")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(pid, v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for alt in (0, 0, 1, 2):
            try:
                V.build(v if not alt else V.make_row(v["i"], v["plat"], v["n"], alt), dest)
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        else:
            print("ОШИБКА", key, err, flush=True)
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog(f"POST-{pid} Матрёшка: сборка", made[0], len(rr))
        if made[0] % 20 == 0:
            print(f"{made[0]} готово, {made[0] / max(1, time.time() - t0) * 60:.1f}/мин", flush=True)
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr[::-1] if reverse else rr))
    print("готово", made[0], f"{(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["prep", "plan", "test", "batch"])
    ap.add_argument("--id", default="2676", choices=list(PROJ))
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.mode == "prep":
        prep()
        sys.exit(0)
    setup(a.id)
    if a.mode == "plan":
        rows = plan(a.id)
        print(len(rows), collections.Counter(r["mid"] for r in rows).most_common(), collections.Counter(r["combo"] for r in rows).most_common(), sep="\n")
        sys.exit(0)
    V.make_proxies()
    sys.exit(test(a.id, a.only, a.jobs) if a.mode == "test" else batch(a.id, a.jobs, a.reverse))
