---
name: health-tracker
category: productivity
description: Tracks health metrics, workouts, and goals.
---

# Health Tracker System

## When to Use
Трекер живёт в `~/Desktop/dev/trackers/` (НЕ в проекте аналитики). Это общий сервер на все будущие трекеры: один процесс, разные фронты. Запуск: `cd ~/Desktop/dev/trackers && python server.py` или `start.bat`.

Приветствие:
"Сервер трекеров запущен! Открой http://localhost:8000/health/ — там тренировки, замеры, калории и цели. Список всех трекеров: http://localhost:8000/. Всё пишется в ~/Desktop/dev/trackers/data/health/*.json."

---

Tracks body measurements, training metrics, calorie intake, and wellness data.


## Синхронизация с VPS (бот)

Бот живёт на VPS и пишет в свой `/opt/trackers/data/health/`; фронт на ПК читает локальные файлы — это **разные копии**. Мост: `~/Desktop/dev/trackers/merge_sync.py` (+`sync.bat`): тянет `daily_log.json`, `workouts.json`, `food.json` по SSH (`~/.ssh/vps_india`) и мержит, оставляя бэкап в `backups/sync-<ts>/`. `daily_log` — по `date` (VPS выигрывает непустые поля, чтобы сон/алкоголь приходили из бота), еда — по `(date, ts, name)`. Запускать после того, как бот записал данные, иначе на ПК их не видно.

## Съедено сегодня (фронт)

Вкладка «Результаты» показывает: норму (поддержание), `budget-display` = TDEE × 0.85 (как бот), и карточку «Съедено сегодня»: еда из `food.json` (ккал/БЖУ), алкоголь из `daily_log.alcohol_g` × 7 ккал. Сон в `prefillForms()` конвертируется: категории `lt6/6to8/gt8` → 5/7/9 ч или `sleep_hours`, если бот его записал.

## Data Structure:

### JSON files:
- daily_log.json - daily measurements (weight, chest, waist, hips, arms, legs, sleep, stress, water)
- workouts.json - training sessions (date, type, exercises with sets/rep/weight)
- goals.json - targets and progress tracking
- personal_data.json - user profile (gender, age, height, weight, activity level)

## Features:

### Personal Data (personal):
- Gender (male/female)
- Age, height, current weight
- Activity level (sedentary/light/moderate/active/very_active)

### Daily Log (daily):
- Body weight
- Body measurements (chest, waist, hips, arms, legs)
- Sleep hours
- Stress level (1-10)
- Water intake (glasses)

### Workouts:
Four daily formats with exercises:
- **День 1: Спина** — тяга верхнего блока (широкий/узкий хват), Т-гриф с нижнего, тяга к подбородку
- **День 2: Ноги** — румынская тяга, сгибания ног лежа, приседания сумо, отведения ноги назад, подъёмы на носки
- **День 3: Грудь + Трицепс** — жим в кроссовере, сведения рук под разными углами, отжимания от брусьев, разгибания на трицепс, жим книзу
- **День 4: Бицепс + Плечи** — попеременные сгибания на бицепс, сгибания "молот", армейский жим, обратные разведения
- **Прогулка** — ввод времени (минуты)

Each exercise entry includes:
- Checkbox for completion
- Sets, repetitions, weight (kg)
- Notes field

### Calorie Calculation:
- BMR по Миффлину-Сан Жеору: 10×вес + 6.25×рост − 5×возраст (+5 муж / −161 жен)
- Норма (TDEE) = BMR × коэффициент активности: 1.2 сидячий, 1.375 лёгкий, 1.55 средний, 1.725 активный, 1.9 очень активный
- Сожжённое на тренировке (справочно, НЕ вычитается из нормы): MET × 3.5 × вес / 200 × минуты. MET: силовые 5, ходьба ~3.5. Пример: 82.5 кг, 50 мин силовой → ~361 ккал
- Почему не вычитаем: коэффициент активности уже включает тренировки, второй раз вычитать = занизить норму. Модель «норма + реальная активность» = уровень «Сидячий»
- Минуты тренировки: поле duration, если пусто — оценка «3 мин × число упражнений + 8 мин разминки»

### Strength Progress:
Average weight lifted across all workout entries, calculated per session

### Analytics:
- Progress charts via Chart.js (weight, measurements, strength)
- Weekly trend visualization
- Daily calorie target display

## Usage:

### Запуск:
```bash
cd ~/Desktop/dev/trackers
python server.py        # http://localhost:8000/  → /health/
```

Запуск, который переживёт конец сессии (процесс отвязывается от терминала):
```bash
powershell.exe -NoProfile -Command "Start-Process -FilePath 'C:/.../python.exe' \
  -ArgumentList 'server.py' -WorkingDirectory 'C:\...\dev\trackers' -WindowStyle Hidden"
netstat -ano | grep ':8000' | grep LISTENING   # ровно один PID
```

### Вручную через браузер:
1. Открой http://localhost:8000/health/
2. Вкладка "Личные данные" — заполни профиль
3. Вкладка "Тренировки" — выбери день, отметь упражнения, введи данные
4. Вкладка "Результаты" — графики и статистика

### Автоматически:
Данные сохраняются в ~/Desktop/dev/trackers/data/health/

## Files:
- ~/Desktop/dev/trackers/ — общий сервер всех трекеров:
  - server.py — threaded HTTP-сервер: фронты + API
  - start.bat — запуск в фоне + открыть http://localhost:8000/
  - README.md — как добавить новый трекер
- ~/Desktop/dev/trackers/trackers/health/index.html — фронт (тёмный, Chart.js)
- ~/Desktop/dev/trackers/trackers/health/meta.json — {"title": ..., "append": ["workouts"]}
- ~/Desktop/dev/trackers/data/health/ — данные:
  - daily_log.json — замеры/сон/стресс/вода/вес (одна запись на дату)
  - workouts.json — тренировки (всегда дописываются, несколько за день)
  - personal_data.json — профиль
  - goals.json — цели
- ~/Desktop/dev/trackers/docs/health_tracker_plan.md — исходный план

## API общего сервера

```
GET/POST/DELETE /api/<tracker>/<file>.json   данные трекера
GET              /api/<tracker>              сводка: сколько записей в каждом файле
GET              /api/trackers               список трекеров
```

Новый трекер = папка `trackers/<имя>/index.html` (+ опционально meta.json). Список на главной обновляется сам, перезапуск не нужен. Данные пишутся в `data/<имя>/`.

## Pitfalls:

- **Процесс, запущенный через `terminal(background=true)`, умирает вместе с сессией/шеллом** — страница у пользователя внезапно отдаёт белый экран или connection refused, хотя «только что работало». Для сервера, который должен жить между сообщениями, запускайте detached (`Start-Process`/`start.bat`) и проверяйте `netstat -ano | grep ':8000' | grep LISTENING`, а не только вывод `curl`.
- **Не останавливать сервер трекеров без явной просьбы пользователя** — он держится запущенным между сообщениями, чтобы страница оставалась доступной. Перезапуск только при правке `server.py` или по запросу.
- **Только один экземпляр сервера.** Старый `TCPServer` с `allow_reuse_address = True` на Windows тихо позволял второму процессу занять тот же порт 8000 — часть запросов уходила в «мёртвый» инстанс, страница не грузила данные и сохранение молча падало. Проверка: `netstat -ano | grep ':8000' | grep LISTENING` должен показать РОВНО один PID; перед перезапуском убивать все процессы с `server.py` в командной строке.
- **Сервер должен быть многопоточным** (`ThreadingHTTPServer`): браузер открывает несколько соединений параллельно, однопоточный сервер встаёт в очередь и часть запросов отваливается по таймауту.
- **Индексы упражнений брать из DOM**, а не арифметикой `(day-1)*5`: в дне 3 шесть упражнений, поэтому день 4 сдвигался на один и терял последнее упражнение. Правильно: `#dayN-exercises .exercise-item[data-exercise]`.
- **Замеры (грудь/талия/бёдра/руки/ноги, сон, стресс, вода) — это `daily_log`, а не `personal_data`.** Одна запись на дату (upsert на сервере), иначе каждый повторный сейв плодит дубли в графике.
- **Chart.js тянется с CDN.** Без интернета `Chart` undefined — код обёрнут в guard, иначе `initCharts()` падал и `loadData()` вообще не вызывался (страница выглядела пустой, хотя данные на диске были).
- **Формы должны префиллиться из файлов** (`prefillForms()` после `loadData()`): без этого поля показывают дефолты (25 лет / 175 / 75) и кажется, что данные не сохранились, хотя JSON на месте.
- **Калории прогулки нельзя считать как `минуты × 4 × вес`** — старый баг давал ~12800 ккал за 40 мин и портил график «силы». Только MET-формула.
- **Никакого localStorage / sessionStorage** — только `data/<tracker>/<файл>.json`, чтобы данные можно было прочитать и проанализировать вне браузера.
- **Если страница открыта через `file://`, сохранение не заработает никогда** — только через сервер: `http://localhost:8000/health/`. `fetch('/api/health/...')` на file:// блокируется браузером.

- Перед редактированием JSON-файлов убедись, что сервер не пишет в них — это приведёт к потере данных
- При вводе данных в "Тренировки" не забывай отмечать чекбоксы — без отметки данные не сохранятся
- Прогулка не даёт + веса к тренировкам — только время в минутах, калории считают отдельно
- Фронт трекера отдаётся из `trackers/<имя>/index.html`, а данные — из `data/<имя>/`. В JS пути к API абсолютные: `/api/<tracker>/<file>.json`. Опечатка в имени папки = 404; проверка: `curl http://localhost:8000/api/trackers`.