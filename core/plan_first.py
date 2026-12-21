"""План всего набора ДО рендера — ровная скорость без хвостов (юзер 24.11: «придумай способ, чтобы всегда всё по одной
идеальной скорости без просадок ни в конце ни нигде»).

Почему были хвосты: ролики принимались по одному во время сборки. Первые забирали самые разные варианты, к концу каждый
новый кандидат был похож на уже принятые → 30–60 % отказов, перепланы, скорость падала в 5–10 раз; ёмкость
выяснялась только в конце. Плюс зависший ffmpeg (0 % процессора) стоял часами.

Как теперь (каждый сборщик):
  1. Кандидаты: план на КАЖДЫЙ слот × запас (обычно 1,5–3 кандидата на слот) — без рендера.
  2. Отпечатки кандидатов на видеокарте ТЕМ ЖЕ путём, что и у готового файла (кадры исходника в памяти, тот же кроп/
     масштаб/слои, тот же dHash 16×17 + зеркало, те же кадры полосы) — `select()` здесь.
  3. calibrate(): 10–20 тестовых роликов — прогноз против настоящего хеша готового файла → запас по порогу (p99 ошибки).
  4. select(): глобальный отбор набора, где ВСЕ пары ≤ pair_max общих кадров (в обе стороны, с прошлыми банками).
     Если набор меньше цели — это видно ДО запуска: добрать исходники/варианты, а не запускать впритык.
  5. Рендер только выбранного списка: без попыток и перепланов; приёмка готового файла — проверка (почти 100 % проходят).
  6. run_watch(): каждый ffmpeg под сторожем — нет роста процессорного времени 90 с или превышен лимит → убить и повторить.

Отпечатки: bool/uint8 (кадры, 272) — 16×17 dHash, или упакованные uint8 (кадры, 34).
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field

import numpy as np

try:
    import torch
except ImportError:  # ноутбук без torch — только сторож
    torch = None

BITS = 272


def _unpack(h: np.ndarray) -> np.ndarray:
    h = np.asarray(h)
    if h.dtype == np.bool_ or h.shape[-1] == BITS:
        return h.astype(np.uint8).reshape(-1, BITS)
    return np.unpackbits(h.astype(np.uint8), axis=-1)[..., :BITS].reshape(-1, BITS)


def _dev():
    return "cuda" if torch is not None and torch.cuda.is_available() else "cpu"


@dataclass
class Selection:
    chosen: list[int]                       # индексы выбранных кандидатов (по порядку отбора)
    target: int
    rejected: int
    worst: int                              # худшая пара среди выбранных (общих кадров, сумма двух сторон)
    per_group: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.chosen) >= self.target


def _pm(h: np.ndarray, dev) -> torch.Tensor:
    """(n, 272) 0/1 → ±1 half на устройстве: hamming = (272 − a·b)/2."""
    return torch.from_numpy(h.astype(np.float16) * 2 - 1).to(dev)


def select(cands: list[np.ndarray], target: int, thr: int = 40, pair_max: int = 2, margin: int = 0,
           old: list[np.ndarray] | None = None, old_max: int | None = None, group=None, per_group: int | None = None,
           mirror: list[np.ndarray] | None = None, order: list[int] | None = None, chunk: int = 4096) -> Selection:
    """Глобальный отбор: идём по кандидатам (order или как есть), берём кандидата, если с КАЖДЫМ уже выбранным общих
    кадров ≤ pair_max (прямые: кадры кандидата, у которых в выбранном ролике есть кадр ближе thr−margin, + обратные),
    и с каждым прошлым роликом ≤ old_max. group(i) → слот/группа: не больше per_group из одной (обычно 1 на слот).
    mirror: зеркальные отпечатки кандидатов (сравниваются с прямыми выбранных — как check_uniq_allframes)."""
    dev = _dev()
    t = thr - margin
    old_max = pair_max if old_max is None else old_max
    sel_h: list[torch.Tensor] = []          # кадры выбранных (±1)
    sel_o: list[torch.Tensor] = []          # владелец каждого кадра
    old_t = old_o = None
    if old:
        oh = [_unpack(x) for x in old]
        old_t = _pm(np.concatenate(oh), dev)
        old_o = torch.cat([torch.full((len(x),), i, dtype=torch.long) for i, x in enumerate(oh)]).to(dev)
    chosen, rej, worst = [], 0, 0
    used: dict = {}
    idx = order if order is not None else list(range(len(cands)))

    def counts(q: torch.Tensor, bank: torch.Tensor, own: torch.Tensor, n_own: int) -> torch.Tensor:
        """Сумма двух сторон: кадры q близкие к владельцу + кадры владельца близкие к q."""
        rev = torch.zeros(n_own, device=dev)
        hits = torch.zeros(len(q), n_own, device=dev)                  # кадр q × владелец: сколько близких кадров
        for s in range(0, len(bank), chunk):
            b = bank[s:s + chunk]
            ow = own[s:s + chunk]
            close = ((BITS - q @ b.T) / 2) <= t                        # (nq, nb) hamming ≤ t
            rev.index_add_(0, ow, close.any(0).float())                # кадры владельца, близкие к любому кадру q
            hits.index_add_(1, ow, close.float())                      # кадры q, близкие к кадрам владельца
        return (hits > 0).float().sum(0) + rev

    for i in idx:
        g = group(i) if group else None
        if per_group is not None and g is not None and used.get(g, 0) >= per_group:
            continue
        q = _pm(_unpack(cands[i]), dev)
        qs = [q] if mirror is None else [q, _pm(_unpack(mirror[i]), dev)]
        bad = False
        w = 0
        if sel_h:
            bank = torch.cat(sel_h)
            own = torch.cat(sel_o)
            for qq in qs:
                c = counts(qq, bank, own, len(chosen))
                w = max(w, int(c.max().item()))
                if c.max().item() > pair_max:
                    bad = True
                    break
        if not bad and old_t is not None:
            for qq in qs:
                c = counts(qq, old_t, old_o, int(old_o.max().item()) + 1)
                if c.max().item() > old_max:
                    bad = True
                    break
        if bad:
            rej += 1
            continue
        k = len(chosen)
        chosen.append(i)
        worst = max(worst, w)
        sel_h.append(q)
        sel_o.append(torch.full((len(q),), k, dtype=torch.long, device=dev))
        if g is not None:
            used[g] = used.get(g, 0) + 1
        if len(chosen) >= target:
            break
    if dev == "cuda":
        torch.cuda.empty_cache()
    return Selection(chosen, target, rej, worst, used)


def calibrate(pred: list[np.ndarray], real: list[np.ndarray]) -> dict:
    """Прогноз против настоящего хеша готовых файлов (кадр в кадр) → ошибка в битах; margin = p99 (округл. вверх)."""
    errs = []
    for p, r in zip(pred, real):
        p, r = _unpack(p), _unpack(r)
        n = min(len(p), len(r))
        errs.append((p[:n] != r[:n]).sum(1))
    e = np.concatenate(errs) if errs else np.zeros(1)
    out = {k: float(np.percentile(e, q)) for k, q in (("p50", 50), ("p90", 90), ("p99", 99))}
    out["max"] = float(e.max())
    out["margin"] = int(np.ceil(out["p99"]))
    return out


def run_watch(cmd: list[str], stall_s: float = 90.0, limit_s: float | None = None, poll: float = 5.0,
              **kw) -> subprocess.CompletedProcess:
    """ffmpeg (или любой процесс) под сторожем: если процессорное время не растёт stall_s секунд или прошло limit_s —
    убить и бросить RuntimeError (сборщик повторит ролик). Ночью 23→24.11 ffmpeg сверки висел на 0 % 5 часов."""
    import psutil
    p = subprocess.Popen(cmd, stdout=kw.pop("stdout", subprocess.PIPE), stderr=kw.pop("stderr", subprocess.PIPE), **kw)
    ps = psutil.Process(p.pid)
    t0 = last_t = time.time()
    last_cpu = -1.0
    out = err = b""
    while True:
        try:
            out, err = p.communicate(timeout=poll)
            break
        except subprocess.TimeoutExpired:
            pass
        try:
            ct = ps.cpu_times()
            cpu = ct.user + ct.system
        except psutil.Error:
            cpu = last_cpu
        now = time.time()
        if cpu > last_cpu + 0.05:
            last_cpu, last_t = cpu, now
        if now - last_t > stall_s or (limit_s and now - t0 > limit_s):
            p.kill()
            p.communicate()
            raise RuntimeError(f"сторож: процесс завис ({'нет работы ' + str(int(now - last_t)) + ' с' if now - last_t > stall_s else 'лимит времени'}): {' '.join(map(str, cmd))[:160]}")
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)
