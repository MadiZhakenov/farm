#!/usr/bin/env python3
"""POST-2615 OneState Корея · «MBTI별 반응» — что делает каждый тип в OneState: 500 TT + 500 YT × 12,4 с.

ТЗ (Google Doc «корейские ванстейт», 25.12): хук на первом кадре «OneState에서 네 MBTI 찾아봐 / ENTP는 역시 제일 킹받음ㅋㅋ»,
5 типов (ISTJ, ENFP, INFP, ENTJ, ENTP) — подпись дословно + момент из игры по смыслу, максимум 2 с на тип; один тип
противопоставлен остальным (ENTP: последний, красной подписью); в конце «ENTP만 반박 댓글 세 문단 쓸 듯ㅋㅋ»;
сверху «часть 1 / часть 2», как будто будет продолжение.

Кадр: геймплей 9:16 (кроп из 16:9 распаковщиком видеокарты, зум ≤ 1,2), только целые планы (склейки исходников найдены
заранее, окно не пересекает склейку), один исходник — один раз в ролике. Хук 1,6 с на виде города, типы по 1,8 с
(порядок первых четырёх меняется), ENTP 1,8 с + концовка 1,8 с — тот же момент дальше, притемнён. Музыка без Content ID.

  python build_2615_os_mbti.py --test
  python build_2615_os_mbti.py --batch --jobs 6 [--reverse]      (ПК + ноутбук: заявки)
"""
from __future__ import annotations

import argparse
import os
import hashlib
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "2615"
W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
COUNTS = {"TT": 500, "YT": 500}
FOLDER = {p: f"{ID}_onestate_{p}_{n}" for p, n in COUNTS.items()}
FB = ROOT / "fonts" / "ko" / "BlackHanSans-Regular.ttf"
FJ = ROOT / "fonts" / "ko" / "Jua-Regular.ttf"
P, Q, C = ROOT / "downloads/2615/px", ROOT / "downloads/2591_proxy", ROOT / "downloads/2517/clips"
SRC = {"1690": P / "Movie_1690_f.mp4", "compton": Q / "OS_VP_Map_Update_Compton_1920x1080.mp4",
       "police_a": P / "Polic_job_a.mp4", "police_1": P / "Police_job_1.mp4",
       "country": Q / "OS_VP_Map_Update_Countryside_1920x1080.mp4", "sm": Q / "OS_VP_Map_Update_Santa_Monica_1920x1080_48s.mp4",
       "parkour": Q / "Parkour.mp4", "901": P / "Movie_901_f.mp4", "jeep": C / "piggy_jeep.mp4"}
HUD = {"police_a", "police_1", "jeep"}                     # интерфейс игры в кадре — без зеркала
# (исходник, начало плана, конец плана, центр по x 0..1, центр по y 0..1) — окна внутри одного плана (склейки — cuts)
MOM = {   # (исходник, начало, конец, центр x, центр y, где можно текст) — окна внутри плана; в Map Update ещё и без шторок
    "hook": [("compton", 4.45, 6.4, .5, .5, "tm"), ("country", 4.9, 7.7, .5, .5, "tm"), ("country", 8.15, 10.8, .5, .5, "tm")],
    "ISTJ": [("1690", 8.95, 10.78, .5, .5, "tm"), ("compton", 23.85, 25.9, .44, .6, "tm"), ("police_a", 32.6, 37.6, .55, .55, "t")],
    "ENFP": [("country", 22.12, 25.03, .52, .6, "tm"), ("901", 4.52, 9.42, .42, .62, "tm")],
    "INFP": [("country", 19.18, 22.03, .5, .55, "tm"), ("sm", 16.65, 19.63, .46, .5, "tml")],
    "ENTJ": [("police_a", 7.72, 13.1, .55, .3, "t"), ("police_1", 3.38, 8.77, .47, .3, "t")],   # кроп с верха: голова и ник ниже текста
    "ENTP": [("parkour", 115.75, 119.62, .47, .55, "t")],      # джип стримера убран: повторы кадров в записи
}
ZONE_Y = {"t": 330, "m": 600, "l": 1120}
ENTP_T0 = {"parkour": (115.8, 115.95)}   # начало: прыжок/падение, дальше — концовка тем же планом
HOOK_F, TYPE_F, END_F = 48, 54, 54                          # 1,6 с · 1,8 с · 1,8 с
NF = HOOK_F + 5 * TYPE_F + END_F                            # 372 кадра = 12,4 с
HOOK = ["OneState에서", "네 MBTI 찾아봐", "ENTP는 역시 제일 킹받음ㅋㅋ"]
LINES = {
    "ISTJ": ["새벽에 차 한 대 없어도", "빨간불 끝까지 기다림"],
    "ENFP": ["같이 하자고 친구 불러 놓고", "5분 만에 딴 무리랑 놀러 감"],
    "INFP": ["돈 벌러 들어왔는데", "노을 보면서 혼자 뮤비 찍고 있음"],
    "ENTJ": ["아무도 팀장 안 시켰는데", "벌써 “넌 운전만 해” 이럼"],
    "ENTP": ["자기가 박아 놓고", "“근데 네가 거기 서 있었잖아”", "이럼"],
}
END = ["ENTP만 반박 댓글", "세 문단 쓸 듯ㅋㅋ"]
PART = {"en": ["Part 1", "Part 2"], "ko": ["1편", "2편"]}
LABEL_COL = [(255, 214, 0), (120, 240, 200), (255, 255, 255)]
RED = (255, 64, 64)
MUSIC = [ROOT / "downloads/yt_music_fix_1119/noCID" / n for n in
         ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop90s_617537.mp3", "house_538759.mp3",
          "house_614889.mp3", "house_618587.mp3", "trap_591318.mp3", "phonk_633169.mp3")]


# ───────────── план ─────────────
def plan(seed: int = 2615) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    rows = []

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.2)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    order = [(p, n) for n in range(max(COUNTS.values())) for p in COUNTS if n < COUNTS[p]]
    for j, (plat, n) in enumerate(order):
        for _ in range(200):
            entp = least(MOM["ENTP"], lambda m: "ENTP" + m[0])
            picks, used = {"ENTP": entp}, {entp[0]}
            ok = True
            for t in ("INFP", "ENTJ", "ISTJ", "ENFP", "hook"):
                c = [m for m in MOM[t] if m[0] not in used]
                if not c:
                    ok = False
                    break
                picks[t] = least(c, lambda m, t=t: t + m[0])
                used.add(picks[t][0])
            if ok:
                break
        first4 = ["ISTJ", "ENFP", "INFP", "ENTJ"]
        rng.shuffle(first4)
        segs = []
        for t in ["hook"] + first4 + ["ENTP"]:
            s, a, b, fx, fy, zs = picks[t]
            nf = HOOK_F if t == "hook" else TYPE_F
            if t == "ENTP":
                t0 = round(rng.uniform(*ENTP_T0[s]), 2)
                nf = TYPE_F + END_F
            else:
                t0 = round(a + rng.uniform(0, max(0.0, b - a - nf / FPS - 0.03)), 2)
            z = round(rng.uniform(1.16, 1.22) if s in ("police_a", "police_1") and t == "ENTJ" else rng.uniform(1.0, 1.2), 3)
            pref = "tml"[(j // 2 + len(segs)) % 3]
            segs.append(dict(type=t, src=s, t0=t0, nf=nf, z=z, fx=round(fx + rng.uniform(-.03, .03), 3), fy=fy,
                             zone=pref if pref in zs else zs[rng.randrange(len(zs))],
                             mirror=t == "hook" and rng.random() < 0.5))     # надписи в кадре (номера, вывески) не зеркалим
        rows.append(dict(plat=plat, n=n, segs=segs, part=rng.choice(PART["en"] if j % 2 else PART["ko"]),
                         col=LABEL_COL[j % 3], font=("B", "J")[(j // 3) % 2],
                         track=rng.randrange(len(MUSIC)), mss=round(rng.uniform(18, 40), 1)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_onestate_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


# ───────────── слои с текстом ─────────────
def _font(p: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(p), size)


def _block(dr, lines, font, y, cols, stroke):
    """Строки по центру x = 540 от y (кегль уменьшается, пока самая длинная ≤ 780 px); рамка (x0, y0, x1, y1)."""
    while max(dr.textbbox((0, 0), s, font=font, stroke_width=stroke)[2] for s in lines) > 780:
        font = font.font_variant(size=font.size - 2)
    box = [W, y, 0, y]
    for i, (s, col) in enumerate(zip(lines, cols)):
        bb = dr.textbbox((0, 0), s, font=font, stroke_width=stroke)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        x = (W - w) // 2 - bb[0]
        dr.text((x, y - bb[1]), s, font=font, fill=col, stroke_width=stroke, stroke_fill=(0, 0, 0))
        box = [min(box[0], x + bb[0]), box[1], max(box[2], x + bb[2]), y + h]
        y += h + int(font.size * 0.28)
    return box


def layer(v: dict, kind: str, zone: str = "m") -> Path:
    key = json.dumps([kind, v["part"], v["col"], v["font"], zone], ensure_ascii=False)
    out = LAY / (hashlib.md5(key.encode()).hexdigest()[:12] + ".png")
    if out.exists():
        return out
    LAY.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    boxes = [_block(dr, [v["part"]], _font(FB, 78), 222, [(255, 255, 255)], 7)]
    lf = FB if v["font"] == "B" else FJ
    y0 = ZONE_Y[zone]
    if kind == "hook":
        boxes.append(_block(dr, HOOK, _font(FB, 96), 640, [(255, 255, 255), (255, 255, 255), (255, 214, 0)], 8))
    elif kind == "end":
        boxes.append(_block(dr, END, _font(FB, 92), 760, [(255, 255, 255), (255, 214, 0)], 8))
    else:
        col = RED if kind == "ENTP" else v["col"]
        boxes.append(_block(dr, [kind], _font(FB, 150 if kind == "ENTP" else 136), y0, [col], 9))
        boxes.append(_block(dr, LINES[kind], _font(lf, 66), boxes[-1][3] + 30, [(255, 255, 255)] * 3, 7))
    for b in boxes:
        bad = check_box(W, H, tuple(b))
        assert not bad, (kind, b, bad)
    im.save(out)
    return out


# ───────────── сборка ─────────────
def _even(x: float) -> int:
    return int(round(x / 2)) * 2


def seg_input(s: dict) -> list:
    sw, sh = 1920, 1080
    ch = _even(sh / s["z"])
    cw = _even(ch * 9 / 16)
    x = min(max(0, _even(s["fx"] * sw - cw / 2)), sw - cw)
    y = min(max(0, _even(s["fy"] * sh - ch / 2)), sh - ch)
    a = G.gpu_input(SRC[s["src"]], crop=(x, y, cw, ch), resize=(W, H), ss=s["t0"])
    # 7 распаковщиков на ролик × 8 сборок: по умолчанию ~25 буферов на каждый → видеопамять 7,9 ГБ (25.12)
    hw = ["-hwaccel", "cuda", "-hwaccel_device", "gpu"] if SHARE else []   # все 7 распаковщиков — на одном устройстве
    return hw + a[:-2] + ["-t", f"{s['nf'] / FPS + 0.2:.2f}", "-surfaces", "6"] + a[-2:]


# ПК: одно устройство cuda на все входы ролика (своё на каждый распаковщик = ~1 ГБ видеопамяти на сборку, 8 сборок → 7,9 ГБ)
SHARE = __import__("shutil").which("nvidia-smi") is not None and os.environ.get("MBTI_NOSHARE") != "1"


def render(v: dict, dest: Path) -> None:
    ins, fc, labs = [], [], []
    segs = v["segs"]
    for s in segs:
        ins += seg_input(s)
    pngs = [layer(v, "hook")] + [layer(v, s["type"], s["zone"]) for s in segs[1:]] + [layer(v, "end")]
    for p in pngs:
        ins += ["-i", str(p)]
    mi = len(segs) + len(pngs)
    ins += ["-ss", str(v["mss"]), "-i", str(MUSIC[v["track"]])]
    for i, s in enumerate(segs):
        flip = ",hflip" if s["mirror"] else ""
        base = f"[{i}:v]fps={FPS},trim=end_frame={s['nf']},setpts=PTS-STARTPTS{flip},format=yuv420p"
        if s["type"] != "ENTP":
            fc.append(f"{base}[s{i}];[s{i}][{len(segs) + i}:v]overlay=0:0:format=auto[o{i}]")
            labs.append(f"[o{i}]")
        else:
            pe = len(segs) + len(pngs) - 1
            fc.append(f"{base},split[ea][eb];[ea]trim=end_frame={TYPE_F}[e1];"
                      f"[eb]trim=start_frame={TYPE_F},setpts=PTS-STARTPTS,eq=brightness=-0.10:saturation=0.85[e2];"
                      f"[e1][{len(segs) + i}:v]overlay=0:0:format=auto[o{i}];[e2][{pe}:v]overlay=0:0:format=auto[oe]")
            labs += [f"[o{i}]", "[oe]"]
    fc.append("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,format=yuv420p[v]")
    dur = NF / FPS
    fc.append(f"[{mi}:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,aresample=44100,loudnorm=I=-14:TP=-1.5:LRA=11,"
              f"afade=t=in:d=0.15,afade=t=out:st={dur - 0.5:.2f}:d=0.5,aresample=44100[a]")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *(["-init_hw_device", "cuda=gpu:0"] if SHARE else []), *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                        "-frames:v", str(NF), "-t", f"{dur:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
                        "-ar", "44100", *G.CLEAN, str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not tmp.exists():
        raise RuntimeError(r.stderr[-800:])
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    tmp.replace(dest)


# ───────────── тесты / партия ─────────────
def test() -> int:
    rows = plan()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    pick, seen = [], set()
    for v in rows:                                      # 6 разных: источник ENTP/ISTJ/ENFP + подпись части + вид текста
        key = (next(s["src"] for s in v["segs"] if s["type"] == "ISTJ"), next(s["src"] for s in v["segs"] if s["type"] == "INFP"),
               v["part"][-1])
        if key not in seen:
            seen.add(key)
            pick.append(v)
        if len(pick) == 6:
            break
    jobs = [(v, out / f"{ID}_t{i + 1}_{v['plat'].lower()}.mp4") for i, v in enumerate(pick)]
    def go(j):
        if j[1].exists():
            return
        for k in range(3):                              # cuvid под чужой нагрузкой иногда не открывается — повтор
            try:
                return render(*j)
            except RuntimeError as e:
                print("повтор", j[1].name, str(e)[-160:], flush=True)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(go, jobs))
    for v, d in jobs:
        print(d.name, v["part"], [f"{s['type']}:{s['src']}" for s in v["segs"]], flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_mbti.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        for k in range(3):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
                for s in v["segs"]:                         # повтор: сдвиг окна на 0,2 с (повтор кадра в исходнике)
                    if s["type"] != "ENTP":
                        s["t0"] = round(max(0.0, s["t0"] - 0.2 * (k + 1)), 2)
        if not dest.exists():
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"{ID} OneState MBTI: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
