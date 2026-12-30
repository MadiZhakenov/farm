#!/usr/bin/env python3
"""POST-2714 «Ферма финал» (30.12): 10 рилсов ссылкой.
ТЗ: «Скопировать видосы (пересобрать, в тт похожий скачать часть этого, часть наших с фермы) суть — показать лайфстайл» —
рефы @noahprofitphones Dd1G365NbIO (Ferrari в Альпах), Db9esLZCpbM, DdMosMNtqDu, DgkL244oY4i + текст «какие могут быть причины,
что ты никогда не показываешь своё лицо? / также причина:» на пару роликов.
Ролик = куски лайфстайла из ТикТока (downloads/2714_life: суперкары от первого лица, без лиц и чужих надписей, один кусок —
один план, скорость 1×) + наша ферма IMG_4130_30 в «ночном» виде и со стабилизацией из build_2702_farm (монитор не трогаем).
Текст и звук — рефа.
  python build_2714_farm.py test [имя …]   → output/_work/2714/test
  python build_2714_farm.py batch          → output/2714_farm_IG_10
  python build_2714_farm.py plan           → output/_work/2714/plan.json (без сборки)"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
import numpy as np  # noqa: E402

import build_2702_farm as B  # noqa: E402

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "2714"
LIFE = ROOT / "downloads" / "2714_life"
REF = ROOT / "downloads" / "2714_ref"
OUT = ROOT / "output" / "2714_farm_IG_10"
FARM_Z = 1.14                                               # запас стабилизации фермы (как в 2702); лайфстайл — без зума

# лайфстайл: файл, шаг кадров (60 к/с → каждый второй, скорость ровно 1×)
SRCS = {
    "roman": ("itsromanfedorov_7660696882687102222.mp4", 1),    # ключ Ferrari в руке → красная Portofino в гараже → кнопка старта
    "lux": ("luxuryobsession.ch_7699940446348332310.mp4", 1),   # Ferrari 458 в Альпах: едет на камеру, руль от первого лица
    "sp3": ("shaun.cars_7681951835824917782.mp4", 2),           # красная Daytona SP3 на альпийской дороге, дверь, руль
    "quent": ("quent1_cars_7683575918849314080.mp4", 2),        # SP3 проезжает альпийскую деревню
    "rich": ("richreviews_7706928403634736406.mp4", 2),         # руль Ferrari от первого лица, горы
    "rev": ("shaun.cars_7624165051364117782.mp4", 2),           # Lamborghini Reventón на закате у озера
    "monaco": ("iamg45__7398526033193880864.mp4", 2),           # ночной Монако от первого лица
}
AUD = {"r1": "Db9esLZCpbM", "r2": "Dd1G365NbIO", "r3": "DdMosMNtqDu", "r4": "DgkL244oY4i"}
NF = {"r1": 186, "r2": 437, "r3": 338, "r4": 205}           # кадров в ролике = длина звука рефа

T1 = ["POV: you’re posting", "1’500 reels/day"]
T2 = ["All because one random night I", "decided controlling 100 Phones", "manually was stupid"]
T3 = ["Starting from zero?", "", "40 Phones", "80 Accounts", "800 Reels/day", "24,000/month", "", "That’s enough attempts"]
T4 = ["“Be realistic, you can’t", "post 10,000 Reels a day”", "", "Me:"]
T5 = ["“What could be the reasons", "you never show your face?”", "", "Also the reason:"]

# имя: звук рефа, y текста, строки, куски: ("farm", начало с, кадров) | (лайфстайл, начало с, кадров)
V = {
    "allbecause_a": ("r2", .14, T2, [("roman", 0.5, 96), ("farm", 1.3, 155), ("lux", 7.5, 75), ("lux", 11.7, 111)]),
    "allbecause_b": ("r2", .14, T2, [("quent", 0.4, 120), ("farm", 88.0, 168), ("sp3", 4.75, 82), ("quent", 9.0, 67)]),   # sp3 7.5–10.4 не брать: пара на дороге
    "pov1500_a": ("r1", .30, T1, [("farm", 64.6, 102), ("monaco", 3.0, 84)]),
    "pov1500_b": ("r1", .30, T1, [("farm", 43.0, 99), ("rev", 2.0, 87)]),
    "zero_a": ("r3", .50, T3, [("sp3", 0.1, 135), ("farm", 31.8, 203)]),
    "zero_b": ("r3", .12, T3, [("farm", 58.0, 180), ("rev", 5.0, 158)]),
    "realistic_a": ("r4", .105, T4, [("farm", 16.6, 129), ("rich", 0.2, 76)]),
    "realistic_b": ("r4", .14, T4, [("roman", 3.5, 75), ("farm", 78.0, 130)]),
    "face_a": ("r3", .14, T5, [("farm", 50.4, 150), ("quent", 4.5, 123), ("rev", 11.5, 65)]),
    "face_b": ("r4", .12, T5, [("roman", 10.8, 95), ("farm", 110.6, 110)]),
}
NAMES = {n: f"2714_farm_{i:02d}_{n}.mp4" for i, n in enumerate(V, 1)}


def plan() -> dict:
    out = {}
    for n, (a, ty, lines, segs) in V.items():
        assert sum(s[2] for s in segs) == NF[a], (n, sum(s[2] for s in segs), NF[a])
        k, rows = 0, []
        for src, t0, nf in segs:
            step = 1 if src == "farm" else SRCS[src][1]
            f0 = round(t0 * FPS * step)
            rows.append(dict(src=src, file=str(B.SRC if src == "farm" else LIFE / SRCS[src][0]), t0=t0, f0=f0, step=step, n=nf, at=k,
                             z=FARM_Z if src == "farm" else 1.0))
            k += nf
        out[n] = dict(file=NAMES[n], audio=AUD[a], frames=NF[a], ty=ty, text=lines, segs=rows)
    return out


def cap(lines: list[str], ty: float) -> np.ndarray:
    for px in (58, 56, 54, 52, 50, 48):                     # самый крупный кегль, при котором строки рефа влезают в рамку 800 px
        try:
            return B.caption(lines, ty, px)
        except AssertionError:
            continue
    raise AssertionError(("рамка", lines))


def reader(path: Path, t0: float, n: int, step: int):
    """n кадров BGR подряд с момента t0; step=2 — каждый второй (60 → 30 к/с, без повторов и пропусков)."""
    fps = FPS * step
    vf = ("select='not(mod(n\\,2))'," if step == 2 else "") + "scale=1080:1920:in_color_matrix=bt709:out_color_matrix=bt709"
    return subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(0, t0 - .5 / fps):.4f}", "-i", str(path), "-an", "-vf", vf,
                             "-frames:v", str(n), "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)


def progress(stage: str, done: int, total: int) -> None:
    d = ROOT / "output" / "_work" / "_qa_progress"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{os.getpid()}.json").write_text(json.dumps({"stage": stage, "done": done, "total": total, "project": "2714 Ферма финал"}, ensure_ascii=False), encoding="utf-8")


CPU = bool(os.environ.get("FARM_CPU"))                     # видеокарта занята чужими партиями (30.12: 7,2–7,9 ГБ из 8) → тот же расчёт на процессоре
X264 = ["-c:v", "libx264", "-preset", "fast", "-crf", "19", "-maxrate", "6M", "-bufsize", "12M",
        "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]


def build(names: list[str], dst: Path) -> None:
    import contextlib
    from core import gpu_ffmpeg as G
    if CPU:
        import torch as _t
        _t.set_num_threads(int(os.environ.get("FARM_THREADS", "4")))
        B.dev = lambda: (_t, _t.device("cpu"))
        gpu_slot, venc = contextlib.nullcontext, X264
    else:
        from core.gpu_slots import gpu_slot
        venc = G.NVENC
    torch, d = B.dev()
    dst.mkdir(parents=True, exist_ok=True)
    P = plan()
    for done, n in enumerate(names):
        progress("сборка", done, len(names))
        p, t0 = P[n], time.time()
        if (dst / p["file"]).exists():
            continue
        try:                                                 # заявка: несколько процессов делят ролики
            os.close(os.open(dst / (p["file"] + ".claim"), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            continue
        o = torch.from_numpy(cap(p["text"], p["ty"])).to(d).permute(2, 0, 1).float()
        a = o[3:] / 255
        ov = (o[:3].flip(0) * a, 1 - a)
        dur, ref, out = p["frames"] / FPS, REF / f"{p['audio']}.mp4", dst / (p["file"] + ".part.mp4")
        with gpu_slot():
            enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(ref),
                                    "-filter_complex", "[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[v];"
                                    f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={dur - .25:.3f}:d=0.25,volume={B.gain(ref, dur):.2f}dB,alimiter=limit=0.84:level=0,aresample=44100[a]",
                                    "-map", "[v]", "-map", "[a]", "-r", str(FPS), *venc, "-c:a", "aac", "-b:a", "160k", "-t", f"{dur:.3f}", *G.CLEAN, str(out)], stdin=subprocess.PIPE)
            for s in p["segs"]:
                farm = s["src"] == "farm"
                rd = reader(Path(s["file"]), s["t0"], s["n"], s["step"])
                ST = B.stab(s["f0"], s["n"], FARM_Z) if farm else None
                for i in range(s["n"]):
                    raw = rd.stdout.read(W * H * 3)
                    assert len(raw) == W * H * 3, (n, s["src"], i, "кадров не хватило")
                    fr = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
                    if farm:
                        fin = B.finish(B.compose(fr, dict(night=1, screen=None), i / FPS, None, ST[i]), ov, s["f0"] + i)
                    else:
                        x = torch.from_numpy(fr.copy()).to(d).permute(2, 0, 1).float()
                        fin = (x * ov[1] + ov[0]).clamp(0, 255).round().byte().permute(1, 2, 0).contiguous().cpu().numpy()
                    enc.stdin.write(fin.tobytes())
                rd.stdout.close()
                rd.wait()
            enc.stdin.close()
            if enc.wait():
                raise RuntimeError(n)
        if not CPU:
            torch.cuda.empty_cache()
        out.replace(dst / p["file"])
        (dst / (p["file"] + ".claim")).unlink(missing_ok=True)
        print(p["file"], f"{dur:.2f} с", f"{time.time() - t0:.0f} с", flush=True)
    progress("готово", len(names), len(names))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "plan.json").write_text(json.dumps(plan(), ensure_ascii=False, indent=1), encoding="utf-8")
    from core import preflight
    bad = preflight.check_plans(plan(), zoom_key="z", wide_key=None)
    assert not bad, bad
    if sys.argv[1] == "test":
        build(sys.argv[2:] or list(V), WORK / "test")
    elif sys.argv[1] == "batch":
        build([n for n in V if not (OUT / NAMES[n]).exists()], OUT)
