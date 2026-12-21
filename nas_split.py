"""Разбивка готовых папок на NAS кусками по 200 (последний — остаток): 500 → 200 + 200 + 100 (юзер 24.11: «все следующие проекты также»).
Папки ≤ 200 не трогаем. Имя: <база без _N>_<размер>_p<i>. Подпись.txt примера переписывается списком новых ссылок.
  python nas_split.py <папка_NAS> [<папка_NAS> …] [--example "output/_примеры/…"]"""
import os, re, sys
from pathlib import Path
NAS = Path(chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi"); CH = int(os.environ.get("NAS_CHUNK", "200"))  # 2128: 250 по ТЗ


def split(name: str) -> list[str]:
    src = NAS / name
    if not NAS.exists():
        raise SystemExit(f"NAS недоступен: {NAS}")
    if not src.is_dir():
        raise SystemExit(f"нет папки на NAS: {src}")
    fs = sorted(f.name for f in src.iterdir() if f.suffix.lower() == ".mp4") if src.is_dir() else []
    if len(fs) <= CH:
        return [name] if fs else []
    base = re.sub(r"_\d+$", "", name)
    out, parts = [], [fs[i:i + CH] for i in range(0, len(fs), CH)]
    for i, part in enumerate(parts, 1):
        dst = f"{base}_{len(part)}_p{i}"
        (NAS / dst).mkdir(exist_ok=True)
        for f in part:
            (src / f).rename(NAS / dst / f)
        out.append(dst)
    if not any(src.iterdir()):
        src.rmdir()
    got = sum(len(list((NAS / d).glob("*.mp4"))) for d in out)
    assert got == len(fs), f"{name}: было {len(fs)}, стало {got}"
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    ex = None
    if "--example" in a:
        i = a.index("--example"); ex = Path(a[i + 1]); del a[i:i + 2]
    res = [d for n in a for d in split(n)]
    print("\n".join(str(NAS / d) for d in res))
    if ex and (ex / "подпись.txt").exists():
        head = (ex / "подпись.txt").read_text(encoding="utf-8").split("\r\n\r\n")[0]
        (ex / "подпись.txt").write_bytes((head + "\r\n\r\n" + "\r\n".join(str(NAS / d) for d in res) + "\r\n").encode("utf-8"))
