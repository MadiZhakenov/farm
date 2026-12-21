"""POST-2417: воркер на ВСТРОЕННОЙ графике ПК (Intel UHD 770, Quick Sync) — раскладки F и C целиком в ffmpeg.

Python кадры не трогает: распаковка и уменьшение рекламы — Quick Sync (vpp_qsv), в обычной памяти только дешёвое
(подложка, углы, размытый фон 54×96), кодирование — h264_qsv, музыка сводится той же командой. RTX не занят вообще.
Строки берёт теми же заявками, что build_2417_batch (с конца списка), приёмка — та же B.check.

  python build_2417_igpu.py test            → по одному F и C в output/_work/2417/igpu + замер и покадровая сверка
  python build_2417_igpu.py run --threads 3 → воркер
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image

os.environ["W2417_FFMPEG"] = "1"                 # в build_2417_batch: без torch
import build_2417 as M                           # noqa: E402
import build_2417_batch as B                     # noqa: E402
from core import gpu_ffmpeg as G                 # noqa: E402
from core.plan_first import run_watch            # noqa: E402

ROOT = B.ROOT
IG = ROOT / "output/_work/2417/igpu"
W, H, FPS = 1080, 1920, 30
RED = (252, 63, 29)
TAG = f"{B.HOST}-igpu"
QSV_IN = ["-hwaccel", "qsv", "-hwaccel_device", "qs", "-hwaccel_output_format", "qsv", "-c:v", "h264_qsv"]
QSV_ENC = ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "25", "-bf", "0", "-g", "250"]
NV_ENC = ["-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr", "-cq", "21", "-maxrate", "9M", "-bufsize", "18M"]
ENC = os.environ.get("IG_ENC", "qsv")             # qsv | nvenc — кто кодирует
DEC = os.environ.get("IG_DEC", "qsv")             # qsv | cpu — кто распаковывает и уменьшает рекламу
_LK = threading.Lock()


def rrect(h: int, w: int, r: float, soft: float = 1.5) -> np.ndarray:
    """Как wrap_2417.rrect (скруглённый прямоугольник 0…1), но без torch."""
    y = np.arange(h, dtype=np.float32)[:, None] + 0.5
    x = np.arange(w, dtype=np.float32)[None] + 0.5
    dx = np.clip(np.maximum(r - x, x - (w - r)), 0, None)
    dy = np.clip(np.maximum(r - y, y - (h - r)), 0, None)
    return np.clip(0.5 - (np.sqrt(dx * dx + dy * dy) - r) / soft, 0, 1)


def f_top(title: list[str], bg: tuple, stem: str) -> Path:
    """Всё неподвижное раскладки F одним PNG: фон + заголовок + красная рамка; прозрачно там, где видна реклама."""
    with _LK:
        t = M.text_layer(title, M.font("bold", 54), 262, accent={1: RED} if len(title) > 1 else None, name=f"Fi_{stem}",
                         shadow=False)
        tit = np.asarray(Image.open(t).convert("RGBA")).astype(np.float32)
        t.unlink(missing_ok=True)
    fw, fh, fx, fy, r = G._even(W * 0.8), G._even(H * 0.8), (W - G._even(W * 0.8)) // 2, 352, 36
    base = np.empty((H, W, 3), np.float32)
    base[:] = bg
    a = tit[..., 3:] / 255
    base = base * (1 - a) + tit[..., :3] * a
    ring = np.clip(rrect(fh + 8, fw + 8, r + 4) - np.pad(rrect(fh, fw, r), 4), 0, 1)[..., None]
    reg = base[fy - 4:fy + fh + 4, fx - 4:fx + fw + 4]
    reg[:] = reg * (1 - ring) + np.array(RED, np.float32) * ring
    alpha = np.ones((H, W), np.float32)
    alpha[fy:fy + fh, fx:fx + fw] = 1 - rrect(fh, fw, r)
    out = IG / "tmp" / f"Ftop_{stem}.png"
    Image.fromarray(np.dstack([np.clip(base + 0.5, 0, 255), alpha * 255 + 0.5]).astype(np.uint8), "RGBA").save(out, compress_level=1)
    return out


def c_mask() -> Path:
    out = IG / "mask_c_652x1160_28.png"
    with _LK:
        if not out.exists():
            Image.fromarray((rrect(1160, 652, 28) * 255 + 0.5).astype(np.uint8), "L").save(out)
    return out


def audio_graph(ai: int, mi: int, D: float, vol: float = 0.30) -> str:
    """Как build_2417_batch.music_bed: музыка с первой секунды, тише под голос, итог −14 LUFS."""
    return (f"[{ai}:a]aresample=48000,asplit=2[v1][v2];"
            f"[{mi}:a]aresample=48000,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,volume={vol},"
            f"afade=t=in:st=0:d=0.05,afade=t=out:st={D - 1.2:.3f}:d=1.2[m];"
            f"[m][v1]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[md];"
            f"[v2][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")


def build(j: dict, dest: Path, slime_cpu: bool = False) -> float:
    """Готовый ролик с музыкой одной командой ffmpeg. Вернуть ожидаемую длительность."""
    ad = ROOT / j["ad"]
    D = M.dur(ad)
    mus = sorted((ROOT / "downloads/yt_music_fix_1119/noCID").glob(f"{j['track']}*.mp3"))[0]
    pts = f"setpts=N/({FPS}*TB)"
    slime_cpu = slime_cpu or DEC == "cpu"
    ins = (["-init_hw_device", "qsv=qs", "-filter_hw_device", "qs", *QSV_IN, "-i", str(ad)] if DEC == "qsv" else
           ["-i", str(ad)])
    extra: list[Path] = []
    if j["fmt"] == "F":
        top = f_top(j["title"], tuple(j["bg"]), dest.stem)
        extra.append(top)
        fw, fh, fx, fy = G._even(W * 0.8), G._even(H * 0.8), (W - G._even(W * 0.8)) // 2, 352
        ins += ["-i", str(top), "-ss", f"{float(j['ss']):.2f}", "-stream_loop", "-1", "-i", str(mus)]
        src = (f"[0:v]vpp_qsv=w={fw}:h={fh},hwdownload,format=nv12" if DEC == "qsv" else
               f"[0:v]scale={fw}:{fh}:flags=bilinear,format=nv12")
        fg = (f"{src},{pts},pad={W}:{H}:{fx}:{fy}:black[p];"
              f"[1:v]format=yuva420p[t];[p][t]overlay=0:0:format=yuv420[v];" + audio_graph(0, 2, D))
    elif j["fmt"] == "C":
        OH, AH = 760, 1160
        aw = G._even(W * AH / H)
        y0 = min(H - OH, int(j["crop_y"]))
        hf = ",hflip" if j["mirror"] else ""
        if slime_cpu:
            ins += ["-ss", f"{float(j['slime_t0']):.3f}", "-t", f"{D + 1:.3f}", "-i", str(ROOT / j["slime"])]
            sl = f"[1:v]crop={W}:{OH}:0:{y0}{hf},format=yuv420p,{pts}[sl];"
        else:
            ins += [*QSV_IN, "-ss", f"{float(j['slime_t0']):.3f}", "-t", f"{D + 1:.3f}", "-i", str(ROOT / j["slime"])]
            sl = f"[1:v]vpp_qsv=cw={W}:ch={OH}:cx=0:cy={y0}:w={W}:h={OH},hwdownload,format=nv12{hf},{pts}[sl];"
        ins += ["-i", str(c_mask()), "-ss", f"{float(j['ss']):.2f}", "-stream_loop", "-1", "-i", str(mus)]
        dk = "lutyuv=y='16+(val-16)*0.6':u='128+(val-128)*0.6':v='128+(val-128)*0.6'"
        src = (f"[0:v]vpp_qsv=w={aw}:h={AH},hwdownload,format=nv12" if DEC == "qsv" else
               f"[0:v]scale={aw}:{AH}:flags=bilinear")
        fg = (f"{src},format=yuv420p,{pts},split[a][b];"
              f"[b]scale={aw // 12}:{AH // 12}:flags=area,avgblur=3,avgblur=3,avgblur=3,{dk},"
              f"scale={W}:{AH}:flags=bilinear,pad={W}:{H}:0:{OH}:black[bg];"
              f"[a]format=yuva420p[aa];[2:v]format=gray[mk];[aa][mk]alphamerge[ac];"
              f"[bg][ac]overlay={(W - aw) // 2}:{OH}:format=yuv420[c1];" + sl +
              f"[c1][sl]overlay=0:0:format=yuv420[v];" + audio_graph(0, 3, D))
    else:
        raise ValueError(j["fmt"])
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fg, "-map", "[v]", "-map", "[a]", "-r", str(FPS),
           *(QSV_ENC if ENC == "qsv" else NV_ENC), "-c:a", "aac", "-b:a", "192k", *G.CLEAN, "-t", f"{D:.3f}", str(dest)]
    r = run_watch(cmd, stall_s=60, limit_s=300)
    for p in extra:
        p.unlink(missing_ok=True)
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError(r.stderr.decode(errors="ignore")[-1200:])
    return D


def one(j: dict) -> bool:
    dest = B.OUTS[j["part"]] / j["name"]
    fin = IG / "tmp" / f"{j['i']:04d}.mp4"
    t0 = time.time()
    want = build(j, fin)
    err = B.check(j, fin, want)
    if err:
        B.log(f"{j['name']} {j['fmt']} БРАК (igpu): {err} ({j['ad']})")
        fin.unlink(missing_ok=True)
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(fin, dest)
    B.log(f"{j['name']} {j['fmt']} ok {time.time() - t0:.0f} с (igpu)")
    return True


def run(nth: int, fmts: set) -> int:
    jobs = json.loads(B.JOBS.read_text(encoding="utf-8"))
    (IG / "tmp").mkdir(parents=True, exist_ok=True)
    for c in B.CLAIM.glob("*.claim"):                       # свои заявки прошлого запуска без готового — снова в работу
        try:
            if c.read_text(errors="ignore") == TAG:
                c.unlink()
        except OSError:
            pass
    it = iter(reversed(jobs))
    lk = threading.Lock()

    def take():
        with lk:
            for j in it:
                if j["fmt"] not in fmts or (B.OUTS[j["part"]] / j["name"]).exists():
                    continue
                try:
                    fd = os.open(B.CLAIM / f"{j['i']:04d}.claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, TAG.encode())
                    os.close(fd)
                except FileExistsError:
                    continue
                return j
        return None

    def loop():
        while (j := take()) is not None:
            cl = B.CLAIM / f"{j['i']:04d}.claim"
            B.prog(f"2417 Яндекс: собираю {j['name']} ({j['fmt']}, встроенная графика)")
            ok = False
            for _ in range(2):
                try:
                    if one(j):
                        ok = True
                        break
                except Exception as e:  # noqa: BLE001
                    B.log(f"{j['name']} {j['fmt']} ОШИБКА (igpu): {str(e)[-300:]}\n{traceback.format_exc()[-400:]}")
            if not ok:
                cl.unlink(missing_ok=True)                  # не вышло — отдать основной партии
    ths = [threading.Thread(target=loop, daemon=True) for _ in range(nth)]
    for th in ths:
        th.start()
        time.sleep(1.0)
    for th in ths:
        th.join()
    B.prog("2417 Яндекс: воркер встроенной графики закончил")
    return 0


def test() -> int:
    """По одному F и C (строки из плана, в заявки не лезет) ×3 одновременно: скорость + файлы для сверки."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = json.loads(B.JOBS.read_text(encoding="utf-8"))
    (IG / "tmp").mkdir(parents=True, exist_ok=True)
    jf = next(j for j in reversed(jobs) if j["fmt"] == "F")
    jc = next(j for j in reversed(jobs) if j["fmt"] == "C" and j["mirror"])
    todo = [("F", jf, False), ("C", jc, False), ("Ccpu", jc, True)]

    def go(a):
        name, j, sc = a
        t0 = time.time()
        d = IG / f"test_{name}.mp4"
        D = build(j, d, slime_cpu=sc)
        dt = time.time() - t0
        return f"{name}: {dt:.1f} с, {D * FPS / dt:.0f} к/с, {d.stat().st_size / 1e6:.1f} МБ, check='{B.check(j, d, D)}' ad={j['ad']}"
    for a in todo:                                           # по одному
        print("один:", go(a), flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(go, [todo[0], todo[1], todo[0], todo[1]]))
    print("4 сразу:", f"{time.time() - t0:.1f} с →", f"{4 * 60 / (time.time() - t0):.1f} роликов/мин")
    for r in res:
        print("  ", r)
    (IG / "test_jobs.json").write_text(json.dumps(dict(F=jf, C=jc), ensure_ascii=False), encoding="utf-8")
    return 0


def bench() -> int:
    """2 F + 2 C одновременно, без приёмки: чистая скорость варианта IG_ENC × IG_DEC."""
    from concurrent.futures import ThreadPoolExecutor
    J = json.loads((IG / "test_jobs.json").read_text(encoding="utf-8"))
    (IG / "tmp").mkdir(parents=True, exist_ok=True)
    todo = [(f"b_{ENC}_{DEC}_{k}{i}", J[k]) for i in (1, 2) for k in ("F", "C")]
    t0 = time.time()

    def go(a):
        t = time.time()
        d = IG / f"{a[0]}.mp4"
        build(a[1], d)
        return f"{a[0]} {time.time() - t:.1f} с {d.stat().st_size / 1e6:.1f} МБ"
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(go, todo))
    dt = time.time() - t0
    print(f"ВАРИАНТ кодирует {ENC}, распаковывает {DEC}: 4 ролика за {dt:.1f} с → {240 / dt:.1f} роликов/мин; {res}", flush=True)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "bench":
        sys.exit(bench())
    if a and a[0] == "test":
        sys.exit(test())
    nth = int(a[a.index("--threads") + 1]) if "--threads" in a else 3
    fm = set(a[a.index("--fmts") + 1].split(",")) if "--fmts" in a else {"F", "C"}
    sys.exit(run(nth, fm))
