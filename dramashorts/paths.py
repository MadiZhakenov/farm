"""Пути проекта Drama Shorts внутри farm (перенесён 26.11 из Telegram «dramashorts_3series»).

Код и тексты — в репозитории (dramashorts/), видео — в downloads/dramashorts (git не отслеживает):
  downloads/dramashorts/series/<NN_Название>/ep_NN.mp4 (+ .en.srt, subs/, meta.json, cover.jpg)
  downloads/dramashorts/ads/  — готовые ролики концепций + карточки card_*.jpg
  downloads/dramashorts/assets/ — карточки, обложка, субтитры .ass
"""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MEDIA = REPO / "downloads" / "dramashorts"
SERIES = MEDIA / "series"
ADS = MEDIA / "ads"
ASSETS = MEDIA / "assets"
FONTS = Path(r"C:\Windows\Fonts")
TIDE = SERIES / "01_Tide_of_Forbidden_Touch"        # VnsbccP7AO
SLAM = SERIES / "02_Slam_Dunked_by_My_Rival_Stepbrother"   # laj8Bimr26
DRIVE = SERIES / "03_Drive_Him_Wild"                # QIghpN6A7Q
