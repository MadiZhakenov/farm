#!/usr/bin/env python3
"""1843 — русские текстволлы 6–9 с, 45 видео (ТЗ 24.11): 4 набора
  quests   15 × 7 с  (4 текста «взрослая жизнь по квестам», 4/4/4/3)
  story1   10 × 9 с  (3 истории: чашки / папа в машине / белое платье)
  story2   10 × 9 с  (2 истории: свечка в пельмень / початки кукурузы)
  theories 10 × 9 с  (3 теории: поездка / офисный чат / первое свидание)
Фон — исходники Влада (пул downloads/1781/pool, лица; у каждого ролика свой клип), звук — спокойные треки без Content ID, текст по центру
(шаблон build_1781_drops_walls: слои/раскладки/тень). Без планировщика уникальности: клип у каждого ролика свой + свой кроп/зеркало.
  python build_1843_ru_walls.py --test      -> по одному ролику на каждый из 12 текстов в output/_work/1843/test
  python build_1843_ru_walls.py --all       -> все 45 в output/1843_ru_<набор>_<N>"""
import argparse
import functools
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

WORK = ROOT / "output" / "_work" / "1843"
B.LAY = WORK / "layers"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = sorted(str(p) for p in NOCID.glob("*.mp3") if p.stat().st_size > 200000)[:8]

TXT = {
    1: "взрослая жизнь по квестам\nпервая работа — принеси опыт с первой работы\nснять квартиру — докажи, что заслуживаешь эту кухню\n"
       "собрать друзей — пришли три даты, получи ноль ответов\nвзять отпуск — отработай его до и после\n"
       "лечь пораньше — единственное свободное время жалко тратить на сон",
    2: "квест «найти квартиру»\nнайти за свой бюджет — «до метро 10 минут» на электричке\nпосмотреть фото — семь ракурсов чайника, ни одного окна\n"
       "пройти собеседование у хозяйки — кем работаешь и как часто к тебе приходит мама\nсказать «я подумаю» — поздравляем, квартиру уже сняли",
    3: "зарплата пришла. побудет недолго\nквартира — забрала свою долю первой\nстоматолог — «это мы пока только посмотрели»\n"
       "продукты — купила на неделю, на ужин всё равно нечего\nподписка — «я же её отменила» (не ту)\n"
       "деньги на себя — взяла кофе, теперь сижу с ним до последнего глотка. это досуг",
    4: "взрослая жизнь, уровень «ну ты же сама хотела»\nработать из дома — теперь ты и дома на работе\nжить одной — самой вытаскивать волосы из слива\n"
       "решать, что на ужин — каждый день. всю жизнь\nне спать до трёх — можно, мама уже ничего не скажет. в девять скажет тимлид",
    5: "у бабушки в серванте стояли чашки с золотым краем. она говорила «это для гостей», но по средам после работы пила из одной чай. "
       "я как-то спросила, кто сегодня придёт. она сказала «я». сегодня среда, я закрыла ноут и достала чашку, которую берегла с новоселья. "
       "ко мне тоже никто не придёт",
    6: "в детстве я видела из окна, как папа приехал с работы и ещё минут десять сидел в машине. я махала ему с балкона, он махал в ответ "
       "и сидел дальше. думала, он просто песню дослушивает. сейчас я уже семь минут сижу у подъезда. музыку даже не включала",
    7: "мама купила белое платье в день развода\n\nмне было 14. я думала, она перепутала поводы. вечером она попросила меня её сфоткать, "
       "только чтобы в кадр попали коробки у двери. «а то потом никто не поверит, что я сама всё собрала». на прошлой неделе я съехала от бывшего. "
       "мама приехала помочь и первым делом спросила «ну что, где будем фоткаться?»",
    8: "«по видео это всё равно не день рождения».\n\nмоя подруга, которая в полночь позвонила мне из другого города, поставила свечку в пельмень "
       "и велела загадать желание. потом двадцать минут держала телефон напротив пустого стула, пока резала торт. "
       "сказала, что это моё место и она просто поставила меня на громкую",
    9: "«после расставания просто перестань ему писать».\n\nмоя подруга, которая сказала пересылать ей всё, что я хочу ему отправить. "
       "на третий день я скинула «тебе хотя бы иногда меня не хватает?» она ответила «мне тебя не хватает каждый день. "
       "приезжай, я купила два початка кукурузы и не умею их варить»",
    10: "у меня теория, что в каждой поездке с друзьями один человек знает, где у всех паспорта. второй спрашивает «а где мы живём?» уже в самолёте. "
        "третий говорит «я тут один раз был» и водит вас кругами сорок минут. четвёртый молчит всю дорогу, а в последний день выдаёт «ну вообще я сюда не хотел»",
    11: "у меня теория, что в офисном чате есть четыре человека. тот, кто пишет «коллеги, маленький вопрос» и прикрепляет таблицу на семь вкладок. "
        "тот, кто ставит 👍 под сообщением об увольнении. тот, кто пишет «я голосом» и исчезает на два часа. "
        "и тот, кто отвечает на всё через секунду, но лично его никто никогда не видел",
    12: "у меня теория, что на первом свидании у всех своя версия «прошлые отношения я уже отпустил». один просто знает, что бывшая в Тбилиси. "
        "второй случайно в курсе, что она туда прилетела во вторник. третий говорит «я не слежу» и поправляет тебя: «она с ним ещё в мае начала общаться»",
}
B.T = TXT
SETS = [("quests", 15, 7.0, [1, 2, 3, 4]), ("story1", 10, 9.0, [5, 6, 7]), ("story2", 10, 9.0, [8, 9]), ("theories", 10, 9.0, [10, 11, 12])]
COUNT = {s[0]: s[1] for s in SETS}
_orig_lines = B.lines_of


@functools.lru_cache(maxsize=None)
def lines_ru(text: str, px: int, wrap: int = 800) -> tuple:
    """Абзацы (перевод строки) сохраняются, внутри абзаца — перенос по ширине."""
    out = []
    for para in text.split("\n"):
        if not para.strip():
            if out:
                out.append("")
            continue
        out += list(_orig_lines(para, px, wrap))
    return tuple(out)


B.lines_of = lines_ru

# ---------- визуал по рефу (instagram.com/reel/DV2G7E-iEvD): мелкий белый TikTok Sans, заголовок по центру сверху, список слева в середине ----------
from PIL import Image, ImageDraw  # noqa: E402
import numpy as np  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402
REF_AUDIO = ROOT / "downloads" / "1843" / "ref" / "audio.wav"
LIST_TEXTS = {1, 2, 3, 4}
PX, PITCH = 44, 1.32
X_L, X_R = 140, 940


def _draw(img, d, lines, px, y, align, font, left=X_L, width=X_R - X_L):
    for ln in lines:
        if ln:
            lw = B.A._line_width_mixed(ln, font, px, 0)
            x = left if align == "left" else int(left + (width - lw) / 2)
            B.A._draw_line_mixed(img, d, x, y, ln, font, px, 0)
        y += int(px * PITCH)
    return y


@functools.lru_cache(maxsize=None)
def layer2(k: int, px_unused=0, cy_unused=0, wrap_unused=0):
    B.LAY.mkdir(parents=True, exist_ok=True)
    png = B.LAY / f"ref_t{k}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font = R._load_font(PX)
    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    text = TXT[k]
    width = X_R - X_L - 20
    if k in LIST_TEXTS:                                           # заголовок по центру сверху, пункты слева ниже (как в рефе)
        head, *body = text.split("\n")
        y = _draw(img, d, list(_orig_lines(head, PX, width)), PX, 340, "center", font)
        lines = []
        for ln in body:
            lines += list(_orig_lines(ln, PX, width))
        _draw(img, d, lines, PX, max(y + 110, 700), "left", font)
    else:                                                         # абзац (и заголовок-цитата) по центру сверху
        lines = []
        for para in text.split("\n"):
            lines += [""] if not para.strip() else list(_orig_lines(para, PX, width))
        _draw(img, d, lines, PX, 330, "center", font)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=4, opacity=0.55, offset=(0, 2), grow=1, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


B.layer = layer2


def render(v: dict, dest: Path) -> None:
    dur = v["dur"]
    nf = int(round(dur * B.FPS))
    png, tx, ty = layer2(v["k"])
    rng = random.Random(v["seed"])
    mus, ss = str(REF_AUDIO), 0.0                          # звук из рефа (Instagram DV2G7E-iEvD), с начала
    nfr = B.META[v["clip"]]["n"]
    head = f"[0:v]fps={B.FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    if nfr >= nf:
        vf = head + f",trim=end_frame={nf},setpts=PTS-STARTPTS[bg];"
    else:                                                  # короткий клип: вперёд -> назад -> вперёд
        vf = (head + ",tpad=stop_mode=clone:stop_duration=0.2,split=3[f][r][g];[r]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[rv];"
              f"[g]trim=start_frame=1,setpts=PTS-STARTPTS[f2];[f][rv][f2]concat=n=3:v=1:a=0,trim=end_frame={nf},setpts=PTS-STARTPTS[bg];")
    fc = (vf + f"[bg][1:v]overlay={tx}:{ty}[v];[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,"
          f"afade=t=out:st={dur - 0.4:.3f}:d=0.4,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(B.SRC / v["clip"], crop=crop, resize=(B.W, B.H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
                    "-r", str(B.FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


VLAD = ("v_gw", "v_fr")                     # только исходники Влада


def rows():
    rng = random.Random(1843)
    clips = [c for c, m in B.META.items() if m["src"] == "vlad" and (B.SRC / c).exists()]
    rng.shuffle(clips)
    lays = {k: B.layouts(k) for k in TXT}
    out, ci = [], 0
    for name, cnt, dur, texts in SETS:
        for i in range(cnt):
            k = texts[i % len(texts)]
            c = clips[ci % len(clips)]
            ci += 1
            px, cy, wrap = rng.choice(lays[k])
            v = dict(set=name, n=i, k=k, clip=c, px=px, cy=cy, wrap=wrap, dur=dur, mirror=rng.random() < 0.5,
                     bri=round(rng.uniform(-0.10, -0.04), 3), track=rng.randrange(len(TRACKS)), seed=rng.randrange(10 ** 6), **B.rand_box(rng))
            assert v["z"] <= 1.35 + 1e-6
            out.append(v)
    # 26.11 Карина: «нужно оставить только от Влада». Метка src=vlad в пуле 1781 ошибочно включает хуки креаторов
    # GAINS (Dropbox «UGC Hooks footage»: Edvard K / Taryn Hall / cody_willis / ilianniaangel). Влад = gw/gwB (Global Work)
    # и fr2/fr3 (Face reactions). Такие ролики получают неиспользованный клип Влада (остальные не меняются).
    used = {v["clip"] for v in out}
    spare = [c for c in clips if c.startswith(VLAD) and c not in used]
    for v in out:
        if not v["clip"].startswith(VLAD):
            v["clip"] = spare.pop(0)
    assert all(v["clip"].startswith(VLAD) for v in out)
    return out


def dest_of(v, test=False):
    if test:
        return WORK / "test" / f"1843_ru_t{v['k']:02d}_{v['set']}.mp4"
    return ROOT / "output" / f"1843_ru_{v['set']}_{COUNT[v['set']]}_v2" / f"1843_ru_{v['set']}_{v['n'] + 1:03d}_1.mp4"


def main():
    test = "--test" in _ARGS
    WORK.mkdir(parents=True, exist_ok=True)
    rs = rows()
    if test:
        seen, pick = set(), []
        for v in rs:
            if v["k"] not in seen:
                seen.add(v["k"])
                pick.append(v)
        rs = pick
    jobs = [(v, dest_of(v, test)) for v in rs]
    for _, d in jobs:
        d.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        for i, _ in enumerate(ex.map(lambda j: None if j[1].exists() else render(*j), jobs), 1):
            if i % 5 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} ({time.time() - t0:.0f} с)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
