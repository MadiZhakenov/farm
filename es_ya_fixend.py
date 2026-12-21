"""Яндекс «ES YA»: ролики, собранные до правок 16.12 (пэкшот 1,2 с, старый звук текста) — пэкшот продлить до 2,5 с
(стоп-кадр последнего кадра: заставка к этому моменту уже неподвижна) и заменить звук (свуш H, звук под новую длину).
  python es_ya_fixend.py [процессов=4]          список — output/_work/es_ya/batch/done_before_end.txt"""
import json, os, subprocess, sys, time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = ROOT / "output/_work/es_ya/batch"
MARK = B / "fixend"


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout.strip() or 0)


def work(jobs):
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    import es_ya_kit as K, es_ya_core as core, es_ya_v3 as V, es_ya_cache
    n = 0
    for j in jobs:
        out = Path(j["out"]); mk = MARK / out.stem
        if not out.exists() or mk.exists():
            continue
        a = V.load(j["sel"]); st = es_ya_cache.states(a); R = V.make_recipe(j["concept"], a, j["var"])
        P = core.Plan(typing_s=len(st["plan"]) / core.FPS, **R.plan_kw()); P.off = R.pre_s(P)
        want = round((R.pre_s(P) + P.t_end + R.post_s(P)) * core.FPS) / core.FPS
        d0 = dur(out); add = want - d0
        wav = out.with_name(out.stem + ".fx.wav"); tmp = out.with_name(out.stem + ".fx.mp4")
        core.build_audio(P, st, R.music, wav, extra=R.extra_sfx(P), seed=j["var"], off=P.off, tail=R.post_s(P), music_db=R.music_db)
        T = d0 - 0.30                                    # пэкшот неподвижен до последних ~0,25 с (там он гаснет) — стоп-кадр вставляем до угасания
        fc = (f"[0:v]split[a][b];[a]trim=end={T:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={max(0.0, add):.3f}[a2];"
              f"[b]trim=start={T:.3f},setpts=PTS-STARTPTS[b2];[a2][b2]concat=n=2:v=1:a=0[v]")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(out), "-i", str(wav), "-filter_complex", fc,
                            "-map", "[v]", "-map", "1:a", "-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", "20", "-maxrate", "12M", "-bufsize", "24M",
                            "-c:a", "aac", "-b:a", "192k", "-ar", str(core.SR), "-map_metadata", "-1", "-movflags", "+faststart",
                            "-shortest", str(tmp)], capture_output=True, text=True)
        wav.unlink(missing_ok=True)
        if r.returncode == 0 and abs(dur(tmp) - want) < 0.2:
            os.replace(tmp, out); mk.touch(); n += 1
        else:
            tmp.unlink(missing_ok=True); print("ОШИБКА", out.name, r.stderr[-300:], flush=True)
    return n


if __name__ == "__main__":
    procs = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    MARK.mkdir(parents=True, exist_ok=True)
    names = {Path(x.strip()).name for x in (B / "done_before_end.txt").read_text(encoding="utf-8").splitlines() if x.strip()}
    if len(sys.argv) > 2:
        names = {x for x in names if sys.argv[2] in x}
    jobs = [j for j in json.loads((B / "jobs.json").read_text(encoding="utf-8")) if Path(j["out"]).name in names]
    print(len(jobs), "роликов: пэкшот 2,5 с + звук H", flush=True)
    t = time.time()
    with Pool(procs) as p:
        n = sum(p.map(work, [jobs[k::procs] for k in range(procs)]))
    print(f"готово {n} за {time.time() - t:.0f} с", flush=True)
