#!/usr/bin/env python3
"""
1688 (20.11) — June's Journey «найди виноград» (наш JJ3 grapes, реф https://www.youtube.com/watch?v=H3evljN8cmU):
«уникалим, 1000 тт 1000 ют по 250 в папке, добавляем на последней секунде надпись June's Journey btw».

Формат JJ3 (build_junes_v3 grapes, макет B): неподвижный кадр гостиной уровня 03 (1:21) полосой 16:9 1080×608 во всю
ширину, полоса по высоте ±130, окно плывёт чуть-чуть за 7 с; подпись TikTok-шрифтом с ровной обводкой ПОД гроздью
(виноград никогда не закрыт, всегда целиком в верхней части окна); 7.0 с. Новое: «June’s Journey btw» с 6.0 с под полосой.

Уникальность на 2000 (кадр один на ролик — каждая пара роликов должна отличаться целиком):
- окно: зум 1.0–1.6 (было 1.0–1.25) + любое допустимое место вокруг грозди; дрейф зума 1–3 %, сдвиг ±15/±8 px;
- свой цвет (яркость/тепло/насыщенность) и мягкое поле света ±4–6 % по сетке отпечатка 16×17 на каждом ролике;
- приём: точные отпечатки всех 210 кадров до кодирования (полоса y 520–1400, как у JJ3) против банка (250 JJ3 grapes
  + принятые этой партии) — ≤ 1 близкого кадра; после кодирования — одна распаковка: покадровая сверка, пустые/повторы,
  отпечатки → повторная проверка по банку под общим замком (две машины: заявки + acc/*.npy).
Звук: TikTok — уютная музыка JJ3; YouTube — треки без Content ID (Pixabay, проверены для JJ5).

  python build_1688_grapes.py --test 4
  python build_1688_grapes.py --tt 1000 --yt 1000 --jobs 8      → output/1688_junes_journey_{TT|YT}_250_p1..p4
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1687_jj as J7  # noqa: E402  (банк, отпечатки, сверка, свет/цвет — проверено на 1687)
import build_skinive2 as S2  # noqa: E402  (outline_text — TikTok-шрифт с обводкой, эмодзи Apple)
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

ID = 1688
W, H, FPS = 1080, 1920, 30
TOTAL, NF = 7.0, 210
BW, BH = 1080, 608
SW_, SH_ = 2340, 1080
GRAPE = (945, 190, 1035, 295)                          # гроздь в кадре 2340×1080
R0, R1 = 512, 1568                                     # в ffmpeg идёт эта полоса (картинка + подпись + btw), чётные
STRIP = (520, 1400)                                    # отпечатки/проверка — как JJ3
BTW_T = 6.0
THR, THR_PRE = 40, 44
ACC_MAX = 1
ZMAX = float(os.environ.get("JJ_ZMAX", "2.0"))          # 20.11: на 1290 ёмкость окна 1.0–1.6 кончилась → 2.0
FIELD_K = float(os.environ.get("JJ_FIELD_K", "1.4"))
CAPS = [["Only 1% of people can find", "the hidden grapes", "in 7 seconds 🍇👀"],
        ["99% of people can't find", "the grapes in this picture 🍇"],
        ["Only 1 in 100 people", "can spot the grapes", "without help 🔎"]]
BTW = "June’s Journey btw"
CAP_PX = [43, 42, 41]
WORK = ROOT / "output" / "_work" / "1688_grapes"
ACC = WORK / "acc"
OLD_BANK = WORK / "old_jj3.npz"
JOBS_DIR = NODE.local_dir(WORK / "jobs")
STILL = ROOT / "output" / "_work" / "junes_v3_grapes" / "still.png"
OLD_DIRS = [ROOT / "output" / "junes_journey_3_TT_100", ROOT / "output" / "junes_journey_3_YT_150"]
MUS_TT = [ROOT / "downloads" / "junes_journey" / "music" / n for n in
          ("autumn_leaves_timothy_cole.mp3", "venus_and_flower.mp3", "stardew_mori_original.mp3")]
MUS_YT = sorted((ROOT / "downloads" / "junes_journey_5" / "music").glob("*.mp3"))   # без Content ID (JJ5)
GDEV = J7.GDEV
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("JJ_GPU_SEM", "1" if GDEV == "xpu" else "3")))
BANK_LOCK = threading.Lock()


def out_dir(tag: str, n: int) -> Path:
    return ROOT / "output" / f"{ID}_junes_journey_{tag.upper()}_250_p{(n - 1) // 250 + 1}"


def vname(tag: str, n: int) -> str:
    return f"junes_journey_{tag}_{n:04d}_{ID}.mp4"


_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


# ---------------- тексты ----------------
def _layer(im: Image.Image):
    """Полноформатный RGBA → (y0, y1, x0, x1, rgb 3×h×w, a 1×h×w) на видеокарте, чётные края."""
    x0, y0, x1, y1 = im.getbbox()
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    x1, y1 = (x1 + 1) // 2 * 2, (y1 + 1) // 2 * 2
    a = np.asarray(im.crop((x0, y0, x1, y1)), np.float32) / 255
    rgb = torch.tensor(a[..., :3], device=GDEV).permute(2, 0, 1).contiguous()
    al = torch.tensor(a[..., 3], device=GDEV)[None]
    return y0, y1, x0, x1, rgb, al


class Texts:
    def __init__(self):
        from core import renderer as R
        self.cap = {}
        for k, lines in enumerate(CAPS):
            for px in CAP_PX:
                adv = R.line_advance_for(px)
                im = S2.outline_text(lines, px, round(H // 2 - adv * len(lines) / 2))
                self.cap[(k, px)] = (_layer(im), adv * len(lines))
        self.btw = {}
        for px in (40, 38, 36):
            im = S2.outline_text([BTW], px, 1400)
            self.btw[px] = _layer(im)


# ---------------- геометрия ----------------
def band_y(dy: int) -> int:
    return (H // 2 + dy - BH // 2) // 2 * 2


def rand_geo(rng: random.Random, ctx, cap_k: int, px: int) -> dict | None:
    """Окно (z0→z1, x/y), полоса dy, место подписи под гроздью. None — не вышло."""
    (_, _, _, _, _, cal), hcap = ctx.T.cap[(cap_k, px)]
    for _ in range(60):
        z0 = rng.uniform(1.0, ZMAX)
        z1 = min(ZMAX, max(1.0, z0 * (1 + rng.choice((-1, 1)) * rng.uniform(0.01, 0.03))))
        zm = max(z0, z1)
        ww, wh = 1920 / zm, 1080 / zm
        xlo, xhi = max(0.0, GRAPE[2] + 70 - ww), min(SW_ - ww, GRAPE[0] - 70)
        ylo, yhi = max(0.0, GRAPE[3] + 14 - wh * 0.42), min(SH_ - wh, GRAPE[1] - wh * 0.05)
        if xlo > xhi or ylo > yhi:
            continue
        cx = rng.uniform(xlo, xhi) + ww / 2
        cy = rng.uniform(ylo, yhi) + wh / 2
        g = dict(z0=round(z0, 4), z1=round(z1, 4), cx0=round(cx, 1), cy0=round(cy, 1),
                 cx1=round(cx + rng.uniform(-15, 15), 1), cy1=round(cy + rng.uniform(-8, 8), 1),
                 dy=rng.randint(-65, 65) * 2)
        by = band_y(g["dy"])
        # низ грозди в полосе (худший из начала/конца) → верх подписи ниже на 24 px
        gb = 0.0
        ok = True
        for z, cxx, cyy in ((g["z0"], g["cx0"], g["cy0"]), (g["z1"], g["cx1"], g["cy1"])):
            w_, h_ = 1920 / z, 1080 / z
            x0, y0 = cxx - w_ / 2, cyy - h_ / 2
            if x0 < 0 or y0 < 0 or x0 + w_ > SW_ or y0 + h_ > SH_:
                ok = False
                break
            if not (x0 <= GRAPE[0] - 30 and GRAPE[2] + 30 <= x0 + w_ and y0 <= GRAPE[1] and GRAPE[3] <= y0 + h_ * 0.45):
                ok = False
                break
            gb = max(gb, by + (GRAPE[3] - y0) / h_ * BH)
        if not ok:
            continue
        top = int(gb + 24 + rng.randint(0, 40))
        if top + hcap > by + BH - 12:
            continue
        g["cap_top"] = top // 2 * 2
        return g
    return None


def win_at(g: dict, u: float) -> tuple[float, float, float, float]:
    e = u * u * (3 - 2 * u)
    z = g["z0"] + (g["z1"] - g["z0"]) * e
    cx = g["cx0"] + (g["cx1"] - g["cx0"]) * e
    cy = g["cy0"] + (g["cy1"] - g["cy0"]) * e
    w_, h_ = 1920 / z, 1080 / z
    return cx - w_ / 2, cy - h_ / 2, w_, h_


# ---------------- склейка ----------------
class Still:
    def __init__(self):
        im = Image.open(STILL).convert("RGB")
        assert im.size == (SW_, SH_), im.size
        self.img = torch.from_numpy(np.asarray(im).copy()).to(GDEV).permute(2, 0, 1)[None].float() / 255


def band(ctx, pl: dict, f: int) -> torch.Tensor:
    x, y, w, h = win_at(pl["geo"], f / (NF - 1))
    bx = torch.tensor([[0, x, y, x + w, y + h]], dtype=torch.float32, device=GDEV)
    b = roi_align(ctx.S.img, bx, (BH, BW), spatial_scale=1.0, sampling_ratio=3, aligned=True)[0]
    return (J7.grade(b, pl["grade"]) * pl["_lf"]).clamp(0, 1)


def _over(can: torch.Tensor, lay, dy: int = 0, mult: float = 1.0) -> None:
    y0, y1, x0, x1, rgb, al = lay
    y0, y1 = y0 + dy - R0, y1 + dy - R0
    a = al * mult
    can[:, y0:y1, x0:x1] = can[:, y0:y1, x0:x1] * (1 - a) + rgb * a


def compose(ctx, pl: dict, f: int) -> torch.Tensor:
    can = torch.zeros((3, R1 - R0, W), device=GDEV)
    by = band_y(pl["geo"]["dy"])
    can[:, by - R0:by - R0 + BH] = band(ctx, pl, f)
    lay, _h = ctx.T.cap[(pl["cap"], pl["px"])]
    _over(can, lay, dy=pl["geo"]["cap_top"] - lay[0])
    t = f / FPS
    bt = min(1.0, max(0.0, (t - BTW_T) / 0.2))
    if bt > 0:
        bl = ctx.T.btw[pl["btw_px"]]
        _over(can, bl, dy=by + BH + pl["btw_gap"] - bl[0], mult=bt)
    return can


def luma(can: torch.Tensor) -> torch.Tensor:
    return (0.2126 * can[0] + 0.7152 * can[1] + 0.0722 * can[2]) * 255


def strip_cells(can: torch.Tensor) -> torch.Tensor:
    Y = luma(can)[STRIP[0] - R0:STRIP[1] - R0]
    return TF.adaptive_avg_pool2d(Y[None, None], (16, 17))[0, 0]


def plan_video(ctx, rng: random.Random, key: str) -> dict:
    banks = ctx.banks(exclude=key)
    for _ in range(int(os.environ.get("JJ_TRIES", "40"))):
        cap = rng.randrange(len(CAPS))
        px = rng.choice(CAP_PX)
        g = rand_geo(rng, ctx, cap, px)
        if g is None:
            continue
        fp = J7.field_params(rng)
        fp["amp"] = round(fp["amp"] * FIELD_K, 4)                # 20.11: поле сильнее — один кадр на 2000 роликов
        pl = dict(cap=cap, px=px, geo=g, grade=J7.grade_params(rng), field=fp,
                  btw_px=rng.choice((40, 38, 36)), btw_gap=rng.randint(40, 70) // 2 * 2,
                  music=(m := rng.randrange(3)), mus_ss=round(rng.uniform(3, (150, 45, 20)[m]), 2))
        pl["_lf"] = J7.light_field(pl["field"], (BH, BW))
        q = J7.bits_t(torch.stack([strip_cells(compose(ctx, pl, 0)), strip_cells(compose(ctx, pl, NF - 1))]))
        d = J7.min_dist(q, banks)
        if float(d.min()) > THR_PRE:
            pl["pred"] = round(float(d.min()), 1)
            return pl
    raise LookupError("нет окна дальше порога")


def yuv_bytes(can: torch.Tensor) -> bytes:
    return J7.yuv_bytes(can)


def exact(ctx, pl: dict):
    cells, thumbs, yuv = [], [], []
    for f in range(NF):
        can = compose(ctx, pl, f)
        cells.append(strip_cells(can))
        thumbs.append(TF.avg_pool2d(luma(can)[None, None], 8)[0, 0])
        yuv.append(yuv_bytes(can))
    full = torch.zeros((NF, H // 8, W // 8), device=GDEV)
    full[:, R0 // 8:R1 // 8] = torch.stack(thumbs)
    return torch.stack(cells), full.cpu().numpy(), yuv


def render(pl: dict, yuv: list, dest: Path, tag: str) -> None:
    mus = (MUS_YT if tag == "yt" else MUS_TT)[pl["music"] % 3]
    if tag == "yt":                                       # треки без Content ID длинные — своё место
        pl["mus_ss"] = round(3 + (pl["mus_ss"] * 7.3) % 60, 2)
    a_f = (f"atrim=0:{TOTAL},asetpts=PTS-STARTPTS,loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,"
           f"afade=t=in:d=0.3,afade=t=out:st={TOTAL - 0.4}:d=0.4")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{R1 - R0}",
           "-r", str(FPS), "-i", "-", "-ss", f"{pl['mus_ss']:.2f}", "-i", str(mus), "-filter_complex",
           f"[0:v]pad={W}:{H}:0:{R0}:black,setsar=1,format=yuv420p[v];[1:a]{a_f}[a]", "-map", "[v]", "-map", "[a]",
           "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", f"{TOTAL}", *G.CLEAN,
           str(dest)]
    errf = dest.with_suffix(".err.txt")
    with gpu_slot(), open(errf, "w", encoding="utf-8", errors="replace") as fe:
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=fe)
        try:
            for b in yuv:
                pr.stdin.write(b)
            pr.stdin.close()
            code = pr.wait(timeout=180)
        except Exception:
            pr.kill()
            raise
    if code != 0:
        raise RuntimeError(f"{dest.name}: ffmpeg {errf.read_text(encoding='utf-8', errors='replace')[-500:]}")
    errf.unlink(missing_ok=True)


def decode_checks(path: Path, keep: Path) -> tuple:
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    crop = f"crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *(["-hwaccel", "cuda"] if HW.nvidia() else []), "-i", str(path),
                    "-filter_complex", f"[0:v]split=3[a][b][c];[a]scale={W // 8}:{H // 8}:flags=area,format=gray[g];"
                    f"[b]{crop},scale=54:96,format=rgb24[r];[c]{crop},scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // 8, W // 8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


# ---------------- банк ----------------
def make_old_bank() -> None:
    """Каждый кадр 250 сданных JJ3 grapes — той же полосой 520–1400 (17×16, площадь)."""
    if OLD_BANK.exists():
        return
    d = {}
    cache = ROOT / "output" / "_work" / "junes_v3_grapes" / "hash_full6.npz"   # отпечатки сданных JJ3 (6 к/с, та же полоса)
    if cache.exists():
        for k, (a, _mt) in np.load(cache, allow_pickle=True)["d"].item().items():
            d[k] = np.asarray(a)[:, 0].astype(bool)
        WORK.mkdir(parents=True, exist_ok=True)
        np.savez(OLD_BANK, d=np.array(d, dtype=object))
        return
    for dd in OLD_DIRS:
        for f in sorted(dd.glob("*.mp4")):
            raw = subprocess.run(["ffmpeg", "-v", "error", *(["-hwaccel", "cuda"] if HW.nvidia() else []), "-i", str(f),
                                  "-vf", f"crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=17:16:flags=area,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True).stdout
            a = np.frombuffer(raw, np.uint8).reshape(-1, 16, 17)
            d[f.name] = J7.hash01(a)
    WORK.mkdir(parents=True, exist_ok=True)
    np.savez(OLD_BANK, d=np.array(d, dtype=object))


class Ctx(J7.Ctx):
    def __init__(self, bank, test: bool):
        self.bank, self.test = bank, test
        self.loaded: set = set()
        self.pending: dict = {}
        self.use: dict = {}
        self.done = 0
        self.stat = dict(plan_rej=0, pre_rej=0, real_rej=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0
        self.S = Still()
        self.T = Texts()

    def sync(self, force: bool = True) -> None:
        if not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        arrs, names = [], []
        for f in ACC.glob("*.npy"):
            if f.name not in self.loaded:
                try:
                    arrs.append(np.unpackbits(np.load(f), axis=1)[:, :256])
                    names.append(f.name)
                except (OSError, ValueError):
                    pass
        if arrs:
            self.bank.add(np.concatenate(arrs))
            self.loaded.update(names)


def build_one(ctx: Ctx, tag: str, n: int, dest: Path) -> str:
    key = f"{tag}_{n:04d}"
    keep = JOBS_DIR / key
    for att in range(12):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        rng = random.Random((({"tt": 1, "yt": 2, "test": 3}[tag] * 100000 + n) * 100 + att) * 7919
                            + int(time.time() * 1000) % 100000)
        try:
            with GPU_SEM, torch.no_grad():
                pl = plan_video(ctx, rng, key)
                cells, exp, yuv = exact(ctx, pl)
                q = J7.bits_t(cells)
                nn, _ = J7.near_count(q, ctx.banks(exclude=key), THR)
                if nn > ACC_MAX:
                    with ctx.lock:
                        ctx.stat["pre_rej"] += 1
                    continue
                with BANK_LOCK:
                    ctx.pending[key] = q[:NF].clone()
        except LookupError:
            with ctx.lock:
                ctx.stat["plan_rej"] += 1
            continue
        try:
            tmp = keep / "out.mp4"
            render(pl, yuv, tmp, tag)
            del yuv
            G_, R_, H_ = decode_checks(tmp, keep)
            bad = G.bad_frames_arr(R_)
            fr = J7.frame_check(G_, exp)
            if bad or fr:
                with ctx.lock:
                    ctx.stat["bad" if bad else "fr"] += 1
                print(f"  {key} попытка {att}: bad {bad[:4]} кадры {fr[:4]}", flush=True)
                continue
            h01 = J7.hash01(H_)
            q = J7.bits_t(torch.from_numpy(H_.astype(np.float32)).to(GDEV))
            part = Path(str(dest) + f".part_{NODE.HOST}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp), str(part))
            with BANK_LOCK, NODE.shared_lock(ACC / ".bank.lock"):
                ctx.pending.pop(key, None)
                ctx.sync()
                nn, _ = J7.near_count(q, [ctx.bank.t], THR)
                if nn > ACC_MAX:
                    with ctx.lock:
                        ctx.stat["real_rej"] += 1
                    part.unlink(missing_ok=True)
                    continue
                ctx.bank.add(h01)
                ACC.mkdir(parents=True, exist_ok=True)
                os.replace(part, dest)
                NODE.save_atomic(ACC / f"{dest.name}.npy", lambda t: J7._save_npy(t, np.packbits(h01, axis=1)))
                ctx.loaded.add(f"{dest.name}.npy")
        finally:
            with BANK_LOCK:
                ctx.pending.pop(key, None)
        pl.pop("_lf", None)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{dest.stem}.json").write_text(json.dumps(dict(pl, host=NODE.HOST, att=att), ensure_ascii=False),
                                                         encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        return f"{dest.name} (попытка {att}, {NODE.HOST})"
    raise RuntimeError(f"{key}: попытки кончились")


def qa_sheet(files: list[Path], out: Path) -> None:
    from core.safe_zones import draw_overlay
    rows = []
    for f in files:
        ims = []
        for t in (0.5, 3.5, 6.6):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            ims.append(draw_overlay(Image.frombytes("RGB", (W, H), raw)).resize((270, 480), Image.BOX))
        row = Image.new("RGB", (270 * 3, 480))
        for k, im in enumerate(ims):
            row.paste(im, (270 * k, 0))
        rows.append(row)
    sheet = Image.new("RGB", (270 * 3 * 2 + 10, 480 * ((len(rows) + 1) // 2)), (40, 40, 40))
    for k, r in enumerate(rows):
        sheet.paste(r, ((k % 2) * (270 * 3 + 10), (k // 2) * 480))
    sheet.save(out, quality=85)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    t0 = time.time()
    prog("подготовка: банк JJ3 grapes", 0, None)
    make_old_bank()
    old = np.load(OLD_BANK, allow_pickle=True)["d"].item()
    bank = J7.Bank(sum(len(v) for v in old.values()) + (max(a.tt + a.yt, a.test) + 200) * NF)
    bank.add(np.concatenate(list(old.values())))
    print(f"машина {NODE.HOST}: сданных JJ3 grapes {len(old)}, кадров {len(bank.t)} ({time.time() - t0:.0f} с)", flush=True)
    global ACC
    if a.test:
        ACC = WORK / "acc_test"
        shutil.rmtree(ACC, ignore_errors=True)
    ctx = Ctx(bank, bool(a.test))
    for (k, px), (lay, hc) in ctx.T.cap.items():
        if bad := check_box(W, H, (lay[2], lay[0], lay[3], lay[1])):
            print("подпись вне рамки?", k, px, bad)
    if a.test:
        tdir = WORK / "test"
        shutil.rmtree(tdir, ignore_errors=True)
        jobs = [("test", k, tdir / f"junes_journey_test_{k:02d}_{ID}.mp4") for k in range(1, a.test + 1)]
    else:
        jobs = []
        for k in range(1, max(a.tt, a.yt) + 1):
            for tag, cnt in (("tt", a.tt), ("yt", a.yt)):
                if k <= cnt:
                    jobs.append((tag, k, out_dir(tag, k) / vname(tag, k)))
        ctx.sync()
    total = len(jobs)
    if a.test:
        shutil.rmtree(WORK / "claims" / "test", ignore_errors=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else "batch"))
    t_build = time.time()
    errors: list = []

    def claimed(tag, n, dest):
        key = f"{tag}_{n:04d}"
        if not claims.take(key):
            return None
        try:
            if not a.test and dest.exists() and (ACC / f"{dest.name}.npy").exists():
                claims.done(key)
                return None
            msg = build_one(ctx, tag, n, dest)
            claims.done(key)
            return msg
        except BaseException:
            claims.drop(key)
            raise

    left, tries = list(jobs), {}
    while left:
        with ThreadPoolExecutor(a.jobs) as ex:
            futs, it = {}, iter(left)
            for j in it:
                futs[ex.submit(claimed, *j)] = j
                if len(futs) >= 2 * a.jobs + 4:
                    break
            while futs:
                f = next(as_completed(futs))
                j = futs.pop(f)
                try:
                    msg = f.result()
                    if msg:
                        el = time.time() - t_build
                        print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин "
                              f"{ctx.stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[j] = tries.get(j, 0) + 1
                    if tries[j] >= 2:
                        errors.append((j[:2], repr(e)))
                    print(f"  ОШИБКА {j[:2]}: {e}\n{traceback.format_exc()[-600:]}", flush=True)
                prog(f"сборка + проверка {ctx.stat}", ctx.done, total)
                for j2 in it:
                    futs[ex.submit(claimed, *j2)] = j2
                    break
        left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:04d}") and tries.get(j, 0) < 2]
        if left and all(claims.busy_elsewhere(f"{t}_{k:04d}") for t, k, _ in left):
            prog(f"жду соседа: {len(left)}", ctx.done, total)
            time.sleep(15)
    prog("готово", ctx.done, total)
    print(f"ГОТОВО: {ctx.done} из {total}, ошибок {len(errors)}, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    if a.test:
        qa_sheet(sorted((WORK / "test").glob("*.mp4")), WORK / "test_qa_sheet.jpg")
        print("QA-лист:", WORK / "test_qa_sheet.jpg", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
