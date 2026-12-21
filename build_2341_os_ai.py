#!/usr/bin/env python3
"""POST-2341 OneState KR · ИИ-креатор (15.12): «잠깐만… 이게 폰겜이라고?» — удивлённая кореянка в первом кадре → сразу
реальный геймплей OneState, до 6 с, промокод STATEDQVH + плашка игры. 500 TT + 500 YT.

Ролик 5,8 с:
  0–2,0 с  реакция (Veo из кадров Flow, downloads/2341/veo → заготовки 1080×1920 30 к/с), подпись сверху над головой;
  2,0–5,8 с геймплей 1.3/погони (заготовки 1806): резкое окно 16:9 по центру на размытом том же геймплее,
           подпись остаётся сверху, ниже окна — баннер STATEDQVH и «→ $10,000 게임머니».
Подписи — ТЗ дословно (главная + 9 вариантов), переносы — по «/» из ТЗ. Белый текст с чёрной обводкой.

  python build_2341_os_ai.py --prep                 → заготовки реакций (один раз на новые клипы Veo)
  python build_2341_os_ai.py --test                 → output/_work/2341/test (6 роликов)
  python build_2341_os_ai.py --batch --jobs 6 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1806_os_comment as M  # noqa: E402
import build_2170_os_comment as C  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
ID = "2341"
WORK = ROOT / "output" / "_work" / ID
VEO = ROOT / "downloads" / ID / "veo"
PX = ROOT / "downloads" / ID / "veo_px"
FACE_NF = 60                      # 2,0 с
GAME_NF = 114                     # 3,8 с
NF = FACE_NF + GAME_NF            # 5,8 с
M.NF = NF
PER = 200
COUNTS = {"TT": 500, "YT": 500}

CAP_TOP = 250                     # подпись: верх блока (рамка 9:16 — y 200–1540, x 140–940)
WIN_Y, WIN_H = 560, 608           # окно геймплея 1080×608
BAN_W, BAN_Y = 560, 1210
MONEY_Y = 1360

CAPS = [
    ["잠깐만…", "이게 폰겜이라고?"],
    ["폰겜이라길래 봤는데", "잠깐만 이게 뭐임"],
    ["친구가 폰겜 보여 준댔는데", "나 지금 뭐 보는 거임ㅋㅋ"],
    ["아니 잠깐", "이거 진짜 폰으로", "하는 거였음?"],
    ["나만 이거", "폰겜인 줄 몰랐음?"],
    ["폰겜이라고 듣고 다시 봄", "근데 봐도 안 믿김"],
    ["나 방금 친구한테", "“컴 켜야 돼?” 물어봄", "말없이 폰 보여 줌"],
    ["이걸 폰으로 한다고?", "야 방금 거 다시 보여 줘ㅋㅋ"],
    ["친구가 “이거 폰겜임”", "하는 순간 내 표정"],
    ["나 이거 보고", "무슨 게임이냐고 물어봄", "폰겜인 건 더 놀라움"],
]


# ---------------- заготовки реакций ----------------
def prep_one(src: Path) -> dict:
    """Veo → 1080×1920 30 к/с (24 → 30 через интерполяцию движения, без повторов кадров) + первый «чистый» кадр."""
    PX.mkdir(parents=True, exist_ok=True)
    dst = PX / (src.stem + ".mp4")
    if not dst.exists():
        fps = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                              "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip()
        num, den = (int(x) for x in fps.split("/"))
        vf = "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920"
        if abs(num / den - 30) > 0.01:
            vf += ",minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        tmp = dst.with_suffix(".part.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an", "-vf", vf + ",format=yuv420p", "-r", "30",
                        "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", str(tmp)], check=True)
        tmp.replace(dst)
    # «25-й кадр»: Veo держит стартовую картинку и прыгает — начинаем после скачка в первой секунде
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(dst), "-vf", "scale=90:160,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 160, 90).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean((1, 2))
    med = float(np.median(d[:90])) + 1e-3
    jumps = [i + 1 for i in range(min(36, len(d))) if d[i] > 4 * med and d[i] > 2.0]
    s0 = max(jumps) if jumps else 0
    rel = dst.relative_to(ROOT) if dst.is_relative_to(ROOT) else dst
    return {"file": str(rel), "n": len(fr), "s0": s0, "who": src.stem[0].upper()}


def prep() -> list[dict]:
    srcs = sorted(p for p in VEO.glob("*.mp4"))
    with ThreadPoolExecutor(4) as ex:
        faces = list(ex.map(prep_one, srcs))
    faces = [f for f in faces if f["n"] - f["s0"] >= FACE_NF + 6]
    (WORK / "faces.json").write_text(json.dumps(faces, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"реакций: {len(faces)} из {len(srcs)}", [(Path(f['file']).stem, f['s0']) for f in faces], flush=True)
    return faces


def faces() -> list[dict]:
    p = WORK / "faces.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


# ---------------- вариант ----------------
def variant(rng: random.Random, cap: int, face: dict) -> dict:
    n = rng.choice([1, 2, 2])
    lens = [GAME_NF // n] * n
    lens[-1] += GAME_NF - sum(lens)
    pieces = []
    for f, a, b, sp in rng.sample(C.POOL, len(C.POOL)):
        if len(pieces) == n:
            break
        L = lens[len(pieces)]
        t0 = M.clean_t0(rng, f, a, b, L / FPS * sp)
        if t0 is not None and f not in [x[0] for x in pieces]:
            pieces.append((f, t0, L, sp))
    if len(pieces) < n:
        raise RuntimeError("не набрал моментов")
    span = max(0, min(face["n"] - FACE_NF - 2, face["s0"] + 15) - face["s0"])      # удивление сильнее всего в первые ~2,5 с клипа
    return dict(cap=cap, face=face["file"], f0=face["s0"] + rng.randint(0, span), fz=round(rng.uniform(1.0, 1.12), 3),
                fmir=rng.random() < 0.5, pieces=pieces, zoom=round(rng.uniform(1.0, 1.15), 3), xoff=rng.uniform(0.2, 0.8),
                cap_px=rng.choice([64, 68, 72]), music=rng.randrange(len(M.MUSIC)), moff=rng.uniform(0, 40),
                seed=rng.randrange(10 ** 9))


# ---------------- картинки ----------------
def cap_png(v: dict, dest: Path) -> tuple[int, int, int, int]:
    """Подпись: белый текст, чёрная обводка, по центру; возвращает рамку текста."""
    lines = CAPS[v["cap"]]
    px = M.fit_px(lines, M.FB, v["cap_px"], 940 - 140 - 30)
    f = M.font(M.FB, px)
    lh = int(px * 1.3)
    sw = max(5, px // 11)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0s = []
    for i, s in enumerate(lines):
        x = (W - M.text_w(f, s)) // 2
        x0s.append(x)
        d.text((x, CAP_TOP + i * lh), s, font=f, fill=(255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0))
    im.save(dest)
    return min(x0s) - sw, CAP_TOP - sw, W - min(x0s) + sw, CAP_TOP + lh * len(lines) + sw


def money_png(dest: Path) -> None:
    im = Image.new("RGBA", (W, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fm = M.font(M.FB, 40)
    pre, num, post = "→ ", "$10,000", " 게임머니"
    x = (W - M.text_w(fm, pre + num + post)) // 2
    for t, col in ((pre, (255, 255, 255)), (num, (255, 196, 48)), (post, (255, 255, 255))):
        d.text((x, 6), t, font=fm, fill=col, stroke_width=4, stroke_fill=(0, 0, 0))
        x += M.text_w(fm, t)
    im.save(dest)


# ---------------- ролик ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    M.build_audio(v, keep / "a.wav")
    cap_png(v, keep / "cap.png")
    money_png(keep / "money.png")
    ins, fc = [], []
    # 0: реакция
    fw = int(W / v["fz"]) // 2 * 2
    fh = int(H / v["fz"]) // 2 * 2
    ins += ["-ss", f"{v['f0'] / FPS:.3f}", "-i", str(ROOT / v["face"])]
    fc.append(f"[0:v]trim=end_frame={FACE_NF},setpts=N/{FPS}/TB,crop={fw}:{fh}:{(W - fw) // 2}:{int((H - fh) * 0.35) // 2 * 2},"
              f"scale={W}:{H}:flags=lanczos{',hflip' if v['fmir'] else ''},setsar=1,format=yuv420p[face]")
    # 1..k: геймплей
    labs = []
    for j, (f, t0, L, sp) in enumerate(v["pieces"]):
        px = M.D / "px" / Path(f).name
        f = str(px.relative_to(ROOT)) if px.exists() and not (M.D / "px" / (Path(f).name + ".part")).exists() else f
        sw, sh = M.src_wh(f)
        ch = int(sh / v["zoom"]) // 2 * 2
        cw = int(ch * W / WIN_H) // 2 * 2
        cx = int((sw - cw) * v["xoff"]) // 2 * 2
        cy = (sh - ch) // 2 // 2 * 2
        ins += ["-ss", f"{t0:.3f}", *M.gin(ROOT / f, (cx, cy, cw, ch), (W, WIN_H))]
        fc.append(f"[{j + 1}:v]select='not(eq(floor(n/{sp})\\,floor((n-1)/{sp})))',setpts=N/{FPS}/TB,setsar=1,"
                  f"tpad=stop_mode=clone:stop={L},trim=end_frame={L},setpts=PTS-STARTPTS,format=yuv420p[p{j}]")
        labs.append(f"[p{j}]")
    k = len(v["pieces"])
    fc.append(f"{''.join(labs)}concat=n={k}:v=1:a=0,setpts=N/{FPS}/TB,split[g1][g2]")
    fc.append(f"[g2]scale=192:108,boxblur=6:2,scale={H * 16 // 9 // 2 * 2}:{H}:flags=bilinear,crop={W}:{H},"
              f"eq=brightness=-0.30:saturation=0.55[gb]")
    fc.append(f"[gb][g1]overlay=0:{WIN_Y}:format=yuv420[game0]")
    ins += ["-stream_loop", "-1", "-i", str(M.BANNER_CROP)]
    bh = round(252 * BAN_W / 984 / 2) * 2
    fc.append(f"[{k + 1}:v]fps={FPS},format=yuva420p,trim=end_frame={GAME_NF},setpts=PTS-STARTPTS,scale={BAN_W}:{bh}[bn]")
    fc.append(f"[game0][bn]overlay={(W - BAN_W) // 2}:{BAN_Y}:format=yuv420[game1]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "money.png")]
    fc.append(f"[{k + 2}:v]format=yuva420p,loop=loop={GAME_NF}:size=1:start=0,setpts=N/{FPS}/TB[mn]")
    fc.append(f"[game1][mn]overlay=0:{MONEY_Y}:format=yuv420,setsar=1,format=yuv420p[game]")
    fc.append("[face][game]concat=n=2:v=1:a=0,setpts=N/30/TB[body]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "cap.png")]
    fc.append(f"[{k + 3}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB[cp]")
    fc.append("[body][cp]overlay=0:0:format=yuv420,format=yuv420p[v]")
    ins += ["-i", str(keep / "a.wav")]
    fc.append(f"[{k + 4}:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample={SR}[a]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", "[a]", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{NF / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(NF):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    if bad := G.bad_frames(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def qa() -> None:
    for i in range(len(CAPS)):
        box = cap_png(dict(cap=i, cap_px=72), WORK / "qa_cap.png")
        if bad := check_box(W, H, box):
            raise SystemExit(f"подпись {i + 1}: вне безопасной зоны {box} {bad}")
        if box[3] > WIN_Y - 10:
            raise SystemExit(f"подпись {i + 1}: заходит на окно геймплея ({box[3]} > {WIN_Y})")
    if (b := check_box(W, H, ((W - BAN_W) // 2, BAN_Y, (W + BAN_W) // 2, MONEY_Y + 56))):
        raise SystemExit(f"баннер/деньги вне зоны {b}")


def pick_face(fs: list[dict], i: int, who: str | None = None) -> dict:
    pool = [f for f in fs if who is None or f["who"] == who] or fs
    return pool[i % len(pool)]


def test() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    qa()
    fs = faces() or prep()
    if not fs:
        raise SystemExit("нет клипов Veo в downloads/2341/veo")
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rng = random.Random(2341)
    whos = sorted({f["who"] for f in fs})
    picks = [(cap, whos[j % len(whos)], j) for j, cap in enumerate([0, 2, 3, 6, 8, 1])]

    def one(t):
        cap, who, j = t
        dest = out / f"2341_t{j + 1}_{who}_c{cap + 1}.mp4"
        for _ in range(4):
            v = variant(rng, cap, pick_face(fs, j // len(whos), who))
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("пересборка", dest.name, str(e)[-160:], flush=True)
        raise RuntimeError(dest.name)
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, picks))
    for dest, v in res:
        print(dest.name, Path(v["face"]).stem, v["f0"], [(Path(f).stem, round(t0, 1), L) for f, t0, L, _ in v["pieces"]],
              flush=True)
    return 0


def out_path(plat: str, i: int) -> Path:
    # юзер 15.12: «не дели на 200 штук» — одна папка на площадку
    return ROOT / "output" / f"{ID}_onestate_STATEDQVH_{plat}_{COUNTS[plat]}" / f"onestate_ai_{plat.lower()}_{i + 1:04d}_{ID}.mp4"


def batch(jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    fs = faces()
    rows = [(p, i) for p, n in COUNTS.items() for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_ai.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = out_path(plat, i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 2341)) & 0xFFFFFFFF)
        cap = (i * 3 + (5 if plat == "YT" else 0)) % len(CAPS)
        face = fs[(i * 7 + (3 if plat == "YT" else 0)) % len(fs)]
        for _ in range(5):
            try:
                render(variant(rng, cap, face), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog(f"POST-{ID} OneState ИИ-креатор: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.prep:
        prep()
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
