"""Проверка API концепций: 1 с вставка до, плашка поверх, 1 с после."""
import numpy as np, torch
class Hooks:
    def __init__(self, a): self.a = a
    def plan_kw(self): return dict(scale=0.86, top=330)
    def pre_s(self, P): return 1.0
    def post_s(self, P): return 1.0
    def pre_frames(self, P):
        for i in range(30): yield np.full((1920, 1080, 3), (252, 63, 29), np.uint8)
    def post_frames(self, P):
        for i in range(30): yield np.full((1920, 1080, 3), (255, 204, 0), np.uint8)
    def overlay(self, t, fr, P):
        fr[200:300, 140:940] = fr[200:300, 140:940] * 0.3 + torch.tensor([252., 63., 29.], device=fr.device, dtype=fr.dtype) * 0.7
        return fr
    def extra_sfx(self, P): return [(0.1, "boom"), (P.off + P.t_end + 0.2, "pop")]
