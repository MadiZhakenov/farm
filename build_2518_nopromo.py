#!/usr/bin/env python3
"""POST-2518 Матрёшка / POST-2519 Vibe City · «не рекламные» (21.12): по 100 роликов «без промокодов, без рекламы игры,
просто нарезки как кто-то где-то бегает, с субтитрами и музыкой».

Ролик = один непрерывный кусок игры (бежит / едет по городу), окно 1:1 или 4:5 поверх размытого того же кадра,
снизу субтитры-мысли героя (Матрёшка — RU, Vibe City — pt-BR; без названия игры и промо), музыка без Content ID.
Разнообразие бесплатное: свой момент/окно, кроп и зум ≤ 1,3 (статичный — без дрожи), раскладка, цвет субтитров,
цвет кадра, трек и место в треке, длительность 8–10 с.

Путь: cuvid crop+resize → кадры в памяти → размытый фон + слои субтитров обычным overlay → NVENC. Проверка каждого
ролика: число кадров, звук, громкость, зелёные/чёрные кадры и покадровая сверка окна с исходником.

  python build_2518_nopromo.py --game matr|vibe --test
  python build_2518_nopromo.py --game matr|vibe --batch --jobs 6 [--reverse]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
ZMAX = 1.30
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["drill_438398", "funk_503900", "funk_527077", "funk_614901", "hiphop90s_617537", "hiphop_525029",
          "house_538759", "house_614889", "house_618587", "lofi_568156", "lofi_568164", "lofi_573883",
          "phonk_633169", "trap_512482", "trap_591318", "trap_623043"]
GAMES = {
    "matr": dict(id="2518", name="matreshka", title="POST-2518 Матрёшка · не рекламные нарезки"),
    "vibe": dict(id="2519", name="vibecity", title="POST-2519 Vibe City · не рекламные нарезки"),
}
COUNT = 100

# ---------------- субтитры: мысли героя по смыслу момента (без названия игры, без промо) ----------------
TXT = {   # «|» — смена субтитра (разбивка по смыслу, вручную)
    "matr": {
        "speed": ["опаздываю|на первую смену|если не успею —|уволят|так что все|в сторону",
                  "купил тачку|час назад|права ещё|не получил|но кто проверит",
                  "мама сказала|ехать аккуратно|я и еду|аккуратно|почти",
                  "вечер пятницы|трасса пустая|грех|не прокатиться"],
        "crash": ["хотел просто|доехать до работы|до работы|я не доехал",
                  "первый день|с новой тачкой|и последний день|с новой тачкой",
                  "говорил же себе|не смотри|в телефон за рулём"],
        "drift": ["научился дрифтить|за один вечер|ну почти|научился",
                  "посмотрел одно видео|про дрифт|теперь я профи"],
        "offroad": ["навигатор сказал|так короче|навигатор|соврал",
                    "асфальт —|это для слабых|срежу|через поле"],
        "parking": ["парковаться меня|никто не учил|и это|сразу видно",
                    "место свободное|было|ну теперь|уже нет"],
        "moto": ["мопед —|лучший транспорт|пока не встретишь|бордюр",
                 "на тачку|пока не накопил|зато|ветер в лицо"],
        "crowd": ["зашёл просто|посмотреть|а тут|полгорода",
                  "думал,|будет тихий вечер|весь город|решил иначе"],
        "police": ["вышел просто|за хлебом|а тут вся|полиция города",
                   "я тут вообще|ни при чём|просто|мимо бежал"],
        "fight": ["хотел просто|спросить дорогу|ну|спросил",
                  "вечер был|спокойный|минуты две"],
        "fail": ["день начинался|нормально|а потом|я вышел из дома",
                 "план был|идеальный|реальность —|нет"],
        "chaos": ["обычный вторник|в этом городе|никто|даже не удивлён",
                  "приехал сюда|отдохнуть|отдых пошёл|не по плану"],
        "work": ["первый день|на работе|таскаю брёвна|мечтаю|о своей тачке",
                 "коплю|на первую машину|осталось совсем|чуть-чуть|лет пять"],
    },
    "vibe": {
        "car": ["comprei meu|primeiro carro hoje|ainda tô|sem carteira|mas ninguém|precisa saber",
                "carro novo,|cidade nova|agora|ninguém me segura",
                "juntei grana|o mês inteiro|valeu|cada centavo"],
        "moto": ["ainda sem carro|mas de moto|ninguém me segura",
                 "de moto|pela cidade|sem trânsito|sem estresse"],
        "test": ["dia da prova|de direção|tô tranquilo|eu acho",
                 "o instrutor|pediu calma|eu tô calmo|ele que não tá"],
        "police": ["era só|um passeio tranquilo|aí a polícia|apareceu",
                   "juro que|eu não fiz nada|dessa vez"],
        "work": ["primeiro dia|no trampo|sonhando|com o carro novo",
                 "trampo pesado|o dia inteiro|mas o carro|dos sonhos|tá chegando"],
        "crime": ["meu parceiro|disse que era fácil|não era",
                  "o plano|era perfeito|até começar"],
        "city": ["mais um dia|normal na cidade|ou quase",
                 "saí só pra|dar uma volta|voltei|três horas depois"],
    },
}
VIBE_CAT = {
    "moto": ("car_1",),                                    # в car_1 едет на скутере, не на машине
    "car": ("1st_car_roadrage", "1st_car_tuning", "car_3", "new_car_customisation_ride",
            "clothes_change_car_shopping"),
    "test": ("driving_test", "driving_test_carcrash"),
    "police": ("in_police", "police_car_chase", "ride_along_shootout"),
    "work": ("factory", "mine_1", "garden", "car_2_oil_well"),
    "crime": ("gang_1st_mission", "house_robbery_gone_wrong", "mafia_house"),
    "city": ("home", "hospital", "randome_1"),
}
VIBE_DIR = ROOT / "downloads" / "2352" / "gpx"
_SG = ROOT / "output" / "_work" / "2519" / "siglip.json"        # output/_work/2519/scan_menu.py: игра > 0, меню < 0
SIGLIP = json.loads(_SG.read_text(encoding="utf-8")) if _SG.exists() else {}

_lock = threading.Lock()


def log(*a) -> None:
    with _lock:
        print(time.strftime("%H:%M:%S"), *a, flush=True)


def ev(x: float) -> int:
    return int(round(x / 2)) * 2


def probe_wh_fps(p: Path) -> tuple[int, int, float]:
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True).stdout.strip().split(",")
    a, b = o[2].split("/")
    return int(o[0]), int(o[1]), float(a) / float(b)


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(p)], capture_output=True, text=True).stdout.strip())


# ---------------- моменты ----------------
def moments(game: str) -> list[dict]:
    """[{src, lo, hi, tags}] — отрезки, где идёт движение без меню/карты/загрузок."""
    out = []
    if game == "matr":
        import matreshka_rp as R
        for sid, sc in R.SCENES.items():
            src = R.SRCV[sc.get("src", "g1")]
            if sc.get("src") == "gon" or not src.exists():
                continue
            out.append(dict(key=sid, src=str(src), lo=sc["lo"] + 0.3, hi=sc["hi"] - 0.3, tags=list(sc["tags"])))
        return out
    import build_2352_vibe_walls as V
    for cat, names in VIBE_CAT.items():
        for nm in names:
            p = VIBE_DIR / f"{nm}.mp4"
            if not p.exists():
                continue
            st = V.live_starts(str(p), 10 * FPS)          # кусок ≥ 10 с целиком в движении
            sg = SIGLIP.get(nm, [])                          # каждая секунда — улица/дорога, не меню/карта/тюнинг
            st = [f0 for f0 in st if len(sg) > f0 // FPS + 11 and min(sg[f0 // FPS:f0 // FPS + 12]) > 0]
            if not st:
                continue
            # разреженные окна: начала не ближе 6 с друг к другу
            last = -1e9
            for f0 in st:
                t = f0 / FPS
                if t - last >= 6:
                    out.append(dict(key=f"{nm}@{int(t)}", src=str(p), lo=t, hi=t + 10.2, tags=[cat]))
                    last = t
    return out


def plan(game: str, n: int = COUNT, seed: int | None = None) -> list[dict]:
    g = GAMES[game]
    rng = random.Random(seed if seed is not None else int(g["id"]))
    by: dict[str, list[dict]] = {}
    for m in moments(game):
        by.setdefault(m["key"].split("@")[0], []).append(m)
    for lst in by.values():
        rng.shuffle(lst)
    names = list(by)
    rng.shuffle(names)
    ms = []
    for r_ in range(max(len(v) for v in by.values())):
        ms += [by[nm][r_] for nm in names if r_ < len(by[nm])]
    # равномерно по моментам: каждый момент по кругу, окна внутри момента разные
    txt_used: dict[str, int] = {}
    rows, k = [], 0
    while len(rows) < n:
        m = ms[k % len(ms)]
        k += 1
        d = rng.choice((8.0, 8.5, 9.0, 9.5, 10.0))
        if m["hi"] - m["lo"] < d:
            d = max(7.5, round((m["hi"] - m["lo"]) * 2) / 2 - 0.0)
            if m["hi"] - m["lo"] < d:
                continue
        t0 = round(rng.uniform(m["lo"], m["hi"] - d), 2)
        sw, sh, sfps = probe_wh_fps(Path(m["src"]))
        lay = "sq" if len(rows) % 2 == 0 else "43"
        # кадр прижат к низу: чат сервера и уведомления сверху срезаны (зум ≥ 1,18)
        z = round(rng.uniform(1.18, ZMAX), 3)
        ch = sh / z
        cw = ch if lay == "sq" else ch * 4 / 3
        cx = rng.uniform(0.35, 0.65) * sw
        x = min(max(0, cx - cw / 2), sw - cw)
        y = sh - ch
        tag = rng.choice(m["tags"])
        pool = TXT[game].get(tag) or TXT[game][next(iter(TXT[game]))]
        i = txt_used.get(tag, rng.randrange(len(pool)))
        txt_used[tag] = i + 1
        rows.append(dict(n=len(rows), game=game, key=m["key"], src=m["src"], t0=t0, dur=d, lay=lay,
                         crop=[ev(x), ev(y), ev(cw), ev(ch)], sw=sw, sh=sh, z=z, lines=pool[i % len(pool)],
                         style=rng.choice(("white", "yellow")), px=rng.choice((60, 64, 68)),
                         grade=rng.choice(("none", "warm", "cool", "punch")),
                         track=TRACKS[(len(rows) * 7 + rng.randrange(3)) % len(TRACKS)],
                         toff=rng.uniform(0.12, 0.45)))
    return rows


# ---------------- субтитры ----------------
_FC: dict = {}


def font(px: int) -> ImageFont.FreeTypeFont:
    if px not in _FC:
        _FC[px] = ImageFont.truetype(str(F_BLACK), px)
    return _FC[px]


def chunks(text: str) -> list[str]:
    return [c.strip() for c in text.split("|") if c.strip()]


def sub_png(text: str, px: int, style: str, dest: Path) -> tuple[int, int]:
    f = font(px)
    sw = max(4, round(px * 0.11))
    while f.getbbox(text, stroke_width=sw)[2] > 790 and px > 40:
        px -= 2
        f, sw = font(px), max(4, round(px * 0.11))
    bb = f.getbbox(text, stroke_width=sw)
    w, h = bb[2] - bb[0] + 8, bb[3] - bb[1] + 8
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fill = (255, 255, 255, 255) if style == "white" else (255, 222, 40, 255)
    ImageDraw.Draw(im).text((4 - bb[0], 4 - bb[1]), text, font=f, fill=fill, stroke_width=sw,
                            stroke_fill=(0, 0, 0, 255))
    im.save(dest)
    return w, h


def timing(cs: list[str], d: float) -> list[tuple[float, float]]:
    """Начало/конец каждого куска: пропорционально длине, первый с 0,15 с, последний до конца."""
    wts = [max(6, len(c)) + 6 for c in cs]
    span = d - 0.15 - 0.05
    t, out = 0.15, []
    for wv in wts:
        dt = span * wv / sum(wts)
        out.append((round(t, 3), round(t + dt, 3)))
        t += dt
    return out


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    tr = NOCID / f"{v['track']}.mp3"
    off = round(dur(tr) * v["toff"], 2)
    d = v["dur"]
    base = ["ffmpeg", "-v", "error", "-y", "-ss", f"{off}", "-t", f"{d + 0.3}", "-i", str(tr)]
    fade = f"afade=t=in:d=0.25,afade=t=out:st={d - 0.7:.2f}:d=0.7"
    m = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *base[3:], "-af", f"{fade},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    js = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:"
          f"linear=true")
    subprocess.run(base + ["-af", f"{fade},{ln},aresample=48000", "-t", f"{d}", "-ac", "2", str(dest)], check=True)


# ---------------- сборка ----------------
LAY = {"sq": dict(wh=(1080, 1080), y=330, suby=1478), "43": dict(wh=(1080, 810), y=470, suby=1372)}
GRADE = {"none": "", "warm": ",colorbalance=rs=0.04:bs=-0.04,eq=saturation=1.06",
         "cool": ",colorbalance=rs=-0.03:bs=0.04,eq=saturation=1.04",
         "punch": ",eq=contrast=1.06:saturation=1.12"}


def render(v: dict, dest: Path, tmp: Path) -> dict:
    tmp.mkdir(parents=True, exist_ok=True)
    L = LAY[v["lay"]]
    ww, wh = L["wh"]
    nf = round(v["dur"] * FPS)
    cs = chunks(v["lines"])
    tm = timing(cs, v["dur"])
    subs = []
    for i, c in enumerate(cs):
        p = tmp / f"s{i}.png"
        w, h = sub_png(c, v["px"], v["style"], p)
        x, y = (W - w) // 2, L["suby"] - h // 2
        bad = check_box(W, H, (x, y, x + w, y + h))
        if bad:
            raise ValueError(f"субтитр вне рамки: {c} {bad}")
        subs.append((p, x, y, *tm[i]))
    wav = tmp / "a.wav"
    audio(v, wav)
    bw, bh = 60, 106
    fc = [f"[0:v]fps={FPS},trim=end_frame={nf},setpts=PTS-STARTPTS,setsar=1,format=yuv420p{GRADE[v['grade']]},"
          f"split[w][b]",
          f"[b]scale={round(bh * ww / wh)}:{bh},crop={bw}:{bh},boxblur=6:2,scale={W}:{H},"
          f"eq=brightness=-0.10:saturation=1.08[bg]",
          f"[bg][w]overlay=0:{L['y']}[v0]"]
    cur = "v0"
    for i, (p, x, y, a, b) in enumerate(subs):
        fc.append(f"[{i + 2}:v]loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB,format=rgba[s{i}]")
        fc.append(f"[{cur}][s{i}]overlay={x}:{y}:enable='between(t,{a},{b})':eof_action=pass[v{i + 1}]")
        cur = f"v{i + 1}"
    fc.append(f"[{cur}]format=yuv420p[vo]")
    cmd = ["ffmpeg", "-v", "error", "-y", *G.gpu_input(Path(v["src"]), crop=tuple(v["crop"]), resize=(ww, wh),
                                                       ss=v["t0"]),
           "-i", str(wav), *sum((["-i", str(s[0])] for s in subs), []),
           "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", "1:a", "-frames:v", str(nf), "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return check(v, dest)


# ---------------- проверка ----------------
def frames(cmd: list[str], w: int, h: int) -> np.ndarray:
    """Яркость Y кадров (yuv420p без перевода диапазона: «gray» по-разному растягивает помеченный и непомеченный цвет)."""
    raw = subprocess.run(cmd + ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, w * h * 3 // 2)
    return fr[:, :w * h].reshape(-1, h, w).astype(np.int16)


def check(v: dict, dest: Path) -> dict:
    L = LAY[v["lay"]]
    ww, wh = L["wh"]
    nf = round(v["dur"] * FPS)
    cw, ch = 48, round(48 * wh / ww)
    x, y, w, h = v["crop"]
    out = frames(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", f"crop={ww}:{wh}:0:{L['y']},scale={cw}:{ch}"],
                 cw, ch)
    pre = 6                                                    # исходник с запасом: ищем постоянный сдвиг начала
    src = frames(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, v['t0'] - pre / FPS):.3f}", "-i", v["src"], "-vf",
                  f"fps={FPS},crop={w}:{h}:{x}:{y},format=yuv420p{GRADE[v['grade']]},scale={cw}:{ch}",
                  "-frames:v", str(nf + 2 * pre)], cw, ch)
    full = frames(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", "scale=54:96"], 54, 96)
    res = dict(frames=len(full), ok=True, why=[])
    if len(full) != nf:
        res["why"].append(f"кадров {len(full)} ≠ {nf}")
    rows = ch                                                  # субтитры под окном — окно сравниваем целиком
    n = len(out)
    if len(src) < n + pre or n < nf - 1:
        res["why"].append(f"исходник/ролик короче: {len(src)}/{len(out)}")
    else:
        # каждый кадр ролика = кадр исходника при одном и том же сдвиге начала (скачок/повтор внутри — брак)
        cand = [(np.abs(out[:, :rows] - src[o:o + n, :rows]).mean(axis=(1, 2)), o - pre)
                for o in range(0, min(2 * pre, len(src) - n) + 1)]
        d, off = min(cand, key=lambda c: c[0].mean())
        res["match_max"], res["offset"] = round(float(d.max()), 2), off
        if d.max() > 3:
            res["why"].append(f"кадры не совпадают с исходником: max {d.max():.1f} (сдвиг {off}), "
                              f"кадры {np.where(d > 3)[0][:6].tolist()}")
    mean = full.mean(axis=(1, 2))
    if (mean < 8).any():
        res["why"].append(f"чёрные кадры {np.where(mean < 8)[0][:5].tolist()}")
    a = subprocess.run(["ffmpeg", "-v", "info", "-i", str(dest), "-vn", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    try:
        lufs = float(a[a.rindex("I:"):].split()[1])
    except ValueError:
        lufs = -99.0
    res["lufs"] = lufs
    if not -17 <= lufs <= -12:
        res["why"].append(f"громкость {lufs} LUFS")
    res["ok"] = not res["why"]
    return res


# ---------------- запуск ----------------
def out_dir(game: str) -> Path:
    g = GAMES[game]
    return ROOT / "output" / f"{g['id']}_{g['name']}_{COUNT}"


def out_path(v: dict) -> Path:
    g = GAMES[v["game"]]
    return out_dir(v["game"]) / f"{g['id']}_{g['name']}_{v['n'] + 1:03d}_1.mp4"


def work(game: str) -> Path:
    return ROOT / "output" / "_work" / GAMES[game]["id"]


def test(game: str, k: int = 5) -> int:
    rows = plan(game)
    # разные метки и раскладки
    pick, seen = [], set()
    for v in rows:
        if v["key"].split("@")[0] not in seen:
            seen.add(v["key"].split("@")[0])
            pick.append(v)
        if len(pick) >= k:
            break
    td = work(game) / "test"
    td.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def one(iv):
        i, v = iv
        dest = td / f"{GAMES[game]['id']}_t{i + 1}_{v['lay']}_{v['style']}.mp4"
        r = render(v, dest, work(game) / "tmp" / f"t{i}")
        log(dest.name, v["key"], v["t0"], v["lines"], r)
        return r["ok"]

    with ThreadPoolExecutor(5) as ex:
        ok = list(ex.map(one, enumerate(pick)))
    log(f"тестов {len(pick)} за {time.time() - t0:.0f} с, ok {sum(ok)}")
    return 0 if all(ok) else 1


def batch(game: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan(game)
    cl = Claims(work(game) / "claims")
    prog = Progress(f"build_2518_nopromo.py {game}")
    t0, made, bad = time.time(), [0], []
    out_dir(game).mkdir(parents=True, exist_ok=True)
    local = Path(os.environ.get("FARM_LOCAL_WORK", str(work(game) / "tmp")))

    def one(v):
        key = f"{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        tmpd = local / f"{GAMES[game]['id']}_{key}"
        part = tmpd / dest.name
        try:
            for attempt in range(2):
                r = render(v, part, tmpd)
                if r["ok"]:
                    break
                log("перепроверка", key, r["why"])
            if not r["ok"]:
                raise RuntimeError(f"брак: {r['why']}")
            os.replace(part, dest) if part.drive == dest.drive else (dest.write_bytes(part.read_bytes()),
                                                                       part.unlink())
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            bad.append(key)
            log("ошибка", key, str(e)[-300:])
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            log(f"{made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин")
        prog(f"{GAMES[game]['title']}: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    log(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, ошибок {len(bad)}")
    return 1 if bad else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=list(GAMES), required=True)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test(a.game) if a.test else batch(a.game, a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
