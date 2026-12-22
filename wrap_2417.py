"""POST-2417: обёртки готового ролика ES YA на видеокарте (torch) — креатор реагирует В ТАКТ рекламе.

Такты ролика берутся из самого ролика (телефон на весь экран, ответ, оранжевая концовка); под каждый такт из ОДНОГО
ролика-реакции (один человек) берётся кусок с нужной эмоцией (смотрит спокойно / удивился / улыбается), рот при этом
не говорит (звук креатора выключен). Склейки у креатора — на склейках рекламы, крупность чередуется (1,0 ↔ 1,18).

  B  окно-реакция сверху справа; когда телефон на весь экран — реклама плавно уменьшается, окно ничего не закрывает
  D1 креатор сверху (40 %) / реклама снизу      D2 реклама сверху / креатор снизу
  E  креатор (вырезан по силуэту) выскакивает снизу на 0,8 с ровно на ударах: зацепка, ответ, концовка
  I  слайм сверху / реклама снизу + полоска до конца ролика и таймер на стыке
"""
from __future__ import annotations

import os
import json
import math
import queue
import subprocess
import threading
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont

import react_lib_2417 as RL
from core import gpu_ffmpeg as G
from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
try:   # ожидание видеокарты — сном, а не крутящимся ядром процессора (иначе 8 сборок съедают весь процессор)
    import ctypes as _ct
    import glob as _gl
    _dl = _gl.glob(str(Path(torch.__file__).parent / "lib" / "cudart64_*.dll"))
    if _dl:
        _ct.CDLL(_dl[0]).cudaSetDeviceFlags(4)          # cudaDeviceScheduleBlockingSync
except Exception:  # noqa: BLE001
    pass
DEV = torch.device("cuda")
W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output/_work/2417"
RED = (252, 63, 29)
FONT = ROOT / "fonts/ys_yandex/4_display-bold.woff2"


# ---------- такты рекламы ----------
@dataclass
class Beats:
    dur: float
    spans: list            # [(t0, t1)] телефон на весь экран
    t_ans: float           # появился ответ
    t_out: float           # телефон ушёл
    t_card: float          # оранжевая концовка
    cuts: list             # склейки внутри рекламы (резкая смена кадра)

    def segments(self, max_len: float = 4.2) -> list[tuple[float, float, str]]:
        """Куски с нужной эмоцией креатора: (t0, t1, метка). Длинные спокойные такты режутся по склейкам рекламы,
        а если склеек нет — поровну, не длиннее max_len (у креатора — «джамп-кат» со сменой крупности)."""
        (a0, a1), (b0, b1) = self.spans[0], self.spans[-1]
        seg = [(0.0, a0, "calm"), (a0, a1, "calm"), (a1, b0, "calm"), (b0, self.t_ans - 0.1, "calm"),
               (self.t_ans - 0.1, self.t_ans + 2.6, "surprise"), (self.t_ans + 2.6, b1, "smile"),
               (b1, self.dur, "smile")]
        out = []
        for x, y, k in seg:
            if y - x <= 0.25:
                continue
            pts = [x] + [c for c in self.cuts if x + 1.2 < c < y - 1.2] + [y]
            for u, v in zip(pts, pts[1:]):
                m = max(1, math.ceil((v - u) / max_len)) if k in ("calm", "smile") else 1
                for i in range(m):
                    out.append((round(u + (v - u) * i / m, 2), round(u + (v - u) * (i + 1) / m, 2), k))
        return out


BEATS_DIR = ROOT / "output/_work/2417/beats"
BEATS_KEY = lambda ad: f"{Path(ad).stem}.npy"   # noqa: E731 — 2550: ключ с папкой (одинаковые имена реклам в разных партиях)


def beats(ad: Path) -> Beats:
    """Такты рекламы; кадры 108×192 @10 к/с берутся из кэша (beats_2417_cache.py считает их заранее на ноутбуке)."""
    w, h = 108, 192
    cf = BEATS_DIR / BEATS_KEY(ad)
    if cf.exists():
        raw = np.load(cf).tobytes()
    else:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(ad), "-vf", f"fps=10,scale={w}:{h}",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        try:
            BEATS_DIR.mkdir(parents=True, exist_ok=True)
            tmp = cf.with_suffix(f".{threading.get_ident()}.tmp.npy")
            np.save(tmp, np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3))
            tmp.replace(cf)
        except Exception:  # noqa: BLE001
            pass
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(np.int16)
    n = len(fr)
    gray = fr.mean(3)
    top = gray[:, 22:52, 14:94]
    dark = (top < 40).mean((1, 2)) > 0.6
    spans, s = [], None
    for i, d in enumerate(list(dark) + [False]):
        if d and s is None:
            s = i
        if not d and s is not None:
            if i - s >= 3:
                spans.append((s / 10, i / 10))
            s = None
    org = ((fr[..., 0] > 200) & (fr[..., 1] < 140) & (fr[..., 2] < 100)).mean((1, 2)) > 0.45
    t_card = next((i / 10 for i in range(n) if org[i] and i / 10 > spans[-1][1]), n / 10)
    b0, b1 = spans[-1]
    # ответ появляется за 4,9 с до ухода телефона (план ES YA: t_out = t_ans + 3,75 + 1,3; проверено по кадрам)
    t_ans = b1 - 4.9
    d = np.abs(np.diff(gray, axis=0)).mean((1, 2))
    cuts = [round((i + 1) / 10, 2) for i in range(1, len(d) - 1) if d[i] > 22 and d[i] > 3 * max(d[i - 1], d[i + 1])]
    return Beats(dur=G_dur(ad), spans=spans, t_ans=t_ans, t_out=b1, t_card=t_card, cuts=cuts)


def G_dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


# ---------- подбор кусков реакции ----------
def clip_ok(Fe: dict, a: int, b: int, muted: bool = True, talk_max: float = 0.12) -> bool:
    if b > len(Fe["face"]):
        return False
    face = Fe["face"][a:b]
    if face.mean() < 0.97 or (Fe["nfaces"][a:b] > 1).mean() > 0.05:
        return False
    if muted and (Fe["talk"][a:b] > 0.07).mean() > talk_max:
        return False
    sz = Fe["size"][a:b]
    if sz.max() > 1.8 * max(1e-3, sz.min()):          # человек сильно приблизился/отошёл
        return False
    return True


def seg_score(Fe: dict, a: int, b: int, kind: str) -> float:
    if kind == "calm":
        return float(Fe["calm"][a:b].mean() - Fe["move"][a:b].mean() * 2)
    if kind == "smile":
        return float(np.percentile(Fe["smile"][a:b], 70) - Fe["talk"][a:b].mean())
    # удивление: в первые 0,3 с спокойно, к 0,5–1,2 с — пик
    on = max(a + 1, a + 3)
    pre = Fe["surprise"][a:on].mean() + Fe["smile"][a:on].mean() * 0.3
    peak = Fe["surprise"][a + 4:min(b, a + 13)].max() if b > a + 5 else 0
    return float(peak - pre * 0.7)


def plan_track(clips: dict, segs: list[tuple[float, float, str]], afps: int = 10) -> tuple[float, list] | None:
    """clips: {имя ролика: признаки} одного человека (одна локация). Для каждого такта — (ролик, начало, зеркало).
    Сначала куски без повторов; если материала не хватает — кусок может повториться, но не ближе 12 с по рекламе
    и зеркально (в окне/половине кадра повтор не узнаётся)."""
    used: dict[str, list] = {k: [] for k in clips}     # (a, b, t рекламы)
    out = [None] * len(segs)
    order = sorted(range(len(segs)), key=lambda i: ({"surprise": 0, "smile": 1, "calm": 2}[segs[i][2]], segs[i][0]))
    total = 0.0
    for i in order:
        t0, t1, kind = segs[i]
        L = int(math.ceil((t1 - t0) * afps)) + 1
        for reuse in (False, True):
            best, bs = None, -9.0
            for name, Fe in clips.items():
                n = len(Fe["face"])
                for a in range(HEAD_SKIP.get(name, 0), n - L, 2):
                    b = a + L
                    hit = [u for u in used[name] if a < u[1] + 2 and b > u[0] - 2]
                    if hit and (not reuse or any(abs(u[2] - t0) < REUSE_GAP for u in hit)):
                        continue
                    # на удивлении губы приоткрываются («о») — это не речь, допускаем больше
                    if not clip_ok(Fe, a, b, talk_max=0.3 if kind == "surprise" else 0.12):
                        continue
                    sc = seg_score(Fe, a, b, kind) - (0.15 if hit else 0)
                    if sc > bs:
                        best, bs = (name, a, len(hit) % 2 == 1), sc
            if best:
                break
        if best is None:
            return None
        used[best[0]].append((best[1], best[1] + L, t0))
        out[i] = (best[0], best[1] / afps, best[2])
        total += bs
    return total / len(segs), out


REUSE_GAP = 6.0                               # повтор куска — не ближе 8 с по рекламе и зеркально
HEAD_SKIP: dict[str, int] = {}               # ролик → сколько кадров (10/с) пропустить в начале
PEOPLE: dict[str, list[str]] = {}          # человек → его ролики (заполняет people())


def library() -> dict[str, dict]:
    lib = {}
    for jp in sorted((WORK / "react").glob("*.json")):
        j = json.loads(jp.read_text(encoding="utf-8"))
        lib[jp.stem] = {"j": j, "F": RL.features(j)}
    return lib


def best_people(lib: dict, segs, k: int = 8) -> list[tuple[float, str, list]]:
    res = []
    for person, names in PEOPLE.items():
        r = plan_track({n: lib[n]["F"] for n in names if n in lib}, segs)
        if r:
            res.append((r[0], person, r[1]))
    return sorted(res, key=lambda x: -x[0])[:k]


# ---------- кадры ----------
class PinRing:
    """Кольцо закреплённых буферов: копия в видеокарту не ждёт видеокарту (иначе каждый кадр — остановка конвейера)."""

    def __init__(self, n: int, k: int = 4):
        self.pins = [torch.empty(n, dtype=torch.uint8).pin_memory() for _ in range(k)]
        self.evs: list = [None] * k
        self.i = 0

    def take(self) -> torch.Tensor:
        ev = self.evs[self.i]
        if ev is not None:
            ev.synchronize()                       # копия из этого буфера (k кадров назад) уже ушла
        return self.pins[self.i]

    def up(self, pin: torch.Tensor) -> torch.Tensor:
        g = pin.to(DEV, non_blocking=True)
        ev = torch.cuda.Event(blocking=True)
        ev.record()
        self.evs[self.i] = ev
        self.i = (self.i + 1) % len(self.pins)
        return g


_CODEC: dict = {}


def _cuvid(path: Path) -> str:
    """Распаковщик видеокарты под кодек файла (h264/hevc/vp9/av1)."""
    k = str(path)
    if k not in _CODEC:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", k], capture_output=True, text=True)
        _CODEC[k] = r.stdout.strip().split(",")[0] or "h264"
    return {"hevc": "hevc_cuvid", "vp9": "vp9_cuvid", "av1": "av1_cuvid", "mpeg4": "mpeg4_cuvid"}.get(_CODEC[k], "h264_cuvid")


class FrameReader:
    """Последовательные кадры видео: NVDEC → nv12 в обычной памяти (без перевода в RGB процессором) → видеокарта → RGB."""

    def __init__(self, path: Path, t0: float = 0.0, dur: float | None = None, size: tuple[int, int] | None = None,
                 fps: int = FPS, crop: tuple[int, int, int, int] | None = None, dec: tuple[int, int] | None = None):
        """dec=(w, h): обрезка crop=(верх, низ, лево, право) и уменьшение прямо в распаковщике (h264_cuvid -crop -resize),
        в видеокарту приходит уже маленький кадр — меньше работы на каждом кадре."""
        if dec:
            w, h = dec
            self.w, self.h = w, h
            vf = f"fps={fps}"
            cmd = ["ffmpeg", "-v", "error", "-c:v", _cuvid(path)]
            if crop:
                cmd += ["-crop", "x".join(str(int(c)) for c in crop)]
            cmd += ["-resize", f"{w}x{h}", "-ss", f"{t0:.3f}"]
        else:
            sw, sh = RL.probe(path)[:2]
            w, h = size or (sw, sh)
            self.w, self.h = w, h
            vf = f"fps={fps}" + (f",scale={w}:{h}:flags=bicubic" if (w, h) != (sw, sh) else "")
            cmd = ["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{t0:.3f}"]
        if dur:
            cmd += ["-t", f"{dur + 0.5:.3f}"]
        cmd += ["-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "nv12", "-"]
        self.n = w * h * 3 // 2
        if os.environ.get("W2417_TCP") != "1":
            self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.n * 4)
        else:                                          # кадры по TCP: труба Windows ~60 МБ/с (core/tcp_io.py, 22.12)
            from core import tcp_io
            self.p = tcp_io.PopenOut(cmd, stderr=subprocess.DEVNULL)
        self.ring = PinRing(self.n)
        self.last = None
        self.keep: list | None = None

    def next(self) -> torch.Tensor:
        pin = self.ring.take()
        mv, got = memoryview(pin.numpy()), 0
        while got < self.n:
            r = self.p.stdout.readinto(mv[got:])
            if not r:
                break
            got += r
        if got == self.n:
            self.last = nv12_rgb(self.ring.up(pin), self.h, self.w)
            if self.keep is not None:                   # уменьшенные кадры исходника — для проверки повторов
                self.keep.append(F.interpolate(self.last.permute(2, 0, 1)[None], size=(96, 54), mode="area")[0]
                                 .permute(1, 2, 0).round().clamp(0, 255).byte())
        return self.last

    def close(self):
        self.p.kill()


_M = torch.tensor([[65.481, 128.553, 24.966], [-37.797, -74.203, 112.0], [112.0, -93.786, -18.214]], device=DEV) / 255.0


_MI = torch.linalg.inv(_M)
_OFF = torch.tensor([16.0, 128.0, 128.0], device=DEV)[:, None, None]


_mi = _MI.tolist()
_mf = _M.tolist()


def nv12_rgb(b: torch.Tensor, h: int, w: int) -> torch.Tensor:
    """nv12 (uint8, на видеокарте) → RGB float h×w×3 (0…255); обратное to_yuv (BT.601): неизменённые места не меняются."""
    y = b[:h * w].view(h, w).float() - 16
    uv = b[h * w:].view(h // 2, w // 2, 2).permute(2, 0, 1)[None].float() - 128
    uv = F.interpolate(uv, scale_factor=2, mode="nearest")[0]
    u, v = uv[0], uv[1]
    out = torch.empty(h, w, 3, device=DEV)
    for c in range(3):
        out[..., c] = y * _mi[c][0] + u * _mi[c][1] + v * _mi[c][2]
    return out.clamp_(0, 255)


def to_yuv(fr: torch.Tensor) -> torch.Tensor:
    x = fr.float().clamp(0, 255)
    r, g, b_ = x[..., 0], x[..., 1], x[..., 2]
    y = r * _mf[0][0] + g * _mf[0][1] + b_ * _mf[0][2] + 16
    u = r * _mf[1][0] + g * _mf[1][1] + b_ * _mf[1][2]
    v = r * _mf[2][0] + g * _mf[2][1] + b_ * _mf[2][2]
    uv = (F.avg_pool2d(torch.stack([u, v])[None], 2)[0] + 128).permute(1, 2, 0)      # nv12: U и V через один
    return torch.cat([y.round_().clamp_(0, 255).byte().reshape(-1), uv.round_().clamp_(0, 255).byte().reshape(-1)])


THUMBS: dict = {}
AD_THUMBS: dict = {}       # поток → кадры 96×54 рекламы (для повторов в самой рекламе)          # поток → кадры 96×54 последнего собранного ролика


class Writer:
    def __init__(self, out: Path):
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}",
                                   "-r", str(FPS), "-i", "-", "-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr",
                                   "-cq", "20", "-maxrate", "14M", "-bufsize", "28M", "-f", "h264", str(out)], stdin=subprocess.PIPE) \
            if os.environ.get("W2417_TCP") != "1" else __import__("core.tcp_io", fromlist=["x"]).PopenIn(
                ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                 "-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr", "-cq", "20", "-maxrate", "14M", "-bufsize", "28M",
                 "-f", "h264", str(out)])
        self.q: queue.Queue = queue.Queue(maxsize=8)
        self.th_: list = []
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        pin = None
        while (it := self.q.get()) is not None:
            b, ev = it
            ev.synchronize()
            if pin is None:
                pin = torch.empty(b.numel(), dtype=torch.uint8).pin_memory()
            pin.copy_(b)                                   # в закреплённую память — вдвое быстрее обычной
            self.p.stdin.write(memoryview(pin.numpy()))

    def put(self, fr: torch.Tensor):
        # уменьшенная копия каждого кадра для проверки повторов/пустых кадров — без второй распаковки готового файла
        self.th_.append(F.interpolate(fr.permute(2, 0, 1)[None].float(), size=(96, 54), mode="area")[0]
                        .permute(1, 2, 0).round().clamp(0, 255).byte())
        y = to_yuv(fr)
        ev = torch.cuda.Event(blocking=True)
        ev.record()                                       # свой поток видеокарты у каждой сборки — ждём именно его
        self.q.put((y, ev))

    def close(self):
        self.q.put(None)
        self.th.join()
        self.p.stdin.close()
        if self.th_:
            THUMBS[threading.get_ident()] = torch.stack(self.th_).cpu().numpy()
        return self.p.wait()


def rrect(h: int, w: int, r: float, soft: float = 1.5) -> torch.Tensor:
    y = torch.arange(h, device=DEV).float()[:, None] + 0.5
    x = torch.arange(w, device=DEV).float()[None] + 0.5
    dx = torch.clamp(torch.maximum(r - x, x - (w - r)), min=0)
    dy = torch.clamp(torch.maximum(r - y, y - (h - r)), min=0)
    return torch.clamp(0.5 - (torch.sqrt(dx * dx + dy * dy) - r) / soft, 0, 1)


def soft_shadow(mask: torch.Tensor, pad: int = 40, k: int = 25, a: float = 0.5) -> torch.Tensor:
    """Мягкая тень маски; размытие считается в 1/4 размера (тень размытая — разницы не видно, в 50 раз дешевле)."""
    s = F.pad(mask[None, None].float(), (pad, pad, pad, pad))
    h, w = s.shape[-2:]
    q = F.avg_pool2d(s, 4, ceil_mode=True)
    kk = max(3, (k // 4) | 1)
    for _ in range(3):
        q = F.avg_pool2d(q, kk, stride=1, padding=kk // 2, count_include_pad=True)
    return F.interpolate(q, size=(h, w), mode="bilinear", align_corners=False)[0, 0] * a


def resize(img: torch.Tensor, h: int, w: int) -> torch.Tensor:
    return F.interpolate(img.permute(2, 0, 1)[None].float(), size=(h, w), mode="bilinear", align_corners=False,
                         antialias=True)[0].permute(1, 2, 0)


def blur_bg(img: torch.Tensor, dark: float = 0.55, size: tuple[int, int] | None = None) -> torch.Tensor:
    x = img.permute(2, 0, 1)[None].float()
    s = F.interpolate(x, size=(img.shape[0] // 12, img.shape[1] // 12), mode="area")
    for _ in range(3):
        s = F.avg_pool2d(F.pad(s, (3, 3, 3, 3), mode="replicate"), 7, stride=1)
    return F.interpolate(s, size=size or img.shape[:2], mode="bilinear", align_corners=False)[0].permute(1, 2, 0) * dark


def blend(dst: torch.Tensor, src: torch.Tensor, a: torch.Tensor | float, y: int, x: int) -> None:
    """Вклейка src (h×w×3 float) с альфой a (h×w или число) в dst (float) в точку (y, x) с обрезкой по краям."""
    h, w = src.shape[:2]
    y0, y1, x0, x1 = max(0, y), min(dst.shape[0], y + h), max(0, x), min(dst.shape[1], x + w)
    if y0 >= y1 or x0 >= x1:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    if isinstance(a, torch.Tensor):
        aa = a[y0 - y:y1 - y, x0 - x:x1 - x, None]
        dst[y0:y1, x0:x1] = dst[y0:y1, x0:x1] * (1 - aa) + s * aa
    else:
        dst[y0:y1, x0:x1] = dst[y0:y1, x0:x1] * (1 - a) + s * a


def darken(dst: torch.Tensor, a: torch.Tensor, y: int, x: int) -> None:
    blend(dst, torch.zeros(*a.shape, 3, device=DEV), a, y, x)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


# ---------- креатор: кусок по плану, кадр вокруг лица ----------
CUTS: dict = {}            # заготовки креаторов (npy, общие на все потоки)


class Creator:
    """Кадры креатора по плану (такт рекламы → кусок ролика-реакции), вырез вокруг лица под окно w×h."""

    def __init__(self, lib: dict, segs: list, picks: list, mirror: bool = False, half: bool = False):
        self.lib, self.segs, self.picks, self.mirror, self.half = lib, segs, picks, mirror, half
        self.k, self.rd, self.t_in, self.j = -1, None, 0.0, None

    def frame(self, t: float) -> tuple[torch.Tensor, np.ndarray, int]:
        """(кадр креатора, рамка лица в долях [x0,y0,x1,y1] сглаженная, номер куска)."""
        k = next((i for i, (a, b, _) in enumerate(self.segs) if a <= t < b), len(self.segs) - 1)
        if k != self.k:
            if self.rd:
                self.rd.close()
            a, b, _ = self.segs[k]
            name, st0, self.flip = self.picks[k]
            self.j = self.lib[name]["j"]
            if self.half:
                self.rd = None                         # кадры из готовой заготовки npy (как BC) — без распаковки
            else:
                self.rd = FrameReader(ROOT / self.j["src"], st0, b - a + 0.5, (self.j["w"], self.j["h"]))
            self.k, self.t_in = k, 0
        if self.half:
            name = self.picks[k][0]
            if name not in CUTS:
                CUTS[name] = np.load(CUT_DIR / f"{name}.npy", mmap_mode="r")
            fr, box, k = self.cut_frame(t, CUTS)
            return fr[..., :3].float(), box, k
        fr = self.rd.next()
        st = self.picks[k][1] + (t - self.segs[k][0])
        box = self.face_box(st)
        self.t_in += 1
        if self.mirror != self.flip:
            fr = fr.flip(1)
            box = np.array([1 - box[2], box[1], 1 - box[0], box[3]])
        return fr, box, k

    def cut_frame(self, t: float, cuts: dict) -> tuple[torch.Tensor, np.ndarray, int]:
        """Как frame(), но кадр берётся из заготовки bake_cuts (RGBA 540×960, силуэт посчитан заранее) — без RVM."""
        k = next((i for i, (a, b, _) in enumerate(self.segs) if a <= t < b), len(self.segs) - 1)
        a = self.segs[k][0]
        name, st0, flip = self.picks[k]
        self.j = self.lib[name]["j"]
        st = st0 + (t - a)
        arr = cuts[name]
        if getattr(self, "ring", None) is None:
            self.ring = PinRing(int(np.prod(arr.shape[1:])))
        pin = self.ring.take()
        pin.numpy()[:] = arr[min(len(arr) - 1, int(round(st * FPS)))].reshape(-1)
        fr = self.ring.up(pin).view(*arr.shape[1:])
        box = self.face_box(st)
        if self.mirror != flip:
            fr = fr.flip(1)
            box = np.array([1 - box[2], box[1], 1 - box[0], box[3]])
        return fr, box, k

    def face_box(self, st: float, win: float = 0.8) -> np.ndarray:
        """Рамка лица, усреднённая за ±win с (без дрожи)."""
        afps = self.j["afps"]
        f = self.j["f"]
        i = int(st * afps)
        a, b = max(0, i - int(win * afps)), min(len(f), i + int(win * afps) + 1)
        bb = [r["b"] for r in f[a:b] if r]
        if not bb:
            bb = [r["b"] for r in f if r][:1] or [[0.3, 0.2, 0.7, 0.5]]
        return np.median(np.array(bb), 0)

    def close(self):
        if self.rd:
            self.rd.close()


def drift(t: float, amp: float = 1.0) -> tuple[float, float]:
    """Лёгкое «с рук» покачивание (доли выреза): медленные несоизмеримые синусы, без рывков."""
    dx = 0.010 * math.sin(2 * math.pi * 0.23 * t + 0.4) + 0.006 * math.sin(2 * math.pi * 0.61 * t + 1.3)
    dy = 0.008 * math.sin(2 * math.pi * 0.19 * t + 2.1) + 0.005 * math.sin(2 * math.pi * 0.53 * t)
    return dx * amp, dy * amp


def face_crop(fr: torch.Tensor, box: np.ndarray, out_h: int, out_w: int, face_frac: float, zoom: float = 1.0,
              eye_y: float = 0.40, shift: tuple[float, float] = (0.0, 0.0)) -> torch.Tensor:
    """Вырез out_w×out_h из кадра: лицо занимает face_frac высоты выреза (× zoom), глаза на eye_y высоты."""
    fh, fw = fr.shape[:2]
    face_h = (box[3] - box[1]) * fh
    ch = min(fh, face_h / face_frac / zoom)
    cw = ch * out_w / out_h
    if cw > fw:
        cw = fw
        ch = cw * out_h / out_w
    cx = (box[0] + box[2]) / 2 * fw
    cy = box[1] * fh + face_h * 0.42
    x0 = min(max(0, cx - cw / 2 + shift[0] * cw), fw - cw)
    y0 = min(max(0, cy - ch * eye_y + shift[1] * ch), fh - ch)
    crop = fr[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
    return resize(crop, out_h, out_w)


# ---------- текст ----------
def text_img(s: str, px: int, color=(255, 255, 255), outline: int = 0) -> torch.Tensor:
    f = ImageFont.truetype(str(FONT), px)
    d = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    x0, y0, x1, y1 = d.textbbox((0, 0), s, font=f, stroke_width=outline)
    im = Image.new("RGBA", (x1 - x0 + 4, y1 - y0 + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((2 - x0, 2 - y0), s, font=f, fill=color, stroke_width=outline, stroke_fill=(0, 0, 0))
    return torch.from_numpy(np.asarray(im)).to(DEV).float()


def put_rgba(dst: torch.Tensor, rgba: torch.Tensor, y: int, x: int) -> None:
    blend(dst, rgba[..., :3], rgba[..., 3] / 255, y, x)


# ---------- форматы ----------
def render(fmt: str, ad: Path, dest: Path, creator: str | None, lib: dict, *, mirror=False, other: Path | None = None,
           other_t0: float = 0.0, log=print, opts: dict | None = None) -> dict:
    opts = opts or {}
    Bt = beats(ad) if fmt not in ("A", "C", "F", "I") else None     # A/C/F/I такты рекламы не нужны
    D = Bt.dur if Bt else G_dur(ad)
    segs = Bt.segments() if Bt else []
    info = {"fmt": fmt, "ad": ad.name, "beats": Bt.__dict__ if Bt else None, "segs": segs}
    cr = None
    if creator and fmt in ("B", "D1", "D2"):
        names = PEOPLE[creator]
        r = plan_track({k: lib[k]["F"] for k in names}, segs)
        assert r, f"{creator}: нет кусков под такты"
        info["creator"], info["picks"], info["score"] = creator, r[1], r[0]
        log(f"  {fmt}: {creator} оценка {r[0]:.2f}, кусков {len(segs)}")
        cr = Creator(lib, segs, r[1], mirror=mirror, half=fmt in ("D1", "D2"))
    if fmt in ("D1", "D2"):              # реклама 150…1697 → 810×1160 прямо в распаковщике
        rd = FrameReader(ad, 0, None, crop=(150, H - 150 - 1547, 0, 0), dec=(810, 1160))
    elif fmt in ("I", "C"):              # реклама целиком 652×1160 прямо в распаковщике
        rd = FrameReader(ad, 0, None, dec=(G._even(W * 1160 / H), 1160))
    elif fmt == "F":                     # реклама 0,8 = 864×1536 прямо в распаковщике
        rd = FrameReader(ad, 0, None, dec=(G._even(W * 0.8), G._even(H * 0.8)))
    else:
        rd = FrameReader(ad, 0, None, (W, H))
    rd.keep = []
    n = int(round(D * FPS))
    tmp = dest.with_suffix(".h264")
    wr = Writer(tmp)
    pre = 0.0
    if fmt == "A":                       # 1,6 с реакции героини + подпись, дальше реклама как есть
        import build_2417 as M
        pre = 1.6
        cap = M.text_layer(opts["cap"], M.font("bold", 64), 318, name=f"A_{dest.stem}")
        capt = torch.from_numpy(np.asarray(Image.open(cap).convert("RGBA"))).to(DEV).float()
        cap.unlink(missing_ok=True)
        fr_a = FrameReader(ROOT / "downloads/2417_gen/proxy" / f"{opts['face']}.mp4", opts["fs"], pre + 0.3, (W, H))
        for _ in range(int(round(pre * FPS))):
            f_ = fr_a.next().float()
            if mirror:
                f_ = f_.flip(1)
            put_rgba(f_, capt, 0, 0)
            wr.put(f_)
        fr_a.close()
    elif fmt == "F":                     # своё оформление: тёмный фон, заголовок, реклама 0,8 в карточке с красной рамкой
        import build_2417 as M
        bg = torch.tensor(opts.get("bg", (14, 14, 14)), device=DEV).float()
        title = M.text_layer(opts["title"], M.font("bold", 54), 262, accent={1: RED} if len(opts["title"]) > 1 else None,
                             name=f"F_{dest.stem}", shadow=False)
        tit = torch.from_numpy(np.asarray(Image.open(title).convert("RGBA"))).to(DEV).float()
        title.unlink(missing_ok=True)
        fw_, fh_ = G._even(W * 0.8), G._even(H * 0.8)
        fx, fy, fr_r = (W - fw_) // 2, 352, 36
        fmask = rrect(fh_, fw_, fr_r)
        fring = (rrect(fh_ + 8, fw_ + 8, fr_r + 4) - F.pad(rrect(fh_, fw_, fr_r), (4, 4, 4, 4))).clamp(0, 1)
        fbase = bg.expand(H, W, 3).clone()
        put_rgba(fbase, tit, 0, 0)
        blend(fbase, torch.tensor(RED, device=DEV).float().expand(fh_ + 8, fw_ + 8, 3), fring, fy - 4, fx - 4)
    elif fmt == "C":
        OH, AH = 760, 1160
        aw = G._even(W * AH / H)
        amask = rrect(AH, aw, 28)
        _sw, _sh = RL.probe(other)[:2]
        _y0 = min(_sh - OH, int(opts.get("slime_y", _sh * 0.30)))
        sl = FrameReader(other, other_t0, D + 1, crop=(_y0, _sh - _y0 - OH, 0, 0), dec=(W, OH))

    if fmt == "B":
        ww, wh, wx, wy, rr = 264, 352, 784, 262, 30
        wmask = rrect(wh, ww, rr)
        wsh = soft_shadow(rrect(wh, ww, rr), 40, 25, 0.55)
        ring = (rrect(wh + 6, ww + 6, rr + 3) - F.pad(rrect(wh, ww, rr), (3, 3, 3, 3))).clamp(0, 1)
        sc_min = 0.74
    elif fmt in ("D1", "D2", "I"):
        OH, AH = 760, 1160
        ay, oy = (OH, 0) if fmt in ("D1", "I") else (0, AH)
        if fmt == "I":
            aw = G._even(W * AH / H)                 # 652: реклама целиком (как C)
            amask = rrect(AH, aw, 28)
            _sw, _sh = RL.probe(other)[:2]
            _y0 = int(_sh * 0.30)
            _ch = int(_sw * OH / W) // 2 * 2
            sl = FrameReader(other, other_t0, D + 1, crop=(_y0, _sh - _y0 - _ch, 0, 0), dec=(W, OH))
            trk = rrect(14, 800, 7)
            timers = {}
        else:
            aw = 810                                   # 0,75 рекламы, сверху/снизу чуть подрезано
    elif fmt == "BC":
        names = PEOPLE[creator]
        r = plan_track({k: lib[k]["F"] for k in names}, segs)
        assert r, f"{creator}: нет кусков под такты"
        info["creator"], info["picks"], info["score"] = creator, r[1], r[0]
        log(f"  {fmt}: {creator} оценка {r[0]:.2f}, кусков {len(segs)}")
        cr = Creator(lib, segs, r[1], mirror=mirror)
        cuts = {n: np.load(CUT_DIR / f"{n}.npy", mmap_mode="r") for n in names}
        cmask: dict = {}
        s_a, s_b = Bt.spans[0][0], Bt.spans[-1][1]       # всё «телефонное» — реклама уходит в карточку слева
        CARD = 0.66
        FACE_PX, CUT_H, FACE_CX, LIFT = 235, 900, 790, 150
    elif fmt == "E":
        pops = e_pops(Bt, lib, creator, log)
        info["pops"] = pops
    for i in range(n):
        t = i / FPS
        a = rd.next()
        if fmt == "B":
            # доля «телефон на весь экран» с плавным входом/выходом 0,35 с
            k = 0.0
            for s0, s1 in Bt.spans:
                k = max(k, ease((t - s0 + 0.05) / 0.35) * (1 - ease((t - s1 + 0.25) / 0.35)))
            out = a.float()
            if k > 0.002:
                sc = 1 - (1 - sc_min) * k
                hh, w2 = int(H * sc) // 2 * 2, int(W * sc) // 2 * 2
                small = resize(a, hh, w2)
                bg = blur_bg(a, 0.5)
                out = bg * k + a.float() * (1 - k)
                yy = int(round(k * 300 + (H - hh) / 2 * (1 - k) * 0 + 0))  # сверху 300 px свободно под окно
                xx = (W - w2) // 2
                al = rrect(hh, w2, 40 * k + 0.5)
                darken(out, soft_shadow(al, 30, 21, 0.5 * k), yy - 30 + 10, xx - 30)
                blend(out, small, al, yy, xx)
            fr_c, box, kk = cr.frame(t)
            zoom = 1.0 if kk % 2 == 0 else 1.18
            win = face_crop(fr_c, box, wh, ww, 0.34, zoom, shift=drift(t))
            darken(out, wsh, wy - 40 + 10, wx - 40)
            blend(out, win, wmask, wy, wx)
            blend(out, torch.full((wh + 6, ww + 6, 3), 255.0, device=DEV), ring * 0.9, wy - 3, wx - 3)
        elif fmt in ("D1", "D2"):
            out = torch.zeros(H, W, 3, device=DEV)
            # реклама: 0,75 по ширине (810), по высоте 1160 — вырез исходной 150…1697 (лицо Егора, текст, субтитры)
            out[ay:ay + AH] = blur_bg(a, 0.45, (AH, W))          # a — уже вырез 810×1160 из распаковщика
            out[ay:ay + AH, (W - aw) // 2:(W + aw) // 2] = a
            fr_c, box, kk = cr.frame(t)
            zoom = 1.0 if kk % 2 == 0 else 1.18
            out[oy:oy + OH] = face_crop(fr_c, box, OH, W, 0.36, zoom, eye_y=0.42, shift=drift(t))
            # тонкая линия по стыку
            sy = OH if fmt == "D1" else AH
            out[sy - 2:sy + 2] = out[sy - 2:sy + 2] * 0.3
        elif fmt == "I":
            out = torch.zeros(H, W, 3, device=DEV)
            out[0:OH] = sl.next()                              # слайм уже 1080×760 из распаковщика
            out[ay:ay + AH] = blur_bg(a, 0.6, (AH, W))
            blend(out, a, amask, ay, (W - aw) // 2)            # реклама уже 652×1160
            # полоска до конца ролика + таймер «0:23» — на стыке
            prog = min(1.0, t / D)
            blend(out, torch.full((14, 800, 3), 255.0, device=DEV), trk * 0.45, OH - 7, 140)
            fw = max(14, int(800 * prog))
            blend(out, torch.tensor(RED, device=DEV).float().expand(14, fw, 3), rrect(14, fw, 7), OH - 7, 140)
            left = max(0, int(math.ceil(D - t)))
            if left not in timers:
                timers[left] = text_img(f"0:{left:02d}", 44, outline=5)
            ti = timers[left]
            put_rgba(out, ti, OH - 7 - 14 - ti.shape[0], 940 - ti.shape[1])
        elif fmt == "A":
            out = a.float()
        elif fmt == "F":
            out = fbase.clone()
            blend(out, a, fmask, fy, fx)                       # реклама уже 864×1536
        elif fmt == "C":
            out = torch.empty(H, W, 3, device=DEV)
            s_fr = sl.next()                                   # слайм 1080×760 из распаковщика
            out[0:OH] = s_fr.flip(1) if mirror else s_fr
            out[OH:] = blur_bg(a, 0.6, (AH, W))
            blend(out, a, amask, OH, (W - aw) // 2)            # реклама уже 652×1160
        elif fmt == "BC":
            k = ease((t - s_a + 0.05) / 0.4) * (1 - ease((t - s_b + 0.3) / 0.4))
            out = a.float()
            if k > 0.002:
                sc = 1 - (1 - CARD) * k
                hh, w2 = int(H * sc) // 2 * 2, int(W * sc) // 2 * 2
                small = resize(a, hh, w2)
                out = blur_bg(a, 0.5) * k + a.float() * (1 - k)
                xx = int(round((W - w2) / 2 * (1 - k) + 30 * k))
                yy = int(round((H - hh) / 2 * (1 - k) + 190 * k))
                key = (hh, w2, round(k, 3))
                if key not in cmask:                           # карточка стоит — маска и тень одни и те же
                    al_ = rrect(hh, w2, 44 * k + 0.5)
                    cmask[key] = (al_, soft_shadow(al_, 30, 21, 0.5 * k))
                al, csh = cmask[key]
                darken(out, csh, yy - 30 + 10, xx - 30)
                blend(out, small, al, yy, xx)
            fr_c, box, kk = cr.cut_frame(t, cuts)              # RGBA 540×960, силуэт из заготовки
            fh, fw = fr_c.shape[:2]
            zoom = 1.0 if kk % 2 == 0 else 1.12
            face_h = (box[3] - box[1]) * fh
            sc_c = FACE_PX * zoom / face_h
            dx, dy = drift(t, 0.6)
            ch = CUT_H / sc_c
            cw = min(fw, ch * 0.85)
            cx = (box[0] + box[2]) / 2 * fw + dx * cw
            y0 = max(0.0, box[1] * fh - face_h * 0.6 + dy * ch)
            x0 = min(max(0.0, cx - cw / 2), fw - cw)
            y1 = min(fh, y0 + ch)
            rgba = fr_c.float()[int(y0):int(y1), int(x0):int(x0 + cw)]
            y1 = min(y1, y0 + (CUT_H - 0) / sc_c)
            y1 = y0 + min(y1 - y0, (H + 20 - 1240 + face_h * sc_c * 0.6) / sc_c)        # лицо начинается на ~1240
            oh = int((y1 - y0) * sc_c) // 2 * 2
            ow = int(cw * sc_c) // 2 * 2
            im = resize(rgba, oh, ow)
            al = im[..., 3] / 255
            al[-LIFT - 20:] *= torch.linspace(1, 0, LIFT + 20, device=DEV)[:, None]     # по пояс: низ мягко в ноль
            px = int(FACE_CX - ow / 2)
            py = H - oh + 20
            darken(out, soft_shadow(al, 30, 21, 0.45), py - 30 + 8, px - 30)
            blend(out, im[..., :3], al, py, px)
        elif fmt == "E":
            out = a.float()
            for p in pops:
                p.draw(out, t)
        wr.put(out)
    rd.close()
    AD_THUMBS[threading.get_ident()] = torch.stack(rd.keep).cpu().numpy() if rd.keep else None
    if cr:
        cr.close()
    if fmt in ("C", "I"):
        sl.close()
    wr.close()
    # звук рекламы (+ свуш под выскок в E)
    aud = ["-i", str(ad)]
    fc, amap = [], "1:a"
    if fmt == "A":                       # тишина под реакцией, свуш на переходе (музыка ляжет с первой секунды)
        dl = int(pre * 1000)
        import build_2417 as M
        aud += ["-i", str(M.whoosh_wav())]                  # тот же свуш, что в одобренном тесте A
        fc = ["-filter_complex", f"[1:a]aresample=48000,adelay={dl}|{dl}[aa];[2:a]aresample=48000,adelay={dl - 250}|{dl - 250},"
                                 f"volume=-6dB[wh];[aa][wh]amix=inputs=2:normalize=0:duration=first[a]"]
        amap = "[a]"
    elif fmt == "E":
        wh_ = whoosh_wav()
        for j, p in enumerate(info["pops"]):
            aud += ["-i", str(wh_)]
        dl = "".join(f"[{j + 2}:a]adelay={int(p.t0 * 1000)}|{int(p.t0 * 1000)},volume=-9dB[w{j}];" for j, p in enumerate(info["pops"]))
        fc = ["-filter_complex", dl + "[1:a]" + "".join(f"[w{j}]" for j in range(len(info["pops"]))) +
              f"amix=inputs={len(info['pops']) + 1}:normalize=0:duration=first[a]"]
        amap = "[a]"
        info["pops"] = [p.__dict__ for p in info["pops"]]
        for p in info["pops"]:
            p.pop("cut", None)
            p.pop("img", None)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS), "-i", str(tmp), *aud, *fc, "-map", "0:v", "-map", amap,
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", *G.CLEAN, "-t", f"{D + pre:.3f}", str(dest)],
                   check=True)
    tmp.unlink(missing_ok=True)
    return info


def whoosh_wav() -> Path:
    out = WORK / "assets" / "whoosh_soft.wav"
    if not out.exists():
        import es_ya_core as core
        x = np.asarray(core.sfx("whoosh", np.random.default_rng(5)), np.float32)
        if x.ndim == 1:
            x = np.stack([x, x], 1)
        with wave.open(str(out), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(48000)
            f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return out


# ---------- E: выскок креатора, вырезанного по силуэту ----------
_RVM = None
CUT_DIR = ROOT / "downloads/2417_gen/cut"


def bake_cuts(names: list[str]) -> None:
    """RVM один раз на каждый ролик-реакцию (состояние идёт подряд по всему ролику): RGBA в половину размера → npy.
    Креатор на экране уменьшен ~0,45 от исходника, так что половины хватает; сборка BC больше не гоняет RVM."""
    CUT_DIR.mkdir(parents=True, exist_ok=True)
    lib_ = library()
    for name in names:
        out = CUT_DIR / f"{name}.npy"
        if out.exists():
            continue
        j = lib_[name]["j"]
        src = ROOT / j["src"]
        n = int(round(RL.probe(src)[3] * FPS))
        rd = FrameReader(src, 0.0, None, (j["w"], j["h"]))
        rec, frames = [None] * 4, []
        with torch.no_grad():
            for _ in range(n):
                fr = rd.next()
                x = fr.permute(2, 0, 1)[None].float() / 255
                _, pha, *rec = rvm()(x, *rec, 0.4)
                h2, w2 = fr.shape[0] // 2, fr.shape[1] // 2
                rgba = torch.cat([x, pha], 1)
                frames.append((F.interpolate(rgba, size=(h2, w2), mode="area")[0].permute(1, 2, 0) * 255)
                              .round().clamp(0, 255).byte().cpu().numpy())
        rd.close()
        tmp = out.with_suffix(".tmp.npy")
        np.save(tmp, np.stack(frames))
        tmp.replace(out)
        print(f"{name}: {len(frames)} кадров", flush=True)
        torch.cuda.empty_cache()


def rvm():
    global _RVM
    if _RVM is None:
        _RVM = torch.jit.load(str(ROOT / "models/rvm_mobilenetv3_fp32.torchscript"), map_location=DEV).eval()
    return _RVM


class Pop:
    """Креатор по пояс, вырезан по силуэту; выезжает снизу справа (0,14 с), держится, уезжает (0,12 с)."""

    def __init__(self, t0: float, dur: float, src: Path, st: float, box: np.ndarray, side: str = "r", mirror=False):
        self.t0, self.dur, self.st, self.side, self.mirror = t0, dur, st, side, mirror
        self.src = str(src)
        lead = 0.6                                         # прогрев RVM до показа
        rd = FrameReader(src, max(0, st - lead), dur + lead + 0.2, None)
        n_lead = int(round(min(lead, st) * FPS))
        rec = [None] * 4
        self.cut = []
        hh = 760
        with torch.no_grad():
            for i in range(n_lead + int(round(dur * FPS)) + 1):
                fr = rd.next()
                fh, fw = fr.shape[:2]
                x = fr.permute(2, 0, 1)[None].float() / 255
                fgr, pha, *rec = rvm()(x, *rec, 0.4)
                if i < n_lead:
                    continue
                rgba = torch.cat([fr.float(), (pha[0, 0] * 255)[..., None]], 2)
                if mirror:
                    rgba = rgba.flip(1)
                self.cut.append(rgba)
        rd.close()
        # вырез: лицо+плечи; высота 760 на кадре, по ширине — сколько получится
        fh, fw = self.cut[0].shape[:2]
        b = box if not mirror else np.array([1 - box[2], box[1], 1 - box[0], box[3]])
        face_h = (b[3] - b[1]) * fh
        ch = min(fh - (b[1] * fh - face_h * 0.7), face_h * 3.2)
        y0 = max(0, b[1] * fh - face_h * 0.55)
        cw = min(fw, ch * 0.80)
        cx = (b[0] + b[2]) / 2 * fw
        x0 = min(max(0, cx - cw / 2), fw - cw)
        self.box = (int(y0), int(y0 + ch), int(x0), int(x0 + cw))
        self.h = hh
        self.w = int(hh * cw / ch)

    def draw(self, out: torch.Tensor, t: float):
        if not (self.t0 <= t < self.t0 + self.dur):
            return
        i = min(len(self.cut) - 1, int(round((t - self.t0) * FPS)))
        y0, y1, x0, x1 = self.box
        im = resize(self.cut[i][y0:y1, x0:x1], self.h, self.w)
        al = im[..., 3] / 255
        # нижний край — мягко в ноль (по пояс), чтобы не было ровной линии обреза
        fade = torch.linspace(1, 0, 90, device=DEV)
        al[-90:] *= fade[:, None]
        tin, tout = 0.14, 0.12
        u = (t - self.t0)
        if u < tin:
            k = ease(u / tin)
            k = k + 0.06 * math.sin(math.pi * k)          # лёгкий перелёт
        elif u > self.dur - tout:
            k = 1 - ease((u - (self.dur - tout)) / tout)
        else:
            k = 1.0
        x = W - self.w + 30 if self.side == "r" else -30
        y = int(H - self.h * k * 1.0 + (1 - k) * 60)
        sh = soft_shadow(al, 30, 21, 0.45)
        darken(out, sh, y - 30 + 6, x - 30)
        blend(out, im[..., :3], al, y, x)


def e_pops(Bt: Beats, lib: dict, creator: str, log) -> list[Pop]:
    """3 выскока: в конце вступления — улыбнулся; ответ — удивился; концовка — улыбнулся. Один человек."""
    want = [(max(1.5, Bt.spans[0][0] - 1.4), "smile"), (Bt.t_ans + 0.35, "surprise"), (Bt.t_card - 1.0, "smile")]
    pops, used = [None] * len(want), []
    for wi in sorted(range(len(want)), key=lambda i: want[i][1] != "surprise"):    # удивление выбираем первым
        t0, kind = want[wi]
        best, bs = None, -9.0
        for name in PEOPLE[creator]:
            Fe = lib[name]["F"]
            afps = lib[name]["j"]["afps"]
            L = int(0.85 * afps) + 1
            for a in range(max(3, HEAD_SKIP.get(name, 0)), len(Fe["face"]) - L):
                if any(u[0] == name and abs(a - u[1]) < 20 for u in used) or \
                        not clip_ok(Fe, a, a + L, talk_max=0.4 if kind == "surprise" else 0.12):
                    continue
                sc = seg_score(Fe, max(0, a - 3), a + L, kind) if kind == "surprise" else seg_score(Fe, a, a + L, kind)
                if sc > bs:
                    best, bs = (name, a), sc
        used.append(best)
        name, a = best
        j = lib[name]["j"]
        L = int(0.85 * j["afps"]) + 1
        box = np.median(np.array([r["b"] for r in j["f"][a:a + L] if r]), 0)
        pops[wi] = Pop(t0, 0.85, ROOT / j["src"], a / j["afps"], box, side="r")
        log(f"  выскок {kind} {t0:.1f} с ← {name} {a / j['afps']:.1f} с (оценка {bs:.2f})")
    return pops


MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"


def music_bed(src: Path, dst: Path, track: str, vol: float = 0.30, ss: float = 0.0) -> Path:
    """Музыка под всем роликом с первой секунды: приглушается под голос (sidechain), итог −14 LUFS."""
    mus = sorted(MUSIC_DIR.glob(f"{track}*.mp3"))[0]
    D = G_dur(src)
    fc = (f"[0:a]aresample=48000,asplit=2[v1][v2];"
          f"[1:a]aresample=48000,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,volume={vol},"
          f"afade=t=in:st=0:d=0.05,afade=t=out:st={D - 1.2:.3f}:d=1.2[m];"
          f"[m][v1]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[md];"
          f"[v2][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ss", f"{ss:.2f}", "-stream_loop", "-1", "-i", str(mus),
                    "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    *G.CLEAN, "-t", f"{D:.3f}", str(dst)], check=True)
    return dst
