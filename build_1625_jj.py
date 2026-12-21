#!/usr/bin/env python3
"""
1625 June's Journey — дубль нашего ролика JJ2 cozy «i wish games still felt like they did in 2005 / btw i found smth like
that» (TikTok @ivysanders17 7708046789903011103), 200 TT + 200 YT, с правками юзера 19.11:
  • геймплей ускорен ×2 — каждый второй кадр исходника (setpts/2 + fps 30: без повторов и пропусков посреди движения);
  • больше кликов: звук игры громче (0.6–0.8 вместо 0.28–0.4, ускорен atempo 2) + щелчок мыши на каждой находке —
    всплеск звука игры (onset), ≥ 0.22 с между щелчками; щелчки из downloads/drops_beats/sfx/click (Pixabay).
Остальное — как build_junes_v3 cozy (3 куска 6 уровней, полоса 16:9 во всю ширину, подпись посередине, cozy-музыка).
Уникальность: план против своих И против старой партии JJ2 (output/junes_journey_2_TT_100 + _YT_150), потом fix по
готовым файлам; итоговая проверка — и против JJ2.

  python build_1625_jj.py --test
  python build_1625_jj.py --tt 200 --yt 200 --jobs 5
"""
from __future__ import annotations

import json
import random
from concurrent.futures import ProcessPoolExecutor
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (на ноутбуке: cuvid/nvenc → процессор/Quick Sync)
import build_junes_v3 as JV  # noqa: E402

SP = 2.0                                               # ускорение геймплея
ZR = (1.3, 1.6)                                        # зум окна: у старой JJ2 было 1.0–1.2 — не пересекаемся (19.11)
CLICKS = sorted((ROOT / "downloads" / "drops_beats" / "sfx" / "click").glob("mouse_*.mp3"))
OLD = [ROOT / "output" / "junes_journey_2_TT_100", ROOT / "output" / "junes_journey_2_YT_150"]
JV.PROJ["c1625"] = dict(work=ROOT / "output" / "_work" / "jj1625", out="1625_junes_journey",
                        captions=[JV.PROJ["cozy"]["captions"][2]], spans=JV.PROJ["cozy"]["spans"], game_audio=True)
JV.caption_px = lambda: 45                             # как у JJ2 cozy (−30 %)


# ---------------- находки в звуке игры (щелчки) ----------------
_ON: dict = {}


def onsets(lvl: str) -> np.ndarray:
    """Всплески звука игры уровня (находки/клики), с — кэш."""
    if lvl not in _ON:
        f = JV.P["work"] / f"onsets_{lvl}.npy"
        if not f.exists():
            import librosa
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(JV.LV_FILE[lvl]), "-ac", "1", "-ar", "22050",
                                  "-f", "f32le", "-"], capture_output=True).stdout
            y = np.frombuffer(raw, np.float32)
            env = librosa.onset.onset_strength(y=y, sr=22050)
            on = librosa.onset.onset_detect(onset_envelope=env, sr=22050, units="time", delta=0.25, wait=4)
            f.parent.mkdir(parents=True, exist_ok=True)
            np.save(f, np.asarray(on, np.float32))
        _ON[lvl] = np.load(f)
    return _ON[lvl]


# ---------------- план: куски ×2 ----------------
def make_job(proj: str, n: int, tag: str, rng: random.Random, px0: int) -> dict:
    job = dict(n=n, tag=tag, caption=0, px=px0 - rng.randint(0, 2), s=1.0, dy=(dy := rng.randint(-130, 130)),
               music=(m := rng.randrange(len(JV.MUSIC))), mus_ss=round(rng.uniform(3, {0: 150, 1: 45, 2: 20}[m]), 2),
               br=round(rng.uniform(-0.02, 0.03), 3), ct=round(rng.uniform(0.97, 1.06), 3),
               sat=round(rng.uniform(0.98, 1.12), 3), warm=round(rng.uniform(-0.035, 0.045), 3))
    job["cy"] = round(JV.H / 2 + dy + rng.randint(-45, 45))
    lv = rng.sample(sorted(JV.P["spans"]), 3)
    lens = [rng.uniform(2.0, 2.7) for _ in range(3)]
    lens = [x * JV.TOTAL / sum(lens) for x in lens]
    fr = [round(x * JV.FPS) for x in lens]
    fr[-1] = JV.NF - sum(fr[:-1])
    pieces, clicks, acc = [], [], 0.0
    for k, L in zip(lv, fr):
        need = L / JV.FPS * SP                                       # секунд исходника на кусок
        span = rng.choice([sp for sp in JV.P["spans"][k] if sp[1] - sp[0] >= need + 0.2])
        cut = k == "01" and span[0] >= 90
        a = round(rng.uniform(span[0], span[1] - need - 0.1), 3)
        pieces.append(dict(lvl=k, a=a, len=round(L / JV.FPS, 4), frames=L, z=(z := round(rng.uniform(*ZR), 3)),
                           px=0.0 if cut else round(rng.uniform(-1, 1) * (JV.SW - 1920 / z) / 2, 1),
                           py=round(rng.uniform(-1, 1) * (JV.SH - 1080 / z) / 2, 1), cut=cut))
        for t in onsets(k):                                          # находки → время в ролике
            if a <= t < a + need:
                tt = round(float(acc + (t - a) / SP), 3)
                if not clicks or tt - clicks[-1] >= 0.22:
                    clicks.append(tt)
        acc += L / JV.FPS
    job["pieces"] = pieces
    # находок в звуке мало (0–7 за ролик) — дополняем частым кликаньем, как в ASMR-роликах про поиск предметов:
    # ~2 щелчка в секунду (0.35–0.65 с), не ближе 0.2 с к щелчку на находке
    t = rng.uniform(0.15, 0.4)
    while t < JV.TOTAL - 0.35:
        if all(abs(t - c) >= 0.2 for c in clicks):
            clicks.append(round(t, 3))
        t += rng.uniform(0.35, 0.65)
    clicks.sort()
    job["clicks"] = [c for c in clicks if 0.05 < c < JV.TOTAL - 0.3][:24]
    job["click_f"] = rng.randrange(len(CLICKS))
    job["click_vol"] = round(rng.uniform(0.55, 0.75), 3)
    job["game_vol"] = round(rng.uniform(0.6, 0.8), 3)
    return job


def predict(job: dict) -> tuple[np.ndarray, np.ndarray]:
    """Как JV.predict, но время в куске идёт ×SP."""
    Q = JV.Q
    bx, by, bw, bh = JV.band_box(job)
    capL, capA = JV.caption_small(job["caption"], job["px"], job["cy"])
    hs, ms = [], []
    for i in range(round(JV.TOTAL * JV.HFPS)):
        t = i / JV.HFPS
        acc = 0.0
        for pc in job["pieces"]:
            if t < acc + pc["len"] or pc is job["pieces"][-1]:
                break
            acc += pc["len"]
        t0, arr = JV.src_small(pc["lvl"])
        fi = min(len(arr) - 1, max(0, round((pc["a"] + (t - acc) * SP - t0) * JV.HFPS)))
        src = Image.fromarray(arr[fi])
        x0, y0, ww, wh = JV.window(pc["z"], pc["px"], pc["py"]) if not pc.get("cut") else \
            ((JV.SW - 1920 / pc["z"]) / 2, (JV.SH - 1080 / pc["z"]) / 2, 1920 / pc["z"], 1080 / pc["z"])
        crop = src.crop((round(x0 / Q), round(y0 / Q), round((x0 + ww) / Q), round((y0 + wh) / Q)))
        band = crop.resize((max(1, round(bw / Q)), max(1, round(bh / Q))), Image.Resampling.BOX)
        cv = Image.new("L", (JV.W // Q, JV.H // Q), 0)
        cv.paste(band, (round(bx / Q), round(by / Q)))
        a = np.asarray(cv).astype(np.float32)
        a = a * (1 - capA) + capL * capA
        a = a[JV.STRIP[0] // Q:JV.STRIP[1] // Q]
        h = np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).resize((17, 16), Image.Resampling.BOX)).astype(np.int16)
        hs.append((h[:, 1:] > h[:, :-1]).ravel())
        ms.append((h[:, ::-1][:, 1:] > h[:, ::-1][:, :-1]).ravel())
    return np.array(hs, np.float32), np.array(ms, np.float32)


def old_bank() -> np.ndarray:
    """Кадры старой партии JJ2 (полоса с игрой, 6 к/с) — план не берёт ролики, похожие на них."""
    from core.uniq_check import hashes
    files = sorted(f for d in OLD for f in d.glob("*.mp4"))
    H = hashes(files, [JV.STRIP], JV.HFPS, JV.P["work"] / "hash_old6.npz")
    return np.concatenate([H[str(f)][:, 0] for f in files]).astype(np.float32)


def plan(proj: str, tt: int, yt: int, seed: int, tries: int) -> list[dict]:
    rng = random.Random(seed)
    px0 = JV.caption_px()
    acc: list = [old_bank()]
    jobs, worst = [], []
    for tag, cnt in (("tt", tt), ("yt", yt)):
        for i in range(1, cnt + 1):
            A = np.concatenate(acc)
            sa = A.sum(1)
            best = None
            for _ in range(tries):
                j = make_job(proj, i, tag, rng, px0)
                Hh, Mm = predict(j)
                d = float(min((Hh.sum(1)[:, None] + sa[None, :] - 2 * Hh @ A.T).min(),
                              (Mm.sum(1)[:, None] + sa[None, :] - 2 * Mm @ A.T).min()))
                if best is None or d > best[0]:
                    best = (d, j, Hh)
                if d > JV.PLAN_THR:
                    break
            d, j, Hh = best
            jobs.append(j)
            acc.append(Hh)
            worst.append(d)
            if len(jobs) % 25 == 0:
                print(f"  план 1625: {len(jobs)}/{tt + yt}, ближайший чужой кадр {d:.0f} бит", flush=True)
    for j in jobs:
        JV.caption_png(j["caption"], j["px"], j["cy"])
    w = sorted(worst)
    print(f"план 1625: {len(jobs)}; ближайший кадр к чужому (вкл. JJ2) — минимум {w[0]:.0f} бит, медиана {w[len(w) // 2]:.0f}",
          flush=True)
    return jobs


# ---------------- сборка ----------------
_CL = None


def build(job: dict) -> str:
    """Общая очередь двух машин: ролик берёт тот процесс (ПК или ноутбук), который первым поставил заявку."""
    global _CL
    if "fix" in str(job["out"]):                        # пересборка фикса — без заявок
        return _build_one(job)
    if _CL is None:
        from core.farm_node import Claims
        _CL = Claims(JV.P["work"] / "claims")
    dest = Path(job["out"]) / JV.vname(job)
    key = dest.stem
    if dest.exists() or not _CL.take(key):
        return f"пропуск {dest.name}"
    try:
        tmp = dest.with_name(dest.stem + ".part.mp4")
        msg = _build_one(dict(job, _dest=str(tmp)))
        import os
        os.replace(tmp, dest)
        _CL.done(key)
        return msg
    except Exception:
        _CL.drop(key)
        raise


def _build_one(job: dict) -> str:
    from core.gpu_slots import gpu_slot
    W, H, FPS, TOTAL, NF = JV.W, JV.H, JV.FPS, JV.TOTAL, JV.NF
    dest = Path(job["_dest"]) if job.get("_dest") else Path(job["out"]) / JV.vname(job)
    cap, cx, cy = JV.caption_crop(JV.caption_png(job["caption"], job["px"], job["cy"]))
    bx, by, bw, bh = JV.band_box(job)
    ins, parts, alab = [], [], []
    for k, p in enumerate(job["pieces"]):
        x0, y0, ww, wh = JV.window(p["z"], p["px"], p["py"]) if not p["cut"] else \
            ((JV.SW - 1920 / p["z"]) / 2, (JV.SH - 1080 / p["z"]) / 2, 1920 / p["z"], 1080 / p["z"])
        L, T = round(x0 / 2) * 2, round(y0 / 2) * 2
        R_, B_ = JV.SW - L - round(ww / 2) * 2, JV.SH - T - round(wh / 2) * 2
        src_len = p["len"] * SP
        ins += ["-c:v", "h264_cuvid", "-crop", f"{T}x{max(0, B_)}x{L}x{max(0, R_)}", "-resize", f"{bw}x{bh}",
                "-ss", f"{p['a']:.3f}", "-t", f"{src_len + 0.8:.3f}", "-i", str(JV.LV_FILE[p["lvl"]])]   # запас: иначе tpad клонирует последний кадр
        # ×2: метки времени /2, затем ровно 30 к/с — берётся каждый второй кадр исходника (30 к/с), без повторов
        parts.append(f"[{k}:v]setpts=(PTS-STARTPTS)/{SP},fps={FPS},format=yuv420p,setsar=1,tpad=stop_mode=clone:stop=3,"
                     f"trim=end_frame={p['frames']},setpts=PTS-STARTPTS[v{k}]")
        parts.append(f"[{k}:a]atrim=0:{src_len:.3f},asetpts=PTS-STARTPTS,atempo={SP},aresample=48000,afade=t=in:d=0.04,"
                     f"afade=t=out:st={p['len'] - 0.05:.3f}:d=0.05[ga{k}]")
        alab.append(f"[ga{k}]")
    n = len(job["pieces"])
    ci = n + 2                                                       # вход щелчка
    clk = job["clicks"]
    parts += ["".join(f"[v{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0,{JV.grade_expr(job)},format=yuv420p,"
              f"pad={W}:{H}:{bx}:{by}:black[s1]",
              f"[s1][{n}:v]overlay={cx}:{cy}:shortest=1,tpad=stop_mode=clone:stop=3,format=yuv420p[v]",
              "".join(alab) + f"concat=n={n}:v=0:a=1,volume={job['game_vol']}[game]",
              f"[{n + 1}:a]atrim=0:{TOTAL},asetpts=PTS-STARTPTS,afade=t=in:d=0.3[mus]"]
    mix = ["[mus]", "[game]"]
    if clk:
        parts.append(f"[{ci}:a]aresample=48000,aformat=channel_layouts=stereo,volume={job['click_vol']},"
                     f"asplit={len(clk)}" + "".join(f"[c{q}]" for q in range(len(clk))))
        for q, t in enumerate(clk):
            ms = round(t * 1000)
            parts.append(f"[c{q}]adelay={ms}|{ms}[d{q}]")
            mix.append(f"[d{q}]")
    parts.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,atrim=0:{TOTAL},"
                 f"afade=t=out:st={TOTAL - 0.4}:d=0.4[a]")
    mus = ["-ss", f"{job['mus_ss']:.2f}", "-t", f"{TOTAL + 0.5}", "-i", str(JV.music_norm(job["music"]))]
    clk_in = ["-i", str(CLICKS[job["click_f"]])] if clk else []
    with gpu_slot():
        cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-loop", "1", "-i", str(cap), *mus, *clk_in,
               "-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]", "-frames:v", str(NF), "-t", f"{TOTAL}",
               "-r", str(FPS), *JV.ENC, str(dest)]
        subprocess.run(cmd, check=True, timeout=300)
    return f"1625 {job['tag']} {dest.name} щелчков {len(clk)}"


def gpu_pred() -> dict:
    """Прогноз отпечатков кадров ролика на ВИДЕОКАРТЕ — общий для плана и фикса (подробности — plan_gpu)."""
    import torch
    import torch.nn.functional as F
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    dt = torch.float16 if dev == "cuda" else torch.float32
    Q = JV.Q
    lv = sorted(JV.P["spans"])
    off, t0s, nfr, arrs, o = {}, {}, {}, [], 0
    for lvl in lv:
        t0, a = JV.src_small(lvl)
        off[lvl], t0s[lvl], nfr[lvl] = o, t0, len(a)
        arrs.append(torch.from_numpy(np.ascontiguousarray(a)))
        o += len(a)
    SRC = torch.cat(arrs).to(dev)                                       # uint8 [кадры, 135, 292] ≈ 190 МБ
    SH8, SW8 = SRC.shape[1], SRC.shape[2]
    CW, CH = JV.W // Q, JV.H // Q
    s0, s1 = JV.STRIP[0] // Q, JV.STRIP[1] // Q
    BW8, BH8 = round(1080 / Q), round(608 / Q)                          # полоса во всю ширину (s = 1.0)
    caps: dict = {}

    def cap(px: int, cy: int):
        if px not in caps:
            L_, A_ = JV.caption_small(0, px, JV.H // 2)
            caps[px] = (torch.tensor(L_, device=dev), torch.tensor(A_, device=dev))
        L_, A_ = caps[px]
        sh = round((cy - JV.H // 2) / Q)
        return torch.roll(L_, sh, 0), torch.roll(A_, sh, 0)

    NFR = round(JV.TOTAL * JV.HFPS)

    def frames_of(job: dict) -> tuple[list[int], list[tuple]]:
        idx, win = [], []
        for i in range(NFR):
            t = i / JV.HFPS
            acc = 0.0
            for pc in job["pieces"]:
                if t < acc + pc["len"] or pc is job["pieces"][-1]:
                    break
                acc += pc["len"]
            fi = min(nfr[pc["lvl"]] - 1, max(0, round((pc["a"] + (t - acc) * SP - t0s[pc["lvl"]]) * JV.HFPS)))
            x0, y0, ww, wh = JV.window(pc["z"], pc["px"], pc["py"]) if not pc.get("cut") else \
                ((JV.SW - 1920 / pc["z"]) / 2, (JV.SH - 1080 / pc["z"]) / 2, 1920 / pc["z"], 1080 / pc["z"])
            idx.append(off[pc["lvl"]] + fi)
            win.append((x0 / Q, y0 / Q, ww / Q, wh / Q))
        return idx, win

    jx = (torch.arange(2 * BW8, device=dev, dtype=torch.float32) + 0.5) / (2 * BW8)
    jy = (torch.arange(2 * BH8, device=dev, dtype=torch.float32) + 0.5) / (2 * BH8)

    def hashes_for(cands: list[dict]) -> tuple[torch.Tensor, torch.Tensor]:
        """[кандидаты, кадры, 256] и зеркальные — пачками по 8 кандидатов (≈ 50 МБ на вырез)."""
        H_, M_ = [], []
        for c0 in range(0, len(cands), 8):
            part = cands[c0:c0 + 8]
            idx, win = [], []
            for j in part:
                a, w = frames_of(j)
                idx += a
                win += w
            win_t = torch.tensor(win, device=dev, dtype=torch.float32)
            xs = win_t[:, 0:1] + jx[None, :] * win_t[:, 2:3]
            ys = win_t[:, 1:2] + jy[None, :] * win_t[:, 3:4]
            gx = (2 * xs / SW8 - 1)[:, None, :].expand(-1, len(jy), -1)
            gy = (2 * ys / SH8 - 1)[:, :, None].expand(-1, -1, len(jx))
            grid = torch.stack([gx, gy], -1)
            src = SRC[torch.tensor(idx, device=dev)].unsqueeze(1).float()
            band = F.avg_pool2d(F.grid_sample(src, grid, mode="bilinear", padding_mode="border", align_corners=False), 2)
            cv = torch.zeros((len(idx), CH, CW), device=dev)
            for q, j in enumerate(part):
                byq = round(JV.band_box(j)[1] / Q)
                sl = slice(q * NFR, (q + 1) * NFR)
                cv[sl, byq:byq + BH8] = band[sl, 0, :max(0, min(BH8, CH - byq))]
                L_, A_ = cap(j["px"], j["cy"])
                cv[sl] = cv[sl] * (1 - A_) + L_ * A_
            h = F.adaptive_avg_pool2d(cv[:, s0:s1].clamp(0, 255).round()[:, None], (16, 17))[:, 0]
            m = h.flip(-1)
            H_.append((h[:, :, 1:] > h[:, :, :-1]).reshape(len(part), NFR, 256))
            M_.append((m[:, :, 1:] > m[:, :, :-1]).reshape(len(part), NFR, 256))
            del src, band, cv, grid
        return torch.cat(H_).to(dt), torch.cat(M_).to(dt)

    def min_dist(C_: torch.Tensor, A: torch.Tensor, sa: torch.Tensor) -> torch.Tensor:
        """[кандидаты, кадры, 256] против банка [N, 256] → ближайший кадр на кандидата (бит)."""
        out = []
        flat = C_.reshape(-1, 256)
        sc = flat.float().sum(1)
        for r0 in range(0, len(flat), 1024):                            # куски ≤ ~64 МБ
            d = sc[r0:r0 + 1024, None] + sa[None, :] - 2 * (flat[r0:r0 + 1024] @ A.T).float()
            out.append(d.min(1).values)
        return torch.cat(out).reshape(C_.shape[0], C_.shape[1]).min(1).values

    return dict(hashes_for=hashes_for, min_dist=min_dist, NFR=NFR, dev=dev, dt=dt, torch=torch)


def plan_gpu(proj: str, tt: int, yt: int, seed: int, tries: int) -> list[dict]:
    """План на ВИДЕОКАРТЕ (юзер 19.11: «расчёт всегда на видеокарте»): все кандидаты ролика — пачкой.
    Кадры уровней (6 к/с, 1/8) лежат в видеопамяти, окно 16:9 вырезается grid_sample (×2 и среднее 2×2 ≈ BOX),
    полоса ставится на чёрный холст 135×240, сверху подпись (альфа), полоса проверки → 17×16 → dHash 256 бит
    (и зеркально); расстояния до банка (свои принятые + старая JJ2) — матричное умножение кусками ≤ ~64 МБ, half."""
    G = gpu_pred()
    torch, dev, dt, NFR = G["torch"], G["dev"], G["dt"], G["NFR"]
    hashes_for, min_dist = G["hashes_for"], G["min_dist"]
    rng = random.Random(seed)
    px0 = JV.caption_px()
    old = torch.tensor(old_bank(), device=dev, dtype=dt)
    BANK = torch.zeros((len(old) + (tt + yt) * NFR, 256), device=dev, dtype=dt)   # банк — один раз (урок 1626)
    BANK[:len(old)] = old
    nb = len(old)
    jobs, worst = [], []
    for tag, cnt in (("tt", tt), ("yt", yt)):
        for i in range(1, cnt + 1):
            cands = [make_job(proj, i, tag, rng, px0) for _ in range(tries)]
            Hc, Mc = hashes_for(cands)
            A = BANK[:nb]
            sa = A.float().sum(1)
            d = torch.minimum(min_dist(Hc, A, sa), min_dist(Mc, A, sa))
            ok = torch.nonzero(d > JV.PLAN_THR).flatten()
            k = int(ok[0]) if len(ok) else int(d.argmax())
            jobs.append(cands[k])
            worst.append(float(d[k]))
            BANK[nb:nb + NFR] = Hc[k]
            nb += NFR
            if len(jobs) % 50 == 0:
                print(f"  план 1625 (видеокарта): {len(jobs)}/{tt + yt}, ближайший чужой кадр {worst[-1]:.0f} бит", flush=True)
                torch.cuda.empty_cache() if dev == "cuda" else None
    del G
    if dev == "cuda":
        torch.cuda.empty_cache()
    for j in jobs:
        JV.caption_png(j["caption"], j["px"], j["cy"])
    w = sorted(worst)
    print(f"план 1625: {len(jobs)}; ближайший кадр к чужому (вкл. JJ2) — минимум {w[0]:.0f} бит, медиана {w[len(w) // 2]:.0f}; "
          f"≤ {JV.THR}: {sum(x <= JV.THR for x in w)}", flush=True)
    return jobs


def bad_list(files: list[Path]) -> list[int]:
    from concurrent.futures import ThreadPoolExecutor
    from core import gpu_ffmpeg as G_
    with ThreadPoolExecutor(10) as ex:
        r = list(ex.map(lambda f: bool(G_.bad_frames(f)), files))
    return [i for i, b in enumerate(r) if b]


def fix2(jobs: list[dict], files: list[Path], seed: int, workers: int, rounds: int = 6, tries: int = 400,
         check_bad: bool = False) -> None:
    """Фикс по НАСТОЯЩИМ файлам — против своих И против старой JJ2 (JV.fix видел только свои). Минимальный набор
    роликов с общими кадрами → для каждого 400 кандидатов, прогноз на видеокарте против настоящих отпечатков всех
    остальных (свои + JJ2) → лучший рендерится → принят, только если его настоящие кадры дальше THR от всех."""
    import shutil
    from core.uniq_check import bad_set, hashes, similarity, vhash
    old = sorted(f for d in OLD for f in d.glob("*.mp4"))
    G = gpu_pred()
    torch, dev, dt = G["torch"], G["dev"], G["dt"]
    rng = random.Random(seed * 31 + 7)
    px0 = JV.caption_px()
    tmp = JV.P["work"] / "fix2"
    for r in range(1, rounds + 1):
        c6, c3 = JV.P["work"] / "hash_fix6.npz", JV.P["work"] / "hash_fix3.npz"
        pair = vs = None
        for fps, c in ((6, c6), (3, c3)):
            p_, v_ = similarity(files, refs=old, strips=[JV.STRIP], fps=fps, thr=JV.THR, cache=c)
            pair = p_ if pair is None else np.maximum(pair, p_)
            vs = v_ if vs is None else np.maximum(vs, v_)
        pend = bad_set(pair, vs)
        fr_bad = bad_list(files) if check_bad else []
        pend = sorted(set(pend) | set(fr_bad))
        print(f"фикс2, круг {r}: роликов с общими кадрами (свои + JJ2) или браком кадров — {len(pend)} "
              f"(брак кадров {len(fr_bad)})", flush=True)
        if not pend:
            return
        H6 = hashes(files + old, [JV.STRIP], 6, c6)
        H3 = hashes(files + old, [JV.STRIP], 3, c3)
        allh = {str(f): np.concatenate([H6[str(f)], H3[str(f)]]) for f in files + old}
        cand = []
        for i in pend:
            others = [f for k, f in enumerate(files) if k != i] + old
            A = torch.tensor(np.concatenate([allh[str(f)][:, 0] for f in others]), device=dev, dtype=dt)
            sa = A.float().sum(1)
            cs = [make_job("c1625", jobs[i]["n"], jobs[i]["tag"], rng, px0) for _ in range(tries)]
            Hc, Mc = G["hashes_for"](cs)
            d = torch.minimum(G["min_dist"](Hc, A, sa), G["min_dist"](Mc, A, sa))
            k = int(d.argmax())
            j = dict(cs[k], out=str(tmp / f"r{r}_{jobs[i]['tag']}"))
            Path(j["out"]).mkdir(parents=True, exist_ok=True)
            cand.append((i, j))
            del A, Hc, Mc
        if dev == "cuda":
            torch.cuda.empty_cache()
        with ProcessPoolExecutor(workers) as ex:
            list(ex.map(JV._build, [("c1625", j) for _, j in cand]))
        acc = 0
        for i, j in cand:
            f = Path(j["out"]) / JV.vname(j)
            h = np.concatenate([vhash(f, [JV.STRIP], q) for q in (6, 3)])
            others = [x for k, x in enumerate(files) if k != i] + old
            A = np.concatenate([allh[str(x)][:, 0] for x in others]).astype(np.float32)
            M = np.concatenate([allh[str(x)][:, 1] for x in others]).astype(np.float32)
            C = h[:, 0].astype(np.float32)
            sc = C.sum(1)[:, None]
            dmin = min((sc + A.sum(1)[None] - 2 * C @ A.T).min(), (sc + M.sum(1)[None] - 2 * C @ M.T).min())
            from core import gpu_ffmpeg as G_
            if dmin > JV.THR and not G_.bad_frames(f):
                shutil.move(str(f), str(files[i]))
                allh[str(files[i])] = h
                jobs[i] = {kk: vv for kk, vv in j.items() if kk != "out"}
                acc += 1
        print(f"  фикс2, круг {r}: заменено {acc} из {len(cand)}", flush=True)


JV.make_job = make_job
JV.predict = predict
JV.plan = plan_gpu
JV.build = build


def run_part(argv: list[str]) -> int:
    """Две машины: --shard r/k — свои ролики плана (по номеру в плане), готовые пропускаются; --finalize — только
    fix по готовым файлам + итоговая проверка (свои + против JJ2). План берётся из кэша (считается заранее --plan-only)."""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", type=int, default=200)
    ap.add_argument("--yt", type=int, default=200)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1625)
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--finalize", action="store_true")
    ap.add_argument("--reverse", action="store_true", help="с конца очереди (вторая машина)")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    JV._init("c1625")
    pf = JV.P["work"] / f"plan_{a.tt}_{a.yt}_{a.seed}.json"
    jobs = json.loads(pf.read_text(encoding="utf-8"))
    for i in range(len(JV.MUSIC)):
        JV.music_norm(i)
    for j in jobs:
        JV.caption_png(j["caption"], j["px"], j["cy"])
    outs = {"tt": ROOT / "output" / f"{JV.P['out']}_TT_{a.tt}", "yt": ROOT / "output" / f"{JV.P['out']}_YT_{a.yt}"}
    files = [outs[j["tag"]] / JV.vname(j) for j in jobs]
    if not a.finalize:
        sr, sk = (int(x) for x in a.shard.split("/"))
        for tag in ("tt", "yt"):
            mine = [j for q, j in enumerate(jobs) if q % sk == sr and j["tag"] == tag
                    and not (outs[tag] / JV.vname(j)).exists()]
            if a.reverse:
                mine = mine[::-1]
            if mine:
                JV.run("c1625", mine, outs[tag], a.jobs)
        return 0
    missing = [f for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"не хватает {len(missing)} роликов, напр. {missing[0].name}")
    fix2(jobs, files, a.seed, a.jobs, check_bad=True)
    pf.write_text(json.dumps(jobs, indent=0), encoding="utf-8")
    from core.uniq_check import similarity
    old = sorted(f for d in OLD for f in d.glob("*.mp4"))
    for fps in (6, 3):
        pair, vs = similarity(files, refs=old, strips=[JV.STRIP], fps=fps, thr=JV.THR,
                              cache=JV.P["work"] / f"hash_final{fps}.npz")
        tri = pair[np.triu_indices(len(files), 1)]
        print(f"ПРОВЕРКА {fps} к/с: свои — худшая пара {tri.max() * 100:.2f} %, пар с общими кадрами {int((tri > 0).sum())}; "
              f"против JJ2 — худшая {vs.max() * 100:.2f} %, роликов с общими кадрами {int((vs.max(1) > 0).sum())}",
              flush=True)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--shard" in a or "--finalize" in a:
        raise SystemExit(run_part(a))
    if "--seed" not in a:
        a += ["--seed", "1625"]
    sys.argv = [sys.argv[0], "--proj", "c1625"] + a
    raise SystemExit(JV.main())
