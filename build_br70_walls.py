#!/usr/bin/env python3
"""BR neutral — 70 нейтральных текстволлов на бразильском португальском (09.12, «без привязки к продукту»).
35 текстов × 2 ролика: списки «vida adulta» (8 с), короткие истории/теории (9 с), однострочники POV (6 с).
Фон — UGC Влада (gw/gwB/fr из пула downloads/1781/pool), у каждого ролика свой клип + кроп/зум ≤1,35/зеркало;
звук — спокойные треки без Content ID (lofi/piano/acoustic/house), громкость в два прохода. Вёрстка — как 1843 (TikTok Sans,
белый с тенью, заголовок по центру, список слева), переносы по смыслу (фраза/предложение — строка).
  python build_br70_walls.py --test   -> 6 тестов в output/_work/br70/test
  python build_br70_walls.py --all    -> 70 в output/br_neutral_1_70"""
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
_ARGS = [a for a in sys.argv[1:] if a in ("--test", "--all")]
sys.argv = [sys.argv[0]]
import build_1781_drops_walls as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "br70"
B.LAY = WORK / "layers"
OUT = ROOT / "output" / "br_neutral_1_70"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(NOCID / f) for f in ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3",
                                   "warm_acoustic_232912.mp3", "house_538759.mp3", "house_614889.mp3", "house_618587.mp3")]

LISTS = {
    1: "vida adulta em missões\nprimeiro emprego — traga experiência do primeiro emprego\nalugar um apê — prove que merece essa cozinha minúscula\n"
       "juntar os amigos — mande três datas, receba zero respostas\ndormir cedo — o único tempo livre do dia e você vai gastar dormindo?",
    2: "o salário caiu. vai ficar pouco\naluguel — pegou a parte dele primeiro\nmercado — comprei pra semana, hoje já não tem nada pra jantar\n"
       "assinatura — \"mas eu cancelei\" (cancelei a errada)\ndinheiro pra mim — um café. tô tomando até a última gota. isso é lazer",
    3: "vida adulta nível \"mas foi você que quis\"\ntrabalhar de casa — agora você também está no trabalho em casa\n"
       "morar sozinha — tirar o cabelo do ralo sozinha\ndecidir o jantar — todo dia. pra sempre\n"
       "ficar acordada até às 3 — pode, sua mãe não fala mais nada. às 9 quem fala é o chefe",
    4: "grupo da família no whatsapp\ntia — bom dia com uma rosa brilhando\ntio — áudio de 4 minutos que começa com \"rapidinho\"\n"
       "mãe — \"vi aqui que faz mal\" e um link\nvó — figurinha de natal em julho\neu — visualizo e finjo que não vi",
    5: "tipos de amigo na viagem\no que sabe onde estão os documentos de todo mundo\no que pergunta \"onde a gente vai ficar?\" já no avião\n"
       "o que diz \"eu já vim aqui\" e faz todo mundo andar em círculo 40 minutos\no que fica quieto a viagem toda e no último dia solta \"eu nem queria vir\"",
    6: "segunda-feira em etapas\n6h — o despertador toca\n6h05 — \"só mais cinco minutos\"\n6h40 — banho de 3 minutos\n"
       "7h — café em pé, na pia\n7h15 — já cansada e o dia nem começou",
    7: "coisas de adulto que ninguém avisa\nficar feliz com um pano de prato novo\nmarcar dentista e sentir que venceu na vida\n"
       "voltar duas vezes pra ver se desligou o gás\ndormir às 22h num sábado e achar perfeito",
    8: "academia, uma história em 4 partes\nsegunda — comprei roupa nova, agora vai\nterça — fui, tirei foto no espelho\n"
       "quarta — dor em músculos que eu nem sabia que tinha\nquinta — \"semana que vem eu volto\"",
    9: "o calor no brasil\n7h — já tá 30 graus\nmeio-dia — o ventilador só espalha o ar quente\n18h — terceiro banho do dia\n"
       "madrugada — dormir grudada no lençol",
    10: "minha mãe me ligando\n\"tá comendo direito?\"\n\"tá usando casaco?\"\n\"tá dormindo cedo?\"\n\"e aquele menino?\"\n"
        "\"tá bom, só liguei pra saber se você tá viva\"",
}
PARAS = {
    11: "tenho uma teoria: em todo escritório existem quatro pessoas.\na que manda \"pessoal, só uma perguntinha\" e anexa uma planilha de sete abas.\n"
        "a que reage com 👍 na mensagem de demissão.\na que diz \"vou mandar áudio\" e some por duas horas.\n"
        "e a que responde tudo em um segundo, mas ninguém nunca viu pessoalmente",
    12: "minha vó tinha umas xícaras com borda dourada na cristaleira.\ndizia que eram \"pras visitas\", mas toda quarta tomava café numa delas.\n"
        "um dia perguntei quem vinha.\nela disse \"eu\".\nhoje é quarta.\nfechei o notebook e peguei a xícara que eu guardava desde a mudança",
    13: "quando eu era criança, meu pai chegava do trabalho e ficava uns dez minutos sentado no carro.\n"
        "eu acenava da varanda, ele acenava de volta e continuava lá.\nachava que ele tava terminando de ouvir uma música.\n"
        "hoje tô há sete minutos parada na frente do prédio.\nnem liguei o rádio",
    14: "minha amiga mora em outra cidade.\nno meu aniversário ela me ligou à meia-noite, colocou uma vela num pão de queijo e mandou eu fazer um pedido.\n"
        "depois deixou o celular virado pra uma cadeira vazia enquanto cortava o bolo.\ndisse que era o meu lugar",
    15: "\"depois do término é só parar de mandar mensagem pra ele\"\n\nminha amiga disse pra eu encaminhar pra ela tudo que eu quisesse mandar pra ele.\n"
        "no terceiro dia mandei \"você sente minha falta às vezes?\"\n"
        "ela respondeu \"sinto sua falta todo dia. vem pra cá, comprei duas espigas de milho e não sei cozinhar\"",
    16: "tenho uma teoria: todo mundo tem uma música que nunca mais conseguiu ouvir até o fim.\nnão porque é triste.\n"
        "porque lembra exatamente de um verão, de um ônibus, de uma pessoa.\na gente pula.\nmas nunca tira da playlist",
    17: "ninguém fala da felicidade de chegar em casa,\ntirar o sapato,\nbotar a roupa mais velha que você tem\ne não precisar ser ninguém até amanhã",
    18: "tenho uma teoria:\na gente nunca vira adulto de verdade.\nsó aprende a falar \"vou ver e te aviso\" com mais confiança",
    19: "minha mãe nunca disse \"eu te amo\" do jeito dos filmes.\nela dizia \"leva um casaco\",\n\"já comeu?\",\n\"me avisa quando chegar\".\n"
        "demorei anos pra entender que era a mesma coisa",
    20: "a coisa mais adulta que eu fiz essa semana:\nfiquei animada porque o sabão em pó tava na promoção",
}
ONES = {
    21: "eu prometendo pela milésima vez\nque hoje vou dormir cedo",
    22: "pov: você abriu a geladeira pela quinta vez\nesperando que tivesse aparecido comida nova",
    23: "eu fingindo que entendi a explicação\npela terceira vez",
    24: "quando alguém fala \"a gente precisa conversar\"\ne não diz sobre o quê",
    25: "eu depois de responder um e-mail:\nhoje eu trabalhei muito",
    26: "pov: sexta-feira, 17h59,\ne chega um e-mail \"urgente\"",
    27: "eu ensaiando no chuveiro\numa discussão que nunca vai acontecer",
    28: "quando você tá quase dormindo\ne o cérebro lembra de uma vergonha de 2014",
    29: "eu dizendo \"tô chegando\"\nainda deitada na cama",
    30: "pov: você foi ao mercado comprar uma coisa\ne voltou com catorze. sem a coisa",
    31: "minha cara quando falam \"é rapidinho\"\ne já são três horas",
    32: "eu no domingo à noite\nlembrando que amanhã é segunda",
    33: "quando a mãe pergunta\n\"você não ia arrumar esse quarto?\"",
    34: "eu abrindo o app do banco\ncom um olho fechado",
    35: "pov: você disse \"só mais um episódio\"\ne já são 4h da manhã",
}
TXT = {**LISTS, **PARAS, **ONES}
B.T = TXT
DUR = {**{k: 8.0 for k in LISTS}, **{k: 9.0 for k in PARAS}, **{k: 6.0 for k in ONES}}
PXK = {**{k: 44 for k in LISTS}, **{k: 46 for k in PARAS}, **{k: 54 for k in ONES}}

from PIL import Image, ImageDraw  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402
PITCH = 1.32
X_L, X_R = 140, 940
_lines = B.lines_of


def _draw(img, d, lines, px, y, align, font, left=X_L, width=X_R - X_L):
    for ln in lines:
        if ln:
            lw = B.A._line_width_mixed(ln, font, px, 0)
            x = left if align == "left" else int(left + (width - lw) / 2)
            B.A._draw_line_mixed(img, d, x, y, ln, font, px, 0)
        y += int(px * PITCH)
    return y


@functools.lru_cache(maxsize=None)
def layer(k: int, dy: int):
    """Слой текста k со сдвигом dy по высоте: (png, x, y). Списки — заголовок по центру, пункты слева; остальное — по центру,
    каждая строка ТЗ (\\n) с новой строки, длинные — перенос по ширине."""
    B.LAY.mkdir(parents=True, exist_ok=True)
    png = B.LAY / f"br2_t{k}_{dy}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    px = PXK[k]
    width = X_R - X_L - 20
    text = TXT[k]
    while k in ONES and px > 40 and any(len(_lines(ln, px, width)) > 1 for ln in text.split("\n")):
        px -= 2                                             # однострочник: каждая смысловая строка — в одну строку
    font = R._load_font(px)
    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if k in LISTS:
        head, *body = text.split("\n")
        y = _draw(img, d, list(_lines(head, px, width)), px, 340 + dy, "center", font)
        lines = []
        for ln in body:
            lines += list(_lines(ln, px, width - 24))
        _draw(img, d, lines, px, max(y + 100, 640 + dy), "left", font, left=X_L + 12, width=X_R - X_L - 24)
    else:
        lines = []
        for para in text.split("\n"):
            lines += [""] if not para.strip() else list(_lines(para, px, width))
        _draw(img, d, lines, px, 330 + dy, "center", font)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} (dy {dy}) вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=4, opacity=0.55, offset=(0, 2), grow=1, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


@functools.lru_cache(maxsize=None)
def track_len(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def afx(dur: float) -> str:
    return f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float, dur: float) -> str:
    """Громкость в два прохода (однопроходный loudnorm на коротком куске гуляет −11…−16)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                        f"{afx(dur)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def render(v: dict, dest: Path) -> None:
    dur = v["dur"]
    nf = int(round(dur * B.FPS))
    png, tx, ty = layer(v["k"], v["dy"])
    mus, ss = TRACKS[v["track"]], v["ss"]
    nfr = B.META[v["clip"]]["n"]
    head = f"[0:v]fps={B.FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    if nfr >= nf:
        vf = head + f",trim=end_frame={nf},setpts=PTS-STARTPTS[bg];"
    else:                                                  # короткий клип: вперёд -> назад -> вперёд
        vf = (head + ",tpad=stop_mode=clone:stop_duration=0.2,split=3[f][r][g];[r]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[rv];"
              f"[g]trim=start_frame=1,setpts=PTS-STARTPTS[f2];[f][rv][f2]concat=n=3:v=1:a=0,trim=end_frame={nf},setpts=PTS-STARTPTS[bg];")
    fc = vf + f"[bg][1:v]overlay={tx}:{ty}[v];[2:a]{afx(dur)},{loud(mus, ss, dur)},aresample=44100[a]"
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(B.SRC / v["clip"], crop=crop, resize=(B.W, B.H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.2f}", "-i", mus, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
                    "-r", str(B.FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


VLAD = ("v_gw", "v_fr")                     # только исходники Влада (gw/gwB/fr)


def rows():
    rng = random.Random(70)
    clips = [c for c, m in B.META.items() if c.startswith(VLAD) and (B.SRC / c).exists()]
    rng.shuffle(clips)
    ks = list(TXT)
    out = []
    for rep in range(2):
        order = ks[:]
        rng.shuffle(order)
        for k in order:
            i = len(out)
            dur = DUR[k]
            tr = rng.randrange(len(TRACKS))
            v = dict(n=i, k=k, clip=clips[i % len(clips)], dur=dur, dy=(0, 70)[rep] if k not in ONES else (0, 160)[rep],
                     mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.10, -0.04), 3), track=tr,
                     ss=round(rng.uniform(5, max(6, track_len(TRACKS[tr]) - dur - 5)), 2), seed=rng.randrange(10 ** 6), **B.rand_box(rng))
            assert v["z"] <= 1.35 + 1e-6
            out.append(v)
    assert len({v["clip"] for v in out}) == len(out), "клипов меньше, чем роликов"
    return out


def dest_of(v, test=False):
    if test:
        return WORK / "test2" / f"br_neutral_t{v['k']:02d}.mp4"
    return OUT / f"br_neutral_{v['n'] + 1:03d}_1.mp4"


def main():
    test = "--test" in _ARGS
    WORK.mkdir(parents=True, exist_ok=True)
    rs = rows()
    if test:
        want = [1, 4, 12, 18, 21, 26]
        rs = [next(v for v in rs if v["k"] == k) for k in want]
    jobs = [(v, dest_of(v, test)) for v in rs]
    for _, d in jobs:
        d.parent.mkdir(parents=True, exist_ok=True)
    for k in sorted({v["k"] for v in rs}):                # все слои заранее — заодно проверка безопасной зоны
        for dy in sorted({v["dy"] for v in rs if v["k"] == k}):
            layer(k, dy)
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(lambda j: None if j[1].exists() else render(*j), jobs), 1):
            if i % 10 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} ({time.time() - t0:.0f} с)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
