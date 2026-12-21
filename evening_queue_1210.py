"""Вечерняя очередь 10.12 (юзер ушёл: «делай проекты по очереди, а не параллельно»): проект за проектом на ПК + ноутбуке.

Для каждого проекта: запуск сборки на ПК (если ещё не идёт) + задание ноутбуку (farm_jobs) → ждём, пока все папки
наполнятся (сборка на ПК упала / закончилась с недостачей → перезапуск, заявки подберут брошенное) → проверка всех
файлов (preflight) → NAS \\\\192.168.11.87\\Madi\\<папка> (robocopy /MT:32, сверка числа) → примеры + подпись.txt → следующий.
Лог: output/_work/evening_queue_1210.log; итоги по проектам: output/_work/evening_queue_1210.json.

  python evening_queue_1210.py 2183 2169 2180 2170
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.preflight import check_files  # noqa: E402

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
BS = chr(92)
MADI = BS * 2 + "192.168.11.87" + BS + "Madi"
LOG = ROOT / "output" / "_work" / "evening_queue_1210.log"
RES = ROOT / "output" / "_work" / "evening_queue_1210.json"
CRLF = chr(13) + chr(10)


def folders_2180() -> list[tuple[str, int]]:
    out = []
    for pl in ("TT", "YT"):
        out += [(f"2180_idlebank_{pl}_250_p{k + 1}", 250) for k in range(7)] + [(f"2180_idlebank_{pl}_50_p8", 50)]
    return out + [("2180_idlebank_IG_100", 100)]


P = {
    "2183": dict(
        name="2183 OneState memes mix", title="POST-2183 OneState · мемы ONESTATE13 вперемешку (кортизол / teammate with no mic), 6 с",
        pc=["build_onestate_memes_q.py", "--proj", "2183", "--jobs", "6"],
        lap=["build_onestate_memes_q.py", "--proj", "2183", "--jobs", "3", "--reverse"],
        folders=[(f"2183_onestate_ONESTATE13_{pl}_250_p{k + 1}", 250) for pl in ("TT", "YT") for k in range(8)],
        dur=(5.9, 6.1)),
    "2169": dict(
        name="2169 OneState cortisol + no mic", title="POST-2169 OneState · кортизол +2250 и «teammate with no mic» 500 TT + 500 YT, 6 с",
        pc=["build_onestate_memes_q.py", "--proj", "2169", "--jobs", "6"],
        lap=["build_onestate_memes_q.py", "--proj", "2169", "--jobs", "3", "--reverse"],
        folders=[(f"2169_onestate_ONESTATE13_250_p{k}", 250) for k in range(2, 11)] +
                [(f"2169_onestate_ONESTATE13_nomic_{pl}_250_p{k}", 250) for pl in ("TT", "YT") for k in (1, 2)],
        dur=(5.9, 6.1)),
    "2180": dict(
        name="2180 Idle Bank Tycoon +3700", title="POST-2180 Idle Bank Tycoon · +1800 TT + 1800 YT + 100 IG (монтаж G/I/H, b⭐nk), 6 с",
        pc=["build_2180_ibt.py", "--batch", "--jobs", "8"],
        lap=["build_2180_ibt.py", "--batch", "--jobs", "3", "--reverse"],
        folders=folders_2180(), dur=(5.9, 6.1)),
    "2170": dict(
        name="2170 OneState KR comment", title="POST-2170 OneState · caption / геймплей / KR-комментарий, STATEDQVH, 7 с",
        pc=["build_2170_os_comment.py", "--batch", "--jobs", "6"],
        lap=["build_2170_os_comment.py", "--batch", "--jobs", "3", "--reverse"],
        folders=[(f"2170_onestate_STATEDQVH_{pl}_200_p{k}", 200) for pl in ("TT", "YT") for k in range(1, 6)],
        dur=(6.9, 7.1)),
    "2171a": dict(
        name="2171 Bandle top-up 2125", title="POST-2171 Bandle · добивка 2125 «лицо + игра» до 500 TT / 500 YT / 100 IG (новые 201–500 / 51–100)",
        pc=["build_2125_bandle.py", "--batch", "--topup", "--jobs", "6"],
        lap=["build_2125_bandle.py", "--batch", "--topup", "--jobs", "3", "--reverse"],
        folders=[("2125_bandle_TT_200_p2", 200), ("2125_bandle_TT_100_p3", 100), ("2125_bandle_YT_200_p2", 200),
                 ("2125_bandle_YT_100_p3", 100), ("2125_bandle_INSTA_50_p2", 50)], dur=(5.9, 6.1)),
    "2171b": dict(
        name="2171 Bandle top-up 2126", title="POST-2171 Bandle · добивка 2126 «me vs my boyfriend» до 500 TT / 500 YT / 100 IG (новые 201–500 / 51–100)",
        pc=["build_2126_bandle.py", "--batch", "--topup", "--jobs", "3"],
        lap=["build_2126_bandle.py", "--batch", "--topup", "--jobs", "2", "--reverse"],
        folders=[("2126_bandle_TT_200_p2", 200), ("2126_bandle_TT_100_p3", 100), ("2126_bandle_YT_200_p2", 200),
                 ("2126_bandle_YT_100_p3", 100), ("2126_bandle_INSTA_50_p2", 50)], dur=(15.0, 32.0)),
    "2166": dict(
        name="2166 Nixly AI", title="POST-2166 Nixly AI x Reachify · реальный проход по nixlyai.com + реакция, голос TikTok",
        pc=["build_2166_nixly.py", "--batch", "--jobs", "5"],
        lap=["build_2166_nixly.py", "--batch", "--jobs", "2", "--reverse"],
        folders=[("2166_nixlyai_200_p1", 200), ("2166_nixlyai_100_p2", 100)], dur=(20.0, 34.0)),
    "2185": dict(
        name="2185 Gains text walls", title="POST-2185 Gains · текстволлы, 9 историй ТЗ, микс 1 экран / 2 экрана, 12 с (без соцсети)",
        pc=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--jobs", "6"],
        lap=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--jobs", "2", "--reverse"],
        folders=[("2185_gains_200_p1", 200), ("2185_gains_50_p2", 50)], dur=(11.9, 12.1), loud=10 ** 6),
    "2185tt": dict(
        name="2185 Gains text walls TT", title="POST-2185 Gains · текстволлы TikTok, микс 1 экран / 2 экрана, 12 с, звук из ТЗ",
        pc=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "TT", "--jobs", "6"],
        lap=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "TT", "--jobs", "2", "--reverse"],
        folders=[("2185_gains_TT_250", 250)], dur=(11.9, 12.1), loud=10 ** 6),
    "2185ig": dict(
        name="2185 Gains text walls IG", title="POST-2185 Gains · текстволлы Instagram, микс 1 экран / 2 экрана, 12 с, звук из ТЗ",
        pc=["build_2185_gains_walls.py", "--batch", "--mix", "50", "--plat", "IG", "--jobs", "6"],
        lap=["build_2185_gains_walls.py", "--batch", "--mix", "50", "--plat", "IG", "--jobs", "2", "--reverse"],
        folders=[("2185_gains_IG_50", 50)], dur=(11.9, 12.1), loud=10 ** 6),
    "2185tt2": dict(
        name="_tmp 2185 TT2", title="POST-2185 Gains · добивка TT 251–500, микс 1 экран / 2 экрана, 12 с, TikTok, звук из ТЗ",
        pc=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "TT", "--start", "250", "--jobs", "6"],
        lap=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "TT", "--start", "250", "--jobs", "2", "--reverse"],
        folders=[("2185_gains_TT_250_p2", 250)], dur=(11.9, 12.1), loud=10 ** 6),
    "2185yt2": dict(
        name="_tmp 2185 YT2", title="POST-2185 Gains · добивка YT 251–500, микс 1 экран / 2 экрана, 12 с, YouTube, звук без Content ID",
        pc=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "YT", "--start", "250", "--jobs", "6"],
        lap=["build_2185_gains_walls.py", "--batch", "--mix", "250", "--plat", "YT", "--start", "250", "--jobs", "2", "--reverse"],
        folders=[("2185_gains_YT_250_p2", 250)], dur=(11.9, 12.1), loud=10 ** 6),
    "2184": dict(
        name="2184 OneState comments v3", title="POST-2184 OneState · повтор ТЗ OneState 5: только коммент, 3 новых макета (наклейка TikTok / X тёмная / X под окном), 36 новых текстов, STATE9CNL, 7 с",
        pc=["build_2184_os_comments.py", "--batch", "--upto", "250", "--jobs", "6"],
        lap=["build_2184_os_comments.py", "--batch", "--upto", "250", "--jobs", "3", "--reverse"],
        folders=[(f"2184_onestate_STATE9CNL_{pl}_{n}_p{k}", n) for pl in ("TT", "YT") for n, k in ((200, 1), (50, 2))],
        dur=(6.9, 7.1)),
}


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def done_count(folder: str) -> int:
    d = ROOT / "output" / folder
    if not d.is_dir():
        return 0
    n = sum(1 for f in d.glob("*.mp4") if "part" not in f.name)
    return n or sum(1 for _ in d.glob("sort_1_*.jpg"))       # карусели (2384): одна карусель = один sort_1_*


def complete(p: dict) -> tuple[int, int]:
    return sum(min(done_count(f), n) for f, n in p["folders"]), sum(n for _, n in p["folders"])


def running(script_args: list[str]) -> bool:
    """Идёт ли уже такая сборка на ПК (по командной строке)."""
    key = " ".join(script_args[:3])
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ForEach-Object { $_.CommandLine }"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or r.stdout is None:          # PowerShell не ответил (нагрузка) — считать, что идёт
        return True
    return any(key in (ln or "") and "evening_queue" not in ln for ln in r.stdout.splitlines())


def laptop(args: list[str]) -> None:
    r = subprocess.run([PY, "farm_jobs.py", "run", "--hosts", "ttshop", "--copies", "1", *args], cwd=ROOT,
                       capture_output=True, text=True)
    log(f"ноутбук: {' '.join(args)} → {r.stdout.strip()[-120:]} {r.stderr.strip()[-200:]}")


def build(pid: str, p: dict) -> None:
    got, tot = complete(p)
    if got >= tot:
        return
    procs: list = []
    lap_started = running(p["pc"])          # 2183 запущен вручную вместе с ноутбуком
    t0, last, last_t, last_log = time.time(), -1, time.time(), time.time()
    while True:
        got, tot = complete(p)
        if got >= tot:
            break
        if got != last:
            last, last_t = got, time.time()
        # ПК: первый запуск; потом — только если сборка завершилась, а роликов нет 3 мин (брошенные заявки ноутбука и т. п.)
        if not running(p["pc"]) and (not procs or time.time() - last_t > 180):
            lg = ROOT / "output" / "_work" / f"evening_{pid}_pc.log"
            procs.append(subprocess.Popen([PY, "-X", "utf8", "-u", *p["pc"]], cwd=ROOT, stdout=lg.open("a", encoding="utf-8"),
                                          stderr=subprocess.STDOUT))
            log(f"{pid}: ПК {' '.join(p['pc'])} (готово {got} из {tot})")
            last_t = time.time()
            if not lap_started and p.get("lap"):              # без ноутбука, если сборщик только для видеокарты ПК
                time.sleep(20)
                laptop(p["lap"])
                lap_started = True
        elif time.time() - last_t > 1500:             # 25 мин без прироста — что-то встало
            log(f"{pid}: 25 мин без новых роликов ({got} из {tot}) — перезапуск сборки на ПК")
            for pr in procs:
                pr.kill()
            last_t = time.time() - 200
        if time.time() - last_log > 600:
            last_log = time.time()
            log(f"{pid}: {got} из {tot}, {got / max(1e-6, (time.time() - t0) / 60):.1f}/мин")
        time.sleep(30)
    for pr in procs:
        try:
            pr.wait(timeout=120)
        except subprocess.TimeoutExpired:
            pass
    log(f"{pid}: собрано {tot} из {tot} за {(time.time() - t0) / 60:.1f} мин")


def deliver(pid: str, p: dict) -> tuple[list[str], list[str]]:
    links, allf, bads, car_ex = [], [], [], []
    for folder, n in p["folders"]:
        src = ROOT / "output" / folder
        fs = sorted(f for f in src.glob("*.mp4") if "part" not in f.name)
        if not fs and list(src.glob("sort_1_*.jpg")):          # карусели: без проверки видео, одной папкой
            links.append(deliver_carousels(pid, src, n))
            car_ex = sorted(src.glob("sort_1_*.jpg"))
            continue
        probs = check_files(fs, dur=p["dur"], loud_sample=p.get("loud", 8), threads=12)
        if probs:                                      # брак в папку не кладём: убрать в сторону и сказать юзеру
            log(f"{pid} {folder}: проблемы {len(probs)} {probs[:3]}")
            bad_dir = ROOT / "output" / "_work" / "evening_bad" / folder
            bad_dir.mkdir(parents=True, exist_ok=True)
            names = {pr.split(":")[0] for pr in probs}
            for f in fs:
                if f.name in names:
                    shutil.move(str(f), bad_dir / f.name)
                    bads.append(f"{folder}/{f.name}")
            fs = [f for f in fs if f.name not in names]
        nas = MADI + BS + folder
        was = {f.name for f in Path(nas).glob("*.mp4") if "part" not in f.name} if Path(nas).is_dir() else set()
        if len(was) >= n:                              # папка уже сдана целиком — не трогаем (юзер 14.12)
            new = [f.name for f in fs if f.name not in was]
            if new:
                raise RuntimeError(f"{folder}: уже сдана ({len(was)}), а в сборке ещё {len(new)} — сданные папки не "
                                   f"дополняем, добор — в новые папки со следующего _p<k>")
            log(f"{pid} NAS {nas}: уже сдана ({len(was)}), не трогаю")
            links.append(nas)
            allf += fs
            continue
        r = subprocess.run(["robocopy", str(src), nas, "*.mp4", "/MT:32", "/R:3", "/W:3", "/NFL", "/NDL", "/NJH", "/NP",
                            "/XF", "*part*"], capture_output=True)
        k = len([f for f in Path(nas).glob("*.mp4") if "part" not in f.name])
        log(f"{pid} NAS {nas}: {k} из {n}, robocopy {r.returncode}")
        if r.returncode >= 8:
            raise RuntimeError(f"NAS {folder}: robocopy {r.returncode}")
        links.append(nas)
        allf += fs
    ex = ROOT / "output" / "_примеры" / p["name"]
    ex.mkdir(parents=True, exist_ok=True)
    for f in random.Random(sum(map(ord, pid))).sample(allf, min(6, len(allf))):
        shutil.copy2(f, ex / f.name)
    if not allf and car_ex:                                   # пример карусели — ОДНА карусель, каждый слайд один раз (юзер 19.12)
        for f1 in random.Random(sum(map(ord, pid))).sample(car_ex, min(1, len(car_ex))):
            tail = f1.name[len("sort_1_"):]
            for f in sorted(f1.parent.glob(f"sort_*_{tail}")):
                shutil.copy2(f, ex / f.name)
    # подпись.txt — только заголовок, пустая строка и пути на NAS: без описаний, тегов и строки «N роликов» (юзер 18.12)
    (ex / "подпись.txt").write_bytes((p["title"] + CRLF + CRLF + CRLF.join(links) + CRLF).encode("utf-8"))
    return links, bads


def deliver_carousels(pid: str, src: Path, n: int) -> str:
    """Карусели (sort_{слайд}_{n}_{ID}.jpg) — одной папкой на NAS. Сданную целиком папку не трогаем (юзер 14.12)."""
    nas = MADI + BS + src.name
    have = {f.name for f in src.glob("*.jpg") if not f.name.endswith(".part.jpg")}
    was = {f.name for f in Path(nas).glob("*.jpg")} if Path(nas).is_dir() else set()
    if sum(1 for x in was if x.startswith("sort_1_")) >= n:
        new = sorted(have - was)
        if new:
            raise RuntimeError(f"{src.name}: уже сдана, а в сборке ещё {len(new)} файлов — сданные папки не дополняем")
        log(f"{pid} NAS {nas}: уже сдана ({len(was)} файлов), не трогаю")
        return nas
    r = subprocess.run(["robocopy", str(src), nas, "*.jpg", "/MT:32", "/R:3", "/W:3", "/NFL", "/NDL", "/NJH", "/NP",
                        "/XF", "*.part.jpg"], capture_output=True)
    k = len(list(Path(nas).glob("sort_1_*.jpg")))
    log(f"{pid} NAS {nas}: {k} каруселей из {n}, robocopy {r.returncode}")
    if r.returncode >= 8:
        raise RuntimeError(f"NAS {src.name}: robocopy {r.returncode}")
    return nas


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    res = json.loads(RES.read_text(encoding="utf-8")) if RES.exists() else {}
    for pid in sys.argv[1:]:
        p = P[pid]
        if res.get(pid, {}).get("links"):
            log(f"{pid}: уже сдан")
            continue
        log(f"=== {pid}: старт")
        try:
            build(pid, p)
            links, bads = deliver(pid, p)
        except Exception as e:  # noqa: BLE001
            log(f"{pid}: ОШИБКА {e!r} — дальше по очереди")
            continue
        res[pid] = dict(links=links, bad=bads, at=time.strftime("%H:%M"))
        RES.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"{pid}: СДАН {time.strftime('%H:%M')} → " + " | ".join(links))
    log("очередь пройдена")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
