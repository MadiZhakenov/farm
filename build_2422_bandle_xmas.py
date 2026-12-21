#!/usr/bin/env python3
"""POST-2422 Bandle — рождественские текстволлы (ТЗ «Девушка в кафе»: 1–7 девушка одна в кафе, 8–15 пары/друзья/семья),
600 TT + 600 YT + 20 IG × 12 с. Формула — одобренные текстволлы 2190 (build_2190_bandle_walls.py, стиль «line»: белый
с тонкой обводкой, весь текст одним экраном, один кегль на все тексты, переносы по смыслу), без белых плашек (юзер 18.12).
Фон — новый контент Карины 17.12 (Я.Диск «бандл»): IMG_1015 — девушка в рождественском свитере в кафе у ноутбука,
IMG_1011 — вид из-за плеча на ноутбук с Bandle; прокси downloads/2422/proxy (4K HEVC 60 → 1080×1920 30).
Для 8–15 в тестах ещё дуэт «Алекс + мама» из 2190 (B01–B07).
Звук — первый слой настоящей песни из записи раунда Bandle (как 2190), −14 LUFS.

  python build_2422_bandle_xmas.py --test   → output/_work/2422/test
"""
from __future__ import annotations

import argparse
import random
import subprocess
import json
import functools
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2190_bandle_walls as B  # noqa: E402

T = [
    "i booked a solo trip the week before christmas and forgot to plan for the part where it gets dark at 4pm. so i’m in a café with a tiny christmas tree on my table, playing Bandle and texting my sister that i’m “out doing stuff.” she asked what stuff. i sent her the drums. she got it before i did and sent back “merry christmas to me.” listen. did you get it that fast too?",
    "i’m alone in a café abroad and i’ve used up all three words i know in this language ordering a coffee. there’s a little santa on my table and my hotel room won’t be ready for another hour, so i opened Bandle. i got the song on bass and almost said it out loud to the empty chair across from me. anyway, you’re sitting there now. can you get it before the bass comes in?",
    "i ducked into this café to get out of the rain and ordered a christmas pastry by pointing at it. still no clue what’s inside, so i opened Bandle while i waited. the drums sounded exactly like the song my mom always played while we put up the tree. i almost texted her before the bass came in and i realized i was thinking of a completely different song. please tell me what you thought it was on the drums.",
    "the waiter at this café asked if i was waiting for someone and i said “yeah” because somehow that felt easier than saying i’m spending the week before christmas alone in another country. anyway, i opened Bandle to look busy and now i actually need to know what song this is. my imaginary friend is twenty minutes late. can you guess it before the vocals or are we both sitting here until they show up?",
    "i thought a solo trip before christmas would make me feel like the girl in a holiday movie. so far i’ve walked past the same bakery three times and accidentally ordered two coffees. i put the second one across from me and opened Bandle. then my mom called, asked who the other coffee was for, and guessed the song through my phone speaker before i did. would you have beaten her?",
    "my best friend gave me one rule for my solo christmas trip. “if you get bored, go sit somewhere you can people-watch.” so i picked a café with a window seat and spent twenty minutes watching a guy outside try to fit a christmas tree into a hatchback. then i opened Bandle and got stuck between two songs. she’s asleep back home, so i need a second opinion. what did the drums make you think of first?",
    "i’ve got forty minutes before my train, it’s freezing outside, and this café has been playing its christmas playlist since i sat down. i opened Bandle for one round, heard the drums, and knew i’d heard them somewhere today. it took me until the bass to realize i’d been tapping along to that exact song in this café ten minutes ago. chat, can you get it faster without the advantage of being trapped in here?",
    "my boyfriend told my entire family he could beat my mom at Bandle while we were putting up the christmas tree. bad idea. she spent twenty years driving me to school with the radio on and used to guess the song before the DJ finished talking. he took his sweater off after round two because he was “getting too warm.” my mom is still in her christmas slippers and hasn’t even put her cookie down. listen to these drums. are you getting it before she does?",
    "my sister got mad because i played “her song” while we were wrapping christmas presents. i asked what made it hers and she said “you know what you did.” i genuinely did not. then it came up on Bandle and she guessed it on the bass. turns out i sang it at my middle school talent show after promising i’d help her rehearse it for hers. she’s been holding this grudge since 2009. okay, now listen. which instrument gave it away for you?",
    "my dad said he was skipping christmas game night because he had “a lot to do in the kitchen.” ten minutes later we heard him yell the answer to our Bandle round over the sound of the mixer. we gave him a point. he yelled “i’m not playing.” he’s now winning 3–1 from a different room and just asked us to turn the bass up. if he takes the last round, do we give him the prize or make him come sit down to earn it?",
    "my mom gave my boyfriend the good scissors and gave me the ones that chew through christmas wrapping paper. i’ve been her daughter for 27 years. he’s been here for two christmases. so i challenged him to Bandle and said winner gets the scissors. i recognized the song on the drums, he said the title before i could get it out, and now my mom’s saying “well, he did say it first.” be honest, did you know it from the drums too or am i just bitter?",
    "my roommate said we should each pick three songs for the christmas party so nobody could complain about the playlist. then she heard the drums on Bandle and went “oh, i hate this one.” two instruments later she knew the title, the artist, and exactly where the singer takes a breath. i checked the playlist. she’d quietly added it three hours ago. anyway, listen to the clip. at what instrument would you have started singing along and exposed yourself?",
    "my mom and her sister haven’t agreed on who gets to pick the music at christmas in about fifteen years. tonight my aunt heard one round of Bandle and said “that’s the song you played on repeat when you got dumped.” my mom said “wrong boyfriend, right song” and went back to putting bows on presents. i wanted to ask a follow-up but apparently we’re all just moving on to the next round. how early did you get it? my aunt barely let the drums finish.",
    "i made a five-song christmas party quiz because my cousins keep saying they could name anything from the 2000s. first round on Bandle, everyone’s yelling over each other. by round four my cousin is asking if humming counts as an answer. by round five his girlfriend has quietly taken the score sheet away from him. anyway, same rules for you. one point per title. take it up with my cousin if you want points for humming. what’d you get out of five?",
    "my boyfriend and i agreed to do one Bandle round before we finished putting up the christmas tree. i got it on the guitar and he said it didn’t count because i’d heard him play the song in the car that morning. i said that’s literally how knowing songs works. he’s now looking for a rematch while holding the tree topper hostage. listen to the round. would you give me the point, and what instrument did you get it on?",
]
CAFE, FAMILY = range(0, 7), range(7, 15)

# переносы по смыслу: предложение → новая строка; фразы — по запятым и перед союзами/кавычкой; внутри длинной фразы
# перенос нельзя после служебного слова («the», «my», «to» …), чтобы оно не висело в конце строки
CONJ = {"and", "but", "because", "so", "then", "while", "when", "before", "until", "after", "or", "if", "like", "who",
        "where", "since", "than", "without"}
STICKY = {"a", "an", "the", "my", "her", "his", "your", "our", "their", "its", "to", "of", "in", "on", "at", "for", "with",
          "from", "i", "i’m", "i’d", "i’ve", "is", "was", "be", "it", "that", "this", "these", "one", "two", "three", "no",
          "we", "he", "she", "you", "they", "by", "up", "as", "are", "were", "into", "out", "did", "do", "had", "has",
          "have", "been", "just", "all", "can", "could", "would", "make", "go", "and", "but", "so", "or", "if", "how", "what",
          "who", "where", "when", "before", "after", "until", "because", "while", "than", "like", "about", "said", "says",
          "won’t", "can’t", "didn’t", "hasn’t", "haven’t", "it’s", "he’s", "she’s", "we’re", "you’re", "that’s", "there’s",
          "what’s", "mom’s", "everyone’s", "i’ll", "twenty", "forty", "fifteen", "ten", "five", "four", "27", "christmas",
          "middle", "window", "hotel", "wrapping", "talent", "score", "tree", "phone", "imaginary", "empty", "tiny",
          "little", "same", "second", "different", "good", "entire", "last", "next", "other", "exact", "solo", "holiday",
          "game", "party", "five-song", "each", "completely", "every", "not", "get", "got", "put", "turn", "show", "take",
          "takes", "cookie", "sweater", "very", "more", "most", "any", "some", "an", "per", "even", "also", "still",
          "almost", "already", "actually", "really", "literally", "quietly", "accidentally", "exactly", "always", "barely",
          "genuinely", "somehow", "apparently", "texted", "texting", "told", "gave", "sent", "asked", "heard", "played",
          "spent", "picked", "used", "made", "need", "want", "keep", "try", "let", "help", "rehearse", "beat", "guess",
          "guessed", "knew", "know", "think", "thought", "realized", "challenged", "recognized", "checked", "added",
          "holding", "looking", "putting", "finished", "playing", "driving", "watching", "tapping", "thinking", "spending",
          "waiting", "sitting", "being", "opened", "ordered", "booked", "walked", "selling", "bandle", "tree"}
NOSPLIT_BEFORE = {"to"}
HARD = {"a", "an", "the", "my", "her", "his", "your", "our", "their", "its", "to", "of", "in", "on", "at", "for", "with",
        "from", "by", "into", "i", "i’m", "i’d", "i’ve", "i’ll", "we", "he", "she", "they", "this", "these", "per", "no",
        "twenty", "forty", "fifteen", "ten", "27", "three", "two", "five", "four", "christmas", "knowing", "middle", "imaginary", "empty",
        "tiny", "little", "same", "second", "different", "good", "entire", "exact", "solo", "holiday", "five-song",
        "completely", "hotel", "window", "talent", "score", "and", "but", "because", "so", "then",
        "while", "when", "before", "after", "until", "or", "if", "like", "than", "since", "without", "about", "over",
        "through", "across", "around", "between", "under", "is", "was", "were", "are", "be", "been", "has", "have", "had",
        "did", "do", "does", "can", "could", "would", "should", "will", "won’t", "can’t", "didn’t", "hasn’t", "haven’t",
        "it’s", "he’s", "she’s", "we’re", "you’re", "that’s", "there’s", "what’s", "mom’s", "everyone’s", "she’d"}
NOBREAK_BEFORE = {"it", "me", "him", "them", "us", "up", "out", "down", "off", "back", "too", "along", "away", "was", "busy", "topper"}            # «want to know», «get out» — «to» после глагола не отрываем в новую фразу


def auto_ph(text: str) -> str:
    sents = re.split(r"(?<=[.?!])(?:[”\"])?\s+(?=\S)", text)
    # re.split съедает закрывающую кавычку — собираем заново по исходному тексту
    out_s, pos = [], 0
    for s in sents:
        s0 = text.index(s[:12], pos)
        nxt = text.find(sents[sents.index(s) + 1][:12], s0 + len(s)) if sents.index(s) + 1 < len(sents) else len(text)
        out_s.append(text[s0:nxt].strip())
        pos = nxt
    res = []
    for s in out_s:
        ws = s.split()
        phrases, cur = [], []
        for i, w in enumerate(ws):
            lw = w.lower().strip("“”\",.?!")
            if cur and (w.startswith("“") or (lw in CONJ and lw not in NOSPLIT_BEFORE and len(cur) >= 3)):
                phrases.append(cur)
                cur = []
            cur.append(w)
            if w.endswith(",") and i < len(ws) - 1:
                phrases.append(cur)
                cur = []
        if cur:
            phrases.append(cur)
        ph_s = []
        for ph in phrases:
            parts = [ph[0]]
            for a, b in zip(ph, ph[1:]):
                sep = " " if a.lower().strip("“”\",.?!") in STICKY else " ^ "
                parts.append(sep + b)
            ph_s.append("".join(parts))
        res.append(" | ".join(ph_s))
    return " || ".join(res)


PH = [auto_ph(t) for t in T]


def pack(k: int, px: int, style: str):
    """Переносы динамикой (как brk_cost в 1812): строки ровные, перенос — на границе фразы (даром) или внутри фразы
    (штраф), но никогда после служебного слова; одинокое слово в последней строке предложения — большой штраф."""
    mw = B.maxw(style, px)
    lines, ends = [], []
    for sent in B.sentences(k):
        ws, phrase_end = [], []
        for ph in sent:
            pw = B.words(ph).split()
            ws += pw
            phrase_end += [False] * (len(pw) - 1) + [True]
        n = len(ws)
        best = [0.0] + [float("inf")] * n
        prev = [0] * (n + 1)
        for j in range(1, n + 1):
            for i in range(j - 1, -1, -1):
                line = " ".join(ws[i:j])
                w = B.line_w(line, px)
                if w > mw:
                    if j - i == 1:
                        return None
                    break
                if i > 0 and not phrase_end[i - 1]:
                    pw_ = ws[i - 1].lower().strip("“”\",.?!")
                    nw_ = ws[i].lower().strip("“”\",.?!")
                    if pw_ in HARD or nw_ in NOBREAK_BEFORE:
                        continue
                    brk = 7.0 if pw_ in STICKY else 4.0
                else:
                    brk = 0.0
                if j == n:
                    c = (6.0 if j - i == 1 and n > 1 else 0.0) + (2.0 if w < 0.33 * mw and n > 2 else 0.0)
                else:
                    c = 10.0 * ((mw - w) / mw) ** 2 + (4.0 if j - i == 1 else 0.0)
                tot = best[i] + c + brk + 1.0
                if tot < best[j]:
                    best[j], prev[j] = tot, i
        if best[n] == float("inf"):
            return None
        cut, j = [], n
        while j > 0:
            cut.append((prev[j], j))
            j = prev[j]
        for i, j in reversed(cut):
            lines.append(" ".join(ws[i:j]))
        ends.append(len(lines))
    return tuple(lines), tuple(ends)


B.pack = pack
B.T, B.PH = T, PH
for _k in range(len(T)):
    assert " ".join(B.words(p) for s in B.sentences(_k) for p in s).split() == T[_k].split(), _k

WORK = ROOT / "output" / "_work" / "2422"
B.WORK, B.LAY = WORK, WORK / "layers"
B.SRC = ROOT / "downloads" / "2422" / "proxy"
CAFE_CLIPS = {"IMG_1015": 1591, "IMG_1011": 2096}               # лицо / экран ноутбука из-за плеча
FACE, SCREEN = "IMG_1015", "IMG_1011"
DUO = {"B01": 467, "B02": 682, "B03": 388, "B04": 454, "B05": 437, "B06": 519, "B07": 411}
HEAD = 30
NF = B.NF


# IG — новогодняя музыка Pixabay без Content ID (юзер 18.12: «в инст нг, остальное бандла звук»; «не хиты, с Pixabay,
# бесплатная и без Content ID»). Проверено по ld+json страницы трека 18.12: поля «Content ID Registered» нет.
MUSIC_IG = ROOT / "downloads" / "2422" / "music_ig"
_audio_2190 = B.audio_wav


def audio_wav(clip: str, ss: float, dest: Path) -> float:
    if not clip.startswith("px_"):
        return _audio_2190(clip, ss, dest)
    src = MUSIC_IG / f"{clip}.mp3"
    af = f"atrim=0:{B.DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.25,afade=t=out:st={B.DUR - 0.6:.3f}:d=0.6"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", str(src), "-vn",
                        "-af", f"{af},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", str(src), "-vn",
                    "-af", f"{af},{ln},aresample=44100", "-ac", "2", str(dest)], check=True)
    return B.lufs_of(dest)


B.audio_wav = audio_wav


@functools.lru_cache(maxsize=None)
def ig_tracks() -> tuple[tuple[str, float], ...]:
    out = []
    for f in sorted(MUSIC_IG.glob("px_*.mp3")):
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                 capture_output=True, text=True).stdout)
        out.append((f.stem, d))
    return tuple(out)


def seg(rng, clip, nf, nmax, z0=1.0, z1=1.18):
    return dict(clip=clip, f0=rng.randint(HEAD, nmax - HEAD - nf), nf=nf, **B.rand_box(rng, rng.uniform(z0, z1)))


def variant(rng: random.Random, plat: str, n: int, k: int, bg: str) -> dict:
    """bg: take — лицо 12 с одним дублем; face_screen — лицо 6 с → экран 6 с; screen_face — экран 4 с → лицо 8 с;
    duo_cuts / duo_take — дуэт 2190 (только тексты 8–15)."""
    if bg == "take":
        segs = [seg(rng, FACE, NF, CAFE_CLIPS[FACE])]
    elif bg == "face_screen":
        segs = [seg(rng, FACE, 180, CAFE_CLIPS[FACE]), seg(rng, SCREEN, 180, CAFE_CLIPS[SCREEN], 1.0, 1.1)]
    elif bg == "screen_face":
        segs = [seg(rng, SCREEN, 120, CAFE_CLIPS[SCREEN], 1.0, 1.1), seg(rng, FACE, 240, CAFE_CLIPS[FACE])]
    elif bg == "duo_take":
        c = rng.choice([c for c, nf in DUO.items() if nf - 35 >= NF])
        segs = [dict(clip=c, f0=rng.randint(20, DUO[c] - 15 - NF), nf=NF, **B.rand_box(rng, rng.uniform(1.0, 1.2)))]
    else:
        cs = rng.sample(sorted(DUO), 4)
        za = rng.uniform(1.0, 1.12)
        zb = min(B.ZMAX, za + rng.uniform(0.12, 0.2))
        segs = [dict(clip=c, f0=rng.randint(20, DUO[c] - 15 - 90), nf=90, **B.rand_box(rng, za if i % 2 == 0 else zb))
                for i, c in enumerate(cs)]
    rr = B.rounds()
    r = rr[rng.randrange(len(rr))]
    ss = round(r["t0"] + rng.uniform(0.0, min(2.0, r["run"] - B.DUR - 0.3)), 2)
    if plat == "IG":                                        # IG — новогодняя музыка Pixabay вместо песни Bandle
        stem, d = ig_tracks()[n % len(ig_tracks())]
        r = dict(song=f"Pixabay {stem[3:]}", clip=stem)
        ss = round(rng.uniform(2.0, d - B.DUR - 3.0), 2)
    v = dict(plat=plat, n=n, k=k, mode=1, style="line", bg=bg, segs=segs, mirror=False,
             bri=round(rng.uniform(-0.05, -0.02), 3), cy=rng.choice(B.cys(k, 1, "line")), song=r["song"], gclip=r["clip"],
             ss=ss)
    assert all(s["z"] <= B.ZMAX + 1e-6 for s in segs)
    return v


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    px = B.px_of(1, "line")
    print("кегль", px, "строк", [len(B.pages(k, px, 1, "line")[0]) for k in range(len(T))], flush=True)
    for k in range(len(T)):
        print(k + 1, " / ".join(B.pages(k, px, 1, "line")[0]), flush=True)
    grid = [(0, "take", "TT"), (2, "face_screen", "TT"), (4, "screen_face", "YT"), (6, "take", "IG"),
            (7, "duo_cuts", "TT"), (9, "take", "YT"), (10, "face_screen", "TT"), (12, "duo_take", "TT")]
    rng = random.Random(2422)
    rows = [variant(rng, plat, k, k, bg) for k, bg, plat in grid]

    def one(v):
        dest = out / f"2422_t{v['k'] + 1:02d}_{v['bg']}_{v['plat'].lower()}.mp4"
        B.render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["song"], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


# ---------------- партия (юзер 18.12: «сам реши или миксуй в зависимости от контекста и запускай») ----------------
COUNTS = {"TT": 600, "YT": 600, "IG": 20}
BG_CAFE = ["take", "face_screen", "screen_face"]
# тексты 8–15: где парень/мама/вся семья играют вместе — чаще дуэт «Алекс + мама»; сестра, соседка, мама с тётей — чаще
# девушка в кафе (рассказывает от первого лица)
DUO_HEAVY = {7, 9, 10, 13, 14}
BG_DUO_HEAVY = ["duo_take", "duo_cuts", "take", "duo_cuts", "duo_take", "face_screen"]
BG_DUO_LIGHT = ["take", "face_screen", "duo_take", "screen_face", "take", "duo_cuts"]


def bg_of(k: int, r: int) -> str:
    if k in CAFE:
        return BG_CAFE[(r + k) % 3]
    return (BG_DUO_HEAVY if k in DUO_HEAVY else BG_DUO_LIGHT)[(r + k) % 6]


def plan() -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 24221, "YT": 24222, "IG": 24223}[plat])
        for i in range(COUNTS[plat]):
            k = i % len(T)
            rows.append(variant(rng, plat, i, k, bg_of(k, i // len(T) + (1 if plat == "YT" else 0))))
    return rows


def out_path(v: dict) -> Path:
    plat = v["plat"]
    return ROOT / "output" / f"2422_bandle_{plat}_{COUNTS[plat]}" / f"2422_bandle_{plat.lower()}_{v['n'] + 1:04d}_1.mp4"


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    from core import preflight as PF
    rows = plan()
    errs = PF.check_plans(rows) + [e for p in ("TT", "YT") for e in PF.check_folder(f"2422_bandle_{p}_{COUNTS[p]}", None)]
    if errs:
        print("preflight:", errs[:10], flush=True)
        return 1
    cl = Claims(WORK / "claims")
    prog = Progress("build_2422_bandle_xmas.py")
    px = B.px_of(1, "line")
    for k in range(len(T)):                                    # слои заранее (заодно проверка безопасной зоны)
        for cy in B.cys(k, 1, "line"):
            B.layer(k, 1, 0, cy, "line")
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                B.render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], v["bg"])
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2422 Bandle рождественские текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, кегль {px}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--ph", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.ph:
        for p in PH:
            print(p, "\n")
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return test() if a.test else 0


if __name__ == "__main__":
    raise SystemExit(main())
