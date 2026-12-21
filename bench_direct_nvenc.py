#!/usr/bin/env python3
"""Bench: direct PyNvVideoCodec encode from GPU vs ffmpeg pipe. 45 videos of 1843."""
import sys, time, subprocess, threading, queue
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import torch
import PyNvVideoCodec as nvc
from core import gpu_ffmpeg as G

ROOT = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30

# --- reuse decode from farm_engine ---
def decode_clip_ffmpeg(src, crop, n_need):
    args = G.gpu_input(src, crop=crop, resize=(W, H) if crop else None) if G else ["-i", src]
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-vf", f"fps={FPS},scale={W}:{H}",
                          "-frames:v", str(n_need), "-f", "rawvideo", "-pix_fmt", "nv12", "-"],
                         capture_output=True).stdout
    fs = W * H * 3 // 2
    n = len(raw) // fs
    return torch.from_numpy(np.frombuffer(raw, np.uint8)[:n * fs].copy()).to("cuda").view(n, fs)

# --- layer ---
from functools import lru_cache
from PIL import Image

_M = torch.tensor([[0.1826, 0.6142, 0.0620], [-0.1006, -0.3386, 0.4392], [0.4392, -0.3989, -0.0403]], device="cuda")
_O = torch.tensor([16.0, 128.0, 128.0], device="cuda")

@lru_cache(maxsize=64)
def layer_nv12(png, x=0, y=0):
    im = Image.open(png).convert("RGBA")
    full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    full.alpha_composite(im, (x, y))
    a = torch.from_numpy(np.asarray(full)).to("cuda").permute(2, 0, 1).half() / 255.0
    rgb, alpha = a[:3], a[3:4]
    rgb_f = rgb.float() * 255.0
    yuv = torch.einsum("ij,jhw->ihw", _M, rgb_f) + _O[:, None, None]
    alpha_c = torch.nn.functional.avg_pool2d(alpha.float()[None], 2)[0][0]
    uv = torch.nn.functional.avg_pool2d((yuv[1:3] * alpha.float())[None], 2)[0] / alpha_c.clamp(min=1e-3)
    return yuv[0].half(), uv[0].half(), uv[1].half(), alpha[0].half(), alpha_c.half()

def compose_nv12(frames_nv12, nf, order, lay_args, mirror, bri):
    """Compose frames and return NV12 tensor [nf, H*3//2, W]."""
    ly, lu, lv, la, lac = layer_nv12(*lay_args)
    dy = bri * 219.0
    out = []
    BATCH = 30
    with torch.no_grad():
        for s in range(0, nf, BATCH):
            idx = order[s:s+BATCH]
            # frames_nv12 is [N, H*1.5*W] in NV12
            chunk = frames_nv12[idx]  # [b, fs]
            b = len(idx)
            y = chunk[:, :W*H].view(b, H, W).half()
            uv_flat = chunk[:, W*H:].view(b, H//2, W)
            u = uv_flat[:, :, 0::2].half()  # [b, H//2, W//2]
            v = uv_flat[:, :, 1::2].half()

            if mirror:
                y, u, v = y.flip(2), u.flip(2), v.flip(2)
            y = (y + dy).clamp(16, 235)
            y = y * (1 - la) + ly * la
            u = u * (1 - lac) + lu * lac
            v = v * (1 - lac) + lv * lac

            y = y.round().clamp(0, 255).to(torch.uint8)
            # interleave U,V back to NV12
            uv_out = torch.stack([u.round().clamp(0, 255).to(torch.uint8),
                                  v.round().clamp(0, 255).to(torch.uint8)], dim=3).view(b, H//2, W)
            frame = torch.cat([y, uv_out], dim=1)  # [b, H*3//2, W]
            out.append(frame)
    return torch.cat(out, dim=0)  # [nf, H*3//2, W]


def frame_order(n_src, nf):
    fw = list(range(n_src))
    if n_src >= nf:
        return fw[:nf]
    seq = fw + fw[-2::-1] + fw[1:]
    while len(seq) < nf:
        seq += seq[1:]
    return seq[:nf]


def bench_direct(jobs, n_enc=3):
    """Direct PyNvVideoCodec encode — no ffmpeg for video."""
    t0 = time.time()

    # Pre-decode sources (parallel)
    src_keys = {}
    for j in jobs:
        key = (j["src"], tuple(j["crop"]) if j.get("crop") else None)
        nf = int(round(j["dur"] * FPS))
        src_keys[key] = max(src_keys.get(key, 0), nf)
    src_cache = {}
    src_lock = threading.Lock()
    def _dec(item):
        (src, crop), nf = item
        frames = decode_clip_ffmpeg(src, list(crop) if crop else None, nf)
        with src_lock:
            src_cache[(src, crop)] = frames
    from concurrent.futures import ThreadPoolExecutor as TPE
    with TPE(6) as ex:
        list(ex.map(_dec, src_keys.items()))
    t_dec = time.time() - t0
    print(f"  decode {len(src_cache)} sources: {t_dec:.1f} s")

    # Pre-encode audio (one-time per track)
    audio_cache = {}
    for j in jobs:
        akey = (j["audio"], j.get("ss", 0), j["dur"])
        if akey not in audio_cache:
            tmp = Path(j["dest"]).with_name("_audio_cache_" + str(len(audio_cache)) + ".aac")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            dur = j["dur"]
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{j.get('ss',0):.3f}", "-i", str(j["audio"]),
                            "-t", f"{dur:.3f}", "-af",
                            f"afade=t=in:d=0.05,afade=t=out:st={dur-0.4:.3f}:d=0.4,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100",
                            "-c:a", "aac", "-b:a", "160k", str(tmp)], check=True)
            audio_cache[akey] = tmp
    t_audio = time.time() - t0 - t_dec
    print(f"  pre-encode {len(audio_cache)} audio tracks: {t_audio:.1f} s")

    # Encode videos
    q = queue.Queue()
    for j in jobs:
        q.put(j)
    done = []
    lock = threading.Lock()
    t_enc_start = time.time()

    def worker():
        enc = nvc.CreateEncoder(W, H, 'NV12', True, gpu_id=0, preset='P1', codec='h264')
        while True:
            try:
                j = q.get_nowait()
            except queue.Empty:
                return
            nf = int(round(j["dur"] * FPS))
            key = (j["src"], tuple(j["crop"]) if j.get("crop") else None)
            frames = src_cache[key]
            order = torch.tensor(frame_order(len(frames) // 1, nf), device="cuda")

            lay = j["layer"]
            lay_args = lay if isinstance(lay, tuple) else (lay,)

            composed = compose_nv12(frames, nf, order, lay_args, j.get("mirror"), j.get("bri", 0))

            # Encode each frame
            dest = Path(j["dest"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            h264_tmp = dest.with_suffix(".h264")
            packets = []
            for i in range(nf):
                frame_nv12 = composed[i].cpu().numpy()  # [H*3//2, W] uint8
                pkts = enc.Encode(frame_nv12)
                packets.extend(pkts)
            pkts = enc.EndEncode()
            packets.extend(pkts)

            with open(h264_tmp, "wb") as f:
                for p in packets:
                    f.write(p["data"] if isinstance(p, dict) else p)

            # Mux with audio
            akey = (j["audio"], j.get("ss", 0), j["dur"])
            audio_file = audio_cache[akey]
            part = dest.with_name(dest.stem + ".part.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS),
                            "-i", str(h264_tmp), "-i", str(audio_file),
                            "-c:v", "copy", "-c:a", "copy",
                            "-map_metadata", "-1", "-movflags", "+faststart",
                            str(part)], check=True)
            h264_tmp.unlink(missing_ok=True)
            part.replace(dest)

            with lock:
                done.append(j["dest"])
                if len(done) % 10 == 0 or len(done) == len(jobs):
                    elapsed = time.time() - t_enc_start
                    print(f"  {len(done)}/{len(jobs)} encoded ({elapsed:.0f} s, {len(done)/elapsed*60:.0f}/min)")

    threads = [threading.Thread(target=worker) for _ in range(n_enc)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    total = time.time() - t0
    print(f"DIRECT NVENC: {len(jobs)} videos in {total:.0f} s = {len(jobs)/total*60:.0f} videos/min (enc only: {len(done)/(time.time()-t_enc_start)*60:.0f}/min)")
    return done


if __name__ == "__main__":
    # Build jobs from 1843
    import build_1843_ru_walls as B1843
    rs = B1843.rows()[:45]
    jobs = []
    for v in rs:
        d = B1843.dest_of(v, test=True)
        d = d.with_name("bench_direct_" + d.name)
        crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
        lay = B1843.layer2(v["k"])
        jobs.append(dict(
            src=str(B1843.B.SRC / v["clip"]),
            crop=crop,
            dur=v["dur"],
            mirror=v.get("mirror", False),
            bri=v.get("bri", 0),
            layer=lay,
            audio=str(B1843.REF_AUDIO),
            ss=0,
            dest=str(d),
        ))

    n_enc = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    print(f"=== Direct NVENC bench: {len(jobs)} videos, {n_enc} encoder threads ===")
    bench_direct(jobs, n_enc)
