#!/usr/bin/env python3
"""POST-2669 «тесты» (28.12): 10 текстволлов по ТЗ (Google Doc «текстволлы»), по рефам instagram.com/reel/DgdLm3dAqmK и DgDv3wmNmFi:
один селфи-кадр человека ~7 с, по центру — вся история мелким белым текстом, без продукта. «Музыка важна».
Фон — UGC Влада (gw/gwB/fr), у каждого ролика свой клип, кроп/зум ≤ 1,35, зеркало; текст — дословно ТЗ, по центру кадра
(белый + мягкая тень, как br70); музыка — свежие Pixabay 2026 без Content ID (2589), старт на громкой части.
  python build_2669_walls.py      -> 10 тестов в output/_work/2669/test
"""
import functools
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_br70_walls as M  # noqa: E402

B = M.B
WORK = ROOT / "output" / "_work" / "2669"
B.LAY = WORK / "layers"
FRESH = ROOT / "downloads" / "2589" / "music_fresh"
TRACKS = [str(FRESH / f) for f in (
    "dreampop_vocal_613622.mp3", "indiepop_644527.mp3", "lofi_strut_578499.mp3", "feelgood_vocal_634251.mp3",
    "hiphop_magic_628139.mp3", "partypop_624646.mp3", "funky_647887.mp3", "dancepop_611603.mp3",
    "hiphop_summer_567440.mp3", "indierock_592192.mp3")]
DUR = 7.0
TXT = {
    1: "a woman told me she took her husband to her office christmas party. one of her coworkers said, “i think it’s so sweet that you always remember her moisturizer when you travel.” she’d told everyone at work about it because it was one of those little things that made her feel loved.\nhe laughed and went “YEAH, BECAUSE I’LL NEVER HEAR THE END OF IT IF I FORGET.” 😭 then he started listing all the things she had to bring because of her eczema, like he’d been waiting all night for an audience.\nher coworker put her drink down and said, “that’s funny. when she tells that story, it’s about how much you care about her.”\nhe got quiet. on the drive home, she kept thinking about how proud she’d been to tell that story. she’d never heard his version before.",
    2: "my roommate broke up with her boyfriend last night. she cried for hours, made me delete their photos off her phone, and said she was finally entering her single era. i ordered pizza, gave her a whole speech about knowing her worth, and stayed up with her until 3.\ntell me why i walked into OUR KITCHEN this morning and HE WAS MAKING PANCAKES. 😭\nshe goes “oh hey, you remember josh, right?” girl, i remember josh. i spent two hours calling him emotionally unavailable on that exact couch. now he’s asking if i want blueberries and i have a group project due tomorrow.",
    3: "btw my manager asked why we kept missing deadlines and said he wanted everyone to be “completely honest.” my coworker came to the next meeting with a powerpoint called “what happened after we said it was ready.”\nhe had screenshots. he had timestamps. he had the message where our manager said “one tiny change” at 5:47 on a friday.\nthen he clicked to a slide called “the third pivot.” our manager interrupted to say there were only two.\nmy coworker said “right. this is the one you approved in a different group chat.” and clicked again.",
    4: "my manager asked us to track our time for a week because he “couldn’t see where the hours were going.” my coworker took it very seriously. on friday she shared her spreadsheet, and the biggest category was “waiting for approval.” every entry had his name next to it. he stared at it for a second and said, “i don’t think that counts as working time.” she said, “oh, should i tell the client we’ve been off since tuesday?”",
    5: "my boyfriend told me he wasn’t a birthday person, so i stopped expecting him to plan anything for mine. then his friend’s birthday came up and this man made a reservation, ordered a cake with a joke from HIGH SCHOOL on it, and texted me to ask which candles looked better. i said, “wait, i thought you hated doing birthday stuff.” he goes, “well, i wanted him to feel like somebody thought about it.” i don’t think he realized why i stopped helping him pick candles.",
    6: "my roommate said her ex was coming by to pick up the last of his stuff. i put his charger in a bag, moved my car so he could park, and went to my room to give them privacy. an hour later i heard a drill. i walked out and HE WAS PUTTING UP SHELVES IN HER ROOM. she goes, “we’re taking it slow.” i said “okay” and watched him ask her where WE keep the spare batteries.",
    7: "i sent twelve messages in our group project chat over two weeks. nobody answered. the morning it was due, one guy wrote “looks good!” on the slides i’d made and asked if we could all wear black so we’d look like a team. during the presentation, our professor asked how we’d divided the work. he said, “she’s better at explaining the process.” i opened the group chat and put my phone on the desk. suddenly he was amazing at explaining the process.",
    8: "i found out my ex was still in my family group chat three months after we broke up. my dad asked if anyone could help him move a dresser and my ex replied “i can do saturday.” i texted my mom separately like, “why is he still in there?” she said, “i thought you knew. he took you off spotify, so i figured you two had worked out who was keeping what.” apparently i got the air fryer and he got saturday mornings with my dad.",
    9: "my friend asked me to make her wedding invitations because “it’ll mean more coming from you.” i spent two weekends on them. when the actual invites went out, mine never came. i asked if she needed my new address and she said, “oh, we had to keep it small. i didn’t want you to feel like you had to bring a gift.” then she asked if i could use the same font for the seating chart. i opened the file and realized i was about to find out exactly how small.",
    10: "my boss started a weekly meeting called “no managers, just honest feedback.” then he joined the first one “just to listen.” ten minutes in, my coworker said we were all exhausted because every meeting ended with more work. he nodded, thanked her for being honest, and asked her to put together a plan for reducing meetings. she said, “sure, which meeting should i cancel so i have time to do that?” he said we’d discuss it in a separate meeting. nobody laughed except the intern.",
}
M.TXT, M.TRACKS, B.T = TXT, TRACKS, TXT
YC = 900                                                  # центр блока — середина кадра, чуть выше (как в рефах)


@functools.lru_cache(maxsize=None)
def layer(k: int, dy: int):
    """Вся история по центру кадра: строки ТЗ (\\n) — с новой строки, длинные — по ширине; кегль — самый крупный,
    при котором блок помещается в безопасную рамку (y 200–1540)."""
    from PIL import Image, ImageDraw
    from core import renderer as R
    from core.safe_zones import check_overlay
    from core.text_shadow import add_shadow
    B.LAY.mkdir(parents=True, exist_ok=True)
    png = B.LAY / f"w_t{k}_{dy}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    width = M.X_R - M.X_L - 20
    for px in range(44, 30, -2):
        lines = [ln for para in TXT[k].split("\n") for ln in M._lines(para, px, width)]
        h = int(px * M.PITCH) * len(lines)
        if h <= 1180:
            break
    font = R._load_font(px)
    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y0 = max(230, YC - h // 2 + dy)
    M._draw(img, d, lines, px, y0, "center", font)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=4, opacity=0.6, offset=(0, 2), grow=1, pad=0)
    bb = img.getbbox()
    x0, yy = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, yy, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {yy}")
    print(f"текст {k}: кегль {px}, строк {len(lines)}, y {yy}–{bb[3]}", flush=True)
    return png, x0, yy


M.layer = layer


REF = ROOT / "downloads" / "2669" / "music"            # звук самих рефов (юзер скачал 28.12): трек с начала, длина ролика = звук
REF_TR = {"12604": (str(REF / "ReelAudio-12604.mp3"), 7.33),   # реф DgDv3wmNmFi (муж на корпоративе), 7,37 с
          "98727": (str(REF / "ReelAudio-98727.mp3"), 6.70)}   # реф DgdLm3dAqmK (соседка), 6,71 с
K_TR = {k: ("12604" if k % 2 else "98727") for k in TXT}
FIX_CLIP = {1: "v_fr3_IMG_8085.mp4"}                     # первый клип был почти чёрный


def main() -> int:
    M.TRACKS[:] = [REF_TR["12604"][0], REF_TR["98727"][0]]
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2669)
    clips = [c for c, m in B.META.items() if c.startswith(M.VLAD) and (B.SRC / c).exists()]
    rng.shuffle(clips)
    rows = []
    for k in TXT:
        tr, dur = REF_TR[K_TR[k]]
        v = dict(n=k - 1, k=k, clip=FIX_CLIP.get(k, clips[k - 1]), dur=dur, dy=0, mirror=rng.random() < 0.5,
                 bri=round(rng.uniform(-0.14, -0.08), 3), track=M.TRACKS.index(tr),
                 ss=0.0, seed=rng.randrange(10 ** 6), **B.rand_box(rng))
        assert v["z"] <= 1.35 + 1e-6
        rows.append(v)
    for v in rows:
        layer(v["k"], 0)
    t0 = time.time()
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda v: M.render(v, out / f"2669_ref_t{v['k']:02d}.mp4"), rows))
    print(f"10 тестов за {time.time() - t0:.0f} с", flush=True)
    for v in rows:
        print(v["k"], v["clip"], Path(M.TRACKS[v["track"]]).stem, v["dur"], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
