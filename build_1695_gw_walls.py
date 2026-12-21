#!/usr/bin/env python3
"""
1695 Global Work текстволлы: 7 текстов из дока «Global Work: текстволлы» (№ 2, 3, 6, 7, 8, 11, 14) + 5 текстов из
второго дока — по 3 ролика на текст (итого 36). Фон — UGC-клипы девушек из базы Влада (gw_wall2 srcA/srcB, готовые
прокси 1080×1920 SDR), один спокойный клип на ролик, ≤ 6 с. Белый TikTok-текст с обводкой по центру (как FollowSpy
walls), безопасная зона. Музыка — тревожная драма без Content ID (Pixabay noCID, как 1645).

Уникальность заложена в план (без проверки после): 3 ролика одного текста — 3 разных клипа (A/B по очереди);
повтор клипа под другим текстом — другое окно времени + другой зум + зеркало; у каждого ролика свой текст поверх.

  python build_1695_gw_walls.py --only d1_02_v1,d1_08_v2 --out output/1695_test
  python build_1695_gw_walls.py
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_followspy_walls as FW  # noqa: E402  (wall_png, клипы девушек A/B, EQ)
import build_gw_wall_reels as WL  # noqa: E402  (спокойное окно клипа)
from core.gpu_ffmpeg import bad_frames  # noqa: E402

W, H, FPS = 1080, 1920, 30
DUR = 5.9                                              # ТЗ: до 6 с
PROXY = ROOT / "downloads" / "gw_wall2" / "proxy"      # 1080×1920 SDR (HLG девушки B уже переведён)
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["drama_491632.mp3", "trailer_576568.mp3", "trailer_627555.mp3", "trailer_524357.mp3"]   # (не берём: «слишком эпично»)
# Звук — из рефа этого текста в доке (как у прошлых текстволлов: FollowSpy/textwall1); нет рефа — свободный реф FollowSpy
REFS = {"d1_02": "followspy/refs/ig_DVt8.mp4", "d1_03": "followspy/refs/tt_roxanne.mp4",
        "d1_06": "followspy/refs/tt_bridget.mp4", "d1_07": "followspy/refs/tt_sofiia.mp4",
        "d1_08": "followspy/refs/ig_Dcib.mp4", "d1_11": "followspy/refs/tt_kait.mp4", "d1_14": "1695_refs/ig_DeNX.mp4"}
SOUND = "followspy/refs/ig_DVt8.mp4"                   # юзер 23.11: «вот этот музон плз везде» (звук d1_02_v2)
SPARE = ["followspy/refs/tt_cat.mp4", "followspy/refs/tt_kia.mp4", "followspy/refs/tt_polyglot.mp4",
         "followspy/refs/tt_milana.mp4", "followspy/refs/ig_DYBG.mp4"]


def ref_dur(rel: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(ROOT / "downloads" / rel)], capture_output=True, text=True).stdout)
OUT = ROOT / "output" / "1695_globalwork_36"
WORK = ROOT / "output" / "_work" / "1695"
NL = "\n"

# Тексты ТЗ дословно, переносы по смыслу (\n), \n\n — абзац
TEXTS = {
    "d1_02": "they could tell me a million times\ni'm \"a strong candidate\"\nbut i'll never believe it\n"
             "bc you don't ghost someone\nafter 4 rounds of interviews\nwhen you genuinely want them\non your team.\n"
             "at least globalwork.ai shows me\nwho actually replies",
    "d1_03": "TO EVERYONE LOOKING\nFOR A JOB RIGHT NOW!!!\nStop sending the same resume\neverywhere.\n"
             "Put it into globalwork.ai once,\nlet it rewrite it for each job,\nand approve every application yourself.\n"
             "By the end of the month\nevery reply is in one inbox\ninstead of 40 open tabs.\ntrust me…\n"
             "you'll wish you started sooner 😭\n(i wish i did this\nbefore my layoff!!)",
    "d1_06": "LinkedIn said \"Easy Apply.\"\nI applied to 60 jobs\nin one weekend.\nA recruiter messaged\n"
             "\"we'd love to see a resume\nthat reflects this role.\"\nI felt stupid.\nI checked my applications\n"
             "on globalwork.ai.\nEvery one I approved\nhad a resume rewritten\nfor that exact job.\n"
             "The 60 Easy Apply ones\nwere the same resume.\nThey call it easy\nbecause it's easy to ignore",
    "d1_07": "crazy?\nI found out my company\nwas quietly replacing my team\nwith AI…\nso I let globalwork.ai\n"
             "line up 40 applications\nand approved every one\nbefore the layoff email.\nTold my manager\n"
             "\"if you're not loyal,\nwhy should I be\"",
    "d1_08": "my coworker found out\nthe new hire makes $20k more than him\nfor the same job.\n"
             "and instead of complaining,\nhe did something way scarier.\nhe just… started applying.\nquietly.\n"
             "every lunch break\nhe opened globalwork.ai,\nchecked his matches,\napproved a few applications\n"
             "and went back to his desk.\nno drama, no hints,\nno two weeks of attitude.\n"
             "three weeks later\nhe had interviews lined up.\nleadership called a meeting\nabout \"retention\"\n"
             "and he gave notice the same day.\nhe said \"you had three years\nto pay me fairly.\"\n\n"
             "and honestly? he's right.",
    "d1_11": "btw my coworker got denied a promotion\nfor \"not being ready\nfor more responsibility.\"\n"
             "she didn't argue.\nshe opened globalwork.ai,\nlet it rewrite her resume\nwith every project she'd led,\n"
             "and approved applications\nfor senior roles all week.\ntwo weeks later\nshe walked into her review\n"
             "with an offer for the exact title\nthey said she wasn't ready for.\nthe meeting had a surprise ending",
    "d1_14": "I got rejected after the final round.\nAnd no, they didn't say why.\nBut instead of spiraling,\n"
             "I asked myself,\n\"What did they need\nthat my resume didn't show?\"\nSo the next morning,\n"
             "I opened globalwork.ai.\nA resume rewritten for the next job.\nAnd one simple rule:\n"
             "\"Every application gets its own resume.\nNot one for everything.\"\n\n"
             "Rejection taught me\nto answer the job post,\nnot spam the same resume.",
}
TEXTS2_FILE = WORK / "texts_doc2.json"                 # 5 текстов второго дока (когда откроют доступ): {"d2_01": "…"}


def texts() -> dict[str, str]:
    t = dict(TEXTS)
    if TEXTS2_FILE.exists():
        t.update(json.loads(TEXTS2_FILE.read_text(encoding="utf-8")))
    return t


def usable_all() -> dict[str, tuple[float, float]]:
    """Спокойные окна клипов (без включения/выключения камеры) — один раз, в кэш."""
    WORK.mkdir(parents=True, exist_ok=True)
    cp = WORK / "usable.json"
    if cp.exists():
        return {k: tuple(v) for k, v in json.loads(cp.read_text(encoding="utf-8")).items()}

    import os
    lk = WORK / "proxy_mov"                               # анализ движения по прокси 1080p (быстро), имя .MOV для WL
    lk.mkdir(parents=True, exist_ok=True)
    for g in FW.CLIPS:
        for c in FW.CLIPS[g]:
            if not (lk / f"{c}.MOV").exists():
                os.link(PROXY / f"{c}.mp4", lk / f"{c}.MOV")
    WL.SRC = lk

    def one(gc):
        g, c = gc
        return c, WL.usable_range(c)
    pairs = [(g, c) for g in FW.CLIPS for c in FW.CLIPS[g]]
    with ThreadPoolExecutor(6) as ex:
        res = dict(ex.map(one, pairs))
    cp.write_text(json.dumps(res), encoding="utf-8")
    return res


def loud_offsets(track: str, n: int, rng: random.Random) -> list[float]:
    """Начала 6-с отрезков трека из громкой половины (не тишина вступления), разнесённые ≥ 3 с."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(MUSIC / track), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    hop = 4000                                          # 0.5 с
    rms = np.sqrt(np.convolve(x ** 2, np.ones(hop) / hop, "valid")[::hop] + 1e-9)
    win = int(DUR * 2)
    score = np.array([rms[i:i + win].mean() for i in range(max(1, len(rms) - win))])
    cand = [i * 0.5 for i in np.argsort(-score)[: max(4, len(score) // 2)]]
    rng.shuffle(cand)
    out: list[float] = []
    for c in cand:
        if all(abs(c - o) >= 3 for o in out):
            out.append(c)
        if len(out) >= n:
            break
    while len(out) < n:
        out.append(rng.choice(cand))
    return out


FACES = json.loads((ROOT / "downloads" / "gw_wall2" / "_faces.json").read_text(encoding="utf-8"))
TOP = WL.Y0 + 10
# Образы (девушка + место): 3 ролика одного текста — 3 РАЗНЫХ образа (иначе почти одинаковые кадры с тем же текстом)
LOOK = {"IMG_5669": "window", "IMG_5670": "window", "IMG_5663": "room_black", "IMG_5664": "room_black",
        "IMG_5668": "room_black", "IMG_5665": "couch", "IMG_8101": "hoodie", "IMG_8102": "hoodie", "IMG_8103": "hoodie",
        "IMG_8104": "grey", "IMG_8105": "grey", "IMG_8107": "grey", "IMG_8108": "grey"}


def region(clip: str, z: float) -> tuple[int, int]:
    """Вся безопасная зона, текст по центру (юзер 23.11: «не волнуйся, если глаза закрыты — это не так важно»)."""
    return TOP, WL.Y1 - 10


def fit(text: str, top: int, bot: int) -> tuple[str, int, int] | None:
    """Самый крупный кегль: сначала переносы по смыслу (≤ 56 px), иначе строки абзаца склеиваются и
    переносятся по ширине зоны (≤ 44 px). Минимум 26 px."""
    room = bot - top
    n_lines = len([ln for ln in text.split(NL) if ln.strip()])
    for px in range(56, 29, -1):
        if WL.wall_height(text, px) <= room and len([x for x in WL.wall_lines(text, px) if x]) <= n_lines:
            return text, px, WL.wall_height(text, px)
    joined = (NL + NL).join(" ".join(s.split(NL)) for s in text.split(NL + NL))
    for px in range(44, 25, -1):
        if WL.wall_height(joined, px) <= room:
            return joined, px, WL.wall_height(joined, px)
    return None


def plan() -> list[dict]:
    """Каждый текст → 3 ролика на 3 разных клипах; длинные тексты — на клипы с большим местом над глазами.
    Повтор клипа — следующее окно времени, другой зум (1.00 / 1.06 / 1.12) и зеркало. Музыка по кругу."""
    us = usable_all()
    rng = random.Random(1695)
    clips = [c for g in FW.CLIPS for c in FW.CLIPS[g] if us[c][1] - us[c][0] >= DUR + 0.2]
    grp = {c: g for g in FW.CLIPS for c in FW.CLIPS[g]}
    uses = {c: 0 for c in clips}
    tx = texts()
    need = {tid: next(h for px in range(30, 29, -1) for h in [WL.wall_height(txt, px)]) for tid, txt in tx.items()}
    rows, k_mus = [], 0
    for tid in sorted(tx, key=lambda k: -need[k]):         # длинные — первыми, им клипы с местом
        used_here: list[str] = []
        for v in (1, 2, 3):
            best = None
            for c in clips:
                if LOOK[c] in {LOOK[x] for x in used_here}:
                    continue
                z = (1.0, 1.06, 1.12)[uses[c] % 3]
                f = fit(tx[tid], *region(c, z))
                if f is None:
                    continue
                g_bonus = 0
                key = (uses[c], -f[1] // 6, g_bonus, rng.random())   # меньше повторов, крупнее кегль, девушки по очереди
                if best is None or key < best[0]:
                    best = (key, c, z, f)
            _, c, z, (txt, px, h) = best
            used_here.append(c)
            a, b = us[c]
            u = uses[c]
            uses[c] += 1
            room = max(0.0, (b - a) - DUR)
            start = a + room * ((0.1 + 0.37 * u) % 1.0)
            tr = SOUND or REFS.get(tid) or SPARE[sorted(tx).index(tid) % len(SPARE)]
            mo = 0.0
            dv = round(min(DUR, ref_dur(tr) - 0.05), 3)
            top, bot = region(c, z)
            rows.append(dict(name=f"{tid}_v{v}", tid=tid, group=grp[c], clip=c, start=round(start, 2), zoom=z,
                             mirror=(u + v) % 2, track=tr, moff=round(mo, 2), dur=dv, px=px, y=int(top + (bot - top - h) / 2),
                             wall=txt))
    rows.sort(key=lambda r: r["name"])
    return rows


def render(r: dict, out: Path) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    wall = WORK / f"{r['name']}.png"
    WL.render_wall(r["wall"], r["px"], r["y"], wall)
    src = PROXY / f"{r['clip']}.mp4"
    z = r["zoom"]
    zw, zh = int(W * z) // 2 * 2, int(H * z) // 2 * 2
    tone = FW.EQ.get(r["clip"], "")
    D = r["dur"]
    fc = (f"[0:v]trim=start={r['start']:.3f}:duration={D:.3f},setpts=PTS-STARTPTS,{tone}"
          f"scale={zw}:{zh}:flags=lanczos,crop={W}:{H}:{(zw - W) // 2}:{(zh - H) // 2},fps={FPS},setsar=1"
          f"{',hflip' if r['mirror'] else ''}[b];[b][1:v]overlay=0:0,format=yuv420p[v];"
          f"[2:a]atrim=start={r['moff']:.3f}:duration={D:.3f},asetpts=PTS-STARTPTS,"
          f"afade=t=out:st={D - 0.3:.3f}:d=0.3,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    dest = out / f"1695_gw_{r['name']}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-i", str(wall), "-i", str(ROOT / "downloads" / r["track"]),
                    "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{D:.3f}",
                    "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "26", "-maxrate", "8M", "-bufsize", "16M",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:a", "aac", "-b:a", "160k", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact",
                    "-flags:a", "+bitexact", "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=",
                    "-metadata:s:a:0", "handler_name=", "-movflags", "+faststart", str(dest)], check=True)
    wall.unlink(missing_ok=True)
    bf = bad_frames(dest)
    if bf:
        raise RuntimeError(f"{dest.name}: плохие кадры {bf[:5]}")
    return dest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = plan()
    if a.only:
        keep = set(a.only.split(","))
        rows = [r for r in rows if r["name"] in keep]
    with ThreadPoolExecutor(a.jobs) as ex:
        for r, d in zip(rows, ex.map(lambda r: render(r, a.out), rows)):
            print(f"  {d.name}  {r['clip']} z{r['zoom']}{' зерк' if r['mirror'] else ''} {r['px']}px  {r['track']}@{r['moff']}",
                  flush=True)
    (a.out / "manifest.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "wall"} for r in rows],
                                                   indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"готово: {len(rows)} → {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
