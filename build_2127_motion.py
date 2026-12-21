#!/usr/bin/env python3
"""2127 · Harbor Gateway / Jones Chemicals — моушн-дизайн ролики под озвучку (ТЗ 09.12, 100 шт).

Стиль — как пример клиента (downloads/2127/ref/final5.mp4, «сделан на Claude, моушн-дизайн»): тёмно-бордовый фон,
надпись-кикер + заголовок с засечками (Newsreader), по центру карточка (схема 400 ft, молекула, цитата L.A. Sentinel,
счётчик, список, событие, оценки AARP, хронология, адрес), внизу нарисованный ведущий (рот — по громкости озвучки,
моргание, жесты) и субтитры по словам. Текст — в безопасной рамке 9:16 (x 140–940, y 200–1540).

Отрисовка: motion2127/template.html → Chrome (Playwright) покадрово 30 к/с → NVENC. Озвучка — файлы юзера
(ElevenLabs) в downloads/2127/vo/<id>*.mp3|wav; слова — whisper-large-v3-turbo (кэш words.json).
Тексты озвучки — ТЗ дословно (6 штук: A1–A3 «town hall 10 дек», B1–B3 «колонка Joe Lyou»).

  python build_2127_motion.py --preview            → кадры всех карточек (без озвучки)
  python build_2127_motion.py --test               → 6 тестов (по одному на текст)
  python build_2127_motion.py --batch --jobs 10    → output/2127_harbor_gateway_100
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402

TPL = ROOT / "motion2127" / "template.html"
IMG_WAIT = "Promise.all([...document.images].map(i => i.complete && i.naturalWidth ? 1 : i.decode().catch(() => 0)))"
VO = Path(os.environ.get("VO_2127", ROOT / "downloads" / "2127" / "vo"))   # --draft → vo_draft (Kokoro, только тесты)
WORK = ROOT / "output" / "_work" / "2127"
W, H, FPS = 1080, 1920, 30
AERIAL = "aerial.jpg"

SCRIPTS = {
    "A1": "What’s 400 feet from a kids’ club in Harbor Gateway? A facility that handles chlorine. If there were a chemical "
          "release, how would families nearby find out? That’s one question residents can bring to the Del Amo Action "
          "Committee’s town hall on December 10 at The Enclave in Gardena.",
    "A2": "Forty-eight fire code violations. That’s what local reporting says inspectors found at Jones Chemicals earlier "
          "this year. The question now is what’s been fixed. On December 10, Harbor Gateway residents can ask about the "
          "inspection at a town hall hosted by the Del Amo Action Committee at The Enclave in Gardena.",
    "A3": "If there were a chemical release down the street, would you get a text? Hear a siren? Or find out from your "
          "neighbor? In Harbor Gateway, residents can ask how emergency alerts would work at the Del Amo Action "
          "Committee’s December 10 town hall at The Enclave in Gardena.",
    "B1": "The address says Torrance. The map says Los Angeles. Both are right. Jones Chemicals has a Torrance mailing "
          "address, but the facility sits in Harbor Gateway, inside LA city limits. So if there were a chemical release, "
          "who would send the alert to people living nearby? Read Joe Lyou’s column in the L.A. Sentinel.",
    "B2": "One ZIP code, two very different scores. In AARP’s Livability Index, 90501 scored 51 out of 100 overall and 26 "
          "for environment. One local safety question involves Jones Chemicals, a facility that handles chlorine about "
          "400 feet from a Boys & Girls Club. Read Joe Lyou’s column in the L.A. Sentinel.",
    "B3": "What changed after inspectors flagged an alarm system at Jones Chemicals? In August 2025, inspectors found that "
          "an on-site alarm system had been bypassed. A September follow-up documented changes to its piping. For "
          "neighbors, there’s a separate question. How would they be notified if there were a chemical release? Read Joe "
          "Lyou’s column in the L.A. Sentinel.",
}

# ---------------- карточки ----------------
SENT = "LA SENTINEL · NOV. 25, 2026"
# свой дизайн карточек (юзер 09.12: «не копируй — воссоздай сам, можно новые дизайны, карту перерисуй»)
C_MAP = dict(type="map", a="Boys & Girls Club", a2="1435 W. Del Amo Blvd", b="Jones Chemicals", b2="1401 W. Del Amo Blvd",
             num=400, unit="ft", alt="≈120 meters", note="Distance estimate · LA Sentinel")
C_PHOTO = dict(type="facility", title="Jones Chemicals", sub="1401 W. Del Amo Blvd", tag="HARBOR GATEWAY")
# настоящие фото: статьи из ТЗ (Random Lengths News — клиент разрешил) + свободные (Wikimedia); motion2127/photos/
P_CLUB = dict(type="photo", img="photos/club.jpg", title="Cheryl Green Boys & Girls Club", sub="Harbor Gateway · photo from 2014",
              tag="DEL AMO BLVD", credit="Photo: Random Lengths News")
P_SIGN = dict(type="photo", img="photos/hg_sign.jpg", title="Harbor Gateway", sub="Inside Los Angeles city limits",
              tag="LOS ANGELES", credit="Photo: Jengod / Wikimedia Commons, CC BY-SA 4.0", origin="50% 45%")
P_CL2 = dict(type="photo", img="photos/cl2_tankcar.jpg", title="Chlorine", sub="Rail tank car · file photo, not at the site",
             tag="UN 1017", credit="Photo: NIOSH / CDC, public domain", origin="35% 60%")
P_90501 = dict(type="photo", img="photos/z90501.jpg", title="Welcome to 90501", sub="Random Lengths News · Nov. 3, 2026",
               tag="ZIP 90501", credit="Illustration: Random Lengths News", z0=1.06)
P_MAP = dict(type="photo", img="photos/daac_map.jpg", title="Boys & Girls Club · Jones Chemical", sub="Site map · Del Amo Blvd & Denker Ave",
             tag="≈400 FT", credit="Map: Del Amo Action Committee · imagery: Esri", origin="50% 60%",
             badge=dict(w=238, h=298, k="SITE MAP", big="≈400 ft", s="Kids’ club to the chlorine facility"))
C_CL2 = dict(type="element", label="Handled on site", src="Element 17 · chlorine",
             facts=[["Formula", "Cl₂"], ["Form", "Gas at room temperature"], ["Handled at", "Jones Chemicals"]])
C_QUOTE = dict(type="quote", paper="L.A. Sentinel", date="NOV. 25, 2026 · OPINION",
               title="Avoiding Our Next Air Quality Disaster", by="By Joe Lyou", cta="Read the column in the L.A. Sentinel")
C_EVENT = dict(type="calendar", label="Town hall · Harbor Gateway", month="December 2026", dow0=2, day=10, wd="THU",
               mon="DEC", place="The Enclave", city="Gardena, CA", host="Del Amo Action Committee",
               note="Open to residents · bring your questions")
C_ALERT = dict(type="alerts", label="If there were a chemical release", items=[
    dict(ic="phone", t="A text?"), dict(ic="siren", t="A siren?"), dict(ic="neighbor", t="A neighbor?")])
C_48 = dict(type="dots", label="Fire code violations", n=48, what="violations<br>found",
            src="Inspectors at Jones Chemicals · local reporting")
C_FIXED = dict(type="checklist", label="Inspection · Jones Chemicals", src="Local reporting", items=[
    dict(t="Violations found", s="Earlier this year", done=True, big="48"), dict(t="Fixed since then"),
    dict(t="Still open")])
C_TOR = dict(type="envelope", label="Jones Chemicals", k="MAILING ADDRESS", l1="Jones Chemicals",
             l2="1401 W. Del Amo Blvd", l3="Torrance, CA 90501")
C_LA = dict(type="limits", label="Jones Chemicals", items=[
    dict(k="Mailing address", v="Torrance", s="CA 90501"),
    dict(k="Facility location", v="Los Angeles", s="Harbor Gateway · inside LA city limits")])
C_WHO = dict(type="phone", label="If there were a chemical release", q="Who would alert people living nearby?")
C_AARP = dict(type="gauges", label="AARP Livability Index", zip="90501",
              bars=[dict(n="Overall", v=51), dict(n="Environment", v=26)], src="Source · AARP Livability Index")
C_TIME = dict(type="timeline", label="Inspections · Jones Chemicals", items=[
    dict(d="AUG. 2025", t="On-site alarm system found bypassed", ic="bell"),
    dict(d="SEPT. 2025", t="Follow-up documents changes to piping", ic="pipe")], src="Inspection records · local reporting")
C_NOTIFY = dict(type="phone", label="For neighbors", q="How would they be notified?")

# сцены: (фраза начала, кикер-заголовок, карточка, [фразы-реплики для пунктов], подпись-источник)
SCENES = {
    "A1": [("what’s 400 feet", "What’s 400 feet from a kids’ club?", [C_MAP, P_MAP, P_CLUB], [], ""),
           ("a facility that", "A facility that handles chlorine.", [P_CL2, C_CL2, C_PHOTO], [], ""),
           ("if there were", "How would families find out?", C_ALERT, ["release", "how would", "find out"], ""),
           ("that’s one question", "Bring your question.", C_EVENT, [], "")],
    "A2": [("forty-eight", "48 violations.", C_48, [], ""),
           ("that’s what local", "Found at Jones Chemicals.", [C_PHOTO, P_MAP], [], ""),
           ("the question now", "What’s been fixed?", C_FIXED, ["what’s been", "fixed"], ""),
           ("on december 10", "Ask at the town hall.", C_EVENT, [], "")],
    "A3": [("if there were", "Would you get a text?", C_ALERT, ["text", "siren", "neighbor"], ""),
           ("in harbor gateway", "How would alerts work?", [C_MAP, C_PHOTO, P_SIGN, P_MAP], [], ""),
           ("committee’s december", "Ask on December 10.", C_EVENT, [], "")],
    "B1": [("the address says", "The address says Torrance.", C_TOR, [], ""),
           ("the map says", "The map says Los Angeles.", C_LA, ["map", "los angeles"], ""),
           ("jones chemicals has", "Both are right.", [C_LA, P_SIGN], [], ""),
           ("so if there", "Who sends the alert?", C_WHO, [], ""),
           ("read joe", "Read the column.", C_QUOTE, [], "")],
    "B2": [("one zip code", "One ZIP code. Two scores.", [P_90501, P_SIGN], [], ""),
           ("in aarp’s", "One ZIP code. Two scores.", C_AARP, ["51", "26"], ""),
           ("one local safety", "One local safety question.", [C_PHOTO, C_CL2, P_CL2], [], ""),
           ("400 feet from", "400 feet from a kids’ club.", [P_CLUB, P_MAP, C_MAP], [], ""),
           ("read joe", "Read the column.", C_QUOTE, [], "")],
    "B3": [("what changed after", "What changed?", [C_PHOTO, P_MAP], [], ""),
           ("in august 2025", "The inspection timeline.", C_TIME, ["august", "september"], ""),
           ("for neighbors", "A separate question.", C_NOTIFY, [], ""),
           ("read joe", "Read the column.", C_QUOTE, [], "")],
}
KICK_BY_TYPE = {"element": "Handled at the plant", "quote": "L.A. Sentinel · Opinion", "calendar": "Town hall · Dec. 10",
                "gauges": "AARP Livability Index", "timeline": "Inspection record"}
KICKERS = ["Harbor Gateway · LA", "Harbor Gateway South · LA", "Harbor Gateway · Los Angeles"]
THEMES = [  # бордо (как пример), ночной синий, тёмно-зелёный
    {},
    {"--bg1": "#1d2433", "--bg2": "#121620", "--glow": "rgba(70,100,160,.20)", "--kick": "#a9bfe0", "--card2": "#1f2635",
     "--acc": "#3e5f9a", "--acc2": "#b9c8e2"},
    {"--bg1": "#1f2a24", "--bg2": "#131a16", "--glow": "rgba(80,140,100,.18)", "--kick": "#b6d3bf", "--card2": "#1f2a24",
     "--acc": "#3f7a57", "--acc2": "#bcd6c4"},
]
AVATARS = [  # 4 ведущих — белые американцы (юзер 09.12: «убери арабов, белых американцев как тот, что в очках»)
    dict(hair="side", glasses=True, colors={"--skin": "#ecc0a0", "--skin2": "#d49f7c", "--hair": "#6a4a30",
                                            "--jk": "#8a5a3c", "--jk2": "#6b432b", "--shirt": "#f1ebe0"}),
    dict(hair="quiff", colors={"--skin": "#f2c8a8", "--skin2": "#dba886", "--hair": "#b98d55",
                               "--jk": "#2f4f7a", "--jk2": "#233b5c", "--shirt": "#e3ecf6"}),
    dict(hair="crop", colors={"--skin": "#f0c3a2", "--skin2": "#d9a07f", "--hair": "#a0522d",
                              "--jk": "#4b525c", "--jk2": "#383e46", "--shirt": "#efe9df"}),
    dict(hair="quiff", glasses=True, colors={"--skin": "#eab99a", "--skin2": "#cf9a78", "--hair": "#8b8682",
                                             "--jk": "#a08055", "--jk2": "#7f6542", "--shirt": "#f4f0e6"}),
    # женщины (юзер 09.12: «можешь миксовать с женщинами») — женский голос <id>_F
    dict(hair="long", fem=True, lashes=True, earrings=True, lip="#b4545c",
         colors={"--skin": "#f3cdb0", "--skin2": "#dcab8c", "--hair": "#d9b26a", "--jk": "#3f6b68", "--jk2": "#2f524f",
                 "--shirt": "#f6efe4"}),
    dict(hair="bob", fem=True, lashes=True, earrings=True, lip="#a8474f",
         colors={"--skin": "#eec3a3", "--skin2": "#d6a280", "--hair": "#5a3826", "--jk": "#7a3b46", "--jk2": "#5e2c35",
                 "--shirt": "#f3ece2"}),
]


# ---------------- озвучка: слова и громкость ----------------
def vo_file(sid: str) -> Path | None:
    for p in sorted(VO.glob(f"{sid}*")):
        if p.suffix.lower() in (".mp3", ".wav", ".m4a") and not p.name.endswith(".words.json"):
            return p
    return None


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9’'&-]", "", w.lower().replace("'", "’"))


@functools.lru_cache(maxsize=None)
def words(sid: str) -> list:
    src = vo_file(sid)
    cache = src.with_name(src.name + ".words.json")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    r = _asr()(_pcm16k(sid), return_timestamps="word", generate_kwargs={"language": "en"})
    out = [[round(c["timestamp"][0], 3), round(c["timestamp"][1] or c["timestamp"][0] + 0.3, 3), c["text"].strip()]
           for c in r["chunks"]]
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


@functools.lru_cache(maxsize=1)
def _asr():
    """whisper-large-v3-turbo из локального кэша, один раз на все тексты (без офлайна висит на проверке сети HF)."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from transformers import pipeline
    return pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", torch_dtype=torch.float16,
                    device="cuda")


def _pcm16k(sid: str) -> dict:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(vo_file(sid)), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return {"raw": np.frombuffer(raw, np.float32).copy(), "sampling_rate": 16000}


@functools.lru_cache(maxsize=None)
def audio(sid: str) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(vo_file(sid)), "-ac", "2", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def vo_dur(sid: str) -> float:
    return len(audio(sid)) / 48000


def mouth(sid: str, lead: float) -> list[float]:
    """Открытие рта по кадрам: RMS озвучки 30 к/с → 0..1 (сглажено), со сдвигом начала ролика."""
    a = audio(sid).mean(1)
    hop = 48000 // FPS
    n = len(a) // hop
    rms = np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-9)
    db = 20 * np.log10(rms)
    ref = np.percentile(db, 95)
    o = np.clip((db - (ref - 28)) / 24, 0, 1)
    o = np.convolve(o, [0.25, 0.5, 0.25], "same")
    pad = int(round(lead * FPS))
    return [0.0] * pad + [round(float(x), 3) for x in o] + [0.0] * (FPS * 2)


@functools.lru_cache(maxsize=None)
def aligned(sid: str) -> list:
    """Слова сценария ДОСЛОВНО (как в ТЗ) с таймингами whisper: совпавшие — по whisper, остальные — между соседними
    совпавшими пропорционально длине (whisper пишет «48» вместо «Forty-eight», «10th» и т. п.)."""
    import difflib
    ws = words(sid)
    sw = SCRIPTS[sid[:2]].split()
    a, b = [norm(x) for x in sw], [norm(w[2]) for w in ws]
    t = [None] * len(sw)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            t[blk.a + k] = (ws[blk.b + k][0], ws[blk.b + k][1])
    end = ws[-1][1] if ws else vo_dur(sid)
    i = 0
    while i < len(sw):
        if t[i] is not None:
            i += 1
            continue
        j = i
        while j < len(sw) and t[j] is None:
            j += 1
        t0 = t[i - 1][1] if i else (ws[0][0] if ws else 0.0)
        t1 = t[j][0] if j < len(sw) else end
        L = [len(x) + 1 for x in sw[i:j]]
        c = t0
        for k, l in zip(range(i, j), L):
            d = (t1 - t0) * l / sum(L)
            t[k] = (round(c, 3), round(c + d, 3))
            c += d
        i = j
    return [[t[k][0], t[k][1], sw[k]] for k in range(len(sw))]


def find(ws: list, phrase: str, start: int = 0) -> int:
    toks = [norm(x) for x in phrase.split()]
    seq = [norm(w[2]) for w in ws]
    for i in range(start, len(seq) - len(toks) + 1):
        if all(seq[i + k].startswith(toks[k]) or toks[k].startswith(seq[i + k]) and seq[i + k] for k in range(len(toks))):
            return i
    raise KeyError(f"нет фразы «{phrase}» в словах озвучки")


def captions(ws: list, lead: float, maxc: int = 24) -> list:
    out, cur = [], []
    for w in ws:
        cur.append(w)
        txt = " ".join(x[2] for x in cur)
        if w[2].endswith((".", "?", "!", ",")) or len(txt) > maxc - 6:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    caps = []
    for k, g in enumerate(out):
        a = g[0][0] + lead
        b = (out[k + 1][0][0] + lead) if k + 1 < len(out) else g[-1][1] + lead + 0.4
        caps.append([round(a - 0.05, 3), round(b - 0.02, 3), wrap2(" ".join(x[2] for x in g))])
    return caps


def wrap2(s: str, maxl: int = 19) -> str:
    ws_, lines, cur = s.split(), [], ""
    for w in ws_:
        if cur and len(cur) + 1 + len(w) > maxl:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    if len(lines) > 2:                                      # баланс: не больше 2 строк
        half = len(ws_) // 2
        lines = [" ".join(ws_[:half + 1]), " ".join(ws_[half + 1:])]
    return "<br>".join(lines)


# ---------------- план ролика ----------------
def pick(sid: str, var: int) -> tuple[str, int]:
    """Голос и ведущий: женщина — женский голос (<id>_F), мужчины — мужской (<id>_M). Нет файла нужного голоса —
    ведущий другого пола. Один файл на текст (или черновик) — он для всех."""
    av = combo(sid, var)[0]
    m, f = vo_file(f"{sid}_M"), vo_file(f"{sid}_F")
    if not (m or f):
        return sid, av
    fem = bool(AVATARS[av].get("fem"))
    if fem and not f:
        av = (av + 1) % len(AVATARS)
    elif not fem and not m:
        av = next(k for k, a in enumerate(AVATARS) if a.get("fem"))
    return (f"{sid}_F" if AVATARS[av].get("fem") else f"{sid}_M"), av


def build_cfg(sid: str, var: int, rng: random.Random) -> dict:
    vkey, avi = pick(sid, var)
    cb = combo(sid, var)
    ws = aligned(vkey)
    lead = 0.35
    scenes, pos = [], 0
    for phrase, head, cardv, cue_ph, src in SCENES[sid]:
        i = find(ws, phrase, pos)
        pos = i
        c = cardv[var % len(cardv)] if isinstance(cardv, list) else cardv
        cues = []
        for cp in cue_ph:
            try:
                cues.append(ws[find(ws, cp, i)][0] + lead)
            except KeyError:
                cues.append(None)
        if not scenes and cues:                              # первый кадр ролика не пустой: 1-й пункт — сразу
            cues[0] = None
        scenes.append(dict(t0=0.0 if not scenes else ws[i][0] + lead - 0.15, head=head, card=dict(c), cues=cues, src=src,
                           kick=KICK_BY_TYPE.get(c["type"], "") if cb[4] else ""))
    dur = vo_dur(vkey) + lead + 0.9
    caps = captions(ws, lead)
    # жесты: смена позы на каждой фразе (≥ 1,1 с), на смене карточки — указывает на неё; руки ходят в такт словам
    scene_t = [s["t0"] for s in scenes[1:]]
    gest = ["explain", "open", "present", "count", "chest", "shrug", "wave", "clasp"]
    rng.shuffle(gest)
    poses, gi = [dict(t=0.0, p="point")], 0
    for a, _b, _x in caps:
        if a - poses[-1]["t"] < 1.1:
            continue
        p = "point" if any(abs(a - st) < 0.6 for st in scene_t) else gest[gi % len(gest)]
        if p != "point":
            gi += 1
        if p == poses[-1]["p"]:
            p = gest[gi % len(gest)]
            gi += 1
        poses.append(dict(t=a, p=p))
    nfb = int(round(dur * FPS)) + 2
    beat = np.zeros(nfb)
    for w_ in ws:
        n_ = len(norm(w_[2]))
        amp = 1.0 if n_ >= 5 else 0.35 if n_ >= 3 else 0.0
        t0w = w_[0] + lead
        f0 = int(t0w * FPS)
        for f in range(max(0, f0), min(nfb, f0 + 20)):
            x = f / FPS - t0w
            beat[f] = max(beat[f], amp * (x / 0.12 if x < 0.12 else max(0.0, 1 - (x - 0.12) / 0.5)))
    beat = [round(float(v) * 5) / 5 for v in beat]
    blinks, t = [], rng.uniform(0.8, 2.0)
    while t < dur:
        blinks.append(int(t * FPS))
        t += rng.uniform(2.2, 4.8)
    av = AVATARS[avi]
    return dict(fps=FPS, dur=round(dur, 3), lead=lead, kicker=KICKERS[cb[2]], theme=THEMES[cb[1]],
                avatar=av, scenes=scenes, caps=caps, mouth=mouth(vkey, lead), blinks=blinks, poses=poses, beat=beat, vkey=vkey,
                capPos=cb[3])


# ---------------- отрисовка ----------------
def render(cfg: dict, sid: str, dest: Path, music: str | None = None) -> None:
    from playwright.sync_api import sync_playwright
    from core.farm_node import local_dir
    nf = int(round(cfg["dur"] * FPS))
    tdir = local_dir(WORK / "tmp")                           # ноутбук пишет у себя на диске, в общую папку — готовое
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{os.getpid()}.part.mp4"
    lead = cfg["lead"]
    af = (f"[1:a]adelay={int(lead * 1000)}|{int(lead * 1000)},apad,atrim=0:{cfg['dur']:.3f},volume={vo_gain(cfg['vkey']):.2f}dB[vo]")
    ins = ["-i", str(vo_file(cfg["vkey"]))]
    if music:
        ins += ["-stream_loop", "-1", "-i", music]
        af += (f";[2:a]atrim=0:{cfg['dur']:.3f},asetpts=PTS-STARTPTS,volume=-26dB,afade=t=out:st={cfg['dur'] - 1.0:.3f}:d=1.0[mu];"
               f"[vo][mu]amix=inputs=2:normalize=0,alimiter=limit=0.89:level=0,aresample=44100[aud]")
    else:
        af += ";[vo]alimiter=limit=0.89:level=0,aresample=44100[aud]"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-framerate", str(FPS),
           "-i", "-", *ins, "-filter_complex", "[0:v]format=yuv420p[v];" + af, "-map", "[v]", "-map", "[aud]", "-t", f"{nf / FPS:.4f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fr in frames(cfg, nf):
            ff.stdin.write(fr)
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg {dest.name}")
    put(tmp, dest)


def put(src: Path, dest: Path) -> None:
    """Готовый файл → в папку выдачи; по сети SMB держит файл после закрытия — повторяем."""
    import shutil
    for att in range(20):
        try:
            if src.drive.lower() == dest.drive.lower() and not str(dest).startswith("\\\\"):
                os.replace(src, dest)
            else:
                up = dest.with_name(dest.name + f".{os.getpid()}.up")
                shutil.copyfile(src, up)
                os.replace(up, dest)
                src.unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(1 + att * 0.5)
    raise RuntimeError(f"не удалось положить {dest.name}")


def dirty(cfg: dict, nf: int) -> np.ndarray:
    """Кадры, где меняется фон/заголовок/карточка: смена сцены, анимация карточки своего типа, пункты по репликам.
    Остальные кадры — тот же слой (Chrome его не рисует). Ведущий и субтитры — отдельные спрайты."""
    d = np.zeros(nf, bool)
    d[:2] = True

    def mark(a: float, b: float) -> None:
        d[max(0, int(a * FPS) - 1):min(nf, int(np.ceil(b * FPS)) + 2)] = True

    anim = {"photo": (0.0, 1.35), "map": (0.1, 1.45), "dots": (0.15, 1.3), "element": (0.15, 1.15), "facility": (0.05, 1.05),
            "calendar": (0.0, 1.05), "phone": (0.0, 0.9), "envelope": (0.0, 1.05), "checklist": (0.15, 0.55)}
    for sc in cfg["scenes"]:
        t0, c, cues = sc["t0"], sc["card"], sc.get("cues") or []
        mark(t0, t0 + 0.5)
        if c["type"] in anim:
            mark(t0 + anim[c["type"]][0], t0 + anim[c["type"]][1])
        if c["type"] == "quote" and c.get("cta"):
            mark(t0 + 0.8, t0 + 1.25)
        n = max(len(c.get("items", [])), len(c.get("bars", [])), len(cues))
        for k in range(n):
            ct = cues[k] if k < len(cues) and cues[k] is not None else t0 + 0.35 + k * 0.6
            mark(ct, ct + (0.95 if c["type"] in ("score", "gauges") else 0.4))
    return d


def _browser(p):
    """Своя сборка Chromium (если есть, на ноутбуке быстрее) → Chrome → Edge."""
    for ch in (None, "chrome", "msedge"):
        try:
            return p.chromium.launch(channel=ch, args=["--force-color-profile=srgb", "--disable-gpu-vsync"])
        except Exception:  # noqa: BLE001
            continue
    raise RuntimeError("нет браузера для отрисовки")


def _dec(buf: bytes, alpha: bool = False) -> np.ndarray:
    try:
        import cv2
        return cv2.imdecode(np.frombuffer(buf, np.uint8), cv2.IMREAD_UNCHANGED if alpha else cv2.IMREAD_COLOR)
    except ImportError:
        import io
        from PIL import Image
        im = np.asarray(Image.open(io.BytesIO(buf)).convert("RGBA" if alpha else "RGB"))
        return im[..., [2, 1, 0, 3]] if alpha else im[..., ::-1]


def _ease(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else 1 - (1 - x) ** 3


def _pm(rgba: np.ndarray) -> tuple[int, int, np.ndarray]:
    """BGRA (прямая альфа) → обрезка по непрозрачному + умножение цвета на альфу: (x, y, BGRA premultiplied)."""
    al = rgba[..., 3]
    ys, xs = np.nonzero(al)
    if not len(ys):
        return 0, 0, np.zeros((1, 1, 4), np.uint8)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    c = rgba[y0:y1, x0:x1].astype(np.uint16)
    c[..., :3] = (c[..., :3] * c[..., 3:4] + 127) // 255
    return int(x0), int(y0), c.astype(np.uint8)


def _over(dst: np.ndarray, x: int, y: int, src: np.ndarray) -> None:
    """src (premultiplied BGRA) поверх dst (BGR или BGRA premultiplied) в точке (x, y), с обрезкой по краям."""
    h, w = src.shape[:2]
    X0, Y0, X1, Y1 = max(x, 0), max(y, 0), min(x + w, dst.shape[1]), min(y + h, dst.shape[0])
    if X0 >= X1 or Y0 >= Y1:
        return
    s = src[Y0 - y:Y1 - y, X0 - x:X1 - x].astype(np.uint16)
    r = dst[Y0:Y1, X0:X1]
    inv = 255 - s[..., 3:4]
    r[..., :3] = (s[..., :3] + (r[..., :3].astype(np.uint16) * inv + 127) // 255).astype(np.uint8)
    if dst.shape[2] == 4:
        r[..., 3] = (s[..., 3] + (r[..., 3].astype(np.uint16) * inv[..., 0] + 127) // 255).astype(np.uint8)


HEAD_DY = 10  # голова ниже на 10 px — шея короче (юзер 09.12: «криповый»)


def _warp(spr: tuple, tilt: float, bob: float) -> tuple[int, int, np.ndarray]:
    """Голова/задние волосы: поворот на tilt° вокруг (200, 440) и сдвиг bob — как transform в SVG."""
    import cv2
    x, y, im = spr
    p = 14
    pad = cv2.copyMakeBorder(im, p, p, p, p, cv2.BORDER_CONSTANT, value=0)
    M = cv2.getRotationMatrix2D((200 - x + p, 440 - y + p), -tilt, 1.0)
    M[1, 2] += bob
    out = cv2.warpAffine(pad, M, (pad.shape[1], pad.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                         borderValue=0)
    return x - p, y - p, out


def frames(cfg: dict, nf: int):
    """Кадры bgr24 слоями (шаблон быстрой партии: повторяющееся рисуется один раз):
    фон+карточка — JPEG Chrome только в кадрах анимаций; ведущий — из спрайтов (тело, шея, задние волосы, голова
    × 8 положений рта × веки, руки по позам и шагам перехода); субтитры — спрайт на фразу."""
    import base64
    from playwright.sync_api import sync_playwright
    dm = dirty(cfg, nf)
    fps = float(FPS)
    mouth_a = cfg["mouth"]
    blinks = cfg["blinks"]
    P = cfg["poses"]

    beat = cfg.get("beat") or []

    def pose_key(t: float, f: int) -> tuple:
        i = 0
        while i + 1 < len(P) and P[i + 1]["t"] <= t:
            i += 1
        k = round(_ease((t - P[i]["t"]) / 0.35) * 10) / 10
        cur, prev = P[i]["p"], (P[i - 1]["p"] if i > 0 else "rest")
        if k >= 1:
            return (cur, cur, 1.0, beat[f] if f < len(beat) else 0.0)
        return (prev, cur, k, 0.0)

    plan = []
    for f in range(nf):
        t = f / fps
        amp = mouth_a[min(f, len(mouth_a) - 1)] if mouth_a else 0.0
        q = round(amp * 7) / 7
        bl = any(b <= f < b + 5 for b in blinks)
        akey = pose_key(t, f)
        cap = next((c for c in cfg["caps"] if c[0] <= t < c[1]), None)
        plan.append(dict(t=t, q=q, bl=bl, akey=akey, cap=cap[2] if cap else "",
                         bob=np.sin(t * 2.1) * 4 + amp * 3, tilt=np.sin(t * 0.9) * 2.2, dy=np.sin(t * 1.05) * 3))
    with sync_playwright() as p:
        b = _browser(p)
        ps, pa = (b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1) for _ in range(2))
        for pg in (ps, pa):
            pg.goto(TPL.as_uri())
            pg.evaluate("cfg => setup(cfg)", cfg)
            pg.evaluate(IMG_WAIT)
        ax, ay, aw, ah = ps.evaluate("stageMode()")
        pa.evaluate("spriteMode()")
        cs, ca = ps.context.new_cdp_session(ps), pa.context.new_cdp_session(pa)
        ca.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})

        def shot(js: str, clip: list | None = None) -> np.ndarray:
            ca.send("Runtime.evaluate", {"expression": js})
            x, y, w, h = clip or (ax, ay, aw, ah)
            return _dec(base64.b64decode(ca.send("Page.captureScreenshot", {
                "format": "png", "clip": {"x": x, "y": y, "width": max(w, 1), "height": max(h, 1), "scale": 1},
                "optimizeForSpeed": True})["data"]), alpha=True)

        body = _pm(shot("showPart('body')"))
        neck = _pm(shot("showPart('neck')"))
        hairb = _pm(shot("showPart('hairBack')"))
        heads = {}
        for q, bl in sorted({(r["q"], r["bl"]) for r in plan}):
            heads[(q, bl)] = _pm(shot(f"showPart('head');headAt({q:.4f},{str(bl).lower()})"))
        arms = {}
        for r in plan:
            if r["akey"] not in arms:
                pv, cu, kk, bb = r["akey"]
                arms[r["akey"]] = _pm(shot(f"showPart('arms');armsState('{pv}','{cu}',{kk:.3f},{bb:.3f})"))
        caps = {}
        for txt in sorted({r["cap"] for r in plan if r["cap"]}):
            box = pa.evaluate("h => capOnly(h)", txt)
            x, y, w, h = box
            im = shot("0", [x, y, w, h])
            cx, cy, cim = _pm(im)
            caps[txt] = (x + cx, y + cy, cim)
        stage = None
        for f, r in enumerate(plan):
            if dm[f] or stage is None:
                cs.send("Runtime.evaluate", {"expression": f"frame({r['t']:.5f})"})
                stage = _dec(base64.b64decode(cs.send("Page.captureScreenshot", {
                    "format": "jpeg", "quality": 92, "optimizeForSpeed": True})["data"]))
            out = stage.copy()
            av = np.zeros((ah, aw, 4), np.uint8)
            _over(av, *body[:2], body[2])
            if hairb[2].shape[0] > 1:
                _over(av, *_warp(hairb, r["tilt"], r["bob"] + HEAD_DY))
            _over(av, *neck[:2], neck[2])
            _over(av, *_warp(heads[(r["q"], r["bl"])], r["tilt"], r["bob"] + HEAD_DY))
            sa = arms[r["akey"]]
            _over(av, *sa[:2], sa[2])
            _over(out, ax, ay + int(round(r["dy"])), av)
            if r["cap"]:
                _over(out, *caps[r["cap"]])
            yield out.tobytes()
        b.close()


@functools.lru_cache(maxsize=None)
def vo_gain(sid: str) -> float:
    from build_img1053_splice import lufs
    return float(np.clip(-14.5 - lufs(audio(sid)), -12, 20))


def preview() -> int:
    """Все карточки без озвучки — кадр в середине каждой сцены."""
    from playwright.sync_api import sync_playwright
    out = WORK / "preview"
    out.mkdir(parents=True, exist_ok=True)
    cards = [P_MAP, P_SIGN, P_CL2, P_90501, C_MAP, C_PHOTO, C_CL2, C_QUOTE, C_EVENT, C_ALERT, C_48, C_FIXED, C_TOR, C_LA, C_WHO, C_AARP, C_TIME, C_NOTIFY]
    heads = ["400 feet from a kids’ club.", "Both are right.", "A facility that handles chlorine.", "One ZIP code. Two scores.",
             "What’s 400 feet from a kids’ club?", "Found at Jones Chemicals.", "A facility that handles chlorine.",
             "Read the column.", "Ask at the town hall.", "Would you get a text?", "48 violations.", "What’s been fixed?",
             "The address says Torrance.", "The map says Los Angeles.", "Who sends the alert?", "One ZIP code. Two scores.",
             "The inspection timeline.", "A separate question."]
    scenes = [dict(t0=i * 3.0, head=h, card=dict(c), cues=[], src="") for i, (h, c) in enumerate(zip(heads, cards))]
    cfg = dict(fps=FPS, dur=len(scenes) * 3.0, lead=0, kicker=KICKERS[0], theme={}, avatar=AVATARS[0], scenes=scenes,
               caps=[[i * 3.0, i * 3.0 + 3, wrap2("a facility that handles")] for i in range(len(cards))],
               mouth=[0.5 + 0.5 * np.sin(i / 2) for i in range(len(scenes) * 90)], blinks=[40], poses=[
                   dict(t=i * 3.0, p=["point", "explain", "present", "count", "chest", "shrug", "open"][i % 7]) for i in range(len(cards))], capPos="right")
    t0 = time.time()
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto(TPL.as_uri())
        pg.evaluate("cfg => setup(cfg)", cfg)
        pg.evaluate(IMG_WAIT)
        for i in range(len(cards)):
            pg.evaluate(f"frame({i * 3.0 + 2.4})")
            pg.screenshot(path=str(out / f"card_{i:02d}.jpg"), type="jpeg", quality=88)
        tt = time.time()
        for f in range(60):
            pg.evaluate(f"frame({f / 30:.4f})")
            pg.screenshot(type="jpeg", quality=90)
        print(f"скорость: {(time.time() - tt) / 60 * 1000:.0f} мс/кадр")
        b.close()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / "card_%02d.jpg"), "-vf", "scale=360:640,tile=9x2",
                    "-frames:v", "1", str(out / "sheet.jpg")], check=True)
    print(f"превью за {time.time() - t0:.1f} с → {out / 'sheet.jpg'}")
    return 0

OLD = {"A1": 17, "A2": 17, "A3": 17, "B1": 17, "B2": 16, "B3": 16}        # первая сдача 09.12 = 100 (NAS 2127_harbor_gateway_100)
NEW = {"A1": 33, "A2": 33, "A3": 33, "B1": 33, "B2": 34, "B3": 34}        # добор 09.12 до 300 (юзер «срочно … 300 штук») = 200
COUNTS = OLD
FOLDER = "2127_harbor_gateway_200"                                         # ролики 101–300


@functools.lru_cache(maxsize=None)
def _combos(sid: str) -> tuple:
    """Сочетания (ведущий, тема, кикер, сторона ведущего, «удар» карточки), которых не было в первой сотне;
    ведущие по кругу, остальное перемешано."""
    used = {combo(sid, v) for v in range(OLD[sid])}
    rng = random.Random(f"2127b-{sid}")
    by_av = {}
    for a in range(len(AVATARS)):
        xs = [(a, t, k, c, kk) for t in range(len(THEMES)) for k in range(len(KICKERS)) for c in ("right", "swap")
              for kk in (True, False)]
        xs = [x for x in xs if x not in used]
        rng.shuffle(xs)
        by_av[a] = xs
    order = list(range(len(AVATARS)))
    rng.shuffle(order)
    return tuple(by_av[a][i] for i in range(max(map(len, by_av.values()))) for a in order if i < len(by_av[a]))


def combo(sid: str, var: int) -> tuple:
    """var < OLD — ровно как в первой сдаче (те же 100 файлов); добор — новые сочетания."""
    if var < OLD[sid]:
        return var % len(AVATARS), (var // 4) % len(THEMES), var % len(KICKERS), "right", var % 2 == 0
    cs = _combos(sid)
    return cs[(var - OLD[sid]) % len(cs)]


_CL = None


def _one(job: tuple) -> str:
    """Один ролик в процессе-исполнителе; в партии — по заявке (ПК + ноутбук не берут один ролик дважды)."""
    global _CL
    sid, var, dest = job[:3]
    key = Path(dest).stem
    if len(job) > 3:
        from core.farm_node import Claims
        _CL = _CL or Claims(Path(job[3]))
        if Path(dest).exists() or not _CL.take(key):
            return ""
    cfg = build_cfg(sid, var, random.Random(f"2127-{sid}-{var}"))
    err = None
    for att in range(3):
        try:
            render(cfg, sid, Path(dest))
            if _CL:
                _CL.done(key)
            return dest
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1 + att)
    if _CL:
        _CL.drop(key)
    raise RuntimeError(f"{dest}: {err}")


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def run(jobs_: list, workers: int) -> None:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    for vk in sorted({pick(j[0], j[1])[0] for j in jobs_}):  # слова whisper — один раз, до раздачи процессам
        aligned(vk)
    if _asr.cache_info().currsize:
        import torch
        _asr.cache_clear()
        torch.cuda.empty_cache()
    from core.farm_node import Progress
    prog = Progress("build_2127_motion.py")
    t0, done, made = time.time(), 0, 0
    prog("2127 Harbor Gateway: сборка", 0, len(jobs_))
    with ProcessPoolExecutor(workers) as ex:
        for f in as_completed([ex.submit(_one, j) for j in jobs_]):
            try:
                made += bool(f.result())
            except Exception as e:  # noqa: BLE001
                print("ошибка", str(e)[-300:], flush=True)
            done += 1
            print(f"{done}/{len(jobs_)} · здесь собрано {made} · {(time.time() - t0) / 60:.1f} мин", flush=True)
            prog("2127 Harbor Gateway: сборка", done, len(jobs_))
    prog.close()


def qa(files: list) -> list:
    from core.preflight import check_files
    bad = check_files(files, dur=(10, 40))
    for f in files:
        nf = nframes(Path(f))
        if abs(nf - round(vo_dur_from_file(f) * FPS)) > 2:
            bad.append(f"{Path(f).name}: кадров {nf}")
    return bad


def vo_dur_from_file(f) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def test(workers: int = 6) -> int:
    out = WORK / __import__("os").environ.get("T2127_OUT", "test")
    out.mkdir(parents=True, exist_ok=True)
    jobs_ = [(sid, k, str(out / f"2127_test_{sid}_v{k}.mp4")) for k, sid in enumerate(SCRIPTS)]
    t0 = time.time()
    run(jobs_, workers)
    files = [j[2] for j in jobs_]
    print(f"6 тестов за {time.time() - t0:.0f} с; проверка: {qa(files) or 'OK'}")
    ins, fl = [], []
    for f in files:
        d = vo_dur_from_file(f)
        for t in (1.2, d * 0.4, d * 0.75):
            ins += ["-ss", f"{t:.2f}", "-i", f]
            fl.append(f"[{len(fl)}:v]scale=270:480[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 9) * 270}_{(i // 9) * 480}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fl) + ";" +
                    "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    return 0


def batch(workers: int, reverse: bool = False) -> int:
    folder = ROOT / "output" / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    claims = WORK / "claims"
    jobs_, n = [], sum(OLD.values())                    # добор: номера 101–300, варианты после первой сотни
    for sid, c in NEW.items():
        for var in range(OLD[sid], OLD[sid] + c):
            n += 1
            dest = folder / f"2127_harbor_{n:03d}_{sid}_1.mp4"
            if not dest.exists():
                jobs_.append((sid, var, str(dest), str(claims)))
    run(jobs_[::-1] if reverse else jobs_, workers)
    files = sorted(str(f) for f in folder.glob("*.mp4"))
    print(f"{len(files)} роликов; проверка: {qa(files) or 'OK'}")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--draft", action="store_true", help="черновой голос Kokoro (downloads/2127/vo_draft)")
    ap.add_argument("--reverse", action="store_true", help="с конца очереди (вторая машина)")
    a = ap.parse_args()
    if a.draft:
        os.environ["VO_2127"] = str(ROOT / "downloads" / "2127" / "vo_draft")
        global VO
        VO = Path(os.environ["VO_2127"])
    if a.preview:
        return preview()
    if a.test:
        return test(a.jobs)
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
