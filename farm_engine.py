#!/usr/bin/env python3
"""farm_engine — один процесс на много роликов (письмо юзера 24.11: «100–200 видео в минуту»).

Вместо «ffmpeg + фильтры на процессоре на каждый ролик»:
  исходник → NVDEC (cuvid, кроп/масштаб в распаковщике) → кадры в видеопамять (uint8) → сборка кадра в torch на видеокарте
  (зеркало, яркость, слой текста с альфой) → BT.709 YUV420 на видеокарте → сырые кадры в N кодировщиков NVENC (звук там же).
Число кодировщиков — из hw_profile.json (замер hw_profile.py), без подбора на каждый запуск.

Задание (dict):
  src, crop (x0,y0,w,h)|None, nframes, mirror, bri, layer (png полного кадра или (png, x, y)), audio, ss, dur, dest
API: render_many(jobs, encoders=None) → список (dest, секунды)."""
from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30
DEV = "cuda"
try:
    from core import gpu_ffmpeg as G
except Exception:  # noqa: BLE001
    G = None


def profile() -> dict:
    p = ROOT / "hw_profile.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"engine": {"encoders": 3, "preset": "p1"}}


@lru_cache(maxsize=64)
def layer_tensor(png: str, x: int = 0, y: int = 0):
    """RGBA слой → (rgb half [3,H,W], alpha half [1,H,W]) на видеокарте; полный кадр, кэш на весь прогон."""
    im = Image.open(png).convert("RGBA")
    full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    full.alpha_composite(im, (x, y))
    a = torch.from_numpy(np.asarray(full)).to(DEV).permute(2, 0, 1).half() / 255.0
    return a[:3], a[3:4]


# BT.709, ограниченный диапазон
_M = torch.tensor([[0.1826, 0.6142, 0.0620], [-0.1006, -0.3386, 0.4392], [0.4392, -0.3989, -0.0403]])
_O = torch.tensor([16.0, 128.0, 128.0])


def to_yuv420(rgb):  # rgb float [3,H,W] 0..255 → bytes yuv420p
    m, o = _M.to(rgb.device, rgb.dtype), _O.to(rgb.device, rgb.dtype)
    yuv = torch.einsum("ij,jhw->ihw", m, rgb) + o[:, None, None]
    y = yuv[0].clamp(16, 235)
    uv = torch.nn.functional.avg_pool2d(yuv[1:3][None], 2)[0].clamp(16, 240)
    return torch.cat([y.flatten(), uv[0].flatten(), uv[1].flatten()]).round().to(torch.uint8).cpu().numpy().tobytes()


def decode_clip(src: str, crop, n_need: int):
    """Исходник → планы YUV420 в видеопамяти: Y [N,H,W], U,V [N,H/2,W/2] (NVDEC: распаковка + кроп/масштаб; без перевода в RGB)."""
    args = G.gpu_input(src, crop=crop, resize=(W, H) if crop else None) if G else ["-i", src]
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-vf", f"fps={FPS},scale={W}:{H}", "-frames:v", str(n_need), "-f", "rawvideo",
                          "-pix_fmt", "yuv420p", "-"], capture_output=True).stdout
    fs = W * H * 3 // 2
    n = len(raw) // fs
    t = torch.from_numpy(np.frombuffer(raw, np.uint8)[: n * fs].copy()).to(DEV).view(n, fs)
    y = t[:, : W * H].view(n, H, W)
    u = t[:, W * H: W * H * 5 // 4].view(n, H // 2, W // 2)
    v = t[:, W * H * 5 // 4:].view(n, H // 2, W // 2)
    return y, u, v


@lru_cache(maxsize=64)
def layer_yuv(png: str, x: int = 0, y: int = 0):
    """Слой текста → планы Y,U,V и альфа (полная и 2×2 для цвета) на видеокарте, один раз на прогон."""
    rgb, a = layer_tensor(png, x, y)
    rgb = rgb.float() * 255.0
    m, o = _M.to(DEV), _O.to(DEV)
    yuv = torch.einsum("ij,jhw->ihw", m, rgb) + o[:, None, None]
    ac = torch.nn.functional.avg_pool2d(a.float()[None], 2)[0][0]
    uv = torch.nn.functional.avg_pool2d((yuv[1:3] * a.float())[None], 2)[0] / ac.clamp(min=1e-3)
    return (yuv[0].half(), uv[0].half(), uv[1].half(), a[0].half(), ac.half())


def frame_order(n_src: int, nf: int) -> list[int]:
    fw = list(range(n_src))
    if n_src >= nf:
        return fw[:nf]
    seq = fw + fw[-2::-1] + fw[1:]
    while len(seq) < nf:
        seq += seq[1:]
    return seq[:nf]


def _encoder(job: dict, preset: str):
    dur = job["dur"]
    a = (f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.4:.3f}:d=0.4,"
         f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    tmp = Path(job["dest"]).with_name(Path(job["dest"]).stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-ss", f"{job.get('ss', 0):.3f}", "-i", str(job["audio"]), "-filter_complex", a, "-map", "0:v", "-map", "[a]",
           "-t", f"{dur:.3f}", "-c:v", "h264_nvenc", "-preset", preset, "-rc", "vbr", "-cq", "21", "-b:v", "0",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "160k", "-map_metadata", "-1", "-movflags", "+faststart", str(tmp)]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, bufsize=0), tmp


BATCH = 30


def render_one(job: dict, preset: str = "p1") -> float:
    t0 = time.time()
    nf = int(round(job["dur"] * FPS))
    Y, U, V = decode_clip(job["src"], job.get("crop"), nf)
    order = torch.tensor(frame_order(len(Y), nf), device=DEV)
    lay = job["layer"]
    ly, lu, lv, la, lac = layer_yuv(*(lay if isinstance(lay, tuple) else (lay,)))
    p, tmp = _encoder(job, preset)
    dy = float(job.get("bri", 0.0)) * 219.0                     # eq=brightness в полном диапазоне ≈ сдвиг Y
    with torch.no_grad():
        for s in range(0, nf, BATCH):
            idx = order[s:s + BATCH]
            y, u, v = Y[idx].half(), U[idx].half(), V[idx].half()
            if job.get("mirror"):
                y, u, v = y.flip(2), u.flip(2), v.flip(2)
            y = (y + dy).clamp(16, 235)
            y = y * (1 - la) + ly * la
            u = u * (1 - lac) + lu * lac
            v = v * (1 - lac) + lv * lac
            b = len(idx)
            buf = torch.cat([y.reshape(b, -1), u.reshape(b, -1), v.reshape(b, -1)], 1).round().clamp(0, 255).to(torch.uint8)
            p.stdin.write(buf.cpu().numpy().tobytes())
    p.stdin.close()
    p.wait()
    del Y, U, V
    tmp.replace(job["dest"])
    return time.time() - t0


def render_many(jobs: list[dict], encoders: int | None = None, progress=None) -> list:
    prof = profile()
    k = encoders or int(prof["engine"].get("encoders", 3))
    preset = prof["engine"].get("preset", "p1")
    q: queue.Queue = queue.Queue()
    for j in jobs:
        q.put(j)
    out, lock = [], threading.Lock()
    t0 = time.time()

    def worker():
        while True:
            try:
                j = q.get_nowait()
            except queue.Empty:
                return
            Path(j["dest"]).parent.mkdir(parents=True, exist_ok=True)
            s = render_one(j, preset)
            with lock:
                out.append((j["dest"], s))
                if progress:
                    progress(len(out), len(jobs), time.time() - t0)

    th = [threading.Thread(target=worker) for _ in range(k)]
    [t.start() for t in th]
    [t.join() for t in th]
    return out


def _proc_one(args):
    job, preset = args
    Path(job["dest"]).parent.mkdir(parents=True, exist_ok=True)
    return job["dest"], render_one(job, preset)


def render_many_procs(jobs: list[dict], procs: int | None = None, progress=None) -> list:
    """То же, но процессами (без GIL): каждый процесс держит свой CUDA-контекст и берёт задания из общей очереди."""
    import multiprocessing as mp
    prof = profile()
    k = procs or int(prof["engine"].get("procs", prof["engine"].get("encoders", 4)))
    preset = prof["engine"].get("preset", "p1")
    out, t0 = [], time.time()
    with mp.get_context("spawn").Pool(k) as pool:
        for r in pool.imap_unordered(_proc_one, [(j, preset) for j in jobs]):
            out.append(r)
            if progress:
                progress(len(out), len(jobs), time.time() - t0)
    return out


def compose_encode(job: dict, Y, U, V, preset: str = "p1") -> None:
    nf = int(round(job["dur"] * FPS))
    order = torch.tensor(frame_order(len(Y), nf), device=DEV)
    lay = job["layer"]
    ly, lu, lv, la, lac = layer_yuv(*(lay if isinstance(lay, tuple) else (lay,)))
    p, tmp = _encoder(job, preset)
    dy = float(job.get("bri", 0.0)) * 219.0
    with torch.no_grad():
        for s in range(0, nf, BATCH):
            idx = order[s:s + BATCH]
            y, u, v = Y[idx].half(), U[idx].half(), V[idx].half()
            if job.get("mirror"):
                y, u, v = y.flip(2), u.flip(2), v.flip(2)
            y = (y + dy).clamp(16, 235)
            y = y * (1 - la) + ly * la
            u = u * (1 - lac) + lu * lac
            v = v * (1 - lac) + lv * lac
            b = len(idx)
            buf = torch.cat([y.reshape(b, -1), u.reshape(b, -1), v.reshape(b, -1)], 1).round().clamp(0, 255).to(torch.uint8)
            p.stdin.write(buf.cpu().numpy().tobytes())
    p.stdin.close()
    p.wait()
    tmp.replace(job["dest"])


def render_pipeline(jobs: list[dict], decoders: int = 3, encoders: int | None = None, progress=None) -> list:
    """Конвейер: распаковщики заранее кладут клипы в видеопамять (очередь), сборщики-кодировщики забирают готовое —
    видеокарта не ждёт распаковку. Один клип на несколько роликов (одинаковые src+crop) распаковывается один раз."""
    prof = profile()
    k = encoders or int(prof["engine"].get("encoders", 4))
    preset = prof["engine"].get("preset", "p1")
    groups: dict = {}
    for j in jobs:
        groups.setdefault((j["src"], tuple(j["crop"]) if j.get("crop") else None, int(round(j["dur"] * FPS))), []).append(j)
    todo: queue.Queue = queue.Queue()
    for key, js in groups.items():
        todo.put((key, js))
    ready: queue.Queue = queue.Queue(maxsize=max(4, k + 2))
    out, lock, t0 = [], threading.Lock(), time.time()
    left = [len(groups)]

    def dec():
        while True:
            try:
                (src, crop, nf), js = todo.get_nowait()
            except queue.Empty:
                return
            Y, U, V = decode_clip(src, list(crop) if crop else None, nf)
            for j in js:
                ready.put((j, Y, U, V))

    def enc():
        while True:
            item = ready.get()
            if item is None:
                return
            j, Y, U, V = item
            Path(j["dest"]).parent.mkdir(parents=True, exist_ok=True)
            compose_encode(j, Y, U, V, preset)
            with lock:
                out.append(j["dest"])
                if progress:
                    progress(len(out), len(jobs), time.time() - t0)

    ds = [threading.Thread(target=dec) for _ in range(decoders)]
    es = [threading.Thread(target=enc) for _ in range(k)]
    [t.start() for t in ds + es]
    [t.join() for t in ds]
    for _ in es:
        ready.put(None)
    [t.join() for t in es]
    return out


# ---------- распаковка прямо в видеопамять (PyNvVideoCodec): без ffmpeg, трубы и процессора ----------
_decode_ffmpeg = decode_clip


def decode_clip(src: str, crop, n_need: int):  # noqa: F811
    """NVDEC → NV12 кадры сразу в видеопамять → кроп/масштаб на видеокарте → Y [N,H,W], U,V [N,H/2,W/2] (uint8)."""
    try:
        import PyNvVideoCodec as nvc
        d = nvc.SimpleDecoder(src, gpu_id=0, use_device_memory=True, output_color_type=nvc.OutputColorType.NATIVE)
        n = min(len(d), n_need)
        fr = d[0:n]
        x = torch.stack([torch.from_dlpack(f) for f in fr]).clone()          # [N, 1.5h, w] NV12
        del fr, d
    except Exception:  # noqa: BLE001
        return _decode_ffmpeg(src, crop, n_need)
    n, hh, w = x.shape
    h = hh * 2 // 3
    Y = x[:, :h]
    UV = x[:, h:].view(n, h // 2, w // 2, 2)
    U, V = UV[..., 0], UV[..., 1]
    if crop:
        x0, y0, cw, ch = (int(c) for c in crop)
        Y = Y[:, y0:y0 + ch, x0:x0 + cw]
        U = U[:, y0 // 2:(y0 + ch) // 2, x0 // 2:(x0 + cw) // 2]
        V = V[:, y0 // 2:(y0 + ch) // 2, x0 // 2:(x0 + cw) // 2]
    if Y.shape[1:] != (H, W):
        F = torch.nn.functional
        rs = lambda t, s: F.interpolate(t[:, None].half(), size=s, mode="bilinear", align_corners=False)[:, 0].round().clamp(0, 255).to(torch.uint8)
        Y, U, V = rs(Y, (H, W)), rs(U, (H // 2, W // 2)), rs(V, (H // 2, W // 2))
    return Y.contiguous(), U.contiguous(), V.contiguous()
