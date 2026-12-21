#!/usr/bin/env python3
"""1693 Vibe City · Cars & Drift v2 (23.11, юзер: «править так же как матрёшку — все клипы полное говно; исправить размер
геймплея, как показывается тайтл и т.п.»). Поверх build_1693_vibecity.py (звук, промо VRAUUU, проверки, банк, партия —
оттуда), меняется:
  - раскладка 1738 v2 (Матрёшка): чёрный фон 1080×1920, окно игры 1:1 во всю ширину (1080×1080, y 440–1520) —
    квадрат из ПОЛНОЙ высоты исходника (2556×1180), зум 1.00–1.22 вместо обрезанного 9:16 (чат/спидометр не режем);
  - подпись клиента pt-BR (дословно, 17 текстов по кругу) — белый TikTok Sans без плашки и обводки над окном
    (полоса y 200–416), мягкая тень;
  - перебивка «VRAUUU · Código na descrição 👇» на ~7 с — поверх верха окна (как OTDUSHI в 1738 v2), под ней та же
    сцена продолжается;
  - моменты — заново, глазами по листам исходников (output/_work/1693/v2/moments_v2.json): только законченные
    действия — копы таранят/зажимают/переворачиваются, коп выбегает к герою, тачка залезает на другую, переворот через
    машину, улёт в забор, сбил игроков, «парковка» на тротуаре, занос в огнях; без спокойной езды, мопеда, меню;
    первый кусок — сильнейший (крэш/копы), удар в первые 0,5–1,5 с; кусок — целое действие (удар + 0,8 с после);
  - заготовки из ИСХОДНИКОВ полной высоты (downloads/night_1122/1693_proxy_v2), полоса по x под окна ±XJ.

  python build_1693_v2.py --prep                         # заготовки v2 из moments_v2.json (исходники в 1693_src)
  python build_1693_v2.py --test 6                       # → output/_work/1693/v2/test (+ QA-листы)
  python build_1693_v2.py --capacity                     # ёмкость банка моментов (прогноз отпечатков)
  python build_1693_v2.py --tt 200 --yt 200 --jobs 6     # партия → output/1693_vibecity_v2_{TT,YT}_200
"""
from __future__ import annotations

import os

os.environ.setdefault("GPU_STAGGER", "1")
os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")

import hashlib  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

import build_1693_vibecity as V  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ROOT = V.ROOT
W, H, FPS, NF, PROMO_N = V.W, V.H, V.FPS, V.NF, V.PROMO_N
WY, WS = 440, 1080                                           # окно игры 1:1
WORK = ROOT / "output" / "_work" / "1693" / "v2"
V.WORK = WORK
V.PROXY = ROOT / "downloads" / "night_1122" / "1693_proxy_v2"
V.MOMENTS = WORK / "moments_v2.json"
V.PX_INDEX = WORK / "proxy_v2.json"
V.BAND = (856, 1512)                                         # сверка: окно ниже плашки VRAUUU (низ ≤ 830)
V.BH4 = (V.BAND[1] - V.BAND[0]) // 4
V.B8W, V.B8H = W // 8, (V.BAND[1] - V.BAND[0]) // 8
V.ZMIN, V.ZMAX = 1.0, float(os.environ.get("ZMAX_1693", "1.35"))   # зум окна (1.0 = вся высота исходника)
V.XJ = float(os.environ.get("XJ_1693", "0.10"))           # окно 1:1 = 46 % ширины: действие в кадре при сдвиге ±XJ
V.REF_CPU = True


class _Dirs:
    """Прошлые банки: Vibe City 19.11 + 1693 v1 (та же запись) — ролик v2 не должен повторять ни один из них."""

    def __init__(self, *ds):
        self.ds = ds

    def glob(self, pat):
        return [f for d in self.ds if d.exists() for f in sorted(d.glob(pat))]


V.OLD_ACC = _Dirs(ROOT / "output" / "_work" / "vibecity" / "acc", ROOT / "output" / "_work" / "1693" / "acc_2")


def crop_sq(z: float) -> tuple[int, int]:
    s = G._even(V.SH / z)
    return s, s


V.crop_w = crop_sq


# ---------------- подпись: белый текст без плашки над окном ----------------
def hook_white(lines: list[str]) -> tuple[Image.Image, tuple]:
    """Белый TikTok Sans Black без плашки над окном (полоса 200…WY−24), мягкая тень (как 1738 v2)."""
    top_, bot_ = 200, WY - 24
    px = 86
    f = V.font(px, V.FONT_BLACK)

    def tall(p_, f_):
        a_, d_ = f_.getmetrics()
        return round(p_ * 1.16) * (len(lines) - 1) + a_ + d_ > bot_ - top_ - 4
    while px > 40 and (max(V.line_w(f, s) for s in lines) > 790 or tall(px, f)):
        px -= 2
        f = V.font(px, V.FONT_BLACK)
    asc, desc = f.getmetrics()
    adv = round(px * 1.16)
    th = adv * (len(lines) - 1) + asc + desc
    y0 = top_ + (bot_ - top_ - th) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i, s in enumerate(lines):
        V.draw_line(sh, W / 2, y0 + i * adv + asc + 4, s, f, (0, 0, 0, 170))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    for i, s in enumerate(lines):
        V.draw_line(img, W / 2, y0 + i * adv + asc, s, f, (255, 255, 255, 255))
    tw = max(V.line_w(f, s) for s in lines)
    return img, (round(W / 2 - tw / 2), y0, round(W / 2 + tw / 2), y0 + th)


def caption_png(pp: dict) -> tuple[Path, int, int]:
    key = f"cap|1693v2|{pp['ti']}"
    d = V.layer_cache_dir()
    h = hashlib.md5(key.encode("utf-8")).hexdigest()[:16]
    png, meta = d / f"{h}.png", d / f"{h}.json"
    if png.exists() and meta.exists():
        x0, y0 = json.loads(meta.read_text(encoding="utf-8"))
        return png, x0, y0
    im, box = hook_white(V.TEXTS[pp["ti"]][0])
    bad = check_box(W, H, box)
    assert not bad, ("подпись вне зоны", pp["ti"], bad)
    bb = im.getbbox()
    assert bb[3] < WY, ("подпись заходит на окно", bb)
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tag = f".{os.getpid()}_{random.randrange(10 ** 6)}"
    tp, tm = png.with_name(png.name + tag + ".png"), meta.with_name(meta.name + tag)
    im.crop((x0, y0, bb[2], bb[3])).save(tp, compress_level=1)
    tm.write_text(json.dumps([x0, y0]), encoding="utf-8")
    for a_, b_ in ((tm, meta), (tp, png)):
        try:
            os.replace(a_, b_)
        except OSError:
            a_.unlink(missing_ok=True)
    return png, x0, y0


V.caption_png = caption_png


# ---------------- план ролика ----------------
SHOW_HOOK = ("rr_burn", "dt_flames", "cu_wrap", "cu_wrap2", "tu_neon", "rr_flame", "pc_drift")   # «стиль/тачка» — открывают тексты про машину
CAT_W = {"police": 1.35, "crash": 1.2, "drift": 0.9, "show": 0.8}


def plan(rng: random.Random, ti: int, usage: dict | None = None) -> dict:
    """2–4 куска законченных действий (удар + ≥ 0,8 с после), первый — сильнейший (удар в первые 0,5–1,5 с),
    куски из разных моментов, по возможности разных исходников; перебивка VRAUUU на 7,0–7,2 с (кусок продолжается)."""
    usage = usage or {}
    ms = {k: m for k, m in V.mom().items() if k in V.pxi()}
    lines, cats = V.TEXTS[ti]
    show_text = cats[0] in ("show", "tune")
    total = NF - PROMO_N

    def ln(m_):
        return m_["t1"] - m_["t0"]

    def wt(m_):
        used_s = sum(u[1] - u[0] for u in usage.get(m_["id"], ()))
        return CAT_W.get(m_["cat"], 1.0) * ln(m_) ** 0.5 / (1.0 + 1.2 * used_s / ln(m_))

    pcs, used, left, prev_src = [], set(), total, None
    zb = rng.uniform(V.ZMIN + 0.02, V.ZMAX - 0.06)
    yb = rng.uniform(0.3, 0.7)
    while left > 0:
        j = len(pcs)
        if j == 0:
            by_show = show_text and rng.random() < 0.6
            pool = [m for m in ms.values() if (m["id"] in SHOW_HOOK if by_show else m["hook"])]
        else:                                               # дальше — треш; «стиль» (бернаут, огонь) только к текстам про тачку
            pool = [m for m in ms.values() if m["id"] not in used and (show_text or m["cat"] != "show")]
            pool = [m for m in pool if m["src"] != prev_src] or pool
        need = left + 3 if left <= 165 else 74                 # последний кусок — целиком из одного момента
        pool = ([m for m in pool if m["id"] not in used and ln(m) * FPS >= need]
                or [m for m in ms.values() if m["id"] not in used and ln(m) * FPS >= need]
                or [m for m in ms.values() if m["id"] not in used and ln(m) * FPS >= 74])
        m = rng.choices(pool, weights=[wt(m_) for m_ in pool])[0]
        n_max = int(ln(m) * FPS) - 2
        if m["cat"] == "show":                              # стоячие кадры «полюбоваться» — не дольше 3,5 с
            n_max = min(n_max, 105)
        if left <= min(n_max, 165):                          # остаток ≤ 5,5 с — одним куском
            n = left
        else:                                               # кусок 2,8–5 с, хвост не короче 2,4 с
            n = min(n_max, rng.randint(84, 150))
            if left - n < 72:
                n = max(60, left - 72)
        e = V.pxi()[m["id"]]
        best = None
        for _ in range(8):
            k = rng.choice(m["keys"])
            lead = rng.uniform(0.5, 1.4) if j == 0 else (n / FPS) * rng.uniform(0.2, 0.55)
            st = min(m["t1"] - (n + 1) / FPS, max(m["t0"], k - lead))
            a = st - e["t0"]
            z_lo, z_hi = max(V.ZMIN, zb - 0.08), min(V.ZMAX, zb + 0.08)
            cand = V._pick_place(rng, usage, m["id"], a, a + n / FPS, m["x"], z_lo, z_hi, yb)
            if best is None or cand[3] < best[1][3]:
                best = (st, cand)
            if cand[3] == 0:
                break
        st, (xc, z, yf, _pen) = best
        pcs.append(dict(mid=m["id"], t=round(st - e["t0"], 3), n=n, win=V.window(m["id"], z, xc, yf), z=round(z, 3),
                        xc=round(xc, 4), yf=round(yf, 3), role=m["cat"]))
        used.add(m["id"])
        prev_src = m["src"]
        left -= n
    pf = rng.randint(210, 216)
    pool = [m for m in ms.values() if m["id"] not in used and (show_text or m["cat"] != "show")] or list(ms.values())
    pm = rng.choices(pool, weights=[wt(m_) for m_ in pool])[0]
    e = V.pxi()[pm["id"]]
    best = None
    for _ in range(6):
        k = rng.choice(pm["keys"])
        pst = min(pm["t1"] - (PROMO_N + 1) / FPS, max(pm["t0"], k - rng.uniform(0.1, 0.5)))
        a = pst - e["t0"]
        cand = V._pick_place(rng, usage, pm["id"], a, a + PROMO_N / FPS, pm["x"], V.ZMIN, V.ZMAX, 0.5)
        if best is None or cand[3] < best[1][3]:
            best = (pst, cand)
        if cand[3] == 0:
            break
    pst, (pxc, pz, pyf, _pen) = best
    promo = dict(mid=pm["id"], t=round(pst - e["t0"], 3), n=PROMO_N, win=V.window(pm["id"], pz, pxc, pyf),
                 z=round(pz, 3), xc=round(pxc, 4), yf=round(pyf, 3))
    return dict(ti=ti, pcs=pcs, promo=promo, pf=pf, style="white", pscale=rng.choice([0.84, 0.88, 0.92]),
                pcy=rng.choice([610, 630, 650]), music=str(rng.choice(V.MUSIC)), m_frac=round(rng.random(), 4),
                sfx=rng.choice(["swing_487667.mp3", "simple_382724.mp3", "effect_382717.mp3"]),
                game_db=round(rng.uniform(-20.0, -17.5), 2), mus_db=round(rng.uniform(-20.0, -18.0), 2))


V.plan = plan


# ---------------- сборка: окно 1:1 на чёрном ----------------
def render(pp: dict, dest: Path, keep: Path) -> Path:
    """cuvid режет квадрат и масштабирует до 1080×1080 → кадры в памяти → куски + перебивка (concat) → pad на чёрный
    1080×1920 (окно y 440) → подпись и VRAUUU обычным overlay → NVENC (CLAUDE.md)."""
    keep.mkdir(parents=True, exist_ok=True)
    V.build_audio(pp, keep / "a.wav")
    cap, cx, cy = caption_png(pp)
    ps, pc = pp.get("pscale", 0.88), pp.get("pcy", 630)
    pdir = V.layer_cache_dir() / f"promo_1693v2_{ps}_{pc}"
    px_, py_ = V.promo_frames(pdir, scale=ps, cy=pc)
    ins, fc = [], []
    pcs = pp["pcs"]
    n_gpu = 0

    def one_in(p: dict, idx: int, n: int, label: str) -> None:
        nonlocal ins, n_gpu
        pre = ""
        if G.HW_MODE == "nvidia" and n_gpu < V.DEC_MAX and label != "pr":
            ins += V.seg_input(p, (WS, WS))
            n_gpu += 1
        else:
            e = V.pxi()[p["mid"]]
            x, y, cw, ch = (G._even(v) for v in p["win"])
            ins += ["-ss", f"{max(0.0, (round(p['t'] * FPS) - 0.5) / FPS):.4f}", "-t", f"{n / FPS + 0.5:.4f}",
                    "-i", str(V.PROXY / e["file"])]
            pre = f"crop={cw}:{ch}:{x}:{y},scale={WS}:{WS}:flags=bicubic,"
        fc.append(f"[{idx}:v]{pre}setpts=PTS-STARTPTS,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop={n + 2},"
                  f"trim=end_frame={n},setpts=PTS-STARTPTS[{label}]")
    for i, p in enumerate(pcs):
        one_in(p, i, p["n"], f"s{i}")
    k = len(pcs)
    one_in(pp["promo"], k, PROMO_N, "pr")
    order, f = [], 0
    for i, p in enumerate(pcs):
        if f < pp["pf"] < f + p["n"]:
            a = pp["pf"] - f
            fc.append(f"[s{i}]split[s{i}a0][s{i}b0];[s{i}a0]trim=end_frame={a},setpts=PTS-STARTPTS[s{i}a];"
                      f"[s{i}b0]trim=start_frame={a},setpts=PTS-STARTPTS[s{i}b]")
            order += [f"[s{i}a]", "[pr]", f"[s{i}b]"]
        elif f == pp["pf"]:
            order += ["[pr]", f"[s{i}]"]
        else:
            order.append(f"[s{i}]")
        f += p["n"]
    fc.append("".join(order) + f"concat=n={len(order)}:v=1:a=0,setpts=N/{FPS}/TB,format=yuv420p,"
              f"pad={W}:{H}:0:{WY}:black[b0]")
    ins += ["-i", str(keep / "a.wav"), "-i", str(cap), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png")]
    fc.append(f"[{k + 2}:v]format=rgba[cap];[b0][cap]overlay={cx}:{cy}[v1]")
    fc.append(f"[{k + 3}:v]format=rgba,setpts=PTS-STARTPTS+{pp['pf']}/{FPS}/TB[pp];[v1][pp]overlay={px_}:{py_}:"
              f"eof_action=pass,format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{k + 1}:a", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{NF / FPS:.3f}",
           *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with V.dec_slots(n_gpu), gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return dest


V.render = render


def reference(pp: dict, keep: Path) -> list[np.ndarray]:
    """Эталон сверки (процессор): окно → 270×270 → строки полосы BAND внутри окна → 1/8 серым; запас PRE кадров."""
    q = WS // 4
    y0, y1 = (V.BAND[0] - WY) // 4, (V.BAND[1] - WY) // 4
    ins, fc, outs = [], [], []
    allp = pp["pcs"] + [pp["promo"]]
    for i, p in enumerate(allp):
        pre = min(V.PRE, round(p["t"] * FPS))
        p["_pre"] = pre
        e = V.pxi()[p["mid"]]
        k0 = round(p["t"] * FPS) - pre
        x, y, cw, ch = (G._even(v) for v in p["win"])
        ins += ["-ss", f"{max(0.0, (k0 - 0.5) / FPS):.4f}", "-t", f"{(p['n'] + 6 + pre) / FPS + 0.5:.4f}",
                "-i", str(V.PROXY / e["file"])]
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},scale={q}:{q}:flags=bilinear,"
                  f"crop={q}:{y1 - y0}:0:{y0},scale={V.B8W}:{V.B8H}:flags=area,format=gray[r{i}]")
        outs += ["-map", f"[r{i}]", "-f", "rawvideo", str(keep / f"ref{i}.raw")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), *outs],
                   capture_output=True, timeout=300)
    refs = []
    for i in range(len(allp)):
        a = np.fromfile(keep / f"ref{i}.raw", np.uint8)
        refs.append(a.reshape(-1, V.B8H, V.B8W).astype(np.float32) if len(a) else np.zeros((0, V.B8H, V.B8W), np.float32))
    return refs


V.reference = reference
_fc_orig = V.frame_check


def frame_check(pp, G_, keep, margin=1.5, junk=20.0):
    """Порог «мусора» 20 (зелёные/чёрные/битые кадры дают > 40; 16 ловил быстрые заносы — лишние пересборки)."""
    return _fc_orig(pp, G_, keep, margin, junk)


V.frame_check = frame_check

_orig_work = V.work


def work(*a, **k):
    """Обёртка для процессов пула (spawn): импорт этого модуля ставит все замены v2, потом — обычная работа."""
    return _orig_work(*a, **k)


V.work = work


def slots_of(tt: int, yt: int) -> list:
    out = []
    for tag, n in (("tt", tt), ("yt", yt)):
        d = ROOT / "output" / f"{V.ID}_vibecity_v2_{tag.upper()}_{n}"
        off = 0 if tag == "tt" else 7
        out += [(f"{tag}_{i + 1:04d}", (i + off) % len(V.TEXTS), str(d / f"vibecity_v2_{tag}_{i + 1:04d}_{V.ID}.mp4"))
                for i in range(n)]
    out.sort(key=lambda s: (int(s[0][3:]), s[0][:2]))
    return out


V.slots_of = slots_of


# ---------------- QA: кадры + безопасные зоны ----------------
def qa_overlay(files: list[Path], dest: Path, ts=(0.1, 1.0, 3.0, 5.0, 7.3, 9.0, 11.6)) -> None:
    from core.safe_zones import draw_overlay
    tw, th = 216, 384
    S = Image.new("RGB", (len(ts) * (tw + 4), len(files) * (th + 4)), (40, 40, 40))
    for r, f in enumerate(files):
        for c, t in enumerate(ts):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            if len(raw) != W * H * 3:
                continue
            im = Image.frombytes("RGB", (W, H), raw)
            if c in (0, 4):
                im = draw_overlay(im)
            S.paste(im.resize((tw, th)), (c * (tw + 4), r * (th + 4)))
    S.save(dest, quality=86)


# ---------------- озвучка ElevenLabs pt-BR (23.11, юзер: «тесты как-то неоч» → голос молодого бразильца) ----------------
# Реплики: output/_work/1693/v2/VO_1693_elevenlabs.md, файлы NN.mp3 (варианты «01 (1).mp3», «01_2.mp3» …) в VO_DIR.
# Группы: A 01–08 — на первый удар (≤ 1 с), B 09–16 — на удар, C 17–24 — комментарий в паузе после удара,
# D 25–28 — погоня с полицией, E 29–31 — промо с плашкой VRAUUU, F 32–33 — смех. Голос не накладывается сам на себя;
# музыка и звук игры под голосом приглушаются (−10 дБ, атака 40 мс, отпускание 300 мс).
import re as _re  # noqa: E402

VO_DIR = Path(os.environ.get("VO_1693_DIR", str(ROOT / "downloads" / "night_1122" / "1693_vo" / "lines")))   # нарезка: vo_split/split.py
VO_DB = float(os.environ.get("VO_1693_DB", "-14.5"))          # громкость голоса (RMS громких окон), игра −20…−17.5
DUCK_DB = -10.0
A_ON, A_PRE, A_POL = [1, 3, 4], [2, 5, 6, 7], [8]
B_GEN = [9, 10, 13, 16]
B_SPEC = {"rr_flip": [11, 12], "pc_box": [11], "g_fence": [12], "hr_barrier": [12, 13], "c3_climb": [14],
          "c3_stack": [14], "c3_ram": [14, 9], "c3_push": [14, 9], "hr_runover": [15], "rr_hit": [9, 16],
          "pc_post": [9, 16]}
C_GEN = [17, 18, 20, 21, 22, 24]
C_PARK = {"dt_park", "ra_park", "hr_stuck", "c3_climb", "c3_stack", "hr_barrier"}
D_POL, E_PRO, F_LAU = [25, 26, 27, 28], [29, 30, 31], [32, 33]
_VOI: dict = {}


def vo_files() -> list[Path]:
    d = Path(os.environ.get("VO_1693_DIR", str(VO_DIR)))
    return sorted(p for p in d.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac"))


def vo_index() -> dict:
    """{номер реплики: [(файл кэша .npy, длина, имя)]} — тишина по краям срезана, громкость выровнена (кэш на машине)."""
    d = os.environ.get("VO_1693_DIR", str(VO_DIR))
    if _VOI.get("dir") == d:
        return _VOI["idx"]
    fs = vo_files()
    sig = hashlib.md5("|".join(f"{p.name}:{p.stat().st_size}:{int(p.stat().st_mtime)}" for p in fs).encode()).hexdigest()[:12]
    cd = V.layer_cache_dir() / f"vo_{sig}"
    ij = cd / "index.json"
    if ij.exists():
        idx = {int(k): v for k, v in json.loads(ij.read_text(encoding="utf-8")).items()}
    else:
        cd.mkdir(parents=True, exist_ok=True)
        idx = {}
        for p in fs:
            m = _re.match(r"\s*(\d{1,2})(?!\d)", p.stem)
            if not m:
                continue
            a = V.load_audio(p)
            if not len(a):
                continue
            fr = int(0.01 * V.SR)
            n = len(a) // fr
            db = 10 * np.log10((a[: n * fr].mean(1).reshape(n, fr) ** 2).mean(1) + 1e-12)
            thr = max(db.max() - 38, -55)
            on = np.nonzero(db > thr)[0]
            if not len(on):
                continue
            i0, i1 = max(0, on[0] * fr - int(0.03 * V.SR)), min(len(a), (on[-1] + 1) * fr + int(0.09 * V.SR))
            a = a[i0:i1].copy()
            a *= 10 ** ((VO_DB - V.loud_db(a)) / 20)
            if float(np.abs(a).max()) > 0.95:                 # крик без перегруза: мягкий предел пиков
                a = (0.95 * np.tanh(a / 0.95)).astype(np.float32)
            f = cd / (_re.sub(r"[^0-9A-Za-z_]+", "_", p.stem) + ".npy")
            np.save(f, a.astype(np.float32))
            idx.setdefault(int(m.group(1)), []).append([str(f), round(len(a) / V.SR, 3), p.name])
        tmp = ij.with_name(f"index.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ij)
    _VOI.update(dir=d, idx=idx)
    return idx


def impacts(pp: dict) -> list[tuple]:
    """Удары (moments_v2 «hits») во времени ролика: [(t, кусок j, момент, категория)], перебивка учтена."""
    out, f0 = [], 0
    for j, p in enumerate(pp["pcs"]):
        m = V.mom()[p["mid"]]
        e = V.pxi()[p["mid"]]
        s0 = e["t0"] + p["t"]
        for h in sorted(set(m.get("hits") or m["keys"])):
            if s0 + 0.05 <= h <= s0 + p["n"] / FPS - 0.1:
                f = f0 + (h - s0) * FPS
                f += PROMO_N if f >= pp["pf"] else 0
                out.append((round(f / FPS, 3), j, p["mid"], m["cat"]))
        f0 += p["n"]
    return sorted(out)


def piece_start(pp: dict, j: int) -> float:
    f = sum(p["n"] for p in pp["pcs"][:j])
    return (f + (PROMO_N if f >= pp["pf"] else 0)) / FPS


def _seen_vo() -> set:
    """Сочетания реплик уже принятых роликов (планы всех прогонов) — у каждого ролика своё."""
    s = _VOI.setdefault("seen", set())
    done = _VOI.setdefault("seen_files", set())
    for f in (WORK / "plans").glob("*/*.json"):
        if f.name in done:
            continue
        try:
            v = json.loads(f.read_text(encoding="utf-8")).get("vo_sig")
            if v:
                s.add(v)
            done.add(f.name)
        except (OSError, ValueError):
            pass
    return s


def plan_vo(rng: random.Random, pp: dict) -> list[dict]:
    idx = vo_index()
    if not idx:
        return []
    occ: list = []
    vo: list = []

    def free(a, b):
        return a >= 0.03 and b <= NF / FPS - 0.12 and all(b + 0.12 <= o0 or a >= o1 + 0.12 for o0, o1 in occ)

    def put(line, t, why):
        if line not in idx or any(v["line"] == line for v in vo):                    # реплика — не дважды в ролике
            return False
        fl, dur, name = rng.choice(idx[line])
        if not free(t, t + dur):
            return False
        if why == "C" and any(t + 0.1 < h[0] < t + dur for h in hits):              # комментарий — в паузе, не на ударе
            return False
        occ.append((t, t + dur))
        vo.append(dict(line=line, file=fl, name=name, t=round(t, 3), dur=dur, why=why))
        return True

    hits = impacts(pp)
    tp = pp["pf"] / FPS
    put(rng.choice([x for x in E_PRO if x in idx] or E_PRO), tp + 0.02, "E")          # промо — вместе с плашкой
    h0 = next((h for h in hits if h[1] == 0), None)
    pol0 = V.mom()[pp["pcs"][0]["mid"]]["cat"] == "police"
    a_end = 0.0
    lines = ([8] if pol0 and rng.random() < 0.55 else []) + rng.sample(A_PRE + A_ON, len(A_PRE + A_ON))
    for ln in lines:
        if ln not in idx:
            continue
        dur = max(d_ for _, d_, _ in idx[ln])
        if ln == 8 or h0 is None:
            t = 0.08
        elif ln in A_PRE:
            t = max(0.05, h0[0] - dur + 0.25)
        else:
            t = h0[0] - 0.08
        if t <= 1.0 and put(ln, max(0.05, t), "A"):
            a_end = vo[-1]["t"] + vo[-1]["dur"]
            break
    n_bd, used_d = 0, False
    for h in hits:
        if n_bd >= 2 or h[0] < a_end + 0.4 or tp - 0.35 <= h[0] <= tp + 1.2:
            continue
        if h[3] == "police" and not used_d and rng.random() < 0.6:
            ok = put(rng.choice(D_POL), max(0.05, h[0] - 0.4), "D")
            used_d = used_d or ok
        else:
            ok = put(rng.choice(B_SPEC.get(h[2], B_GEN) if rng.random() < 0.75 else B_GEN), h[0] - 0.08, "B")
        if ok:
            n_bd += 1
            if rng.random() < 0.3:                                                    # смех сразу после
                put(rng.choice(F_LAU), vo[-1]["t"] + vo[-1]["dur"] + 0.08, "F")
    shows = [j for j, p in enumerate(pp["pcs"]) if V.mom()[p["mid"]]["cat"] == "show"]
    if shows and rng.random() < 0.8:
        put(23, piece_start(pp, shows[0]) + rng.uniform(0.3, 0.8), "C")
    if not any(v["why"] == "C" for v in vo):
        for h in sorted(hits, key=lambda _: rng.random()):
            pool = ([19] if h[2] in C_PARK and rng.random() < 0.6 else []) + rng.sample(C_GEN, len(C_GEN))
            prev = max([o1 for o0, o1 in occ if o0 <= h[0] + 0.6] or [0.0])
            t = max(h[0] + 0.6, prev + 0.3)
            if any(put(c, t, "C") for c in pool[:4]):
                break
    vo.sort(key=lambda v: v["t"])
    return vo


_plan_vis = V.plan


def plan_with_vo(rng: random.Random, ti: int, usage: dict | None = None) -> dict:
    pp = _plan_vis(rng, ti, usage)
    if os.environ.get("VO_1693_OFF") == "1" or not vo_index():
        pp["vo"], pp["vo_sig"] = [], ""
        return pp
    seen = _seen_vo()
    for _ in range(24):                                       # сочетание реплик/вариантов — не как у принятых
        vo = plan_vo(rng, pp)
        sig = "|".join(f"{v['line']}:{v['name']}" for v in vo)
        if sig not in seen:
            break
    pp["vo"], pp["vo_sig"] = vo, sig
    return pp


V.plan = plan_with_vo


def duck_env(voice: np.ndarray) -> np.ndarray:
    """Огибающая присутствия голоса 0…1 (атака 40 мс, отпускание 300 мс) по 10-мс окнам → на каждый отсчёт."""
    fr = int(0.01 * V.SR)
    n = len(voice) // fr + 1
    m = np.zeros(n * fr, np.float32)
    m[: len(voice)] = np.abs(voice).mean(1)
    db = 20 * np.log10(m.reshape(n, fr).max(1) + 1e-9)
    on = (db > -42).astype(np.float32)
    look = np.concatenate([on[4:], np.zeros(4, np.float32)])  # приглушать за 40 мс до голоса
    env = np.zeros(n, np.float32)
    a_, r_ = 1 - np.exp(-1 / 4), 1 - np.exp(-1 / 30)
    v = 0.0
    for i in range(n):
        tgt = max(on[i], look[i])
        v += (tgt - v) * (a_ if tgt > v else r_)
        env[i] = v
    return np.repeat(env, fr)[: len(voice)]


def build_audio(pp: dict, dest: Path) -> None:
    """Звук игры по кускам + смешная музыка + whoosh/pop на VRAUUU (как v1) + ГОЛОС; игра и музыка приглушаются под
    голосом; итог ~−14…−16 LUFS, мягкий предел пиков."""
    n_total = NF * V.SR // FPS
    tl_promo = pp["pf"] * V.SR // FPS
    game = []
    for p in pp["pcs"]:
        e = V.pxi()[p["mid"]]
        g = V.load_audio(V.PROXY / e["file"], p["t"], p["n"] / FPS)[: round(p["n"] / FPS * V.SR)]
        fd = min(240, len(g) // 4)
        g[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
        g[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        game.append(g)
    game = np.concatenate(game)
    pn = PROMO_N * V.SR // FPS
    game = np.concatenate([game[:tl_promo], np.zeros((pn, 2), np.float32), game[tl_promo:]])[:n_total]
    if len(game) < n_total:
        game = np.concatenate([game, np.zeros((n_total - len(game), 2), np.float32)])
    gl = V.loud_db(game)
    if gl > -60:
        game *= 10 ** (min(12.0, pp["game_db"] - gl) / 20)
    game = (0.5 * np.tanh(game / 0.5)).astype(np.float32)
    lo, hi = V.music_live(pp["music"])
    mu = V.load_audio(Path(pp["music"]), lo + (hi - lo) * pp["m_frac"], NF / FPS)[:n_total]
    mu *= 10 ** ((pp["mus_db"] - V.loud_db(mu)) / 20)
    fi, fo = int(0.08 * V.SR), int(0.5 * V.SR)
    mu[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mu[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    voice = np.zeros((n_total, 2), np.float32)
    for v in pp.get("vo") or []:
        a = np.load(v["file"])
        i0 = int(round(v["t"] * V.SR))
        k = min(len(a), n_total - i0)
        if k > 0:
            f_ = min(k, int(0.012 * V.SR))
            a = a[:k].copy()
            a[:f_] *= np.linspace(0, 1, f_, dtype=np.float32)[:, None]
            a[-f_:] *= np.linspace(1, 0, f_, dtype=np.float32)[:, None]
            voice[i0:i0 + k] += a
    bg = game + mu
    has_e = any(v["why"] == "E" for v in pp.get("vo") or [])
    wh = V.load_audio(V.SFX / "whoosh" / pp["sfx"])[: V.SR]
    pop = V.load_audio(V.SFX / "pop" / "pop_402323.mp3")[: V.SR // 2]
    a0 = max(0, tl_promo - int(0.22 * V.SR))
    bg[a0:a0 + len(wh)] += wh[: max(0, n_total - a0)] * 0.5
    b0 = tl_promo + int(0.06 * V.SR)
    bg[b0:b0 + len(pop)] += pop[: max(0, n_total - b0)] * (0.3 if has_e else 0.6)
    if np.abs(voice).max() > 0:
        env = duck_env(voice)
        bg *= (1 - (1 - 10 ** (DUCK_DB / 20)) * env)[:, None]
    mix = bg + voice
    mix *= 10 ** ((-17.0 - V.loud_db(mix)) / 20)                # ≈ −14,5…−15,5 LUFS (замер ebur128)
    mix = (0.85 * np.tanh(mix / 0.85)).astype(np.float32)
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(V.SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


V.build_audio = build_audio


def qa_vo(files: list[Path], plans: dict, dest: Path) -> None:
    """Лист озвучки: волна итогового звука, полосы реплик (группа + номер), удары (жёлтые), плашка (оранжевая)."""
    from PIL import ImageDraw, ImageFont
    Wd, Hr = 1800, 150
    S = Image.new("RGB", (Wd, Hr * len(files)), (24, 24, 24))
    d = ImageDraw.Draw(S)
    fnt = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 15)
    px = Wd / 12.0
    for r, f in enumerate(files):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vn", "-af", "pan=mono|c0=0.5*c0+0.5*c1",
                              "-ar", "8000", "-f", "f32le", "-"],
                             capture_output=True).stdout
        a = np.frombuffer(raw, np.float32)
        y0 = r * Hr
        pp = plans.get(f.stem, {})
        for c in range(Wd):
            seg = a[int(c / px * 8000): int((c + 1) / px * 8000)]
            pk = float(np.abs(seg).max()) if len(seg) else 0.0
            h = int(pk * 55)
            d.line((c, y0 + 75 - h, c, y0 + 75 + h), fill=(90, 170, 90) if pk < 0.97 else (255, 60, 60))
        if pp:
            for h in impacts(pp):
                d.line((h[0] * px, y0 + 5, h[0] * px, y0 + Hr - 5), fill=(255, 200, 0), width=2)
            d.rectangle((pp["pf"] / FPS * px, y0 + 2, (pp["pf"] + PROMO_N) / FPS * px, y0 + 14), fill=(255, 150, 0))
            for v in pp.get("vo") or []:
                d.rectangle((v["t"] * px, y0 + 118, (v["t"] + v["dur"]) * px, y0 + 140), fill=(80, 140, 255))
                d.text((v["t"] * px + 3, y0 + 120), f"{v['why']}{v['line']:02d}", font=fnt, fill=(255, 255, 255))
        d.text((4, y0 + 18), f.stem[:60], font=fnt, fill=(220, 220, 220))
    S.save(dest, quality=88)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if "--prep" in a:
        V.prep_proxies()
        return 0
    if "--capacity" in a:
        sys.path.insert(0, str(WORK))
        import capacity_1693 as C                            # output/_work/1693/v2/capacity_1693.py
        return C.main()
    if "--vo-placeholder" in a:                              # ВРЕМЕННЫЕ реплики SAPI — только проверка проводки
        os.environ["VO_1693_DIR"] = str(WORK / "vo_placeholder")
    if "--no-vo" in a:
        os.environ["VO_1693_OFF"] = "1"
    elif ("--test" in a or "--tt" in a or "--yt" in a) and not vo_files():
        raise SystemExit(f"нет файлов озвучки в {os.environ.get('VO_1693_DIR', str(VO_DIR))} (или --no-vo)")
    if "--test" in a:
        n = int(a[a.index("--test") + 1])
        jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 3
        tn = a[a.index("--name") + 1] if "--name" in a else "test"
        out = WORK / tn
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / f"acc_{tn}", ignore_errors=True)
        shutil.rmtree(WORK / "plans" / tn, ignore_errors=True)
        tis = [0, 7, 9, 4, 11, 14][:n] if n <= 6 else [(k * 5) % len(V.TEXTS) for k in range(n)]
        slots = [(f"{'tt' if k % 2 == 0 else 'yt'}_{k + 1:02d}", ti,
                  str(out / f"vibecity_v2_{'tt' if k % 2 == 0 else 'yt'}_test_{k + 1:02d}_t{ti}_{V.ID}.mp4"))
                 for k, ti in enumerate(tis)]
        V.batch(slots, jobs, tn, test=True)
        files = sorted(out.glob("*.mp4"))
        if files:
            V.qa_sheet(files, WORK / f"{tn}_qa.jpg")
            qa_overlay(files, WORK / f"{tn}_view.jpg")
            plans = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in (WORK / "plans" / tn).glob("*.json")}
            if any(p_.get("vo") for p_ in plans.values()):
                qa_vo(files, plans, WORK / f"{tn}_vo.jpg")
            print(f"QA: {WORK / (tn + '_qa.jpg')}  кадры + зоны: {WORK / (tn + '_view.jpg')}  голос: {WORK / (tn + '_vo.jpg')}",
                  flush=True)
        return 0
    tt = int(a[a.index("--tt") + 1]) if "--tt" in a else 0
    yt = int(a[a.index("--yt") + 1]) if "--yt" in a else 0
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 6
    run = a[a.index("--run") + 1] if "--run" in a else "1"
    slots = slots_of(tt, yt)
    n = V.batch(slots, jobs, run)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
