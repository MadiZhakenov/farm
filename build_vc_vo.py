#!/usr/bin/env python3
"""Vibe City с озвучкой pt-BR (ТЗ 27.11): 1840 From Zero to Millionaire (PATRAO, 600+600), 1988 то же «Dia N»
(PATRAO, 250+250), 1987 Life in Vibe City (EBRABO, 250+250).

Формула vibecity/1816: озвучка «стримера» (ElevenLabs Wellerson, файлы downloads/marathon_vo/<id>.wav + слова) +
субтитры pt-BR по словам + хук сверху с первого кадра + промокод в середине + (1840/1988) финальная плашка.
Раскладка 1816 (правило юзера): чёрный 1080×1920, окно 1:1 1080×1080 (y 420–460), хук на чёрном над окном,
субтитры внизу окна; плашка промокода поверх ИДУЩЕГО видео (не стоп-кадр).
Монтаж: склейка на каждой фразе, кадр фразы — из записей по теме сценария (улица/дом/банда/ограбление/особняк/
машина/магазин/полиция), скорость 1, зум ≤ 1,15. Музыки нет (ТЗ: трендовую добавят при публикации), звук игры тихо.

  python build_vc_vo.py --test 1840            # тесты → output/_work/marathon_1128/tests/<ID>
  python build_vc_vo.py --batch 1840 --tt 600 --yt 600 --jobs 8
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (TikTok Sans Black + эмодзи + звук)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WIN = 1080
WYS = (420, 440, 460)
VO = ROOT / "downloads" / "marathon_vo"
PX16 = ROOT / "downloads" / "1816" / "proxy"
PXV = ROOT / "downloads" / "vc_vo_px"
PXC = ROOT / "downloads" / "night_1122" / "1693_proxy_v2"
WORK = ROOT / "output" / "_work" / "vc_vo"
YELLOW = (255, 224, 0)

# темы → (файл заготовки, с, по) — куски записей Vibe City (заготовки 1816 + новые полосы 30 к/с)
THEMES = {
    "street": [(PX16 / "randome_s_128_216.mp4", 0, 87), (PX16 / "gang_s_138_259.mp4", 0, 120), (PX16 / "mafia_s_79_110.mp4", 0, 30)],
    "home": [(PX16 / "home_35_108.mp4", 0, 72)],
    "gang": [(PX16 / "gang_a_258_285.mp4", 0, 26), (PX16 / "gang_b_495_541.mp4", 0, 45), (PX16 / "gang_s_138_259.mp4", 0, 120)],
    "robbery": [(PX16 / "robbery_52_96.mp4", 0, 43)],
    "mafia": [(PX16 / "mafia_2_28.mp4", 0, 25), (PX16 / "mafia_s_79_110.mp4", 0, 30)],
    "car": [(PX16 / "tuning_a_110_146.mp4", 0, 35), (PX16 / "tuning_b_163_207.mp4", 0, 43), (PX16 / "tuning_c_388_439.mp4", 0, 50),
            (PX16 / "roadrage_30_165.mp4", 0, 134), (PXV / "car1.mp4", 5, 300), (PXV / "custom.mp4", 5, 245)],
    "tuning": [(PXV / "custom.mp4", 5, 245), (PX16 / "tuning_a_110_146.mp4", 0, 35), (PX16 / "tuning_c_388_439.mp4", 0, 50)],
    "shop": [(PXV / "shop.mp4", 5, 318)],
    "police": [(PX16 / "police_15_252.mp4", 0, 236), (PX16 / "inpolice_12_101.mp4", 0, 88)],
}
END_PLATES = ["сontinua…", "querem ver a próxima parte?", "devo continuar?", "o que vocês acham?",
              "quantos dias vocês acham que vai levar?", "o que vocês fariam nessa situação?", "qual deve ser meu próximo passo?",
              "me digam o que fazer agora!", "a próxima parte vai ser insana…", "Parte 2?"]
# сценарий: (id озвучки, хуки ТЗ дословно, темы по фразам)
PROJECTS = {
    "1840": dict(promo="PATRAO", end=True, folder="1840_vibecity_PATRAO", scripts=[
        ("1840_01", ["DIA 1: COMEÇANDO DO ZERO", "NINGUÉM ME CONHECE NESSA CIDADE...", "SERÁ QUE EU CONSIGO FICAR RICO AQUI?"],
         ["street", "home", "street"]),
        ("1840_02", ["MEU PRIMEIRO SALÁRIO!", "UM DIA VOU TER UMA GARAGEM ASSIM...", "MINHA META: UMA COLEÇÃO DE CARROS DE LUXO",
                     "CADA CENTAVO ME DEIXA MAIS PERTO DO MEU SONHO"], ["shop", "car", "tuning", "mafia"]),
        ("1840_03", ["MINHA PRIMEIRA CONQUISTA NA CIDADE", "FINALMENTE VOU TER MEU PRÓPRIO CARRO!", "DIA 3: MEU PRIMEIRO CARRO"],
         ["shop", "car", "car", "tuning"]),
        ("1840_04", ["MEU PRIMEIRO CORRE COM A GANGUE 😅", "ACABEI DE ENTRAR PRA GANGUE E JÁ ME DERAM UMA MISSÃO DESSAS 😭😭",
                     "POV: ENTREI PRA GANGUE AGORA E JÁ TÔ NESSA 😭"], ["gang", "robbery", "robbery"]),
        ("1840_05", ["ACHEI MINHA FAMÍLIA NESSA CIDADE ❤️", "ENTREI PRA GANGUE E NÃO TÔ MAIS SOZINHO", "NO COMEÇO EU NÃO CONHECIA NINGUÉM..."],
         ["street", "gang", "mafia", "gang"]),
        ("1840_06", ["HOJE EU VOU FAZER MEU PRIMEIRO CORRE PELO BAIRRO", "SERÁ QUE EU CONSIGO VIRAR O CHEFE DA GANGUE?",
                     "ELES AINDA NÃO SABEM QUEM COLOCARAM NA GANGUE KKKK", "LOBO EM PELE DE CORDEIRO"], ["gang", "street", "gang", "mafia"]),
    ]),
    "1988": dict(promo="PATRAO", end=True, folder="1988_vibecity_PATRAO", scripts=[
        ("1988_01", ["DIA 1: CHEGUEI NESSA CIDADE COM ZERO NO BOLSO", "começando minha vida do absoluto zero", "será que consigo ficar rico aqui?"],
         ["street", "home", "street"]),
        ("1988_02", ["DIA 2 PRECISO GANHAR MEU PRIMEIRO DINHEIRO", "ninguém fica rico dormindo, né?", "comecei por baixo, mas tenho planos grandes"],
         ["street", "shop", "car"]),
        ("1988_03", ["DIA 3: ENTREI PRA GANGUE E JÁ TENHO UMA MISSÃO", "meu primeiro corre pra ganhar dinheiro 😅", "será que fiz a escolha certa?"],
         ["gang", "street", "gang"]),
        ("1988_04", ["DIA 4: MEU PRIMEIRO ROUBO COM OS PARCEIROS", "achei que ia ser fácil...", "meu primeiro corre quase deu MUITO errado"],
         ["gang", "robbery", "robbery"]),
        ("1988_05", ["DIA 6: MEU OBJETIVO AGORA É VIRAR O CHEFE", "não quero ser só mais um na gangue", "eles ainda não sabem quem eu sou..."],
         ["mafia", "gang", "mafia"]),
        ("1988_06", ["DIA 8: VOU DEIXAR MEU CARRO IRRECONHECÍVEL", "meu primeiro dinheiro virou tunagem", "o carro era simples... agora olha isso"],
         ["car", "tuning", "tuning", "car"]),
        ("1988_07", ["DIA 15: AGORA EU QUERO MONTAR MINHA PRÓPRIA EQUIPE", "não quero mais trabalhar sozinho", "será que consigo liderar uma gangue?"],
         ["gang", "mafia", "gang"]),
    ]),
    "1987": dict(promo="EBRABO", end=False, folder="1987_vibecity_EBRABO", scripts=[
        ("1987_01", ["POV: você acabou de entrar na empresa e já te deram 300 tarefas",
                     "meu primeiro dia na gangue e já tô trabalhando mais que todo mundo 😭", "E EU ACHANDO QUE IA TER TREINAMENTO KKKK"],
         ["gang", "street", "gang"]),
        ("1987_02", ["meu amigo: \"confia em mim\" / eu: 😭", "quando o plano vem daquele amigo que nunca pensa nas consequências",
                     "EU SABIA QUE IA DAR RUIM KKKKK"], ["robbery", "gang", "robbery"]),
        ("1987_03", ["quando o chefe sai por 5 minutos e você fica responsável por tudo",
                     "me deixaram no comando... não sei se isso foi uma boa ideia", "O CHEFE CONFIOU DEMAIS EM MIM KKKKK"],
         ["mafia", "gang", "gang"]),
        ("1987_04", ["quando você precisa de ajuda e todo mundo fica offline", "amizade é isso: na hora boa todo mundo aparece...",
                     "CADÊ MEUS PARCEIROS AGORA? 😭"], ["street", "police", "gang"]),
        ("1987_05", ["quando você quer parecer rico na frente dos outros", "fingi que tava tudo sob controle KKKK",
                     "ninguém precisava saber que eu tava sem dinheiro"], ["shop", "car", "mafia"]),
        ("1987_06", ["quando alguém fala \"é rapidinho\"", "só fui ajudar por 5 minutos...", "NUNCA MAIS EU DIGO SIM KKKKK"],
         ["gang", "car", "police", "gang"]),
        ("1987_07", ["todo grupo tem aquele amigo assim", "o cara fala como se fosse dono da cidade", "CONFIA NO PAPO DELE NÃO KKKK"],
         ["gang", "mafia", "street"]),
    ]),
}


# ---------------- данные озвучки ----------------
def vo_words(vid: str) -> list:
    return json.loads((VO / f"{vid}.words.json").read_text(encoding="utf-8"))


def vo_dur(vid: str) -> float:
    with wave.open(str(VO / f"{vid}.wav")) as w:
        return w.getnframes() / w.getframerate()


def sentences(words: list) -> list[float]:
    """Начала фраз (с): после слов с . ! ? и после пауз > 0,45 с; куски ≥ 1,4 с."""
    st = [0.0]
    for (a, b, t), (a2, _, _) in zip(words, words[1:]):
        if (re.search(r"[.!?…]$", t) or a2 - b > 0.45) and a2 - st[-1] >= 1.4:
            st.append(round(a2 - 0.05, 2))
    out = [st[0]]                                   # длинный кусок без пауз (> 4 с) режем на начале слова каждые ~3 с
    ends = st[1:] + [words[-1][1] + 0.3]
    for a, b in zip(st, ends):
        t = a
        while b - t > 4.0:
            nxt = [w[0] - 0.05 for w in words if t + 2.4 <= w[0] - 0.05 <= min(t + 3.6, b - 1.4)]
            if not nxt:
                break
            t = round(min(nxt, key=lambda x: abs(x - (t + 3.0))), 2)
            out.append(t)
        if b != ends[-1]:
            out.append(b)
    return out


def sub_chunks(words: list) -> list[tuple[float, float, str]]:
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 4 or re.search(r"[.,!?…]$", w[2]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [(c[0][0], c[-1][1], " ".join(x[2] for x in c)) for c in out]


# ---------------- слои ----------------
def _png_path(*key) -> Path:
    d = WORK / "layers"
    d.mkdir(parents=True, exist_ok=True)
    return d / (hashlib.md5("|".join(map(str, key)).encode()).hexdigest()[:14] + ".png")


def _save(img: Image.Image, p: Path) -> None:
    import uuid
    tmp = p.with_suffix(f".{uuid.uuid4().hex}.png")
    img.save(tmp)
    try:
        tmp.replace(p)
    except (PermissionError, FileNotFoundError):             # другой поток/машина уже положил тот же слой
        tmp.unlink(missing_ok=True)


def wrap(text: str, f, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and I.line_w(f, c) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = c
    return out + [cur]


def wrap_bal(text: str, f, maxw: int) -> list[str]:
    """Столько же строк, сколько у жадного переноса, но ровные по ширине — без одиноких слов в последней строке."""
    n = len(wrap(text, f, maxw))
    lo, hi = 200, maxw
    while hi - lo > 8:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if len(wrap(text, f, mid)) <= n else (mid, hi)
    return wrap(text, f, hi)


def stroke_text(lines: list[str], f, fill, sw: int, y0: int, adv: int, shadow: bool) -> Image.Image:
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    asc = f.getmetrics()[0]
    for i, ln in enumerate(lines):
        I.draw_line(txt, W / 2, y0 + i * adv + asc, ln, f, fill + (255,))
    ring = txt.getchannel("A").filter(ImageFilter.MaxFilter(2 * sw + 1))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(ring.point(lambda v: v * 110 // 255))
        out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)), (0, 4))
    st = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    st.putalpha(ring)
    out.alpha_composite(st)
    out.alpha_composite(txt)
    return out


def title_png(text: str, style: str, wy: int) -> Path:
    p = _png_path("t2", text, style, wy)
    if not p.exists():
        px = 82
        while True:
            f = I.font(px)
            lines = wrap_bal(text, f, 780)
            adv = round(px * 1.14)
            th = adv * len(lines)
            if (len(lines) <= 3 and wy - 36 - th >= 205) or px <= 48:
                break
            px -= 4
        y0 = max(205, wy - 36 - th)
        img = stroke_text(lines, f, YELLOW if style == "yellow" else (255, 255, 255), max(4, px // 12), y0, adv, True)
        if bad := check_overlay(img):
            raise SystemExit(f"хук вне рамки: {text} {bad}")
        _save(img, p)
    return p


def sub_png(text: str, wy: int) -> Path:
    p = _png_path("s", text, wy)
    if not p.exists():
        f = I.font(58)
        lines = wrap(text, f, 760)
        img = stroke_text(lines, f, (255, 255, 255), 6, wy + WIN - 70 - 66 * len(lines), 66, False)
        if bad := check_overlay(img):
            raise SystemExit(f"субтитр вне рамки: {text} {bad}")
        _save(img, p)
    return p


def pill_png(lines: list[str], wy: int, cy_off: int, fill, sc: float) -> Path:
    p = _png_path("p", "|".join(lines), wy, cy_off, fill, sc)
    if not p.exists():
        px = round(46 * sc)
        f = I.font(px)
        while max(I.line_w(f, ln) for ln in lines) > 640 * sc and px > 20:
            px -= 1
            f = I.font(px)
        adv = round(px * 1.18)
        tw = max(I.line_w(f, ln) for ln in lines)
        padx, pady = round(px * 0.6), round(px * 0.42)
        bw, bh = round(tw + 2 * padx), round(adv * len(lines) + 2 * pady - (adv - px))
        cx, cy = W // 2, wy + cy_off
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((cx - bw // 2, cy - bh // 2 + 6, cx + bw // 2, cy + bh // 2 + 6), radius=min(bh // 2, 40),
                                             fill=(0, 0, 0, 110))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
        ImageDraw.Draw(img).rounded_rectangle((cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2), radius=min(bh // 2, 40),
                                              fill=fill + (255,))
        asc = f.getmetrics()[0]
        for i, ln in enumerate(lines):
            I.draw_line(img, cx, cy - bh // 2 + pady + i * adv + asc - round(px * 0.1), ln, f, (12, 12, 12, 255))
        _save(img, p)
    return p


POP = [0.55, 0.85, 1.07, 1.0]


# ---------------- план и сборка ----------------
def variant(rng: random.Random, proj: str, si: int) -> dict:
    P = PROJECTS[proj]
    vid, hooks, themes = P["scripts"][si]
    words = vo_words(vid)
    vd = vo_dur(vid)
    tail = 1.8 if P["end"] else 0.5
    nf = int(round((vd + 0.25 + tail) * FPS))
    st = sentences(words) + [nf / FPS]
    shots, used = [], set()
    for j, (a, b) in enumerate(zip(st, st[1:])):
        n = int(round(b * FPS)) - int(round(a * FPS))
        th = themes[j % len(themes)]
        for _ in range(30):
            f, lo, hi = rng.choice(THEMES[th])
            if hi - lo > n / FPS + 0.5:
                s0 = round(rng.uniform(lo, hi - n / FPS - 0.3), 2)
                if (f.name, int(s0 // 5)) not in used:
                    break
        used.add((f.name, int(s0 // 5)))
        bw = 1724 if f.parent == PXC else 1790
        z = round(rng.uniform(1.0, 1.15), 3)
        side = int(1180 / z) // 2 * 2
        x0 = int(min(max((bw - side) / 2 + rng.uniform(-200, 200), 0), bw - side)) // 2 * 2
        shots.append(dict(f=str(f), s=s0, n=n, crop=(x0, (1180 - side) // 2 // 2 * 2, side, side)))
    pt = round(min(max(nf / FPS * rng.uniform(0.42, 0.52), 5.0), nf / FPS - 5), 2)
    return dict(proj=proj, vid=vid, hook=rng.choice(hooks), style=rng.choice(["white", "yellow"]), wy=rng.choice(WYS),
                shots=shots, nf=nf, vd=vd, promo_t=pt, end=rng.choice(END_PLATES) if P["end"] else None,
                game_db=-27 + rng.uniform(-2, 2))


def lufs(x: np.ndarray) -> float:
    """Интегральная громкость BS.1770-4 (K-фильтр 48 кГц, блоки 400 мс, пороги −70 LUFS и −10 LU)."""
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def build_audio(v: dict, dest: Path) -> None:
    n = v["nf"] * SR // FPS
    out = np.zeros((n, 2), np.float32)
    vo = I.load_audio(VO / f"{v['vid']}.wav")
    vo *= 10 ** ((-14 - I.loud_db(vo)) / 20)
    k0 = int(0.25 * SR)
    e = min(n, k0 + len(vo))
    out[k0:e] += vo[:e - k0]
    pos = 0
    for s in v["shots"]:
        m = s["n"] * SR // FPS
        g = I.load_audio(Path(s["f"]), s["s"], s["n"] / FPS)[:m]
        if len(g) and I.loud_db(g) > -60:
            g = g * 10 ** ((v["game_db"] - I.loud_db(g)) / 20)
            fd = min(int(0.03 * SR), len(g) // 4)
            g[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
            g[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
            out[pos:pos + len(g)] += g[:n - pos]
        pos += m
    fo = int(0.4 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-13.3 - lufs(out)) / 20)                    # громкость в numpy вместо ffmpeg loudnorm (−⅓ процессора)
    c = 10 ** (-2.0 / 20)
    out = (c * np.tanh(out / c)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    ins, fc, labs = [], [], []
    for k, s in enumerate(v["shots"]):
        ins += ["-ss", f"{s['s']:.2f}", "-t", f"{s['n'] / FPS + 0.3:.2f}", *G.gpu_input(Path(s["f"]), crop=tuple(s["crop"]), resize=(WIN, WIN))]
        fc.append(f"[{k}:v]setpts=N/{FPS}/TB,setsar=1,tpad=stop_mode=clone:stop=8,trim=end_frame={s['n']},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[s{k}]")
        labs.append(f"[s{k}]")
    fc.append("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,setpts=N/{FPS}/TB,pad={W}:{H}:0:{v['wy']}:black,setsar=1[o0]")
    cur, li = "o0", len(labs)
    layers = [(title_png(v["hook"], v["style"], v["wy"]), 0, v["nf"])]
    for a, b, t in sub_chunks(vo_words(v["vid"])):
        layers.append((sub_png(t, v["wy"]), int((a + 0.25) * FPS), int((b + 0.25) * FPS) + 3))
    p0 = int(v["promo_t"] * FPS)
    promo = [PROJECTS[v["proj"]]["promo"], "Código na descrição 👇"]
    for j, sc in enumerate(POP):
        a = p0 + j
        b = p0 + j if j < len(POP) - 1 else p0 + int(1.6 * FPS)
        layers.append((pill_png(promo, v["wy"], 140, (255, 168, 0), sc), a, b))
    if v["end"]:
        e0 = v["nf"] - int(1.6 * FPS)
        for j, sc in enumerate(POP):
            a = e0 + j
            b = e0 + j if j < len(POP) - 1 else v["nf"]
            layers.append((pill_png([v["end"]], v["wy"], 540, (255, 255, 255), sc), a, b))
    for j, (png, a, b) in enumerate(layers):
        ins += ["-i", str(png)]
        fc.append(f"[{li + j}:v]format=rgba[l{j}];[{cur}][l{j}]overlay=0:0:enable='between(n,{a},{b})'[x{j}]")
        cur = f"x{j}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    ai = li + len(layers)
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{ai}:a", "-frames:v", str(v["nf"]), *G.NVENC, "-ar", str(SR),
           "-c:a", "aac", "-b:a", "160k", "-t", f"{v['nf'] / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(r.stderr[-1000:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(v["nf"]):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {v['nf']}")
    tmp.replace(dest)
    import shutil
    shutil.rmtree(keep, ignore_errors=True)


def test(proj: str) -> int:
    out = ROOT / "output" / "_work" / "marathon_1128" / "tests" / proj
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(proj))
    n = len(PROJECTS[proj]["scripts"])
    jobs = [(variant(rng, proj, si), out / f"{proj}_t{si + 1}.mp4") for si in range(n)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda a: render(*a), jobs))
    for v, d in jobs:
        print(d.name, f"{v['nf'] / FPS:.1f} с, кусков {len(v['shots'])}, хук: {v['hook'][:40]}", flush=True)
    return 0


def batch(proj: str, tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    P = PROJECTS[proj]
    rows = [(p, i) for p, c in (("TT", tt), ("YT", yt)) for i in range(c)]
    cl = Claims(WORK / f"claims_{proj}")
    prog = Progress(f"build_vc_vo.py {proj}")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / f"{P['folder']}_{plat}_{tt if plat == 'TT' else yt}" / f"{proj}_vibecity_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        si = (i + (3 if plat == "YT" else 0)) % len(P["scripts"])
        for k in range(4):
            try:
                render(variant(random.Random(f"{proj}-{plat}-{i}-{k}"), proj, si), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog(f"{proj} Vibe City VO: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test")
    ap.add_argument("--batch")
    ap.add_argument("--tt", type=int, default=250)
    ap.add_argument("--yt", type=int, default=250)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test(a.test)
    if a.batch:
        return batch(a.batch, a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
