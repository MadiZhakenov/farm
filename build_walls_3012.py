#!/usr/bin/env python3
"""
POST-2713 (Inspoy, англ, 20), POST-2715 (психологи, рус, 30), POST-2716 (психологи, англ, 30) — текстволлы 7 с на
ИИ-женщинах из Flow (downloads/flow_3012: P1–P6 психологи, I1–I7 Inspoy; промпты output/flow_3012/PROMPTS_3012.md).

2713 — 3 с женщина → 4 с запись приложения Inspoy (output/_work/2549/scr), текст весь ролик, звуки из двух рилсов ТЗ.
2715 — заголовок крупно сверху + история; 2716 — заголовок на белой плашке (прямо в ТЗ) + история.

  python build_walls_3012.py --prep               # клипы Flow → 1080×1920 30 к/с + лица
  python build_walls_3012.py 2713 --test          # тесты → output/_work/2713/test
  python build_walls_3012.py 2713                 # партия → output/<папка сдачи>
  --draft: временные клипы flow_1812 вместо новых (только для проверки раскладки)
"""
from __future__ import annotations

import functools
import json
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import shadow_full_frame  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 7.0
NF = int(DUR * FPS)
FACE_NF = 80                                           # 2713: 2,7 с женщина, дальше приложение
# чистые начала окон (кадры исходника 0–191): без кусков, где телефон «прилетает» в руки или движение дёргается (I3 84–110)
WIN = {"I1": [(0, 14)], "I2": [(18, 111)], "I3": [(0, 3), (111, 111)], "I4": [(52, 70), (111, 111)], "I5": [(0, 2), (88, 111)],
       "I6": [(20, 111)], "I7": [(36, 111)], "P2": [(14, 26)]}
DRAFT = "--draft" in sys.argv
SRC = ROOT / "downloads" / ("flow_1812" if DRAFT else "flow_3012")
PX = ROOT / "output" / "_work" / "2715" / ("px_draft" if DRAFT else "px")
APP = ROOT / "downloads" / "inspoy_what" / "px"          # Inspoy в руке (как в принятом 2666)
HANDS = [("o4", 3.0, 10.9, 1.0), ("o1b", 9.0, 14.7, 1.2), ("o6", 1.5, 7.4, 1.0), ("o3b", 10.0, 19.0, 1.2), ("o4b", 8.0, 15.0, 1.0),
         ("o2b", 21.6, 29.8, 1.2), ("o6", 9.0, 14.6, 1.0), ("o1b", 22.0, 28.8, 1.25), ("o3b", 19.0, 29.8, 1.2), ("o2b", 9.0, 14.7, 1.25)]
SND = ROOT / "downloads" / "2713" / "snd"
TREND = ROOT / "downloads" / "drops_ghost" / "music"
FB, FS = ROOT / "fonts" / "TikTokSans-Bold.ttf", ROOT / "fonts" / "TikTokSans-SemiBold.ttf"
X0, X1, Y0, Y1 = 140, 940, 200, 1540
PROJ = {
    "2713": dict(n=20, out="2713_inspoy_textwalls_20", faces="I", lang="en", title=None, scr=True),
    "2715": dict(n=30, out="2715_psychologists_ru_textwalls_30", faces="P", lang="ru", title="big", scr=False),
    "2716": dict(n=30, out="2716_psychologists_en_textwalls_30", faces="P", lang="en", title="plate", scr=False),
}
MUS = {
    "2713": [(SND / "DhJxtCFRh4V.mp4", 0.0), (SND / "DhL9HrcxIhR.mp4", 0.0)],
    "drama": [(TREND / "piano_hush_7673184751242676258.mp3", None), (TREND / "paper_moon_static_7684150368565250075.mp3", None),
              (ROOT / "downloads" / "followspy" / "refs" / "ig_DVt8.mp4", 0.0)],
}


def stories(pid: str) -> list[tuple[str, list[str]]]:
    t = (ROOT / "output" / "_work" / pid / "tz.txt").read_text(encoding="utf-8-sig")
    out = []
    for s in re.split(r"\n(?=\d\. )", t)[1:]:
        ln = [x.strip() for x in s.strip().splitlines() if x.strip()]
        out.append((re.sub(r"^\d\. ", "", ln[0]), ln[1:]))
    return out


# ---------------- перенос строк: ровные строки, служебное слово не остаётся в конце ----------------
WEAK = set("""a an the my his her our their your i we he she they it to of in on at for with from by and or but so if as is was were be
don’t didn’t i’d i’m you you’re that this who not no
а и в во на с со к ко о об у за из от до по для без не ни но или что как где когда если чтобы он она они мы вы я мой моя мои его её их
ты тебе мне ей ему им раз уже бы же через над под при""".split())


@functools.lru_cache(maxsize=None)
def font(px: int, bold: bool = True):
    return ImageFont.truetype(str(FB if bold else FS), px)


def width(s: str, px: int, bold: bool = True) -> float:
    return font(px, bold).getlength(s)


@functools.lru_cache(maxsize=None)
def wrap(t: str, px: int, maxw: int, bold: bool = True) -> tuple[str, ...]:
    ws = t.split()
    n = len(ws)
    best = [(0.0, 0)] + [(1e18, 0)] * n
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            w = width(" ".join(ws[i:j]), px, bold)
            if w > maxw:
                break
            slack = (maxw - w) / maxw
            c = best[i][0] + 1 + (slack ** 2) * (2.0 if j < n else 0.4)
            if j < n:
                last = ws[j - 1]
                if last.lower().strip("«“\"") in WEAK:
                    c += 0.35
                if last[-1] in ".?!":
                    c -= 0.12
                elif last[-1] in ",:;”»":
                    c -= 0.06
            elif i and j - i == 1:
                c += 0.6                               # одно слово в последней строке
            if c < best[j][0]:
                best[j] = (c, i)
    out, j = [], n
    while j:
        i = best[j][1]
        out.append(" ".join(ws[i:j]))
        j = i
    return tuple(out[::-1])


# ---------------- слой текста ----------------
def measure(head, paras, px, kind):
    hp = round(px * (1.28 if kind == "big" else 1.12))
    hl = wrap(head, hp, X1 - X0 - (60 if kind == "plate" else 10)) if head else ()
    body = [wrap(p, px, X1 - X0 - 10, False) for p in paras]
    lh, hh, gap = round(px * 1.23), round(hp * 1.2), round(px * 0.42)
    h_head = len(hl) * hh + ((44 + round(px * 0.6)) if kind == "plate" else round(px * 0.55)) if hl else 0
    return hp, hl, body, lh, hh, gap, h_head, h_head + sum(len(b) for b in body) * lh + gap * (len(body) - 1)


def layer(pid: str, k: int, y0: int, y_end: int, png: Path) -> dict:
    """Текст истории k: самый крупный кегль, при котором блок влезает в y0…y_end (до верха головы), но не мельче 42; иначе крупно поверх лица."""
    kind = PROJ[pid]["title"]
    head, paras = stories(pid)[k]
    head = head if kind else None
    # над головой — если влезает читаемым кеглем (≥ 42); иначе крупно поверх лица (юзер 23.11: в текстволлах лицо закрывать можно)
    fit = lambda lo, end: next((q for q in range(48, lo - 1, -1) if y0 + measure(head, paras, q, kind)[-1] <= end), None)
    px = fit(42, min(y_end, Y1)) or fit(36, Y1 - 60)
    m = measure(head, paras, px, kind)
    hp, hl, body, lh, hh, gap, h_head, total = m
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    st = max(2, round(px * 0.07))
    y = y0
    if kind == "plate":                                # белая плашка — прямо в ТЗ 2716
        pw = max(width(s, hp) for s in hl) + 56
        d.rounded_rectangle((W / 2 - pw / 2, y, W / 2 + pw / 2, y + len(hl) * hh + 30), 22, fill=(255, 255, 255, 255))
        for i, s in enumerate(hl):
            d.text((W / 2, y + 15 + i * hh + hh / 2), s, font=font(hp), fill=(12, 12, 12, 255), anchor="mm")
        y += h_head
    elif kind == "big":
        for i, s in enumerate(hl):
            d.text((W / 2, y + i * hh + hh / 2), s, font=font(hp), fill="white", stroke_width=st, stroke_fill=(0, 0, 0, 255), anchor="mm")
        y += h_head
    for b in body:
        for s in b:
            d.text((W / 2, y + lh / 2), s, font=font(px, False), fill="white", stroke_width=st, stroke_fill=(0, 0, 0, 255), anchor="mm")
            y += lh
        y += gap
    bad = check_overlay(im)
    assert not bad, (pid, k, px, bad)
    shadow_full_frame(im, blur=5, opacity=0.45, offset=(0, 2), grow=1).save(png, compress_level=1)
    return dict(px=px, y1=y - gap, lines=sum(len(b) for b in body))


# ---------------- клипы Flow ----------------
def prep() -> None:
    PX.mkdir(parents=True, exist_ok=True)
    src = sorted(p for p in SRC.glob("*.mp4") if re.fullmatch(r"[A-Z]\d", p.stem))

    def one(p):
        q = PX / p.name
        if not q.exists() or q.stat().st_mtime < p.stat().st_mtime:
            t = q.with_suffix(".part.mp4")
            n = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames", "-of", "csv=p=0",
                                    str(p)], capture_output=True, text=True, check=True).stdout.strip().strip(","))
            # Veo 24 к/с → 30: каждый кадр исходника ровно один раз (ход ×1,25), дальше тот же кусок назад — без повторов кадров
            fc = (f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,format=yuv420p,setpts=PTS-STARTPTS,"
                  f"split[f][r];[r]reverse,trim=start_frame=1:end_frame={n - 1},setpts=PTS-STARTPTS[b];[f][b]concat=n=2:v=1:a=0,setpts=N/(30*TB)[v]")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-an", "-filter_complex", fc, "-map", "[v]", "-r", "30", "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "17", "-g", "15", str(t)], check=True)
            t.replace(q)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, src))
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    fo = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(ROOT / "models" / "face_landmarker.task")),
                                      running_mode=vision.RunningMode.IMAGE, num_faces=1)
    out = {}
    with vision.FaceLandmarker.create_from_options(fo) as fl:
        for p in sorted(PX.glob("??.mp4")):
            cap, i, bx = cv2.VideoCapture(str(p)), 0, []
            while (r := cap.read())[0]:
                if i % 6 == 0:
                    f = fl.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(r[1], cv2.COLOR_BGR2RGB))).face_landmarks
                    if f:
                        ys = [q.y * H for q in f[0]]
                        bx.append((min(ys), max(ys)))
                i += 1
            top, bot = (min(b[0] for b in bx), max(b[1] for b in bx)) if bx else (H, H)
            out[p.stem] = dict(n=i, forehead=round(top), chin=round(bot), hair=round(top - 0.22 * (bot - top)))
            print(p.stem, out[p.stem], flush=True)
    (PX / "faces.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


@functools.lru_cache(maxsize=None)
def faces() -> dict:
    return json.loads((PX / "faces.json").read_text(encoding="utf-8"))


# ---------------- звук ----------------
@functools.lru_cache(maxsize=None)
def tlen(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


def afx(L: float) -> str:
    return f"aresample=44100,aloop=loop=2:size={int(L * 44100)}:start=0,atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=out:st={DUR - 0.35}:d=0.35"


@functools.lru_cache(maxsize=None)
def loud(p: Path, ss: float) -> str:
    L = tlen(p) - ss
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", str(p), "-vn", "-af",
                        f"{afx(L)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = json.loads(r[r.rindex("{"):r.rindex("}") + 1])
    return (f"{afx(L)},loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:measured_TP={m['input_tp']}:"
            f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=44100")


# ---------------- план и рендер ----------------
def start(rng: random.Random, f: str, rep: int) -> int:
    if DRAFT:
        return 0
    lo, hi = (w := WIN.get(f, [(0, 24)]))[rep % len(w)]
    return rng.randint(lo, hi)


def hand(rng: random.Random, i: int) -> dict:
    c, lo, hi, z = HANDS[i % len(HANDS)]
    z = round(z * rng.uniform(1.0, 1.06), 3)
    return dict(clip=c, t0=round(rng.uniform(lo, hi - (NF - FACE_NF) / FPS - 0.1), 2), z=z)


TEST = {"2713": [0, 2, 4, 6], "2715": [0, 3, 4], "2716": [1, 2, 5]}   # все шесть психологов и 4 девушки


def plan(pid: str, n: int) -> list[dict]:
    P, rng = PROJ[pid], random.Random(int(pid))
    st = stories(pid)
    fs = sorted(f for f in faces() if DRAFT or f[0] == P["faces"])
    mus = MUS["2713"] if P["scr"] else MUS["drama"]
    rows = []
    for i in range(n):
        k, rep = i % len(st), i // len(st)
        # 2713 — под каждую историю своя девушка; психологи — на повторах истории всякий раз другая
        f = fs[k % len(fs)] if P["scr"] else fs[(k + rep) % len(fs)]
        m, ss = mus[(i + rep) % len(mus)]
        if ss is None:
            ss = round(rng.uniform(4, tlen(m) - DUR - 4), 2)
        need = FACE_NF if P["scr"] else NF
        z = [1.0, 1.05, 1.1, 1.14, 1.08][rep % 5]
        rows.append(dict(i=i, pid=pid, k=k, face=f, z=z, mir=(rep % 2 == 1), f0=start(rng, f, rep),
                         mus=str(m), ss=ss, app=hand(rng, i) if P["scr"] else None))
    return rows


def render(v: dict, dest: Path) -> dict:
    from core.gpu_slots import gpu_slot
    P, F = PROJ[v["pid"]], faces()[v["face"]]
    cw, ch = int(W / v["z"]) // 2 * 2, int(H / v["z"]) // 2 * 2
    cx, cy = (W - cw) // 4 * 2, 0                      # кроп от верха: над головой остаётся место под текст
    hair = F["hair"] * v["z"]
    y0 = Y0 + 30
    png = dest.with_suffix(".txt.png")
    info = layer(v["pid"], v["k"], y0, int(hair) - 10, png)
    src = PX / f"{v['face']}.mp4"
    ins = [*G.gpu_input(src, crop=(cx, cy, cw, ch) if v["z"] > 1.001 else None, resize=(W, H) if v["z"] > 1.001 else None)]
    fl = ",hflip" if v["mir"] else ""
    shade = "eq=brightness=-0.05:contrast=1.02"
    if P["scr"]:
        a = v["app"]
        aw, ah = int(W / a["z"]) // 2 * 2, int(H / a["z"]) // 2 * 2
        ins += G.gpu_input(APP / f"{a['clip']}.mp4", crop=((W - aw) // 4 * 2, (H - ah) // 4 * 2, aw, ah), resize=(W, H), ss=a["t0"])
        fc = (f"[0:v]fps=30,trim=start_frame={v['f0']}:end_frame={v['f0'] + FACE_NF},setpts=PTS-STARTPTS{fl},{shade},setsar=1,format=yuv420p[a];"
              f"[1:v]fps=30,trim=end_frame={NF - FACE_NF},setpts=PTS-STARTPTS,"
              f"colorchannelmixer=rr=0.72:gg=0.72:bb=0.72,setsar=1,format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[bg];")
    else:
        fc = f"[0:v]fps=30,trim=start_frame={v['f0']}:end_frame={v['f0'] + NF},setpts=PTS-STARTPTS{fl},{shade},setsar=1,format=yuv420p,tpad=stop_mode=clone:stop=2,trim=end_frame={NF}[bg];"
    n = 2 if P["scr"] else 1
    fc += f"[bg][{n}:v]overlay=0:0[v];[{n + 1}:a]{loud(Path(v['mus']), v['ss'])}[a]"
    if P["scr"]:
        fc = fc.replace("[a];[1:v]", "[f];[1:v]").replace("[a][b]concat", "[f][b]concat")
    tmp = dest.with_suffix(".part.mp4")
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(png), "-ss", f"{v['ss']:.2f}", "-i", v["mus"], "-filter_complex", fc,
                        "-map", "[v]", "-map", "[a]", "-t", f"{DUR}", "-r", "30", *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)],
                       check=True, timeout=180)
    bad = G.bad_frames(tmp)
    png.unlink()
    if bad:
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:6]}")
    tmp.replace(dest)
    return {**v, **info, "file": dest.name}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--prep" in sys.argv:
        prep()
        return 0
    pid = next(a for a in sys.argv[1:] if a in PROJ)
    test = "--test" in sys.argv
    n = len(stories(pid)) if test else PROJ[pid]["n"]
    out = ROOT / "output" / "_work" / pid / ("qa/draft" if DRAFT else "test") if test else ROOT / "output" / PROJ[pid]["out"]
    out.mkdir(parents=True, exist_ok=True)
    rows = plan(pid, n)
    if test and not DRAFT:
        rows = [rows[i] for i in TEST[pid]]
        mus = MUS["2713"] if PROJ[pid]["scr"] else MUS["drama"]
        for j, v in enumerate(rows):                    # в тестах у каждого свой трек, чтобы сравнить
            m, ss = mus[j % len(mus)]
            v.update(mus=str(m), ss=ss if ss is not None else round(tlen(m) * 0.3, 2))
    jobs = [(v, out / f"{PROJ[pid]['out'].rsplit('_', 1)[0]}_{v['i'] + 1:03d}.mp4") for v in rows]
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        def one(j):
            for t in range(3):                          # брак на стыке → то же видео с другим куском телефона
                try:
                    return render(*j)
                except Exception as e:
                    print("БРАК", j[1].name, str(e)[:200], flush=True)
                    if j[0]["app"]:
                        j[0]["app"] = hand(random.Random(j[0]["i"] * 10 + t), j[0]["i"] + 3 * (t + 1))
        res = [r for r in ex.map(one, jobs) if r]
    (ROOT / "output" / "_work" / pid / ("plan_test.json" if test else "plan.json")).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(pid, "готово", len(res), f"за {time.time() - t0:.0f} с; кегли", [r["px"] for r in res], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
