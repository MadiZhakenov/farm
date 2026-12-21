#!/usr/bin/env python3
"""POST-2170 OneState KR «подпись сверху — геймплей в середине — комментарий снизу» (Format 5), 7 с, STATEDQVH.
ТЗ 10.12: 1000 TT + 1000 YT, по 200 в папке; самые динамичные моменты; промокод и плашка OneState.

Повтор формата 1806 (там: белый фон, комментарий как в X, 9 с) → новая вариация:
  - 22 пары ТЗ (подпись очевидца сверху + реакция-комментарий), дословно, переносы — по смыслу;
  - 7 с: 2–3 динамичных момента (погони/полиция/такси/работы, машины, город 1.3 с дрона);
  - два вида вперемешку: «light» — белый фон как у клиента, «dark» — тёмный; комментарий — как в TikTok
    (аватар и ник размыты, «답글 달기», сердечко с числом), выезжает снизу;
  - баннер STATEDQVH + «→ $10,000 게임머니» (как в одобренном 1806), тихая музыка OneState.

  python build_2170_os_comment.py --test
  python build_2170_os_comment.py --batch --jobs 6 [--reverse]
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1806_os_comment as M  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS, SR = M.W, M.H, M.FPS, M.SR
NF = 7 * FPS
M.NF = NF                                               # build_audio из 1806 берёт длину отсюда
ID = "2170"
WORK = ROOT / "output" / "_work" / ID
D = M.D
PER = 200
COUNTS = {"TT": 1000, "YT": 1000}
CAP_Y, BAND_Y, BAND_H, CARD_Y = M.CAP_Y, M.BAND_Y, M.BAND_H, M.CARD_Y
BAN_W, BAN_Y, MONEY_Y, X0, X1 = M.BAN_W, M.BAN_Y, M.MONEY_Y, M.X0, M.X1
FB, FR = M.FB, M.FR

# ---- тексты ТЗ (дословно): (подпись сверху — строки по смыслу, комментарий) ----
PAIRS = [
    (["맨날 구경만 한다는 사람이", "제일 바쁨"], "구경하러 온 사람 맞냐고 ㅋㅋ"),
    (["잠깐 들렀다 간다던", "사람 근황"], "나도 맨날 잠깐만 한다고 함 ㅋㅋ"),
    (["나 잠깐 딴 데 봤는데", "벌써 이럼"], "아니 그사이에 뭔 일이 있었던 거임"),
    (["저기서 나만", "상황 파악 못 함?"], "두 번 봤는데 더 모르겠음 ㅋㅋ"),
    (["분명 시작은", "평화로웠거든요"], "평화로운 부분 어디 갔냐 ㅋㅋ"),
    (["이쯤 되면 먼저 집에 가는", "사람이 이김"], "난 진작 집 갔음 ㅋㅋ"),
    (["아무 일도 없었다고 하기엔", "영상이 너무 선명함"], "이거 누가 찍어둔 게 제일 웃김"),
    (["누가 봐도", "계획이 있었던 사람들"], "계획이 있었어요? ㅋㅋ"),
    (["다들 처음엔", "자신감이 넘쳤음"], "초반에만 자신감 있는 거 개웃김"),
    (["나였으면 일단", "모르는 척함"], "일단 서로 모르는 사이임 ㅋㅋ"),
    (["여기서 제일 침착한 사람은", "영상 찍는 사람임"], "찍는 사람 안 웃는 게 신기함"),
    (["저 상황에서 끝까지", "구경하는 사람이 꼭 있음"], "그게 저예요 ㅋㅋ"),
    (["단톡방에 설명 없이", "올라온 영상"], "설명 좀 해봐 ㅋㅋㅋㅋ"),
    (["친구가 “아까 개웃겼음” 하고", "보낸 영상"], "이걸 말로 설명 못 하긴 해 ㅋㅋ"),
    (["처음엔 한 명만 보다가", "결국 화면 전체 봄"], "이거 볼 때마다 다른 데 보게 됨"),
    (["이 영상 끝나고 다들", "아무렇지 않은 척했을 듯"], "아무 일 없었다는 듯이 가는 게 웃김"),
    (["친구가 “다 끝났어”라고", "보낸 영상임"], "끝난 거 맞아요?"),
    (["정작 저기 있는 사람들은", "다 진지함"], "아무도 안 웃는 게 더 웃김 ㅋㅋ"),
    (["나 지금 이걸", "몇 번째 보고 있는 거지"], "한 번만 더 본다 하고 또 봄"),
    (["다음 장면이 예상된다고", "생각했던 나"], "진짜 저렇게 될 줄은 몰랐음 ㅋㅋ"),
    (["여기서 끊으면 나머지는", "누가 알려줌"], "풀영상 어디 있음"),
    (["나 여기 있었으면", "웃다가 아무것도 못 함"], "난 보는 것만으로도 웃김 ㅋㅋ"),
]
LOOK = {"light": dict(bg=(255, 255, 255), fg=(10, 10, 12), sub=(120, 124, 130), card=(255, 255, 255), edge=(225, 226, 230)),
        "dark": dict(bg=(14, 14, 16), fg=(245, 245, 247), sub=(150, 152, 158), card=(30, 30, 34), edge=(52, 52, 58))}
AGO = ["2시간 전", "5시간 전", "1일 전", "3일 전", "6일 전", "1주 전"]
LIKES = ["1,204", "873", "2.1만", "4,592", "312", "1.3만", "9,870", "655"]


# ---- динамичные моменты: (файл, a, b, скорость) — погони/полиция/такси/работы из 1806 + движ 1.3 ----
def pool() -> list[tuple]:
    out = [tuple(m) for k in ("chase", "work") for m in M.MOMENTS.get(k, [])]
    g13 = "downloads/1806/g13/The State Renovation Has Begun/"
    out += [(g13 + "Movie_998.mp4", 0.5, 12.9, 1.0), (g13 + "Movie_901_f.mp4", 0.2, 14.4, 1.0),
            (g13 + "Movie_900_f.mp4", 0.2, 14.2, 1.0)]
    return out


POOL = pool()


def variant(rng: random.Random, pair: int, look: str) -> dict:
    n = rng.choice([2, 3, 3])
    lens = [NF // n] * n
    lens[-1] += NF - sum(lens)
    pieces = []
    for f, a, b, sp in rng.sample(POOL, len(POOL)):
        if len(pieces) == n:
            break
        L = lens[len(pieces)]
        t0 = M.clean_t0(rng, f, a, b, L / FPS * sp)
        if t0 is not None and f not in [x[0] for x in pieces]:
            pieces.append((f, t0, L, sp))
    if len(pieces) < n:
        raise RuntimeError("не набрал моментов")
    return dict(pair=pair, look=look, pieces=pieces, zoom=round(rng.uniform(1.0, 1.15), 3), xoff=rng.uniform(0.2, 0.8),
                cap_px=rng.choice([60, 64, 68]), card_n=rng.randint(22, 40), person=rng.randrange(len(M.NAMES)),
                seed=rng.randrange(10 ** 9), music=rng.randrange(len(M.MUSIC)), moff=rng.uniform(0, 40),
                ago=rng.randrange(len(AGO)), likes=rng.randrange(len(LIKES)))


# ---------------- картинки ----------------
def static_png(v: dict, dest: Path) -> None:
    """Холст 1080×1920 цвета вида: подпись сверху + «→ $10,000 게임머니» под баннером."""
    c = LOOK[v["look"]]
    im = Image.new("RGB", (W, H), c["bg"])
    d = ImageDraw.Draw(im)
    lines = PAIRS[v["pair"]][0]
    px = M.fit_px(lines, FB, v["cap_px"], X1 - X0 - 50)
    f = M.font(FB, px)
    lh = int(px * 1.28)
    y0 = BAND_Y - 26 - lh * len(lines)
    for i, s in enumerate(lines):
        d.text(((W - M.text_w(f, s)) // 2, y0 + i * lh), s, font=f, fill=c["fg"])
    fm = M.font(FB, 36)
    pre, num, post = "→ ", "$10,000", " 게임머니"
    x = (W - M.text_w(fm, pre + num + post)) // 2
    for t, col in ((pre, c["fg"]), (num, (214, 158, 30)), (post, c["fg"])):
        d.text((x, MONEY_Y), t, font=fm, fill=col)
        x += M.text_w(fm, t)
    im.save(dest)


def heart(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, col) -> None:
    """Контур сердечка (как у лайка в TikTok)."""
    import math
    pts = []
    for k in range(60):
        t = 2 * math.pi * k / 60
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * r / 16, cy - y * r / 16))
    d.line(pts + [pts[0]], fill=col, width=3, joint="curve")


def card_png(v: dict, dest: Path) -> tuple[int, int]:
    """Скрин комментария как в TikTok: размытые аватар и ник, текст чёткий, «N일 전 · 답글 달기», сердечко с числом."""
    c = LOOK[v["look"]]
    rng = random.Random(v["seed"])
    text = PAIRS[v["pair"]][1]
    cw = X1 - X0
    av, pad = 68, 22
    tx = pad + av + 22
    tw = cw - tx - 110
    px = 46
    while M.text_w(M.font(FR, px), text) > tw and px > 38:
        px -= 2
    lines = [text]
    if M.text_w(M.font(FR, px), text) > tw:                    # длинный — на две строки по пробелу у середины
        sp = [i for i, ch in enumerate(text) if ch == " "]
        k = min(sp, key=lambda i: abs(i - len(text) / 2))
        lines = [text[:k], text[k + 1:]]
    f, adv = M.font(FR, px), int(px * 1.38)
    h = pad + 34 + 10 + len(lines) * adv + 40 + pad
    S = 3
    base = Image.new("RGBA", (cw * S, h * S), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle([0, 0, cw * S - 1, h * S - 1], radius=22 * S, fill=c["card"] + (255,),
                                           outline=c["edge"] + (255,), width=2 * S)
    im = base.resize((cw, h), Image.Resampling.LANCZOS)
    a = Image.new("RGB", (av * 2, av * 2), tuple(rng.randint(60, 200) for _ in range(3)))
    ad = ImageDraw.Draw(a)
    for _ in range(6):
        col = tuple(rng.randint(20, 240) for _ in range(3))
        x, y, r = rng.randint(0, av * 2), rng.randint(0, av * 2), rng.randint(20, 60)
        ad.ellipse([x - r, y - r, x + r, y + r], fill=col)
    a = a.filter(ImageFilter.GaussianBlur(16)).resize((av, av), Image.Resampling.LANCZOS)
    m = Image.new("L", (av * 4, av * 4), 0)
    ImageDraw.Draw(m).ellipse([0, 0, av * 4 - 1, av * 4 - 1], fill=255)
    im.paste(a, (pad, pad), m.resize((av, av), Image.Resampling.LANCZOS))
    nm = Image.new("RGBA", (360, 40), (0, 0, 0, 0))                # ник — размыт
    ImageDraw.Draw(nm).text((0, 2), M.HANDLES[v["person"]], font=M.font(FB, 28), fill=c["sub"] + (255,))
    im.alpha_composite(nm.filter(ImageFilter.GaussianBlur(6)), (tx, pad))
    d = ImageDraw.Draw(im)
    y = pad + 44
    for s in lines:
        d.text((tx, y), s, font=f, fill=c["fg"])
        y += adv
    fs = M.font(FR, 26)
    d.text((tx, y + 6), f"{AGO[v['ago']]}    답글 달기", font=fs, fill=c["sub"])
    hx = cw - pad - 34
    heart(d, hx, pad + 58, 17, c["sub"])
    lk = LIKES[v["likes"]]
    d.text((hx - M.text_w(fs, lk) / 2, pad + 84), lk, font=fs, fill=c["sub"])
    im.save(dest)
    return cw, h


# ---------------- ролик ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    M.build_audio(v, keep / "a.wav")
    static_png(v, keep / "bg.png")
    card_png(v, keep / "card.png")
    bgc = "0x%02x%02x%02x" % LOOK[v["look"]]["bg"]
    ins, fc, labs = [], [], []
    for j, (f, t0, L, sp) in enumerate(v["pieces"]):
        px = D / "px" / Path(f).name                      # заготовка 1920×1080 30 к/с
        f = str(px.relative_to(ROOT)) if px.exists() and not (D / "px" / (Path(f).name + ".part")).exists() else f
        sw, sh = M.src_wh(f)
        ch = int(sh / v["zoom"]) // 2 * 2
        cwid = int(ch * W / BAND_H) // 2 * 2
        cx = int((sw - cwid) * v["xoff"]) // 2 * 2
        cy = (sh - ch) // 2 // 2 * 2
        ins += ["-ss", f"{t0:.3f}", *M.gin(ROOT / f, (cx, cy, cwid, ch), (W, BAND_H))]
        fc.append(f"[{j}:v]select='not(eq(floor(n/{sp})\\,floor((n-1)/{sp})))',setpts=N/{FPS}/TB,setsar=1,"
                  f"tpad=stop_mode=clone:stop={L},trim=end_frame={L},setpts=PTS-STARTPTS,format=yuv420p[p{j}]")
        labs.append(f"[p{j}]")
    k = len(v["pieces"])
    fc.append(f"{''.join(labs)}concat=n={k}:v=1:a=0,setpts=N/{FPS}/TB[band]")
    bg = Image.open(keep / "bg.png")
    bg.crop((0, 0, W, BAND_Y)).save(keep / "top.png")
    bg.crop((0, MONEY_Y - 8, W, MONEY_Y + 52)).save(keep / "money.png")
    ins += ["-framerate", str(FPS), "-i", str(keep / "top.png")]
    fc.append(f"[{k}:v]format=yuv420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB[top]")
    fc.append(f"[band]pad={W}:{H}:0:{BAND_Y}:{bgc}[b0]")
    fc.append("[b0][top]overlay=0:0:format=yuv420[b1]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "card.png")]
    n0 = v["card_n"]
    fc.append(f"[{k + 1}:v]format=yuva420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB,trim=end_frame={NF}[cd]")
    fc.append(f"[b1][cd]overlay={X0}:'{CARD_Y}+90*pow(max(0,1-(n-{n0})/9),2)':enable='gte(n,{n0})':eval=frame:"
              f"format=yuv420[b2]")
    bh = round(252 * BAN_W / 984 / 2) * 2
    ins += ["-stream_loop", "-1", "-i", str(M.BANNER_CROP)]
    fc.append(f"[{k + 2}:v]fps={FPS},format=yuva420p,trim=end_frame={NF},setpts=PTS-STARTPTS,scale={BAN_W}:{bh}[bn]")
    fc.append(f"[b2][bn]overlay={(W - BAN_W) // 2}:{BAN_Y}:format=yuv420[b3]")
    ins += ["-framerate", str(FPS), "-i", str(keep / "money.png")]
    fc.append(f"[{k + 3}:v]format=yuv420p,loop=loop={NF}:size=1:start=0,setpts=N/{FPS}/TB[mn]")
    fc.append(f"[b3][mn]overlay=0:{MONEY_Y - 8}:format=yuv420,format=yuv420p[v]")
    ins += ["-i", str(keep / "a.wav")]
    fc.append(f"[{k + 4}:a]loudnorm=I=-15:TP=-1.5:LRA=11,aresample={SR}[a]")     # −17…−12 LUFS при любом треке
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", "[a]", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{NF / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(NF):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    if bad := G.bad_frames(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def qa() -> None:
    """Безопасная зона: самые длинные подписи и комментарии в обоих видах."""
    for look in LOOK:
        for i in range(len(PAIRS)):
            v = dict(pair=i, look=look, cap_px=68, person=0, seed=i, ago=0, likes=0)
            static_png(v, WORK / "qa_bg.png")
            cw, ch = card_png(v, WORK / "qa_card.png")
            im = Image.open(WORK / "qa_bg.png")
            lines = PAIRS[i][0]
            px = M.fit_px(lines, FB, 68, X1 - X0 - 50)
            y0 = BAND_Y - 26 - int(px * 1.28) * len(lines)
            for box in ((X0, y0, X1, BAND_Y), (X0, CARD_Y, X0 + cw, CARD_Y + ch)):
                if bad := check_box(W, H, box):
                    raise SystemExit(f"пара {i + 1} {look}: вне безопасной зоны {box} {bad}")
            if CARD_Y + ch > BAN_Y - 6:
                raise SystemExit(f"пара {i + 1}: комментарий заходит на баннер ({CARD_Y + ch} > {BAN_Y})")


def test() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    qa()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    rng = random.Random(2170)
    picks = [(0, "light"), (4, "dark"), (7, "light"), (12, "dark"), (15, "light"), (20, "dark")]

    def one(t):
        j, (pair, look) = t
        dest = out / f"2170_t{j + 1}_{look}_p{pair + 1}.mp4"
        for _ in range(4):
            v = variant(rng, pair, look)
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("пересборка", dest.name, str(e)[-120:], flush=True)
        raise RuntimeError(dest.name)
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, enumerate(picks)))
    for dest, v in res:
        print(dest.name, [(Path(f).stem, round(t0, 1), L, sp) for f, t0, L, sp in v["pieces"]], flush=True)
    return 0


def out_path(plat: str, i: int) -> Path:
    p = i // PER + 1
    return ROOT / "output" / f"{ID}_onestate_STATEDQVH_{plat}_{PER}_p{p}" / f"onestate_comment_{plat.lower()}_{i + 1:04d}_{ID}.mp4"


def batch(jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in COUNTS.items() for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_os_comment.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = out_path(plat, i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 2170)) & 0xFFFFFFFF)
        pair = (i * 7 + (11 if plat == "YT" else 0)) % len(PAIRS)
        look = ("light", "dark")[(i + (plat == "YT")) % 2]
        for _ in range(5):
            try:
                render(variant(rng, pair, look), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog(f"POST-{ID} OneState comment: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
