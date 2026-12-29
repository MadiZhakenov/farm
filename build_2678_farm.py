#!/usr/bin/env python3
"""POST-2678 «Ферма» — 30 IG + 30 TT + 10 отдельно по профилю @m0wgli.ofm (рефы downloads/2129_ref, 32 ролика с просмотрами).
ТЗ: «Копируем самые залетные текста с этого профиля; 30 видео с нашими исходниками в инст, 30 в тт, +10 мне отдельной ссылкой».
  * исходники — офисная ферма, пересъёмка юзера 29.12 (IMG_4130.MOV, один дубль 122 с при дневном свете, 60 к/с HLG →
    рабочая копия downloads/2678_shoot/IMG_4130_30.mp4: 1080×1920, 30 к/с = каждый второй настоящий кадр, tonemap).
    История: старая съёмка 2129 — «камеру ужасно держу, тряска, криво»; монтаж из чистых кусков — «не успеваешь увидеть»
    → один непрерывный проход на ролик, без склеек. Замер shake.py: новая съёмка — резкость 852 (старая 259–431,
    реф 1000–1700), быстрых кадров 5 % (старая до 38 %);
  * текст — самые залетевшие строки профиля дословно и разбивкой как в рефе («I swear mom it’s just to post Reels» 3,2 млн,
    «…for GTA 6» 2,1 млн, Pokémon GO, Roblox, Clash of Clans, school, Geometry Dash), белый TikTok Sans с тонкой тёмной
    обводкой и тенью, по центру на 36–46 % высоты — как в рефе;
  * звук — звук рефа с этим текстом (у всех «I swear mom» один и тот же трек), с начала, −14 LUFS;
  * разнообразие бесплатное: окно прохода (70 разных начал, шаг ≈ 1,05 с), зеркало, зум ≤ 1,12, яркость, высота и
    кегль текста.
  python build_2678_farm.py --test     (4 теста в output/_work/2678/test)
  python build_2678_farm.py --batch    (все 70)
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
from core import gpu_ffmpeg as G  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

ID = "2678"
W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / ID
SRC = ROOT / "output" / "2129_farm_sources" / "целиком"   # старая съёмка (черновик 29.12), в плане больше не участвует
SHOOT = ROOT / "downloads" / "2678_shoot"                 # пересъёмка 29.12
NEW = "IMG_4130_30"
REF = ROOT / "downloads" / "2129_ref"
FONT = ROOT / "fonts" / "TikTokSans-Bold.ttf"          # в рефе жирнее SemiBold

# текст (строки как в рефе) → рефы с этим текстом (звук берём оттуда), сколько роликов из 70
TEXTS = [
    (["\"I swear mom it’s just", "to post Reels\""], ["7702459203541011730", "7707370782141304082"], 18),
    (["\"I swear mom it’s for", "GTA 6\""], ["7707117448859782407", "7709151154457939207"], 18),
    (["\"I swear mom it’s for", "Pokémon GO\""], ["7688181081291361554"], 8),
    (["\"I swear mom it’s for", "Roblox\""], ["7704156431859076360", "7705984298683239688"], 8),
    (["\"I swear mom it’s for", "Clash of Clans\""], ["7707721668612984082"], 6),
    (["\"I swear mom it’s for", "school\""], ["7681361276106263816"], 6),
    (["\"I swear mom it’s for", "Geometry Dash\""], ["7706928499386338578"], 6),
]
GROUPS = [("IG", 30), ("TT", 30), ("X", 10)]


def src_of(clip: str) -> Path:
    return SHOOT / f"{clip}.mp4" if clip == NEW else SRC / f"{clip}.mp4"


def text_png(lines: list[str], px: int, path: Path) -> tuple[int, int]:
    """Белый текст по центру строк, тонкая тёмная обводка + мягкая тень (как в рефе). → (ширина, высота) картинки."""
    f = ImageFont.truetype(str(FONT), px)
    lh = int(px * 1.24)
    tw = max(int(f.getlength(s)) for s in lines)
    pad = 24
    w, h = tw + 2 * pad, lh * len(lines) + 2 * pad
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    tx = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dt = ImageDraw.Draw(tx)
    for i, s in enumerate(lines):
        x = (w - f.getlength(s)) / 2
        y = pad + i * lh
        ds.text((x, y + 3), s, font=f, fill=(0, 0, 0, 150), stroke_width=3, stroke_fill=(0, 0, 0, 150))
        dt.text((x, y), s, font=f, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(40, 40, 40, 170))
    out = Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)), tx)
    out.save(path)
    return w, h


# Один проход на ролик (юзер 29.12: монтаж из кусков — «херня, не успеваешь увидеть; в начале было лучше — одно видео»).
# Спокойные непрерывные куски пересъёмки: (клип, начало, конец, мин. и макс. длина окна, с). Окно целиком внутри куска —
# значит, без смаза, рывков и постороннего. Вырезано (листы кадров + shake.py):
#   27,2–31,6 шкаф у стены (не ферма) + расфокус;  67,3–68,0 расфокус, когда в кадр входит рука;
#   73,0–73,35 рывок камеры;  103,4–104,4 перефокусировка + быстрый доворот;
#   56,4–57,8 и 115,4–122 — быстрые повороты (> 8,5 px/кадр при ширине 270): в полном размере виден смаз ~10 px
#   (юзер 29.12 на тестах: «гуд, главное чтоб плохие кадры не попали»).
PASSES = [(NEW, 0.0, 27.2, 5.0, 6.7),      # стойка телефонов → монитор со стеной телефонов → стойка крупно → общий план
          (NEW, 31.6, 56.4, 5.0, 6.7),     # наезд на монитор во весь кадр → облёт монитора → монитор → стойка крупно
          (NEW, 57.8, 67.3, 5.0, 6.7),     # монитор → наезд вплотную → отъезд, рука тянется к мышке
          (NEW, 68.0, 73.0, 5.0, 5.0),     # рука на мышке листает стену телефонов
          (NEW, 73.35, 103.4, 5.0, 6.7),   # рука на мышке → наезд на монитор → стол со стойкой → синий айфон в руке → монитор
          (NEW, 104.4, 115.4, 5.0, 6.7)]   # айфон в руке на фоне стойки → монитор
TILT = [(38.0, 47.3), (66.0, 77.8)]         # камера заметно завалена набок (облёт монитора; рука на мышке) — для отчёта
NOMINAL = 5.9                               # средняя длина окна при раскладке начал
ZMAX = 1.12                                 # зум усиливает тряску — держим малым
ORDER = ["IG", "TT", "IG", "TT", "IG", "TT", "X"]   # соседние окна — в разные папки: 30 + 30 + 10
SHAKE = json.loads((WORK / "shake.json").read_text(encoding="utf-8"))


def bad_mask(clip: str) -> list[bool]:
    """Плохие кадры исходника по замеру shake.py: быстрый поворот (медиана скорости за 5 кадров > 8,5 px — смаз) или провал
    резкости против соседей (< 0,70 два кадра подряд — расфокус/рывок). 68–78 с: камера стоит, «скорость» там — прокрутка
    экрана монитора мышкой, поэтому по скорости не судим (по резкости — судим)."""
    sp, sh = SHAKE[clip]["sp"], SHAKE[clip]["sharp"]
    n = len(sp)
    med = lambda v: sorted(v)[len(v) // 2]
    fast = [med(sp[max(0, i - 2):i + 3]) > 8.5 and not 68.0 <= i / FPS < 78.0 for i in range(n)]
    soft = [sh[i] / med(sh[max(0, i - 20):i + 21]) < 0.70 for i in range(n)]
    return [fast[i] or (soft[i] and (soft[i - 1] or soft[min(i + 1, n - 1)])) for i in range(n)]


def windows(rng: random.Random) -> list[dict]:
    """70 окон с разными началами, ровно по всем кускам (шаг ≈ 1,05 с); внутри одной папки соседи сдвинуты на ≈ 2,1–3,2 с.
    Ни одного плохого кадра (bad_mask) внутри окна — иначе план не строится."""
    room = [max(0.0, b - a - min(NOMINAL, b - a)) for _, a, b, _, _ in PASSES]      # сколько секунд есть для начала окна
    short = [k for k, r in enumerate(room) if r == 0]                                # кусок ровно на одно окно
    left = 70 - len(short)
    cnt = [0 if r == 0 else max(1, round(left * r / sum(room))) for r in room]
    while sum(cnt) != left:                                                          # округление → ровно 70
        k = max(range(len(cnt)), key=lambda q: room[q] / max(cnt[q], 1) * (1 if sum(cnt) < left else -1) if cnt[q] else -1e9)
        cnt[k] += 1 if sum(cnt) < left else -1
    out = []
    for k, (clip, a, b, d0, d1) in enumerate(PASSES):
        for m in range(cnt[k] or 1):
            st = a + room[k] * (m + 0.5) / cnt[k] if cnt[k] else a
            f0 = int(round(st * FPS))
            nf = int(rng.uniform(d0, min(d1, b - f0 / FPS)) * FPS)
            assert a - 1e-6 <= f0 / FPS and f0 / FPS + nf / FPS <= b + 1e-6, (clip, a, b, f0, nf)
            out.append(dict(clip=clip, f0=f0, nf=nf))
    out.sort(key=lambda w: w["f0"])
    assert len(out) == 70 and len({w["f0"] for w in out}) == 70
    bad = {c: bad_mask(c) for c in {w["clip"] for w in out}}
    hit = [(w["f0"], sum(bad[w["clip"]][w["f0"]:w["f0"] + w["nf"]])) for w in out if any(bad[w["clip"]][w["f0"]:w["f0"] + w["nf"]])]
    assert not hit, f"в окна попали плохие кадры: {hit}"
    for j, w in enumerate(out):
        w["j"], w["grp"], w["mirror"] = j, ORDER[j % 7], j % 2 == 1                  # соседние окна — зеркально друг другу
        w["tilt"] = any(t0 < (w["f0"] + w["nf"]) / FPS and w["f0"] / FPS < t1 for t0, t1 in TILT)
    return out


def plan() -> list[dict]:
    rng = random.Random(267829)
    wins = windows(rng)
    by = {g: [w for w in wins if w["grp"] == g] for g, _ in GROUPS}
    for g, n in GROUPS:
        assert len(by[g]) == n, (g, len(by[g]))
        rng.shuffle(by[g])                                    # соседние номера файлов — из разных мест съёмки
    seq = [w for g, _ in GROUPS for w in by[g]]
    # тексты вперемешку ровно: в каждой папке доли как в TEXTS (18/18/8/8/6/6/6 из 70)
    tx = [k for _, k in sorted(((m + 0.5) / n + k * 1e-4, k) for k, (_, _, n) in enumerate(TEXTS) for m in range(n))]
    rows = []
    for i, w in enumerate(seq):
        k = tx[i]
        lines, refs, _ = TEXTS[k]
        ref = refs[i % len(refs)]
        z = round(rng.uniform(1.0, ZMAX), 3)
        assert z <= ZMAX
        cw, ch = int(W / z) // 2 * 2, int(H / z) // 2 * 2
        x0, y0 = rng.randint(0, W - cw) // 2 * 2, rng.randint(0, H - ch) // 2 * 2
        rows.append(dict(n=i, grp=w["grp"], k=k, lines=lines, ref=ref, nf=w["nf"], z=z, j=w["j"], tilt=w["tilt"],
                         parts=[dict(clip=w["clip"], f0=w["f0"], off=round(w["f0"] / FPS, 3), nf=w["nf"], kind="one")],
                         crop=(x0, y0, cw, ch), mirror=w["mirror"], px=rng.choice([44, 46, 48]),
                         yc=round(rng.uniform(0.36, 0.46), 3), br=round(rng.uniform(-0.02, 0.04), 3),
                         sat=round(rng.uniform(0.95, 1.1), 2)))
    return rows


def render(v: dict, dest: Path) -> None:
    png = WORK / "png" / f"t{v['k']}_{v['px']}.png"
    png.parent.mkdir(parents=True, exist_ok=True)
    tw, th = text_png(v["lines"], v["px"], png)
    tx, ty = (W - tw) // 2, int(H * v["yc"] - th / 2)
    assert 140 <= tx and tx + tw <= 940 + 24 and 200 <= ty and ty + th <= 1540, ("safe zone", tx, ty, tw, th)
    nf = v["nf"]
    dur = nf / FPS
    ins, fc = [], []
    for j, p in enumerate(v["parts"]):
        ins += G.gpu_input(src_of(p["clip"]), crop=v["crop"], resize=(W, H), ss=max(0.0, (p["f0"] - 0.5) / FPS))
        fc.append(f"[{j}:v]fps={FPS},trim=end_frame={p['nf']},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[p{j}]")
    m = len(v["parts"])
    fc.append("".join(f"[p{j}]" for j in range(m)) + f"concat=n={m}:v=1:a=0{',hflip' if v['mirror'] else ''},"
              f"eq=brightness={v['br']}:saturation={v['sat']}[b]")
    ins += ["-loop", "1", "-i", str(png), "-i", str(REF / f"{v['ref']}.mp4")]
    fc += [f"[{m}:v]format=rgba,fps={FPS},trim=end_frame={nf},settb=1/{FPS},setpts=N[t]",
           f"[b][t]overlay={tx}:{ty}:shortest=1,format=yuv420p[v]",
           f"[{m + 1}:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={dur - 0.3:.3f}:d=0.3,"
           f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]"]
    tmp = WORK / "tmp" / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                        "-frames:v", str(nf), "-t", f"{dur:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
                        *G.CLEAN, str(tmp)], check=True, timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {type(e).__name__}") from e
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(",") or 0)
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp), "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt",
                          "rgb24", "-"], capture_output=True).stdout
    bad = G.bad_frames_arr(np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3))
    if got != nf or bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got}/{nf} / плохие {bad[:5]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp.replace(dest)


def out_path(v: dict) -> Path:
    if v["grp"] == "X":
        return ROOT / "output" / f"{ID}_farm_10" / f"{ID}_farm_{v['n'] - 59:03d}_1.mp4"
    base = 0 if v["grp"] == "IG" else 30
    return ROOT / "output" / f"{ID}_farm_{v['grp']}_30" / f"{ID}_farm_{v['grp'].lower()}_{v['n'] - base + 1:03d}_1.mp4"


def test_path(v: dict) -> Path:
    return WORK / "test" / f"{ID}_new{v['n'] + 1:02d}_{int(v['parts'][0]['off']):03d}s_txt{v['k']}.mp4"


def run(rows: list[dict], dest_fn) -> None:
    def one(v):
        render(v, dest_fn(v))
        return v

    t0 = time.time()
    prog = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"      # дашборд 8767: этап и прогресс
    prog.parent.mkdir(parents=True, exist_ok=True)
    done = 0
    with ThreadPoolExecutor(4) as ex:
        for v in ex.map(one, rows):
            done += 1
            prog.write_text(json.dumps({"name": "2678 Ферма", "stage": "сборка", "done": done, "total": len(rows),
                                        "t": time.time()}, ensure_ascii=False), encoding="utf-8")
            print(dest_fn(v).name, f"| окно {v['j']:2d} с {v['parts'][0]['off']:6.2f} "
                  f"{v['nf'] / FPS:.1f} с зум {v['z']} зерк {v['mirror']} | "
                  f"текст {v['k']} кегль {v['px']} y {v['yc']}", flush=True)
    prog.unlink(missing_ok=True)
    print(f"готово за {time.time() - t0:.0f} с", flush=True)


if __name__ == "__main__":
    rows = plan()
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "plan.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    if "--test" in sys.argv:
        # 4 разных места съёмки: стойка → монитор; айфон в руке; рука на мышке (завал); облёт монитора (завал)
        pick = [next(v for v in rows if v["j"] == j) for j in (2, 54, 40, 25)]
        run(pick, test_path)
    elif "--batch" in sys.argv:
        run([v for v in rows if not out_path(v).exists()], out_path)
