"""Яндекс «ES YA»: рецепты концепций для конструктора es_ya_kit.py (одна концепция = один словарь).
Лицо Егора в кадре: y ≈ 150–640 (глаза ~350); грудь (тёмный пиджак) y ≈ 700–1150 — место для текста в частях с Егором.
Телефон в полноэкранных частях: scale 0.86, top 336 → полоса под плашку y 200–330."""

PH = {"scale": 0.86, "top": 336}

R = {
    # 15. Экзамен
    "exam": {
        "vars": {"pass": ["СДАНО", "ЗАЧЁТ", "СДАЛ"], "mus": ["lofi_568164", "lofi_573883", "piano_508963"], "bg": ["paper", "cream"],
                 "ticket": ["Билет №{n}", "Экзамен по ИИ · билет №{n}", "Билет №{n} · устная часть"]},
        "music": "{mus}", "music_db": -24,
        "phone": dict(PH, hold=1.5),
        "pre": {"dur": 2.8, "bg": "{bg}", "out": "up", "sfx": [[0.0, "bell"]], "blocks": [
            {"type": "card", "at": 0, "y": 800, "kicker": "{ticket}", "title": "«{q}»", "size": 80, "color": "ink", "acc": "red",
             "shadow": False, "out": "none"},
            {"type": "plate", "at": 0.8, "text": "Время на ответ: 20 секунд", "y": 1250, "font": "medium", "size": 40, "color": "gray",
             "shadow": False, "in": "fade", "out": "none"}]},
        "blocks": [
            {"type": "plate", "at": 3.0, "until": 11.6, "text": "Экзамен по ИИ\n*билет №{n}*", "y": 960, "size": 58},
            {"type": "plate", "at": 15.3, "until": 20.5, "text": "Готовимся отвечать", "y": 770, "size": 50, "plate": "black", "palpha": 200},
            {"type": "timer", "at": "t_type", "until": "t_out", "stop": "t_full", "y": 270, "plate": "black", "size": 78,
             "stop_color": "yellow", "in": "pop"},
            {"type": "stamp", "at": "t_full+0.15", "until": "t_out", "text": "{pass}", "x": 730, "y": 470, "angle": -12, "size": 104},
            {"type": "card", "at": "egor+0.15", "until": "end", "y": 960, "kicker": "Оценка", "title": "*5* — отлично", "size": 92}],
        "post": {"dur": 1.6, "bg": "red", "in": "fade", "blocks": [
            {"type": "card", "at": 0.05, "title": "Экзамен сдан\nза 20 секунд", "sub": "Спросите в поиске · ya.ru", "size": 88,
             "out": "none"}]},
    },

    # 18. Нуар-детектив
    "noir": {
        "vars": {"mus": ["sadpiano_575883", "drama_491632", "piano_508963"], "case": ["Дело №0{n}", "Дело №{n}-ИИ", "Секретное дело №0{n}"]},
        "music": "{mus}", "music_db": -22,
        "phone": dict(PH, hold=1.6),
        "pre": {"dur": 3.0, "bg": "egor_dark", "out": "fade", "tdur": 0.4, "sfx": [[0.0, "sting"]], "blocks": [
            {"type": "card", "at": 0.1, "y": 860, "kicker": "{case}", "kbg": "white", "kcolor": "black", "title": "{q}", "typewriter": True,
             "type_dur": 1.5, "font": "bold", "size": 76, "acc": "white", "out": "none"}]},
        "blocks": [
            {"type": "grade", "look": "noir", "at": "start", "until": "end"},
            {"type": "letterbox", "at": "start", "until": "phone", "h": 150},
            {"type": "plate", "at": 2.9, "until": 6.9, "text": "Подозреваемый: *ИИ*", "y": 1000, "size": 60, "acc": "white",
             "font": "bold", "outline": ["black", 3], "sfx": "type"},
            {"type": "plate", "at": 7.1, "until": 11.6, "text": "Мотив: «это сложно»", "y": 1000, "size": 60, "font": "bold",
             "outline": ["black", 3], "sfx": "type"},
            {"type": "plate", "at": "t_find+1.25", "until": "t_full", "text": "Ищем улики…", "y": 268, "plate": "black", "size": 52},
            {"type": "plate", "at": "t_full", "until": "t_out", "text": "Улика найдена", "y": 268, "plate": "white", "color": "black",
             "size": 52, "in": "pop", "sfx": "shutter"},
            {"type": "stamp", "at": "egor+0.3", "until": "end", "text": "Дело\nраскрыто", "y": 1000, "color": "white", "angle": -8,
             "size": 92}],
        "post": {"dur": 1.4, "bg": "black", "in": "fade", "blocks": [
            {"type": "card", "at": 0.05, "title": "Улики ищите\nв поиске", "sub": "ya.ru", "font": "bold", "size": 82, "out": "none",
             "typewriter": True, "type_dur": 0.7}]},
    },

    # 48. Программа курса
    "syllabus": {
        "vars": {"mus": ["lofi_568156", "warm_acoustic_232912", "house_538759"], "bg": ["white", "light", "cream"]},
        "music": "{mus}", "music_db": -23,
        "phone": dict(PH, hold=1.4),
        "pre": {"dur": 2.6, "bg": "{bg}", "out": "up", "sfx": [[0.05, "pop"]], "blocks": [
            {"type": "checklist", "at": 0, "y": 800, "title": "Курс по ИИ: программа", "panel": "white", "out": "none",
             "items": [["Модуль 1. Открыть ya.ru", 99], ["Модуль 2. Задать вопрос", 99], ["Экзамен: кнопка «Найти»", 99]]},
            {"type": "plate", "at": 0.7, "text": "Длительность курса: *20 секунд*", "y": 1180, "font": "medium", "size": 42,
             "color": "ink", "acc": "red", "shadow": False, "in": "fade", "out": "none"}]},
        "blocks": [
            {"type": "plate", "at": 11.9, "until": 14.8, "y": 268, "plate": "black", "size": 48, "repop": True, "sfx": "pop",
             "text": [["phone", "Модуль 1 · открыть ya.ru"], ["phone+0.9", "Модуль 1 *пройден*"]]},
            {"type": "plate", "at": 15.3, "until": 20.5, "y": 770, "plate": "black", "palpha": 210, "size": 48,
             "text": "Модуль 2 · задать вопрос"},
            {"type": "plate", "at": "t_type", "until": "t_out", "y": 268, "plate": "black", "size": 48, "repop": True, "sfx": "pop",
             "text": [["t_type", "Модуль 2 · задать вопрос"], ["t_find", "Экзамен · кнопка «Найти»"],
                      ["t_full", "Курс пройден на *100%*"]]},
            {"type": "checklist", "at": "egor+0.1", "until": "end", "y": 1040, "w": 720, "size": 38, "title": "Программа курса",
             "items": [["Открыть ya.ru", "egor+0.35"], ["Задать вопрос", "egor+0.65"], ["Нажать «Найти»", "egor+0.95"]]}],
        "post": {"dur": 1.6, "bg": "red", "in": "fade", "blocks": [
            {"type": "card", "at": 0.05, "kicker": "Курс по ИИ", "kbg": "black", "title": "Пройден\nна *100%*", "sub": "ya.ru", "size": 110,
             "out": "none"}]},
    },

    # 23. Переписка с мамой
    "chat": {
        "vars": {"who": ["Мама", "Мамуля", "Мам"], "mus": ["warm_acoustic_232912", "lofi_568164", "funk_527077"],
                 "ask": ["Сынок, а как этой нейросетью пользоваться?", "Сынок, научи меня этому вашему ИИ",
                         "Сынок, а ИИ — это сложно?"]},
        "music": "{mus}", "music_db": -24,
        "phone": dict(PH, hold=1.5),
        "pre": {"dur": 3.4, "bg": "white", "out": "up", "blocks": [
            {"type": "plate", "at": 0, "text": "{who}", "y": 236, "font": "tbold", "size": 40, "color": "ink", "shadow": False,
             "in": "fade", "out": "none"},
            {"type": "chat", "at": 0, "top": 330, "bottom": 1500, "out": "none", "typing": 0.6, "size": 46, "msgs": [
                {"at": 0.75, "text": "{ask}", "side": "left"},
                {"at": 1.9, "text": "Мам, смотри видео. Курс на 20 секунд", "side": "right"},
                {"at": 2.7, "text": "Ну давай", "side": "left"}]}]},
        "blocks": [
            {"type": "plate", "at": "t_find+1.25", "until": "t_out", "y": 268, "plate": "white", "color": "ink", "size": 48,
             "repop": True, "text": [["t_find+1.25", "Мама, смотри: ответ уже тут"], ["t_full", "Вот и весь *курс*"]],
             "acc": "red", "sfx": "pop"}],
        "post": {"dur": 2.6, "bg": "white", "in": "up", "blocks": [
            {"type": "plate", "at": 0, "text": "{who}", "y": 236, "font": "tbold", "size": 40, "color": "ink", "shadow": False,
             "in": "fade", "out": "none"},
            {"type": "chat", "at": 0, "top": 330, "bottom": 1500, "out": "none", "typing": 0.5, "size": 46, "msgs": [
                {"at": 0.55, "text": "Получилось! Спросила «{q}»", "side": "left"},
                {"at": 1.5, "text": "Мам, теперь ты умеешь пользоваться ИИ", "side": "right"}]}]},
    },
}
