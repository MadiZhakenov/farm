"""POST-2417 Яндекс «ES YA» — уникализация готового рекламного ролика (док «Форматы для уникализации контента»).

Основа — наш ролик ES YA (Егор + наш телефон + вопрос/ответ + концепция из es_ya_v3), поверх — формат-обёртка:
  A реакция → реклама            B реклама + окно с лицом        C залипательное сверху, реклама снизу
  D1 креатор сверху / реклама снизу   D2 реклама сверху / креатор снизу   E вспышки реакции поверх рекламы
  F своё оформление (карточка + заголовок)   I отсчёт до конца (на стыке сплита со слаймом)
Сборка: NVDEC (cuvid) → кадры в памяти → обычные overlay → NVENC (рецепт CLAUDE.md). Текст — шрифт YS, в безопасной рамке 9:16.

  python build_2417.py test            → output/_work/2417/tests/*.mp4 + review
"""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core import gpu_ffmpeg as G
from core.safe_zones import check_box
from core.text_shadow import add_shadow

ROOT = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output/_work/2417"
ASSET = WORK / "assets"
TESTS = WORK / "tests"
FONTS = ROOT / "fonts/ys_yandex"
FACES = ROOT / "downloads/gw_wall2/proxy"
SLIME = ROOT / "downloads/2417/slime_px"
ESYA = ROOT / "output/es_ya_yandex_200"
RED, YEL = (252, 63, 29), (255, 204, 0)
FACE_INFO = json.loads((ROOT / "downloads/gw_wall2/_faces.json").read_text(encoding="utf-8"))


def font(kind: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / {"bold": "4_display-bold.woff2", "heavy": "4_display-heavy.woff2",
                                           "medium": "4_display-medium.woff2", "text": "4_text-medium.woff2"}[kind]), px)


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


# ---------- слои (PNG) ----------
def text_layer(lines: list[str], fnt: ImageFont.FreeTypeFont, cy: int, color=(255, 255, 255), outline: int = 0,
               shadow: bool = True, accent: dict | None = None, name: str = "t") -> Path:
    """Строки по центру кадра, центр блока на cy. accent: {номер строки: цвет}. Проверка безопасной рамки 9:16."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    lh = int(fnt.size * 1.12)
    y0 = cy - lh * len(lines) // 2
    for i, s in enumerate(lines):
        w = dr.textlength(s, font=fnt)
        x = (W - w) / 2
        c = (accent or {}).get(i, color)
        dr.text((x, y0 + i * lh), s, font=fnt, fill=c, stroke_width=outline, stroke_fill=(0, 0, 0))
    bb = im.getbbox()
    probs = check_box(W, H, bb)
    assert not probs, f"{name}: текст вне рамки {probs} {bb}"
    if shadow:
        im = add_shadow(im)
    out = ASSET / f"{name}.png"
    im.save(out)
    return out


def round_mask(w: int, h: int, r: int, name: str) -> Path:
    out = ASSET / f"mask_{name}_{w}x{h}_{r}.png"
    if not out.exists():
        im = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(im).rounded_rectangle([0, 0, w * 4 - 1, h * 4 - 1], r * 4, fill=255)
        im.resize((w, h), Image.LANCZOS).save(out)
    return out


def card_deco(x: int, y: int, w: int, h: int, r: int, border: int, name: str, shadow: bool = True,
              bcolor=(255, 255, 255)) -> tuple[Path, Path]:
    """Тень под окном (полный кадр) и рамка поверх окна (полный кадр)."""
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if shadow:
        a = Image.new("L", (W, H), 0)
        ImageDraw.Draw(a).rounded_rectangle([x, y + 8, x + w, y + h + 8], r, fill=150)
        a = a.filter(ImageFilter.GaussianBlur(18))
        sh.putalpha(a)
    ring = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    if border:
        ImageDraw.Draw(ring).rounded_rectangle([2 * (x - border), 2 * (y - border), 2 * (x + w + border), 2 * (y + h + border)],
                                               2 * (r + border), outline=bcolor + (255,), width=2 * border)
    ring = ring.resize((W, H), Image.LANCZOS)
    p1, p2 = ASSET / f"sh_{name}.png", ASSET / f"ring_{name}.png"
    sh.save(p1)
    ring.save(p2)
    return p1, p2


def whoosh_wav() -> Path:
    out = ASSET / "whoosh.wav"
    if not out.exists():
        import es_ya_core as core
        x = core.sfx("whoosh", np.random.default_rng(3))
        x = np.asarray(x, np.float32)
        if x.ndim == 1:
            x = np.stack([x, x], 1)
        with wave.open(str(out), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(48000)
            f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return out


# ---------- где телефон на весь кадр (окно с лицом прячем) ----------
def dark_spans(ad: Path, box=(140, 220, 940, 520), thr: float = 40.0, frac: float = 0.6) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = box
    w, h = 54, 96
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(ad), "-vf", f"fps=10,scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    reg = fr[:, int(y0 / H * h):int(y1 / H * h), int(x0 / W * w):int(x1 / W * w)]
    dark = (reg < thr).mean((1, 2)) > frac                  # экран телефона во весь кадр: верхняя полоса в основном тёмная
    spans, s = [], None
    for i, d in enumerate(list(dark) + [False]):
        t = i / 10
        if d and s is None:
            s = t
        if not d and s is not None:
            if t - s >= 0.3:
                spans.append((max(0.0, s - 0.15), t + 0.05))
            s = None
    return spans


def face_crop(clip: str, w: int, h: int, z: float = 1.0) -> tuple[int, int, int, int]:
    """Кроп лица из кадра 1080×1920 под окно w×h (зум ≤ 1.35 к кадру)."""
    assert z <= 1.35
    cw = G._even(W / z) if w / h >= W / H else G._even(min(W, H * w / h / z * 1.0))
    ch = G._even(cw * h / w)
    if ch > H:
        ch = H
        cw = G._even(ch * w / h)
    fi = FACE_INFO.get(clip, {})
    cy = (fi.get("top_min", 500) + fi.get("chin_max", 1300)) / 2 if "top_min" in fi else 880
    y = int(min(max(0, cy - ch * 0.48), H - ch)) // 2 * 2
    x = (W - cw) // 2 // 2 * 2
    return cw, ch, x, y


# ---------- сборка ----------
def run(cmd: list[str], dest: Path) -> None:
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError(r.stderr.decode(errors="ignore")[-1500:])


def enc_out(dest: Path, total: float) -> list[str]:
    return ["-t", f"{total:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", "44100", *G.CLEAN, str(dest)]


def fmt_A(ad: Path, dest: Path, face: str, fs: float, cap: list[str], fd: float = 1.6) -> None:
    """Реакция креатора fd с (без её голоса, подпись сверху) → свуш → реклама целиком."""
    t = text_layer(cap, font("bold", 64), 318, name=f"A_{dest.stem}")
    D = dur(ad)
    cw, ch, x, y = face_crop(face, W, H, 1.0)
    fc = [*["-ss", f"{fs:.2f}", "-t", f"{fd + 0.3:.2f}", "-i", str(FACES / f"{face}.mp4")]]
    fg = (f"[0:v]trim=0:{fd},setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H},format=yuv420p[f];"
          f"[2:v]format=rgba,trim=0:{fd},setpts=PTS-STARTPTS[tt];[f][tt]overlay=0:0:format=auto,setsar=1[fa];"
          f"[1:v]fps={FPS},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[ad];[fa][ad]concat=n=2:v=1:a=0[v];"
          f"anullsrc=r=48000:cl=stereo,atrim=0:{fd}[sil];[1:a]aresample=48000,asetpts=PTS-STARTPTS[aa];"
          f"[sil][aa]concat=n=2:v=0:a=1[a0];[3:a]adelay={int((fd - 0.25) * 1000)}|{int((fd - 0.25) * 1000)},volume=-6dB[wh];"
          f"[a0][wh]amix=inputs=2:normalize=0:duration=first[a]")
    run(["ffmpeg", "-v", "error", "-y", *fc, "-hwaccel", "cuda", "-i", str(ad), "-loop", "1", "-framerate", str(FPS), "-i", str(t),
         "-i", str(whoosh_wav()), "-filter_complex", fg, "-map", "[v]", "-map", "[a]", *enc_out(dest, fd + D)], dest)


def fmt_B(ad: Path, dest: Path, face: str, fs: float, bar: bool = False) -> None:
    """Реклама на весь кадр + окно с лицом сверху справа; когда телефон на весь кадр — окно прячется."""
    D = dur(ad)
    x, y, w, h, r = 736, 230, 200, 280, 26
    m = round_mask(w, h, r, "B")
    sh, ring = card_deco(x, y, w, h, r, 5, "B")
    cw, ch, cx, cy = face_crop(face, w, h, 1.35)
    hide = dark_spans(ad)
    en = "*".join(f"not(between(t,{a:.2f},{b:.2f}))" for a, b in hide) or "1"
    ins = ["-hwaccel", "cuda", "-i", str(ad), "-ss", f"{fs:.2f}", "-t", f"{D + 0.5:.2f}", "-stream_loop", "-1",
           "-i", str(FACES / f"{face}.mp4"), "-loop", "1", "-framerate", str(FPS), "-i", str(m), "-loop", "1", "-framerate", str(FPS), "-i", str(sh), "-loop", "1", "-framerate", str(FPS), "-i", str(ring)]
    fg = (f"[0:v]fps={FPS},format=yuv420p[ad];"
          f"[1:v]fps={FPS},crop={cw}:{ch}:{cx}:{cy},scale={w}:{h},format=yuva420p[fw];[2:v]format=gray,scale={w}:{h}[mk];"
          f"[fw][mk]alphamerge[fwin];"
          f"[ad][3:v]overlay=0:0:enable='{en}':shortest=1[b1];[b1][fwin]overlay={x}:{y}:enable='{en}':shortest=1[b2];"
          f"[b2][4:v]overlay=0:0:enable='{en}':shortest=1[v]")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-map", "0:a", *enc_out(dest, D)]
    run(cmd, dest)


def split_layout(ad: Path, dest: Path, other: list[str], other_crop: str, ad_top: bool, seam_timer: bool = False,
                 seam_text: list[str] | None = None) -> None:
    """Сплит: другая часть 1080×760 + реклама 1080×1160 (реклама в скруглённой карточке 652×1160, по бокам — она же размытая)."""
    D = dur(ad)
    OH, AH = 760, 1160
    aw = G._even(W * AH / H)                              # 652 — реклама целиком, без обрезки
    ay = 0 if ad_top else OH
    oy = AH if ad_top else 0
    m = round_mask(aw, AH, 28, "S")
    layers, lfg, li = [], "", 3
    if seam_timer:
        sy = OH if not ad_top else AH
        bar_png = ASSET / "seam_track.png"
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle([140, sy - 7, 940, sy + 7], 7, fill=(255, 255, 255, 120))
        im.save(bar_png)
        layers += ["-loop", "1", "-framerate", str(FPS), "-i", str(bar_png)]
    ins = ["-hwaccel", "cuda", "-i", str(ad), *other, "-loop", "1", "-framerate", str(FPS), "-i", str(m), *layers]
    fg = (f"[0:v]fps={FPS},split[a1][a2];"
          f"[a1]scale=270:-2,crop=270:{AH // 4}:0:(ih-{AH // 4})/2,boxblur=10:2,eq=brightness=-0.18:saturation=0.8,"
          f"scale={W}:{AH},format=yuv420p[bg];"
          f"[a2]scale={aw}:{AH},format=yuva420p[af];[2:v]format=gray,scale={aw}:{AH}[mk];[af][mk]alphamerge[afr];"
          f"[bg][afr]overlay={(W - aw) // 2}:0[adpart];"
          f"[1:v]fps={FPS},{other_crop},setsar=1,format=yuv420p[op];"
          f"color=c=black:s={W}x{H}:r={FPS}:d={D:.3f},format=yuv420p[cv];"
          f"[cv][adpart]overlay=0:{ay}[c1];[c1][op]overlay=0:{oy}:shortest=1[c2]")
    last = "c2"
    if seam_timer:
        sy = OH if not ad_top else AH
        fg += (f";[3:v]format=rgba[trk];[{last}][trk]overlay=0:0:shortest=1[c3];"
               f"[c3]drawbox=x=140:y={sy - 7}:w='max(4,800*t/{D:.3f})':h=14:color=0x{RED[0]:02x}{RED[1]:02x}{RED[2]:02x}@1:t=fill[c4]")
        last = "c4"
    fg += f";[{last}]null[v]"
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-map", "0:a", *enc_out(dest, D)], dest)


def fmt_E(ad: Path, dest: Path, pops: list[tuple[float, str, float]], pd: float = 0.75) -> None:
    """Реклама фоном; креатор 3 раза поверх — карточка 600×820 по центру на pd с."""
    D = dur(ad)
    w, h, r = 600, 820, 34
    x, y = (W - w) // 2, 560
    m = round_mask(w, h, r, "E")
    sh, ring = card_deco(x, y, w, h, r, 6, "E")
    ins = ["-hwaccel", "cuda", "-i", str(ad)]
    for at, face, fs in pops:
        ins += ["-ss", f"{fs:.2f}", "-t", f"{pd + 0.2:.2f}", "-i", str(FACES / f"{face}.mp4")]
    k = len(pops)
    ins += ["-loop", "1", "-framerate", str(FPS), "-i", str(m), "-loop", "1", "-framerate", str(FPS), "-i", str(sh), "-loop", "1", "-framerate", str(FPS), "-i", str(ring)]
    fg = (f"[0:v]fps={FPS},format=yuv420p[b0];[{k + 1}:v]format=gray,scale={w}:{h},split={k}" + "".join(f"[mk{i}]" for i in range(k)) + ";"
          f"[{k + 2}:v]format=rgba,split={k}" + "".join(f"[sh{i}]" for i in range(k)) + ";"
          f"[{k + 3}:v]format=rgba,split={k}" + "".join(f"[rg{i}]" for i in range(k)) + ";")
    last = "b0"
    for i, (at, face, fs) in enumerate(pops):
        cw, ch, cx, cy = face_crop(face, w, h, 1.2)
        en = f"between(t,{at:.2f},{at + pd:.2f})"
        fg += (f"[{i + 1}:v]fps={FPS},crop={cw}:{ch}:{cx}:{cy},scale={w}:{h},setpts=PTS-STARTPTS+{at:.3f}/TB,format=yuva420p[fp{i}];"
               f"[fp{i}][mk{i}]alphamerge[fw{i}];"
               f"[{last}][sh{i}]overlay=0:0:enable='{en}':shortest=1[s{i}];[s{i}][fw{i}]overlay={x}:{y}:enable='{en}':eof_action=pass[w{i}];"
               f"[w{i}][rg{i}]overlay=0:0:enable='{en}':shortest=1[e{i}];")
        last = f"e{i}"
    fg += f"[{last}]null[v]"
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-map", "0:a", *enc_out(dest, D)], dest)


def fmt_F(ad: Path, dest: Path, title: list[str], bg=(14, 14, 14)) -> None:
    """Своё оформление: тёмный фон, заголовок сверху, реклама в скруглённой карточке 0.8 с тонкой красной рамкой."""
    D = dur(ad)
    s = 0.8
    w, h = G._even(W * s), G._even(H * s)
    x, y, r = (W - w) // 2, 352, 36
    t = text_layer(title, font("bold", 54), 262, accent={1: RED} if len(title) > 1 else None, name=f"F_{dest.stem}", shadow=False)
    m = round_mask(w, h, r, "F")
    sh, ring = card_deco(x, y, w, h, r, 4, "F", shadow=False, bcolor=RED)
    ins = ["-hwaccel", "cuda", "-i", str(ad), "-loop", "1", "-framerate", str(FPS), "-i", str(m), "-loop", "1", "-framerate", str(FPS), "-i", str(t), "-loop", "1", "-framerate", str(FPS), "-i", str(ring)]
    fg = (f"color=c=0x{bg[0]:02x}{bg[1]:02x}{bg[2]:02x}:s={W}x{H}:r={FPS}:d={D:.3f},format=yuv420p[cv];"
          f"[0:v]fps={FPS},scale={w}:{h},format=yuva420p[a];[1:v]format=gray,scale={w}:{h}[mk];[a][mk]alphamerge[ac];"
          f"[cv][ac]overlay={x}:{y}[c1];[c1][2:v]overlay=0:0:shortest=1[c2];[c2][3:v]overlay=0:0:shortest=1[v]")
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-map", "0:a", *enc_out(dest, D)], dest)


def esya(concept: str, k: int = 0) -> Path:
    return sorted(ESYA.glob(f"es_ya_*_{concept}_*.mp4"))[k]


def test() -> int:
    ASSET.mkdir(parents=True, exist_ok=True)
    TESTS.mkdir(parents=True, exist_ok=True)
    slime = SLIME / "ejHLysj6Mlw.mp4"
    jobs = {
        "A_react_first": lambda d: fmt_A(esya("hard"), d, "IMG_5704", 4.6, ["Вы видели эту рекламу?", "Я вообще не ожидала", "такого"]),
        "B_face_window": lambda d: fmt_B(esya("real"), d, "IMG_5668", 3.0),
        "C_slime_top": lambda d: split_layout(esya("lesson"), d, ["-ss", "5", "-t", "60", "-i", str(slime)],
                                              f"crop={W}:760:0:580", ad_top=False),
        "D1_creator_top": lambda d: split_layout(esya("comment"), d, ["-ss", "1", "-t", "60", "-i", str(FACES / "IMG_5668.mp4")],
                                                 f"crop={W}:760:0:330", ad_top=False),
        "D2_creator_bottom": lambda d: split_layout(esya("askyou"), d, ["-ss", "0.5", "-t", "60", "-i", str(FACES / "IMG_5651.mp4")],
                                                    f"crop={W}:760:0:300", ad_top=True),
        "E_react_pops": lambda d: fmt_E(esya("bigsubs"), d, [(3.2, "IMG_2937", 4.8), (24.5, "IMG_2938", 18.5), (33.0, "IMG_2939", 19.0)]),
        "F_own_design": lambda d: fmt_F(esya("myth"), d, ["Курс по работе с ИИ", "от Яндекс Поиска"]),
        "I_countdown_slime": lambda d: split_layout(esya("typed"), d, ["-ss", "3", "-t", "60", "-i", str(SLIME / "gq1dACGWzV8.mp4")],
                                                    f"crop={W}:760:0:580", ad_top=False, seam_timer=True),
    }
    only = sys.argv[2:] if len(sys.argv) > 2 else list(jobs)
    from concurrent.futures import ThreadPoolExecutor

    def one(name):
        d = TESTS / f"{name}.mp4"
        try:
            jobs[name](d)
            bad = G.bad_frames(d)
            return f"{name}: ok {dur(d):.1f} с, плохих кадров {len(bad)}"
        except Exception as e:  # noqa: BLE001
            return f"{name}: ОШИБКА {str(e)[-700:]}"
    with ThreadPoolExecutor(4) as ex:
        for s in ex.map(one, only):
            print(s, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(test() if len(sys.argv) > 1 and sys.argv[1] == "test" else 0)
