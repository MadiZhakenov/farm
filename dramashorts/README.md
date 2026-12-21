# Drama Shorts (3 сериала) — перенесено в farm 26.11

Источник: Telegram «dramashorts_3series» (проект с другого ПК). Сериалы — topapp.xyz web-drama-shorts (`dramashorts_fetch.py`).

- **Код** — здесь, `dramashorts/*.py`; пути — `dramashorts/paths.py`.
- **Видео** (1,1 ГБ, git не отслеживает) — `downloads/dramashorts/`:
  - `series/01_Tide_of_Forbidden_Touch` (VnsbccP7AO), `02_Slam_Dunked_by_My_Rival_Stepbrother` (laj8Bimr26),
    `03_Drive_Him_Wild` (QIghpN6A7Q) — `ep_NN.mp4`, `.en.srt`, `subs/`, `meta.json`;
  - `ads/` — готовые ролики трёх концепций + `card_*.jpg`, `*.ass`;
  - `assets/` — карточки, обложка, субтитры.
- `series_meta/` — копия meta.json/episodes.json (текст, для истории).

| Скрипт | Что делает |
|---|---|
| `build_concept1.py` | концепция 1 (Tide): нарезка из шотов CapCut — папки `dramawave/capcut/shots` в архиве НЕТ |
| `ads_build_02.py` | концепция 2 (Slam Dunked): шоу сверху, низ пустой под клип |
| `ads_finish.py` | клип-«слайм» под Slam Dunked + карточки 2 с — клипа `gq1dACGWzV8.mp4` в архиве НЕТ (путь SLIME) |
| `ads_drive.py` | концепция 3 (Drive Him Wild): весь кадр, обратный отсчёт |
| `ads_endcard.py` | финальные карточки (обложка + 3 строки) в безопасной зоне |
| `_burn_subs.py` | вжигает подпись + диалог в нижнюю безопасную полосу |
| `dramashorts_fetch.py` | скачивает первые 7 серий каждого сериала |
