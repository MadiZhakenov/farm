#!/usr/bin/env python3
"""POST-2335 Matreshka RP · мемы про ГТА (14.12): «пов … люсия в гта … а в матрешке ЭТО», DVIJ. TikTok 500.

ТЗ (doc 1j1Z5lmr…): топовые мемы про ГТА для нашей игры; оформление и обрезка геймплея — как реф (Instagram DSSsrG6jo4b:
размытая копия геймплея фоном, чёткое окно игры посередине, белый текст сверху); музыка — трендовая из TikTok; фон —
ситуативки из Матрёшки РП; промокод DVIJ «красиво»; 18 текстов ТЗ дословно (переносы по смыслу), момент — по смыслу текста.
Пример чужой команды (@kristgqrtdp 7717880128671468807): 9 с, текст сверху, окно, маленькая плашка «промокод DVIJ».

Сборка — matreshka_rp.py (моменты SCENES, звук игры без голосов demucs, слои, сверка, Claims ПК + ноутбук), но своя
раскладка: фон — размытая копия окна, окно 1080×1200 сразу под текстом; маленькая плашка DVIJ (клиент 11.12: промо
дольше и меньше, 5–6 с) внизу окна; на ударе — один наезд ×1.14 и держим до конца (юзер 14.12: «зум к месту и держать»).

  python build_2335_matreshka.py --test
  python build_2335_matreshka.py --batch --tt 500 --yt 0 --jobs 6 [--reverse]
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import matreshka_rp as R

WH = 1200                       # окно 1080×1200 (≈ реф: окно ~2/3 высоты, размытые полосы сверху и снизу)
TOP = 212                       # верх текста (безопасная рамка y ≥ 200)
PROMO_CY = 1452                 # центр плашки: низ окна, но внутри рамки (y ≤ 1540)
PZ = 1.14                       # наезд на ударе (сейчас выключен: срез чата уже даёт зум 1.27–1.35)
FADE = 120                      # затемнение верха окна (остатки строк чата сервера)

DRIVE = ["traffic", "highway", "a_scoot1", "a_scoot2", "f3_nightdrift", "drift"]
FIGHT = ["f1_brawl", "f1_brawl2", "f6_brawl", "f6_street"]
CROWD = ["office", "omon", "omon2", "a_meet", "police_run", "a_moped_field", "donut"]
CRASH = ["crash184", "spin", "flip", "f3_rail", "f6_crash", "bridge2"]
STUNT = ["f3_jump", "flip", "bridge", "f6_drift", "donut", "drift"]
NIGHT = ["f1_brawl", "f1_brawl2", "f3_jump", "f3_rail", "f1_moped", "f3_nightdrift"]
PUSH = ["pinkcar", "carsteal", "parking", "parking2"]
WAIT = ["traffic", "donut", "a_meet", "parking2", "omon2"]

TEXTS = [   # ТЗ дословно, «|» — перенос по смыслу; моменты по смыслу
    ("пов в гта я могу|делать что угодно|но в Матрешке|я уже третий вечер|езжу одним маршрутом,|потому что мужик|"
     "на остановке сказал|«о, мой любимый водитель»", DRIVE),
    ("пов ты в 12 ночи|выбираешь делать ЭТО|и есть шаурму|после смены в матрешке|вместо того чтобы|"
     "чиллиться с люсией в гта", NIGHT + ["f6_brawl"]),
    ("пов КОМУ ВООБЩЕ НУЖНА|ЛЮСИЯ В ГТА|КОГДА У НАС ТУТ|ТАКОЕ ПРОИСХОДИТ", CROWD + FIGHT),
    ("пов в гта я бы уже|угнал другую тачку|а в матрешке|мы второй вечер|толкаем одну и ту же|потому что|"
     "«да она щас заведётся»", PUSH),
    ("пов я собирался пойти в гта|но мужик из такси|в матрешке сказал|«тут подожди я быстро»|и я реально жду|"
     "уже десять минут.|по моему|мне больше ничего не надо.|и тут хорошо", WAIT),
    ("пов я зашёл в матрешку|на одну смену перед гта|а теперь мужик с остановки|спрашивает во сколько|"
     "я завтра выезжаю.|походу у меня график", DRIVE),
    ("пов в 12 ночи ты мог бы|чиллиться с люсией в гта|но у тебя в матрешке|сначала ЭТО|потом шаурма|потом спать|"
     "(ну это по плану)", NIGHT + ["f6_crash"]),
    ("пов люсия ждёт меня в гта|а мужик с остановки|в матрешке ждёт с 23:40.|я ему уже посигналил|всё поздно",
     ["highway", "f3_nightdrift", "traffic", "a_scoot2", "f3_jump"]),
    ("пов я сказал|«одну смену в матрешке|и иду в гта»|а потом случилось ЭТО|и мужик с остановки спросил|"
     "«завтра в то же время?»", CRASH),
    ("пов друг спросил|почему я до сих пор не в гта.|я скинул ему ЭТО.|теперь он спрашивает|где я стою|"
     "и можно ли подъехать", CROWD),
    ("пов я уже собирался|закрывать матрешку|и идти к люсии|а тут в голосовом|«подожди только не выходи|"
     "щас покажу».|ну и показал ЭТО", STUNT),
    ("пов я выбрал ЭТО|вместо вечера с люсией в гта|и самое тупое|что завтра в это же время|я опять буду тут", FIGHT),
    ("пов я зашёл в матрешку|чисто доесть шаурму|перед гта.|шаурму доел час назад|а ЭТО только сейчас|началось",
     FIGHT + ["omon", "police_run"]),
    ("пов все зовут в гта|а у меня в матрешке|смена закончилась|40 минут назад|и я стою у обочины|"
     "потому что мне сказали|«щас начнётся».|началось ЭТО", ["omon", "omon2", "police_run", "donut", "office", "f6_street"]),
    ("пов я уже попрощался|со всеми в матрешке|чтобы пойти в гта|и тут кто-то орёт|в голосовом «КТО ВИДЕЛ».|"
     "ну я видел", CRASH),
    ("пов мы с другом|договорились после смены|пойти в гта|но он сказал|«только обернись»|и из-за ЭТОГО мы ещё час|"
     "простояли на одном месте", CROWD + FIGHT),
    ("пов в полночь|мне скинули ЭТО из матрешки|с подписью «ты где».|пришлось заходить|прям с шаурмой в руке", NIGHT),
    ("пов ЛЮСИЯ|Я ЩАС ТУТ В МАТРЕШКЕ|КАКОЙ-ТО МУЖИК СКАЗАЛ|«СМОТРИ КАК УМЕЮ»|И СДЕЛАЛ ЭТО", STUNT),
]

MUSIC = Path(R.ROOT / "downloads" / "2335" / "music")

CFG = dict(
    pid="2335", code="DVIJ", n=500, kind="scene", dur=9.0, dur_ok=(8.9, 9.1),
    texts=TEXTS, cap_style="white", wys=(0,),
    promo_t=3.0, promo_len=5.6, promo_sub="забирай тачки и шмот", grad="orange", anim="drop", promo_dy=0,
    music=sorted(MUSIC.glob("*.mp3")) or [R.FUNNY / "dustytrail_315882.mp3"],
    game_db=-16.0, music_db=-19.0,
    test_picks=[(11, 0), (2, 0), (17, 0), (3, 0), (8, 0), (4, 0)],
)


# ---------------- текст: белый с тенью над окном; окно — сразу под текстом ----------------
def cap_fit(text: str) -> tuple[int, int, list[str]]:
    lines = R.split_lines(text)
    px = R._fit(lines, 60, 780, 470, 1.16, R.F_XB)
    f = R.font(px, R.F_XB)
    asc, desc = f.getmetrics()
    th = round(px * 1.16) * (len(lines) - 1) + asc + desc
    return px, th, lines


def wy_for(text: str) -> int:
    _, th, _ = cap_fit(text)
    return min(720, max(470, TOP + th + 34)) // 2 * 2


def cap_layer2(text: str) -> Image.Image:
    px, th, lines = cap_fit(text)
    f = R.font(px, R.F_XB)
    asc, _ = f.getmetrics()
    adv = round(px * 1.16)
    img = Image.new("RGBA", (R.W, R.H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (R.W, R.H), (0, 0, 0, 0))
    for i, s in enumerate(lines):
        R.draw_line(sh, R.W / 2, TOP + i * adv + asc + 4, s, f, (0, 0, 0, 200))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
    for i, s in enumerate(lines):
        R.draw_line(img, R.W / 2, TOP + i * adv + asc, s, f, (255, 255, 255, 255), stroke=2, sfill=(0, 0, 0, 90))
    return img


# ---------------- промо: маленькая «таблетка» 🎁 промокод [DVIJ] + строка под ней ----------------
def promo_pill(code: str, sub: str, grad: str) -> Image.Image:
    c0, c1, _, _ = R.GRADS[grad]
    fz = R.font(40, R.F_XB)
    fc = R.font(46, R.F_BLACK)
    word = "промокод"
    gift = R.emoji_img("🎁", 48)
    cw = round(fc.getlength(code)) + 44
    pw = 22 + 48 + 14 + round(fz.getlength(word)) + 18 + cw + 12
    ph, m = 84, 24
    img = Image.new("RGBA", (pw + 2 * m, ph + 2 * m + 64), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m + 2, m + 8, m + pw + 2, m + ph + 8), radius=ph // 2, fill=(0, 0, 0, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((m, m, m + pw, m + ph), radius=ph // 2, fill=(255, 255, 255, 255))
    img.alpha_composite(gift, (m + 22, m + (ph - 48) // 2))
    d.text((m + 22 + 48 + 14, m + ph / 2 + 2), word, font=fz, anchor="lm", fill=(22, 22, 22, 255))
    x0, y0, x1, y1 = m + pw - 12 - cw, m + 10, m + pw - 12, m + ph - 10
    g = np.linspace(0, 1, x1 - x0, dtype=np.float32)[None, :, None]
    col = (np.array(c0, np.float32) * (1 - g) + np.array(c1, np.float32) * g).repeat(y1 - y0, 0)
    chip = Image.fromarray(np.dstack([col, np.full(col.shape[:2], 255, np.float32)]).astype(np.uint8), "RGBA")
    mk = Image.new("L", chip.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, chip.width - 1, chip.height - 1), radius=chip.height // 2, fill=255)
    img.paste(chip, (x0, y0), mk)
    d.text(((x0 + x1) / 2, (y0 + y1) / 2 + 2), code, font=fc, anchor="mm", fill=(255, 255, 255, 255),
           stroke_width=3, stroke_fill=(150, 50, 0, 255))
    fs = R.font(34, R.F_XB)
    sy = m + ph + 44
    s2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
    R.draw_line(s2, img.width / 2, sy + 3, sub, fs, (0, 0, 0, 220))
    img.alpha_composite(s2.filter(ImageFilter.GaussianBlur(4)))
    R.draw_line(img, img.width / 2, sy, sub, fs, (255, 255, 255, 255))
    return img


R.promo_base = promo_pill


# ---------------- план ----------------
def hit_ok2(sc: dict, S: float, dur: float, P0: float, plen: float) -> bool:
    """Плашка маленькая и внизу — удар не прячем от неё; нужен лишь запас: удар через 1.2 с после начала и
    за 1.2 с до конца (наезд держим до конца)."""
    if sc.get("hit") is None:
        return True
    return 1.2 <= sc["hit"] - S <= dur - 1.2


R.hit_ok = hit_ok2


def text_pool2(cfg: dict, ti: int) -> list[str]:
    key = (cfg["pid"], ti)
    if key not in R._POOL:
        ids = [i for i in dict.fromkeys(cfg["texts"][ti][1]) if i in R.SCENES
               and R.valid_starts(i, cfg["dur"], cfg["promo_t"], cfg["promo_len"])]
        random.Random(f"{cfg['pid']}-{ti}").shuffle(ids)
        if not ids:
            raise SystemExit(f"{cfg['pid']}: у текста {ti} нет моментов")
        R._POOL[key] = ids
    return R._POOL[key]


R.text_pool = text_pool2


def scene_plan2(cfg: dict, ti: int, k: int, seed) -> dict:
    rng = random.Random(seed)
    text = cfg["texts"][ti][0]
    pool = R.text_pool(cfg, ti)
    sid = pool[k % len(pool)]
    sc = R.SCENES[sid]
    src = sc.get("src", "g1")
    sw, sh, sfps = R.src_info(src)
    dur = cfg["dur"]
    N = round(dur * R.FPS)
    S = R.snap(rng.choice(R.valid_starts(sid, dur, cfg["promo_t"], cfg["promo_len"])), sfps)
    hit = None if sc.get("hit") is None else round(sc["hit"] - S, 3)
    # чат сервера — верхние 24–28 % записи почти во всю ширину: окно по низу, срез сверху 21–26 % (зум 1.27–1.35)
    # + затемнение верхнего края окна; наезда нет (с таким срезом вышел бы за ZMAX 1.35)
    punch = False
    z = rng.uniform(1.27, R.ZMAX)
    ch = -int(-(sh / z) // 2) * 2                            # вверх до чётного: итоговый зум ≤ выбранного (≤ 1.35)
    cw = int(ch * R.W / WH) // 2 * 2
    z = round(sh / ch, 4)
    cx = sw * sc.get("cx", 0.5) + rng.uniform(-0.04, 0.04) * sw
    x0 = int(min(max(cx - cw / 2, 0), sw - cw)) // 2 * 2
    y0 = int(max(0, sh - ch - rng.uniform(0, 0.01 * sh))) // 2 * 2 if sw >= sh else (sh - ch) // 2 // 2 * 2
    assert z <= R.ZMAX + 1e-6, z
    track = rng.choice(cfg["music"])
    return dict(pid=cfg["pid"], ti=ti, text=text, sid=sid, src=src, S=round(S, 4), N=N, dur=dur, fps=R.FPS,
                wy=wy_for(text), crop=[x0, y0, cw, ch], z=z, punch=punch, z_total=round(z * (PZ if punch else 1.0), 4),
                hit=hit, P0=cfg["promo_t"], plen=cfg["promo_len"], track=str(track),
                m_ss=round(max(0.0, R.music_ss(track) + rng.uniform(-2, 2)), 2), wi=rng.randrange(2), tilt=0.0)


R.scene_plan = scene_plan2


def scene_layers2(cfg: dict, v: dict):
    cap = R.cached_layer(f"cap2335|{v['text']}", lambda: cap_layer2(v["text"]), f"кэпшн {v['text'][:30]}")
    pr = R.promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], 0.0, PROMO_CY, v["plen"])
    return cap, pr


R.scene_layers = scene_layers2


def scene_render2(cfg: dict, v: dict, dest: Path, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    (cp, cx, cy), (pdir, py) = scene_layers2(cfg, v)
    R.scene_audio(cfg, v, keep / "a.wav")
    N, dur, wy = v["N"], v["N"] / R.FPS, v["wy"]
    vin = R.G.gpu_input(R.SRCV[v["src"]], crop=tuple(v["crop"]), resize=(R.W, WH))
    fc = (f"[0:v]fps={R.FPS},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
          f"split[w0][b0];")
    last = "w0"
    if v["punch"]:                                           # наезд на ударе и держим до конца
        c, chh = int(R.W / PZ) // 2 * 2, int(WH / PZ) // 2 * 2
        fc += (f"[w0]split[wa][wb];[wb]crop={c}:{chh}:{(R.W - c) // 2}:{(WH - chh) // 2},scale={R.W}:{WH}:flags=bicubic,"
               f"setsar=1[wz];[wa][wz]overlay=0:0:enable='gte(n,{round(v['hit'] * R.FPS)})'[w1];")
        last = "w1"
    fc += (f"[b0]scale=216:240:flags=area,boxblur=6:2,scale=1728:1920:flags=bilinear,crop={R.W}:{R.H}:324:0,"
           f"eq=brightness=-0.10:saturation=0.85,setsar=1[bg];"
           f"[4:v]format=rgba,geq=r=0:g=0:b=0:a='245*pow(1-Y/H\\,1.3)'[gr];"
           f"[bg][{last}]overlay=0:{wy}[o00];[o00][gr]overlay=0:{wy}[o0];[o0][1:v]overlay={cx}:{cy}[o1];"
           f"[2:v]setpts=PTS-STARTPTS+{v['P0']:.3f}/TB[pr];[o1][pr]overlay=0:{py}:eof_action=pass,format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{dur + 0.4:.3f}", *vin, "-i", str(cp),
           "-framerate", str(R.FPS), "-i", str(pdir / "p_%03d.png"), "-i", str(keep / "a.wav"),
           "-f", "lavfi", "-i", f"color=c=black:s={R.W}x{FADE}:r={R.FPS}:d={dur + 0.4:.2f}",
           "-filter_complex", fc, "-map", "[v]", "-map", "3:a", "-frames:v", str(N), "-r", str(R.FPS), *R.G.NVENC,
           *R.LOUD, "-t", f"{dur:.3f}", *R.G.CLEAN, str(tmp)]
    R.run_ff(cmd)
    tmp.replace(dest)


R.scene_render = scene_render2


def frame_check2(v: dict, dest: Path, src: Path, band: tuple[int, int], skip: list) -> dict:
    """Как R.frame_check, но окно 1080×1200 (кроп w×h): полоса окна (без текста и плашки) = кадр исходника."""
    N = v["N"]
    b0, b1 = 140, 640                                        # в координатах окна; плашка ниже (≥ 1160 по кадру)
    x, y, w, h = v["crop"]
    ref = R._gray(["-ss", f"{v['S']:.4f}", "-t", f"{N / R.FPS + 0.4:.3f}", *R.CHK_DEC, "-i", str(src), "-vf",
                   f"fps={R.FPS},setpts=PTS-STARTPTS,trim=end_frame={N},crop={w}:{h}:{x}:{y},scale={R.W}:{WH}:flags=area,"
                   f"crop={R.W}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], band)
    out = R._gray([*R.CHK_DEC, "-i", str(dest), "-vf", f"crop={R.W}:{b1 - b0}:0:{v['wy'] + b0},scale=64:40:flags=area"],
                  band)
    res = dict(frames=len(out), shifts=[], junk=[], src_rep=0, own_rep=[])
    if len(out) != N or len(ref) < N:
        res["error"] = f"кадров {len(out)} / эталон {len(ref)} / план {N}"
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    skipf = set()
    for a, b in skip:
        skipf.update(range(max(0, a), min(N, b + 1)))
    if v.get("punch"):
        skipf.update(range(round(v["hit"] * R.FPS) - 1, N))
    for f in range(N):
        if f in skipf:
            continue
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            res["junk"].append(f)
        elif best != 0 and d[0] - d[best] > 0.8:
            res["shifts"].append((f, best))
    dr = np.abs(np.diff(ref, axis=0)).mean(axis=(1, 2))
    do = np.abs(np.diff(out, axis=0)).mean(axis=(1, 2))
    n_ = len(dr)
    src_rep = {i + 1 for i, x_ in enumerate(dr)
               if x_ < 0.35 or x_ < 0.25 * min(dr[max(0, i - 1)] if i else 99.0, dr[i + 1] if i + 1 < n_ else 99.0)}
    res["src_rep"] = len(src_rep)
    res["_src_rep"] = src_rep
    res["own_rep"] = [i + 1 for i, x_ in enumerate(do) if x_ < 0.35 and dr[i] > max(1.0, 4 * x_) and (i + 1) not in skipf]
    return res


R.frame_check = frame_check2


def check_video2(cfg: dict, v: dict, dest: Path) -> dict:
    """Как R.check_video, но плашка в полосу сверки не попадает — кадры промо не пропускаем."""
    res = frame_check2(v, dest, R.SRCV[v["src"]], (0, 0), [])
    bad = R.G.bad_frames(dest)
    res["bad_frames"] = len(bad)
    sr = res.pop("_src_rep", set())
    res["bad_own"] = [i for i in bad if i not in sr]
    res["ok"] = (not res.get("error") and not res["shifts"] and not res["junk"] and not res["own_rep"]
                 and not res["bad_own"])
    return res


R.check_video = check_video2


def prepare2(cfg: dict) -> None:
    R.MW.mkdir(parents=True, exist_ok=True)
    R.scene_stems(sorted({sid for ti in range(len(cfg["texts"])) for sid in R.text_pool(cfg, ti)}))
    for t in cfg["music"]:
        R.music_ss(Path(t))
    for text, _ in cfg["texts"]:
        R.cached_layer(f"cap2335|{text}", lambda t_=text: cap_layer2(t_), f"кэпшн {text[:30]}")
    R.promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], 0.0, PROMO_CY, cfg["promo_len"])


R.prepare = prepare2




def out_path2(cfg: dict, plat: str, i: int) -> Path:
    """Партия: TT 500 сразу кусками по 200 → 2335_matreshka_DVIJ_TT_200_p1, _200_p2, _100_p3 (тесты/preflight — прежний путь)."""
    k = i // 200
    size = min(200, cfg["n"] - k * 200)
    return (R.ROOT / "output" / f"{cfg['pid']}_matreshka_{cfg['code']}_{plat}_{size}_p{k + 1}"
            / f"{cfg['pid']}_matreshka_{plat.lower()}_{i + 1:03d}_1.mp4")


if __name__ == "__main__":
    import sys
    if "--batch" in sys.argv:
        R.out_path = out_path2
    raise SystemExit(R.main(CFG))
