#!/usr/bin/env python3
"""POST-2393 Matreshka RP · «слив промокода» TOPCHIK, ещё 2500 (17.12): 500 / 500 / 500 / 1000, без привязки к соцсети.

Повтор одобренного 2211 (build_2211_matreshka.py — заготовки низа, лица, тексты ТЗ дословно, звук, сверка) с новой
вариацией формулы (правило «повтор ТЗ → новая вариация»):
  A — 50/50 с первого кадра (как 2211);
  B — 2,8 с лицо «тсс» → 50/50 (как 2211);
  C — НОВОЕ: 50/50, код введён (✓ на 6,5 с) → в конце 2 с парень «тсс» на весь экран (развязка «никому»);
  стиль КАПС-строки — обводка (как 2211) или НОВОЕ: белые плашки с чёрным текстом (как подписи TikTok);
  верх — шире выбор езды (+ мопеды/самокаты Матрёшки), музыка — Pixabay без Content ID (площадка не указана).
Лица — только без маски (flow/z2: клиент 14.12 «в маске банят»). Запись ввода TOPCHIK — юзера (2211/src).

  python build_2393_matreshka.py --test
  python build_2393_matreshka.py --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2211_matreshka as B  # noqa: E402

R = B.R
W, H, FPS, HT, N, DUR, FL = B.W, B.H, B.FPS, B.HT, B.N, B.DUR, B.FL
WK = ROOT / "output" / "_work" / "2393"
PARTS = [500, 500, 500, 1000]
TOTAL = sum(PARTS)
LAYS = "ABC"
FE = 2.0                                     # C: лицо в конце, с
FS = DUR - FE                                # C: с какой секунды лицо
DRIVE = [s for s in B.DRIVE if s != "spin"]      # самопроверка 17.12: в «spin» машина стоит + «Двигатель выключен»
MUSIC = sorted(R.FUNNY.glob("*.mp3"))


# ---------------- текст ----------------
def _plate(img: Image.Image, text: str, top: float, px0: int, max_w: int, max_h: int) -> float:
    """Белые плашки по строкам, чёрный текст (стиль подписи TikTok)."""
    px, lines, th = B._block(text, px0, max_w - 40, max_h, R.F_BLACK)
    f = R.font(px, R.F_BLACK)
    asc, desc = f.getmetrics()
    adv = round(px * 1.22)
    d = ImageDraw.Draw(img)
    pad_x, pad_y = round(px * 0.32), round(px * 0.16)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    boxes = []
    for i, s in enumerate(lines):
        w = R.line_w(f, s)
        y = top + i * adv
        boxes.append((W / 2 - w / 2 - pad_x, y - pad_y, W / 2 + w / 2 + pad_x, y + asc + desc * 0.6 + pad_y))
    for b in boxes:
        ds.rounded_rectangle((b[0], b[1] + 4, b[2], b[3] + 4), radius=round(px * 0.28), fill=(0, 0, 0, 90))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
    for b in boxes:
        d.rounded_rectangle(b, radius=round(px * 0.28), fill=(255, 255, 255, 255))
    for i, s in enumerate(lines):
        R.draw_line(img, W / 2, top + i * adv + asc, s, f, (0, 0, 0, 255))
    return top + adv * (len(lines) - 1) + asc + desc


def layer_a(ti: int, style: str) -> Image.Image:
    big, small = B.TEXTS[ti]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    top = B.seam(img, small)
    if style == "plate":
        px, lines, th = B._block(big, 58, 730, 300, R.F_BLACK)
        th = round(px * 1.22) * (len(lines) - 1) + sum(R.font(px).getmetrics()) + 20
        _plate(img, big, top - 26 - th, 58, 770, 300)
    else:
        _, _, th = B._block(big, 58, 770, 300, R.F_BLACK)
        B._draw(img, big, top - 14 - th, 58, 770, 300, "outline")
    return img


def layer_face(ti: int, style: str) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    big = B.TEXTS[ti][0]
    _, _, th = B._block(big, 62, 760, 260, R.F_BLACK)
    if style == "plate":
        _plate(img, big, max(230, 420 - th / 2), 62, 780, 260)
    else:
        B._draw(img, big, max(224, 420 - th / 2), 62, 760, 260, "shadow")
    return img


def layer(kind: str, ti: int, style: str) -> tuple[Path, int, int]:
    mk = {"a": lambda: layer_a(ti, style), "f": lambda: layer_face(ti, style), "s": lambda: B.layer_split(ti)}[kind]
    return R.cached_layer(f"2393|{kind}|{style}|{B.TEXTS[ti]}", mk, f"2393 {kind} {ti}")


# ---------------- план ----------------
def part_of(i: int) -> tuple[int, int, int]:
    """№ ролика → (№ папки 1…4, номер внутри папки, размер папки)."""
    a = 0
    for k, n in enumerate(PARTS):
        if i < a + n:
            return k + 1, i - a, n
        a += n
    raise IndexError(i)


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"2393-{i}" + (f"-r{salt}" if salt else ""))
    lay = LAYS[i % 3]
    style = "plate" if (i // 3) % 2 else "outline"
    ti = (i // 3 + i % 3 * 3) % len(B.TEXTS)
    pool = [s for s in DRIVE if s in R.SCENES and B.starts(s)]
    sid = pool[(i * 5 + salt * 3 + i // 13) % len(pool)]
    sc = R.SCENES[sid]
    src = sc.get("src", "g1")
    sw, sh, _ = R.src_info(src)
    S = rng.choice(B.starts(sid))
    z = rng.uniform(1.27, R.ZMAX)
    ch = B.ceil_even(sh / z)
    cw = B.even(ch * W / HT)
    z = round(sh / ch, 4)
    assert z <= R.ZMAX + 1e-6, z
    cx = sw * sc.get("cx", 0.5) + rng.uniform(-0.06, 0.06) * sw
    x0 = B.even(min(max(cx - cw / 2, 0), sw - cw))
    track = MUSIC[rng.randrange(len(MUSIC))]
    return dict(i=i, lay=lay, style=style, ti=ti, sid=sid, src=src, S=round(S, 4), crop=[x0, B.even(sh - ch), cw, ch],
                z=z, zi=rng.randrange(2), face=1 + (i // 3 + rng.randrange(3)) % len(B.FACES), fmir=rng.random() < 0.5,
                track=str(track), m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-3, 3)), 2), wi=rng.randrange(2))


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    n = N * R.SR // FPS
    dur = n / R.SR
    sc = R.SCENES[v["sid"]]
    t = np.arange(n, dtype=np.float32) / R.SR
    game = R.load_audio(R.stem_path(v["sid"]), v["S"] - (sc["lo"] - 1.0), dur)
    lg = R.lufs(game)
    if lg > -60:
        game *= 10 ** ((-17.0 - lg) / 20)
    lay = v["lay"]
    if lay == "B":                                       # на лице игра почти не слышна
        game *= (0.12 + 0.88 * np.clip((t - FL) / 0.12, 0, 1))[:, None]
    elif lay == "C":
        game *= (0.12 + 0.88 * np.clip((FS - t) / 0.12, 0, 1))[:, None]
    mu = R.load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    env = np.minimum(np.clip(t / 0.12, 0, 1), np.clip((dur - t) / 0.6, 0, 1))
    mu *= env[:, None]
    sfx = np.zeros_like(game)
    ok_at = B.OK_AT["B" if lay == "B" else "A"]
    hits = [(R.POP[v["wi"]], ok_at, 0.5, -18.0)]
    if lay == "B":
        hits.append((R.WHOOSH[v["wi"]], FL - 0.25, 0.9, -22.0))
    elif lay == "C":
        hits.append((R.WHOOSH[v["wi"]], FS - 0.25, 0.9, -22.0))
    for path, t_, ln, db in hits:
        s_ = R.load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - R.loud_db(s_)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s_), n - i0)
        sfx[i0:i0 + k] += s_[:k]
    mix = game + mu + sfx
    fo = int(0.4 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
def render(v: dict, dest: Path, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    audio(v, keep / "a.wav")
    vin = R.G.gpu_input(R.SRCV[v["src"]], crop=tuple(v["crop"]), resize=(W, HT))
    lay = v["lay"]
    bot = B.bottom_path("B" if lay == "B" else "A", v["zi"])
    top = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
           f"pad={W}:{H}:0:0:black[base];")
    fd = str(B.fade_png())
    fm = ",hflip" if v["fmir"] else ""
    if lay == "A":
        lp, lx, ly = layer("a", v["ti"], v["style"])
        ins = ["-i", str(bot), "-i", fd, "-i", str(lp)]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][2:v]overlay=0:0[s1];[s1][3:v]overlay={lx}:{ly},format=yuv420p[v]")
        ai = 4
    elif lay == "B":
        lf, fx, fy = layer("f", v["ti"], v["style"])
        ls, sx, sy = layer("s", v["ti"], v["style"])
        ins = ["-i", str(bot), "-i", str(B.face_path(v["face"])), "-i", fd, "-i", str(lf), "-i", str(ls)]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS+{FL}/TB,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][3:v]overlay=0:0[s0f];"
              f"[2:v]trim=end_frame={round(FL * FPS)},setpts=PTS-STARTPTS{fm},setsar=1[f];"
              f"[s0f][f]overlay=0:0:eof_action=pass[s1];[s1][4:v]overlay={fx}:{fy}:enable='lt(t,{FL})'[s2];"
              f"[s2][5:v]overlay={sx}:{sy}:enable='gte(t,{FL})',format=yuv420p[v]")
        ai = 6
    else:                                                # C: 50/50 до FS, потом парень «тсс» на весь экран
        lp, lx, ly = layer("a", v["ti"], v["style"])
        nf = round(FE * FPS)
        ins = ["-i", str(bot), "-i", fd, "-i", str(lp), "-i", str(B.face_path(v["face"]))]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][2:v]overlay=0:0[s1];[s1][3:v]overlay={lx}:{ly}[s2];"
              f"[4:v]trim=end_frame={nf},setpts=PTS-STARTPTS+{FS}/TB{fm},setsar=1[f];"
              f"[s2][f]overlay=0:0:eof_action=pass,format=yuv420p[v]")
        ai = 5
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{DUR + 0.4:.3f}", *vin, *ins,
           "-i", str(keep / "a.wav"), "-filter_complex", fc, "-map", "[v]", "-map", f"{ai}:a", "-frames:v", str(N),
           "-r", str(FPS), *R.G.NVENC, *R.LOUD, "-t", f"{DUR:.3f}", *R.G.CLEAN, str(tmp)]
    R.run_ff(cmd)
    tmp.replace(dest)


def frame_check(v: dict, dest: Path) -> dict:
    """Верх (езда) без надписей: каждый кадр = кадр исходника по плану (лучше соседних ±3); B — после лица, C — до лица."""
    lay = v["lay"]
    b0, b1 = (140, 520) if lay != "B" else (140, 770)
    if lay != "B":                                       # полоса сверки — выше текста (длинный текст заходит в неё)
        _, _, ly = layer("a", v["ti"], v["style"])
        b1 = max(b0 + 160, min(b1, int(ly) - 8)) // 2 * 2
    f0 = round(FL * FPS) + 1 if lay == "B" else 0
    f1 = round(FS * FPS) - 1 if lay == "C" else N
    x, y, w, h = v["crop"]
    ref = R._gray(["-ss", f"{v['S']:.4f}", "-t", f"{DUR + 0.4:.3f}", *R.CHK_DEC, "-i", str(R.SRCV[v["src"]]), "-vf",
                   f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},crop={w}:{h}:{x}:{y},scale={W}:{HT}:flags=area,"
                   f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    out = R._gray([*R.CHK_DEC, "-i", str(dest), "-vf", f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    res = dict(frames=len(out), shifts=[], junk=[], own_rep=[])
    if len(out) != N or len(ref) < N:
        res["error"] = f"кадров {len(out)} / эталон {len(ref)} / план {N}"
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    for f in range(f0, f1):
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            res["junk"].append(f)
        elif best != 0 and d[0] - d[best] > 0.8:
            res["shifts"].append((f, best))
    dr = np.abs(np.diff(ref, axis=0)).mean(axis=(1, 2))
    do = np.abs(np.diff(out, axis=0)).mean(axis=(1, 2))
    res["own_rep"] = [i + 1 for i, x_ in enumerate(do) if f0 < i + 1 < f1 and x_ < 0.35 and dr[i] > max(1.0, 4 * x_)]
    nb = [min(dr[i - 1] if i else 9e9, dr[i + 1] if i + 1 < len(dr) else 9e9) for i in range(len(dr))]
    res["src_dup"] = [i + 1 for i, x_ in enumerate(dr) if x_ < max(0.3, 0.08 * nb[i])]   # повтор в самой записи игры
    return res


def check(v: dict, dest: Path) -> dict:
    res = frame_check(v, dest)
    res["bad_frames"] = R.G.bad_frames(dest)
    sd = set(res.get("src_dup", []))
    res["bad_frames"] = [k for k in res["bad_frames"] if not ({k - 1, k, k + 1} & sd)]   # повторы самой записи игры (±1 кадр сдвига) — не брак сборки
    res["ok"] = (not res.get("error") and not res["shifts"] and not res["junk"] and not res["own_rep"]
                 and not res["bad_frames"])
    return res


def build_one(v: dict, dest: Path, keep_root: Path) -> dict:
    keep = keep_root / dest.stem
    for att in range(2):
        render(v, dest, keep)
        res = check(v, dest)
        if res["ok"]:
            return res
        R.log(f"брак {dest.name} (попытка {att + 1}): bad_frames {res.get('bad_frames')} "
              f"{json.dumps({k: res[k] for k in res if k not in ('bad_frames', 'src_dup')})[:300]}")
    dest.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: сверка не прошла")


def out_path(i: int) -> Path:
    k, j, n = part_of(i)
    return ROOT / "output" / f"2393_matreshka_TOPCHIK_{n}_p{k}" / f"2393_matreshka_{k}_{j + 1:04d}_1.mp4"


def test() -> int:
    d = WK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.mp4"):
        f.unlink()
    picks = [0, 1, 2, 3, 4, 5, 8, 10]
    t0 = time.time()

    def one(i):
        v = plan(i)
        dest = d / f"2393_test_{i + 1:02d}_{v['lay']}_{v['style']}_t{v['ti']}_{v['sid']}.mp4"
        render(v, dest, WK / "keep" / dest.stem)
        return dest, v, check(v, dest)

    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(one, picks))
    for dest, v, res in out:
        R.log(f"{dest.name}: зум {v['z']}; сверка ок={res['ok']} сдвигов {len(res['shifts'])} мусор {len(res['junk'])} "
              f"свои повторы {len(res['own_rep'])}; bad_frames {len(res['bad_frames'])} {res.get('error', '')}")
    R.log(f"2393: тестов {len(out)} за {time.time() - t0:.0f} с")
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    cl = Claims(WK / "claims")
    prog = Progress("build_2393_matreshka.py")
    B.prep()
    keep_root = local_dir(WK / "jobs")
    made, t0 = [0], time.time()

    def one(i):
        key = f"{i:04d}"
        dest = out_path(i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for salt in range(16):
            try:
                build_one(plan(i, salt), dest, keep_root)
                break
            except Exception as e:  # noqa: BLE001
                R.log("ошибка", key, f"вариант {salt}:", str(e)[-300:])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 25 == 0:
            R.log(f"  {made[0]} готово, {rate:.1f}/мин")
        prog(f"2393 Matreshka слив TOPCHIK: сборка + сверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), TOTAL)

    rows = list(range(TOTAL))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    R.log(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WK.mkdir(parents=True, exist_ok=True)
    if a.test:
        B.prep()
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
