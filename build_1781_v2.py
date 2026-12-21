#!/usr/bin/env python3
"""1781 v2 (ТЗ 24.11, после 1831): те же текстволлы на UGC Влада, но ПОСЛЕДНИЕ 1.5 с — игра Drops без текста.
Текст-стена 9.5 с → кадр игры 1.5 с (канва игры 16:9 по центру на размытом фоне той же записи) = 11 с, 330 кадров.
Игра и звук — из ОДНОЙ записи трека: окно игры = ровно то место трека, где звук заканчивается (музыка не рвётся).
  python build_1781_v2.py --test            → 3 теста
"""
import random, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1781_drops_walls as B  # noqa: E402
G = B.G
END = 1.5
TOT = B.DUR + END                                      # 11.0 с
CANVAS = (0, 100, 1431, 920)                           # канва игры в записи 1920×1080 (без шапки сайта, панели справа и полосы времени)


def valid_starts() -> dict:
    """Для каждого трека — моменты ss (шаг 0.2 с), при которых 1.5 с игры [ss+9.5, ss+11] без повторённых кадров (≤ 1):
    запись экрана местами дублирует кадры → «фризы» (bad_frames). Кэш — output/_work/1781/valid_ss.json."""
    import json
    import numpy as np
    cf = B.WORK / "valid_ss.json"
    if cf.exists():
        return json.loads(cf.read_text(encoding="utf-8"))
    out = {}
    for tr in B.TRACKS:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", tr, "-vf", "fps=30,scale=240:135:flags=area,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, 135, 240).astype(np.int16)
        dup = np.r_[False, np.abs(np.diff(a, axis=0)).mean((1, 2)) < 0.05]
        n, ok = len(a), []
        t = 2.0
        while (t + TOT + 0.8) * 30 < n:
            f0 = int((t + B.DUR) * 30)
            if dup[f0:f0 + int(END * 30) + 2].sum() <= 1:
                ok.append(round(t, 2))
            t += 0.2
        out[tr] = ok
    cf.write_text(json.dumps(out), encoding="utf-8")
    return out


def render2(v: dict, dest: Path) -> None:
    png, tx, ty = B.layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(hash((v["plat"], v["n"], v["clip"])) & 0xFFFFFFFF)
    mus = B.TRACKS[v["track"]]
    ok = valid_starts().get(mus) or []
    ss = rng.choice(ok) if ok else round(rng.uniform(2.0, max(2.0, B.tlen(mus) - TOT - 1.0)), 2)
    nfr, f0 = B.META[v["clip"]]["n"], v["f0"]
    head = f"[0:v]fps={B.FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    if nfr - f0 >= B.NF:
        vf = head + f",trim=start_frame={f0}:end_frame={f0 + B.NF},setpts=PTS-STARTPTS[bg];"
    else:
        vf = (head + f",trim=start_frame={f0},setpts=PTS-STARTPTS,split=3[f][r][g];[r]reverse,trim=start_frame=1,"
              f"setpts=PTS-STARTPTS[rv];[g]trim=start_frame=1,setpts=PTS-STARTPTS[f2];[f][rv][f2]concat=n=3:v=1:a=0,"
              f"trim=end_frame={B.NF},setpts=PTS-STARTPTS[bg];")
    x, y, w, h = CANVAS
    cx = x + w // 2 - 258
    ne = int(round(END * B.FPS))
    end = (f"[3:v]fps={B.FPS},setpts=PTS-STARTPTS,trim=end_frame={ne},setpts=PTS-STARTPTS,format=yuv420p,split=2[e1][e2];"
           f"[e1]crop={w}:{h}:{x}:{y},scale=1080:-2:flags=lanczos[gm];"
           f"[e2]crop=516:{h}:{cx}:{y},scale=1080:1920:flags=lanczos,gblur=sigma=28,eq=brightness=-0.12[gb];"
           f"[gb][gm]overlay=0:(H-h)/2,setsar=1,format=yuv420p[eg];")
    fc = (vf + f"[bg][1:v]overlay={tx}:{ty},setsar=1,format=yuv420p[wv];" + end + f"[wv][eg]concat=n=2:v=1:a=0[v];"
          f"[2:a]atrim=0:{TOT:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={TOT - 0.4:.3f}:d=0.4,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(B.SRC / v["clip"], crop=crop, resize=(B.W, B.H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-ss", f"{ss + B.DUR:.3f}", "-t", f"{END + 0.3:.3f}", "-i", mus,
                    "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{TOT:.3f}", "-r", str(B.FPS), *G.NVENC,
                    "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


if __name__ == "__main__":
    if "--test" in sys.argv:
        out = B.WORK / "test_v2"
        out.mkdir(parents=True, exist_ok=True)
        rows = B.plan(8, order=[("TT", 0), ("YT", 1), ("TT", 2)], verbose=False, seed=int(time.time()))
        for v in rows:
            d = out / f"1781v2_t{v['k']}_{v['plat'].lower()}.mp4"
            render2(v, d)
            print(d.name, v["clip"], "bad:", len(G.bad_frames(d)), flush=True)
