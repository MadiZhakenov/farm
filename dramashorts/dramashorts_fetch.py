"""Download the first 7 episodes of every Drama Shorts series.

Source: https://topapp.xyz/web-drama-shorts/
Streams are the site's own proxy of the free window (site lock is 7).
"""
from __future__ import annotations
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401

import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "https://topapp.xyz"
CATALOG = MEDIA / "dramashorts_catalog.json"
OUT = MEDIA
REFERER = "https://topapp.xyz/web-drama-shorts/"
MAX_EP = 7
MAX_SHORT_SIDE = 720
MIN_FREE = 8 * 1024 ** 3
WORKERS = 12
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": REFERER}


def safe_name(text: str, limit: int = 50) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:limit] or "series").rstrip(" .")


def disk_free() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(OUT).free


def get_json(path: str, params: dict | None = None) -> dict:
    last = None
    for attempt in range(4):
        try:
            response = requests.get(BASE + path, params=params, headers=HEADERS, timeout=60)
            response.raise_for_status()
            body = response.json()
            if body.get("success") is not True:
                raise RuntimeError(body.get("error") or "success false")
            return body["data"]
        except (requests.RequestException, ValueError, RuntimeError, KeyError) as exc:
            last = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"{path} failed: {last}")


def pick_variant(master_url: str, playlist: str) -> tuple[str, str | None]:
    lines = [line.strip() for line in playlist.splitlines() if line.strip()]
    variants = []
    for i, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF"):
            continue
        match = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
        uri = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith("#") else ""
        if match and uri:
            width, height = int(match.group(1)), int(match.group(2))
            variants.append((min(width, height), uri))
    audio = None
    for line in lines:
        if not line.startswith("#EXT-X-MEDIA") or "TYPE=AUDIO" not in line:
            continue
        uri = re.search(r'URI="([^"]+)"', line)
        name = re.search(r'NAME="([^"]+)"', line)
        if not uri:
            continue
        audio = uri.group(1)
        if name and name.group(1) == "en-US":
            break

    def absolute(url: str) -> str:
        return urllib.parse.urljoin(master_url, url)

    if not variants:
        return master_url, absolute(audio) if audio else None
    under = [item for item in variants if item[0] <= MAX_SHORT_SIDE]
    chosen = max(under, key=lambda item: item[0])[1] if under else min(variants, key=lambda item: item[0])[1]
    return absolute(chosen), absolute(audio) if audio else None


def download_episode(master: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    playlist = requests.get(master, timeout=40, headers={
        "User-Agent": "Mozilla/5.0",
        "Referer": REFERER,
    })
    playlist.raise_for_status()
    video_url, audio_url = pick_variant(master, playlist.text)
    tmp = dest.with_suffix(".part.mp4")
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-http_persistent", "1",
        "-user_agent", "Mozilla/5.0",
        "-referer", REFERER,
        "-i", video_url,
    ]
    if audio_url:
        cmd += ["-i", audio_url, "-map", "0:v:0", "-map", "1:a:0"]
    cmd += ["-c", "copy", "-movflags", "+faststart", str(tmp)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 50_000:
        tmp.unlink(missing_ok=True)
        err = (proc.stderr or "ffmpeg failed")[-400:]
        raise RuntimeError(err)
    tmp.replace(dest)


def series_folder(series_id: str, title: str) -> Path:
    videos = OUT / "videos"
    videos.mkdir(parents=True, exist_ok=True)
    found = sorted(videos.glob(f"*_{series_id}_*"))
    if found:
        return found[0]
    return videos / f"{series_id}_{safe_name(title)}"


def series_jobs(card: dict) -> list[dict]:
    series_id = card["id"]
    title = card.get("title") or series_id
    folder = series_folder(series_id, title)
    data = get_json(f"/shorts/api/v1/series/{series_id}/episodes", {"language": "en-US"})
    items = data.get("items") or []
    chosen = []
    for ep in items:
        number = int(ep.get("number") or 0)
        if number < 1 or number > MAX_EP:
            continue
        if ep.get("locked") or not ep.get("stream"):
            continue
        chosen.append(ep)
    meta = {
        "id": series_id,
        "title": title,
        "synopsis": card.get("synopsis") or "",
        "genres": card.get("genres") or [],
        "episode_count": card.get("episodeCount"),
        "views": card.get("viewsCount"),
        "source": "https://topapp.xyz/web-drama-shorts/",
        "downloaded_episodes": [int(ep["number"]) for ep in chosen],
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    jobs = []
    for ep in chosen:
        number = int(ep["number"])
        dest = folder / f"ep_{number:02d}.mp4"
        stream = ep["stream"]
        master = stream if stream.startswith("http") else BASE + stream
        jobs.append({"title": title, "number": number, "master": master, "dest": str(dest)})
    return jobs


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    cards = json.loads(CATALOG.read_text(encoding="utf-8"))
    cards.sort(key=lambda card: int(card.get("viewsCount") or 0), reverse=True)
    if limit:
        cards = cards[:limit]
    print(f"сериалов {len(cards)}", flush=True)
    jobs: list[dict] = []
    failed_lists = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(series_jobs, card): card for card in cards}
        done = 0
        for fut in as_completed(futures):
            done += 1
            card = futures[fut]
            try:
                jobs.extend(fut.result())
            except Exception as exc:  # noqa: BLE001
                failed_lists += 1
                print(f"  список не открылся: {card.get('title', '')[:40]} {exc}", flush=True)
            if done % 50 == 0 or done == len(cards):
                print(f"  списки {done}/{len(cards)}, задач {len(jobs)}", flush=True)
    pending = [job for job in jobs if not (Path(job["dest"]).exists() and Path(job["dest"]).stat().st_size > 50_000)]
    print(f"скачать {len(pending)}, уже есть {len(jobs) - len(pending)}, ошибки списков {failed_lists}", flush=True)
    ok = 0
    bad = 0
    stopped = False

    def run(job: dict) -> str:
        dest = Path(job["dest"])
        if dest.exists() and dest.stat().st_size > 50_000:
            return "skip"
        if disk_free() < MIN_FREE:
            return "disk"
        download_episode(job["master"], dest)
        return "ok"

    pool = ThreadPoolExecutor(max_workers=WORKERS)
    futures = {pool.submit(run, job): job for job in pending}
    try:
        for fut in as_completed(futures):
            job = futures[fut]
            try:
                status = fut.result()
            except Exception as exc:  # noqa: BLE001
                bad += 1
                print(f"  ошибка {job['title'][:32]} ep {job['number']}: {exc}", flush=True)
                continue
            if status == "disk":
                stopped = True
                break
            if status == "ok":
                ok += 1
                if ok % 20 == 0:
                    print(f"  готово {ok}, ошибок {bad}, свободно {disk_free()/1024**3:.1f} ГБ", flush=True)
    finally:
        pool.shutdown(wait=not stopped, cancel_futures=True)
    print(f"итог скачано {ok}, ошибок {bad}, стоп по диску {stopped}, свободно {disk_free()/1024**3:.1f} ГБ", flush=True)


if __name__ == "__main__":
    main()
