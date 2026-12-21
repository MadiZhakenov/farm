#!/usr/bin/env python3
"""POST-2132 Dramifly — 10 разных монтажей на один ролик клиента (юзер 10.12: «на каждую 10 вариаций монтажей, чтоб не
банило и чтобы они уникальные были друг от друга»; «сначала на одном покажи 10»).

Отличаются: склейка (горячее начало / хук-заголовок / поцелуй первым / телефон первым / с середины ссоры), набор и длина
кусков (20–30 с), раскладка (весь экран или c2: сериал сверху + свой слайм снизу), зеркало, зум ≤ 1,3 с дрейфом и
«punch-in» на склейках, цвет, шрифты/тексты хука, перехода, субтитров и концовки.
Тело везде — «матовое стекло» по силуэту (frosted_body из build_2132_dramifly), в горячем куске и поцелуе — только музыка.

  .venv/Scripts/python.exe build_2132_var10.py 1 2 3     # → output/_work/2132/test10/2132_h1_01.mp4 …
"""
from __future__ import annotations

import json
import os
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

W, H, FPS, SW, SH, SFPS, DEV = B.W, B.H, B.FPS, B.SW, B.SH, B.SFPS, B.DEV
OUT = B.WORK / "test10"
SLIMES = ROOT / "downloads" / "2132" / "slime_yt"
FN = {
    "serif": B.F_SERIF, "sub": B.F_SUB, "interB": ROOT / "fonts/inter/Inter-Bold.ttf",
    "ttB": ROOT / "fonts/TikTokSans-Bold.ttf", "ttSB": ROOT / "fonts/TikTokSans-SemiBold.ttf",
    "playI": ROOT / "fonts/playfair/PlayfairDisplay-Italic[wght].ttf", "news": ROOT / "fonts/serif/Newsreader[opsz,wght].ttf",
    "dm": ROOT / "fonts/ig_lookalike/DMSans.ttf", "fig": ROOT / "fonts/ig_lookalike/Figtree.ttf",
}
END = 32.05
# куски исходника h1 (склейки исходника 16.08 / 24.13 / 29.38 не пересекаем; первый кадр после склейки пропущен)
V = {
    1: dict(segs=[(24.2, 27.0, "m"), (1.9, 16.0, "f"), (16.1, 24.0, "m"), (29.42, END, "f")],
            trans=(1, "Here's how it all started…", "serif", 84), cta=["Watch the full series", "on Dramifly"], ctaf="serif"),
    2: dict(segs=[(0.4, 16.0, "f"), (16.1, 21.0, "m"), (24.2, 26.5, "m"), (29.42, END, "f")], mirror=True,
            hook=(["She found another", "girl's bra in his bed"], "interB", 66), cta=["What happens next?", "Watch on Dramifly"], ctaf="interB"),
    3: dict(segs=[(5.4, 16.0, "f"), (16.1, 22.5, "m"), (29.42, END, "f")], c2="WtCJdPkM-yE",
            hook=(["POV: you find THIS", "under his pillow"], "ttB", 70), cta=["Full episode", "on Dramifly"], ctaf="ttB"),
    4: dict(segs=[(19.0, 22.5, "m"), (1.9, 16.0, "f"), (24.2, 27.5, "m"), (29.42, END, "f")], mirror=True,
            trans=(1, "10 minutes earlier…", "playI", 80), cta=["Episode 2", "is on Dramifly"], ctaf="playI"),
    5: dict(segs=[(0.3, 12.0, "f"), (24.2, 27.8, "m"), (29.42, END, "f")],
            hook=(["How it went", "from fighting to THIS"], "ttB", 70), cta=["The full story", "is on Dramifly"], ctaf="ttB"),
    6: dict(segs=[(24.2, 26.5, "m"), (5.4, 16.0, "f"), (16.1, 23.0, "m"), (29.42, END, "f")], c2="Pjg6LmejNPk",
            trans=(1, "Let me explain…", "news", 88), cta=["Watch the rest", "on Dramifly"], ctaf="news"),
    7: dict(segs=[(29.42, 31.6, "f"), (1.9, 16.0, "f"), (16.1, 23.0, "m"), (24.2, 27.5, "m")], mirror=True,
            hook=(["Then his phone rang…"], "serif", 92), trans=(1, "Rewind…", "serif", 96),
            cta=["Find out who called", "on Dramifly"], ctaf="serif"),
    8: dict(segs=[(1.9, 16.0, "f"), (16.1, 22.0, "m"), (24.2, 28.5, "m"), (29.42, END, "f")],
            hook=(["He swore he'd never", "seen it before"], "news", 80), cta=["Did he lie?", "Watch on Dramifly"], ctaf="news"),
    9: dict(segs=[(0.3, 11.0, "f"), (16.1, 21.5, "m"), (24.2, 27.0, "m"), (29.42, END, "f")], c2="gq1dACGWzV8", mirror=True,
            hook=(["Someone else's bra", "in HIS bed"], "fig", 72), cta=["Whose bra was it?", "Find out on Dramifly"], ctaf="fig"),
    10: dict(segs=[(9.7, 16.0, "f"), (16.1, 24.0, "m"), (24.2, 28.5, "m"), (29.42, END, "f")],
             hook=(["She didn't believe", "a single word"], "dm", 72), cta=["See how it ends", "on Dramifly"], ctaf="dm"),
}
SUBSTYLE = [("sub", 60, 1400), ("ttSB", 58, 1340), ("interB", 56, 1450), ("dm", 60, 1300), ("fig", 60, 1380)]
SUBSTYLE_C2 = [("sub", 58, 960), ("ttSB", 56, 960), ("interB", 56, 960)]   # юзер 10.12: в 50/50 субтитры ровно на стыке
Y0, TOP = 200, 960                                          # c2: окно сериала 1080×960 с y=200


def T(lines: list[str], font: Path, px: int) -> "Image.Image":
    """Белый текст с чёрной обводкой (юзер 10.12: «текста не видно — обводка нужна») + мягкая тень."""
    from PIL import Image, ImageDraw, ImageFilter
    f = ImageFont.truetype(str(font), px)
    sw = max(3, round(px / 14))
    lh = int(px * 1.18)
    ws = [f.getlength(s) for s in lines]
    w, h = int(max(ws)) + 80 + 2 * sw, lh * len(lines) + 80
    txt = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    for i, s in enumerate(lines):
        d.text(((w - ws[i]) / 2, 40 + i * lh), s, font=f, fill=(255, 255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh.putalpha(txt.getchannel("A").point(lambda a: int(a * 0.45)).filter(ImageFilter.GaussianBlur(6)))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(sh, (0, 4))
    out.alpha_composite(txt)
    return out


def fit(lines: list[str], font: Path, px: int, max_w: float = 740) -> int:
    while px > 30 and max(ImageFont.truetype(str(font), px).getlength(s) for s in lines) > max_w:
        px -= 2
    return px


def params(vid: int) -> dict:
    """Зум/центр/цвет по куску — от номера варианта (повторяемо)."""
    rng = np.random.default_rng(2132_00 + vid)
    v = V[vid]
    base = float(rng.uniform(1.0, 1.18))
    zs = []
    for i, _ in enumerate(v["segs"]):
        z0 = min(1.3, base + (0.08 if (i + vid) % 2 else 0.0))   # punch-in через склейку
        z1 = min(1.3, z0 + float(rng.uniform(-0.03, 0.05)))
        cs = []
        for z in (z0, z1):
            r = 1 - 1 / z
            cs.append((float(rng.uniform(-0.5, 0.5)) * r, float(rng.uniform(-0.7, 0.1)) * r))   # чуть выше: лица
        zs.append((z0, z1, cs[0], cs[1]))
    grade = dict(b=float(rng.uniform(-0.025, 0.025)), c=float(rng.uniform(0.95, 1.07)),
                 s=float(rng.uniform(0.88, 1.1)), w=float(rng.uniform(-0.03, 0.03)))
    return dict(zs=zs, grade=grade)


def grade_t(x: torch.Tensor, g: dict) -> torch.Tensor:
    """x: (3,h,w) или (n,3,h,w) 0..1."""
    x = (x - 0.5) * g["c"] + 0.5 + g["b"]
    ch = -3
    lum = 0.299 * x.select(ch, 0) + 0.587 * x.select(ch, 1) + 0.114 * x.select(ch, 2)
    x = lum.unsqueeze(ch) + (x - lum.unsqueeze(ch)) * g["s"]
    k = torch.tensor([1 + g["w"], 1.0, 1 - g["w"]], device=x.device, dtype=x.dtype).view(3, 1, 1)
    return (x * k).clamp_(0, 1)


def zoom_at(P: dict, si: int, p: float):
    z0, z1, c0, c1 = P["zs"][si]
    return z0 + (z1 - z0) * p, c0[0] + (c1[0] - c0[0]) * p, c0[1] + (c1[1] - c0[1]) * p


def grid(h: int, w: int, z: float, cx: float, cy: float, mirror: bool, dtype) -> torch.Tensor:
    ys = (torch.arange(h, device=DEV, dtype=torch.float32) + 0.5) / h * 2 - 1
    xs = (torch.arange(w, device=DEV, dtype=torch.float32) + 0.5) / w * 2 - 1
    gx = (-xs if mirror else xs) / z + cx
    gy = ys / z + cy
    return torch.stack(torch.meshgrid(gy, gx, indexing="ij")[::-1], -1)[None].to(dtype)


def timeline(segs):
    out, acc = [], 0.0
    for a, b, au in segs:
        out.append((acc, a, b, au))
        acc += b - a
    return out, acc


def build_audio(dest: Path, segs, dur: float) -> None:
    ins, fc = [], []
    for i, (a, b, au) in enumerate(segs):
        src = B.SEP / "no_vocals.wav" if au == "m" else B.WORK / "h1.wav"
        ins += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src)]
        fc.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.03,"
                  f"afade=t=out:st={b - a - 0.04:.3f}:d=0.04,asetpts=PTS-STARTPTS[a{i}];")
    n = len(segs)
    fc.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,apad=pad_dur={B.CTA_D},"
              f"atrim=0:{dur + B.CTA_D + 0.2:.3f},afade=t=out:st={dur + B.CTA_D - 0.6:.3f}:d=0.6,"
              f"loudnorm=I=-14:TP=-1.5:LRA=9[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", "".join(fc), "-map", "[out]",
                    "-ar", "48000", str(dest)], check=True)


def progress(stage: str, done: int, total: int) -> None:
    p = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"name": "2132 dramifly ×10", "stage": stage, "done": done, "total": total}), encoding="utf-8")


def render(vid: int, frames: np.ndarray, MK: dict):
    v, P = V[vid], params(vid)
    segs, mirror, c2 = v["segs"], v.get("mirror", False), v.get("c2")
    tl, dur = timeline(segs)
    total = dur + B.CTA_D
    n_out = int(round(total * FPS))
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"2132_h1_{vid:02d}.mp4"
    aud = OUT / f"_a{vid:02d}.wav"
    build_audio(aud, segs, dur)
    sf, spx, sy = (SUBSTYLE_C2[vid % 3] if c2 else SUBSTYLE[vid % 5])
    lays = []
    for s0, a, b, au in tl:                                 # реплики — только в кусках с голосом
        if au != "f":
            continue
        for x0, x1, s in B.SUBS:
            o0, o1 = max(x0, a), min(x1, b)
            if o1 - o0 >= 0.5:
                ln = B.balance(s, ImageFont.truetype(str(FN[sf]), spx), 740)
                lays.append(B.Layer(T(ln, FN[sf], spx), sy, s0 + o0 - a, s0 + o1 - a))
    hy = 268 if c2 else 360                                  # юзер 10.12: в 50/50 заголовок не должен занимать кадр
    if "hook" in v:
        lines, f, px = v["hook"]
        lays.append(B.Layer(T(lines, FN[f], fit(lines, FN[f], min(px, 50) if c2 else px)), hy, 0.0, min(2.8, tl[1][0] if len(tl) > 1 else 2.8), fade=0.15))
    if "trans" in v:
        i, s, f, px = v["trans"]
        lays.append(B.Layer(T([s], FN[f], fit([s], FN[f], min(px, 60) if c2 else px)), hy, tl[i][0], tl[i][0] + 2.3, fade=0.2))
    cl = v["cta"]
    cta = B.Layer(T(cl, FN[v["ctaf"]], fit(cl, FN[v["ctaf"]], 116)), 960 if c2 else 880, dur, total + 1, fade=0.25)
    slime = None
    if c2:
        slime = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-stream_loop", "-1", "-i", str(SLIMES / f"{c2}.mp4"),
                                  "-vf", f"fps={FPS},scale={W}:-2,crop={W}:{H - TOP}:0:(ih-{H - TOP})/2",
                                  "-frames:v", str(n_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", str(aud), "-map", "0:v", "-map", "1:a",
                            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-maxrate", "10M",
                            "-bufsize", "20M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-metadata:s:v:0", "handler_name=",
                            "-metadata:s:a:0", "handler_name=", "-movflags", "+faststart", "-t", f"{n_out / FPS:.4f}", str(dest)],
                           stdin=subprocess.PIPE)
    last, plan = None, []
    for k in range(n_out):
        t = k / FPS
        j, box, zz = -1, None, None
        if t < dur:
            si = max(i for i, x in enumerate(tl) if x[0] <= t + 1e-6)
            s0, a, b, _ = tl[si]
            ts = min(b, a + t - s0)
            j = min(len(frames) - 1, int(round(ts * SFPS)))
            fr = B.up(frames[j])
            box = B.box_at(ts)
            if box is not None:
                if j in MK:
                    m = B.body_soft(MK[j])
                    fr = fr * (1 - m) + B.frosted_body(fr, m) * m
                else:
                    m = B.soft_mask(box)
                    fr = fr * (1 - m) + B.frosted(fr) * m
            fr = grade_t(fr, P["grade"])
            zz = zoom_at(P, si, (t - s0) / max(1e-3, b - a))
            if zz[0] > 1.001 or mirror:
                fr = F.grid_sample(fr[None], grid(H, W, *zz, mirror, fr.dtype), mode="bilinear",
                                   padding_mode="border", align_corners=False)[0]
            last = fr.clone()
        else:
            kd = min(1.0, (t - dur) / 0.3)
            fr = last * (1 - 0.5 * min(1.0, kd + 1 / 9))
        if c2:
            bot = torch.from_numpy(np.frombuffer(slime.stdout.read(W * (H - TOP) * 3), np.uint8)
                                   .reshape(H - TOP, W, 3).copy()).to(DEV).permute(2, 0, 1).half() / 255.0
            fr = torch.cat([fr[:, Y0:Y0 + TOP, :], bot], 1)
        rows = []
        for L in lays:
            L.draw(fr, t)
            if L.t0 <= t < L.t1:
                rows.append((L.y, L.y + L.rgb.shape[1]))
        cta.draw(fr, t)
        if cta.t0 <= t:
            rows.append((cta.y, cta.y + cta.rgb.shape[1]))
        plan.append((j, box, rows, zz))
        enc.stdin.write((fr * 255 + 0.5).clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy().tobytes())
        if k % 150 == 0:
            progress(f"сборка {dest.name}", k, n_out)
    enc.stdin.close()
    enc.wait()
    if slime:
        slime.kill()
    aud.unlink(missing_ok=True)
    return dest, plan, P


def check_out(dest: Path, ref: torch.Tensor, plan, vid: int) -> list[str]:
    """Покадровая сверка с исходником через тот же цвет/зум/зеркало: свой кадр ближе соседних ±3 (сдвиги, повторы,
    чужие кадры) вне размытия и текста + G.bad_frames."""
    from core import gpu_ffmpeg as G
    v = V[vid]
    mirror, c2 = v.get("mirror", False), bool(v.get("c2"))
    sw, sh, f = 108, 192, 10
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", f"scale={sw}:{sh}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    out = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, sh, sw).copy()).to(DEV).float()
    errs = [] if len(out) == len(plan) else [f"кадров {len(out)} / план {len(plan)}"]
    for k, (j, box, rows, zz) in enumerate(plan[:len(out)]):
        if j < 0:
            continue
        z, cx, cy = zz
        m = torch.ones(sh, sw, device=DEV)
        if box is not None:
            sx = -1 if mirror else 1
            xs = sorted(((x / SW * 2 - 1) - cx) * z * sx for x in (box[0], box[2]))
            ys = [((y / SH * 2 - 1) - cy) * z for y in (box[1], box[3])]
            pad = 90 * z + 20
            x0, x1 = (xs[0] + 1) / 2 * W - pad, (xs[1] + 1) / 2 * W + pad
            y0, y1 = (ys[0] + 1) / 2 * H - pad - (Y0 if c2 else 0), (ys[1] + 1) / 2 * H + pad - (Y0 if c2 else 0)
            m[max(0, int(y0 / f)):max(0, int(y1 / f) + 1), max(0, int(x0 / f)):max(0, int(x1 / f) + 1)] = 0
        for a, b in rows:
            m[max(0, a // f - 1):b // f + 1] = 0
        if c2:
            m[TOP // f - 1:] = 0
        if m.sum() < 400:
            continue
        jj = list(range(max(0, j - 3), min(len(ref), j + 4)))
        x = ref[jj].float()[:, None]
        g = grid(sh, sw, z, cx, cy, mirror, torch.float32).expand(len(jj), -1, -1, -1)
        e = F.grid_sample(x, g, mode="bilinear", padding_mode="border", align_corners=False)[:, 0]
        if c2:
            e = torch.cat([e[:, Y0 // f:(Y0 + TOP) // f], torch.zeros(len(jj), sh - TOP // f, sw, device=DEV)], 1)
        d = ((out[k][None] - e).abs() * m).sum((1, 2)) / m.sum()
        near = dict(zip(jj, d.tolist()))
        best = min(near.values())
        if near[j] > 14 or (near[j] > 3 and near[j] > 1.6 * best + 0.5):
            errs.append(f"кадр {k}: свой {j} {near[j]:.1f}, лучший {min(near, key=near.get)} {best:.1f}")
    bad = G.bad_frames(dest)
    return errs + ([f"bad_frames {bad[:10]}"] if bad else [])


def ref_gray(frames: np.ndarray, g: dict) -> torch.Tensor:
    """Исходник 480×270 серый, с тем же цветом, что ролик (через апскейл как в сборке не нужно: сверка на 192×108)."""
    res = []
    for i in range(0, len(frames), 64):
        x = torch.from_numpy(frames[i:i + 64]).to(DEV).permute(0, 3, 1, 2).float() / 255.0
        x = F.interpolate(x, size=(480, 270), mode="area")
        x = grade_t(x, g) * 255
        res.append((0.299 * x[:, 0] + 0.587 * x[:, 1] + 0.114 * x[:, 2]).half())
    return torch.cat(res)


def main() -> int:
    ids = [int(a) for a in sys.argv[1:] if a.isdigit()] or list(V)
    progress("распаковка исходника", 0, len(ids))
    frames = B.decode_src()
    MK = B.load_masks()
    res = {}
    for n, vid in enumerate(ids):
        with torch.no_grad():
            p, plan, P = render(vid, frames, MK)
            progress(f"проверка {p.name}", n, len(ids))
            errs = check_out(p, ref_gray(frames, P["grade"]), plan, vid)
        torch.cuda.empty_cache()
        res[vid] = errs
        print("ok" if not errs else "БРАК", p.name, f"{len(plan) / FPS:.1f}s", errs[:8], flush=True)
    progress("готово", len(ids), len(ids))
    return 0 if not any(res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
