#!/usr/bin/env python3
"""
Skinive 2000 (20.11): 4 хита → по 250 YT + 250 TT. Исходников нет (стоки и генерация — нет), поэтому новые ролики
строятся из ЖИВЫХ записей, но отличаются по смыслу кадра (другая композиция), а не только по пикселям
(docs: memory reference-copy-detection — платформы узнают копию через кроп/цвет/зеркало).

Семейства (хиты): A «подруга и фото» (TT 1635), B «POV: родинка странная» (YT 1454), C «врач только в марте» (YT 1463).
Шаблоны кадра:
  hit   — как хит: начало на весь экран → App Store → фото → скан → результат (раскладка skinive2/10);
  split — сверху всё время лицо креаторши (реакция), снизу — родинка → приложение;
  pip   — родинка → приложение на весь экран + круглое «окошко» с реакцией креаторши;
  reply — наклейка TikTok «Antwort auf …» с вопросом сверху + ролик (ответ на комментарий).
Основа (родинка/лицо → экраны приложения, волны света, звук хита) — машинерия build_skinive10 (render), подписи,
окошко, сплит и наклейка — накладываются сверху своим проходом.

  python build_skinive2000.py --test        → output/_work/skinive2000/test
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_skinive10 as S10  # noqa: E402
import build_skinive2 as S2  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "skinive2000"
FCLIPS = WORK / "clips"                                  # fr_IMG_xxxx.mp4 — реакции (1080×1920 30 к/с, HLG → SDR)
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"

_orig_clip = S10.clip


def clip(name: str) -> Path:
    if name.startswith("J:"):                              # склейка этого ролика (на диске машины)
        return Path(name[2:])
    p = FCLIPS / f"{name}.mp4"
    if p.exists():
        return p
    for p in (WORK / "joined" / f"{name}.mp4", ROOT / "downloads" / "skinive3" / "proxy" / f"{name}.mp4"):
        if p.exists():
            return p
    return _orig_clip(name)


S10.clip = clip

# подпись основы — прозрачная: подписи, наклейки и окошки кладём своим проходом (resolve: S10.prepare раскладывает
# экраны приложения под зарезервированную высоту подписи)
RESERVE: dict[str, int] = {}


def _caption_reserved(lines, k, top, dest):
    h = RESERVE.get("h", 300)
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(dest)
    return top, top + h


S10.caption_png = _caption_reserved

# ---------------- тексты (хит — первым; остальное — та же мысль другими словами) ----------------
CAP_A = [
    ["meine freundin wollte", "nur ein süßes selfie machen.", "dann hat sie", "auf ihr muttermal gezoomt",
     "und das selfie war erstmal egal 😅"],
    ["wir wollten das beste selfie", "von meiner freundin aussuchen.", "jetzt haben wir 14 screenshots",
     "von ihrem muttermal 😭"],
    ["meine freundin:", "„welches selfie soll ich posten?“", "fünf minuten später", "checken wir ihr muttermal",
     "bei Skinive 💀"],
]
CAP_B = [
    ["POV: du merkst, dass dein muttermal", "irgendwie komisch aussieht,", "lädst es bei Skinive hoch",
     "und siehst DAS 👇"],
    ["POV: dein muttermal sieht heute", "irgendwie anders aus", "und du willst nicht", "bis zum termin warten 👇"],
]
STAGES_C = [  # (с какой доли начала — по шагам ролика), текст
    ["POV: du merkst, dass dein muttermal", "irgendwie komisch aussieht 👀"],
    ["du rufst beim hautarzt an"],
    ["nächster termin: MÄRZ 😑"],
    ["du scannst es mit Skinive", "und siehst DAS 👇"],
]
REPLY = {"B": ("mia.lnx", "ist das normal?? 😳"), "A": ("jule.hmm", "wie checkt ihr eure muttermale? 👀")}
ER_Q = ["wann hast du zuletzt nachgeschaut? 👇", "checkst du deine muttermale? 👇", "wem geht's auch so? 🙃"]


def cap_png(lines: list[str], px: int, top: int) -> tuple[Image.Image, tuple]:
    """Белый текст хита с ровной чёрной обводкой; кегль уменьшается, пока строки не влезут в 760 px и в зону."""
    while True:
        im = S2.outline_text(lines, px, top)
        bb = im.getbbox()
        if bb and bb[2] - bb[0] <= 780 and not check_box(W, H, bb):
            return im, bb
        px -= 2
        if px < 30:
            raise SystemExit(f"подпись не влезает: {lines}")


def reply_png(user: str, text: str, top: int) -> tuple[Image.Image, tuple]:
    """Наклейка ответа на комментарий как в TikTok: белая плашка, слева кружок-аватар, «Antwort auf @…» и сам вопрос."""
    f1 = ImageFont.truetype(str(FONTS / "TikTokSans12pt-Medium.ttf"), 30)
    f2 = ImageFont.truetype(str(FONTS / "TikTokSans12pt-Bold.ttf"), 40)
    head = f"Antwort auf den Kommentar von @{user}"
    runs = [(k, c) for k, c in S2.A._tokenize_runs(text) if c]
    t2 = sum(44 * 1.08 if k == "emoji" else f2.getlength(c) for k, c in runs)
    while t2 > 760 - 112 - 36 and f2.size > 30:            # длинный вопрос — кегль меньше, чтобы влез в плашку
        f2 = ImageFont.truetype(str(FONTS / "TikTokSans12pt-Bold.ttf"), f2.size - 2)
        t2 = sum(44 * 1.08 if k == "emoji" else f2.getlength(c) for k, c in runs)
    bw, bh = int(min(760, max(f1.getlength(head), t2) + 112 + 36)), 150
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x0 = (W - bw) // 2
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 4, top + 8, x0 + bw + 4, top + bh + 8), 26, fill=(0, 0, 0, 70))
    from PIL import ImageFilter
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, top, x0 + bw, top + bh), 26, fill=(255, 255, 255, 255))
    d.ellipse((x0 + 22, top + 40, x0 + 92, top + 110), fill=(225, 214, 206, 255))
    d.text((x0 + 112, top + 50), head, font=f1, anchor="ls", fill=(128, 128, 128, 255))
    S2_A = S2.A
    e_px = 44
    cx, base = x0 + 112, top + 112
    for k, c in S2_A._tokenize_runs(text):
        if not c:
            continue
        if k == "emoji":
            e = S2_A._apple_emoji_rgba(c, e_px)
            if e is not None:
                img.alpha_composite(e, (int(cx), int(base - e_px * 0.84)))
            cx += e_px * 1.08
        else:
            d.text((cx, base), c, font=f2, anchor="ls", fill=(20, 20, 20, 255))
            cx += f2.getlength(c)
    bb = (x0, top, x0 + bw, top + bh)
    assert not check_box(W, H, bb), check_box(W, H, bb)
    return img, bb


# ---------------- лицо в кадре (для сплита и окошка) ----------------
_FACE: dict[str, tuple[float, float, float]] = {}


_FT: dict | None = None


def face_box(name: str, t: float) -> tuple[float, float, float]:
    """Центр лица (доли кадра) и его высота — по таблице face_table.json (шаг 0.2 с, заранее), иначе MediaPipe."""
    global _FT
    if _FT is None:
        import json as _json
        ft = WORK / "face_table.json"
        _FT = _json.loads(ft.read_text(encoding="utf-8")) if ft.exists() else {}
    if name in _FT and _FT[name]:
        arr = _FT[name]
        i = min(len(arr) - 1, max(0, round(t / 0.2)))
        for d in (0, 1, -1, 2, -2, 3, -3):              # 20.11: в этот миг лица нет — ближайшее в таблице за ±0.6 с
            if 0 <= i + d < len(arr) and arr[i + d] is not None:
                return tuple(arr[i + d])
    if (name, round(t, 1)) in _FACE:
        return _FACE[(name, round(t, 1))]
    try:
        import mediapipe as mp
    except ImportError:                                 # ноутбук (нет MediaPipe): как «лицо не найдено»
        return (0.5, 0.42, 0.25)
    import numpy as np
    src = MATTE / f"{name}_fg.mp4" if (MATTE / f"{name}_fg.mp4").exists() else clip(name)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
    opts = mp.tasks.vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(
        model_asset_path=str(ROOT / "models" / "face_landmarker.task")), num_faces=1)
    with mp.tasks.vision.FaceLandmarker.create_from_options(opts) as lm:
        r = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(a)))
    if not r.face_landmarks:
        out = (0.5, 0.42, 0.25)
    else:
        xs = [p.x for p in r.face_landmarks[0]]
        ys = [p.y for p in r.face_landmarks[0]]
        out = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(ys) - min(ys))
    _FACE[(name, round(t, 1))] = out
    return out


def joined(name: str, parts: list[tuple[str, float, float]]) -> str:
    """Склейка кусков записей в одно «начало» (лицо → рука), 1080×1920 30 к/с — для render как один исходник."""
    out = WORK / "joined" / f"{name}.mp4"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        ins, fc = [], ""
        for i, (src, t0, ln) in enumerate(parts):
            ins += ["-ss", f"{t0:.3f}", "-t", f"{ln + 0.2:.3f}", "-i", str(clip(src))]
            fc += (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                   f"trim=end_frame={round(ln * FPS)},setpts=PTS-STARTPTS[v{i}];")
        fc += "".join(f"[v{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v]"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]",
                        "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "15", "-an",
                        str(out)], check=True)
    return name


# ---------------- основа (render из skinive10) ----------------
def base(dest: Path, keep: Path, intro: dict, end: str, rng: random.Random, reserve: int, cap_top: int = 214,
         xj: float | None = None, app_scale: float | None = None) -> dict:
    """Начало (intro: src, t, len, z, fx, fy, mirror) → App Store → фото → скан → результат. Подпись прозрачная,
    экраны встают под reserve px от cap_top."""
    S10.PROJ[90] = dict(spans=[(intro["src"], 0.0, 10.0)], texts=[["x"]],
                        zoom=(1.0, 1.0), oy=(0.5, 0.5))
    c = S10.candidate(rng, 90, 0)
    c["intro"] = dict(c["intro"], **intro)
    c["end"] = end
    if end == "gauge":
        c["scale"] = min(c["scale"], 0.64)                # шкала выше результата — экран меньше, чтобы влез под текст
        g0, g1 = S10.SW.GAUGE
        c["r_len"] = round((g1 - g0) / 2, 3)
    c["cap_top"] = cap_top
    if reserve > 340:                                     # высокий текст/наклейка сверху — экран меньше
        c["scale"] = min(c["scale"], 0.62)
    if xj is not None:
        c["xj"] = xj
    if app_scale:
        c["scale"] = app_scale
        c["yj"] = 0.0
    RESERVE["h"] = reserve
    keep.mkdir(parents=True, exist_ok=True)
    pp = S10.render(c, dest, keep)
    pp["c"] = c
    return pp


def times(pp: dict) -> list[float]:
    """Границы шагов ролика (с): начало, стор, фото, обработка, результат."""
    t, out = 0.0, [0.0]
    for p in pp["pieces"]:
        t += p["n"] / FPS
        out.append(round(t, 3))
    return out


MATTE = WORK / "matte"                                   # <имя>_fg.mp4 + <имя>_a.mp4 (matte.py, Robust Video Matting)


def compose(base_mp4: Path, dest: Path, keep: Path, layers: list[tuple[Image.Image, float, float]],
            split: dict | None = None, pip: dict | None = None, cut: dict | None = None, nf: int | None = None) -> None:
    """Сверху основы: PNG-слои с временем показа; split — верх лицо (face src, t0), низ — основа (область экранов);
    pip — круглое окошко с лицом. Звук — основы."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(base_mp4)], capture_output=True, text=True).stdout)
    ins = G.gpu_input(base_mp4) if G._hw.nvidia() else ["-i", str(base_mp4)]
    fc = ""
    cur = "0:v"
    k = 1
    if split:
        fx, fy, fh = face_box(split["src"], split["t0"] + 1.0)
        ch = 960
        cw = W
        zoom = split.get("zoom", 1.15)
        sw, sh = round(cw / zoom / 2) * 2, round(ch / zoom / 2) * 2
        sx = int(min(max(0, fx * W - sw / 2), W - sw)) // 2 * 2
        sy = int(min(max(0, fy * H - sh * 0.45), H - sh)) // 2 * 2
        ins += ["-ss", f"{split['t0']:.3f}", "-t", f"{dur + 0.3:.3f}", "-i", str(clip(split["src"]))]
        top_y, scr_h = split["scr"]
        fc += (f"[{k}:v]fps={FPS},crop={sw}:{sh}:{sx}:{sy},scale={W}:{ch},setsar=1,"
               f"tpad=stop_mode=clone:stop=60,trim=end_frame={round(dur * FPS)},setpts=PTS-STARTPTS[ft];"
               f"[0:v]crop={W}:{scr_h}:0:{top_y},scale=-2:{ch - 20},pad={W}:{ch}:(ow-iw)/2:10:color=0xF1F3FA,"
               f"setsar=1[fb];[ft][fb]vstack[sv];")
        cur, k = "sv", k + 1
    if pip:
        fx, fy, fh = face_box(pip["src"], pip["t0"] + 1.0)
        side = int(min(W, fh * H * 1.9)) // 2 * 2
        sx = int(min(max(0, fx * W - side / 2), W - side)) // 2 * 2
        sy = int(min(max(0, fy * H - side * 0.5), H - side)) // 2 * 2
        d = pip.get("d", 400)
        mask = keep / "circle.png"
        m = Image.new("L", (d, d), 0)
        ImageDraw.Draw(m).ellipse((0, 0, d - 1, d - 1), fill=255)
        m.save(mask)
        ring = keep / "ring.png"
        r = Image.new("RGBA", (d + 16, d + 16), (0, 0, 0, 0))
        ImageDraw.Draw(r).ellipse((0, 0, d + 15, d + 15), outline=(255, 255, 255, 255), width=8)
        r.save(ring)
        ins += ["-ss", f"{pip['t0']:.3f}", "-t", f"{dur + 0.3:.3f}", "-i", str(clip(pip["src"])),
                "-loop", "1", "-t", f"{dur:.3f}", "-i", str(mask), "-loop", "1", "-t", f"{dur:.3f}", "-i", str(ring)]
        x, y = pip.get("x", 150), pip.get("y", 1100)
        fc += (f"[{k}:v]fps={FPS},crop={side}:{side}:{sx}:{sy},scale={d}:{d},setsar=1,tpad=stop_mode=clone:stop=60,"
               f"trim=end_frame={round(dur * FPS)},setpts=PTS-STARTPTS,format=rgba[pf];[{k + 1}:v]format=gray,"
               f"scale={d}:{d}[pm];[pf][pm]alphamerge[pc];[{cur}][pc]overlay={x}:{y}:shortest=1[p1];"
               f"[p1][{k + 2}:v]overlay={x - 8}:{y - 8}:shortest=1[p2];")
        cur, k = "p2", k + 3
    if cut:                                               # куски реакции подряд до конца ролика (без остановки)
        segs, n_have = [], 0.0
        while dur + 0.1 - n_have > 0.05:                 # 20.11: остаток ≤ 0.05 с крутил вечно
            for nm, t0, ln in cut["segs"]:
                ln = min(ln, dur + 0.1 - n_have)
                if ln <= 0.05:
                    break
                segs.append((nm, t0, ln))
                n_have += ln
        # 20.11: лицо в разных кусках в разном месте (креаторша двигается) → место слоя считается на каждый кусок,
        # размер — по высоте лица (лицо ~300 px), центр лица x≈780 (левее колонки кнопок TikTok, x>940), y≈1320
        boxes = [face_box(nm, t0 + min(1.0, ln / 2)) for nm, t0, ln in segs]
        fh_med = sorted(b_[2] for b_ in boxes)[len(boxes) // 2]
        sc = cut.get("s") or min(0.62, max(0.42, 300 / max(1.0, fh_med * H)))
        cw, chh = round(W * sc / 2) * 2, round(H * sc / 2) * 2
        fgs, als = "", ""
        gpu = G._hw.nvidia()
        for j, (nm, t0, ln) in enumerate(segs):
            for suf in ("fg", "a"):
                src = MATTE / f"{nm}_{suf}.mp4"
                ins += ["-ss", f"{t0:.3f}", "-t", f"{ln + 0.2:.3f}",
                        *(G.gpu_input(src, resize=(cw, chh)) if gpu else ["-i", str(src)])]
            sz = "" if gpu else f"scale={cw}:{chh},"
            nfs = round(ln * FPS)                       # 20.11: было nf — затирало число кадров ролика (обрыв вывода)
            fc += (f"[{k}:v]fps={FPS},{sz}trim=end_frame={nfs},setpts=PTS-STARTPTS,format=rgb24[cf{j}];"
                   f"[{k + 1}:v]fps={FPS},{sz}trim=end_frame={nfs},setpts=PTS-STARTPTS,format=gray[ca{j}];")
            fgs += f"[cf{j}]"
            als += f"[ca{j}]"
            k += 2
        xs, ys, t_acc, bounds = [], [], 0.0, []
        for (nm, t0, ln), (ffx, ffy, _) in zip(segs, boxes):
            xs.append(int(min(max(cut.get("fx", 780) - ffx * cw, W - cw - 40), W - cw * 0.35)) // 2 * 2)
            ys.append(int(max(cut.get("fy", 1320) - ffy * chh, H - chh)) // 2 * 2)
            t_acc += ln
            bounds.append(t_acc)
        def piecewise(vals):
            e = str(vals[-1])
            for tb, v in zip(reversed(bounds[:-1]), reversed(vals[:-1])):
                e = f"if(lt(t,{tb:.3f}),{v},{e})"
            return e
        x, y = f"'{piecewise(xs)}'", f"'{piecewise(ys)}'"
        flip = ",hflip" if cut.get("mirror") else ""
        fc += (f"{fgs}concat=n={len(segs)}:v=1:a=0{flip}[cfa];{als}concat=n={len(segs)}:v=1:a=0{flip}[caa];"
               f"[cfa]null[cfs];[caa]null[cas];[cfs][cas]alphamerge[cut];"
               f"[{cur}][cut]overlay={x}:{y}:shortest=1[cu];")   # уменьшение ДО alphamerge — в ~4 раза дешевле
        cur = "cu"
    for i, (img, a, b) in enumerate(layers):
        p = keep / f"layer_{i}.png"
        bb = img.getbbox()
        img.crop(bb).save(p)
        ins += ["-loop", "1", "-t", f"{dur + 0.5:.3f}", "-i", str(p)]
        fc += f"[{cur}][{k}:v]overlay={bb[0]}:{bb[1]}:enable='between(t,{a:.3f},{b:.3f})':eof_action=repeat[c{i}];"
        cur, k = f"c{i}", k + 1
    fc += f"[{cur}]format=yuv420p[v]"
    nf = nf or round(dur * FPS)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "0:a",
                    "-t", f"{(nf - 0.25) / FPS:.4f}", "-r", str(FPS), *G.NVENC, "-c:a", "copy", *G.CLEAN, str(dest)],
                   check=True)                            # -frames:v с вырезом обрывал вывод (20.11) — только -t


def test() -> None:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20001)
    jobs = []

    # 1. A · hit: брюнетка позирует на фронталку (её «селфи») + текст хита
    def a_hit():
        keep = out / "_a_hit"
        pp = base(keep / "base.mp4", keep, dict(src="fr_IMG_5724", t=0.6, len=3.0, z=1.0, fx=0.5, fy=0.5,
                                                 mirror=False), "erg", rng, reserve=330)
        im, bb = cap_png(CAP_A[0], 50, 214)
        compose(keep / "base.mp4", out / "T1_A_hit_selfie.mp4", keep, [(im, 0, 99)])
    jobs.append(a_hit)

    # 2. A · split: сверху всё время брюнетка (селфи/реакция), снизу родинка на плече → приложение
    def a_split():
        keep = out / "_a_split"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6991", t=2.4, len=2.6, z=1.2, fx=0.5, fy=0.5,
                                                 mirror=False), "erg", rng, reserve=40, cap_top=230)
        top = pp["pieces"][1]["pos"][1]
        scr = (top, round(H * pp["c"]["scale"] / 2) * 2)
        im, bb = cap_png(CAP_A[1], 46, 214)
        compose(keep / "base.mp4", out / "T2_A_split.mp4", keep, [(im, 0, 99)],
                split=dict(src="fr_IMG_5728", t0=0.3, scr=scr, zoom=1.1))
    jobs.append(a_split)

    # 3. B · pip: родинка → приложение на весь экран + окошко: девушка с пучком в шоке
    def b_pip():
        keep = out / "_b_pip"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6984", t=1.5, len=3.0, z=1.15, fx=0.5, fy=0.5,
                                                 mirror=False), "gauge", rng, reserve=300)
        im, bb = cap_png(CAP_B[0], 50, 214)
        compose(keep / "base.mp4", out / "T3_B_pip.mp4", keep, [(im, 0, 99)],
                pip=dict(src="fr_IMG_8077", t0=0.2, d=380, x=150, y=1120))
    jobs.append(b_pip)

    # 4. B · reply: ответ на комментарий «ist das normal?? 😳» → родинка → приложение
    def b_reply():
        keep = out / "_b_reply"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6989", t=3.0, len=3.0, z=1.2, fx=0.5, fy=0.5,
                                                 mirror=False), "erg", rng, reserve=420)
        st, sbb = reply_png(*REPLY["B"], 214)
        im, bb = cap_png(CAP_B[1], 46, sbb[3] + 24)
        compose(keep / "base.mp4", out / "T4_B_reply.mp4", keep, [(st, 0, 99), (im, 0, 99)])
    jobs.append(b_reply)

    # 5. C · hit по шагам: девушка с пучком (лицо) → рука с обведёнными родинками → приложение
    def c_hit():
        keep = out / "_c_hit"
        nm = joined("C_8079_6378", [("fr_IMG_8079", 0.4, 2.3), ("IMG_6378", 1.0, 2.2)])
        pp = base(keep / "base.mp4", keep, dict(src=nm, t=0.0, len=4.5, z=1.0, fx=0.5, fy=0.5, mirror=False),
                  "erg", rng, reserve=200)
        tt = times(pp)
        l1, _ = cap_png(STAGES_C[0], 50, 214)
        l2, _ = cap_png(STAGES_C[1], 54, 214)
        l3, _ = cap_png(STAGES_C[2], 58, 214)
        l4, _ = cap_png(STAGES_C[3], 50, 214)
        compose(keep / "base.mp4", out / "T5_C_hit_stages.mp4", keep,
                [(l1, 0, 2.3), (l2, 2.3, 3.4), (l3, 3.4, tt[1]), (l4, tt[1], 99)])
    jobs.append(c_hit)

    # 6. C · split: сверху брюнетка «ну вот…» (рука у лба) всё время, снизу рука с кружками → приложение, текст по шагам
    def c_split():
        keep = out / "_c_split"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6378", t=1.0, len=3.0, z=1.0, fx=0.5, fy=0.5, mirror=False),
                  "erg", rng, reserve=40, cap_top=230)
        tt = times(pp)
        top = pp["pieces"][1]["pos"][1]
        scr = (top, round(H * pp["c"]["scale"] / 2) * 2)
        l2, _ = cap_png(["POV: dein muttermal sieht komisch aus", "und du rufst beim hautarzt an"], 44, 214)
        l3, _ = cap_png(STAGES_C[2], 56, 214)
        l4, _ = cap_png(STAGES_C[3], 48, 214)
        compose(keep / "base.mp4", out / "T6_C_split.mp4", keep, [(l2, 0, 1.6), (l3, 1.6, tt[1]), (l4, tt[1], 99)],
                split=dict(src="fr_IMG_5723", t0=0.2, scr=scr, zoom=1.1))
    jobs.append(c_split)

    done = {f.stem.split("_")[0] for f in out.glob("T*.mp4")}
    for i, j in enumerate(jobs, 1):
        if f"T{i}" in done:
            continue
        j()
        print("ok", j.__name__, flush=True)


FACE3 = "copy_C9D09E69-1675-4B0B-86B4-24EF5AAF998F"     # девушка из хита 1463 (skinive3), 37 с реакций
SHOCK10 = "copy_77260044-1E87-4860-96A3-E5CA1B202C79"   # шок в кепке (skinive10)
BUN = [("fr_IMG_8077", 0.2, 4.0), ("fr_IMG_8084", 0.3, 4.6), ("fr_IMG_8079", 0.3, 4.8)]
F3 = [(FACE3, 32.0, 3.6), (FACE3, 1.6, 3.0), (FACE3, 13.6, 3.0)]   # 9.3 с — лицо у края кадра, не берём


def test2() -> None:
    """20.11 фидбек: брюнетку не берём; окошко → вырезанная без фона реакция крупно справа снизу на весь ролик;
    добавить UGC skinive (девушка из хита 1463, подруга с селфи в кафе, шок в кепке)."""
    out = WORK / "test2"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20002)
    done = {f.stem.split("_")[0] for f in out.glob("*.mp4")}

    def run(tag, fn):
        if tag not in done:
            fn()
            print("ok", tag, flush=True)

    def b_cut_bun():          # B · родинка → приложение + вырезанная девушка с пучком (шок) справа снизу
        keep = out / "_b_cut_bun"
        base(keep / "base.mp4", keep, dict(src="IMG_6984", t=1.5, len=3.0, z=1.15, fx=0.5, fy=0.5, mirror=False),
             "gauge", rng, reserve=300, xj=-1)
        im, _ = cap_png(CAP_B[0], 50, 214)
        compose(keep / "base.mp4", out / "U1_B_cut_bun.mp4", keep, [(im, 0, 99)], cut=dict(segs=BUN))
    run("U1", b_cut_bun)

    def b_cut_face3():        # B · то же с девушкой из хита 1463 (тревога, рука у лица)
        keep = out / "_b_cut_f3"
        base(keep / "base.mp4", keep, dict(src="IMG_6989", t=3.0, len=3.0, z=1.2, fx=0.5, fy=0.5, mirror=False),
             "erg", rng, reserve=260, xj=-1)
        im, _ = cap_png(CAP_B[1], 48, 214)
        compose(keep / "base.mp4", out / "U2_B_cut_face3.mp4", keep, [(im, 0, 99)], cut=dict(segs=F3, s=0.6))
    run("U2", b_cut_face3)

    def c_hit_face3():        # C · как хит: девушка 1463 (новый момент) → рука с кружками → приложение
        keep = out / "_c_hit_f3"
        nm = joined("C_f3_6378", [(FACE3, 10.6, 2.4), ("IMG_6378", 4.0, 2.2)])
        pp = base(keep / "base.mp4", keep, dict(src=nm, t=0.0, len=4.6, z=1.0, fx=0.5, fy=0.5, mirror=False),
                  "erg", rng, reserve=200)
        tt = times(pp)
        l1, _ = cap_png(STAGES_C[0], 50, 214)
        l2, _ = cap_png(STAGES_C[1], 54, 214)
        l3, _ = cap_png(STAGES_C[2], 58, 214)
        l4, _ = cap_png(STAGES_C[3], 50, 214)
        compose(keep / "base.mp4", out / "U3_C_hit_face3.mp4", keep,
                [(l1, 0, 2.4), (l2, 2.4, 3.5), (l3, 3.5, tt[1]), (l4, tt[1], 99)])
    run("U3", c_hit_face3)

    def c_cut():              # C · рука с кружками → приложение + вырезанная девушка 1463 справа снизу, текст по шагам
        keep = out / "_c_cut"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6378", t=0.6, len=3.4, z=1.0, fx=0.5, fy=0.5, mirror=False),
                  "erg", rng, reserve=200, xj=-1)
        tt = times(pp)
        l1, _ = cap_png(["POV: dein muttermal sieht komisch aus", "und du rufst beim hautarzt an"], 44, 214)
        l3, _ = cap_png(STAGES_C[2], 58, 214)
        l4, _ = cap_png(STAGES_C[3], 50, 214)
        compose(keep / "base.mp4", out / "U4_C_cut_face3.mp4", keep, [(l1, 0, 1.8), (l3, 1.8, tt[1]), (l4, tt[1], 99)],
                cut=dict(segs=[(FACE3, 32.0, 3.6), (FACE3, 5.4, 3.0), (FACE3, 13.6, 3.0)], s=0.6))
    run("U4", c_cut)

    def a_selfie_cut():       # A · подруга делает селфи в кафе (как хит 1635) + вырезанная реакция «я» в кепке
        keep = out / "_a_cut"
        base(keep / "base.mp4", keep, dict(src="IMG_6994", t=8.0, len=3.0, z=1.1, fx=0.5, fy=0.8, mirror=False),
             "erg", rng, reserve=330, xj=-1)
        im, _ = cap_png(CAP_A[0], 48, 214)
        compose(keep / "base.mp4", out / "U5_A_selfie_cut.mp4", keep, [(im, 0, 99)],
                cut=dict(segs=[(SHOCK10, 0.3, 3.4), (SHOCK10, 3.9, 3.4)], s=0.58))
    run("U5", a_selfie_cut)

    def a_reply():            # A · ответ на коммент «wie checkt ihr eure muttermale?» → подруга с селфи → приложение
        keep = out / "_a_reply"
        base(keep / "base.mp4", keep, dict(src="IMG_6994", t=18.4, len=3.0, z=1.1, fx=0.5, fy=0.8, mirror=False),
             "erg", rng, reserve=440)
        st, sbb = reply_png(*REPLY["A"], 214)
        im, _ = cap_png(CAP_A[2], 44, sbb[3] + 24)
        compose(keep / "base.mp4", out / "U6_A_reply.mp4", keep, [(st, 0, 99), (im, 0, 99)])
    run("U6", a_reply)


def test3() -> None:
    """20.11: «человечек может закрыть показ приложения» — экраны меньше и левее, человек ниже и правее, лицо — мимо
    кнопок TikTok; наклейка ответа — текст в плашке."""
    out = WORK / "test3"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20003)
    done = {f.stem.split("_")[0] for f in out.glob("*.mp4")}
    AS = 0.56

    def run(tag, fn):
        if tag not in done:
            fn()
            print("ok", tag, flush=True)

    def v1():
        keep = out / "_v1"
        base(keep / "base.mp4", keep, dict(src="IMG_6984", t=1.5, len=3.0, z=1.15, fx=0.5, fy=0.5, mirror=False),
             "gauge", rng, reserve=300, xj=-1, app_scale=AS)
        im, _ = cap_png(CAP_B[0], 50, 214)
        compose(keep / "base.mp4", out / "V1_B_cut_bun.mp4", keep, [(im, 0, 99)], cut=dict(segs=BUN))
    run("V1", v1)

    def v2():
        keep = out / "_v2"
        base(keep / "base.mp4", keep, dict(src="IMG_6989", t=3.0, len=3.0, z=1.2, fx=0.5, fy=0.5, mirror=False),
             "erg", rng, reserve=260, xj=-1, app_scale=AS)
        im, _ = cap_png(CAP_B[1], 48, 214)
        compose(keep / "base.mp4", out / "V2_B_cut_face3.mp4", keep, [(im, 0, 99)], cut=dict(segs=F3))
    run("V2", v2)

    def v4():
        keep = out / "_v4"
        pp = base(keep / "base.mp4", keep, dict(src="IMG_6378", t=0.6, len=3.4, z=1.0, fx=0.5, fy=0.5, mirror=False),
                  "erg", rng, reserve=200, xj=-1, app_scale=AS)
        tt = times(pp)
        l1, _ = cap_png(["POV: dein muttermal sieht komisch aus", "und du rufst beim hautarzt an"], 44, 214)
        l3, _ = cap_png(STAGES_C[2], 58, 214)
        l4, _ = cap_png(STAGES_C[3], 50, 214)
        compose(keep / "base.mp4", out / "V4_C_cut_face3.mp4", keep, [(l1, 0, 1.8), (l3, 1.8, tt[1]), (l4, tt[1], 99)],
                cut=dict(segs=[(FACE3, 32.0, 3.6), (FACE3, 5.4, 3.0), (FACE3, 13.6, 3.0)]))
    run("V4", v4)

    def v5():
        keep = out / "_v5"
        base(keep / "base.mp4", keep, dict(src="IMG_6994", t=8.0, len=3.0, z=1.1, fx=0.5, fy=0.8, mirror=False),
             "erg", rng, reserve=330, xj=-1, app_scale=AS)
        im, _ = cap_png(CAP_A[0], 48, 214)
        compose(keep / "base.mp4", out / "V5_A_selfie_cut.mp4", keep, [(im, 0, 99)],
                cut=dict(segs=[(SHOCK10, 0.3, 3.4), (SHOCK10, 3.9, 3.4)]))
    run("V5", v5)

    def v6():
        keep = out / "_v6"
        base(keep / "base.mp4", keep, dict(src="IMG_6994", t=18.4, len=3.0, z=1.1, fx=0.5, fy=0.8, mirror=False),
             "erg", rng, reserve=440)
        st, sbb = reply_png(*REPLY["A"], 214)
        im, _ = cap_png(CAP_A[2], 44, sbb[3] + 24)
        compose(keep / "base.mp4", out / "V6_A_reply.mp4", keep, [(st, 0, 99), (im, 0, 99)])
    run("V6", v6)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--test2", action="store_true")
    ap.add_argument("--test3", action="store_true")
    a = ap.parse_args()
    if a.test:
        test()
    if a.test2:
        test2()
    if a.test3:
        test3()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
