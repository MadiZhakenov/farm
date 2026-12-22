"""Real-ESRGAN (realesr-general-x4v3, SRVGGNetCompact) на видеокарте: 720p → ×4 → площадью в нужный размер.

Веса — downloads/models/realesrgan/realesr-general-x4v3.pth (официальный релиз xinntao/Real-ESRGAN v0.2.5.0),
грузятся torch.load(weights_only=True) — только тензоры, без кода.

    from core.sr_esrgan import SR
    sr = SR()                                    # half, cuda
    out = sr.up(frames_uint8_nhwc, (1080, 1920)) # torch uint8 (N, 1920, 1080, 3) на видеокарте
"""
from __future__ import annotations

from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / "downloads" / "models" / "realesrgan" / "realesr-general-x4v3.pth"


class SRVGGNetCompact(nn.Module):
    def __init__(self, num_feat: int = 64, num_conv: int = 32, upscale: int = 4) -> None:
        super().__init__()
        self.upscale = upscale
        body: list[nn.Module] = [nn.Conv2d(3, num_feat, 3, 1, 1), nn.PReLU(num_parameters=num_feat)]
        for _ in range(num_conv):
            body += [nn.Conv2d(num_feat, num_feat, 3, 1, 1), nn.PReLU(num_parameters=num_feat)]
        body.append(nn.Conv2d(num_feat, 3 * upscale * upscale, 3, 1, 1))
        self.body = nn.ModuleList(body)
        self.upsampler = nn.PixelShuffle(upscale)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = x
        for m in self.body:
            out = m(out)
        return self.upsampler(out) + F.interpolate(x, scale_factor=self.upscale, mode="nearest")


class SR:
    def __init__(self, device: str = "cuda", half: bool = True) -> None:
        sd = torch.load(WEIGHTS, map_location="cpu", weights_only=True)
        sd = sd.get("params_ema") or sd.get("params") or sd
        self.net = SRVGGNetCompact()
        self.net.load_state_dict(sd, strict=True)
        self.net.eval().to(device)
        self.half = half and device == "cuda"
        if self.half:
            self.net.half()
        self.dev = device

    @torch.no_grad()
    def up(self, fr: torch.Tensor, size: tuple[int, int], chunk: int = 2) -> torch.Tensor:
        """fr: uint8 (N, H, W, 3) (CPU или GPU) → uint8 (N, size[1], size[0], 3) на видеокарте."""
        outs = []
        for i in range(0, fr.shape[0], chunk):
            x = fr[i:i + chunk].to(self.dev, non_blocking=True).permute(0, 3, 1, 2)
            x = (x.half() if self.half else x.float()) / 255
            y = self.net(x).clamp_(0, 1)
            y = F.interpolate(y.float(), size=(size[1], size[0]), mode="area")
            outs.append((y * 255).round_().to(torch.uint8).permute(0, 2, 3, 1))
            del x, y
        return torch.cat(outs)
