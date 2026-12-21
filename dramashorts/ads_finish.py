"""Lay the craft clip under Slam Dunked, then hold each cover card for 2 seconds."""
import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from paths import ADS, MEDIA, SERIES, ASSETS, TIDE, SLAM, DRIVE  # noqa: E402,F401
import subprocess
from pathlib import Path

SLIME = Path(r"c:\Users\User\Downloads\Telegram Desktop\variants (2)\gq1dACGWzV8.mp4")
SLAM = ADS / "02_slam_dunked.mp4"
TIDE = ADS / "01_concept1.mp4"
CARD_SLAM = ADS / "card_slam.jpg"
CARD_TIDE = ADS / "card_tide.jpg"


def duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    )
    return float(out.strip())


def run(cmd):
    subprocess.run(cmd, check=True)


def with_card(src, card, out, fps, bottom, abitrate) -> None:
    length = duration(src)
    fade = 0.40
    offset = length - fade
    total = length + 2 - fade
    if bottom is not None:
        graph = (
            f"[1:v]crop=1080:960:0:560,fps={fps},format=yuv420p,"
            f"trim=duration={length:.3f},setpts=PTS-STARTPTS[bot];"
            f"[0:v]fps={fps},format=yuv420p[top];"
            f"[top][bot]overlay=0:960:eof_action=pass[body];"
            f"[2:v]scale=1080:1920:flags=lanczos,fps={fps},format=yuv420p,"
            f"trim=duration=2,setpts=PTS-STARTPTS[card];"
            f"[body][card]xfade=transition=fade:duration={fade}:offset={offset:.3f}[v];"
            f"[0:a]afade=t=out:st={max(0, length - 0.55):.3f}:d=0.55,"
            f"apad=pad_dur=2,atrim=end={total:.3f}[a]"
        )
        inputs = ["-i", str(src), "-i", str(bottom), "-loop", "1", "-t", "2.2", "-i", str(card)]
    else:
        graph = (
            f"[0:v]fps={fps},format=yuv420p[body];"
            f"[1:v]scale=1080:1920:flags=lanczos,fps={fps},format=yuv420p,"
            f"trim=duration=2,setpts=PTS-STARTPTS[card];"
            f"[body][card]xfade=transition=fade:duration={fade}:offset={offset:.3f}[v];"
            f"[0:a]afade=t=out:st={max(0, length - 0.55):.3f}:d=0.55,"
            f"apad=pad_dur=2,atrim=end={total:.3f}[a]"
        )
        inputs = ["-i", str(src), "-loop", "1", "-t", "2.2", "-i", str(card)]
    tmp = out.with_suffix(".tmp.mp4")
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", graph,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-c:a", "aac", "-b:a", abitrate, "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(tmp),
    ]
    run(cmd)
    tmp.replace(out)
    print("OUT", out, f"{duration(out):.2f}s")


if __name__ == "__main__":
    with_card(TIDE, CARD_TIDE, TIDE, 25, None, "192k")
