#!/usr/bin/env python3
"""POST-2585 Inspoy инст — текстволлы на видео Карины (iCloud) + вставка записи экрана Inspoy в конце.

Формула (юзер 23.12, реф instagram.com/reels/DhOGvb6xErn): 7 с.
  0–3 с  — клип A на весь экран, на нём вся история из ТЗ дословно;
  3–7 с  — клип B, текст тот же, снизу появляется окно «запись экрана» Inspoy (не на весь экран): свайп образов на вкладке
           Style → нажатие → Outfit Report. Окно собрано из настоящих скринов приложения.
IG: первая строка сверху (заголовок истории) — на тёмной подложке; TT: без подложки.

  python build_2585.py test [story] [IG|TT]   → output/_work/2585/test/
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.safe_zones import check_overlay  # noqa: E402
from core import gpu_ffmpeg  # noqa: E402

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "2585"
SRC = ROOT / "downloads" / "2585" / "icloud" / "src"
FONTS = ROOT / "assets" / "fonts" / "tiktoksans"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
SCR = [ROOT / "downloads" / "1329" / "inspoy" / f"screen_{i}.webp" for i in (1, 2, 3, 4)]
HAND = ROOT / "downloads" / "inspoy_what" / "px"
REPORT = ROOT / "output" / "inspoy_outfit_report" / "outfit_report_full.png"
T_A, T_B = 3.0, 4.0
DUR = T_A + T_B
TX0, TX1, TY0 = 150, 930, 206                  # рамка текста 9:16 (core/safe_zones: x 140–940, y 200–1540)
PIP_W = 640                                    # окно Inspoy 640×843 (59 % ширины), снизу
WIN_H = 843
DEV = "cuda"


# ---------------------------------------------------------------- ТЗ
def stories() -> list[dict]:
    md = (WORK / "tz.md").read_text(encoding="utf-8").splitlines()
    out, cur = [], None
    for ln in md:
        m = re.match(r"^\*\*(\d+)\\?\.\s*(.+?)\*\*\s*$", ln.strip())
        if m:
            cur = {"n": int(m.group(1)), "title": m.group(2).strip(), "body": []}
            out.append(cur)
        elif cur and ln.strip() and not ln.startswith("###"):
            cur["body"].append(ln.strip())
    return out


# ---------------------------------------------------------------- текст
def font(name: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), px)


def wrap(text: str, f: ImageFont.FreeTypeFont, mw: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        cand = f"{cur} {w}" if cur else w
        if cur and f.getlength(cand) > mw:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    return lines + [cur]


def wrap_even(text: str, f: ImageFont.FreeTypeFont, mw: int) -> list[str]:
    """Тот же перенос, но строки ровные — без одного слова на последней строке."""
    base = wrap(text, f, mw)
    w = mw
    while w > 200 and len(wrap(text, f, w - 10)) == len(base):
        w -= 10
    return wrap(text, f, w)


def text_layer(st: dict, plate: bool, y_max: int = 1530) -> Image.Image:
    """Заголовок (IG — на тёмной подложке) + абзацы истории белым с тонкой чёрной обводкой — по центру кадра, крупно,
    поверх всего ролика и окна Inspoy (Карина 23.12: «текстом прям посередине весь ролик перекрывать», как в рефе)."""
    for px in range(50, 25, -1):
        tpx = round(px * 1.18)
        ft, fb = font("TikTokSans36pt-Bold.otf", tpx), font("TikTokSans16pt-Medium.otf", px)
        pad = 22 if plate else 0
        tl = wrap_even(st["title"], ft, TX1 - TX0 - 2 * pad - 8)
        paras = [wrap(p, fb, TX1 - TX0 - 6) for p in st["body"]]
        lh_t, lh_b, gap = round(tpx * 1.22), round(px * 1.28), round(px * 0.55)
        h = len(tl) * lh_t + 2 * pad + gap * 1.6 + sum(len(p) * lh_b for p in paras) + gap * (len(paras) - 1)
        if h <= y_max - TY0:
            break
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = round((TY0 + y_max) / 2 - h / 2)
    if plate:
        tw = max(ft.getlength(x) for x in tl)
        box = (round(W / 2 - tw / 2 - pad), y, round(W / 2 + tw / 2 + pad), y + len(tl) * lh_t + 2 * pad - 6)
        d.rounded_rectangle(box, radius=22, fill=(12, 12, 14, 205))
        y += pad
    for ln in tl:
        d.text((W / 2, y), ln, font=ft, anchor="ma", fill=(255, 255, 255, 255),
               stroke_width=0 if plate else max(2, round(tpx * 0.05)), stroke_fill=(0, 0, 0, 255))
        y += lh_t
    y += (pad - 6 if plate else 0) + round(gap * 1.6)
    sw = max(2, round(px * 0.06))
    for p in paras:
        for ln in p:
            d.text((W / 2, y), ln, font=fb, anchor="ma", fill=(255, 255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
            y += lh_b
        y += gap
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad}")
    print(f"  текст: {px}px, низ {y} (лимит {y_max})", flush=True)
    return img


# ---------------------------------------------------------------- «запись экрана» Inspoy
def _fit(im: Image.Image) -> np.ndarray:
    w = PIP_W
    return np.asarray(im.convert("RGB").resize((w, round(im.height * w / im.width)), Image.LANCZOS)).astype(np.float32)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


class Screencast:
    """4 с: Style (свайп образов ×2) → нажатие на образ → Outfit Report въезжает справа → прокрутка вниз."""

    def __init__(self, order: tuple[int, ...] = (0, 1, 2)):
        self.s = [_fit(Image.open(SCR[i])) for i in order]
        self.h = self.s[0].shape[0]
        k = PIP_W / 923
        self.band = (round(556 * k), round(1425 * k))             # полоса карточек «Inspiration for You»
        self.pitch = round(756 * k)
        self.rep = _fit(Image.open(REPORT))

    def style(self, i: int, dx: float) -> np.ndarray:
        """экран Style с карточкой i, сдвинутой на dx (0…1 шага) к следующей."""
        fr = self.s[i].copy()
        if dx > 0:
            y0, y1 = self.band
            sh = round(dx * self.pitch)
            a, b = self.s[i][y0:y1], self.s[min(i + 1, 2)][y0:y1]
            band = np.concatenate([a, b], axis=1)[:, sh:sh + PIP_W]
            fr[y0:y1] = band
        return fr

    def frame(self, t: float) -> tuple[np.ndarray, tuple[float, float] | None]:
        tap = None
        if t < 1.3:
            i, dx = 0, ease((t - 0.55) / 0.4)
            if 0.45 <= t < 1.0:
                tap = (0.8 - 0.6 * ease((t - 0.5) / 0.45), 0.52)
            if dx >= 1:
                i, dx = 1, 0
            fr = self.style(i, dx)
        elif t < 2.2:
            i, dx = 1, ease((t - 1.45) / 0.4)
            if 1.35 <= t < 1.9:
                tap = (0.8 - 0.6 * ease((t - 1.4) / 0.45), 0.52)
            if dx >= 1:
                i, dx = 2, 0
            fr = self.style(i, dx)
        else:
            base = self.style(2, 0)
            if 2.2 <= t < 2.42:
                tap = (0.47, 0.47)
            p = ease((t - 2.4) / 0.35)
            scroll = round(ease((t - 3.0) / 0.6) * 0.42 * self.h)
            rep = self.rep[scroll:scroll + self.h]
            fr = base.copy()
            if p > 0:
                off = round((1 - p) * PIP_W)
                sh = round(p * 0.3 * PIP_W)
                fr = np.zeros_like(base)
                fr[:, :PIP_W - sh] = base[:, sh:] * (1 - 0.25 * p)
                fr[:, off:] = rep[:, :PIP_W - off]
        return fr, tap


def rounded_mask(w: int, h: int, r: int) -> np.ndarray:
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=r * 2, fill=255)
    return np.asarray(m.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255


# ---------------------------------------------------------------- сборка
def decode(src: Path, ss: float, dur: float, zoom: float = 1.0, cy: float = 0.5, bri: float = -0.06,
           size: tuple[int, int] = (W, H)) -> np.ndarray:
    """кадры [ss, ss+dur) в size; окно — по высоте ih/zoom, по ширине под пропорции size, по центру x, y по cy."""
    assert zoom <= 1.35, zoom
    ow, oh = size
    ch = f"trunc(ih/{zoom}/2)*2"
    cw = f"trunc(ih/{zoom}*{ow}/{oh}/2)*2"
    crop = f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})*{cy},"
    vf = f"{crop}scale={ow}:{oh}:flags=lanczos,eq=brightness={bri}:saturation=0.95"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-i", str(src), "-t", f"{dur:.3f}", "-vf", vf,
                          "-r", str(FPS), "-fps_mode", "cfr", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    n = round(dur * FPS)
    a = np.frombuffer(raw, np.uint8).reshape(-1, oh, ow, 3)
    assert len(a) >= n, (src, len(a), n)
    return a[:n]


def dim(fr: np.ndarray, target: float = 72.0) -> np.ndarray:
    """светлый клип (стена, окно, день) притемняем до средней яркости ≈ target — белый текст должен читаться везде."""
    m = float(fr[::6, ::8, ::8].mean())
    if m <= target:
        return fr
    k = max(0.5, target / m)
    return (fr.astype(np.float32) * k).astype(np.uint8)


def lufs(path: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])


def fix_loud(path: Path, target: float = -14.0) -> float:
    """короткий ролик: loudnorm за один проход промахивается на ±2 дБ → точная подгонка громкости, видео без перекодирования."""
    lu = lufs(path)
    if -15.0 <= lu <= -13.0:
        return lu
    tmp = path.with_name(path.stem + ".vol.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map", "0", "-c:v", "copy", "-af",
                    f"volume={target - lu:.2f}dB,alimiter=limit=0.89", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    *gpu_ffmpeg.CLEAN, str(tmp)], check=True)
    tmp.replace(path)
    return lufs(path)


def build(st: dict, plat: str, a: tuple[str, float], b: tuple[str, float], music: tuple[str, float], out: Path,
          hand: tuple | None = None, order: tuple[int, ...] = (0, 1, 2)) -> None:
    """0–3 с: клип A, история крупно по центру. 3–7 с: клип B, текст за 0,3 с уменьшается и уезжает наверх, снизу
    выезжает БОЛЬШОЕ окно Inspoy (юзер 23.12: «кадр с инспоем очень маленький… чтобы было видно»): ничего его не закрывает.
    В окне — скринкаст (свайп образов → Outfit Report) или, если hand = (прокси, начало, зум, центр y), видео «Inspoy в руке»
    (Карина: «живее»; 50/50)."""
    import torch.nn.functional as F
    sc = Screencast(order)
    win_x, win_y = (W - PIP_W) // 2, H - WIN_H - 44
    crop_y = round(0.20 * sc.h)                                 # окно показывает середину экрана: образы, кнопки, отчёт
    txt = np.asarray(text_layer(st, plat == "IG"))
    bb = Image.fromarray(txt).getbbox()
    T = torch.from_numpy(txt[bb[1]:bb[3], bb[0]:bb[2]].copy()).to(DEV).float().permute(2, 0, 1)[None]
    T[:, :3] *= T[:, 3:] / 255                                  # premultiplied — без тёмной каймы при уменьшении
    th, tw = T.shape[2], T.shape[3]
    s_b = 1.0                                                  # юзер 23.12: текст не двигать и не уменьшать — окно под текстом
    print(f"  окно {PIP_W}×{WIN_H} с y={win_y}; текст 3–7 с ×{s_b:.2f}", flush=True)

    def text_at(scale: float) -> torch.Tensor:
        if abs(scale - 1) < 1e-3:
            return T[0]
        return F.interpolate(T, size=(round(th * scale), round(tw * scale)), mode="bilinear", antialias=True,
                             align_corners=False)[0]
    t_final = text_at(s_b)
    fa = dim(decode(SRC / a[0], a[1], T_A))
    fb = dim(decode(SRC / b[0], b[1], T_B))
    fh = decode(HAND / f"{hand[0]}.mp4", hand[1], T_B, hand[2], hand[3], -0.10, (PIP_W, WIN_H)) if hand else None
    mask = torch.from_numpy(rounded_mask(PIP_W, WIN_H, 44)).to(DEV)[..., None]
    shm = Image.new("L", (PIP_W + 120, WIN_H + 120), 0)
    ImageDraw.Draw(shm).rounded_rectangle((60, 66, 60 + PIP_W, 66 + WIN_H), radius=44, fill=150)
    shadow = torch.from_numpy(np.asarray(shm.filter(ImageFilter.GaussianBlur(22))).astype(np.float32) / 255).to(DEV)[..., None]
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                            "-i", "-", "-ss", f"{music[1]:.2f}", "-t", f"{DUR:.2f}", "-i", str(NOCID / music[0]),
                            "-filter:a", f"loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.5}:d=0.5,"
                                         "aresample=48000",
                            "-map", "0:v", "-map", "1:a", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                            *gpu_ffmpeg.NVENC, "-c:a", "aac", "-b:a", "192k", *gpu_ffmpeg.CLEAN,
                            "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    n_a = round(T_A * FPS)
    for k in range(round(DUR * FPS)):
        t = k / FPS
        bg = fa[k] if k < n_a else fb[k - n_a]
        f = torch.from_numpy(bg.copy()).to(DEV).float()
        q = ease((t - T_A) / 0.3) if k >= n_a else 0.0
        if k >= n_a:
            tp = t - T_A
            if hand:
                s = torch.from_numpy(fh[k - n_a].copy()).to(DEV).float()
                tap = None
            else:
                fr, tap = sc.frame(tp)
                s = torch.from_numpy(fr[crop_y:crop_y + WIN_H].copy()).to(DEV)
            if tap:                                                     # касание пальцем — серый круг, как в записи iOS
                yy, xx = torch.meshgrid(torch.arange(WIN_H, device=DEV), torch.arange(PIP_W, device=DEV), indexing="ij")
                d2 = (xx - tap[0] * PIP_W) ** 2 + (yy - (tap[1] * sc.h - crop_y)) ** 2
                c = (d2 < 30 ** 2).float()[..., None] * 0.45
                s = s * (1 - c) + 120 * c
            y0 = win_y + round((1 - q) * 120)
            sy0 = y0 - 66
            reg = f[sy0:sy0 + shadow.shape[0], win_x - 60:win_x - 60 + shadow.shape[1]]
            reg.mul_(1 - shadow[:reg.shape[0]] * 0.55 * q)
            reg = f[y0:y0 + WIN_H, win_x:win_x + PIP_W]
            m = mask[:reg.shape[0]] * q
            f[y0:y0 + WIN_H, win_x:win_x + PIP_W] = reg * (1 - m) + s[:reg.shape[0]] * m
        tt = t_final
        hh, ww = tt.shape[1], tt.shape[2]
        x0 = (W - ww) // 2
        y0 = bb[1]
        a_ = tt[3:].permute(1, 2, 0) / 255
        reg = f[y0:y0 + hh, x0:x0 + ww]
        f[y0:y0 + hh, x0:x0 + ww] = reg * (1 - a_) + tt[:3].permute(1, 2, 0)
        enc.stdin.write(f.clamp(0, 255).byte().cpu().numpy().tobytes())
    enc.stdin.close()
    if enc.wait():
        raise SystemExit("ffmpeg упал")
    torch.cuda.empty_cache()

# ---------------------------------------------------------------- партия
CLIPS_A = [("IMG_8046.MP4", 1.0), ("IMG_8046.MP4", 9.0), ("IMG_8046.MP4", 17.0), ("IMG_7907.MP4", 9.5), ("IMG_1981.MP4", 0.1),
           ("IMG_4914.MP4", 3.5), ("IMG_4906.MP4", 1.0), ("IMG_0211.MP4", 0.4), ("IMG_0769.MP4", 1.0), ("IMG_2429.MP4", 2.0),
           ("IMG_8500.MP4", 0.5), ("IMG_8490.MP4", 1.0), ("IMG_4913.MP4", 0.4), ("IMG_4895.MP4", 1.0), ("IMG_5045.MP4", 1.5)]
CLIPS_B = [("IMG_4914.MP4", 0.6), ("IMG_4906.MP4", 6.0), ("IMG_8046.MP4", 12.0), ("IMG_7907.MP4", 1.0), ("IMG_0769.MP4", 5.5),
           ("IMG_2429.MP4", 7.0), ("IMG_8490.MP4", 5.5), ("IMG_4895.MP4", 3.2), ("IMG_8046.MP4", 20.0), ("IMG_4912.MP4", 0.4),
           ("IMG_5045.MP4", 2.0)]
# Inspoy в руке (из 2133/2312): начало ≈ где уже видны образы; зум 1.35, телефон по центру окна
HANDS = [("o1b", 22.4), ("o2b", 21.8), ("o2", 49.6), ("o3b", 19.6), ("o4", 2.5), ("o4b", 5.2), ("o6", 8.1), ("o7", 8.2),
         ("o8", 9.9), ("o8b", 9.2), ("o9", 8.6)]
MUSIC = ["sadpiano_575883.mp3", "piano_508963.mp3", "drama_491632.mp3", "lofi_568156.mp3", "lofi_573883.mp3",
         "warm_acoustic_232912.mp3"]
OUT = {"IG": ROOT / "output" / "2585_inspoy_IG_20", "TT": ROOT / "output" / "2585_inspoy_TT_10"}


def plan() -> list[dict]:
    import random
    rng = random.Random(25850)
    rows, used = [], set()
    for plat, n in (("IG", 20), ("TT", 10)):
        for i in range(n):
            k = i % 10                                          # история: IG — каждая ×2, TT — каждая ×1
            hand = (i // 10 == 1) if plat == "IG" else (i % 2 == 1)  # IG: 10 скринкаст + 10 рука; TT: через один
            while True:
                a, b = rng.choice(CLIPS_A), rng.choice(CLIPS_B)
                if a[0] != b[0] and (a, b) not in used:
                    break
            used.add((a, b))
            h = rng.choice(HANDS)
            rows.append({"plat": plat, "n": i + 1, "story": k, "a": a, "b": b,
                         "hand": (h[0], h[1] + rng.uniform(-0.2, 0.4), 1.35, 0.62) if hand else None,
                         "order": tuple(rng.sample(range(4), 3)),
                         "music": (rng.choice(MUSIC), rng.uniform(12, 50))})
    return rows


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    sts = stories()
    assert len(sts) == 10, len(sts)
    if mode == "test":
        k = int(sys.argv[2]) if len(sys.argv) > 2 else 1
        plat = sys.argv[3] if len(sys.argv) > 3 else "IG"
        d = WORK / "test"
        d.mkdir(parents=True, exist_ok=True)
        hand = ("o1b", 22.4, 1.35, 0.62) if "hand" in sys.argv else None
        out = d / f"{k}_2585_inspoy_{plat}{'_hand' if hand else ''}.mp4"
        build(sts[k - 1], plat, ("IMG_8046.MP4", 1.0), ("IMG_4914.MP4", 0.6), ("sadpiano_575883.mp3", 24.0), out, hand)
        print("готово:", out, flush=True)
        print("брак:", gpu_ffmpeg.bad_frames(out) or "нет", flush=True)
    elif mode == "batch":                                       # python build_2585.py batch [i/n]
        part = sys.argv[2] if len(sys.argv) > 2 else "0/1"
        pi, pn = map(int, part.split("/"))
        rows = plan()
        for r in rows[pi::pn]:
            d = OUT[r["plat"]]
            d.mkdir(parents=True, exist_ok=True)
            out = d / f"{r['n']}_2585_inspoy_{r['plat']}.mp4"
            if out.exists() and out.stat().st_size > 100_000:
                continue
            tmp = out.with_suffix(".part.mp4")
            for attempt in range(2):
                build(sts[r["story"]], r["plat"], r["a"], r["b"], r["music"], tmp, r["hand"], r["order"])
                bad = gpu_ffmpeg.bad_frames(tmp)
                lu = fix_loud(tmp)
                if not -16.0 <= lu <= -12.5:
                    bad = bad + [f"громкость {lu}"]
                if not bad:
                    tmp.replace(out)
                    break
                print(f"  {out.name}: брак {bad[:5]} — пересборка", flush=True)
            print(f"{out.name}: {'ок' if out.exists() else 'БРАК'} · история {r['story'] + 1} · "
                  f"{'рука ' + r['hand'][0] if r['hand'] else 'скринкаст'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
