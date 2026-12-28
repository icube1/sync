Project: ~/Desktop/analytics/analytics/ (branch master). Terminal = bash/MSYS: native tools (git, node, rg) need C:/forward-slash paths; PowerShell builtins unavailable. python=3.14.9, python3 missing. Use search_files instead of dir/grep.
§
Hermes embedded browser (::preview) opens file directly in chat without external browser. Трекеры (health и будущие) живут в ~/Desktop/dev/trackers/: один сервер server.py на все, фронты в trackers/<name>/, данные в data/<name>/, API /api/<name>/<file>.json. Запуск: python server.py или start.bat → http://localhost:8000/. Аналитика (Desktop/analytics) к трекерам не относится.
§
PC (DESKTOP-SID2DCK): zapret — автозапуск-служба 'zapret' (C:/Users/USER/Desktop/zapret, v2.0.0 zapret2, general/ALT11 + YouTube WS ws-disorder), даёт YouTube/Discord без VPN; на Telegram не влияет.
§
VPS 5.253.30.126 (India) жив, но с 14.12.2026 провайдер блокирует его IP целиком (ping/SSH/443 мертвы, внешние ноды видят) — нужен новый IP, иначе туннели невозможны. 2.56.172.94 мёртв.
§
This shell runs non-admin (net session fails); elevated work needs powershell Start-Process ... -Verb RunAs and the user clicking the UAC prompt. WinDivert/winws processes can't be killed from the non-admin shell. Фоновые задачи на Windows — без окон: pythonw + CREATE_NO_WINDOW у subprocess, wscript hidden (бесят всплывающие консоли).
§
Hermes Telegram: SOCKS5 127.0.0.1:1081 = C:/Users/USER/sslocal/tg_socks.py (CONNECT к api.telegram.org уводится на живой край 149.154.167.220); автозапуск Startup/tg-socks-1081.vbs -> tg_socks_loop.bat.
§
Hermes персоны: girl = Лиза (Елизавета), guy = Жора, .lively — в personalities (корневой ключ), переключение /personality <name> или `hermes config set display.personality`. Голос по персоне — tts_voice_map.json (girl/lively = RU_Female_Kropina_YouTube, guy = RU_Male_Minaev), мост применяет его при смене персоны. Разметка ударений RUAccent выключена флагом tts_stress_off — она ухудшает ударения.
§
Мои артефакты кладу в C:\Users\USER\Desktop\Hermes\, не в корень рабочего стола.
§
Провайдер Руслана шейпит BitTorrent: qBittorrent с режимом «Требовать шифрование» поднялся с 4 до ~28 Мбит/с; IP серый (CGNAT), VPN не нужен.