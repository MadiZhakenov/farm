#!/usr/bin/env python3
"""1809 OneState KR «DLSS 꺼짐 / DLSS 5 켜짐» (ТЗ 26.11): до/после обновления 1.3, 500 TT + 500 YT, 11 с, 1080×1920 30 к/с.

  0–~5 с   ракурс A целиком: «до» → шторка клиента (вшита в футаж) → «после»; текст «до» сменяется на «после»
           ровно в середине шторки, туда же — удар музыки (трек сдвинут под шторку).
  ~5–8 с   ракурс B, только «после» — держим красивый кадр, фраза «참고로 폰임 / 이거 모바일임 💀 …».
  8–11 с   ракурс C «после», затемнён, крупно промобаннер STATEDQVH + призыв (OneState 1.3 — iOS·안드로이드 무료 …).
  Сверху весь ролик (кроме заставки) — небольшой промобаннер STATEDQVH (как в примерах клиента).
Футаж — клиента (downloads/1809/foot/*_9x16, 25 к/с), «до» не портим. Музыка — официальная OneState (downloads/1809/music).

  python build_1809_os_dlss.py --test
  python build_1809_os_dlss.py --batch --tt 500 --yt 500 --jobs 8
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1814_os_memes as K  # noqa: E402  (корейский шрифт + эмодзи, line_img)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1809"
WORK = ROOT / "output" / "_work" / "1809"
FOLDER = {"TT": "1809_onestate_STATEDQVH_TT_500", "YT": "1809_onestate_STATEDQVH_YT_500"}
CLIPS = [f"{i}_9x16" for i in range(1, 7)]
WIPES = json.loads((D / "wipes.json").read_text(encoding="utf-8"))
SFPS = 25
BANNER = D / "banner" / "OneState_PromoBanner_V2_Loop_NoAmount_KO_04_STATEDQVH.mov"
BAN_BOX = (42, 834, 984, 252)                                # где в баннере сам баннер (x, y, w, h)
MUSIC = {"something": (D / "music" / "(NEW APRIL) Something from Nothing (Instrumental).mp3",
                       json.loads((D / "music" / "(NEW APRIL) _beats.json").read_text()) if (D / "music" / "(NEW APRIL) _beats.json").exists() else None),
         "drive": (D / "music" / "soap. - drive.wav", None)}
BEFORE = ["DLSS: OFF", "DLSS 꺼짐 💀", "그래픽: 감자 🥔", "레이 트레이싱: OFF", "그래픽: 최저옵 💀", "텍스처: 실종", "그래픽: 2005년 감성"]
AFTER = ["DLSS 5: ON", "DLSS 5 켜짐 🔥", "그래픽: 풀옵 🚀", "레이 트레이싱: ON", "그래픽: 울트라 🔥", "텍스처: 미쳤다", "그래픽: 신세계"]
PHRASE = ["참고로 폰임", "DLSS 아님. 업데이트임.", "이거 모바일임 💀", "같은 폰, 같은 프레임", "이게 폰에서 돌아간다고",
          "이 정도면 폰겜 맞냐고ㅋㅋ", "폰겜 그래픽 수준 실화냐"]
CTA = ["OneState 1.3\niOS·안드로이드 무료", "코드 STATEDQVH", "직접 확인해 봐"]
B_NF, C_NF = 90, 90                                          # 3 с «после» + 3 с заставка
TOP_BAN_W = 640
TOP_BAN_Y = 205
TXT_Y = 420


def beats(name: str) -> list[float]:
    p = WORK / f"beats_{name}.json"
    if p.exists():
        return json.loads(p.read_text())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(MUSIC[name][0]), "-ac", "1", "-ar", "22050", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    hop = 512
    e = np.array([np.sqrt((x[i:i + 1024] ** 2).mean()) for i in range(0, len(x) - 1024, hop)])
    flux = np.maximum(0, np.diff(e))
    thr = np.percentile(flux, 99.0)
    out = []
    for i in np.where(flux > thr)[0]:
        t = i * hop / 22050
        if t > 6 and (not out or t - out[-1] > 0.45):
            out.append(round(t, 3))
    WORK.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


# ---------------- слои ----------------
def text_png(s: str, px: int, fill, name: str) -> tuple[Path, int, int]:
    d = WORK / "txt"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}_{abs(hash((s, px, fill))) % 10 ** 9}.png"
    if not p.exists():
        while True:
            ims = [K.line_img(ln, px, fill, max(8, px // 9)) for ln in s.split("\n")]
            if max(i.width for i in ims) <= 760 or px < 50:
                break
            px -= 6
        gap = -round(px * 0.15)
        im = Image.new("RGBA", (max(i.width for i in ims), sum(i.height for i in ims) + gap * (len(ims) - 1)), (0, 0, 0, 0))
        yy = 0
        for i in ims:
            im.alpha_composite(i, ((im.width - i.width) // 2, yy))
            yy += i.height + gap
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(im, ((W - im.width) // 2, TXT_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"текст вне безопасной зоны: {s} {bad}")
        import os
        tmp = p.with_name(f"{p.stem}.{os.getpid()}_{random.randrange(10 ** 9)}.png")
        im.save(tmp)
        try:
            os.replace(tmp, p)
        except PermissionError:                                # другой поток уже положил тот же файл
            tmp.unlink(missing_ok=True)
    with Image.open(p) as im:
        return p, im.width, im.height


# ---------------- план ----------------
def variant(rng: random.Random) -> dict:
    a, b, c = rng.sample(CLIPS, 3)
    music = rng.choice(list(MUSIC))
    return dict(a=a, b=b, c=c, before=rng.randrange(len(BEFORE)), after=rng.randrange(len(AFTER)),
                phrase=rng.randrange(len(PHRASE)), cta=rng.randrange(len(CTA)), px=rng.choice([124, 132, 140]),
                music=music, beat_k=rng.randrange(10 ** 6), zoom=round(rng.uniform(1.0, 1.06), 3),
                fill=rng.choice([(255, 255, 255), (255, 226, 60)]))


def timeline(v: dict) -> dict:
    wa = WIPES[v["a"]]
    na = round(wa["n"] / SFPS * FPS)                           # ракурс A целиком в кадрах 30 к/с
    sw = round((wa["w0"] + wa["w1"]) / 2 / SFPS * FPS)         # середина шторки
    wb, wc = WIPES[v["b"]], WIPES[v["c"]]
    b0 = (wb["w1"] + 3) / SFPS                                 # «после» B
    c0 = (wc["w1"] + 3) / SFPS
    return dict(na=na, sw=sw, b0=b0, c0=c0, nf=na + B_NF + C_NF)


# ---------------- звук ----------------
def load_audio(path: Path, t0: float, dur: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(path), "-f", "f32le",
                          "-ac", "2", "-ar", str(SR), "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def build_audio(v: dict, tl: dict, dest: Path) -> None:
    bs = [b for b in beats(v["music"]) if b > tl["sw"] / FPS + 2]
    b = bs[v["beat_k"] % len(bs)]
    ss = b - tl["sw"] / FPS                                    # удар — в середину шторки
    n = tl["nf"] * SR // FPS
    x = load_audio(MUSIC[v["music"]][0], ss, n / SR)[:n]
    if len(x) < n:
        x = np.concatenate([x, np.zeros((n - len(x), 2), np.float32)])
    fi, fo = int(0.15 * SR), int(0.6 * SR)
    x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    rms = np.sqrt((x ** 2).mean()) + 1e-9
    x *= 10 ** ((-14 - 20 * np.log10(rms)) / 20)
    x = (0.92 * np.tanh(x / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    tl = timeline(v)
    build_audio(v, tl, keep / "a.wav")
    z = v["zoom"]
    cw, ch = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    crop = ((W - cw) // 2 // 2 * 2, (H - ch) // 2 // 2 * 2, cw, ch) if z > 1.001 else None
    src = lambda k: D / "foot" / f"{k}.mp4"  # noqa: E731
    ins = [*G.gpu_input(src(v["a"]), crop=crop, resize=(W, H) if crop else None),
           "-ss", f"{tl['b0']:.3f}", *G.gpu_input(src(v["b"]), crop=crop, resize=(W, H) if crop else None),
           "-ss", f"{tl['c0']:.3f}", *G.gpu_input(src(v["c"]), crop=crop, resize=(W, H) if crop else None)]
    fc = [f"[0:v]fps={FPS},setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop={tl['na']},trim=end_frame={tl['na']},"
          f"setpts=PTS-STARTPTS,format=yuv420p[pa]",
          f"[1:v]fps={FPS},setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop={B_NF},trim=end_frame={B_NF},"
          f"setpts=PTS-STARTPTS,format=yuv420p[pb]",
          f"[2:v]fps={FPS},setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop={C_NF},trim=end_frame={C_NF},"
          f"setpts=PTS-STARTPTS,format=yuv420p,eq=brightness=-0.18:saturation=0.9[pc]",
          "[pa][pb][pc]concat=n=3:v=1:a=0,setpts=N/30/TB[base]"]
    na, sw, nf = tl["na"], tl["sw"], tl["nf"]
    e_cta = nf - C_NF
    x, y, bw, bh = BAN_BOX
    th = round(bh * TOP_BAN_W / bw / 2) * 2
    ins += ["-stream_loop", "-1", "-i", str(WORK / "banner_crop.mov")]   # полоса баннера 984×252 (не ProRes 1080×1920)
    fc.append(f"[3:v]fps={FPS},format=yuva420p,trim=end_frame={nf},setpts=PTS-STARTPTS,split=2[bn1][bn2]")
    fc.append(f"[bn1]scale={TOP_BAN_W}:{th}[bs]")
    fc.append(f"[base][bs]overlay={(W - TOP_BAN_W) // 2}:{TOP_BAN_Y}:enable='lt(n,{e_cta})':format=yuv420[b1]")
    fc.append(f"[b1][bn2]overlay={(W - bw) // 2}:760:enable='gte(n,{e_cta})':format=yuv420[b2]")
    layers = [(BEFORE[v["before"]], 0, sw, v["px"], v["fill"], TXT_Y),
              (AFTER[v["after"]], sw, na, v["px"], v["fill"], TXT_Y),
              (PHRASE[v["phrase"]], na, e_cta, v["px"] - 8, (255, 255, 255), TXT_Y),
              (CTA[v["cta"]], e_cta + 6, nf, 84, (255, 226, 60), 1080)]
    cur = "[b2]"
    for j, (s, a0, a1, px, fill, yy) in enumerate(layers):
        p, tw, th2 = text_png(s, px, fill, f"l{j}")
        ii = sum(1 for q in ins if q == "-i")
        ins += ["-i", str(p)]
        fc.append(f"[{ii}:v]format=rgba[t{j}];{cur}[t{j}]overlay={(W - tw) // 2}:{yy}:enable='between(n,{a0},{a1 - 1})'"
                  f":format=yuv420[o{j}]")
        cur = f"[o{j}]"
    fc.append(f"{cur}format=yuv420p[v]")
    ai = sum(1 for q in ins if q == "-i")
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{ai}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    tmp.replace(dest)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))

    def one(k):
        v = variant(rng)
        v["a"] = CLIPS[k]
        v["b"], v["c"] = rng.sample([c for c in CLIPS if c != v["a"]], 2)
        dest = out / f"1809_t{k + 1}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, range(6)))
    for dest, v in res:
        print(dest.name, v["a"], v["b"], v["c"], v["music"], f"{timeline(v)['nf'] / FPS:.1f} с",
              "брак", len(G.bad_frames(dest)), flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1809_os_dlss.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"onestate_dlss_{plat.lower()}_{i + 1:03d}_1809.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1809)) & 0xFFFFFFFF)
        for _ in range(5):
            try:
                render(variant(rng), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1809 OneState DLSS: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
