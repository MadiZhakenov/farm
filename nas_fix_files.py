"""Дозаливка на NAS с ноутбука файлов, у которых на NAS другой размер или их нет (29.12: у ПК связь с NAS висит).
  python nas_fix_files.py <папка> [маска] [--sha]   (--sha: сверка содержимого всех файлов; --force: перезалить все локальные)
Источник — \\192.168.11.39\farm\output\<папка>, цель — \\192.168.11.87\Madi\<папка>. Каждый файл пишется во временное имя,
сверяется sha256 чтением обратно с NAS и только потом заменяет старый. Отчёт — output/_work/nas_jobs/fix_<папка>.json."""
import fnmatch, hashlib, json, os, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = chr(92)
PC = B * 2 + "192.168.11.39" + B + "farm" + B + "output"
NAS = B * 2 + "192.168.11.87" + B + "Madi"


def sha(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha_to(p: str, limit: float = 90.0) -> str:
    """sha256 файла с NAS; не прочитался за limit с — 'timeout' (оборванная копия)."""
    import threading
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("h", sha(p)), daemon=True)
    th.start(); th.join(limit)
    return out.get("h", "timeout")


def main(folder: str, pat: str = "*.mp4", mode: str = "") -> None:
    src, dst = PC + B + folder, NAS + B + folder
    s = {e.name: e.stat().st_size for e in os.scandir(src) if fnmatch.fnmatch(e.name, pat)}
    d = {e.name: e.stat().st_size for e in os.scandir(dst) if fnmatch.fnmatch(e.name, pat)}
    todo = sorted(n for n in s if d.get(n) != s[n])
    # только файлы, что ещё лежат в папке на NAS: команда уносит выложенное в _published — вернуть его = второй выход
    # (synth_id_exp 29.12). Дописать недостающие — явный флаг --add.
    if "--add" not in sys.argv:
        todo = [n for n in todo if n in d]
    if mode.startswith("--files="):                       # явный список (битое начало при верном размере — нашёл synth_id_exp)
        todo = sorted(n for n in mode[8:].split(",") if n in s and (n in d or "--add" in sys.argv))
    if mode == "--force":                                 # все локальные файлы (оборванные копии на NAS не читаются вовсе)
        todo = sorted(n for n in s if n in d or "--add" in sys.argv)
    if mode == "--sha":
        bad = []
        # sha исходников, посчитанные на самом ПК (output/_work/nas_jobs/sha_<папка>.json: имя → [размер, mtime, sha]) —
        # вдвое меньше чтения по сети; размер или дата файла другие → считаем заново по сети
        try:
            P = json.loads((ROOT / "output" / "_work" / "nas_jobs" / f"sha_{folder}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            P = {}

        def pre(n: str) -> str:
            v = P.get(n)
            if not v:
                return ""
            st = os.stat(src + B + n)
            return v[2] if v[0] == st.st_size and abs(v[1] - st.st_mtime) < 1 else ""
        for n in sorted(s):
            if n in todo:
                continue
            if sha_to(dst + B + n) != (pre(n) or sha(src + B + n)):
                bad.append(n)
        todo = sorted(set(todo) | set(bad))
    res = {"folder": folder, "pc": len(s), "nas_before": len(d), "todo": todo, "files": {}}
    from nas_write_lock import nas_lock
    lk = nas_lock(f"nas_fix_files {folder}"); lk.__enter__()   # один писатель на NAS за раз
    for n in todo:
        a, b, tmp = src + B + n, dst + B + n, dst + B + n + ".part"
        t = time.time()
        try:
            shutil.copyfile(a, tmp)
            ok = sha(a) == sha(tmp)
            if not ok:
                os.remove(tmp); res["files"][n] = "sha не совпал"; continue
            try:
                os.replace(tmp, b)
            except OSError:
                os.remove(b); os.replace(tmp, b)
            res["files"][n] = f"ok {s[n]} B, {time.time() - t:.0f} с"
        except OSError as e:
            res["files"][n] = f"ошибка: {e}"
            try:
                os.remove(tmp)
            except OSError:
                pass
    lk.__exit__(None, None, None)
    d2 = {e.name: e.stat().st_size for e in os.scandir(dst) if fnmatch.fnmatch(e.name, pat)}
    res["nas_after_same_size"] = sum(1 for n in s if d2.get(n) == s[n])
    res["leftover_part"] = [n for n in os.listdir(dst) if n.endswith(".part")]
    (ROOT / "output" / "_work" / "nas_jobs" / f"fix_{folder}.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
