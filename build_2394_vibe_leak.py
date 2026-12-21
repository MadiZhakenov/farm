#!/usr/bin/env python3
"""POST-2394 Vibe City · «слив промокода» VAMOOO (17.12): 500 / 500 / 500, без привязки к соцсети, португальский.

Реф — бразильский «слив» Vibe City (Telegram Desktop/t1–t3): лицо «тсс» + POV-подпись → 50/50: сверху езда, на шве
КАПС, снизу настоящая запись ввода VAMOOO → Loading → «Promo Code Activated» (низ берём из рефа 1:1, y 968–1920).
Юзер 17.12: «бандита видосы бери с матрешки — используй наши, не используй бандиты с референса» → лица «тсс»
без маски из 2211 (flow/z2, клиент: «в маске банят»). Верх — наша езда Vibe City (downloads/2352/gpx).
Раскладки (как 2393): A 50/50 6,6 с; B лицо 2,8 с → 50/50 (8,4 с); C 50/50 → лицо «тсс» 2 с (7,6 с).
Тексты — мои, бразильский разговорный (в духе рефа и 10 текстов ТЗ 2211). Музыка — Pixabay без Content ID.

  python build_2394_vibe_leak.py --test
  python build_2394_vibe_leak.py --batch --jobs 8 [--reverse]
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
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2211_matreshka as B  # noqa: E402
import build_2393_matreshka as M  # noqa: E402

R = B.R
W, H, FPS = 1080, 1920, 30
HT = 968                                   # шов как в рефе (низ рефа с y 968 — без его подписи)
HB = H - HT
WK = ROOT / "output" / "_work" / "2394"
REF = Path(r"C:\Users\user\Downloads\Telegram Desktop\t1.mp4")
GPX = ROOT / "downloads" / "2352" / "gpx"                  # прокси Vibe City 2340×1080, 30 к/с, без звука
PARTS = [500, 500, 500]
TOTAL = sum(PARTS)
CODE = "VAMOOO"
B0, B1 = 3.60, 9.1667                      # низ рефа: форма → ввод VAMOOO → Loading → Promo Code Activated
NBOT = round((B1 - B0) * FPS)              # 167 кадров
POP_AT = 3.0                               # «Promo Code Activated» — через 3,0 с от начала низа
FL, FE = 2.8, 2.0
DURS = {"A": 6.6, "B": FL + 5.6, "C": 5.6 + FE}
LAYS = "ABC"
# окна езды (по листам 3 с): машина едет по городу, без меню/магазинов
WIN = [("new_car_customisation_ride", 123.0, 247.0), ("police_car_chase", 33.0, 177.0),
       ("1st_car_roadrage", 9.0, 174.0), ("car_1", 33.0, 118.0), ("car_1", 190.0, 300.0)]
MUSIC = sorted(R.FUNNY.glob("*.mp3"))

TEXTS = [   # (КАПС, маленькая строка), «|» — перенос по смыслу
    ("ALGUÉM VAZOU|UM CÓDIGO NO VIBE CITY", "bora testar antes que apaguem"),
    ("COMO ASSIM VAZARAM|UM CÓDIGO DO VIBE CITY?", "já abri o jogo,|tomara que não seja zoeira"),
    ("UM MANO ME MANDOU|UM CÓDIGO DO VIBE CITY|ÀS 3 DA MANHÃ", "e eu fui testar|igual um bobo 💀"),
    ("VAZARAM UM CÓDIGO|NO GRUPO DO VIBE CITY", "testei aqui e funcionou,|e com vocês???"),
    ("GALERA, QUE CÓDIGO|É ESSE DO VIBE CITY?", "um fala “funciona”,|o outro fala “é fake”"),
    ("ME MANDARAM UM CÓDIGO|DO VIBE CITY|“SÓ DIGITA E PRONTO”", "ele falou isso|antes de me trollar 😭"),
    ("VAZARAM O CÓDIGO|DO VIBE CITY|E APAGARAM A MENSAGEM", "mas eu copiei antes kkkkk"),
    ("EU FALEI “NÃO CAI NESSA”|DO CÓDIGO VAZADO|DO VIBE CITY", "e fui o primeiro a digitar"),
    ("POV: VOCÊ ACHOU|UM CÓDIGO SECRETO|DO VIBE CITY 🤫", "mano, olha tudo|que vem nesse código!!!"),
    ("O MANO FALOU “ENTRA|NO VIBE CITY RAPIDINHO”", "agora tá me ditando|o código letra por letra 😭"),
]


def ceil_even(v: float) -> int:
    return -int(-v // 2) * 2


def even(v: float) -> int:
    return int(v) // 2 * 2


# ---------------- заготовки ----------------
def bottom_path() -> Path:
    return WK / "bottom.mp4"


def prep() -> None:
    WK.mkdir(parents=True, exist_ok=True)
    B.prep()                                              # лица 2211 (output/_work/2211/face)
    d = bottom_path()
    if not d.exists():
        tmp = d.with_suffix(".tmp.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{B0 - 0.5:.3f}", "-i", str(REF), "-vf",
                        f"trim=start=0.5,setpts=PTS-STARTPTS,crop={W}:{HB}:0:{HT},fps={FPS},trim=end_frame={NBOT},"
                        f"setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=3,setsar=1,format=yuv420p",
                        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "10", "-r", str(FPS), str(tmp)], check=True)
        tmp.replace(d)
    for t in MUSIC:
        R.music_ss(t)


# ---------------- текст ----------------
def seam(img: Image.Image, text: str) -> float:
    px, lines, th = B._block(text, 54, 780, 190, R.F_BLACK)
    top = HT - th / 2 - 4
    B._draw(img, text, top, 54, 780, 190, "outline")
    return top


def layer_a(ti: int, style: str) -> Image.Image:
    big, small = TEXTS[ti]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    top = seam(img, small)
    if style == "plate":
        px, lines, _ = B._block(big, 58, 730, 300, R.F_BLACK)
        th = round(px * 1.22) * (len(lines) - 1) + sum(R.font(px).getmetrics()) + 20
        M._plate(img, big, top - 26 - th, 58, 770, 300)
    else:
        _, _, th = B._block(big, 58, 770, 300, R.F_BLACK)
        B._draw(img, big, top - 14 - th, 58, 770, 300, "outline")
    return img


def layer_face(ti: int, style: str) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    big = TEXTS[ti][0]
    _, _, th = B._block(big, 62, 760, 260, R.F_BLACK)
    if style == "plate":
        M._plate(img, big, max(230, 420 - th / 2), 62, 780, 260)
    else:
        B._draw(img, big, max(224, 420 - th / 2), 62, 760, 260, "shadow")
    return img


def layer_split(ti: int) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    seam(img, TEXTS[ti][1])
    return img


def layer(kind: str, ti: int, style: str) -> tuple[Path, int, int]:
    mk = {"a": lambda: layer_a(ti, style), "f": lambda: layer_face(ti, style), "s": lambda: layer_split(ti)}[kind]
    return R.cached_layer(f"2394|{kind}|{style}|{TEXTS[ti]}", mk, f"2394 {kind} {ti}")


# ---------------- план ----------------
def part_of(i: int) -> tuple[int, int, int]:
    a = 0
    for k, n in enumerate(PARTS):
        if i < a + n:
            return k + 1, i - a, n
        a += n
    raise IndexError(i)


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"2394-{i}" + (f"-r{salt}" if salt else ""))
    lay = LAYS[i % 3]
    dur = DURS[lay]
    style = "plate" if (i // 3) % 2 else "outline"
    ti = (i // 3 + i % 3 * 3) % len(TEXTS)
    name, a, b = WIN[(i * 7 + salt * 3 + i // 11) % len(WIN)]
    S = round(rng.uniform(a, b - dur - 0.4) * FPS) / FPS
    sw, sh = 2340, 1080
    z = rng.uniform(1.27, R.ZMAX)
    ch = ceil_even(sh / z)
    cw = even(ch * W / HT)
    z = round(sh / ch, 4)
    assert z <= R.ZMAX + 1e-6, z
    cx = sw * 0.5 + rng.uniform(-0.05, 0.05) * sw
    x0 = even(min(max(cx - cw / 2, 0), sw - cw))
    track = MUSIC[rng.randrange(len(MUSIC))]
    return dict(i=i, lay=lay, dur=dur, style=style, ti=ti, src=name, S=round(S, 4), crop=[x0, even(sh - ch), cw, ch],
                z=z, face=1 + (i // 3 + rng.randrange(3)) % len(B.FACES), fmir=rng.random() < 0.5, track=str(track),
                m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-3, 3)), 2), wi=rng.randrange(2))


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    n = round(v["dur"] * FPS) * R.SR // FPS
    dur = n / R.SR
    t = np.arange(n, dtype=np.float32) / R.SR
    mu = R.load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((-16.0 - R.lufs(mu)) / 20)
    env = np.minimum(np.clip(t / 0.12, 0, 1), np.clip((dur - t) / 0.6, 0, 1))
    mu *= env[:, None]
    lay = v["lay"]
    s0 = FL if lay == "B" else 0.0                         # начало низа
    hits = [(R.POP[v["wi"]], s0 + POP_AT, 0.5, -16.0)]
    if lay == "B":
        hits.append((R.WHOOSH[v["wi"]], FL - 0.25, 0.9, -21.0))
    elif lay == "C":
        hits.append((R.WHOOSH[v["wi"]], 5.6 - 0.25, 0.9, -21.0))
    sfx = np.zeros_like(mu)
    for path, t_, ln, db in hits:
        s_ = R.load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - R.loud_db(s_)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s_), n - i0)
        if k > 0:
            sfx[i0:i0 + k] += s_[:k]
    mix = mu + sfx
    fo = int(0.4 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
def render(v: dict, dest: Path, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    audio(v, keep / "a.wav")
    nf = round(v["dur"] * FPS)
    vin = R.G.gpu_input(GPX / f"{v['src']}.mp4", crop=tuple(v["crop"]), resize=(W, HT))
    lay = v["lay"]
    top = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={nf},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
           f"pad={W}:{H}:0:0:black[base];")
    fm = ",hflip" if v["fmir"] else ""
    bot = str(bottom_path())
    fd = str(B.fade_png())                                # верх кадра темнее: строки чата сервера Vibe City
    if lay == "A":
        lp, lx, ly = layer("a", v["ti"], v["style"])
        ins = ["-i", bot, "-i", str(lp), "-i", fd]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s0];"
              f"[s0][3:v]overlay=0:0[s0f];[s0f][2:v]overlay={lx}:{ly},format=yuv420p[v]")
        ai = 4
    elif lay == "B":
        lf, fx, fy = layer("f", v["ti"], v["style"])
        ls, sx, sy = layer("s", v["ti"], v["style"])
        ins = ["-i", bot, "-i", str(B.face_path(v["face"])), "-i", str(lf), "-i", str(ls), "-i", fd]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS+{FL}/TB,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s00];"
              f"[s00][5:v]overlay=0:0[s0];"
              f"[2:v]trim=end_frame={round(FL * FPS)},setpts=PTS-STARTPTS{fm},setsar=1[f];"
              f"[s0][f]overlay=0:0:eof_action=pass[s1];[s1][3:v]overlay={fx}:{fy}:enable='lt(t,{FL})'[s2];"
              f"[s2][4:v]overlay={sx}:{sy}:enable='gte(t,{FL})',format=yuv420p[v]")
        ai = 6
    else:
        lp, lx, ly = layer("a", v["ti"], v["style"])
        fs = 5.6
        ins = ["-i", bot, "-i", str(lp), "-i", str(B.face_path(v["face"])), "-i", fd]
        fc = (top + f"[1:v]setpts=PTS-STARTPTS,setsar=1[bot];[base][bot]overlay=0:{HT}:eof_action=pass[s00];"
              f"[s00][4:v]overlay=0:0[s0];[s0][2:v]overlay={lx}:{ly}[s1];"
              f"[3:v]trim=end_frame={round(FE * FPS)},setpts=PTS-STARTPTS+{fs}/TB{fm},setsar=1[f];"
              f"[s1][f]overlay=0:0:eof_action=pass,format=yuv420p[v]")
        ai = 5
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{v['dur'] + 0.4:.3f}", *vin, *ins,
           "-i", str(keep / "a.wav"), "-filter_complex", fc, "-map", "[v]", "-map", f"{ai}:a", "-frames:v", str(nf),
           "-r", str(FPS), *R.G.NVENC, *R.LOUD, "-t", f"{v['dur']:.3f}", *R.G.CLEAN, str(tmp)]
    R.run_ff(cmd)
    tmp.replace(dest)


def frame_check(v: dict, dest: Path) -> dict:
    """Верх (езда) без надписей: каждый кадр = кадр исходника по плану (лучше соседних ±3)."""
    lay, nf = v["lay"], round(v["dur"] * FPS)
    b0, b1 = (140, 560) if lay != "B" else (140, 780)
    if lay != "B":                                       # полоса сверки — выше текста (длинный текст заходит в неё)
        _, _, ly = layer("a", v["ti"], v["style"])
        b1 = max(b0 + 160, min(b1, int(ly) - 8)) // 2 * 2
    f0 = round(FL * FPS) + 1 if lay == "B" else 0
    f1 = round(5.6 * FPS) - 1 if lay == "C" else nf
    x, y, w, h = v["crop"]
    ref = R._gray(["-ss", f"{v['S']:.4f}", "-t", f"{v['dur'] + 0.4:.3f}", *R.CHK_DEC, "-i", str(GPX / f"{v['src']}.mp4"),
                   "-vf", f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={nf},crop={w}:{h}:{x}:{y},scale={W}:{HT}:flags=area,"
                   f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    out = R._gray([*R.CHK_DEC, "-i", str(dest), "-vf", f"crop={W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], (b0, b1))
    res = dict(frames=len(out), shifts=[], junk=[], own_rep=[])
    if len(out) != nf or len(ref) < nf:
        res["error"] = f"кадров {len(out)} / эталон {len(ref)} / план {nf}"
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    for f in range(f0, f1):
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < nf}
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
        R.log(f"брак {dest.name} (попытка {att + 1}): bad_frames {res.get('bad_frames')} " + json.dumps({k: res[k] for k in res if k not in ('src_dup', 'bad_frames')})[:300])
    dest.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: сверка не прошла")


def out_path(i: int) -> Path:
    k, j, n = part_of(i)
    return ROOT / "output" / f"2394_vibecity_{CODE}_{n}_p{k}" / f"2394_vibecity_{k}_{j + 1:03d}_1.mp4"


def test() -> int:
    d = WK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.mp4"):
        f.unlink()
    picks = [0, 1, 2, 3, 4, 5, 6, 10]
    t0 = time.time()

    def one(i):
        v = plan(i)
        dest = d / f"2394_test_{i + 1:02d}_{v['lay']}_{v['style']}_t{v['ti']}_{v['src']}.mp4"
        render(v, dest, WK / "keep" / dest.stem)
        return dest, v, check(v, dest)

    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(one, picks))
    for dest, v, res in out:
        R.log(f"{dest.name}: зум {v['z']}; ок={res['ok']} сдвигов {len(res['shifts'])} мусор {len(res['junk'])} "
              f"свои повторы {len(res['own_rep'])}; bad_frames {res['bad_frames'][:10]} {res.get('error', '')}")
    R.log(f"2394: тестов {len(out)} за {time.time() - t0:.0f} с")
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    cl = Claims(WK / "claims")
    prog = Progress("build_2394_vibe_leak.py")
    prep()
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
        prog(f"2394 Vibe City слив VAMOOO: сборка + сверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), TOTAL)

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
        prep()
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
