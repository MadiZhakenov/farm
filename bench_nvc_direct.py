#!/usr/bin/env python3
"""Замер ПРЯМОГО пути на RTX (17.12, 2417): NVDEC → кадр сразу тензором в видеопамяти → раскладка в YUV uint8 (без RGB и
без fp16 на весь кадр) → NVENC берёт тензор из видеопамяти. Ни pipe, ни ffmpeg на видео, ни копий через процессор.
Библиотека NVIDIA PyNvVideoCodec уже стоит в .venv (2.2.4). bench_direct_nvenc.py (25.11) мерил кодирование через
обычную память (.cpu().numpy()) — тут режим usecpuinputbuffer=False.

  python bench_nvc_direct.py            → этапы по отдельности (распаковка / +раскладка / +кодирование / только NVENC),
                                          потом 1, 2, 3, 4 потока; файлы и покадровая сверка в output/_work/2417/nvc_bench
Запускать ТОЛЬКО на свободной видеокарте (не рядом с партией)."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
import PyNvVideoCodec as nvc

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/2417/nvc_bench"
W, H, FPS = 1080, 1920, 30
import os
DEV = os.environ.get("BENCH_DEV", "cuda")
RED = (252, 63, 29)
B = 8                                             # кадров в пачке раскладки


def log(*a):
    print(*a, flush=True)
    with (OUT / "bench.log").open("a", encoding="utf-8") as f:
        f.write(" ".join(str(x) for x in a) + "\n")


# ---------------- кадр NV12 в видеопамяти для кодировщика ----------------
class _CAI:
    def __init__(self, shape, strides, ptr):
        self.__cuda_array_interface__ = {"shape": shape, "strides": strides, "data": (int(ptr), False), "typestr": "|u1",
                                         "version": 3}


class NV12:
    """Обёртка над тензором uint8 (H*3/2, W) в видеопамяти: кодировщик читает его плоскости по адресу, без копии в ОЗУ."""

    def __init__(self, t: torch.Tensor):
        assert t.dtype == torch.uint8 and t.is_contiguous() and tuple(t.shape) == (H * 3 // 2, W), (t.dtype, t.shape)
        p = t.data_ptr()
        self.t = t
        self.pl = [_CAI((H, W, 1), (W, 1, 1), p), _CAI((H // 2, W // 2, 2), (W, 2, 1), p + W * H)]

    def cuda(self):
        return self.pl


def encoder():
    kw = dict(codec="h264", preset="P1", tuning_info="high_quality", rc="vbr", maxbitrate=9_000_000,
              fps=FPS, gop=250, bf=0, lookahead=0, aq=0, temporalaq=0)
    try:
        return nvc.CreateEncoder(W, H, "NV12", False, cq=21, **kw)
    except Exception as e:  # noqa: BLE001
        log("  (cq не принят:", str(e)[:120], ")")
        return nvc.CreateEncoder(W, H, "NV12", False, **kw)


def frames(path: Path):
    """Кадры по порядку: тензор uint8 (h*3/2, w) в видеопамяти. Действителен до следующего шага — сразу копировать."""
    dm = nvc.CreateDemuxer(filename=str(path))
    dec = nvc.CreateDecoder(gpuid=0, codec=dm.GetNvCodecId(), cudacontext=0, cudastream=0, usedevicememory=True)
    for pkt in dm:
        for fr in dec.Decode(pkt):
            t = torch.from_dlpack(fr)
            if t.dim() == 3:                               # (h*3/2, w, 1) → (h*3/2, w)
                t = t.squeeze(-1) if t.shape[-1] == 1 else t.squeeze(0)
            yield t


def batches(path: Path, k: int = B):
    buf, i = None, 0
    for t in frames(path):
        if buf is None:
            buf = torch.empty((k, *t.shape), dtype=torch.uint8, device=DEV)
        buf[i].copy_(t)
        torch.cuda.current_stream().synchronize()          # документация: дочитать кадр ДО следующего шага распаковщика
        i += 1
        if i == k:
            yield buf
            i = 0
    if i:
        yield buf[:i]


def loop_batches(path: Path, k: int = B):
    """Слайм: по кругу, только полные пачки (ролик длиннее слайма — начинаем сначала)."""
    while True:
        for b in batches(path, k):
            if b.shape[0] == k:
                yield b


# ---------------- боковые замеры без RTX: куда увести вторую распаковку (слайм) и проверку готового ----------------
def pipe_fps(name: str, cmd: list, frame_bytes: int) -> float:
    t = time.time()
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    n = 0
    while True:
        b = pr.stdout.read(frame_bytes * 16)
        if not b:
            break
        n += len(b)
    err = pr.stderr.read().decode("utf-8", "replace")[-200:]
    pr.wait()
    dt = time.time() - t
    fr = n // frame_bytes
    log(f"  {name}: {fr} кадров за {dt:.1f} с → {fr / dt:.0f} к/с" + (f"  [{err.strip()}]" if fr == 0 else ""))
    return fr / dt if dt else 0.0


def side(ad: Path, slime: Path, ready: Path | None) -> None:
    """Распаковщик RTX по паспорту 748 к/с на всё. Слайм и проверку готового надо увести с него — меряем куда."""
    ff = ["ffmpeg", "-v", "error", "-nostdin"]
    qsv = ["-init_hw_device", "qsv=qs", "-filter_hw_device", "qs", "-hwaccel", "qsv", "-hwaccel_device", "qs"]
    raw = ["-f", "rawvideo", "-pix_fmt", "nv12", "-"]
    sb = 1080 * 760 * 3 // 2
    log("--- слайм 1080×760 (вторая распаковка в раскладках C/I/BC/D): где её делать")
    pipe_fps("RTX cuvid crop (как сейчас)", [*ff, "-c:v", "h264_cuvid", "-crop", "620x540x0x0", "-i", str(slime), *raw], sb)
    pipe_fps("Intel Quick Sync + crop на процессоре", [*ff, *qsv, "-c:v", "h264_qsv", "-i", str(slime), "-vf",
                                                        "crop=1080:760:0:620", *raw], sb)
    pipe_fps("Intel Quick Sync + crop в Intel (vpp)", [*ff, *qsv, "-hwaccel_output_format", "qsv", "-c:v", "h264_qsv", "-i",
                                                       str(slime), "-vf", "vpp_qsv=cw=1080:ch=760:cx=0:cy=620:w=1080:h=760,"
                                                       "hwdownload,format=nv12", *raw], sb)
    pipe_fps("процессор, 4 потока", [*ff, "-threads", "4", "-i", str(slime), "-vf", "crop=1080:760:0:620", *raw], sb)
    small = OUT / "slime_760.mp4"                       # заготовка: полоса слайма, вырезанная один раз на все ролики
    if not small.exists():
        subprocess.run([*ff, "-y", "-i", str(slime), "-vf", "crop=1080:760:0:620", "-an", "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "16", "-g", "60", str(small)], check=False)
    pipe_fps("процессор, заготовка-полоса 1080×760, 4 потока", [*ff, "-threads", "4", "-i", str(small), *raw], sb)
    pipe_fps("Intel Quick Sync, заготовка-полоса", [*ff, *qsv, "-c:v", "h264_qsv", "-i", str(small), *raw], sb)
    src = ready if ready and ready.exists() else ad
    log("--- проверка готового ролика (кадры 54×96): где её делать")
    tb = 54 * 96 * 3
    th = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    pipe_fps("RTX cuvid -resize (как сейчас)", [*ff, "-c:v", "h264_cuvid", "-resize", "54x96", "-i", str(src), *th], tb)
    pipe_fps("Intel Quick Sync + vpp 54×96", [*ff, *qsv, "-hwaccel_output_format", "qsv", "-c:v", "h264_qsv", "-i", str(src),
                                             "-vf", "vpp_qsv=w=54:h=96,hwdownload,format=nv12", *th], tb)
    pipe_fps("процессор, 6 потоков", [*ff, "-threads", "6", "-i", str(src), "-vf", "scale=54:96:flags=fast_bilinear", *th], tb)


def dry() -> int:
    """Проверка раскладок без видеокарты (BENCH_DEV=cpu): только формы и арифметика."""
    lf, lc = LayF(), LayC()
    src = torch.randint(0, 255, (3, H * 3 // 2, W), dtype=torch.uint8, device=DEV)
    sl = torch.randint(0, 255, (B, H * 3 // 2, W), dtype=torch.uint8, device=DEV)
    for nm, o in (("F", lf(src)), ("C", lc(src, sl))):
        assert o.shape == (3, H * 3 // 2, W) and o.dtype == torch.uint8 and o.is_contiguous(), (nm, o.shape, o.dtype)
        n = NV12(o[0])
        print(nm, "ok", tuple(o.shape), "плоскости", [c.__cuda_array_interface__["shape"] for c in n.cuda()])
    assert torch.equal(lc(src, sl)[:, :760], sl[:3, 620:1380].flip(2)), "слайм не байт в байт"
    print("слайм байт в байт: да")
    return 0


# ---------------- неподвижное: RGB → NV12 (BT.601, как wrap_2417.to_yuv) ----------------
def rgb_nv12(rgb: np.ndarray) -> torch.Tensor:
    r, g, b = [rgb[..., i].astype(np.float32) for i in range(3)]
    y = 16 + 0.257 * r + 0.504 * g + 0.098 * b
    u = 128 - 0.148 * r - 0.291 * g + 0.439 * b
    v = 128 + 0.439 * r - 0.368 * g - 0.071 * b
    h, w = y.shape
    u2 = u.reshape(h // 2, 2, w // 2, 2).mean((1, 3))
    v2 = v.reshape(h // 2, 2, w // 2, 2).mean((1, 3))
    uv = np.stack([u2, v2], -1).reshape(h // 2, w)
    return torch.from_numpy(np.clip(np.concatenate([y, uv]) + 0.5, 0, 255).astype(np.uint8)).to(DEV)


def rrect(h, w, r, soft=1.5):
    y = np.arange(h, dtype=np.float32)[:, None] + 0.5
    x = np.arange(w, dtype=np.float32)[None] + 0.5
    dx = np.clip(np.maximum(r - x, x - (w - r)), 0, None)
    dy = np.clip(np.maximum(r - y, y - (h - r)), 0, None)
    return np.clip(0.5 - (np.sqrt(dx * dx + dy * dy) - r) / soft, 0, 1)


def split(src: torch.Tensor):
    """(k, h*3/2, w) uint8 → Y (k,1,h,w), UV (k,2,h/2,w/2), float32."""
    k, hh, w = src.shape
    h = hh * 2 // 3
    return src[:, :h].unsqueeze(1).float(), src[:, h:].view(k, h // 2, w // 2, 2).permute(0, 3, 1, 2).float()


def put(out: torch.Tensor, y: torch.Tensor, uv: torch.Tensor, my, muv, y0: int, x0: int) -> None:
    """Вклеить картинку (Y k,1,h,w + UV k,2,h/2,w/2) в кадры NV12 out (k, H*3/2, W) по маске (или целиком, my=None)."""
    k, h, w = y.shape[0], y.shape[2], y.shape[3]
    oy = out[:, y0:y0 + h, x0:x0 + w]
    ouv = out[:, H:].view(k, H // 2, W // 2, 2)[:, y0 // 2:(y0 + h) // 2, x0 // 2:(x0 + w) // 2]
    if my is None:
        oy.copy_(y[:, 0].round_().clamp_(0, 255))
        ouv.copy_(uv.permute(0, 2, 3, 1).round_().clamp_(0, 255))
    else:
        oy.copy_((oy.float() * (1 - my) + y[:, 0] * my).round_().clamp_(0, 255))
        ouv.copy_((ouv.float() * (1 - muv) + uv.permute(0, 2, 3, 1) * muv).round_().clamp_(0, 255))


class LayF:
    """F: тёмный фон, заголовок, реклама 0,8 в скруглённой карточке с красной рамкой (как wrap_2417b)."""

    def __init__(self, title=("Курс по работе с ИИ", "от Яндекс Поиска"), bg=(14, 14, 14)):
        from PIL import Image, ImageDraw, ImageFont
        self.fw, self.fh, self.fx, self.fy, r = 864, 1536, 108, 352, 36
        im = Image.new("RGB", (W, H), bg)
        try:
            fnt = ImageFont.truetype(str(ROOT / "fonts/ys_yandex/4_display-bold.woff2"), 54)
        except OSError:
            fnt = ImageFont.load_default()
        dr = ImageDraw.Draw(im)
        for i, s in enumerate(title):
            dr.text(((W - dr.textlength(s, font=fnt)) / 2, 262 - 60 + i * 60), s, font=fnt, fill=RED if i else (255, 255, 255))
        base = np.asarray(im).astype(np.float32)
        ring = np.clip(rrect(self.fh + 8, self.fw + 8, r + 4) - np.pad(rrect(self.fh, self.fw, r), 4), 0, 1)[..., None]
        reg = base[self.fy - 4:self.fy + self.fh + 4, self.fx - 4:self.fx + self.fw + 4]
        reg[:] = reg * (1 - ring) + np.array(RED, np.float32) * ring
        self.base = rgb_nv12(base)
        m = rrect(self.fh, self.fw, r)
        self.my = torch.from_numpy(m).to(DEV)
        self.muv = torch.from_numpy(m.reshape(self.fh // 2, 2, self.fw // 2, 2).mean((1, 3))).to(DEV)[..., None]

    def __call__(self, src: torch.Tensor, _other=None) -> torch.Tensor:
        k = src.shape[0]
        y, uv = split(src)
        y = F.interpolate(y, size=(self.fh, self.fw), mode="bilinear", align_corners=False, antialias=True)
        uv = F.interpolate(uv, size=(self.fh // 2, self.fw // 2), mode="bilinear", align_corners=False, antialias=True)
        out = self.base.expand(k, -1, -1).clone()
        put(out, y, uv, self.my, self.muv, self.fy, self.fx)
        return out


class LayC:
    """C: сверху слайм 1080×760 (байты как есть), снизу реклама 652×1160 на своём же размытом затемнённом фоне."""

    def __init__(self, y0=620, mirror=True):
        self.OH, self.AH, self.aw, self.y0, self.mirror = 760, 1160, 652, y0, mirror
        m = rrect(self.AH, self.aw, 28)
        self.my = torch.from_numpy(m).to(DEV)
        self.muv = torch.from_numpy(m.reshape(self.AH // 2, 2, self.aw // 2, 2).mean((1, 3))).to(DEV)[..., None]

    @staticmethod
    def _blur(x, size, off):
        s = F.interpolate(x, size=(x.shape[2] // 12, x.shape[3] // 12), mode="area")
        for _ in range(3):
            s = F.avg_pool2d(F.pad(s, (3, 3, 3, 3), mode="replicate"), 7, stride=1)
        return (F.interpolate(s, size=size, mode="bilinear", align_corners=False) - off) * 0.6 + off

    def __call__(self, src: torch.Tensor, sl: torch.Tensor) -> torch.Tensor:
        k = src.shape[0]
        OH, AH, aw = self.OH, self.AH, self.aw
        y, uv = split(src)
        y = F.interpolate(y, size=(AH, aw), mode="bilinear", align_corners=False, antialias=True)
        uv = F.interpolate(uv, size=(AH // 2, aw // 2), mode="bilinear", align_corners=False, antialias=True)
        out = torch.empty((k, H * 3 // 2, W), dtype=torch.uint8, device=DEV)
        sy = sl[:k, self.y0:self.y0 + OH]                                    # слайм: строки Y и UV копируются байтами
        suv = sl[:k, H + self.y0 // 2:H + (self.y0 + OH) // 2].view(k, OH // 2, W // 2, 2)
        if self.mirror:
            sy, suv = sy.flip(2), suv.flip(2)
        out[:, :OH].copy_(sy)
        out[:, H:H + OH // 2].view(k, OH // 2, W // 2, 2).copy_(suv)
        put(out, self._blur(y, (AH, W), 16.0), self._blur(uv, (AH // 2, W // 2), 128.0), None, None, OH, 0)
        put(out, y, uv, self.my, self.muv, OH, (W - aw) // 2)
        return out


# ---------------- один ролик ----------------
def render(ad: Path, lay, dest: Path | None, slime: Path | None = None, enc=None, do_enc=True, do_lay=True) -> int:
    enc = enc or (encoder() if do_enc else None)
    sl_it = loop_batches(slime) if slime else None
    n = 0
    f = open(dest, "wb") if dest and do_enc else None
    for src in batches(ad):
        if do_lay:
            sl = next(sl_it) if sl_it else None
            out = lay(src, sl)
        else:
            out = src if src.shape[1:] == (H * 3 // 2, W) else None
        if do_enc and out is not None:
            torch.cuda.current_stream().synchronize()
            for i in range(out.shape[0]):
                for p in enc.Encode(NV12(out[i])):
                    if f:
                        f.write(p["data"])
        n += src.shape[0]
    if do_enc:
        for p in enc.EndEncode():
            if f:
                f.write(p["data"])
    torch.cuda.synchronize()
    if f:
        f.close()
    return n


def timed(name: str, fn) -> float:
    torch.cuda.synchronize()
    t = time.time()
    n = fn()
    torch.cuda.synchronize()
    dt = time.time() - t
    log(f"{name}: {n} кадров за {dt:.1f} с → {n / dt:.0f} к/с ({n / dt / 1119 * 60:.1f} роликов по 37 с в минуту)")
    return n / dt


def many(nth: int, jobs: list) -> float:
    """nth потоков в одном процессе, у каждого свой распаковщик и кодировщик."""
    it = iter(jobs)
    lk = threading.Lock()
    tot = [0]

    def loop():
        torch.zeros(1, device=DEV)                          # контекст torch — текущий в этом потоке (для распаковщика)
        while True:
            with lk:
                j = next(it, None)
            if j is None:
                return
            n = render(j["ad"], j["lay"], j["dest"], j.get("slime"))
            with lk:
                tot[0] += n
    torch.cuda.synchronize()
    t = time.time()
    ths = [threading.Thread(target=loop) for _ in range(nth)]
    [x.start() for x in ths]
    [x.join() for x in ths]
    torch.cuda.synchronize()
    dt = time.time() - t
    v = len(jobs) / dt * 60
    log(f"ПОТОКОВ {nth}: {len(jobs)} роликов ({tot[0]} кадров) за {dt:.1f} с → {tot[0] / dt:.0f} к/с, {v:.1f} роликов/мин; "
        f"память видеокарты занято всего " + subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip())
    if v and int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True).stdout.strip() or 0) > 6800:
        raise RuntimeError("память видеокарты > 6,8 ГБ — больше потоков не пробую")
    return v


def verify(mp4: Path, ad: Path, crop_out: str, crop_ad: str) -> None:
    sys.path.insert(0, str(ROOT / "output/_work/2417"))
    import igpu_verify as V
    V.align(V.grab(["-i", str(mp4)], crop_out), V.grab(["-i", str(ad)], crop_ad), mp4.name)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if "--dry" in sys.argv:
        return dry()
    ads = sorted((ROOT / "output/es_ya_yandex_500").glob("es_ya_*.mp4"))[:12]
    slime = ROOT / "downloads/2417/slime_px/gq1dACGWzV8.mp4"
    log(f"=== {time.strftime('%H:%M:%S')} прямой путь NVDEC → тензор → NVENC; torch {torch.__version__}, "
        f"{torch.cuda.get_device_name(0)}")
    torch.zeros(1, device=DEV)
    t0 = next(frames(ads[0]))
    log("кадр распаковщика:", tuple(t0.shape), t0.dtype, t0.device)
    lf, lc = LayF(), LayC()
    timed("1. только распаковка", lambda: render(ads[0], None, None, do_enc=False, do_lay=False))
    timed("2. распаковка + раскладка F", lambda: render(ads[0], lf, None, do_enc=False))
    timed("3. распаковка + раскладка C (два распаковщика)", lambda: render(ads[0], lc, None, slime, do_enc=False))
    timed("4. F целиком (распаковка + раскладка + NVENC из видеопамяти)", lambda: render(ads[0], lf, OUT / "F.h264"))
    timed("5. C целиком", lambda: render(ads[1], lc, OUT / "C.h264", slime))

    def only_enc():
        enc = encoder()
        fr = lf(next(batches(ads[2])))
        torch.cuda.synchronize()
        n = 0
        for _ in range(100):
            for i in range(fr.shape[0]):
                enc.Encode(NV12(fr[i]))
                n += 1
        enc.EndEncode()
        return n
    timed("6. только NVENC (одни и те же 8 кадров, потолок кодировщика на 1 сессию)", only_enc)
    for name in ("F", "C"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS), "-i", str(OUT / f"{name}.h264"), "-c", "copy",
                        str(OUT / f"{name}.mp4")], check=False)
    try:
        verify(OUT / "F.mp4", ads[0], "crop=800:1400:140:420", "scale=864:1536,crop=800:1400:32:68")
        verify(OUT / "C.mp4", ads[1], "crop=600:1100:240:790", "scale=652:1160,crop=600:1100:26:30")
    except Exception as e:  # noqa: BLE001
        log("сверка не выполнена:", str(e)[:300])
    try:
        side(ads[3], slime, OUT / "C.mp4")
    except Exception as e:  # noqa: BLE001
        log("боковые замеры:", str(e)[:300])
    res = {}
    for nth in (1, 2, 3, 4):
        jobs = [dict(ad=ads[i % len(ads)], lay=(lf if i % 2 == 0 else lc), dest=None, slime=(None if i % 2 == 0 else slime))
                for i in range(2 * nth + 2)]
        try:
            res[nth] = many(nth, jobs)
        except Exception as e:  # noqa: BLE001
            log(f"ПОТОКОВ {nth}: ошибка {str(e)[:300]}")
            break
    (OUT / "result.json").write_text(json.dumps(res), encoding="utf-8")
    log("=== готово", time.strftime("%H:%M:%S"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
