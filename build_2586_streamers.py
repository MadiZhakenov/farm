#!/usr/bin/env python3
"""POST-2586 мемы-нарезки стримеров · 30 роликов Instagram · английский.

Карина 28.12: 30 роликов в Instagram на английском (из ТЗ «500 шт тикток»). Юзер: как клипы IShowSpeed, Kai Cenat и
подобных звёзд, без привязки к игре; каждый ролик — свой момент.

Исходники — сборники смешных моментов (YouTube, yt-dlp): звук → whisper (слова со временем, output/_work/2586/asr),
360p → склейки (cuts.json), моменты — output/_work/2586/moments.json (vid, t0, t1, hook). Нужный кусок качается в 1080p
(--download-sections) один раз.

Кадр (как у клип-каналов): чёрный фон, сверху хук (белый, чёрная обводка, по смыслу на строки), в середине клип 16:9
(зум ≤ 1,2), под ним субтитры по 1–3 слова (белые, текущее слово жёлтое не делаем — проще читать), всё в безопасной
зоне 9:16 (x 140–940, y 200–1540). Звук исходника, −14 LUFS.

  python build_2586_streamers.py --dl            скачать куски
  python build_2586_streamers.py --qa [--only k]  собрать всё в output/_work/2586/qa (проверка)
  python build_2586_streamers.py --batch          собрать в output/2586_streamers_IG_30
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

ID = "2586"
W, H, FPS, SR = 1080, 1920, 30, 48000
WORK = ROOT / "output" / "_work" / ID
SEC = ROOT / "downloads" / ID / "sec"
OUT = ROOT / "output" / f"{ID}_streamers_IG_30"
FONT = ROOT / "fonts" / "inter_var" / "Inter-Variable.ttf"
NV = [a if a != "p5" else "p3" for a in G.NVENC]
VW = 1080                                     # ширина клипа в кадре
Z = 1.3                                       # зум клипа (≤ 1,35): люди в комнате крупнее
VH = int(round(VW / 16 * 9 * Z / 2)) * 2      # высота окна клипа после кропа боков
VY = 600                                      # верх окна клипа
HOOK_CY = 450
SUB_CY = VY + VH + 85


def moments() -> list[dict]:
    return json.loads((WORK / "moments.json").read_text(encoding="utf-8"))


def words(vid: str) -> list[dict]:
    return json.loads((WORK / "asr" / f"{vid}.json").read_text(encoding="utf-8"))["words"]


# ------------------------------------------------------------------------------------------- текст
def font(px: int, wght: int = 850) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), px)
    try:
        f.set_variation_by_axes([28, wght])          # оси Inter: оптический размер, жирность
    except Exception:  # noqa: BLE001
        pass
    return f


def text_img(lines: list[str], px: int, cy: int, fill=(255, 255, 255), stroke: int = 6) -> Image.Image:
    f = font(px)
    lh = round(px * 1.2)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = cy - lh * len(lines) // 2 + lh // 2
    for ln in lines:
        d.text((W // 2, y), ln, font=f, fill=fill + (255,), anchor="mm", stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        y += lh
    return im


def fit_lines(lines: list[str], px: int, maxw: int = 780) -> int:
    while px > 34 and max(font(px).getbbox(s)[2] - font(px).getbbox(s)[0] for s in lines) > maxw:
        px -= 2
    return px


def phrases(ws: list[dict], t0: float, t1: float) -> list[tuple[float, float, str]]:
    """Слова клипа → куски по 1–3 слова (разрыв на паузе > 0,3 с), время от начала ролика."""
    sel = [w for w in ws if w["t1"] > t0 + 0.05 and w["t0"] < t1 - 0.05 and re.search(r"[A-Za-z0-9]", w["w"])]
    out, cur = [], []
    for w in sel:
        if cur and (len(cur) >= 3 or w["t0"] - cur[-1]["t1"] > 0.3 or w["t1"] - cur[0]["t0"] > 1.2):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    res = []
    for p in out:
        a = max(t0, p[0]["t0"]) - t0
        b = min(t1, p[-1]["t1"] + 0.15) - t0
        txt = re.sub(r"(\w)\1{3,}", r"\1\1\1", " ".join(w["w"] for w in p).strip())   # «AHHHHHHHHH» → «AHHH»
        txt = re.sub(r"\b(fuck|shit|bitch|nigga|nigger|dick|pussy)(\w*)", lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1) + m.group(2), txt, flags=re.I)
        if b - a >= 0.2:
            res.append((round(a, 3), round(b, 3), txt.upper()))
    for k in range(len(res) - 1):
        if res[k][1] > res[k + 1][0]:
            res[k] = (res[k][0], res[k + 1][0], res[k][2])
    return [r for r in res if r[1] - r[0] >= 0.15]


BLEEP = re.compile(r"^(nigg|niger|fuck|motherf|bitch|pussy)", re.I)


def bleeps(ws: list[dict], t0: float, t1: float) -> list[tuple[float, float]]:
    """Оскорбления и мат в звуке → «пик» (Instagram на английском: слово заглушаем, как клип-каналы)."""
    out = []
    for w in ws:
        if w["t1"] > t0 and w["t0"] < t1 and BLEEP.match(re.sub(r"[^A-Za-z]", "", w["w"])):
            out.append((round(max(0.0, w["t0"] - t0 - 0.03), 3), round(min(t1, w["t1"]) - t0 + 0.03, 3)))
    return out


# ------------------------------------------------------------------------------------------- исходники
def sec_path(m: dict) -> Path:
    return SEC / f"{m['k']:02d}_{m['vid']}_{m['t0']:.0f}_{m['t1']:.0f}.mp4"


def download(m: dict) -> Path:
    dst = sec_path(m)
    if dst.exists():
        return dst
    SEC.mkdir(parents=True, exist_ok=True)
    a, b = max(0.0, m["t0"] - 2), m["t1"] + 2
    tmp = dst.with_name(dst.stem + "_tmp.mp4")
    for fmt in ("bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b",
                "bv*[height<=720]+ba/b[height<=720]"):
        r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", fmt, "--download-sections", f"*{a:.2f}-{b:.2f}",
                            "--force-keyframes-at-cuts", "--merge-output-format", "mp4", "-o", str(tmp),
                            f"https://www.youtube.com/watch?v={m['vid']}"], capture_output=True, text=True)
        if r.returncode == 0 and tmp.exists():
            tmp.rename(dst)
            return dst
    raise RuntimeError(f"{m['vid']}: не скачалось {r.stderr[-300:]}")


def offset(m: dict, sec: Path) -> float:
    """Где в куске начинается t0 (кусок режется по ключевым кадрам ± доли секунды): сверка по звуку с полным аудио."""
    def pcm(f, ss, d):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, ss):.3f}", "-t", f"{d:.3f}", "-i", str(f),
                            "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True)
        return np.frombuffer(r.stdout, np.float32)
    full = ROOT / "downloads" / ID / "aud" / f"{m['vid']}.m4a"
    ref = pcm(full, m["t0"], 4.0)
    x = pcm(sec, 0, 8.0)
    if len(ref) < 8000 or len(x) < len(ref):
        return 2.0 if m["t0"] >= 2 else m["t0"]
    best, bo = -1e9, 0
    for o in range(0, len(x) - len(ref), 8):
        c = float(np.dot(x[o:o + len(ref)], ref))
        if c > best:
            best, bo = c, o
    return bo / 8000


# ------------------------------------------------------------------------------------------- сборка
def lay(name: str, im: Image.Image) -> tuple[Path, int, int]:
    if bad := check_overlay(im):
        raise RuntimeError(f"текст вне безопасной зоны {bad}: {name}")
    d = WORK / "lay"
    d.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = im.getbbox()
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    p = d / f"{name}.png"
    im.crop((x0, y0, x1, y1)).save(p, compress_level=1)
    return p, x0, y0


def src_dups(m: dict) -> set[int]:
    """Повторы кадров в самом исходнике на этом месте (клипы в сборниках бывают 20–25 к/с → 30): кадр k = кадр k−1."""
    L = m["t1"] - m["t0"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m['t0']:.3f}", "-t", f"{L + 0.2:.3f}", "-i",
                          str(HI / f"{m['vid']}.mp4"), "-vf", f"fps={FPS},scale=96:54", "-f", "rawvideo", "-pix_fmt", "gray",
                          "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 54, 96).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    out = {k + 1 for k in range(len(d)) if d[k] < 0.6 * max(0.5, float(np.median(d[max(0, k - 3):k + 4])))}
    # почти-повтор посреди движения (перекодированный дубль с шумом): шаг в разы меньше соседних
    out |= {k + 1 for k in range(1, len(d) - 1) if d[k] < 0.25 * min(d[k - 1], d[k + 1])}
    return out


HI = ROOT / "downloads" / ID / "hi"            # целые ролики 1080p (видео) — куски через --download-sections падают (28.12)
AUD = ROOT / "downloads" / ID / "aud"          # целый звук m4a


def build(m: dict, dest: Path) -> Path:
    L = m["t1"] - m["t0"]
    hook = m["hook"].split("|")
    hp = lay(f"h{m['k']:02d}", text_img(hook, fit_lines(hook, 64), HOOK_CY))
    subs = phrases(words(m["vid"]), m["t0"], m["t1"])
    L_ = [(hp, 0, L)]
    for j, (a, b, t) in enumerate(subs):
        px = fit_lines([t], 58)
        L_.append((lay(f"s{m['k']:02d}_{j:03d}", text_img([t], px, SUB_CY, stroke=5)), a, b))
    z = m.get("z", Z)                                # свой зум: если важное у края кадра (счётчик подписчиков)
    sw = int(round(VW * z / 2)) * 2
    sh = int(round(sw * 9 / 16 / 2)) * 2
    ch = min(VH, sh)
    ins = ["-ss", f"{m['t0']:.3f}", "-t", f"{L + 0.3:.3f}", "-i", str(HI / f"{m['vid']}.mp4"),
           "-ss", f"{m['t0']:.3f}", "-t", f"{L + 0.3:.3f}", "-i", str(AUD / f"{m['vid']}.m4a")]
    for (p, *_), *_ in L_:
        ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L + 0.3:.3f}", "-i", str(p)]
    fc = [f"[0:v]fps={FPS},scale={sw}:{sh}:flags=bicubic,crop={VW}:{ch}:{(sw - VW) // 2}:{(sh - ch) // 2},setsar=1,"
          f"pad={W}:{H}:0:{VY + (VH - ch) // 2 // 2 * 2}:black,format=yuv420p[b0]"]
    cur = "b0"
    for k, ((p, x, y), a, b) in enumerate(L_):
        en = "" if a <= 0 and b >= L else f":enable='between(t,{a:.3f},{b - 0.001:.3f})'"
        fc.append(f"[{cur}][{k + 2}:v]overlay={x}:{y}:shortest=1{en}[o{k}]")
        cur = f"o{k}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    fo = max(0.0, L - 0.25)
    bl = bleeps(words(m["vid"]), m["t0"], m["t1"])
    if bl:
        win = "+".join(f"between(t,{x:.3f},{y:.3f})" for x, y in bl)
        fc.append(f"[1:a]aresample={SR},loudnorm=I=-14:TP=-1.5:LRA=11,aresample={SR},volume=0:enable='{win}'[am]")
        fc.append(f"aevalsrc='0.16*sin(2*PI*1000*t)*gt({win},0)':s={SR}:d={L + 0.3:.3f},aformat=channel_layouts=stereo[bp]")
        fc.append(f"[am]aformat=channel_layouts=stereo[am2];[am2][bp]amix=inputs=2:normalize=0:duration=first,"
                  f"afade=t=out:st={fo:.3f}:d=0.25[a]")
    else:
        fc.append(f"[1:a]aresample={SR},loudnorm=I=-14:TP=-1.5:LRA=11,aresample={SR},afade=t=out:st={fo:.3f}:d=0.25[a]")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                        "-t", f"{L:.3f}", "-r", str(FPS), *NV, "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), *G.CLEAN,
                        str(part)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    bad = G.bad_frames(part)
    if bad:
        sd = src_dups(m)
        bad = [k for k in bad if not any(k + o in sd for o in (-1, 0, 1))]
    if bad:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    lo = subprocess.run(["ffmpeg", "-nostats", "-i", str(part), "-af", "ebur128", "-f", "null", "-"], capture_output=True,
                        text=True).stderr
    li = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", lo)[-1])
    if abs(li + 14) > 0.8:                         # короткий клип: однопроходный loudnorm промахивается → добиваем
        fix = part.with_name(part.stem + "_ln.mp4")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(part), "-map", "0", "-c:v", "copy", "-af",
                            f"volume={-14 - li:.2f}dB,alimiter=limit=0.89:level=false", "-c:a", "aac", "-b:a", "192k",
                            "-ar", str(SR), *G.CLEAN, str(fix)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr[-400:])
        fix.replace(part)
    part.replace(dest)
    return dest


def name(m: dict) -> str:
    return f"{ID}_streamers_ig_{m['k']:02d}_1.mp4"


def run(out: Path, only: list[int] | None = None, jobs: int = 3) -> None:
    ms = [m for m in moments() if not only or m["k"] in only]
    def one(m):
        t = time.time()
        qa, sig = WORK / "qa" / name(m), json.dumps(m, sort_keys=True, ensure_ascii=False)
        try:
            if out != WORK / "qa" and qa.exists() and qa.with_suffix(".json").exists() and \
                    qa.with_suffix(".json").read_text(encoding="utf-8") == sig:
                out.mkdir(parents=True, exist_ok=True)
                shutil.copy2(qa, out / name(m))                 # проверенный ролик из qa — не пересобираем
                return f"{m['k']:02d} ok из qa"
            build(m, out / name(m))
            (out / name(m)).with_suffix(".json").write_text(sig, encoding="utf-8") if out == WORK / "qa" else None
            return f"{m['k']:02d} ok {time.time() - t:.0f} с ({m['t1'] - m['t0']:.1f} с)"
        except Exception as e:  # noqa: BLE001
            return f"{m['k']:02d} ОШИБКА {str(e)[-300:]}"
    with ThreadPoolExecutor(jobs) as ex:
        for s in ex.map(one, ms):
            print(s, flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dl", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--only", type=int, nargs="*")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    if a.dl:
        with ThreadPoolExecutor(4) as ex:
            for m, r in zip(moments(), ex.map(lambda m: str(download(m)), moments())):
                print(m["k"], r)
    if a.qa:
        run(WORK / "qa", a.only, a.jobs)
    if a.batch:
        run(OUT, a.only, a.jobs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
