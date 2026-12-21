"""Яндекс «ES YA»: заменить только звук (новый звук появления текста) в готовых роликах партии — видео не пересобираем.
  python es_ya_reaudio.py <буква звука> [процессов=8]      (ролики, у которых метка .snd<буква> уже есть, пропускаются)"""
import json, os, subprocess, sys, time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MARK = ROOT / "output/_work/es_ya/batch/snd"


def work(args):
    jobs, letter = args
    import es_ya_kit as K, es_ya_core as core, es_ya_v3 as V, es_ya_cache
    K.TEXT_SFX = letter
    n = 0
    for j in jobs:
        out = Path(j["out"]); mk = MARK / f"{out.stem}.{letter}"
        if not out.exists() or mk.exists():
            continue
        a = V.load(j["sel"]); st = es_ya_cache.states(a); R = V.make_recipe(j["concept"], a, j["var"])
        P = core.Plan(typing_s=len(st["plan"]) / core.FPS, **R.plan_kw()); P.off = R.pre_s(P)
        wav = out.with_name(out.stem + ".snd.wav"); tmp = out.with_name(out.stem + ".snd.mp4")
        core.build_audio(P, st, R.music, wav, extra=R.extra_sfx(P), seed=j["var"], off=P.off, tail=R.post_s(P), music_db=R.music_db)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                            "-c:a", "aac", "-b:a", "192k", "-ar", str(core.SR), "-map_metadata", "-1", "-movflags", "+faststart",
                            "-shortest", str(tmp)], capture_output=True, text=True)
        wav.unlink(missing_ok=True)
        if r.returncode == 0:
            os.replace(tmp, out); mk.touch(); n += 1
        else:
            tmp.unlink(missing_ok=True); print("ОШИБКА", out.name, r.stderr[-200:], flush=True)
    return n


if __name__ == "__main__":
    letter = sys.argv[1]; procs = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    MARK.mkdir(parents=True, exist_ok=True)
    jobs = json.loads((ROOT / "output/_work/es_ya/batch/jobs.json").read_text(encoding="utf-8"))
    only = ROOT / "output/_work/es_ya/batch/done_before_H.txt"          # только ролики, собранные до выбора звука
    if only.exists():
        names = {Path(x.strip()).name for x in only.read_text(encoding="utf-8").splitlines() if x.strip()}
        jobs = [j for j in jobs if Path(j["out"]).name in names]
    print(len(jobs), "роликов на замену звука", flush=True)
    t = time.time()
    with Pool(procs) as p:
        n = sum(p.map(work, [(jobs[k::procs], letter) for k in range(procs)]))
    print(f"звук {letter}: {n} роликов за {time.time() - t:.0f} с", flush=True)
