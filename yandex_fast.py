"""Яндекс 1 / 2 (POST-2637 / POST-2636, ночь 28→29.12): быстрые обёртки A / C / F одним проходом ffmpeg и новый звук.

Звук (юзер 28.12): музыку из рекламы убрать — голос рекламы чистый (ES YA: голос собирается заново без музыки из той же
дорожки demucs, что и в рекламе; Яндекс 2: голос demucs output/_work/2607/clean/*.voc2.wav), поверх — своя музыка,
сгенерированная кодом (own_music.py — её нет ни в одной базе, TikTok/YouTube её не найдут). Музыка не перебивает речь:
под голосом в музыке глушится полоса речи 300 Гц–4 кГц (динамический эквалайзер), общая громкость музыки почти та же.

Скорость: прежний путь (torch-кадры → труба → NVENC p5, затем отдельный проход ×1.15) давал 7–12 роликов/мин на двух
машинах. Здесь: реклама распаковывается видеокартой сразу в нужный размер, неподвижное (фон, заголовок, рамка) — одна
картинка, скругление — 4 маленьких уголка, ускорение ×SPEED и звук — в том же проходе, NVENC p2 (550 к/с против 270).
Ноутбук — тот же код (core/hw.py переводит в Quick Sync)."""
from __future__ import annotations

import core.qos  # noqa: F401  — снять EcoQoS (иначе только 4 малых ядра)
import hashlib
import json
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import signal

ROOT = Path(__file__).resolve().parent
from core import gpu_ffmpeg as G  # noqa: E402  (на ноутбуке включает перевод команд под Quick Sync)
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
SR = 48000
LAY = ROOT / "output/_work/yfast/layers"
MUSIC = ROOT / "output/_work/own_music"
GEN = ROOT / "downloads/2417_gen/proxy"
WHOOSH = ROOT / "output/_work/2417/assets/whoosh.wav"
RED = (252, 63, 29)
NV = [a if a != "p5" else "p2" for a in G.NVENC]          # p2: вдвое быстрее, при cq 27 разницы на телефоне не видно
# NVENC 3070 упирается в ~300 к/с на 1080×1920 (4 и 8 сборок сразу — одинаково, замер 28.12), процессор при этом свободен
# на 70 % → часть роликов кодирует процессор (libx264 veryfast, те же метки цвета)
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "6M", "-bufsize", "12M", "-profile:v", "high",
        "-pix_fmt", "yuv420p", "-threads", "4", "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]
_ENC = __import__("threading").local()


def venc() -> list[str]:
    return X264 if getattr(_ENC, "cpu", False) else NV


def use_cpu_encoder(flag: bool) -> None:
    _ENC.cpu = flag
AOUT = ["-c:a", "aac", "-b:a", "192k", "-ar", "44100"]


def _slot(gpu: bool):
    """Общая очередь к видеокарте (все чаты): 29.12 без неё 8 сборок + заготовки + чужой расчёт заняли 7,97 ГБ из 8."""
    import contextlib
    from core import gpu_slots as GS
    return GS.gpu_slot() if gpu and GS._NV else contextlib.nullcontext()


def run(cmd: list[str], dest: Path) -> np.ndarray:
    """ffmpeg; если в команде есть выход «pipe:1» — кадры-миниатюры 54×96 того, что ушло в кодировщик (проверка без
    повторной распаковки готового файла)."""
    if cmd[0] == "ffmpeg" and FT > 0:              # 8 сборок × 20 потоков фильтров = толчея: CPU ×5 на ролик (28.12)
        cmd = ["ffmpeg", "-filter_complex_threads", str(FT), "-filter_threads", str(FT), *cmd[1:]]
    with _slot("h264_nvenc" in cmd or "h264_cuvid" in cmd):
        r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError(r.stderr.decode(errors="ignore")[-1200:])
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, 96, 54, 3) if r.stdout else np.zeros((0, 96, 54, 3), np.uint8)


FT = int(os.environ.get("YF_FT", "2"))
# распаковка процессором (-threads 3) вместо NVDEC: на ПК при 8 сборках cuvid-путь — 8,4/мин против 11,6/мин ноутбука
# с распаковкой процессором (28.12)
CPUDEC = os.environ.get("YF_CPUDEC", "1") == "1"


def dec(path: Path, resize=None, crop=None, ss=None) -> tuple[list[str], str]:
    """Вход + начало цепочки фильтров этого входа: (аргументы, 'crop=…,scale=…,' или '')."""
    if not CPUDEC:
        return G.gpu_input(path, crop=crop, resize=resize, ss=ss), ""
    pre = ""
    if crop:
        x, y, w, h = crop
        pre += f"crop={w}:{h}:{x}:{y},"
    if resize:
        pre += f"scale={resize[0]}:{resize[1]}:flags=bilinear,"
    a = ["-threads", "3"] + (["-ss", f"{ss:.3f}"] if ss else []) + ["-i", str(path)]
    return a, pre


# 29.12: реклама одна на 1000 роликов, а её масштаб, размытая подложка и скругление считались заново в каждом (62 с процессора
# на 12 с ролика). Теперь готовый слой рекламы делается один раз (bake), полный кадр распаковывает видеокарта — 12 с процессора.
BAKE = ROOT / "output/_work/yfast/bake"
GPUDEC = os.environ.get("YF_GPUDEC", "1") == "1" and __import__("shutil").which("nvidia-smi") is not None


def _gdec(path: Path, crop=None, ss=None) -> tuple[list[str], str] | None:
    """Распаковка полного кадра видеокартой (на ПК), кадры — в обычной памяти."""
    if not GPUDEC:
        return None
    a = G.gpu_input(path, crop=crop, ss=ss)
    return ["-surfaces", "8", *a], ""


def _bdec(p: Path) -> list[str]:
    """Вход готового слоя: на ПК распаковывает видеокарта (слой плотный, 16 Мбит/с), на ноутбуке — процессор."""
    return ["-surfaces", "8", "-c:v", "h264_cuvid", "-i", str(p)] if GPUDEC else ["-threads", "2", "-i", str(p)]


_LOCK = __import__("threading").Lock()


def _local(p: Path) -> Path:
    """Ноутбук: слой (50–100 МБ) один раз копируется на свой диск, а не тянется по сети на каждый ролик."""
    from core.farm_node import local_dir
    q = local_dir(p)
    if q == p:                                           # главный ПК — файл и так на своём диске
        return p
    with _LOCK:
        if not q.exists() or q.stat().st_size != p.stat().st_size:
            q.parent.mkdir(parents=True, exist_ok=True)
            t = q.with_suffix(f".{os.getpid()}.part")
            __import__("shutil").copyfile(p, t)
            os.replace(t, q)
    return q


def bake(ad: Path, kind: str, bg: tuple = (), title: list[str] | None = None, make: bool = False) -> Path | None:
    """Готовый слой рекламы: C — полоса 1080×1160 с размытой подложкой; F — реклама с рамкой и уголками на цвете bg
    (от заголовка не зависит). Нет файла → None (прежний путь)."""
    key = hashlib.md5(str(ad.relative_to(ROOT)).replace(chr(92), "/").encode()).hexdigest()[:8]
    p = BAKE / f"{ad.stem}_{key}_{kind}{'%02x%02x%02x' % tuple(bg) if bg else ''}.mp4"
    if p.exists() or not make:
        return _local(p) if p.exists() else None
    BAKE.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.part.mp4")
    if kind == "F":
        bgp, corners = layers_F(title, bg)
        x0, y0, w, h = FB
        ins = ["-i", str(bgp)] + [a for q in corners for a in ("-i", str(q[0]))]
        fg = (f"[1:v]crop={w}:{h}:{x0}:{y0},format=yuv420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[bg];"
              f"[0:v]scale={F_W}:{F_H}:flags=bilinear,fps={FPS},format=yuv420p[ad];[bg][ad]overlay=6:6:shortest=1[c0]")
        for i, (_, x, y) in enumerate(corners):
            fg += (f";[{2 + i}:v]format=yuva420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[k{i}];"
                   f"[c{i}][k{i}]overlay={x - x0}:{y - y0}:shortest=1[{'v' if i == 3 else f'c{i + 1}'}]")
    else:
        ins = ["-i", str(mask_C())]
        fg = (f"[0:v]scale={C_AW}:{C_AH}:flags=bilinear,fps={FPS},format=yuv420p,split[a1][a2];"
              f"[a1]scale=270:480:flags=fast_bilinear,crop=270:290:0:95,boxblur=10:2,eq=brightness=-0.18:saturation=0.8,"
              f"scale={W}:{C_AH}:flags=fast_bilinear,format=yuv420p[bg];"
              f"[1:v]format=gray,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[mk];[a2]format=yuva420p[af];[af][mk]alphamerge[afr];"
              f"[bg][afr]overlay={(W - C_AW) // 2}:0:shortest=1[v]")
    with _slot(True):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ad), *ins, "-filter_complex", fg, "-map", "[v]", "-an", "-r", str(FPS), "-c:v", "h264_nvenc",
                            "-preset", "p5", "-rc", "vbr", "-cq", "14", "-b:v", "0", "-g", "30", "-bf", "0", str(tmp)], capture_output=True)
    if r.returncode or packets(tmp) != packets(ad):
        raise RuntimeError(f"слой {p.name}: кадров {packets(tmp) if tmp.exists() else 0} из {packets(ad)} {r.stderr.decode(errors='ignore')[-300:]}")
    os.replace(tmp, p)
    return p


TH = ",split=2[vo][vt];[vt]scale=54:96:flags=area,format=rgb24[th]"


# 29.12: то, что в партии повторяется целиком (A — вся реклама после вступления, F — реклама с тем же цветом и заголовком),
# кодируется один раз на машину и дальше копируется без перекодирования: A 58 → 5 с процессора на ролик 38 с, F → только звук.
ONCE = os.environ.get("YF_ONCE", "1") == "1"
_KL: dict = {}


def _venc_once() -> list[str]:
    """Одноразовые куски и вступление A — одинаковые настройки (иначе не склеить): без B-кадров, качество выше (cq 24)."""
    v = venc()
    return [("24" if i and v[i - 1] == "-cq" else a) for i, a in enumerate(v)] + ["-bf", "0"]


def _once(key: str, cmd_of) -> tuple[Path, np.ndarray]:
    """(готовое видео без звука, миниатюры всех его кадров — распакованы из него же). cmd_of() → (входы, граф с [v])."""
    from core.farm_node import local_dir
    d = local_dir(ROOT / "output/_work/yfast/once")
    v = d / (hashlib.md5(key.encode()).hexdigest()[:16] + ".mp4")
    n = v.with_suffix(".npy")
    with _LOCK:
        lk = _KL.setdefault(v.name, __import__("threading").Lock())
    with lk:
        if not (v.exists() and n.exists()):
            d.mkdir(parents=True, exist_ok=True)
            tmp = v.with_name(f"{v.stem}.{os.getpid()}.part.mp4")
            ins, fg = cmd_of()
            run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-an", "-r", str(FPS), *_venc_once(), *G.CLEAN, str(tmp)], tmp)
            th = thumbs(tmp)
            if len(th) != packets(tmp) or len(th) < FPS:
                raise RuntimeError(f"одноразовое видео: кадров {len(th)} / {packets(tmp)}")
            t2 = n.with_name(f"{n.stem}.{os.getpid()}.part.npy")
            np.save(t2, th)
            os.replace(t2, n)
            os.replace(tmp, v)
    return v, np.load(n)


def _mux(vin: list[str], wav: Path, dest: Path, total: float) -> None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *vin, "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy", *AOUT, "-t", f"{total:.3f}",
                        *G.CLEAN, str(dest)], capture_output=True)
    if r.returncode or not dest.exists():
        raise RuntimeError(r.stderr.decode(errors="ignore")[-1200:])


def outs(dest: Path, total: float) -> list[str]:
    return ["-map", "[vo]", "-map", "[a]", "-t", f"{total:.3f}", "-r", str(FPS), *venc(), *AOUT, *G.CLEAN, str(dest),
            "-map", "[th]", "-t", f"{total:.3f}", "-r", str(FPS), "-f", "rawvideo", "pipe:1"]


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


# ---------------- слои (один раз, кэш на диске) ----------------
def _font(px: int):
    import build_2417 as M
    return M.font("bold", px)


def _shadow(im: Image.Image) -> Image.Image:
    from core.text_shadow import add_shadow  # noqa: PLC0415
    return add_shadow(im)


def _save_once(im: Image.Image, name: str) -> Path:
    LAY.mkdir(parents=True, exist_ok=True)
    p = LAY / name
    if not p.exists():
        tmp = p.with_suffix(f".{os.getpid()}.png")
        im.save(tmp)
        os.replace(tmp, p)
    return p


def _rr_mask(w: int, h: int, r: int, ss: int = 4) -> Image.Image:
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], r * ss, fill=255)
    return m.resize((w, h), Image.LANCZOS)


F_S, F_Y, F_R = 0.8, 352, 36
F_W, F_H = G._even(W * F_S), G._even(H * F_S)            # 864 × 1536
F_X = (W - F_W) // 2                                       # 108
FB = (F_X - 6, F_Y - 6, F_W + 12, F_H + 12)              # область слоя F на кадре: реклама + рамка + уголки (102, 346, 876×1548)


def layers_F(title: list[str], bg: tuple) -> tuple[Path, list[tuple[Path, int, int]]]:
    """Фон F (цвет + заголовок + красная рамка) и 4 уголка поверх рекламы (скругление 36, рамка 4)."""
    key = hashlib.md5(json.dumps([title, list(bg)], ensure_ascii=False).encode()).hexdigest()[:10]
    bgp = LAY / f"F_{key}.png"
    corners = [(LAY / f"Fc_{key}_{i}.png", x, y) for i, (x, y) in
               enumerate([(F_X - 6, F_Y - 6), (F_X + F_W - F_R - 2, F_Y - 6), (F_X - 6, F_Y + F_H - F_R - 2),
                          (F_X + F_W - F_R - 2, F_Y + F_H - F_R - 2)])]
    if bgp.exists() and all(c[0].exists() for c in corners):
        return bgp, corners
    ss = 3
    big = Image.new("RGB", (W * ss, H * ss), tuple(bg))
    d = ImageDraw.Draw(big)
    b = 4
    d.rounded_rectangle([(F_X - b) * ss, (F_Y - b) * ss, (F_X + F_W + b) * ss - 1, (F_Y + F_H + b) * ss - 1], (F_R + b) * ss,
                        fill=RED)
    d.rounded_rectangle([F_X * ss, F_Y * ss, (F_X + F_W) * ss - 1, (F_Y + F_H) * ss - 1], F_R * ss, fill=tuple(bg))
    deco = big.resize((W, H), Image.LANCZOS)
    # заголовок (как build_2417.fmt_F: bold 54, центр y 262, вторая строка красная, без тени)
    t = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(t)
    fnt = _font(54)
    lh = int(fnt.size * 1.12)
    y0 = 262 - lh * len(title) // 2
    for i, s in enumerate(title):
        w = td.textlength(s, font=fnt)
        td.text(((W - w) / 2, y0 + i * lh), s, font=fnt, fill=RED if (i == 1 and len(title) > 1) else (255, 255, 255))
    probs = check_box(W, H, t.getbbox())
    assert not probs, f"F: заголовок вне рамки {probs}"
    deco = Image.alpha_composite(deco.convert("RGBA"), t).convert("RGB")
    _save_once(deco, bgp.name)
    # уголки: снаружи скругления — фон с рамкой, внутри — прозрачно (там реклама)
    inner = Image.new("L", (W, H), 0)
    inner.paste(_rr_mask(F_W, F_H, F_R), (F_X, F_Y))
    rgba = deco.convert("RGBA")
    a = Image.eval(inner, lambda v: 255 - v)
    rgba.putalpha(a)
    cs = F_R + 8
    for p, x, y in corners:
        _save_once(rgba.crop((x, y, x + cs, y + cs)), p.name)
    return bgp, corners


C_OH, C_AH = 760, 1160
C_AW = G._even(W * C_AH / H)                               # 652


def mask_C() -> Path:
    p = LAY / "C_mask.png"
    return p if p.exists() else _save_once(_rr_mask(C_AW, C_AH, 28), p.name)


def cap_layer(cap: list[str], name: str) -> Path:
    """Подпись A (как build_2417.fmt_A: bold 64, центр y 318, белая с тенью) — обрезана по рамке тени."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fnt = _font(64)
    lh = int(fnt.size * 1.12)
    y0 = 318 - lh * len(cap) // 2
    for i, s in enumerate(cap):
        w = d.textlength(s, font=fnt)
        d.text(((W - w) / 2, y0 + i * lh), s, font=fnt, fill=(255, 255, 255))
    probs = check_box(W, H, im.getbbox())
    assert not probs, f"A: подпись вне рамки {probs}"
    im = _shadow(im)
    key = hashlib.md5(json.dumps(cap, ensure_ascii=False).encode()).hexdigest()[:10]
    return _save_once(im, f"A_{key}.png")


# ---------------- звук ----------------
def read_wav(p: Path, start: float = 0.0, length: float | None = None) -> np.ndarray:
    """Любой звук → float32 (n, 2) 48 кГц через ffmpeg (на ноутбуке нет soundfile)."""
    cmd = ["ffmpeg", "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.4f}"]
    if length is not None:
        cmd += ["-t", f"{length:.4f}"]
    cmd += ["-i", str(p), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    r = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def atempo(x: np.ndarray, speed: float) -> np.ndarray:
    if abs(speed - 1) < 1e-6:
        return x
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", "-af", f"atempo={speed}",
                        "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], input=np.ascontiguousarray(x, np.float32).tobytes(),
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


_SOS_BAND = signal.butter(2, [300, 4000], "band", fs=SR, output="sos")


def _env(v: np.ndarray, att: float = 0.008, rel: float = 0.22) -> np.ndarray:
    """Огибающая голоса (дБ) на сетке 1 мс → обратно на сэмплы; быстрая атака, медленный спад."""
    hop = SR // 1000
    m = np.abs(v).max(1)
    n = len(m) // hop
    blk = np.sqrt((m[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(blk + 1e-9)
    out = np.empty(n)
    a, r = np.exp(-1 / (att * 1000)), np.exp(-1 / (rel * 1000))
    cur = -100.0
    for i, x in enumerate(db):
        k = a if x > cur else r
        cur = k * cur + (1 - k) * x
        out[i] = cur
    e = np.interp(np.arange(len(m)), np.arange(n) * hop + hop / 2, out)
    return e


def _rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt((x.astype(np.float64) ** 2).mean()) + 1e-12))


def mix_voice_music(voice: np.ndarray, track: Path, ss: float, music_rel_db: float = -7.0, band_cut_db: float = -12.0,
                    broad_cut_db: float = -2.5) -> np.ndarray:
    """voice — голос + звуки рекламы (уже на итоговой скорости). Музыка с ss той же длины: полоса речи 300 Гц–4 кГц под
    голосом глушится на band_cut_db (динамический эквалайзер), остальное — на broad_cut_db; в паузах музыка во всю силу.
    Уровни: голос (по активной речи) → −18 дБ RMS, музыка (вся) → на music_rel_db ниже голоса."""
    n = len(voice)
    tl = dur(track)
    if ss + n / SR > tl - 0.5:
        ss = max(0.0, tl - n / SR - 0.5)
    m = read_wav(track, ss, n / SR + 0.1)[:n]
    if len(m) < n:
        m = np.pad(m, ((0, n - len(m)), (0, 0)))
    e = _env(voice)
    act = e > -42
    vact = voice[act] if act.sum() > SR // 2 else voice
    vg = 10 ** ((-18 - _rms_db(vact)) / 20)
    voice = voice * vg
    e = e + 20 * np.log10(vg)
    mg = 10 ** ((-18 + music_rel_db - _rms_db(m)) / 20)
    m = m * mg
    band = signal.sosfiltfilt(_SOS_BAND, m, axis=0)
    rest = m - band
    k = np.clip((e - (-44)) / 16, 0, 1)                    # 0 — тишина, 1 — речь громче −28 дБ
    gb = 10 ** (band_cut_db * k / 20)
    gw = 10 ** (broad_cut_db * k / 20)
    music = (rest + band * gb[:, None]) * gw[:, None]
    fo = int(0.6 * SR)
    music[-fo:] *= np.linspace(1, 0, fo)[:, None]
    fi = int(0.08 * SR)
    music[:fi] *= np.linspace(0, 1, fi)[:, None]
    return master(voice + music)


_K1 = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_K2 = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def lufs_np(x: np.ndarray) -> float:
    """BS.1770-4 integrated loudness (48 кГц, стерео): K-фильтр, блоки 400 мс с шагом 100 мс, пороги −70 и −10."""
    y = signal.lfilter(*_K2, signal.lfilter(*_K1, x, axis=0), axis=0)
    p = (y.astype(np.float64) ** 2).sum(1)
    c = np.concatenate([[0.0], np.cumsum(p)])
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    st = np.arange(0, max(1, len(p) - blk + 1), hop)
    ms = (c[st + blk] - c[st]) / blk if len(p) >= blk else np.array([p.mean()])
    lk = -0.691 + 10 * np.log10(ms + 1e-12)
    g = ms[lk > -70]
    if not len(g):
        return -70.0
    rel = -0.691 + 10 * np.log10(g.mean()) - 10
    g2 = ms[lk > rel]
    return float(-0.691 + 10 * np.log10(g2.mean() + 1e-12))


def master(x: np.ndarray, target: float = -14.0, ceil: float = 0.84) -> np.ndarray:
    """Громкость −14 LUFS + ограничитель пиков (−1,5 дБ): огибающая пиков 10 мс, плавная, без щелчков."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    y = x * 10 ** ((target - lufs_np(x)) / 20)
    pk = maximum_filter1d(np.abs(y).max(1), size=int(0.01 * SR))
    gr = np.minimum(1.0, ceil / np.maximum(pk, 1e-9))
    gr = np.minimum(gr, uniform_filter1d(gr, size=int(0.01 * SR)))
    gr = uniform_filter1d(gr, size=int(0.005 * SR))
    y = y * gr[:, None]
    return np.clip(y, -0.99, 0.99).astype(np.float32)


def write_wav(x: np.ndarray, p: Path) -> Path:
    from scipy.io import wavfile
    wavfile.write(str(p), SR, np.ascontiguousarray(x, np.float32))
    return p


def whoosh() -> np.ndarray:
    return read_wav(WHOOSH) * 0.5                          # −6 дБ, как в build_2417.fmt_A


def place(buf: np.ndarray, x: np.ndarray, t: float, g: float = 1.0) -> None:
    i = int(round(t * SR))
    j = min(len(buf), i + len(x))
    if j > i:
        buf[i:j] += x[: j - i] * g


# ---------------- сборка ----------------
def render_A(ad: Path, dest: Path, wav: Path, face: str, fs: float, cap: list[str], flip: bool, speed: float,
             fd: float = 1.6) -> tuple[float, np.ndarray]:
    D = dur(ad)
    total = (fd + D) / speed
    t = cap_layer(cap, dest.stem)
    hf = ",hflip" if flip else ""
    sp = f",setpts=PTS/{speed},fps={FPS}" if speed != 1 else ""
    if ONCE and speed == 1:
        adv, ath = _once(f"A3|{ad.relative_to(ROOT)}|{ad.stat().st_size}", lambda: (dec(ad)[0], f"[0:v]fps={FPS},scale={W}:{H},format=yuv420p,setsar=1,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709[v]"))
        nf = int(round(fd * FPS))
        head = dest.with_name(dest.stem + "_h.mp4")
        lst = dest.with_name(dest.stem + "_h.txt")
        fg = (f"[0:v]setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}{hf},format=yuv420p[f];[1:v]format=yuva420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[tt];"
              f"[f][tt]overlay=0:0:shortest=1,setsar=1,trim=end_frame={nf},setpts=N/{FPS}/TB,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709[v]")
        try:
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{fs:.2f}", "-t", f"{fd + 0.3:.2f}", "-threads", "2", "-i", str(GEN / f"{face}.mp4"), "-i", str(t),
                 "-filter_complex", fg, "-map", "[v]", "-an", "-r", str(FPS), *_venc_once(), *G.CLEAN, str(head)], head)
            if packets(head) != nf:                       # лишний кадр в начале сдвинул бы рекламу относительно звука
                raise RuntimeError(f"вступление A: кадров {packets(head)} вместо {nf}")
            lst.write_text("".join(f"file '{x.as_posix()}'\n" for x in (head, adv)), encoding="utf-8")
            _mux(["-f", "concat", "-safe", "0", "-i", str(lst)], wav, dest, total)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(dest), "-an", "-frames:v", str(nf + 30), "-vf", "scale=54:96:flags=area", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True)
        finally:
            head.unlink(missing_ok=True)
            lst.unlink(missing_ok=True)
        j = np.frombuffer(raw.stdout, np.uint8).reshape(-1, 96, 54, 3)          # вступление + секунда за стыком — из готового файла
        if len(j) != nf + 30 or raw.stderr.strip():
            raise RuntimeError(f"стык A: кадров {len(j)} {raw.stderr[-200:]!r}")
        dj = np.abs(j[nf:].astype(np.int16) - ath[:30].astype(np.int16)).mean()
        if dj > 4:
            raise RuntimeError(f"стык A: реклама после вступления не та ({dj:.1f})")
        return total, np.concatenate([j[:nf], ath])
    fg = (f"[0:v]trim=0:{fd},setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}{hf},format=yuv420p[f];"
          f"[2:v]format=yuva420p[tt];[f][tt]overlay=0:0:shortest=1,setsar=1[fa];"
          f"[1:v]fps={FPS},format=yuv420p,setsar=1[ad];[fa][ad]concat=n=2:v=1:a=0{sp}{TH};[3:a]anull[a]")
    th = run(["ffmpeg", "-v", "error", "-y", "-ss", f"{fs:.2f}", "-t", f"{fd + 0.3:.2f}", "-i", str(GEN / f"{face}.mp4"),
              *dec(ad)[0], "-loop", "1", "-framerate", str(FPS), "-t", f"{fd + 0.2:.2f}", "-i", str(t),
              "-i", str(wav), "-filter_complex", fg, *outs(dest, total)], dest)
    return total, th


def render_F(ad: Path, dest: Path, wav: Path, title: list[str], bg: tuple, speed: float) -> tuple[float, np.ndarray]:
    D = dur(ad)
    total = D / speed
    bgp, corners = layers_F(title, bg)
    sp = f"setpts=PTS/{speed}," if speed != 1 else ""
    bk = bake(ad, "F", bg) if speed == 1 else None
    if bk and ONCE:
        v, vth = _once(f"F2|{bk.name}|{bgp.name}", lambda: ([*_bdec(bk), "-i", str(bgp)],
                       f"[1:v]format=yuv420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[bg];[0:v]setsar=1,format=yuv420p[ad];"
                       f"[bg][ad]overlay={FB[0]}:{FB[1]}:shortest=1,setsar=1[v]"))
        _mux(["-i", str(v)], wav, dest, total)
        return total, vth
    if bk:                                               # рамка и уголки уже в слое — одна накладка
        fg = (f"[1:v]format=yuv420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[bg];[0:v]setsar=1,format=yuv420p[ad];"
              f"[bg][ad]overlay={FB[0]}:{FB[1]}:shortest=1,setsar=1{TH};[2:a]anull[a]")
        th = run(["ffmpeg", "-v", "error", "-y", *_bdec(bk), "-i", str(bgp), "-i", str(wav), "-filter_complex", fg, *outs(dest, total)], dest)
        return total, th
    a0, p0 = dec(ad, resize=(F_W, F_H))
    ins = [*a0, "-i", str(bgp)]
    for p, _, _ in corners:
        ins += ["-i", str(p)]
    ins += ["-i", str(wav)]
    fg = (f"[1:v]format=yuv420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[bg];"
          f"[0:v]{p0}{sp}fps={FPS},format=yuv420p[ad];[bg][ad]overlay={F_X}:{F_Y}:shortest=1[c0]")
    last = "c0"
    for i, (_, x, y) in enumerate(corners):            # уголок переводится в yuva420p один раз, дальше повторяется
        fg += (f";[{2 + i}:v]format=yuva420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[k{i}];"
               f"[{last}][k{i}]overlay={x}:{y}:shortest=1[c{i + 1}]")
        last = f"c{i + 1}"
    fg += f";[{last}]setsar=1{TH};[6:a]anull[a]"
    th = run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, *outs(dest, total)], dest)
    return total, th


def render_C(ad: Path, dest: Path, wav: Path, slime: Path, slime_t0: float, crop_y: int, mirror: bool,
             speed: float) -> tuple[float, np.ndarray]:
    D = dur(ad)
    total = D / speed
    t0 = max(0.0, min(slime_t0, dur(slime) - total - 1.5))
    sp = f"setpts=PTS/{speed}," if speed != 1 else ""
    hf = ",hflip" if mirror else ""
    bk = bake(ad, "C") if speed == 1 else None
    a0, p0 = (_bdec(bk), "") if bk else dec(ad, resize=(C_AW, C_AH))
    a1, p1 = _gdec(slime, crop=(0, crop_y, W, C_OH), ss=t0) or dec(slime, crop=(0, crop_y, W, C_OH), ss=t0)
    ins = [*a0, *a1, "-i", str(mask_C()), "-i", str(wav)]
    fg = (f"[0:v]setsar=1,format=yuv420p[adpart];[2:v]nullsink;" if bk else f"[0:v]{p0}{sp}fps={FPS},format=yuv420p,split[a1][a2];"
          f"[a1]scale=270:480:flags=fast_bilinear,crop=270:290:0:95,boxblur=10:2,eq=brightness=-0.18:saturation=0.8,"
          f"scale={W}:{C_AH}:flags=fast_bilinear,format=yuv420p[bg];"
          f"[2:v]format=gray,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N[mk];[a2]format=yuva420p[af];[af][mk]alphamerge[afr];"
          f"[bg][afr]overlay={(W - C_AW) // 2}:0:shortest=1[adpart];") + (
          f"[1:v]{p1}fps={FPS}{hf},setsar=1,format=yuv420p[op];[op][adpart]vstack=inputs=2:shortest=1,setsar=1{TH};"
          f"[3:a]anull[a]")
    th = run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, *outs(dest, total)], dest)
    return total, th


def probe(p: Path) -> tuple[int, int, float, float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-show_entries", "format=duration", "-of", "json", str(p)], capture_output=True, text=True).stdout
    d = json.loads(r)
    s = d["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return s["width"], s["height"], int(a) / int(b), float(d["format"]["duration"])


def lufs(p: Path) -> float:
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(p), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    ln = [x.strip() for x in r.splitlines() if x.strip().startswith("I:")]
    return float(ln[-1].split()[1]) if ln else -99.0


def thumbs(p: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *G.gpu_input(p, resize=(54, 96)), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)


def bad_count(p: Path) -> int:
    th = thumbs(p)
    return len(G.bad_frames_arr(th)) if len(th) else 10 ** 6


def runs(th: np.ndarray, thr: float = 0.6) -> tuple[int, list[int]]:
    """Самая длинная серия одинаковых подряд кадров и пустые кадры (зелёные/чёрные)."""
    x = th.astype(np.int16)
    d = np.abs(x[1:] - x[:-1]).mean(axis=(1, 2, 3)) if len(x) > 1 else np.zeros(0)
    best = cur = 0
    for v in d:
        cur = cur + 1 if v < thr else 0
        best = max(best, cur)
    m = x.mean(axis=(1, 2))
    empty = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    return best, empty


def packets(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout
    return int(r.strip() or 0)


FREEZE_MAX = 75                                   # 2,5 с одинаковых кадров подряд — «замерло» (если в рекламе не так)


_SRC: dict = {}


def src_marks(ad: Path) -> tuple[set, set]:
    """Своё в самой рекламе (по кадрам рекламы): почти-повторы (разница с предыдущим < 0,45) и пустые/чёрные кадры.
    Такие кадры в готовом ролике — не сбой сборки (2636, 28.12: перекодированные рекламы с повторами и чёрным концом)."""
    k = str(ad)
    if k not in _SRC:
        x = thumbs(ad).astype(np.int16)
        d = np.abs(np.diff(x.mean(axis=3), axis=0)).mean(axis=(1, 2))
        near = {i + 1 for i, v in enumerate(d) if v < 0.45}
        m = x.mean(axis=(1, 2))
        empty = {i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8}
        _SRC[k] = (near, empty)
    return _SRC[k]


def check(p: Path, want: float, th: np.ndarray, base_bad=None, speed: float = 1.0, src=None, lead: int = 0,
          face=None) -> str:
    """th — миниатюры кадров, отданных в кодировщик. base_bad() — (плохих в рекламе, самая длинная серия) по запросу.
    src — src_marks(реклама), lead — кадров до рекламы (лицо в A): кадр b готового = кадр b − lead рекламы.
    face — (почти-повторы клипа лица, кадр начала): лица сгенерированы ~24 к/с → повтор каждого 5-го кадра — своё."""
    def own(b: int, sets) -> bool:
        if face is not None and b < lead:
            return any((b + face[1] + o) in face[0] for o in (-1, 0, 1))
        return any((b - lead + o) in s for s in sets for o in (-1, 0, 1))
    w, h, fps, D = probe(p)
    if (w, h) != (W, H) or abs(fps - FPS) > 0.01:
        return f"формат {w}×{h} {fps}"
    if abs(D - want) > 0.25:
        return f"длительность {D:.2f} вместо {want:.2f}"
    n = packets(p)
    if abs(n - len(th)) > 1 or abs(n / FPS - want) > 0.25:
        return f"кадров в файле {n}, собрано {len(th)}, ждали {want * FPS:.0f}"
    lo = lufs(p)
    if not -17 <= lo <= -12:
        return f"громкость {lo:.1f} LUFS"
    best, empty = runs(th)
    if src is not None:
        empty = [e for e in empty if not own(e, [src[1]])]
    if empty:
        return f"пустые кадры {empty[:5]}"
    if speed != 1:
        # после ускорения правило «повтор посреди движения» ловит удержания анимаций рекламы (2601, 24.12):
        # пустые/зелёные/чёрные кадры и «замирание» дольше, чем в самой рекламе
        if best > FREEZE_MAX and base_bad is not None and best > base_bad()[1] + 3:
            return f"замирание {best} кадров"
        return ""
    if src is not None:
        nb = [b for b in G.bad_frames_arr(th) if not own(b, src)]
        return f"кадры: {len(nb)} плохих не из рекламы {nb[:6]}" if len(nb) > 6 else ""
    nb = len(G.bad_frames_arr(th))
    bb = base_bad()[0] if base_bad is not None else 0
    if nb > bb + 6:
        return f"кадры: {nb} плохих (в рекламе {bb})"
    return ""
