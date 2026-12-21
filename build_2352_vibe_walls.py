#!/usr/bin/env python3
"""POST-2352 Vibe City — текстволлы pt-BR (14.12): 700 TT + 800 YT, промокод ZANESLO; сначала тесты, потом 250 + 250.

Тексты: 3 истории ТЗ (строки — как у клиента, «código SALVE7» → «código ZANESLO»: промокод проекта) + 3 наши вариации
(юзер: «можем текста покрутить вариации этих»). Вся история одним экраном, один кегль, строка ТЗ = строка (длинная —
перенос по смыслу на «^»). Белый текст, тонкая чёрная обводка + мягкая тень.

Лица: в первую очередь и основной объём — купленные креаторы из Drive (парень с котом, 2 ролика, HLG → SDR прокси
downloads/2352/px); для проверки — наши купленные лица 2143 (F2/F3/F7 парни, F1/F4/F5/F6 девушки) и лица Влада (девушки).
Тексты от лица парня (novato, chefão, coberto) → девушкам только нейтральная вариация.

Раскладки (тест — какие брать):
  A  лицо сверху / игра снизу (50/50, шов 960), текст по центру на шве
  B  лицо 3 с → игра на весь экран
  C  игра на весь экран, лицо в окошке сверху (как стример), текст ниже окна
  D  игра 5 с → лицо в конце (развязка «мама позвала»)
  python build_2352_vibe_walls.py --sheet | --test | --batch --upto 250 --jobs 8 [--reverse] [--start N]
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID, CODE = "2352", "ZANESLO"
W, H, FPS, DUR = 1080, 1920, 30, 8.0
NF = int(round(DUR * FPS))
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
GAMEPX = ROOT / "downloads" / ID / "gpx"                 # прокси игры 2340×1080, 30 к/с
Y0, Y1, MAXW, STROKE, ZMAX = 214, 1530, 790, 3, 1.35
MUSIC = [str(ROOT / "downloads" / "matryoshka" / "music_funny" / f)
         for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3", "bouncy_578469.mp3",
                   "comedy_625697.mp3", "humor_634990.mp3")]
SIZES = {"TT": 700, "YT": 800}

# ---- тексты: строка = строка ТЗ; «^» — запасной перенос длинной строки; m — от лица парня ----
TEXTS = {
    1: ("m", """achei que entrar numa gangue ^ era só chegar e falar "tô dentro"
não é
primeiro teve entrevista
"por que a gente devia te aceitar?"
eu: "porque eu dirijo bem"
eles: "prova"
depois a contribuição
gastei tudo que eu tinha
me deram um colete ^ e falaram "bem-vindo à família"
primeira missão: ^ roubar uma casa com os caras
saí pela janela ^ com a TV debaixo do braço
a polícia chegou, ^ a gente se separou
voltei pra base ^ sem fôlego e sem a TV
o chefe olhou pra mim ^ e começou a rir
"novato..."
aí minha mãe gritou lá da cozinha: ^ "vem jantar!"
a gangue era no Vibe City
mas o orgulho de ser da família ^ era de verdade
código ZANESLO no Vibe City"""),
    2: ("m", """hoje eu fui cobrar o bairro pra gangue
lista na mão, cara de mau
primeira loja: ^ o dono pagou sem falar nada
segunda loja: ^ o dono pediu desconto
desconto?? ^ a gente é gangue, não é promoção
terceira loja: ^ uma senhora me ofereceu café e bolo
saí de lá sem cobrar nada ^ e com um pote de bolo
voltei pra base
o chefe: "cadê o dinheiro?"
eu: "...trouxe bolo"
a gangue inteira comeu o bolo
ninguém reclamou
aí o alarme tocou
7 da manhã, hora de trabalhar
a gangue ficou no Vibe City
o bolo, infelizmente, também
código ZANESLO no Vibe City"""),
    3: ("m", """sempre quis viver ^ aquela vida de gangue do GTA 6
só que no meu celular
entrei numa gangue no Vibe City
no terceiro dia ^ o chefe chamou todo mundo
"esse bairro é nosso. ^ e ninguém tira ele da gente"
fomos pra esquina marcar território
a gangue rival ^ chegou de carro rebaixado
ninguém falou nada ^ por uns dez segundos
depois virou correria
eu me escondi ^ atrás do nosso lava-jato
saí de lá coberto de espuma, ^ mas o bairro continuou nosso
o chefe bateu no meu ombro: ^ "essa é a nossa rua"
eu me senti o chefão
aí olhei pro lado
meu irmão tava rindo de mim no sofá
"mano, cê tá falando sozinho ^ com o celular"
código ZANESLO no Vibe City"""),
    # --- наши вариации (та же формула: жизнь в банде → смешной провал → реальная жизнь → код) ---
    4: ("n", """pra subir na gangue ^ tem teste de lealdade
o chefe me deu uma chave
"guarda isso com a sua vida"
guardei no bolso
depois na meia
depois embaixo do banco do carro
a polícia me parou
"tá levando o quê aí?"
eu: "nada não, senhor"
suando igual chuveiro
me liberaram
voltei pra base e entreguei a chave
o chefe: "era a chave do banheiro"
a gangue inteira rindo
mas eu passei no teste
aí minha mãe bateu na porta: ^ "quem levou a chave do banheiro?"
a chave da gangue era no Vibe City
a do banheiro tava no meu bolso
código ZANESLO no Vibe City"""),
    5: ("m", """o chefe falou: ^ "hoje você dirige a fuga"
a gangue entrou no carro ^ gritando "vai vai vai"
eu coloquei o cinto
ajustei o retrovisor
liguei a seta
a polícia já tava na esquina
aí eu acelerei
subi na calçada, ^ passei no lava-jato, ^ voei na ladeira
perdi a polícia, ^ perdi o para-choque, ^ perdi a dignidade
chegamos na base
o chefe desceu tremendo: ^ "quem te ensinou a dirigir?"
eu: "a autoescola do meu tio"
aí meu tio mandou mensagem: ^ "e aí, vai na aula amanhã?"
a fuga foi no Vibe City
a autoescola, infelizmente, é real
código ZANESLO no Vibe City"""),
    6: ("m", """o chefe me mandou fazer uma entrega
"não abre a mochila. ^ não para em lugar nenhum"
primeira esquina: polícia
eu assobiando como se nada
segunda esquina: a gangue rival
eu fingindo que era entregador
terceira esquina: ^ uma lanchonete com cheiro de pastel
parei
comi três pastéis ^ com a mochila no colo
cheguei na base ^ com 40 minutos de atraso
o chefe abriu a mochila
era o almoço dele
frio
aí meu pai gritou: ^ "desce, a pizza chegou"
a entrega era no Vibe City
a fome de pastel era de verdade
código ZANESLO no Vibe City"""),
}
ORIG = (1, 2, 3)


def rows_of(k: int) -> list[str]:
    return [r.strip() for r in TEXTS[k][1].split("\n") if r.strip()]


def plain(r: str) -> str:
    return " ".join(x.strip() for x in r.split("^"))


# ТЗ дословно (кроме промокода): строки 1–3 совпадают со строками ТЗ
_TZ_FIRST = {1: "achei que entrar numa gangue era só chegar e falar \"tô dentro\"",
             2: "hoje eu fui cobrar o bairro pra gangue",
             3: "sempre quis viver aquela vida de gangue do GTA 6"}
for _k, _s in _TZ_FIRST.items():
    assert plain(rows_of(_k)[0]) == _s, _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def lw(line: str, px: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, STROKE)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[str, ...] | None:
    out = []
    for r in rows_of(k):
        if lw(plain(r), px) <= MAXW:
            out.append(plain(r))
            continue
        cur = ""
        for u in (x.strip() for x in r.split("^")):
            if lw(u, px) > MAXW:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and lw(cand, px) > MAXW:
                out.append(cur)
                cur = u
            else:
                cur = cand
        out.append(cur)
    return tuple(out)


def adv(px: int) -> int:
    return round(px * 1.2)


AREA = {"A": (Y0, Y1), "B": (Y0, Y1), "C": (540, Y1), "D": (Y0, Y1)}   # где может стоять блок


@functools.lru_cache(maxsize=None)
def px_for(lay: str) -> int:
    a, b = AREA[lay]
    for px in range(64, 30, -1):
        if all(pack(k, px) and len(pack(k, px)) * adv(px) <= b - a - 10 for k in TEXTS):
            return px
    raise SystemExit("не влезает")


def layer(k: int, lay: str, dy: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_for(lay)
    lines = pack(k, px)
    a, b = AREA[lay]
    hgt = len(lines) * adv(px)
    if lay == "A":
        y = int(min(max(960 - hgt / 2, a), b - hgt))          # центр на шве 50/50
    else:
        y = int(min(a + (b - a - hgt) / 2, b - hgt))
    y = int(min(max(y + dy, a), b - hgt))
    hid = hashlib.md5(("\n".join(lines) + f"|{lay}|{y}").encode()).hexdigest()[:10]
    png = LAY / f"L{k}_{lay}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x0, y0 = map(int, xy.read_text().split())
        return png, x0, y0
    font = R._load_font(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for ln in lines:
        w_ = lw(ln, px)
        A._draw_line_mixed(img, d, int((W - w_) / 2), y, ln, font, px, STROKE)
        y += adv(px)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k}/{lay} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


# ---------------- исходники ----------------
FACE_MAIN = [str(ROOT / "downloads" / ID / "px" / f) for f in ("Man_and_Cali.mp4", "Man_playfull.mp4")]
FACE_M = [str(ROOT / "downloads" / "2143" / "px" / f"F{i}.mp4") for i in (2, 3, 7)]
FACE_F = [str(ROOT / "downloads" / "2143" / "px" / f"F{i}.mp4") for i in (1, 4, 5, 6)]
POOL = ROOT / "downloads" / "1781" / "pool"


@functools.lru_cache(maxsize=None)
def vlad() -> list[str]:
    m = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))
    return sorted(str(POOL / c) for c, v in m.items() if v["src"] == "vlad" and (POOL / c).exists() and v["n"] >= 110)


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


@functools.lru_cache(maxsize=None)
def games() -> list[str]:
    return sorted(str(p) for p in GAMEPX.glob("*.mp4")                     # 1st_car_tuning_1 — дубль
                  if ".part" not in p.name and p.stem != "1st_car_tuning_1" and tlen(str(p)) >= DUR + 12
                  and p.with_suffix(".motion.json").exists() and len(live_starts(str(p), NF)) >= 10)


def crop_face(rng: random.Random, bw: int, bh: int) -> tuple[int, int, int, int, float]:
    """Окно лица (исходник 1080×1920) под область bw×bh: по центру, лёгкий зум ≤ 1,12 сверх подгонки."""
    z = rng.uniform(1.0, 1.12)
    if bw / bh > W / H:
        cw = int(W / z) // 2 * 2
        ch = -int(-(cw * bh / bw) // 2) * 2
    else:
        ch = -int(-(H / z) // 2) * 2
        cw = int(ch * bw / bh) // 2 * 2
    cw, ch = min(cw, W), min(ch, H)
    x = (W - cw) // 2 // 2 * 2
    y = int(min(max((H - ch) * rng.uniform(0.25, 0.45), 0), H - ch)) // 2 * 2
    full = max(bw / W, bh / H)                              # подгонка без зума
    return x, y, cw, ch, round(max(bw / cw, bh / ch) / full, 3)


GW, GH = 2340, 1080                                          # прокси игры (горизонтальная запись, 30 к/с)


def crop_game(rng: random.Random, aspect: float) -> tuple[int, int, int, int, float]:
    """Окно игры: высота = кадр / z (z ≤ 1,15), центр — середина экрана (мимо мини-карты слева и кнопок справа)."""
    z = rng.uniform(1.0, 1.15)
    ch = -int(-(GH / z) // 2) * 2
    cw = int(ch * aspect) // 2 * 2
    cx = rng.uniform(1020, 1320)
    x = int(min(max(cx - cw / 2, 0), GW - cw)) // 2 * 2
    y = (GH - ch) // 2 // 2 * 2 if ch < GH else 0
    return x, y, cw, ch, round(GH / ch, 3)


@functools.lru_cache(maxsize=None)
def live_starts(path: str, nf: int) -> tuple[int, ...]:
    """Начала кусков игры, где весь кусок — движение (карта, меню, диалоги неподвижны: среднее по секунде < 5).
    Разметка — output/_work/2352/scan_game.py (4 к/с, центр кадра)."""
    import numpy as np
    m = json.loads(Path(path).with_suffix(".motion.json").read_text())
    d = np.array(m["d"])
    sec = np.convolve(d, np.ones(4) / 4, "valid")             # среднее за 1 с
    need = int(np.ceil(nf / FPS * 4)) + 2
    ok = []
    for i in range(20, len(sec) - need - 20):                  # мимо первых/последних 5 с
        w = sec[i:i + need]
        if w.min() >= 5 and w.mean() >= 8:
            ok.append(int(i / 4 * FPS))
    return tuple(ok)


def seg(rng, kind: str, path: str, nf: int, box_wh: tuple[int, int]) -> dict:
    n = int(tlen(path) * FPS) - 2
    if kind == "face":
        f0 = rng.randint(0, max(0, n - nf - 1))
    else:
        f0 = rng.choice(live_starts(path, nf))
    if kind == "face":
        x, y, cw, ch, z = crop_face(rng, *box_wh)
    else:
        x, y, cw, ch, z = crop_game(rng, box_wh[0] / box_wh[1])
    assert z <= ZMAX + 1e-3, z
    return dict(kind=kind, path=path, f0=f0, nf=nf, crop=(x, y, cw, ch), out=box_wh, z=z)


def pick_face(rng, k: int, src: str) -> str:
    if src == "main":
        return rng.choice(FACE_MAIN)
    if src == "ours":
        return rng.choice(FACE_M if TEXTS[k][0] == "m" else FACE_F + FACE_M)
    return rng.choice(vlad())


SQ = 1080                                                    # квадратное окно игры поверх размытого фона
WIN_Y = {"B": 420, "C": 560, "D": 420}


def variant(rng, plat: str, n: int, k: int, lay: str, fsrc: str) -> dict:
    face, game = pick_face(rng, k, fsrc), rng.choice(games())
    if lay == "A":
        segs = [seg(rng, "face", face, NF, (W, 960)), seg(rng, "game", game, NF, (W, 960))]
    elif lay == "B":
        segs = [seg(rng, "face", face, 90, (W, H)), seg(rng, "game", game, NF - 90, (SQ, SQ))]
    elif lay == "C":
        segs = [seg(rng, "game", game, NF, (SQ, SQ)), seg(rng, "face", face, NF, (380, 300))]
    else:
        segs = [seg(rng, "game", game, 150, (SQ, SQ)), seg(rng, "face", face, NF - 150, (W, H))]
    return dict(plat=plat, n=n, k=k, lay=lay, fsrc=fsrc, segs=segs, mirror=rng.random() < 0.5,
                dy=rng.choice([0, 0, -20, 20]), music=rng.choice(MUSIC), mss=round(rng.uniform(2, 40), 2),
                dim=round(rng.uniform(-0.22, -0.14), 3), blur=rng.choice([8, 10, 12]))


# ---------------- сборка ----------------
def afx() -> str:
    return f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                        f"{afx()},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


@functools.lru_cache(maxsize=None)
def frame_png() -> Path:
    """Маска окошка лица (C): скруглённые углы + белая рамка."""
    LAY.mkdir(parents=True, exist_ok=True)
    p = LAY / "c_frame.png"
    if not p.exists():
        w, h, r = 380, 300, 34
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
        m.save(LAY / "c_mask.png")
        fr = Image.new("RGBA", (w + 12, h + 12), (0, 0, 0, 0))
        ImageDraw.Draw(fr).rounded_rectangle((0, 0, w + 11, h + 11), r + 6, outline=(255, 255, 255, 255), width=6)
        sh = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((0, 0, w + 11, h + 11), r + 6, fill=(0, 0, 0, 120))
        sh = sh.filter(ImageFilter.GaussianBlur(6))
        Image.alpha_composite(sh, fr).save(p)
    return p


def check_frames(path: Path, v: dict) -> list[int]:
    """Зелёные/чёрные кадры — везде; повтор посреди движения — только там, где на экране одно лицо
    (записи игры сами повторяют кадры: игра идёт < 30 к/с — так было и в 1693/1816/1835)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", "scale=54:96", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16)
    m = fr.mean(axis=(1, 2))
    bad = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    lay = v["lay"]
    face = range(0, 90) if lay == "B" else range(150, NF) if lay == "D" else range(0)
    d = np.abs(np.diff(fr.mean(axis=3), axis=0)).mean(axis=(1, 2))
    rep = [i + 1 for i in range(1, len(d) - 1) if d[i] < 0.12 and d[i - 1] > 0.8 and d[i + 1] > 0.8
           and i in face and i + 1 in face and i - 1 in face]
    return bad + rep


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    png, tx, ty = layer(v["k"], v["lay"], v["dy"])
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        ins += G.gpu_input(Path(s["path"]), crop=s["crop"], resize=s["out"])
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    lay = v["lay"]

    def full(i: int) -> str:                             # квадрат игры поверх размытого фона из того же кадра
        y = WIN_Y[lay]
        return (f"[s{i}]split[w{i}][b{i}];[b{i}]crop=608:1080:236:0,scale=108:192,boxblur={v['blur']}:2,"
                f"scale={W}:{H},eq=brightness={v['dim']}:saturation=0.85,setsar=1[bb{i}];[bb{i}][w{i}]overlay=0:{y},setsar=1[f{i}]")
    if lay == "A":
        fc.append("[s0][s1]vstack=inputs=2[bg]")
    elif lay == "B":
        fc.append(full(1) + ";[s0][f1]concat=n=2:v=1:a=0[bg]")
    elif lay == "D":
        fc.append(full(0) + ";[f0][s1]concat=n=2:v=1:a=0[bg]")
    else:
        ins += ["-i", str(LAY / "c_mask.png"), "-i", str(frame_png())]
        fc.append(full(0) + f";[s1]format=yuva420p[fa];[{n}:v]format=gray,loop=-1:1:0[mk];[fa][mk]alphamerge[fm];"
                  f"[f0][fm]overlay=350:220:shortest=1[g1];[g1][{n + 1}:v]overlay=344:214[bg]")
        n += 2
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty},trim=end_frame={NF},setpts=PTS-STARTPTS[v]")
    fc.append(f"[{n + 1}:a]{afx()},{loud(v['music'], v['mss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['mss']:.2f}", "-i", v["music"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True)
    got = int(r.stdout.strip().strip(","))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = check_frames(tmp, v)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def chunks(total: int) -> list[tuple[int, int]]:
    out, a = [], 0                                           # юзер 14.12: всё в ночную очередь → куски по 200
    while a < total:
        out.append((a, min(a + 200, total)))
        a += 200
    return out


def out_path(plat: str, i: int) -> Path:
    ch = chunks(SIZES[plat])
    k = next(j for j, (a, b) in enumerate(ch) if a <= i < b)
    a, b = ch[k]
    return (ROOT / "output" / f"{ID}_vibecity_{CODE}_{plat}_{b - a}_p{k + 1}" /
            f"{ID}_vibecity_{plat.lower()}_{i + 1:04d}_1.mp4")


LAYS = "ABCD"


def plan_rows(start: int, upto: int) -> list[dict]:
    rows = []
    for plat in ("TT", "YT"):
        for i in range(start, min(upto, SIZES[plat])):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = (i + (3 if plat == "YT" else 0)) % len(TEXTS) + 1
            lay = LAYS[(i // len(TEXTS) + (1 if plat == "YT" else 0)) % len(LAYS)]
            fsrc = "main" if i % 5 else ("ours" if i % 10 else ("vlad" if TEXTS[k][0] == "n" else "ours"))
            rows.append(variant(rng, plat, i, k, lay, fsrc))
    return rows


def text_sheet() -> Path:
    tiles = []
    for k in TEXTS:
        png, x, y = layer(k, "B", 0)
        bg = Image.new("RGB", (W, H), (120, 130, 140))
        im = Image.open(png)
        bg.paste(im, (x, y), im)
        tiles.append(bg.resize((W // 2, H // 2)))
    sheet = Image.new("RGB", (len(tiles) * W // 2, H // 2))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * W // 2, 0))
    out = WORK / "text_sheet.jpg"
    sheet.save(out, quality=88)
    return out


TESTS = [  # (текст, раскладка, лица, площадка)
    (1, "A", "main", "TT"), (2, "B", "main", "YT"), (3, "C", "main", "TT"), (5, "D", "main", "TT"),
    (6, "A", "ours", "YT"), (1, "B", "ours", "TT"), (4, "C", "vlad", "YT"), (4, "B", "vlad", "TT"),
    (3, "D", "ours", "YT"), (2, "C", "ours", "TT"),
]


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rows = [variant(random.Random(f"{ID}-t-{j}"), plat, j, k, lay, fs) for j, (k, lay, fs, plat) in enumerate(TESTS)]
    frame_png()
    for v in rows:
        layer(v["k"], v["lay"], v["dy"])

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1:02d}_{v['lay']}_{v['fsrc']}_text{v['k']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, rows))
    for d, v in res:
        print(d.name, [(Path(s["path"]).stem, s["z"]) for s in v["segs"]], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(start: int, upto: int, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan_rows(start, upto)
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_vibe_walls.py")
    frame_png()
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], v["lay"], v["fsrc"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Vibe City текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--upto", type=int, default=250)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.sheet:
        print({lay: px_for(lay) for lay in LAYS}, {k: len(pack(k, px_for("B"))) for k in TEXTS})
        print(text_sheet())
        return 0
    if a.test:
        return test()
    if a.batch:
        return batch(a.start, a.upto, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
