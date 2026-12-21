"""#18 Нуар-детектив: чёрно-белый мир (как в «Городе грехов» живым остаётся только красный Яндекса), зерно, тени жалюзи,
титры печатной машинкой («Дело №042: пропал ужин»), ответ — улики с жёлтыми номерками и вспышкой фотокамеры,
финал — печать «ДЕЛО ЗАКРЫТО». Звук: машинка, звонок каретки, дождь, затвор, удар печати, тихая драма.
Переменные (CASE ниже): номер дела, название дела, «подозреваемые», реплики рассказчика, итог («Ужин найден.»)."""
from __future__ import annotations

import json

import numpy as np
import torch

import es_ya_core as C
from es_ya_core import BEZ, DEV, DW, FPS, H, W, SR
from es_ya_kit_17_18_45 import (Typed, bell, blend, ease_io, ease_out, font, highpass, lowpass, pan, st2, text_img,
                                to_t, type_clack, vignette)

CASE = dict(num="042", title="пропал ужин", sub="Подозреваемые: картошка и лук",
            narr=[(0.35, "Город спал. В холодильнике —\nтолько картошка и лук."),
                  (4.3, "Нужен был тот,\nкто знает, где искать."),
                  (9.3, "Он взял это дело.")],
            header=["ДЕЛО №{num} · {title}", "ДОПРОС СВИДЕТЕЛЯ", "ЗАЦЕПКА: КНОПКА «НАЙТИ»", "УЛИКИ НАЙДЕНЫ"],
            outro="Ужин найден.")
MUSIC = C.ROOT / "downloads/yt_music_fix_1119/noCID/drama_491632.mp3"
NARR_Y = 1170  # над плашкой исходника (y 1410–1590, 0–2.8 с), под лицом
_FAKE = dict(safari_load=0, safari_home=0, input=[0], plan=[0], find=0, loading=0, stream=[0], full=0)


def li_boxes(a):
    """Прямоугольники первых строк пунктов ответа на экране (тот же HTML, что у основы)."""
    import es_ya_phone as E
    ph = E.Phone()
    try:
        ph.pg.evaluate("([a]) => stAnswer(a, 99999, true)", [E.prep(a)])
        js = """() => { const an = document.querySelector('.ans').getBoundingClientRect();
          return {ans: [an.top, an.bottom], li: [...document.querySelectorAll('.ans li')].map(l => { const r = l.getClientRects()[0];
          return [r.left, r.top, r.right, r.bottom]; })}; }"""
        return ph.pg.evaluate(js)
    finally:
        ph.close()


class Hooks:
    music = MUSIC
    music_db = -27

    def __init__(self, a):
        self.a = a
        c = CASE
        self.case = c
        hdr = [h.format(**c) for h in c["header"]]
        fh = font("4_text-medium", 42)
        self.hdr = [Typed(h.upper() if i == 0 else h, fh, fill=(236, 236, 236), track=3, cps=26, seed=i) for i, h in enumerate(hdr)]
        fn = font("4_text-medium", 46)
        self.narr = [(t0, Typed(s, fn, fill=(240, 240, 240), track=1, cps=24, seed=10 + i)) for i, (t0, s) in enumerate(c["narr"])]
        self.t_num = Typed(f"ДЕЛО №{c['num']}", font("4_display-heavy", 128), fill=(235, 235, 235), track=4, cps=13, shadow=0.7, seed=3)
        self.t_title = Typed(c["title"], font("4_display-medium", 80), fill=(235, 235, 235), track=2, cps=17, shadow=0.7, seed=4)
        self.t_sub = Typed(c["sub"], font("4_text-regular", 44), fill=(200, 200, 200), track=1, cps=30, shadow=0.7, seed=5)
        self.t_outro = Typed(c["outro"], font("4_text-medium", 56), fill=(240, 240, 240), track=2, cps=16, seed=6)
        self.vig = vignette(0.55, 2.0)
        # тени жалюзи: диагональные полосы, сильнее по краям (на стене), слабее в центре (лицо)
        yy = torch.arange(H, device=DEV).float()[:, None]; xx = torch.arange(W, device=DEV).float()[None]
        s = torch.sin((yy * 0.94 + xx * 0.34) / 46.0)
        stripes = torch.clamp((s - 0.15) * 3, 0, 1)
        edge = torch.clamp((torch.abs(xx - 540) - 170) / 220, 0, 1)
        self.blinds = (1 - 0.42 * stripes * edge).half()[..., None]
        try:
            self.boxes = li_boxes(a)
        except Exception as e:  # браузер упал под нагрузкой — замер этого ответа (16.12) как запасной
            print("li_boxes fallback:", e)
            self.boxes = dict(ans=[558, 1646], li=[[37, 752, 927, 808], [37, 1050, 927, 1106], [37, 1292, 927, 1348], [37, 1478, 927, 1534]])
        self.marks = [to_t(self.marker(i + 1)) for i in range(len(self.boxes["li"]))]
        st = Image_stamp()
        self.stamp = to_t(st)
        self.rnd = torch.Generator(device=DEV); self.rnd.manual_seed(1)

    @staticmethod
    def marker(n):
        from PIL import Image, ImageDraw
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.polygon([(6, 60), (14, 6), (50, 6), (58, 60)], fill=(255, 204, 0, 255))
        d.rectangle([6, 54, 58, 60], fill=(200, 150, 0, 255))
        f = font("4_display-heavy", 40)
        d.text((32 - f.getlength(str(n)) / 2, 6), str(n), font=f, fill=(20, 20, 20, 255))
        return im

    def plan_kw(self):
        return dict(scale=0.86, top=330, hold=2.3)

    def geom(self, t, P):
        s = C.frame_spec(t, P, _FAKE)
        if s.get("phone") is None:
            return None
        sc = s.get("scale", 1.0)
        left = int(round((W - DW * sc) / 2))
        return left, s["top"], sc

    # ---------- титульная карточка дела ----------
    def pre_s(self, P):
        return 2.4

    def pre_frames(self, P):
        rd = C.Reader(0.0, 0.2)
        src = rd.at(0.0).half(); rd.close()
        g = self.bw(C.blur(src, 5)) * 0.34 * self.blinds * self.vig
        for i in range(int(round(self.pre_s(P) * FPS))):
            t = i / FPS
            fr = g.clone()
            fr = self.t_num.draw(fr, (W - self.t_num.w) // 2, 700, t, 0.12)
            fr = self.t_title.draw(fr, (W - self.t_title.w) // 2, 860, t, 0.95)
            fr = self.t_sub.draw(fr, (W - self.t_sub.w) // 2, 975, t, 1.6, cursor=False)
            fr = self.grain(fr, 9)
            yield fr.clamp(0, 255).byte().cpu().numpy()

    def pre_type_times(self):
        return self.t_num.char_times(0.12) + self.t_title.char_times(0.95) + self.t_sub.char_times(1.6)

    # ---------- кадр ----------
    @staticmethod
    def bw(fr):
        y = fr[..., 0:1] * 0.3 + fr[..., 1:2] * 0.59 + fr[..., 2:3] * 0.11
        y = y / 255
        y = torch.clamp((y - 0.5) * 1.35 + 0.47, 0, 1)
        y = y * y * (3 - 2 * y) * 0.6 + y * 0.4  # S-кривая
        return (y * 255).expand(-1, -1, 3) * torch.tensor([0.98, 1.0, 1.03], device=fr.device, dtype=fr.dtype)

    def grain(self, fr, amp):
        n = torch.randn(H // 2, W // 2, 1, device=DEV, generator=self.rnd).half() * amp
        return fr + n.repeat_interleave(2, 0).repeat_interleave(2, 1)

    def headers(self, P):
        return [(11.85, 14.85, 0), (P.t_type, P.t_find - 0.05, 1), (P.t_find, P.t_ans - 0.05, 2), (P.t_ans + 0.1, P.t_out, 3)]

    def mark_times(self, P):
        g = None
        out = []
        for i, (x0, y0, x1, y1) in enumerate(self.boxes["li"]):
            if y0 > self.boxes["ans"][1] - 30:
                continue
            out.append((P.t_full + 0.15 + 0.42 * len(out), i))
        return out

    def overlay(self, t, fr, P):
        geo = self.geom(t, P)
        col = fr
        fr = self.bw(fr)
        ph = None
        if geo:
            left, top, sc = geo
            x0, y0 = max(0, left), max(0, int(top))
            x1, y1 = min(W, left + int(DW * sc)), min(H, int(top + C.DH * sc))
            if x1 > x0 and y1 > y0:
                ph = (x0, y0, x1, y1)
        # тени жалюзи — только вне телефона
        bl = self.blinds
        if ph:
            bl = bl.clone(); bl[ph[1]:ph[3], ph[0]:ph[2]] = 1
        fr = fr * bl * self.vig
        if ph:  # «Город грехов»: красный Яндекса остаётся цветным
            x0, y0, x1, y1 = ph
            c = col[y0:y1, x0:x1]
            red = torch.clamp((c[..., 0:1] - torch.maximum(c[..., 1:2], c[..., 2:3]) - 70) / 70, 0, 1)
            fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - red) + c * red
        fr = self.grain(fr, 7 if not ph else 4)
        # вспышки фотокамеры на уликах
        for tm, i in self.mark_times(P):
            if tm <= t < tm + 0.15:
                fr = fr + 90 * (1 - (t - tm) / 0.15)
        # шапка дела над телефоном
        for t0, t1, k in self.headers(P):
            if t0 <= t < t1 + 0.25:
                op = 1 - ease_io((t - t1) / 0.25)
                h = self.hdr[k]
                fr = h.draw(fr, (W - h.w) // 2, 222 - h.pad, t, t0, op)
        # реплики рассказчика (низ кадра, под плашкой исходника, мимо лица)
        for i, (t0, tp) in enumerate(self.narr):
            t1 = self.narr[i + 1][0] - 0.3 if i + 1 < len(self.narr) else 11.6
            if t0 <= t < t1 + 0.3:
                op = 1 - ease_io((t - t1) / 0.3)
                fr = tp.draw(fr, (W - tp.w) // 2, NARR_Y, t, t0, op)
        # номерки улик на телефоне
        if geo and P.t_full <= t < P.t_out + 0.05:
            left, top, sc = geo
            for tm, i in self.mark_times(P):
                if t >= tm:
                    x0, y0, x1, y1 = self.boxes["li"][i]
                    k = ease_out((t - tm) / 0.18)
                    mx = left + (BEZ + 54) * sc - 32
                    my = top + (BEZ + y0 + 26) * sc - 32 - 30 * (1 - k)
                    if my + 64 <= 1540:
                        fr = blend(fr, self.marks[i], mx, my, k)
        # печать «ДЕЛО ЗАКРЫТО» + итог
        ts = P.t_out + 0.35
        if t >= ts:
            k = ease_out((t - ts) / 0.16)
            sc = 1.7 - 0.7 * k
            st = self.stamp
            if abs(sc - 1) > 0.01:
                st = torch.nn.functional.interpolate(st.permute(2, 0, 1)[None].float(), scale_factor=sc, mode="bilinear")[0].permute(1, 2, 0).half()
            fr = blend(fr, st, (W - st.shape[1]) // 2, 1080 + (self.stamp.shape[0] - st.shape[0]) // 2, min(1.0, k * 1.3))
            fr = self.t_outro.draw(fr, (W - self.t_outro.w) // 2, 1420, t, ts + 0.55)
        return fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        rnd = np.random.default_rng(42)
        off = P.off
        out = []
        for tt in self.pre_type_times():
            out.append((tt, type_clack(rnd, 0.9)))
        for tt in (self.t_num.char_times(0.12)[-1], self.t_title.char_times(0.95)[-1]):
            out.append((tt + 0.12, bell(rnd, 0.16)))
        for t0, t1, k in self.headers(P):
            for tt in self.hdr[k].char_times(t0):
                out.append((off + tt, type_clack(rnd, 0.55)))
        for t0, tp in self.narr:
            for tt in tp.char_times(t0):
                out.append((off + tt, type_clack(rnd, 0.5)))
            out.append((off + tp.char_times(t0)[-1] + 0.1, bell(rnd, 0.1)))
        for tm, i in self.mark_times(P):
            out.append((off + tm, self.shutter(rnd)))
        ts = P.t_out + 0.35
        out.append((off + ts + 0.1, self.thump(rnd)))
        for tt in self.t_outro.char_times(ts + 0.55):
            out.append((off + tt, type_clack(rnd, 0.6)))
        # дождь за окном на всю длину
        total = off + P.t_end + 0.5
        n = int(total * SR)
        r = lowpass(rnd.standard_normal(n), 3500) * 0.03
        drops = np.zeros(n); idx = rnd.integers(0, n, int(total * 70)); drops[idx] = rnd.uniform(0.05, 0.25, len(idx))
        r = r + highpass(lowpass(drops, 6000), 1500) * 0.5
        tt = np.arange(n) / SR
        r *= np.minimum(1, np.minimum(tt / 0.5, (total - tt) / 1.0))
        out.append((0.0, pan(r, 0.0)))
        return out

    @staticmethod
    def shutter(rnd):
        n = int(0.25 * SR); t = np.arange(n) / SR
        c1 = highpass(rnd.standard_normal(n), 1800) * np.exp(-t * 260) * 0.5
        c2 = np.roll(c1, int(0.07 * SR)) * 0.6
        whine = np.sin(2 * np.pi * np.cumsum(3000 + 5000 * t / t[-1]) / SR) * np.exp(-t * 8) * 0.03
        return st2(c1 + c2 + whine)

    @staticmethod
    def thump(rnd):
        n = int(0.6 * SR); t = np.arange(n) / SR
        body = np.sin(2 * np.pi * (55 + 60 * np.exp(-t * 30)) * t) * np.exp(-t * 9) * 0.9
        slap = lowpass(rnd.standard_normal(n), 2500) * np.exp(-t * 60) * 0.5
        return st2(body + slap)


def Image_stamp():
    """Печать «ДЕЛО ЗАКРЫТО»: красная рамка, буквы, потёртость, наклон."""
    from PIL import Image, ImageDraw, ImageFilter
    f = font("4_display-heavy", 80)
    txt = "ДЕЛО ЗАКРЫТО"
    tw = int(sum(f.getlength(c) for c in txt) + 6 * (len(txt) - 1))
    w, h = tw + 90, 165
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    red = (252, 63, 29, 255)
    d.rounded_rectangle([6, 6, w - 6, h - 6], 18, outline=red, width=10)
    x = 45
    for c in txt:
        d.text((x, 30), c, font=f, fill=red); x += f.getlength(c) + 6
    rnd = np.random.default_rng(5)
    a = np.asarray(im.getchannel("A")).astype(np.float32)
    holes = (rnd.random(a.shape) < 0.06)
    a[holes] *= 0.15
    im.putalpha(Image.fromarray(np.clip(a * 0.92, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)))
    return im.rotate(8, resample=Image.BICUBIC, expand=True)
