#!/usr/bin/env python3
"""POST-2732 Vibe City v2 (правка юзера 31.12): «резко обрывается, непонятно, что хотел сказать» + «в некоторых моментах это не вайб-сити».
  • картинка — только настоящая Vibe City (записи клиента с телефона и рекламная часть стрима) на весь экран; кадров чужой игры нет;
  • Паулиньо — вырезан, без фона комнаты (prep_2732_cut.py);
  • каждый ролик кончается целой фразой: «Então já baixa a Vibe City de graça pelo Google Play ou App Store. E me encontra no jogo que eu quero
    ver nós lá fazendo bagunça. Vibe City!» + 0,7 с тишины. Чужой код, QR и его награды — ни в кадре, ни в голосе.
  python build_2732_v2.py --test [n …] | --batch --jobs 6 [--reverse]      (ПК + ноутбук: заявки)"""
from __future__ import annotations

import functools
import json
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import build_2732_vibecity as V
from core import gpu_ffmpeg as G
from core.farm_node import Claims, Progress, local_dir

R, X = V.R, V.X
W, H, FPS, WK = 1080, 1920, 30, V.WK
CUT, NAME = WK / "cut", V.NAME
OUT = WK / "v2" / NAME
WHITE, YEL, ORA = V.WHITE, V.YEL, V.ORA
BAND = (490, 900)                                                   # полоса, где на игре ничего не лежит: сверка кадр в кадр

# ---------------- концовка: две целые фразы ----------------
T_LOAD, T_BYE = (145.11, 148.34), (155.51, 159.93)
BYE = round((159.2 - 155.51) * 30)                                  # последнее слово кончилось — кадр ролика от начала прощания
T_SUB = [(145.15, 146.65, "Então já baixa|a Vibe City de graça", 0), (146.68, 148.34, "pelo Google Play|ou App Store!", 0),
         (155.54, 157.2, "E me encontra no jogo,|que eu quero ver", 0), (156.68, 157.92, "nós lá fazendo bagunça!", 0), (157.95, 159.93, "VIBE CITY!", 2)]
T_SUB[2] = (155.54, 156.66, "E me encontra no jogo,|que eu quero ver", 0)

# ---------------- игра ----------------
DRIVE = [("ride_along_shootout", 10, 41), ("ride_along_shootout", 43, 60), ("gang_1st_mission", 303, 344), ("gang_1st_mission", 346, 479), ("gang_1st_mission", 575, 604),
         ("gang_1st_mission", 666, 699), ("police_car_chase", 50, 109), ("police_car_chase", 113, 177), ("new_car_customisation_ride", 118, 238), ("1st_car_roadrage", 34, 139),
         ("randome_1", 184, 212), ("car_1", 30, 108)]
RIDE, GAR = ("ride_along_shootout", 64.6, 80.8, 1190), [("1st_car_roadrage", 183.3, 189.6, 1150), ("1st_car_roadrage", 197.6, 200.4, 1200), ("1st_car_roadrage", 206.0, 208.9, 1110)]
HOSP = [("hospital", 50.0, 53.9, 1200), ("hospital", 31.0, 37.5, 1180), ("hospital", 56.0, 61.9, 1130), ("hospital", 63.5, 66.9, 1130)]
POLI = ("in_police", 56.0, 66.4, 1170)
SECR = [("in_police", 29.0, 31.9, 1210), ("in_police", 32.05, 33.9, 990), ("in_police", 79.3, 80.95, 1200), ("in_police", 82.05, 84.7, 990), ("in_police", 36.0, 39.6, 1150)]
NEAR = [RIDE, GAR[0], HOSP[0], HOSP[1], POLI]                       # рядом другие игроки

# ---------------- шутки стрима: голос прежний, картинка — Vibe City ----------------
J = {
    "carona": dict(p=[(637.5, 652.44)], pz=646.6, bg=[[("ride_along_shootout", 1.0, 41, 1170)], [("gang_1st_mission", 303.5, 344, 1170)], [("1st_car_roadrage", 8.5, 45, 1170)],
                                                      [("police_car_chase", 36.0, 38.6, 950), ("police_car_chase", 50, 109, 1170)]]),
    "palavras": dict(p=[(991.46, 1002.5), (1015.45, 1019.64)], pz=1017.45, bg=None),
    "ameaca": dict(p=[(213.28, 220.44), (222.89, 232.28)], short=[(217.02, 220.44), (222.89, 232.28)], pz=227.35, bg=[[RIDE], [*GAR, RIDE], [*HOSP]]),
    "municao": dict(p=[(166.81, 170.36), (172.1, 173.89), (174.9, 176.15), (176.8, 184.6), (191.4, 192.71), (194.8, 197.8)], pz=195.05,
                    bg=[[*GAR, RIDE], [RIDE, HOSP[0]], [HOSP[1], HOSP[0], HOSP[2], HOSP[3]]]),
    "amigo": dict(p=[(1313.74, 1315.78), (1320.12, 1333.6)], pz=1330.75, bg=[[RIDE], [POLI, HOSP[1]], [HOSP[0], HOSP[2], HOSP[3], HOSP[1]]]),
    "pix": dict(p=[(237.4, 238.84), (240.13, 244.68), (244.93, 250.71)], pz=246.05, bg=[[*SECR], [*GAR, RIDE], [RIDE]]),
}
JSUB = {k: V.S[k]["subs"] for k in J}
JSUB["municao"] = [*V.S["municao"]["subs"], (174.95, 176.1, "Do quê?", 1)]
JSUB["municao"].sort()

# ---------------- истории из рекламной части: (от, до, фон, субтитры); фон — [(длина с или None, что)], "ad" — кадры рекламы (секунда, центр x) ----------------
AD = lambda t, cx=960: ("ad", t, cx)                                # noqa: E731
P1 = dict(t=(56.39, 60.96), bg=[(3.56, "drive"), (None, AD(59.93))], s=[(56.45, 58.55, "Eu tô vivendo várias histórias|aqui no meu celular,"), (58.6, 60.95, "jogando Vibe City,|um jogo RP mobile!")])
P2S = [(61.25, 62.55, "Hoje eu resolvi|subir de nível:"), (62.6, 63.9, "vou montar minha|própria gangue"), (63.95, 65.85, "e vou pra uma missão|muito maior:"), (65.95, 67.85, "INVADIR A BASE MILITAR!", 2)]
P2 = dict(t=(61.23, 67.85), bg=[(0.72, AD(61.23, 950)), (3.27, "near"), (None, AD(110.75))], s=P2S)
P2C = dict(t=(60.96, 67.85), bg=[(1.03, AD(60.94, 950)), (3.27, "near"), (None, AD(110.75))], s=[(60.98, 62.55, "Mas hoje eu resolvi|subir de nível:"), *P2S[1:]])
P3A = dict(t=(85.24, 89.34), bg=[(2.0, AD(59.97)), (None, AD(115.1))], s=[(85.29, 86.7, "Mas antes de partir|pra missão,"), (86.73, 89.25, "a gente precisava criar|o nosso grupo primeiro!")])
P3B = dict(t=(89.35, 91.33), bg=[(None, AD(86.0, 1240))], s=[(89.4, 91.32, "Aqui vocês criam o nome|da gangue de vocês.")])
P3C = dict(t=(95.23, 99.92), bg=[(0.63, AD(107.0)), (1.7, AD(108.9)), (None, AD(122.6))],
           s=[(95.25, 97.1, "Vocês podem juntar|outros jogadores também"), (97.13, 99.9, "e criar a própria reputação|da gangue de vocês.")])
P4 = dict(t=(99.93, 105.04), bg=[(None, "near")], s=[(99.95, 101.4, "E todo mundo que vocês|encontram aqui"), (101.45, 102.95, "é jogador real,|são pessoas reais!"), (103.0, 105.0, "Então tem muita possibilidade|pra fazer aí!")])
P5 = dict(t=(105.04, 111.29), bg=[(2.4, AD(105.25)), (1.05, AD(124.27)), (None, AD(108.9))],
          s=[(105.09, 107.45, "Chegou a hora de testar|a nossa gangue, turma!"), (107.5, 108.95, "Nosso objetivo é|invadir a base militar"), (109.0, 111.25, "e sair de lá com o|máximo de metal possível.")])
P6 = dict(t=(111.31, 117.32), bg=[(None, AD(111.73))], s=[(111.35, 112.8, "Só que não é|tão simples assim:"), (112.85, 114.4, "tem que passar|pela barreira,"), (114.45, 115.95, "entrar na base,|carregar os materiais"),
                                                        (116.0, 117.3, "e levar até a van.")])
P7 = dict(t=(118.38, 123.67), bg=[(None, AD(118.4))], s=[(118.42, 119.55, "Ó, rolou troca de tiro!", 2), (119.57, 120.87, "Vocês tão vendo|a anarquia que rolou"),
                                                       (120.9, 122.2, "enquanto a gente|fazia a cobertura"), (122.22, 123.65, "pra fazer o transporte.")])
P8 = dict(t=(125.11, 128.34), bg=[(None, AD(125.11))], s=[(125.13, 126.45, "Quero ver quem|consegue sair"), (126.46, 128.3, "dessa missão com tudo!")])
P9 = dict(t=(128.4, 136.17), bg=[(2.07, AD(128.4, 1180)), (1.06, AD(130.47, 900)), (1.27, AD(131.53, 760)), (0.93, AD(132.8, 950)), (None, AD(133.73, 930))],
          s=[(128.5, 130.62, "E isso é só uma parte do que|dá pra fazer no Vibe City!"), (130.66, 131.75, "Vocês podem explorar|o mundo aberto,"), (131.8, 133.2, "entrar em facções,|criar negócio,"),
             (133.22, 134.3, "trabalhar,|formar clube"), (134.34, 136.15, "e escolher o seu próprio|caminho dentro da cidade.")])
H_BASE = V.C_HOOK
ST = {
    "base_tudo": dict(p=[P2, P5, P6, P8], hooks=H_BASE), "base_tiro": dict(p=[P2, P7, P8], hooks=H_BASE), "base_dentro": dict(p=[P5, P6, P7, P8], hooks=H_BASE),
    "gangue": dict(p=[P3A, P3B, P3C, P4], hooks=["montei minha própria|gangue no celular", "como criar uma gangue|no Vibe City", "procura-se:|gente pra minha gangue"]),
    "mundo": dict(p=[P1, P9], hooks=["tudo isso cabe|num jogo de celular", "o RP que roda|no seu celular", "dá pra viver outra vida|nesse jogo"]),
    "real": dict(p=[P1, P4, P9], hooks=["aqui você joga|com gente de verdade", "o RP que roda|no seu celular", "um mundo inteiro|dentro do celular"]),
    "nivel": dict(p=[P1, P2C, P7], hooks=["resolvi subir de nível|no Vibe City", *H_BASE[:2]]),
}


# ---------------- план ----------------
def even(v: float) -> int:
    return int(round(v)) // 2 * 2


def shot(src: Path, t: float, n: int, cx: float, z: float) -> dict:
    ch = 1080 / z
    cw = ch * W / H
    return dict(src=str(src), f=round(t * FPS), n=n, crop=(even(cx - cw / 2), even((1080 - ch) * .5), even(cw), even(ch)))


@functools.lru_cache(maxsize=None)
def cuts() -> dict:
    return {p.stem: json.loads(p.read_text()) for p in CUT.glob("*.json")}


def plan(v: dict) -> dict:
    rng = random.Random(f"2732v2-{v['sc']}-{v['k']}-{v.get('salt', 0)}")
    joke = v["sc"] in J
    sh, subs, aud, face, cur = [], [], [], [], 0
    dr = list(DRIVE)
    rng.shuffle(dr)

    def pool(n):
        """Один ровный отрезок езды по городу."""
        for _ in range(len(dr)):
            g = dr.pop(0)
            dr.append(g)
            if g[2] - g[1] >= n / FPS + .3:
                return shot(V.GM / f"{g[0]}.mp4", rng.uniform(g[1], g[2] - n / FPS - .2), n, 1170, v["z"])
        raise RuntimeError("нет отрезка езды")

    def near(n):
        q = [g for g in NEAR if g[2] - g[1] >= n / FPS + .1]
        g = q[(v["k"] + len(sh)) % len(q)] if q else RIDE
        return shot(V.GM / f"{g[0]}.mp4", rng.uniform(g[1], g[2] - n / FPS - .05), n, g[3], v["z"])

    def say(a, b, ss):
        """Голос, субтитры и вырезанный Паулиньо куска стрима [a, b]."""
        nonlocal cur
        n = round((b - a) * FPS)
        aud.append([a, a + n / FPS, cur])
        for s in ss:
            s = (*s, 0)[:4]
            x0, x1 = max(s[0], a), min(s[1], b)
            if x1 - x0 > .12:
                subs.append([cur + round((x0 - a) * FPS), cur + round((x1 - a) * FPS), s[2], s[3]])
        for nm, c in cuts().items():
            q0, q1 = max(a, c["t0"]), min(a + n / FPS, c["t0"] + c["n"] / FPS)
            if q1 - q0 > .3:
                f0 = cur + round((q0 - a) * FPS)
                k = min(round((q1 - q0) * FPS), cur + n - f0)
                face.append(dict(nm=nm, ss=round((q0 - c["t0"]) * FPS), at=f0, n=k, big=c["big"]))
        cur += n
        return n

    if joke:
        q = J[v["sc"]]
        ps = q.get("short", q["p"]) if v.get("short") else q["p"]
        for a, b in ps:
            if a <= q["pz"] < b:
                pz = cur + round((q["pz"] - a) * FPS)
            say(a, b, JSUB[v["sc"]])
        cur += 7                                                    # вдох перед рекламой
        n = cur
        if q["bg"] is None:
            sh.append(pool(n))
        else:
            left, wins, i = n, q["bg"][v["k"] % len(q["bg"])], 0
            slack = sum(w[2] - w[1] for w in wins) - n / FPS
            while left > 0:
                g = wins[i % len(wins)]
                free = g[2] - g[1] - left / FPS
                t = g[1] + (rng.uniform(0, min(free, 1.6 if i == 0 and v["sc"] == "carona" else free)) if free > 0 else min(.4, max(0, slack)) * rng.random())
                k = min(left, int((g[2] - t) * FPS))
                if 0 < left - k < 24:                                # хвостик короче 0,8 с — отрезаем раньше
                    k -= 24 - (left - k)
                sh.append(shot(V.GM / f"{g[0]}.mp4", t, k, g[3], v["z"]))
                left -= k
                i += 1
        c = 0                                                       # один наезд на панчлайн, держим до конца шутки
        for i, s in enumerate(sh):
            if c + 20 < pz < c + s["n"] - 20:
                a, b = dict(s, n=pz - c), dict(s, f=s["f"] + pz - c, n=s["n"] - pz + c)
                x, y, cw, ch = s["crop"]
                b["crop"] = (even(x + cw * .07), even(y + ch * .05), even(cw / 1.16), even(ch / 1.16))
                sh[i:i + 1] = [a, b]
                break
            c += s["n"]
    else:
        for p in ST[v["sc"]]["p"]:
            n = say(*p["t"], p["s"])
            done = 0
            for d, what in p["bg"]:
                k = n - done if d is None else min(round(d * FPS), n - done)
                sh.append(pool(k) if what == "drive" else near(k) if what == "near" else shot(V.PX / "ad.mp4", what[1] - 52, k, what[2] + v["dx"], v["z"]))
                done += k
    joke_end = cur
    if not joke:                                                    # короткий вдох — уже на плане концовки, чтобы не зацепить следующую сцену рекламы
        cur += 5
    say(*T_LOAD, T_SUB[:2])
    badge = [(joke_end + 19, cur, 1366)]
    cur += 3
    bye = cur
    say(*T_BYE, T_SUB[2:])
    badge.append((bye + BYE + 3, cur, 1130))                        # договорил — уезжает вниз, остаются игра, «VIBE CITY!» и кнопки магазинов
    k = bye - joke_end                                              # на фразе про магазин — езда; к прощанию план меняется
    sh += [pool(k), pool(cur - bye)]
    subs.sort()
    for i, s in enumerate(subs):
        lim = subs[i + 1][0] if i + 1 < len(subs) else cur
        s[1] = min(max(s[1], s[0] + 12), lim)
        ov = sum(max(0, min(s[1], f["at"] + f["n"]) - max(s[0], f["at"])) for f in face if f["big"])
        s.append(1010 if ov > .4 * (s[1] - s[0]) else 1265)
    assert sum(s["n"] for s in sh) == cur, (sum(s["n"] for s in sh), cur, v)
    return dict(sh=sh, subs=subs, aud=aud, face=face, badge=badge, joke=joke_end, n=cur)


# ---------------- графика ----------------
def once(p: Path, make) -> Path:
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.stem}.{os.getpid()}.{time.time_ns()}.png")
        make().save(tmp, compress_level=1)
        os.replace(tmp, p)
    return p


def shade() -> Path:
    """Мягкое затемнение сверху: хук читается, чат игры не спорит с ним."""
    def mk():
        a = np.zeros((480, W), np.float32)
        a[:] = (0.62 * (1 - np.linspace(0, 1, 480) ** 1.7))[:, None]
        im = np.zeros((480, W, 4), np.uint8)
        im[..., 3] = (a * 255).round()
        return Image.fromarray(im)
    return once(WK / "gfx" / "v2_shade.png", mk)


def badges() -> Path:
    """Кнопки магазинов из его же рекламы (секунда 147,8), рядом, с тенью."""
    def mk():
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "95.8", "-i", str(V.PX / "ad.mp4"), "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
        fr = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(1080, 1920, 3))
        cv = Image.new("RGBA", (W, 180), (0, 0, 0, 0))
        x = 150
        for x0, x1 in ((212, 880), (1055, 1712)):
            b = fr.crop((x0, 450, x1, 638)).resize((380, 107), Image.LANCZOS)
            m = Image.new("L", (380 * 4, 107 * 4), 0)
            ImageDraw.Draw(m).rounded_rectangle((4, 4, 380 * 4 - 5, 107 * 4 - 5), 56, fill=255)
            m = m.resize((380, 107), Image.LANCZOS)
            s = Image.new("RGBA", (W, 180), (0, 0, 0, 0))
            s.paste((0, 0, 0, 170), (x, 42), m)
            cv.alpha_composite(s.filter(ImageFilter.GaussianBlur(9)))
            cv.paste(b, (x, 36), m)
            x += 400
        return cv
    return once(WK / "gfx" / "v2_badges.png", mk)


# ---------------- сборка ----------------
def vf(s: dict, flags: str = "lanczos") -> str:
    x, y, cw, ch = s["crop"]
    return f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags={flags}"


def render(v: dict, dest: Path) -> None:
    from core.gpu_slots import gpu_slot
    pl = plan(v)
    n = pl["n"]
    wav = local_dir(WK / "keep") / f"{dest.stem}.wav"
    wav.parent.mkdir(parents=True, exist_ok=True)
    V.audio(dict(lay="A" if v["sc"] in J else "C", sc=v["sc"], mus=v["mus"], mo=v["mo"]), pl, wav)
    ins, fc, k = [], [], 0

    def add(a):
        nonlocal k
        ins.extend(a)
        k += 1
        return k - 1
    lab = []
    for s in pl["sh"]:
        i = add(["-threads", "2", "-ss", f"{max(0.0, (s['f'] - .25) / FPS):.4f}", "-t", f"{s['n'] / FPS + .2:.3f}", "-i", s["src"]])
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,trim=end_frame={s['n']},{vf(s)},setsar=1,format=yuv420p[s{i}]")
        lab.append(f"[s{i}]")
    fc.append("".join(lab) + f"concat=n={len(lab)}:v=1:a=0,settb=1/30,setpts=N[bg]")
    cur = "bg"

    def over(i, x, y, a, b, eof="repeat"):                          # картинка — один кадр: держим её (repeat); видео без фона — до своего конца (pass)
        nonlocal cur
        fc.append(f"[{cur}][{i}]overlay={x}:'{y}':eof_action={eof}:enable='between(n,{a},{b - 1})'[o{len(fc)}]")
        cur = f"o{len(fc) - 1}"
    prev = -9
    for f in pl["face"]:                                            # Паулиньо без фона: крупно — во всю ширину, камера из угла — справа или зеркально слева
        c = cuts()[f["nm"]]
        w, h = c["w"], c["h"]
        i = add(["-i", str(CUT / f"{f['nm']}.mp4")])
        mir = ",hflip" if v["left"] and not f["big"] else ""
        x = 0 if f["big"] or v["left"] else W - w
        fc.append(f"[{i}:v]trim=start_frame={f['ss']}:end_frame={f['ss'] + f['n']},setpts=N/(30*TB)+{f['at']}/(30*TB),split[c{i}][m{i}];[c{i}]crop={w}:ih:0:0{mir},format=yuv420p[cc{i}];"
                  f"[m{i}]crop={w}:ih:{w}:0{mir},format=gray[mm{i}];[cc{i}][mm{i}]alphamerge[st{i}]")
        y = f"{H - h}+{160}*pow(max(0\\,1-(n-{f['at']})/6)\\,2)" if f["at"] - prev > 6 else str(H - h)        # появился — выезжает снизу за 0,2 с
        if f["nm"] == "end":
            y = f"{y}+{h}*pow(clip((n-{f['at'] + BYE})/8\\,0\\,1)\\,2)"
        over(f"st{i}", x, y, f["at"], f["at"] + (BYE + 9 if f["nm"] == "end" else f["n"]), "pass")
        prev = f["at"] + f["n"]
    over(f"{add(['-i', str(shade())])}:v", 0, 0, 0, n)
    for a, b, y in pl["badge"]:
        over(f"{add(['-i', str(badges())])}:v", 0, f"{y}+{60}*pow(max(0\\,1-(n-{a})/5)\\,2)", a, b)
    hooks = V.S[v["sc"]]["hooks"] if v["sc"] in J else ST[v["sc"]]["hooks"]
    p, x, y = V.text_png(tuple(hooks[v["hook"]].split("|")), (WHITE, v["hc"]), 64, 278, 790, 5)
    over(f"{add(['-i', p])}:v", x, y, 0, n)
    for a, b, tx, who, sy in pl["subs"]:
        ln = tuple(tx.split("|"))
        p, x, y = V.text_png(ln, ((WHITE, YEL, ORA)[who],) * len(ln), 58 if who != 2 else 70, sy, 780, 6)
        over(f"{add(['-i', p])}:v", x, f"{y}+12*max(0\\,1-(n-{a})/3)", a, b)
    mov, pw, ph = V.plate_mov(v["pst"])
    i = add(["-stream_loop", "-1", "-i", str(mov)])
    j = add(["-i", str(wav)])
    fc.append(f"[{cur}][{i}:v]overlay={(W - pw) // 2}:{400 - ph // 2}:shortest=1,trim=end_frame={n},format=yuv420p[v]")
    with gpu_slot():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{j}:a", "-frames:v", str(n), "-r", "30",
                            *G.NVENC, *R.LOUD, "-t", f"{n / FPS:.3f}", *G.CLEAN, str(dest)], capture_output=True, text=True, errors="replace", timeout=300)
    wav.unlink(missing_ok=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-700:])


# ---------------- проверка ----------------
def verify(v: dict, f: Path) -> None:
    """Каждый кадр: полоса игры = кадр исходника по плану; Паулиньо на месте; пустых кадров нет; тишина после последнего слова; громкость."""
    pl = plan(v)
    a, b = BAND
    fd = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-c:v", "h264_cuvid", "-i", str(f), "-filter_complex",
                         f"[0:v]split=5[x][y][z][h][e];[x]crop=1080:{b - a}:0:{a},scale=60:40:flags=area,format=gray,format=rgb24[u1];[h]crop=800:130:140:215,scale=60:20:flags=area,format=gray,format=rgb24[u2];[u1][u2]vstack,pad=60:96[u];[y]scale=54:96,format=rgb24[w];"
                         "[z]crop=1080:400:0:1500,scale=60:40:flags=area,format=gray,format=rgb24[q1];[e]crop=800:520:140:960,scale=60:52:flags=area,format=gray,format=rgb24[q2];[q1][q2]vstack,pad=60:96[q];[u][q][w]hstack=3[o];[0:a]ebur128[s]",
                         "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-", "-map", "[s]", "-f", "null", "-"], capture_output=True)
    raw = np.frombuffer(fd.stdout, np.uint8).reshape(-1, 96, 174, 3)
    if len(raw) != pl["n"]:
        raise RuntimeError(f"кадров {len(raw)} из {pl['n']}")
    out, low = raw[:, :40, :60, 0].astype(np.float32), raw[:, :40, 60:120, 0].astype(np.float32)

    def ref(q):                                                     # один проход исходника — все четыре полосы сразу
        fc = (f"[0:v]trim=end_frame={q['n']},{vf(q, 'area')},split=4[a][b][c][d];[a]crop=1080:{b - a}:0:{a},scale=60:40:flags=area[a1];[b]crop=1080:400:0:1500,scale=60:40:flags=area[b1];"
              "[c]crop=800:130:140:215,scale=60:20:flags=area[c1];[d]crop=800:520:140:960,scale=60:52:flags=area[d1];[a1][b1][c1][d1]vstack=4,format=gray[o]")
        r = subprocess.run(["ffmpeg", "-v", "error", "-threads", "3", "-ss", f"{max(0.0, (q['f'] - .25) / FPS):.4f}", "-t", f"{q['n'] / FPS + .2:.3f}", "-i", q["src"],
                            "-filter_complex", fc, "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        return np.frombuffer(r, np.uint8).reshape(-1, 152, 60)
    al = np.concatenate([ref(q) for q in pl["sh"]]).astype(np.float32)
    rf, lo, rh, rs = al[:, :40], al[:, 40:80], al[:, 80:100], al[:, 100:]
    if len(rf) != len(out):
        raise RuntimeError(f"план {len(rf)} кадров, ролик {len(out)}")
    d = V.diff(out, rf)
    if (d > 7).any():
        raise RuntimeError(f"не совпало с исходником: {int((d > 7).sum())} кадров с {int(np.argmax(d > 7))}, макс {d.max():.1f}")
    for q in pl["face"]:
        z = q["at"] + (BYE if q["nm"] == "end" else q["n"])
        e = np.abs(low[q["at"] + 6:z] - lo[q["at"] + 6:z]).mean((1, 2))
        if len(e) and (e < 5).mean() > .25:
            raise RuntimeError(f"Паулиньо {q['nm']} не виден на {(e < 5).mean():.0%} кадров")
    hk = np.abs(raw[:, 40:60, :60, 0].astype(np.float32) - rh).mean((1, 2))
    if hk.min() < 6:                                                # хук виден на каждом кадре
        raise RuntimeError(f"хук пропал: {int((hk < 6).sum())} кадров с {int(np.argmax(hk < 6))}")
    tx = np.abs(raw[:, 40:92, 60:120, 0].astype(np.float32) - rs).reshape(len(raw), -1)
    tx = np.partition(tx, -40, 1)[:, -40:].mean(1)                  # короткое слово занимает мало места: смотрим 40 самых изменённых точек
    for a, b, t, *_ in pl["subs"]:
        if tx[a + 4:b - 1].size and tx[a + 4:b - 1].min() < 30:
            raise RuntimeError(f"нет субтитра «{t}»: {tx[a + 4:b - 1].min():.1f}")
    dr = np.abs(np.diff(rf, axis=0)).mean((1, 2))
    bad = [x for x in G.bad_frames_arr(raw[:, :, 120:]) if not (0 < x <= len(dr) and dr[max(0, x - 2):x + 2].min() < .5)]
    if bad:
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    r = fd.stderr.decode("utf-8", "replace")
    lu = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    if not -17 <= lu <= -12:
        raise RuntimeError(f"громкость {lu}")


# ---------------- партия ----------------
def rows() -> list[dict]:
    rng = random.Random(2732)
    js, ss = ["carona", "amigo", "ameaca", "pix", "palavras", "municao"], ["base_tudo", "gangue", "nivel", "base_tiro", "mundo", "base_dentro", "real"]
    out, cnt = [], {}
    for i in range(V.N_ALL):
        sc = js[i // 2 % len(js)] if i % 2 == 0 else ss[i // 2 % len(ss)]
        k = cnt[sc] = cnt.get(sc, -1) + 1
        nh = 3 if sc in J else len(ST[sc]["hooks"])
        out.append(dict(sc=sc, k=k, hook=(k + k // nh) % nh, short=k % 2, left=int(rng.random() < .4), z=rng.choice((1.0, 1.0, 1.04, 1.08)), dx=rng.choice((-24, 0, 24)),
                        mus=rng.randrange(3 if sc in J else 4), mo=round(rng.uniform(0, 12), 1), pst=rng.randrange(2), hc=(YEL, ORA)[rng.randrange(2)]))
    return out


def batch(jobs: int, rev: bool, idx: list[int], out: Path, cd: str) -> None:
    cl, prog = Claims(WK / cd), Progress("build_2732_v2.py")
    for i in range(2):
        V.plate_mov(i)
    shade(), badges()
    td = local_dir(WK / "jobs2")
    td.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    pl, made, t0 = rows(), [0], time.time()

    def one(i):
        key, dest = f"{i:04d}", out / f"2732_vibecity_{i + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        tmp = td / dest.name
        for salt in range(4):
            v = dict(pl[i], salt=salt)
            try:
                render(v, tmp)
                verify(v, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, v["sc"], str(e)[-300:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        part = dest.with_suffix(".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, .01)
        if made[0] % 10 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2732 Вайб-сити, правка: только своя игра, целые концовки ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(idx))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, idx[::-1] if rev else idx))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 6
    P = [plan(v) for v in rows()]
    ks = {json.dumps([v["sc"], v["hook"], [(s["src"], s["f"]) for s in p["sh"]]]) for v, p in zip(rows(), P)}
    assert len(ks) == V.N_ALL, f"повторы планов: {V.N_ALL - len(ks)}"
    if "--plan" in sys.argv:
        from collections import Counter
        print(Counter(v["sc"] for v in rows()), "сек", min(p["n"] for p in P) / 30, max(p["n"] for p in P) / 30)
    elif "--batch" in sys.argv:
        batch(jobs, "--reverse" in sys.argv, list(range(V.N_ALL)), OUT, "claims_v2")
    else:
        shutil.rmtree(WK / "claims_v2t", ignore_errors=True)
        batch(jobs, False, [int(a) for a in sys.argv[sys.argv.index("--test") + 1:] if a.isdigit()] or list(range(14)), WK / "v2" / "test", "claims_v2t")
