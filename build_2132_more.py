#!/usr/bin/env python3
"""POST-2132 Dramifly — остальные 4 ролика клиента × 10 разных монтажей (юзер 10.12: «делай остальные 4»), как 10 на h1
(build_2132_var10.py): склейка/порядок кусков, хук, переход, раскладка (весь экран / 50-50 со слаймом, субтитры на стыке),
зеркало, зум ≤ 1,3 с дрейфом, цвет, шрифты, концовка. Весь текст — белый с чёрной обводкой.
Тело в горячих местах — «матовое стекло» по силуэту (MediaPipe selfie_multiclass по всему кадру, лицо/волосы видны).

  .venv/Scripts/python.exe build_2132_more.py h3 [1 2 …]   # → output/_work/2132/test10/2132_h3_01.mp4 …
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2132_dramifly as B  # noqa: E402
import build_2132_var10 as X  # noqa: E402

W, H, FPS, DEV = B.W, B.H, B.FPS, B.DEV
SFPS = 30
WORK, OUT = B.WORK, X.OUT
PX = ROOT / "downloads" / "2132" / "px"
SLIMES = ["ejHLysj6Mlw", "WtCJdPkM-yE", "Pjg6LmejNPk", "gq1dACGWzV8", "se9TcgmcVnc", "tKrC7ADCKh0"]
HF = ["serif", "interB", "ttB", "playI", "ttB", "news", "serif", "news", "fig", "dm"]      # шрифт хука/концовки по номеру
CTA = {1: ["Watch the full series", "on Dramifly"], 3: ["Full episode", "on Dramifly"], 4: ["Episode 2", "is on Dramifly"],
       5: ["The full story", "is on Dramifly"], 6: ["Watch the rest", "on Dramifly"], 10: ["See how it ends", "on Dramifly"]}


def v(segs, cta=None, hook=None, trans=None):
    return dict(segs=segs, cta=cta, hook=hook, trans=trans)


SRC = {
    # 10.12 v3: начало поцелуя/раздевания видно 1–2 с, дальше склейка (юзер: «первые сек а дальше нет где уже слишком»)
    # 10.12 v2 (юзер: «блюр не очень… мб проблема в сочных поцелуях, звуке и контексте секса»; «оставляй интрижку»):
    # без размытия; бельё в ссоре/разговоре оставляем (как пляж), вырезаны раздевание, кровать, комод, обжимания, стоны и
    # звук поцелуев; поцелуй — короткое начало под музыку → склейка «Later that night…» (телефон / туфли / дверь / панорама).
    # h1: лифчик под подушкой. Склейки 16.08 24.13 29.38
    "h1": dict(hot=[], subs=B.SUBS, vars={
        1: v([(16.1, 18.4, "m"), (1.9, 16.0, "f"), (18.4, 20.4, "m"), (29.42, 32.05, "f")], CTA[1],
             trans=[(1, "5 minutes earlier…"), (3, "Later that night…")]),
        2: v([(0.4, 16.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], ["What happens next?", "Watch on Dramifly"],
             hook=["She found another", "girl's bra in his bed"], trans=(2, "Later that night…")),
        3: v([(5.4, 16.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], hook=["POV: you find THIS", "under his pillow"],
             trans=(2, "Hours later…")),
        4: v([(29.42, 32.05, "f"), (1.9, 16.0, "f"), (16.1, 20.4, "m")], ["Who's calling?", "Find out on Dramifly"],
             hook=["His phone rang", "at 3 a.m.…"], trans=(1, "Rewind…")),
        5: v([(0.3, 12.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], hook=["How it went from", "fighting to THIS"],
             trans=(2, "Later that night…")),
        6: v([(16.1, 18.4, "m"), (5.4, 16.0, "f"), (18.4, 20.4, "m"), (29.42, 32.05, "f")],
             trans=[(1, "Let me explain…"), (3, "Later…")]),
        7: v([(29.42, 31.0, "f"), (1.9, 16.0, "f"), (16.1, 20.4, "m")], ["Find out who called", "on Dramifly"],
             hook=["Then his phone rang…"], trans=(1, "Rewind…")),
        8: v([(1.9, 16.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], ["Did he lie?", "Watch on Dramifly"],
             hook=["He swore he'd never", "seen it before"], trans=(2, "Later that night…")),
        9: v([(0.3, 11.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], ["Whose bra was it?", "Find out on Dramifly"],
             hook=["Someone else's bra", "in HIS bed"], trans=(2, "Hours later…")),
        10: v([(4.75, 16.0, "f"), (16.1, 20.4, "m"), (29.42, 32.05, "f")], hook=["She didn't believe", "a single word"],
              trans=(2, "Later that night…")),
    }),
    # h3: красная комната — до бретельки (20.3), дальше её рука прячет под кровать камеру с красным огоньком. Склейки 32.8 / 38.2
    "h3": dict(hot=[], subs=[
        (9.3, 10.5, "I changed my mind."), (10.5, 11.4, "Let me go."), (11.45, 12.9, "My house, my rules."),
        (12.95, 15.2, "Rule one, you can leave anytime."), (17.5, 18.8, "Show me you're sure.")], vars={
        1: v([(16.6, 21.35, "f"), (5.0, 16.6, "f"), (38.25, 40.6, "m")], CTA[1], trans=[(1, "Ten minutes earlier…"), (2, "Little did he know…")]),
        2: v([(3.5, 21.35, "f"), (38.25, 40.6, "m")], ["What did she choose?", "Watch on Dramifly"],
             hook=["She came", "to say goodbye…"], trans=(1, "She came prepared…")),
        3: v([(8.0, 21.35, "f"), (38.25, 40.6, "m")], hook=["“You can leave anytime.”", "She didn't."], trans=(1, "But she had a plan…")),
        4: v([(38.25, 40.6, "m"), (2.0, 21.35, "f")], ["Find out why", "on Dramifly"], hook=["What did she hide", "under his bed?"],
             trans=(1, "One hour earlier…")),
        5: v([(1.0, 21.35, "f"), (38.25, 40.6, "m")], hook=["His house.", "His rules."], trans=(1, "Little did he know…")),
        6: v([(17.5, 21.35, "f"), (4.0, 17.5, "f"), (38.25, 40.6, "m")], trans=[(1, "Rewind…"), (2, "She had a plan…")]),
        7: v([(0.2, 21.35, "f"), (38.25, 40.6, "m")], ["Did she stay?", "Find out on Dramifly"], hook=["She said", "she'd leave…"],
             trans=(1, "She didn't.")),
        8: v([(6.0, 21.35, "f"), (38.25, 40.6, "m")], ["See what happens next", "on Dramifly"], hook=["She changed her mind…", "again"],
             trans=(1, "Little did he know…")),
        9: v([(1.0, 21.35, "f"), (38.25, 40.6, "m")], ["Episode 2", "is on Dramifly"], hook=["Rule one:", "you can leave anytime"],
             trans=(1, "But she came prepared…")),
        10: v([(8.0, 21.35, "f"), (38.25, 40.6, "m")], ["See what she chose", "on Dramifly"], hook=["Stay or leave?"],
              trans=(1, "She chose…")),
    }),
    # ep01: проверка жениха лучшей подругой — поцелуй только начало (21.95–23.5, под музыку), без кровати
    "ep01": dict(hot=[], subs=[
        (2.45, 4.6, "I asked my best friend to test my fiancé,"), (4.65, 6.0, "just to be sure."), (8.55, 10.7, "Lily, I'm taken."),
        (10.95, 11.9, "Are you?"), (28.75, 29.85, "Lily, pick up."),
        (30.75, 31.85, "What did you say to him?"), (41.4, 42.75, "Good evening, miss. Can I help you?"), (50.0, 53.0, "1203…"),
        (53.1, 54.8, "1205…"), (56.4, 57.9, "She'll be here any second."), (58.2, 59.2, "Let her come.")], vars={
        1: v([(21.95, 24.6, "m"), (0.3, 6.3, "f"), (6.4, 12.0, "f"), (28.0, 32.5, "f"), (55.5, 59.5, "f")],
             ["Will she open the door?", "Watch on Dramifly"], trans=(1, "Here's how it all started…")),
        2: v([(0.3, 6.3, "f"), (6.4, 12.0, "f"), (21.95, 24.6, "m"), (28.0, 32.5, "f"), (55.5, 59.5, "f")], CTA[1],
             hook=["She asked her best friend", "to test her fiancé"]),
        3: v([(6.4, 12.0, "f"), (12.1, 15.5, "f"), (21.95, 24.6, "m"), (28.0, 32.0, "f"), (48.0, 54.8, "f")], hook=["The loyalty test", "went too far"]),
        4: v([(55.0, 59.5, "f"), (0.3, 6.3, "f"), (6.4, 12.0, "f"), (21.95, 24.6, "m"), (62.8, 66.0, "f")], trans=(1, "10 minutes earlier…")),
        5: v([(6.4, 12.0, "f"), (16.8, 21.85, "f"), (21.95, 24.6, "m"), (28.5, 32.5, "f"), (56.0, 59.5, "f")], hook=["He said", "he was taken…"]),
        6: v([(28.0, 32.5, "f"), (0.3, 6.3, "f"), (6.4, 12.0, "f"), (21.95, 24.6, "m"), (45.1, 47.8, "f"), (55.5, 59.0, "f")], trans=(1, "Rewind…")),
        7: v([(62.8, 67.5, "f"), (0.3, 6.3, "f"), (6.4, 12.0, "f"), (21.95, 24.6, "m"), (41.0, 44.85, "f")],
             ["Find out what she saw", "on Dramifly"], hook=["She trusted", "both of them"], trans=(1, "How did we get here?")),
        8: v([(0.3, 6.3, "f"), (6.4, 12.0, "f"), (12.1, 14.5, "f"), (21.95, 24.6, "m"), (28.5, 32.0, "f"), (56.0, 59.3, "f")],
             ["Did he pass?", "Watch on Dramifly"], hook=["Never test your fiancé", "with your best friend"]),
        9: v([(48.0, 54.8, "f"), (54.9, 59.5, "f"), (6.4, 12.0, "f"), (21.95, 24.6, "m")], ["Who's behind the door?", "Find out on Dramifly"],
             hook=["Room 1207…"], trans=(2, "Earlier that night…")),
        10: v([(12.1, 16.7, "f"), (6.4, 12.0, "f"), (16.8, 21.85, "f"), (21.95, 24.6, "m"), (29.0, 32.5, "f"), (45.1, 47.8, "f")],
              hook=["She watched it", "live…"]),
    }),
    # h1b: без слов; подглядывание — только мгновения, без белья у двери/падения полотенца; финал — поцелуй → панорама → улыбка
    "h1b": dict(hot=[], subs=[], vars={
        1: v([(36.8, 39.0, "m"), (1.5, 4.5, "m"), (6.05, 8.0, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (44.7, 48.0, "m")],
             trans=(1, "How it started…")),
        2: v([(0.1, 4.0, "m"), (6.05, 8.0, "m"), (11.0, 14.0, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m"), (44.7, 48.0, "m")],
             ["What happens next?", "Watch on Dramifly"], hook=["He opened", "the wrong door…"]),
        3: v([(6.05, 8.0, "m"), (10.8, 14.0, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m"), (44.7, 48.0, "m")],
             hook=["Wrong door.", "Right girl."]),
        4: v([(29.1, 31.0, "m"), (1.0, 4.5, "m"), (6.05, 8.0, "m"), (17.2, 18.7, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m"), (44.7, 48.0, "m")],
             trans=(1, "5 minutes earlier…")),
        5: v([(11.5, 16.98, "m"), (17.2, 18.7, "m"), (26.5, 28.98, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.5, "m")], hook=["The door", "wasn't locked…"]),
        6: v([(44.7, 48.0, "m"), (0.5, 4.5, "m"), (6.05, 8.0, "m"), (10.8, 13.5, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m")],
             trans=(1, "Rewind…")),
        7: v([(1.5, 4.5, "m"), (6.05, 8.0, "m"), (17.2, 18.7, "m"), (26.5, 28.98, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m"), (44.7, 48.0, "m")],
             ["See what she did next", "on Dramifly"], hook=["She caught him…", "then THIS happened"]),
        8: v([(26.5, 28.98, "m"), (1.0, 4.5, "m"), (10.8, 14.5, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.0, "m")],
             ["Did she forgive him?", "Watch on Dramifly"], hook=["He wasn't supposed", "to see that"], trans=(1, "How did we get here?")),
        9: v([(0.1, 4.0, "m"), (6.05, 8.0, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (44.7, 48.0, "m")],
             ["What did she do?", "Find out on Dramifly"], hook=["Wrong room.", "Perfect timing."]),
        10: v([(6.05, 8.0, "m"), (10.8, 16.98, "m"), (17.2, 18.7, "m"), (29.1, 31.0, "m"), (32.3, 36.68, "m"), (36.8, 39.5, "m"), (44.7, 48.0, "m")],
              hook=["Should he", "have knocked?"]),
    }),
    # hv1: самолёт — стюардесса и «Mr. Volkov», 608×1080, без склеек; проход со спины — тело под «стеклом» только в рамке
    "hv1": dict(hot=[], subs=[
        (8.3, 9.95, "Anything else I can get you, Mr. Volkov?"), (10.55, 12.45, "Your name, and the truth."),
        (17.25, 18.3, "I know who sent you.")], vars={
        1: v([(16.5, 19.9, "f"), (3.5, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 16.5, "f")], trans=(1, "Here's how it all started…")),
        2: v([(2.0, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 19.9, "f")], ["Who sent her?", "Find out on Dramifly"], hook=["She's not who", "she says she is"]),
        3: v([(5.7, 13.0, "f"), (13.0, 19.9, "f")], hook=["He knew", "from the first look"]),
        4: v([(17.0, 19.9, "f"), (3.0, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 16.9, "f")], trans=(1, "5 minutes earlier…")),
        5: v([(1.0, 5.7, "f"), (6.5, 13.0, "f"), (13.0, 19.9, "f")], hook=["Never lie", "to a billionaire"]),
        6: v([(15.5, 19.9, "f"), (2.5, 5.7, "f"), (5.7, 13.0, "f")], trans=(1, "Rewind…")),
        7: v([(0.5, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 19.9, "f")], ["What happens next?", "Watch on Dramifly"], hook=["She was sent", "to seduce him"]),
        8: v([(4.0, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 19.9, "f")], ["Did she get caught?", "Watch on Dramifly"],
             hook=["The flight attendant", "was a spy"]),
        9: v([(13.0, 19.9, "f"), (5.7, 12.9, "f")], hook=["He knew.", "He always knew."], trans=(1, "One hour earlier…")),
        10: v([(1.5, 5.7, "f"), (5.7, 13.0, "f"), (13.0, 19.9, "f")], ["Watch what happens", "on Dramifly"], hook=["Private jet.", "Secret mission."]),
    }),
}
SOFF = {"h1": 0, "h3": 1, "ep01": 2, "h1b": 3, "hv1": 4}                 # сдвиг шрифтов/слаймов между исходниками


def decode(name: str) -> np.ndarray:
    """Распаковка прокси прямо в готовый массив (readinto): capture_output на 5 ГБ шёл ~5 мин, так — секунды."""
    p = PX / f"{name}.mp4"
    w, h, n = map(int, subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                                       "stream=width,height,nb_frames", "-of", "csv=p=0", str(p)],
                                      capture_output=True, text=True).stdout.strip().split(",")[:3])
    buf = np.empty((n + 8, h, w, 3), np.uint8)
    mv, off = memoryview(buf).cast("B"), 0
    pr = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(p), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                          stdout=subprocess.PIPE, bufsize=0)
    while off < len(mv):
        k = pr.stdout.readinto(mv[off:off + (1 << 24)])
        if not k:
            break
        off += k
    pr.wait()
    return buf[:off // (h * w * 3)]


def dups(frames: np.ndarray) -> set[int]:
    """Кадры прокси, которые minterpolate повторил посреди движения (на резком движении он не досчитывает кадр, а
    дублирует) — в сборке их заменяем смесью соседних, иначе bad_frames ловит «фриз»."""
    small = torch.cat([F.interpolate(torch.from_numpy(frames[i:i + 128]).to(DEV).permute(0, 3, 1, 2).float(),
                                     size=(96, 54), mode="area").mean(1) for i in range(0, len(frames), 128)])
    d = (small[1:] - small[:-1]).abs().mean((1, 2)).cpu().numpy()      # d[i] = разница кадров i и i+1
    out = set()
    for i in range(len(d)):
        if d[i] < 0.25 and ((i > 0 and d[i - 1] > 0.8) or (i + 1 < len(d) and d[i + 1] > 0.8)):
            out.add(i + 1)
    return out


def src_frame(frames: np.ndarray, j: int, DUP: set) -> np.ndarray:
    if j not in DUP:
        return frames[j]
    p, n = j - 1, j + 1
    while n in DUP and n < len(frames) - 1:
        n += 1
    if n >= len(frames):
        return frames[j]
    w = (j - p) / (n - p)
    return (frames[p].astype(np.float32) * (1 - w) + frames[n].astype(np.float32) * w + 0.5).astype(np.uint8)


def masks(name: str, frames: np.ndarray) -> dict:
    """Маски тела (кожа тела + одежда, без лица и волос) 360×640 на кадры горячих отрезков; кэш masks_<name>.npz."""
    path = WORK / f"masks_{name}.npz"
    if path.exists():
        z = np.load(path)
        return {int(k): z[k] for k in z.files}
    import cv2
    import mediapipe as mp
    seg = mp.tasks.vision.ImageSegmenter.create_from_options(mp.tasks.vision.ImageSegmenterOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(ROOT / "models/mediapipe/selfie_multiclass_256x256.tflite")),
        running_mode=mp.tasks.vision.RunningMode.IMAGE, output_confidence_masks=True, output_category_mask=False))
    sh, sw = frames.shape[1:3]

    def body(crop):
        cm = [m.numpy_view() for m in seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop))).confidence_masks]
        return np.clip(np.clip(cm[2] + cm[4] + cm[5], 0, 1) - 1.2 * np.clip(cm[1] + cm[3], 0, 1), 0, 1)

    keep = {}
    for t0, t1, box in SRC[name]["hot"]:
        for j in range(int(t0 * SFPS), min(len(frames), int(t1 * SFPS) + 1)):
            fr, full = frames[j], np.zeros((sh, sw), np.float32)
            if box:
                x0, y0, x1, y1 = box
                s = max(x1 - x0, y1 - y0)
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                a0, b0 = int(max(0, cx - s / 2)), int(max(0, cy - s / 2))
                a1, b1 = int(min(sw, cx + s / 2)), int(min(sh, cy + s / 2))
                full[b0:b1, a0:a1] = cv2.resize(body(fr[b0:b1, a0:a1]), (a1 - a0, b1 - b0))
                lim = np.zeros_like(full)
                lim[max(0, y0 - 40):y1 + 40, max(0, x0 - 40):x1 + 40] = 1
                full *= cv2.GaussianBlur(lim, (0, 0), 25)
            else:
                for y0 in sorted({0, (sh - sw) // 2, sh - sw}):          # три квадрата сверху вниз
                    full[y0:y0 + sw] = np.maximum(full[y0:y0 + sw], cv2.resize(body(fr[y0:y0 + sw]), (sw, sw)))
            keep[str(j)] = (cv2.resize(full, (360, 640), interpolation=cv2.INTER_AREA) * 255).astype(np.uint8)
    np.savez_compressed(path, **keep)
    return {int(k): z for k, z in keep.items()}


def params(name: str, vid: int) -> dict:
    rng = np.random.default_rng(abs(hash((name, vid))) % (2 ** 32) if False else (sum(map(ord, name)) * 1000 + vid))
    base = float(rng.uniform(1.0, 1.18))
    zs = []
    for i, _ in enumerate(SRC[name]["vars"][vid]["segs"]):
        z0 = min(1.3, base + (0.08 if (i + vid) % 2 else 0.0))
        z1 = min(1.3, z0 + float(rng.uniform(-0.03, 0.05)))
        cs = [(float(rng.uniform(-0.5, 0.5)) * (1 - 1 / z), float(rng.uniform(-0.7, 0.1)) * (1 - 1 / z)) for z in (z0, z1)]
        zs.append((z0, z1, cs[0], cs[1]))
    grade = dict(b=float(rng.uniform(-0.025, 0.025)), c=float(rng.uniform(0.95, 1.07)),
                 s=float(rng.uniform(0.88, 1.1)), w=float(rng.uniform(-0.03, 0.03)))
    return dict(zs=zs, grade=grade)


def build_audio(name: str, dest: Path, segs, dur: float) -> None:
    ins, fc = [], []
    for i, (a, b, au) in enumerate(segs):
        src = WORK / "sep" / "htdemucs" / name / "no_vocals.wav" if au == "m" else WORK / f"{name}.wav"
        ins += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src)]
        fc.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.03,"
                  f"afade=t=out:st={b - a - 0.04:.3f}:d=0.04,asetpts=PTS-STARTPTS[a{i}];")
    n = len(segs)
    fc.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,apad=pad_dur={B.CTA_D},"
              f"atrim=0:{dur + B.CTA_D + 0.2:.3f},afade=t=out:st={dur + B.CTA_D - 0.6:.3f}:d=0.6,"
              f"loudnorm=I=-14:TP=-1.5:LRA=9[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", "".join(fc), "-map", "[out]",
                    "-ar", "48000", str(dest)], check=True)


def render(name: str, vid: int, frames: np.ndarray, MK: dict, DUP: set):
    S, spec, P = SRC[name], SRC[name]["vars"][vid], params(name, vid)
    off = SOFF[name]
    mirror, c2 = vid in (2, 4, 7, 9), (SLIMES[(vid // 3 + off) % len(SLIMES)] if vid in (3, 6, 9) else None)
    segs = spec["segs"]
    tl, dur = X.timeline(segs)
    total = dur + B.CTA_D
    assert total <= 30.05, (name, vid, total)
    n_out = int(round(total * FPS))
    dest = OUT / f"2132_{name}_{vid:02d}.mp4"
    aud = OUT / f"_a_{name}{vid:02d}.wav"
    build_audio(name, aud, segs, dur)
    hf = HF[(vid - 1 + off) % 10]
    sf, spx, sy = (X.SUBSTYLE_C2[(vid + off) % 3] if c2 else X.SUBSTYLE[(vid + off) % 5])
    fsub = ImageFont.truetype(str(X.FN[sf]), spx)
    lays = []
    for s0, a, b, au in tl:
        if au != "f":
            continue
        for x0, x1, s in S["subs"]:
            o0, o1 = max(x0, a), min(x1, b)
            if o1 - o0 >= 0.5:
                lays.append(B.Layer(X.T(B.balance(s, fsub, 740), X.FN[sf], spx), sy, s0 + o0 - a, s0 + o1 - a))
    hy = 276 if c2 else 360
    if spec["hook"]:
        L = spec["hook"]
        lays.append(B.Layer(X.T(L, X.FN[hf], X.fit(L, X.FN[hf], 50 if c2 else 70)), hy, 0.0,
                            min(2.8, tl[1][0] if len(tl) > 1 else 2.8), fade=0.15))
    trs = spec["trans"] or []
    if trs and isinstance(trs[0], int):
        trs = [trs]
    for i, s in trs:
        tf = "serif" if hf in ("serif", "interB", "ttB") else hf
        lays.append(B.Layer(X.T([s], X.FN[tf], X.fit([s], X.FN[tf], 60 if c2 else 84)), hy, tl[i][0],
                            min(tl[i][0] + 2.3, dur), fade=0.2))
    cl = spec["cta"] or CTA.get(vid, CTA[1])
    cta = B.Layer(X.T(cl, X.FN[hf], X.fit(cl, X.FN[hf], 116)), 960 if c2 else 880, dur, total + 1, fade=0.25)
    slime = None
    if c2:
        slime = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-stream_loop", "-1", "-i", str(X.SLIMES / f"{c2}.mp4"),
                                  "-vf", f"fps={FPS},scale={W}:-2,crop={W}:{H - X.TOP}:0:(ih-{H - X.TOP})/2",
                                  "-frames:v", str(n_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", str(aud), "-map", "0:v", "-map", "1:a",
                            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "10M",
                            "-bufsize", "20M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-metadata:s:v:0", "handler_name=",
                            "-metadata:s:a:0", "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)],
                           stdin=subprocess.PIPE)
    # кадры исходника — целым шагом +1 на кадр ролика (round(ts*30) с «.5» и банковским округлением давал повтор
    # через кадр — 10.12 ловил bad_frames на кусках с 21.95 / 38.25 / 6.05)
    import math
    n_main = sum(1 for k in range(n_out) if k / FPS < dur)
    ks = [math.ceil(x[0] * FPS - 1e-6) for x in tl] + [n_main]
    j0 = [int(math.floor(x[1] * SFPS + 0.5 + 1e-6)) for x in tl]
    jmax = [min(len(frames) - 1, int(math.floor(x[2] * SFPS + 1e-6))) for x in tl]
    last, plan = None, []
    for k in range(n_out):
        t = k / FPS
        j, zz = -1, None
        if k < n_main:
            si = max(i for i in range(len(tl)) if ks[i] <= k)
            j = min(jmax[si], j0[si] + k - ks[si])
            fr = B.up(src_frame(frames, j, DUP))
            if j in MK:
                m = B.body_soft(MK[j])
                fr = fr * (1 - m) + B.frosted_body(fr, m) * m
            fr = X.grade_t(fr, P["grade"])
            zz = X.zoom_at(P, si, (k - ks[si]) / max(1, ks[si + 1] - ks[si]))
            if zz[0] > 1.001 or mirror:
                fr = F.grid_sample(fr[None], X.grid(H, W, *zz, mirror, fr.dtype), mode="bilinear",
                                   padding_mode="border", align_corners=False)[0]
            last = fr.clone()
        else:
            fr = last * (1 - 0.5 * min(1.0, (t - dur) / 0.3 + 1 / 9))     # первый кадр концовки уже темнее — не «повтор»
        if c2:
            bot = torch.from_numpy(np.frombuffer(slime.stdout.read(W * (H - X.TOP) * 3), np.uint8)
                                   .reshape(H - X.TOP, W, 3).copy()).to(DEV).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([fr[:, X.Y0:X.Y0 + X.TOP, :], bot], 1)
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        cta.draw(fr, t)
        plan.append((j, rows, zz))
        enc.stdin.write((fr * 255 + 0.5).clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy().tobytes())
        if k % 150 == 0:
            X.progress(f"сборка {dest.name}", k, n_out)
    enc.stdin.close()
    enc.wait()
    if slime:
        slime.kill()
    aud.unlink(missing_ok=True)
    return dest, plan, P, mirror, bool(c2)


def check_out(dest: Path, ref: torch.Tensor, plan, MK: dict, mirror: bool, c2: bool) -> list[str]:
    """Покадровая сверка через тот же цвет/зум/зеркало: свой кадр ближе соседних ±3 вне размытого тела и текста + bad_frames."""
    from core import gpu_ffmpeg as G
    sw, sh, f = 108, 192, 10
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", f"scale={sw}:{sh}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    out = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, sh, sw).copy()).to(DEV).float()
    errs = [] if len(out) == len(plan) else [f"кадров {len(out)} / план {len(plan)}"]
    for k, (j, rows, zz) in enumerate(plan[:len(out)]):
        if j < 0:
            continue
        g = X.grid(sh, sw, *zz, mirror, torch.float32)
        m = torch.ones(sh, sw, device=DEV)
        if j in MK:
            mm = torch.from_numpy(MK[j]).to(DEV).float()[None, None] / 255
            mm = F.grid_sample(mm, g, mode="bilinear", padding_mode="zeros", align_corners=False)
            mm = F.max_pool2d(mm, 9, stride=1, padding=4)[0, 0]
            if c2:
                mm = torch.cat([mm[X.Y0 // f:(X.Y0 + X.TOP) // f], torch.zeros(sh - X.TOP // f, sw, device=DEV)])
            m = m * (mm < 0.03)
        for a, b in rows:
            m[max(0, a // f - 1):b // f + 1] = 0
        if c2:
            m[X.TOP // f - 1:] = 0
        if m.sum() < 400:
            continue
        jj = list(range(max(0, j - 3), min(len(ref), j + 4)))
        e = F.grid_sample(ref[jj].float()[:, None], g.expand(len(jj), -1, -1, -1), mode="bilinear",
                          padding_mode="border", align_corners=False)[:, 0]
        if c2:
            e = torch.cat([e[:, X.Y0 // f:(X.Y0 + X.TOP) // f], torch.zeros(len(jj), sh - X.TOP // f, sw, device=DEV)], 1)
        d = ((out[k][None] - e).abs() * m).sum((1, 2)) / m.sum()
        near = dict(zip(jj, d.tolist()))
        best = min(near.values())
        if near[j] > 14 or (near[j] > 3 and near[j] > 1.6 * best + 0.5):
            errs.append(f"кадр {k}: свой {j} {near[j]:.1f}, лучший {min(near, key=near.get)} {best:.1f}")
    bad = G.bad_frames(dest)
    return errs + ([f"bad_frames {bad[:10]}"] if bad else [])


def main() -> int:
    name = sys.argv[1]
    ids = [int(a) for a in sys.argv[2:] if a.isdigit()] or list(SRC[name]["vars"])
    OUT.mkdir(parents=True, exist_ok=True)
    X.progress(f"{name}: распаковка + маски тела", 0, len(ids))
    frames = decode(name)
    MK = masks(name, frames) if SRC[name]["hot"] else {}
    DUP = dups(frames)
    print(name, "кадров", len(frames), "масок", len(MK), "повторов в прокси", len(DUP), flush=True)
    bad = 0
    for n, vid in enumerate(ids):
        with torch.no_grad():
            p, plan, P, mirror, c2 = render(name, vid, frames, MK, DUP)
            X.progress(f"проверка {p.name}", n, len(ids))
            errs = check_out(p, X.ref_gray(frames, P["grade"]), plan, MK, mirror, c2)
        torch.cuda.empty_cache()
        bad += bool(errs)
        print("ok" if not errs else "БРАК", p.name, f"{len(plan) / FPS:.1f}s", errs[:8], flush=True)
    X.progress("готово", len(ids), len(ids))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
