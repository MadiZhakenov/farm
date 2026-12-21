#!/usr/bin/env python3
"""1781 v7 (ТЗ 24.11): видео 7 с — первые 4 с девушка (Влад) + текстстена, последние 3 с — материалы под тем же текстом с Google Drive
(айфонные записи сайта Drops с ноутбука, 6 клипов IMG_7817–7822 → прокси 1080×1920/30 к/с в downloads/1781_v7/proxy). Текст держится все 7 с, в том числе поверх материалов (юзер 24.11: «текст до конца должен быть»).
Звук — трек Drops. Основа — build_1781_drops_walls.py (тексты, слои, раскладки, пул девушек).
  python build_1781_v7.py --test      → 3 теста
"""
import random, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1781_drops_walls as B  # noqa: E402
G = B.G
B.FEMALE = set(range(1, 10))                           # ТЗ: первые 4 с — девушка (для всех текстов)
HEAD, TAIL = 4.0, 3.0
TOT = HEAD + TAIL
MAT = ROOT / "downloads" / "1781_v7" / "proxy"
MATS = {p.name: float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                      capture_output=True, text=True).stdout) for p in sorted(MAT.glob("*.mp4"))}


def mat_variant(rng) -> dict:
    ok = [m for m, d in MATS.items() if d >= TAIL + 0.3]
    m = rng.choice(ok)
    z = rng.uniform(1.0, B.ZMAX)
    w, h = int(B.W / z) // 2 * 2, int(B.H / z) // 2 * 2
    return dict(mat=m, mt=round(rng.uniform(0.0, MATS[m] - TAIL - 0.1), 2), mz=round(z, 3), mw=w, mh=h,
                mx=int(rng.uniform(0, B.W - w)) // 2 * 2, my=int(rng.uniform(0, B.H - h)) // 2 * 2)


def render7(v: dict, dest: Path) -> None:
    png, tx, ty = B.layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(hash((v["plat"], v["n"], v["clip"])) & 0xFFFFFFFF)
    mus = B.TRACKS[v["track"]]
    ss = round(rng.uniform(2.0, max(2.0, B.tlen(mus) - TOT - 1.0)), 2)
    nh, nt = int(HEAD * B.FPS), int(TAIL * B.FPS)
    head = (f"[0:v]fps={B.FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},"
            f"tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={nh},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[wv];")
    tail = (f"[3:v]fps={B.FPS},setpts=PTS-STARTPTS,eq=brightness=-0.2:contrast=1.05,crop={v['mw']}:{v['mh']}:{v['mx']}:{v['my']},scale={B.W}:{B.H}:flags=lanczos,"
            f"trim=end_frame={nt},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[tl];")
    fc = (head + tail + f"[wv][tl]concat=n=2:v=1:a=0[cc];[cc][1:v]overlay={v['tx']}:{v['ty']}[v];"      # текст — все 7 с, поверх материалов
          f"[2:a]atrim=0:{TOT:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={TOT - 0.4:.3f}:d=0.4,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(B.SRC / v["clip"], crop=crop, resize=(B.W, B.H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-ss", f"{v['mt']:.3f}", "-t", f"{TAIL + 0.2:.3f}", "-i", str(MAT / v["mat"]),
                    "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{TOT:.3f}", "-r", str(B.FPS), *G.NVENC,
                    "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


# ---------- партия: те же план/приёмка/две машины, что в build_1781_drops_walls.py, но формат v7 ----------
B.WORK = ROOT / "output" / "_work" / "1781v7"
B.NF = int(round(TOT * B.FPS))                          # 210 кадров
B.FOLDER = {"TT": "1781v7_drops_TT_500", "YT": "1781v7_drops_YT_500", "IG": "1781v7_drops_INSTA_40"}
B.out_path = lambda plat, n: ROOT / "output" / B.FOLDER[plat] / f"1781v7_drops_{plat.lower()}_{n + 1:03d}_1.mp4"
B.frame_idx = lambda f0, n: list(range(0, min(n, int(HEAD * B.FPS))))      # прогноз плана — по 120 кадрам девушки (хвост проверяется по готовому файлу)
_variant = B.variant


def variant7(rng, plat, n, k, c, lays):
    v = _variant(rng, plat, n, k, c, lays)
    _, tx, ty = B.layer(v["k"], v["px"], v["cy"], v["wrap"])
    v.update(mat_variant(rng), tx=tx, ty=ty, f0=0, mirror=v["mirror"])
    return v


B.variant = variant7
B.render = render7

# ---------- прогноз ХВОСТА в плане (раньше хвост проверялся только по готовому файлу → ~1 отказ на 1 принятый ролик) ----------
MATG: dict = {}
_load_clips = B.load_clips


def load_clips7(torch, dev):
    """Клипы девушек + все материалы Drive целиком (серые 108×192 в half) — в видеокарту один раз."""
    out = _load_clips(torch, dev)
    import numpy as np
    for m in MATS:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(MAT / m), "-vf",
                              f"fps={B.FPS},scale={B.LW}:{B.LH}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        MATG[m] = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, B.LH, B.LW).copy()).to(dev).half()
    return out


def pred_cells7(torch, F, clip_t, v: dict, lay_npz: dict):
    """Прогноз клеток 16×17 всех 210 кадров: голова (кроп/зеркало/яркость клипа) + хвост (кроп материала, яркость −0.2) + слой текста."""
    s = B.W / B.LW
    x0, y0, w, h = (int(round(q / s)) for q in (v["x0"], v["y0"], v["w"], v["h"]))
    nh = int(HEAD * B.FPS)
    idx = list(range(min(len(clip_t), nh)))
    idx += [idx[-1]] * (nh - len(idx))                                 # 119 кадров → последний повторён (как tpad в рендере)
    fr = clip_t[idx][:, y0:y0 + h, x0:x0 + w].float()
    if v["mirror"]:
        fr = fr.flip(2)
    hc = (F.adaptive_avg_pool2d(fr[:, None], (16, 17))[:, 0] + 255 * v["bri"]).clamp(0, 255)
    M = MATG[v["mat"]]
    f0 = int(round(v["mt"] * B.FPS))
    nt = int(TAIL * B.FPS)
    ti = [min(f0 + i, len(M) - 1) for i in range(nt)]
    mx, my, mw, mh = (int(round(q / s)) for q in (v["mx"], v["my"], v["mw"], v["mh"]))
    tr = M[ti][:, my:my + mh, mx:mx + mw].float()
    tc = F.adaptive_avg_pool2d(tr[:, None], (16, 17))[:, 0]
    tc = ((tc - 128) * 1.05 + 128 - 51).clamp(0, 255)                    # eq=brightness=-0.2:contrast=1.05
    c = torch.cat([hc, tc])
    a = torch.from_numpy(lay_npz["a"]).to(c.device)
    lum = torch.from_numpy(lay_npz["l"]).to(c.device)
    return c * (1 - a) + lum


B.load_clips = load_clips7
B.pred_cells = pred_cells7

if __name__ == "__main__":
    if "--test" in sys.argv:
        out = B.WORK / "test_v7"
        out.mkdir(parents=True, exist_ok=True)
        rows = B.plan(8, order=[("TT", 0), ("YT", 1), ("IG", 2)], verbose=False, seed=int(time.time()))
        for v in rows:
            d = out / f"1781v7_t{v['k']}_{v['plat'].lower()}.mp4"
            render7(v, d)
            print(d.name, v["clip"], v["mat"], "bad:", len(G.bad_frames(d)), flush=True)
    elif "--replan" in sys.argv:
        import json, re
        sys.argv.remove("--replan")
        old = json.loads((B.WORK / "plan.json").read_text(encoding="utf-8")) if (B.WORK / "plan.json").exists() else []
        have = set()
        for plat, d in B.FOLDER.items():
            for f in (ROOT / "output" / d).glob("*.mp4"):
                m = re.search(r"_(\d{3})_1\.mp4$", f.name)
                if m and ".part" not in f.name:
                    have.add((plat, int(m.group(1)) - 1))
        for f in (ROOT / "output").glob("1781v7_drops_*/*.part.mp4"):
            f.unlink()
        for f in (B.WORK / "claims").glob("*.claim"):                  # заявки убитой сборки
            f.unlink()
        keep = [r for r in old if (r["plat"], r["n"]) in have]
        miss = [(p, n) for p, n in B.order_rows() if (p, n) not in have]
        print(f"готово на диске {len(have)}, спланировать заново {len(miss)}", flush=True)
        new = B.plan(int(sys.argv[sys.argv.index("--margin") + 1]) if "--margin" in sys.argv else 8, order=miss,
                     seed=int(time.time()) % 100000, preload=True)
        (B.WORK / "plan.json").write_text(json.dumps(keep + new), encoding="utf-8")
        print(f"в плане {len(keep) + len(new)} из {len(keep) + len(miss)}", flush=True)
    else:
        raise SystemExit(B.main())
