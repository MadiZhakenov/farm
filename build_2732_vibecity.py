#!/usr/bin/env python3
"""POST-2732 Vibe City · нарезка стрима Paulinho o LOKO (30.12): 200 роликов, код VEMVIBE весь ролик с первого кадра.

ТЗ: «стандартно, промокод весь ролик висит и появляется как можно раньше, из стрима нарезать самые прикольные моменты».
Раскладки:
  A — окно стрима посередине на чёрном, хук сверху, плашка кода, субтитры внизу окна → хвост: Паулиньо сам про Vibe City;
  B — хук, панель со сценой, под ней настоящая игра Vibe City с телефона, субтитры на шве;
  C — история «гангом на военную базу» из его же рекламной части (игра Vibe City + его лицо).
Голос — чистый (demucs), музыка — тихо. Чужой код LOKO, QR и его награды не показываем и не озвучиваем.

  python build_2732_vibecity.py --test [1 2 …] | --batch --jobs 5 [--reverse]   (ПК + ноутбук: заявки)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import core.qos  # noqa: F401
import gfx_2619 as X
import matreshka_rp as R
from core import gpu_ffmpeg as G
from core.safe_zones import check_overlay

ROOT = Path(__file__).resolve().parent
ID, CODE = "2732", "VEMVIBE"
W, H, FPS = 1080, 1920, 30
WK = ROOT / "output" / "_work" / ID
PX, GM = WK / "px", ROOT / "downloads" / "2732" / "game"
VOICE = WK / "voice.wav"                              # чистый голос всего стрима, 48 кГц
SEGS = json.loads((WK / "segs.json").read_text())
WHITE, YEL, ORA = (255, 255, 255), (255, 214, 10), (255, 138, 31)
NAME = f"2732_vibecity_{CODE}_200"
N_ALL = 200

# ---------------- сцены: куски стрима (с), субтитры (от, до, текст, 0 — Паулиньо / 1 — другой игрок) ----------------
# cx — центр кадра у планов без вебки (номер плана → x в исходнике); pz — момент панчлайна (один жёсткий наезд)
S = {
    "carona": dict(p=[(637.5, 652.35)], short=[(637.5, 649.7)], pz=646.6,
                   cx={3: 1010, 4: 1000, 12: 1030, 16: 1010, 17: 1200},
                   subs=[(637.6, 639.0, "Qual que é o seu nome?", 0), (639.05, 640.2, "É o Bahia.", 1),
                         (640.3, 641.65, "Não entendi nada|do seu nome,", 0), (641.7, 642.65, "mas também|pouco me importa,", 0),
                         (642.7, 644.3, "porque pra mim você é|um completo estranho", 0), (644.35, 646.55, "e a nossa relação|é de puro interesse,", 0),
                         (646.65, 648.45, "já que você tá me|oferecendo uma carona.", 0), (648.6, 649.6, "É brincadeira!", 0),
                         (649.7, 652.3, "Eu também tenho esse lado|humorístico… de humor.", 0)],
                   hooks=["pegou carona com um estranho|e foi sincero demais", "a carona mais sincera|que eu já vi", "como NÃO agradecer|por uma carona"]),
    "palavras": dict(p=[(991.5, 1008.45), (1015.5, 1019.55)], short=[(991.5, 1002.5), (1015.5, 1019.55)], pz=1017.45,
                     cx={7: 1042, 8: 850, 9: 1050, 10: 1020, 11: 1335, 12: 1327, 13: 982, 14: 922, 15: 742, 16: 907},
                     subs=[(991.6, 993.4, "Você é um homem|de poucas palavras…", 0), (993.5, 996.3, "Eu te entendo, porque|eu sou assim também, cara.", 0),
                           (996.35, 998.2, "Eu nunca gostei|de falar demais.", 0), (998.25, 1000.65, "Eu acho que as palavras têm|que ser usadas na hora certa,", 0),
                           (1000.7, 1002.5, "no momento certo|e do jeito certo.", 0), (1002.55, 1003.95, "Porque se você sai|falando qualquer coisa,", 0),
                           (1004.0, 1006.7, "você fica com|uma fala cansada…", 0), (1006.8, 1008.45, "uma conversa enjoativa…", 0),
                           (1015.55, 1017.4, "Falando nisso, eu lembrei|do meu tempo de escola!", 0), (1017.45, 1018.5, "Nossa, eu tinha|uma dificuldade", 0), (1018.5, 1019.55, "de falar português…", 0)],
                     hooks=["disse que não gosta de falar|e não parou mais", "o motorista só queria|5 minutos de silêncio", "“sou de poucas palavras”,|disse ele"]),
    "municao": dict(p=[(166.75, 170.05), (170.95, 173.6), (174.9, 176.1), (176.9, 184.45), (191.5, 192.65), (194.8, 197.78)], pz=195.05,
                    cx={4: 900, 5: 862, 8: 990, 9: 825, 11: 1000, 12: 832, 14: 930, 16: 1000, 18: 800, 19: 900},
                    subs=[(166.8, 170.05, "Ô rapaz, o que que tem pra|vender aqui nessa quebrada?", 0), (172.2, 173.6, "Eu quero munição!", 0),
                          (177.0, 178.1, "De tudo!", 0), (178.25, 180.9, "Ai meu Deus do céu,|de tudo o quê, pai?", 1),
                          (181.5, 184.45, "De tudo de bom que tiver,|do bom e do melhor!", 0), (191.6, 192.6, "Quantos?", 1), (195.05, 196.6, "Tudo.", 0)],
                    hooks=["foi comprar munição|e deixou o vendedor louco", "o cliente que todo|vendedor odeia", "não sabia o que comprar,|então pediu tudo"]),
    "ameaca": dict(p=[(213.5, 220.25), (223.1, 231.85)], short=[(217.0, 220.25), (223.1, 231.85)], pz=227.35,
                   cx={4: 920, 6: 950, 8: 800, 9: 860},
                   subs=[(213.6, 215.2, "Ó, o negócio|é o seguinte:", 1), (215.25, 217.0, "você quer comprar,|você fala quanto.", 1),
                         (217.05, 218.65, "Se você não quiser,|você rala o pé.", 1), (218.7, 220.25, "E se você voltar,|eu vou matar você, mano.", 1),
                         (223.2, 224.75, "Isso foi uma ameaça?", 0), (224.8, 226.6, "Foi.", 1), (227.2, 228.95, "Nossa, que doce|e delicado!", 0),
                         (229.0, 231.8, "Parecia que tava|acariciando um animal.", 0)],
                   hooks=["foi ameaçado|e achou fofo", "a ameaça mais|carinhosa do RP", "como responder|uma ameaça com classe"]),
    "pix": dict(p=[(237.4, 238.65), (240.2, 244.5), (245.0, 250.5)], pz=246.05,
                cx={5: 960, 7: 960},
                subs=[(237.45, 238.65, "Dá pra abrir aí?", 0), (240.25, 242.1, "Só se você for comprar.|Primeiro o Pix.", 1), (242.15, 244.5, "É… vou comprar todos!", 0),
                      (245.05, 246.0, "Já falei!", 0), (246.1, 248.5, "Você parece que tem|problema de audição,", 0), (248.55, 250.45, "não escuta o que|o cara quer falar!", 0)],
                hooks=["primeiro o Pix,|depois a conversa", "até no RP|só funciona com Pix", "o vendedor que não|escuta o cliente"]),
    "vendedor": dict(p=[(271.35, 273.75), (278.25, 283.1), (284.15, 288.1)], pz=286.25,
                     cx={5: 900, 7: 960, 9: 900},
                     subs=[(271.4, 273.75, "Eu vendo, mas esse cara|tá de zoeira aí!", 1),
                           (278.3, 280.5, "Eu tô falando com|os dois de preto.", 1), (280.55, 283.1, "Os dois entram, o de short|vermelho fica pra fora.", 1),
                           (284.2, 286.1, "Eu não posso entrar|também, gente?", 0), (286.25, 288.1, "Não, você não, porque|você tá de zoeira aí!", 1)],
                     hooks=["todo mundo entrou,|menos ele", "foi barrado por causa|do short vermelho", "quando o segurança|não vai com a sua cara"]),
    "cruzando": dict(p=[(935.75, 944.8)], pz=942.8, cx={2: 1000},
                     subs=[(936.0, 938.6, "Onde é que vende|as coisas aqui, cara?", 0), (939.45, 942.0, "Como que você tá cruzando|o braço sem braço?", 1),
                           (942.3, 944.75, "Ô maluco, não me|interrompe não, tá?", 0)],
                     hooks=["ninguém tinha reparado|nisso até agora", "cruzou os braços…|mas que braços?", "a pergunta que ninguém|teve coragem de fazer"]),
    "medico": dict(p=[(532.0, 544.85)], pz=543.0, cx={9: 1330, 10: 900, 11: 1130},
                   subs=[(532.1, 533.9, "Mais alguém precisa|de algo aí?", 1), (534.5, 535.05, "Eu.", 0), (535.1, 536.6, "Tá sem braço, ó!", 1),
                         (536.7, 538.55, "Tem que curar|esse braço, mano.", 1), (538.6, 540.3, "Vamos pôr um braço aí, pô!", 1),
                         (540.5, 542.9, "Doutor, eu tô muito bem|com o meu braço.", 0), (543.0, 544.85, "A ajuda que eu|preciso é outra.", 0)],
                   hooks=["o médico quis curar|o braço que ele não tem", "foi no hospital,|mas não era pelo braço", "tá sem braço,|mas tá tudo bem"]),
    "cone": dict(p=[(1289.5, 1300.95)], pz=1298.5, cx={8: 900, 9: 880, 10: 1130},
                 subs=[(1289.6, 1291.45, "Fica o mês inteiro|plantado nessa favela", 0), (1291.5, 1293.35, "igual um cone", 0),
                       (1293.4, 1296.2, "e ainda apanha pra um cara|de um braço só!", 0), (1296.7, 1298.4, "Cê matou tudo isso aí|com um braço só?", 1),
                       (1298.5, 1299.35, "Um braço só.", 0), (1299.4, 1300.9, "Fiz esse cara de trouxa!", 0)],
                 hooks=["subestimaram o cara|de um braço só", "perderam pra um cara|de um braço só", "um braço só|e zero humildade"]),
    "amigo": dict(p=[(1313.95, 1315.75), (1320.25, 1333.3)], pz=1330.75, cx={2: 900, 4: 1050, 6: 960, 7: 800, 8: 1080},
                  subs=[(1314.0, 1315.75, "Ah, agora você|quer pedir desculpa?", 0), (1320.3, 1321.5, "Covarde!", 0), (1321.55, 1323.9, "Sustenta o que|você fala, rapaz!", 0),
                        (1324.0, 1326.5, "Conversinha mole…|Eu odeio cara frouxo!", 0), (1326.75, 1328.7, "Antes morrer|como um homem", 0),
                        (1328.75, 1331.05, "do que viver como uma…", 0), (1331.1, 1332.5, "uma… uma…", 0), (1332.55, 1333.3, "…LHAMA!", 0)],
                  hooks=["foi dar lição de moral|e esqueceu a frase", "a frase de efeito|deu muito errado", "quase foi um|discurso bonito"]),
    "dm": dict(p=[(1457.75, 1465.7), (1469.35, 1474.1)], pz=1470.6, wide=True, cx={5: 960, 28: 960, 29: 960},
               subs=[(1457.9, 1460.3, "Oxe, colou um ADM|aqui do meu lado!", 0), (1461.6, 1463.6, "Opa, ADM! Tudo bem?", 0),
                     (1463.75, 1465.7, "Deixa eu meter bala|em todo mundo…", 0), (1469.7, 1471.65, "“você foi kickado da cidade:|SEM MOTIVO”", 1)],
               hooks=["o ADM apareceu|na pior hora", "foi dar oi pro ADM|e se arrependeu", "expulso da cidade|sem motivo nenhum"]),
    "mao": dict(p=[(373.6, 375.45), (376.75, 380.2), (382.65, 388.35)], pz=385.05, cx={6: 700, 10: 900, 11: 1000, 12: 860, 13: 1180},
                subs=[(373.7, 375.4, "Não tem mão!", 0), (376.8, 377.9, "Otário!", 0), (377.95, 379.1, "Não tem mão, cara!", 0),
                      (379.15, 380.2, "Você não tem braço!", 1), (382.7, 384.9, "Não tem um braço e tá|falando da minha mão?", 1), (385.0, 386.2, "É, pelo menos|eu sou raiz:", 0),
                      (386.25, 388.3, "eu assumi perder|tudo de uma vez!", 0)],
                hooks=["ele não tem braço,|mas quis zoar o outro", "o sujo falando|do mal lavado", "briga de quem|perdeu mais"]),
}
# хвост: Паулиньо сам говорит про Vibe City (без своего кода); src — картинка
T = {
    "T1": dict(p=[(56.45, 60.95)], subs=[(56.5, 58.55, "Eu tô vivendo várias histórias|aqui no meu celular,", 0), (58.6, 60.95, "jogando Vibe City,|um jogo RP mobile!", 0)], cx={1: 960, 2: 860, 3: 960, 4: 900}),
    "T3": dict(p=[(128.4, 133.6)], subs=[(128.5, 130.65, "E isso é só uma parte do que|dá pra fazer no Vibe City!", 0), (130.7, 131.85, "Vocês podem explorar|o mundo aberto,", 0),
                                          (131.9, 133.6, "entrar em facções,|criar negócio…", 0)], cx={41: 900, 42: 860, 43: 960, 44: 960, 45: 900}),
    "T4": dict(p=[(99.95, 102.95)], game=True, subs=[(100.0, 101.75, "E todo mundo que vocês|encontram aqui", 0), (101.8, 102.95, "é jogador real!", 0)]),
    "T2": dict(p=[(145.1, 148.2)], game=True, face=False, subs=[(145.15, 146.65, "Então já baixa|o Vibe City de graça", 0), (146.7, 148.2, "pelo Google Play|ou App Store!", 0)]),
}
# C — история: его голос + его же запись игры; вебка возвращается вставкой
C_P = [(61.25, 67.95), (105.4, 110.95), (111.3, 113.95), (114.45, 117.2), (118.4, 119.6), (125.05, 127.95)]
C_SUB = [(61.3, 62.55, "Hoje eu resolvi|subir de nível:", 0), (62.6, 63.9, "vou montar minha|própria gangue", 0), (63.95, 65.85, "e vou pra uma missão|muito maior:", 0),
         (65.95, 67.95, "INVADIR A BASE MILITAR!", 2), (105.45, 107.45, "Chegou a hora de testar|nossa gangue, turma!", 0), (107.5, 108.95, "Nosso objetivo é|invadir a base militar", 0),
         (109.0, 110.95, "e sair de lá com o|máximo de metal possível.", 0), (111.35, 112.8, "Só que não é|tão simples assim:", 0), (112.85, 113.95, "tem que passar|pela barreira,", 0),
         (114.5, 115.95, "entrar na base,|carregar os materiais", 0), (116.0, 117.2, "e levar até a van.", 0), (118.45, 119.6, "Ó, rolou troca de tiro!", 2),
         (125.1, 127.95, "Quero ver quem consegue|sair dessa missão com tudo!", 0)]
C_HOOK = ["minha gangue foi invadir|a base militar", "primeiro dia da gangue:|a base militar", "entrar é fácil,|o difícil é sair com tudo", "a missão mais arriscada|do Vibe City"]
C_CX = {4: 900, 5: 960, 6: 960, 7: 1000, 8: 960}
BASE = (4.4, 7.9)                                    # «всё ради» — запас

# настоящая игра Vibe City с телефона (2340×1080): чистые отрезки
GAME = [("gang_1st_mission", 303, 344), ("gang_1st_mission", 346, 479), ("gang_1st_mission", 575, 604), ("gang_1st_mission", 666, 699),
        ("police_car_chase", 46, 109), ("police_car_chase", 111, 177), ("police_car_chase", 186, 244), ("1st_car_roadrage", 46, 109),
        ("house_robbery_gone_wrong", 133, 199), ("randome_1", 97, 139), ("ride_along_shootout", 10, 41), ("ride_along_shootout", 43, 81)]
GHOSP = ("house_robbery_gone_wrong", 247, 279)       # больница — к сценам в больнице
MUS = [ROOT / "downloads/matryoshka/music_funny" / n for n in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3")]
MUS_C = [ROOT / "downloads/yt_music_fix_1119/noCID" / n for n in ("trap_591318.mp3", "drill_438398.mp3", "phonk_633169.mp3", "trap_512482.mp3")]


# ---------------- графика ----------------
def plate_frames(style: int) -> list[Image.Image]:
    """Плашка кода: тёмное стекло «VIBE CITY» + оранжевый блок «CÓDIGO VEMVIBE»; цикл 3,5 с: проблеск и лёгкий пульс."""
    s = 2
    h = 92 * s
    f1, f2, f3 = X.font(X.F_BLACK, 34 * s), X.font(X.F_XB, 21 * s), X.font(X.F_BLACK_I, 58 * s)
    grads = [((255, 176, 66), (255, 122, 20), (235, 84, 0)), ((255, 226, 90), (255, 190, 0), (240, 146, 0))]
    g0 = grads[style]
    ink = (28, 12, 0)
    lw = int(X.tw("VIBE CITY", f1) + 56 * s)
    rw = int(X.tw("CÓDIGO", f2, 2 * s) + X.tw(CODE, f3) + 84 * s)
    w, sk, r = lw + rw, 22 * s, 22 * s
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    gm = Image.new("L", (w, h), 0)
    ImageDraw.Draw(gm).polygon([(lw + sk // 2, 0), (w, 0), (w, h), (lw - sk // 2, h)], fill=255)
    gm = ImageChops.multiply(gm, mask)

    def base(shine):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        im.paste(X.vgrad(w, h, [(0, (58, 52, 58, 246)), (0.5, (28, 24, 30, 246)), (1, (12, 10, 14, 250))]), (0, 0), ImageChops.subtract(mask, gm))
        im.paste(X.vgrad(w, h, [(0, g0[0] + (255,)), (0.45, g0[1] + (255,)), (1, g0[2] + (255,))]), (0, 0), gm)
        hl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(hl).rounded_rectangle((3 * s, 3 * s, w - 3 * s, h * 0.46), r - 3 * s, fill=(255, 255, 255, 40))
        hl.putalpha(ImageChops.multiply(hl.getchannel("A"), mask))
        im.alpha_composite(hl)
        if shine is not None:
            sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sh)
            cx = lw - 40 * s + shine * (rw + 80 * s)
            for wd, al in ((32 * s, 80), (16 * s, 130)):
                sd.polygon([(cx - wd + sk, 0), (cx + wd + sk, 0), (cx + wd - sk, h), (cx - wd - sk, h)], fill=(255, 255, 255, al))
            sh = sh.filter(ImageFilter.GaussianBlur(3 * s))
            sh.putalpha(ImageChops.multiply(sh.getchannel("A"), gm))
            im.alpha_composite(sh)
        ed = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(ed).rounded_rectangle((0, 0, w - 1, h - 1), r, outline=(255, 255, 255, 60), width=2 * s)
        im.alpha_composite(ed)
        d = ImageDraw.Draw(im)
        d.text(((lw - sk // 4) / 2, h / 2), "VIBE CITY", font=f1, fill=(255, 255, 255, 255), anchor="mm")
        x = lw + sk // 2 + 14 * s
        X.text_tracked(d, (x, h / 2 + 2 * s), "CÓDIGO", f2, ink + (235,), 2 * s, anchor_center=False)
        x += X.tw("CÓDIGO", f2, 2 * s) + 16 * s
        d.text((x, h / 2), CODE, font=f3, fill=ink + (255,), anchor="lm")
        return X.pad(im, 26 * s)
    out, plain = [], None
    n = 105
    for k in range(n):
        t = (k - 24) / 20
        sh = t if 0 <= t <= 1 else None
        if sh is None and plain is None:
            plain = X.down(X.shadow(base(None), dy=5 * s, blur=9 * s, alpha=0.6))
        b = plain if sh is None else X.down(X.shadow(base(sh), dy=5 * s, blur=9 * s, alpha=0.6))
        p = 1 + 0.045 * math.sin(math.pi * (k - 20) / 14) if 20 <= k <= 34 else 1.0
        cv = (int(plain.width * 1.06) // 2 * 2, int(plain.height * 1.06) // 2 * 2) if plain else None
        out.append(X._scaled(b, p, 1.0, cv) if cv else b)
    return out


def plate_mov(style: int) -> tuple[Path, int, int]:
    d = WK / "gfx" / f"plate{style}.mov"
    m = d.with_suffix(".json")
    if not m.exists():
        fr = plate_frames(style)
        w, h = fr[-1].size
        d.parent.mkdir(parents=True, exist_ok=True)
        tmp = d.with_name(f"{d.stem}.{os.getpid()}.{time.time_ns()}.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", "30", "-i", "-", "-c:v", "qtrle", "-pix_fmt", "argb", str(tmp)],
                       input=b"".join(f.tobytes() for f in fr), check=True)
        os.replace(tmp, d)
        m.write_text(json.dumps([w, h]))
    w, h = json.loads(m.read_text())
    return d, w, h


@functools.lru_cache(maxsize=None)
def text_png(lines: tuple[str, ...], cols: tuple, px: int, cy: int, maxw: int, stroke: int) -> tuple[str, int, int]:
    """Строки ровно по центру, блок вокруг cy: TikTok Sans Black, обводка + мягкая тень."""
    ims = X.text_block(list(zip(lines, cols)), px, stroke=stroke, maxw=maxw)
    f = X.font(X.F_BLACK, px * X.SS)
    k = min(1.0, maxw * X.SS / max(X.tw(t, f) for t in lines))
    step = round(px * max(k, 34 / px) * 1.16)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i, a in enumerate(ims):
        im.alpha_composite(a, ((W - a.width) // 2, round(cy + (i - (len(ims) - 1) / 2) * step - a.height / 2)))
    core = im.copy()                                                  # зона — по самим буквам, без мягкой тени
    core.putalpha(im.getchannel("A").point(lambda v: v if v > 200 else 0))
    if cy < 300 and core.getbbox()[1] < 200:                          # хук с «Ã» в первой строке: опускаем ровно до зоны
        return text_png(lines, cols, px, cy + 200 - core.getbbox()[1], maxw, stroke)
    if bad := check_overlay(core):
        raise RuntimeError(f"{lines}: вне безопасной зоны {bad}")
    b = im.getbbox()
    p = WK / "gfx" / ("t_" + hashlib.md5(repr((lines, cols, px, cy, maxw, stroke)).encode()).hexdigest()[:14] + ".png")
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        tmp = p.with_name(f"{p.stem}.{os.getpid()}.{time.time_ns()}.png")
        im.crop(b).save(tmp, compress_level=1)
        os.replace(tmp, p)
    return str(p), b[0], b[1]


# ---------------- план ----------------
def even(v: float) -> int:
    return int(round(v)) // 2 * 2


def shots(sc: str, pieces: list, ratio: float, cx: dict, z: float, pz: float | None) -> list[dict]:
    """Куски → планы исходника с окном на каждый; края кусков прилипают к склейкам (без мелькания чужого плана)."""
    m = SEGS[sc]
    t0, segs = m["t0"], m["segs"]
    out = []
    for a, b in pieces:
        fa, fb = round((a - t0) * FPS), round((b - t0) * FPS)
        for s0, s1, *_ in segs:
            if s0 < fb <= s0 + 6 and s0 > fa:
                fb = s0
            if s1 - 6 <= fa < s1 and s1 < fb:
                fa = s1
        for i, (s0, s1, fc, _, *lg) in enumerate(segs):
            x0, x1 = max(fa, s0), min(fb, s1)
            if x1 <= x0:
                continue
            parts = [(x0, x1, z)]
            if pz is not None:
                q = round((pz - t0) * FPS)
                if x0 + 8 < q < x1 - 12:
                    parts = [(x0, q, z), (q, x1, z * 1.16)]           # один наезд на панчлайн, держим до конца плана
                elif q <= x0 + 8 and x0 <= q + 4 and x1 - x0 >= 15:
                    parts = [(x0, x1, z * 1.12)]
            for p0, p1, zz in parts:
                t = t0 + p0 / FPS
                top = 860 if sc == "municao" and 178.1 < t < 184.47 else 1080      # подпись монтажёра снизу слева — за кадр
                ch = min(1080 / zz, top)
                cw = ch * ratio
                if cw > 1920:
                    cw, ch = 1920, 1920 / ratio
                if fc and sc != "ad":
                    x, y = 0, 0
                else:
                    x, y = min(max(cx.get(i, 960) - cw / 2, 0), 1920 - cw), (1080 - ch) * 0.3 if top == 1080 else 0
                out.append(dict(src=str(PX / f"{sc}.mp4"), f=p0, n=p1 - p0, crop=(even(x), even(y), even(cw), even(ch)), t=t,
                                logo=bool(lg and lg[0])))
                if sc == "ad":
                    ad_fix(out[-1], i, ratio)
    return out


def ad_fix(s: dict, i: int, ratio: float) -> None:
    """Рекламная часть: логотип и титр — целиком, QR справа — всегда за кадром."""
    x, y, cw, ch = s["crop"]
    need = {2: 1170, 8: 1300, 49: 1170}.get(i, 0)
    if cw < need:                                                    # не влезает в окно → мельче, края дотягиваем зеркалом (фон там и так размыт)
        s["crop"], s["fit"] = (even(960 - need / 2), 0, need, 1080), True
    elif need:                                                       # влезает, но окно стояло не по центру: логотип срезало справа
        s["crop"] = (even(960 - cw / 2), y, cw, ch)
    elif s["t"] > 68.4 and x + cw > 1712:                            # QR с 68,5 с: x 1726–1903
        if cw > 1700:
            ch, cw = 1700 / cw * ch, 1700
        s["crop"] = (even(min(x, 1712 - cw)), y, even(cw), even(ch))
    if i in (6, 7) and ratio < 1.3:                                  # 6 — обрезанный титр с полосами → его же фургон в пустыне
        cw, ch = 1080 * min(ratio, 1.1), 1080 * min(ratio, 1.1) / ratio
        s["crop"], s["face"] = (even(1075 - cw / 2), even((1080 - ch) * 0.6), even(cw), even(ch)), i == 7
        if i == 6:
            s["f"] = round((126.95 - 52) * FPS)


def vf(s: dict, wh: int, flags: str = "lanczos") -> str:
    x, y, cw, ch = s["crop"]
    dl = "delogo=x=868:y=8:w=192:h=84," if s["logo"] else ""
    if s.get("fit"):
        h = even(ch * W / cw)
        b = (wh - h) // 4 * 2
        return f"crop={cw}:{ch}:{x}:{y},scale={W}:{h}:flags={flags},format=yuv420p,pad={W}:{wh}:0:{b},fillborders=top={b}:bottom={wh - h - b}:mode=mirror"
    return f"{dl}crop={cw}:{ch}:{x}:{y},scale={W}:{wh}:flags={flags}"


def game_shots(game: tuple, off: float, n: int, ratio: float, z: float = 1.0, tail: bool = False) -> dict:
    """Настоящая игра: окно посередине, без карты и кнопок по краям."""
    ch = (830 if tail else 1000) / z                               # хвост: без спидометра под субтитрами
    cw = ch * ratio
    if cw > 1330:
        cw, ch = 1330, 1330 / ratio
    return dict(src=str(GM / f"{game[0]}.mp4"), f=round((game[1] + off) * FPS), n=n, crop=(even(1170 - cw / 2), even(40 if tail else (1080 - ch) * 0.62), even(cw), even(ch)), t=None, logo=False)


def plan(v: dict) -> dict:
    lay = v["lay"]
    wh = {"A": v.get("wh", 1080), "B": 660, "C": v.get("wh", 1080)}[lay]
    ratio = W / wh
    sh, subs, aud, n = [], [], [], 0

    def tline(pieces, ss, src_sh):
        """Субтитры и голос по итоговым кускам (после прилипания к склейкам)."""
        nonlocal n
        cur = n
        for s in src_sh:
            t0, t1 = s["t"], s["t"] + s["n"] / FPS
            if aud and abs(aud[-1][1] - t0) < 0.02 and aud[-1][2] + round((aud[-1][1] - aud[-1][0]) * FPS) == cur:
                aud[-1][1] = t1
            else:
                aud.append([t0, t1, cur])
            for i, (a, b, tx, who) in enumerate(ss):
                x0, x1 = max(a, t0), min(b, t1)
                if x1 - x0 > 0.03:
                    f0, f1 = cur + round((x0 - t0) * FPS), cur + round((x1 - t0) * FPS)
                    if subs and subs[-1][2] == tx and subs[-1][1] >= f0 - 1:
                        subs[-1][1] = f1
                    else:
                        subs.append([f0, f1, tx, who])
            cur += s["n"]
        n = cur

    if lay == "C":
        cp = [C_P, C_P[1:], C_P[:2] + C_P[3:]][v.get("ver", 0)]
        a = shots("ad", cp, ratio, C_CX, v["z"], None)
        for s in a:
            if 80 < s["t"] < 128.3:                                   # запись игры: окно между вебкой и QR
                cw = min(1080 / v["z"], 1180) * (ratio if ratio < 1.06 else 1.0)
                ch = cw / ratio
                s["crop"] = (even(1075 - cw / 2), even((1080 - ch) * 0.6), even(cw), even(ch))
                s["face"] = True
        tline(cp, C_SUB, a)
        joke, parts = None, [a]
    else:
        sc = S[v["sc"]]
        ps = sc.get("short", sc["p"]) if v.get("short") else sc["p"]
        a = shots(v["sc"], ps, ratio, sc["cx"], v["z"], sc["pz"] if v.get("pz", 1) else None)
        tline(ps, sc["subs"], a)
        joke = n
        t = T[v["tail"]]
        if t.get("game"):
            k = round((t["p"][0][1] - t["p"][0][0]) * FPS)
            b = [dict(game_shots(GAME[v["tg"][0]], v["tg"][1], k, ratio, tail=True), t=t["p"][0][0], face=t.get("face", True))]
        else:
            b = shots("ad", t["p"], ratio, t["cx"], 1.0, None)
        tline(t["p"], t["subs"], b)
        parts = [a, b]
    # подписи не короче 0,4 с и без наезда друг на друга
    for i, s in enumerate(subs):
        lim = subs[i + 1][0] if i + 1 < len(subs) else n
        s[1] = min(max(s[1], s[0] + 12), lim)
    return dict(sh=[x for q in parts for x in q], parts=parts, subs=[s for s in subs if s[1] > s[0]], aud=aud, joke=joke, n=n, wh=wh)


def geom(v: dict) -> dict:
    """Все y: хук, окно, плашка, субтитры."""
    if v["lay"] == "B":
        return dict(hook=278, win=374, plate=1192 + v["dy"], sub=1038)
    wh = v.get("wh", 1080)
    if v.get("bot") and wh <= 980:                                   # плашка под окном
        y = 374
        return dict(hook=278, win=y, plate=y + wh + 66, sub=y + wh - 104)
    y = 456
    return dict(hook=275, win=y, plate=400, sub=min(y + wh - 104, 1462))


# ---------------- звук ----------------
def audio(v: dict, pl: dict, dest: Path) -> None:
    n = round(pl["n"] * R.SR / FPS)
    mix = np.zeros((n, 2), np.float32)
    act = np.zeros(n, np.float32)
    for a, b, f0 in pl["aud"]:
        s = R.load_audio(VOICE, a, b - a)
        if v.get("sc") == "mao" and a < 380.3 < b + .2:                # грубое слово — за кадром
            s[int((380.2 - a) * R.SR):] = 0
        e = int(0.012 * R.SR)
        s[:e] *= np.linspace(0, 1, e)[:, None]
        s[-e:] *= np.linspace(1, 0, e)[:, None]
        i = round(f0 * R.SR / FPS)
        k = min(len(s), n - i)
        mix[i:i + k] += s[:k]
    # ровняем голоса: тихие реплики подтягиваем (медленная огибающая), паузы не трогаем
    mono = np.abs(mix).max(1)
    hop = R.SR // 100
    m = len(mono) // hop
    rms = np.sqrt((mono[:m * hop].reshape(m, hop) ** 2).mean(1) + 1e-12)
    ker = np.hanning(81)
    env = np.sqrt(np.convolve(rms ** 2, ker / ker.sum(), "same") + 1e-12)
    on = env > 0.012
    g = np.where(on, np.clip(0.11 / env, 0.5, 3.2), np.nan)
    if on.any():
        idx = np.arange(m)
        g = np.interp(idx, idx[on], g[on])
        g = np.convolve(np.pad(g, 15, "edge"), np.ones(31) / 31, "valid")
        mix *= np.interp(np.arange(n), np.arange(m) * hop, g)[:, None].astype(np.float32)
        act = np.interp(np.arange(n), np.arange(m) * hop, np.convolve(on.astype(float), np.ones(25) / 25, "same")).astype(np.float32)
    mix *= 10 ** ((-15.0 - R.lufs(mix)) / 20)
    mus = (MUS_C if v["lay"] == "C" else MUS)[v["mus"]]
    mu = R.load_audio(mus, max(0.0, R.music_ss(mus) + v.get("mo", 0.0)), n / R.SR)[:n]
    mu *= 10 ** (((-28.0 if v["lay"] == "C" else -30.0) - R.lufs(mu)) / 20)
    mu *= (1 + 0.8 * (1 - np.clip(act, 0, 1)))[:, None]                # в паузах речи музыка чуть громче
    if pl["joke"]:                                                       # переход к хвосту
        i = pl["joke"] * R.SR // FPS
        sw = R.load_audio(R.WHOOSH[v["mus"] % 2], 0.0, 0.8)
        sw *= 10 ** ((-24.0 - R.loud_db(sw)) / 20)
        j = max(0, i - int(0.18 * R.SR))
        k = min(len(sw), n - j)
        mix[j:j + k] += sw[:k]
    mix += mu
    fo = int(0.25 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
_BL: dict = {}
_BG = threading.Lock()


def bake(q: list[dict], wh: int, lay: str) -> tuple[Path, np.ndarray]:
    """Окно сцены (или хвоста) один раз: планы → кропы → склейка; каждый кадр сверен с исходником. → (файл, мелкие серые кадры)."""
    key = hashlib.md5(json.dumps([q, wh, lay == "B"], sort_keys=True).encode()).hexdigest()[:14]
    with _BG:
        lk = _BL.setdefault(key, threading.Lock())
    from core.farm_node import local_dir
    dd = local_dir(WK / "bake")
    d, npy = dd / f"{key}.mp4", dd / f"{key}.npy"
    with lk:
        if npy.exists() and d.exists():
            return d, _npy(str(npy))
        dd.mkdir(parents=True, exist_ok=True)
        ins, fc, k = [], [], 0
        for i, s in enumerate(q):
            crop = vf(s, wh)
            ins += ["-threads", "2", "-ss", f"{max(0.0, (s['f'] - 0.25) / FPS):.4f}", "-t", f"{s['n'] / FPS + 0.2:.3f}", "-i", s["src"]]
            base = f"[{k}:v]setpts=PTS-STARTPTS,trim=end_frame={s['n']},"
            if s.get("face"):                                            # вебка из той же секунды — вставкой слева сверху
                if s["src"].endswith("ad.mp4"):
                    fc.append(f"{base}split[a{i}][b{i}];[a{i}]{crop}[c{i}]")
                else:
                    fc.append(f"{base}{crop}[c{i}]")
                    k += 1
                    ins += ["-ss", f"{max(0.0, s['t'] - 52 - 0.25 / FPS):.4f}", "-t", f"{s['n'] / FPS + 0.2:.3f}", "-i", str(PX / "ad.mp4")]
                    fc.append(f"[{k}:v]setpts=PTS-STARTPTS,trim=end_frame={s['n']}[b{i}]")
                fc.append(f"[b{i}]crop=372:356:36:24,scale={340 if lay != 'B' else 260}:-2:flags=lanczos,pad=iw+8:ih+8:4:4:white[d{i}];"
                          f"[c{i}][d{i}]overlay=36:36,setsar=1,format=yuv420p[s{i}]")
            else:
                fc.append(f"{base}{crop},setsar=1,format=yuv420p[s{i}]")
            k += 1
        fc.append("".join(f"[s{i}]" for i in range(len(q))) + (f"concat=n={len(q)}:v=1:a=0," if len(q) > 1 else "") + "settb=1/30,setpts=N[win]")
        n = sum(x["n"] for x in q)
        tmp = dd / f"{key}.{os.getpid()}.mp4"
        from core.gpu_slots import gpu_slot
        with gpu_slot():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[win]", "-frames:v", str(n), "-r", "30",
                                "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-g", "60", str(tmp)], capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise RuntimeError("заготовка: " + r.stderr[-700:])
        a, b = even(wh * 0.16), even(wh * 0.62)
        out = _gray(["-i", str(tmp), "-vf", f"crop=540:{b - a}:520:{a},scale=60:40:flags=area"])
        ref = np.concatenate([_ref(x["src"], x["f"], x["n"], vf(x, wh, "area"), a, b) for x in q])
        if len(out) != n or len(ref) != n:
            raise RuntimeError(f"заготовка: кадров {len(out)}/{len(ref)} из {n}")
        df = diff(out, ref)
        if (df > 7).any():
            raise RuntimeError(f"заготовка не совпала с исходником: {int((df > 7).sum())} кадров с {int(np.argmax(df > 7))}")
        os.replace(tmp, d)
        np.save(npy.with_suffix(f".{os.getpid()}.npy"), ref)
        os.replace(npy.with_suffix(f".{os.getpid()}.npy"), npy)
        return d, _npy(str(npy))


@functools.lru_cache(maxsize=None)
def _npy(p: str) -> np.ndarray:
    return np.load(p)


def diff(o: np.ndarray, r: np.ndarray) -> np.ndarray:
    return np.abs((o - o.mean((1, 2), keepdims=True)) - (r - r.mean((1, 2), keepdims=True))).mean((1, 2))


def render(v: dict, dest: Path) -> dict:
    pl, g = plan(v), geom(v)
    keep = WK / "keep"
    keep.mkdir(parents=True, exist_ok=True)
    wav = keep / f"{dest.stem}.wav"
    audio(v, pl, wav)
    ins, fc, k = [], [], 0
    wh = pl["wh"]
    for q in pl["parts"]:                                                # окно: сцена и хвост — готовые заготовки
        ins += ["-c:v", "h264_cuvid", "-i", str(bake(q, wh, v["lay"])[0])]
        fc.append(f"[{k}:v]trim=end_frame={sum(x['n'] for x in q)},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[s{k}]")
        k += 1
    fc.append("".join(f"[s{i}]" for i in range(k)) + (f"concat=n={k}:v=1:a=0," if k > 1 else "") + "settb=1/30,setpts=N[win]")
    if v["lay"] == "B":
        gs = game_shots(GHOSP if v["gm"][0] == "H" else GAME[v["gm"][0]], v["gm"][1], pl["n"], W / (H - g["win"] - wh), v.get("gz", 1.0))
        gi = G.gpu_input(Path(gs["src"]), crop=gs["crop"], resize=(W, H - g["win"] - wh))      # распаковка, кроп и масштаб — в видеокарте
        ins += [*gi[:-2], "-ss", f"{(gs['f'] - 0.25) / FPS:.4f}", "-t", f"{pl['n'] / FPS + 0.3:.3f}", *gi[-2:]]
        fc.append(f"[{k}:v]setpts=PTS-STARTPTS,trim=end_frame={pl['n']},"
                  f"setsar=1,format=yuv420p,settb=1/30,setpts=N[gm];[win][gm]vstack=2,pad={W}:{H}:0:{g['win']}:black[bg]")
        k += 1
    else:
        fc.append(f"[win]pad={W}:{H}:0:{g['win']}:black[bg]")
    cur = "bg"
    hook = (S[v["sc"]]["hooks"] if v["lay"] != "C" else C_HOOK)[v["hook"]].split("|")
    lay = [(text_png(tuple(hook), (WHITE, v["hc"]), 64, g["hook"], 790, 5), 0, pl["n"])]
    for a, b, tx, who in pl["subs"]:
        ln = tuple(tx.split("|"))
        lay.append((text_png(ln, ((WHITE, YEL, ORA)[who],) * len(ln), 58 if who != 2 else 66, g["sub"], 780, 6), a, b))
    for j, ((png, x, y), a, b) in enumerate(lay):
        ins += ["-i", png]
        yy = f"{y}+12*max(0\\,1-(n-{a})/3)" if a else str(y)
        fc.append(f"[{cur}][{k}:v]overlay={x}:'{yy}':enable='between(n,{a},{b - 1})'[t{j}]")
        cur, k = f"t{j}", k + 1
    mov, pw, ph = plate_mov(v["pst"])
    ins += ["-stream_loop", "-1", "-i", str(mov), "-i", str(wav)]
    fc.append(f"[{cur}][{k}:v]overlay={(W - pw) // 2}:{g['plate'] - ph // 2}:shortest=1,trim=end_frame={pl['n']},format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{k + 1}:a", "-frames:v",
                            str(pl["n"]), "-r", "30", *G.NVENC, *R.LOUD, "-t", f"{pl['n'] / FPS:.3f}", *G.CLEAN, str(tmp)], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError(r.stderr[-900:])
    tmp.replace(dest)
    return dict(sec=round(pl["n"] / FPS, 2), shots=len(pl["sh"]))


# ---------------- проверка готового ----------------
def _gray(args: list) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "3", *args, "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 40, 60).astype(np.float32)


def _ref(src: str, f: int, n: int, flt: str, a: int, b: int) -> np.ndarray:
    return _gray(["-ss", f"{max(0.0, (f - 0.25) / FPS):.4f}", "-t", f"{n / FPS + 0.2:.3f}", "-i", src, "-vf",
                  f"trim=end_frame={n},{flt},crop=540:{b - a}:520:{a},scale=60:40:flags=area"])


def verify(v: dict, f: Path) -> None:
    """Каждый кадр окна = кадр исходника по плану; пустые кадры, громкость."""
    pl, g = plan(v), geom(v)
    a, b = even(pl["wh"] * 0.16), even(pl["wh"] * 0.62)
    fd = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-c:v", "h264_cuvid", "-i", str(f), "-filter_complex",
                         f"[0:v]split[x][y];[x]crop=540:{b - a}:520:{g['win'] + a},scale=60:40:flags=area,format=gray,format=rgb24,pad=60:96[u];"
                         "[y]scale=54:96,format=rgb24[w];[u][w]hstack[o];[0:a]ebur128[s]", "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                         "-map", "[s]", "-f", "null", "-"], capture_output=True)
    raw = np.frombuffer(fd.stdout, np.uint8).reshape(-1, 96, 114, 3)
    out = raw[:, :40, :60, 0].astype(np.float32)
    if len(out) != pl["n"]:
        raise RuntimeError(f"кадров {len(out)} из {pl['n']}")
    ref = np.concatenate([bake(q, pl["wh"], v["lay"])[1] for q in pl["parts"]])
    if len(ref) != len(out):
        raise RuntimeError(f"план {len(ref)} кадров, ролик {len(out)}")
    d = diff(out, ref)
    if (d > 7).any():
        raise RuntimeError(f"не совпало с исходником: {int((d > 7).sum())} кадров с {int(np.argmax(d > 7))}, макс {d.max():.1f}")
    dr = np.abs(np.diff(ref, axis=0)).mean((1, 2))
    bad = [x for x in G.bad_frames_arr(raw[:, :, 60:]) if not (0 < x <= len(dr) and dr[max(0, x - 2):x + 2].min() < 0.5)]     # повтор самой записи — не брак
    if bad:
        raise RuntimeError(f"плохие кадры {bad[:6]}")
    r = fd.stderr.decode("utf-8", "replace")
    lu = float(r[r.rindex("I:") + 2:].split("LUFS")[0])
    if not -17 <= lu <= -12:
        raise RuntimeError(f"громкость {lu}")


TESTS = {
    1: dict(lay="A", sc="cruzando", hook=0, wh=1080, z=1.0, tail="T1", mus=0, pst=0, hc=YEL),
    2: dict(lay="A", sc="medico", hook=0, wh=972, z=1.0, bot=1, tail="T4", tg=(1, 20.0), mus=1, pst=1, hc=ORA),
    3: dict(lay="B", sc="carona", hook=0, z=1.0, dy=0, gm=(1, 40.0), tail="T1", mus=2, pst=0, hc=YEL),
    4: dict(lay="A", sc="amigo", hook=0, wh=1080, z=1.0, tail="T3", mus=0, pst=0, hc=YEL),
    5: dict(lay="B", sc="dm", hook=0, z=1.0, dy=0, gm=(4, 5.0), tail="T3", mus=1, pst=1, hc=ORA),
    6: dict(lay="C", hook=0, wh=1080, z=1.0, mus=0, pst=0, hc=YEL),
    7: dict(lay="A", sc="municao", hook=0, wh=1080, z=1.0, tail="T2", tg=(4, 10.0), mus=2, pst=1, hc=ORA),
    8: dict(lay="A", sc="palavras", hook=0, wh=900, z=1.0, bot=1, tail="T1", mus=1, pst=0, hc=YEL),
    9: dict(lay="A", sc="ameaca", hook=0, wh=1080, z=1.0, tail="T1", mus=0, pst=0, hc=YEL),
    10: dict(lay="B", sc="mao", hook=0, z=1.0, dy=0, gm=("H", 1.0), tail="T1", mus=2, pst=0, hc=YEL),
    11: dict(lay="A", sc="cone", hook=0, wh=972, z=1.0, tail="T4", tg=(6, 10.0), mus=1, pst=0, hc=YEL),
    12: dict(lay="A", sc="vendedor", hook=0, wh=900, z=1.0, tail="T1", mus=0, pst=1, hc=ORA),
    13: dict(lay="B", sc="pix", hook=0, z=1.0, dy=0, gm=(9, 5.0), tail="T3", mus=1, pst=0, hc=YEL),
}


def rows() -> list[dict]:
    """200 разных планов: 104 окна (A), 64 с игрой снизу (B), 32 истории про базу (C)."""
    rng = np.random.default_rng(2732)
    scs = ["cruzando", "medico", "carona", "municao", "amigo", "dm", "mao", "ameaca", "cone", "vendedor", "palavras", "pix"]
    used, out = set(), []

    def off(g, need):
        return round(float(rng.uniform(0, max(0.1, g[2] - g[1] - need))), 1)

    def add(lay, i):
        for _ in range(400):
            v = dict(lay=lay, hook=int(rng.integers(3)), z=1.0, mus=int(rng.integers(3)),
                     mo=round(float(rng.uniform(0, 12)), 1), pst=int(rng.integers(2)), hc=(YEL, ORA)[int(rng.integers(2))], pz=1)
            if lay == "C":
                v.update(hook=int(rng.integers(4)), ver=i % 3, wh=[1080, 972, 900][int(rng.integers(3))], mus=int(rng.integers(4)), bot=int(rng.integers(2)))
                key = (lay, v["hook"], v["ver"], v["wh"])
            else:
                sc = scs[i % len(scs)]
                v.update(sc=sc, short=int("short" in S[sc] and rng.random() < 0.45))
                if lay == "A":
                    v.update(wh=900 if sc == "dm" else [1080, 1080, 972, 900][int(rng.integers(4))], bot=int(rng.integers(2)), tail=["T1", "T4", "T3", "T2", "T1"][int(rng.integers(5))])
                    v["z"] = {1080: 1.0, 972: 1.05, 900: 1.0}[v["wh"]]
                    if v["tail"] in ("T2", "T4"):
                        v["tg"] = [(1, 12.0), (4, 10.0), (7, 20.0), (9, 8.0), (6, 30.0), (0, 14.0)][int(rng.integers(6))]
                else:
                    v.update(dy=int(rng.integers(0, 3)) * 8, tail=["T1", "T3"][int(rng.integers(2))], gz=float(rng.choice([1.0, 1.05])))
                    g = "H" if sc in ("medico", "mao", "cruzando") and rng.random() < 0.4 else int(rng.integers(len(GAME)))
                    v["gm"] = (g, off(GHOSP if g == "H" else GAME[g], 27))
                    if (GHOSP if g == "H" else GAME[g])[2] - (GHOSP if g == "H" else GAME[g])[1] < 27 + 1:
                        continue
                key = (lay, sc, v["hook"], v["tail"])
            if key not in used:
                used.add(key)
                out.append(v)
                return
        raise SystemExit(f"не хватает разных планов: {lay} {i}")
    na = nb = nc = 0
    for q in range(N_ALL):                                            # вперемешку: на 25 роликов 13 A, 8 B, 4 C
        k = "ABABACABAABABACABABACABAC"[q % 25]
        if k == "C":
            add("C", nc)
            nc += 1
        elif k == "B":
            add("B", nb)
            nb += 1
        else:
            add("A", na)
            na += 1
    out = out
    tl, gl = iter([(1, 56.0), (3, 10.0)] * 9), iter([(5, 14.0), (7, 6.0), (1, 80.0), (1, 12.0), (7, 24.0)] * 9)
    for v in out:                                                         # мотоцикл в кустах закрывал экран листьями → езда по городу и трассе
        if v["lay"] == "A" and v.get("tail") in ("T2", "T4") and v["tg"][0] == 9:
            v["tg"] = next(tl)
        if v["lay"] == "B" and v["gm"][0] == 9:
            v["gm"] = next(gl)
    return out


def batch(jobs: int, rev: bool, upto: int, out: Path) -> int:
    from core.farm_node import Claims, Progress, local_dir
    smoke = out.name == "qa"
    cl = Claims(WK / ("claims_smoke" if smoke else "claims"))
    prog = Progress("build_2732_vibecity.py")
    for i in range(2):
        plate_mov(i)
    td = local_dir(WK / "jobs")
    td.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    pl = rows()
    idx = list(range(upto))
    made, t0 = [0], time.time()

    def one(i):
        key, dest = f"{i:04d}", out / f"2732_vibecity_{i + 1:04d}.mp4"
        if dest.exists() or not cl.take(key):
            return
        tmp, v = td / dest.name, pl[i]
        for _ in range(3):
            try:
                render(v, tmp)
                verify(v, tmp)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, v["lay"], v.get("sc"), str(e)[-240:].replace(chr(10), " "), flush=True)
        else:
            cl.drop(key)
            return
        part = dest.with_suffix(".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
        (WK / "keep" / f"{dest.stem}.wav").unlink(missing_ok=True)
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, .01)
        if made[0] % 10 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"POST-2732 Вайбсити: сборка и проверка ({rate:.0f}/мин)", len(list(cl.d.glob("*.done"))), len(idx))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, idx[::-1] if rev else idx))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def prep_voice() -> None:
    if not VOICE.exists():
        tmp = VOICE.with_name(f"voice.{os.getpid()}.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(WK / "dem/htdemucs/stream/vocals.wav"), "-ar", str(R.SR), "-c:a", "pcm_s16le", str(tmp)], check=True)
        os.replace(tmp, VOICE)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", nargs="*", type=int)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--smoke", type=int, default=0)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    prep_voice()
    if a.batch or a.smoke:
        return batch(a.jobs, a.reverse, a.smoke or N_ALL, WK / "qa" if a.smoke else ROOT / "output" / NAME)
    if a.test is not None:
        out = WK / "test"
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        for i in range(2):
            plate_mov(i)

        def one(no):
            v = TESTS[no]
            d = out / f"{ID}_{no:02d}_{v['lay']}_{v.get('sc', 'base')}.mp4"
            try:
                r = render(v, d)
                try:
                    verify(v, d)
                    r["проверка"] = "ок"
                except Exception as e:  # noqa: BLE001
                    r["проверка"] = str(e)[:200]
                return f"{d.name}: {json.dumps(r, ensure_ascii=False)}"
            except Exception as e:  # noqa: BLE001
                return f"{d.name}: ОШИБКА {str(e)[-700:]}"
        with ThreadPoolExecutor(a.jobs) as ex:
            for s in ex.map(one, a.test or list(TESTS)):
                print(s, flush=True)
        print(f"{time.time() - t0:.0f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
