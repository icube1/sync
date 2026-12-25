---
name: windows-live-audio-copilot
description: Windows realtime audio assistant (interview copilot).
---

# Реалтайм-суфлёр для созвонов на Windows

Рабочий рецепт для приложений «слушаю системный звук → распознаю → подсказываю» (пример: `C:\Users\USER\Desktop\Hermes\interview-copilot`).

## Захват звука без привязки к клиенту
- `pip install pyaudiowpatch` (PyAudioWPatch) — есть WASAPI loopback: копия всего, что идёт в наушники/колонки, независимо от Zoom/Meet/Telemost.
- Выбор устройства: `pa.get_host_api_info_by_type(pa.paWASAPI)` → `defaultOutputDevice` → искать в `get_loopback_device_info_generator()` устройство, в имени которого есть имя дефолтного вывода. Обязательно `pa.paFloat32` + пересчёт в моно 16 кГц (линейный `np.interp` достаточно для ASR).
- **Два инстанса `pa.PyAudio()` в разных потоках конфликтуют**: второй `open()` падает с `OSError -9999` или процесс сегфолтится. Держи один PyAudio в одном потоке и открывай в нём оба потока (loopback + микрофон) с `stream_callback`.
- Смена наушников: раз в 0.5 с проверять `stream.is_active()` и имя дефолтного вывода; при смене закрыть всё и переоткрыть.
- Эхо: если слушают в колонки, микрофон дублирует loopback. Два слоя: (1) при закрытии реплики `me`, если loopback говорил <1.2 с назад (по виртуальному времени) — выбрасывать; (2) остальные `me` держать в `deferred` 2.5 с и сверять с свежими репликами `call` (difflib ratio > 0.55 или ≥60% слов в его тексте) — только потом публиковать. Без этого в интерфейсе «он/ты» постоянно перескакивает.

## Распознавание
- `pip install faster-whisper nvidia-cublas-cu12 nvidia-cudnn-cu12`; перед импортом добавить `site-packages\nvidia\*\bin` через `os.add_dll_directory` и в `PATH`, иначе GPU-путь не поднимется.
- `large-v3-turbo` на RTX 3060: загрузка из кэша ~5-8 с, партиал каждые ~1.2 с (beam_size=1) — хватает для «живого» текста.
- **Не кормить путь к файлу**: при рассинхроне версий `av` падает с `TypeError: open() got an unexpected keyword argument 'metadata_errors'`. Передавай `np.float32` массив 16 кГц.
- Сегментация по RMS-порогу с адаптивным шумом + срез по тишине 0.9 с (меньше — рвёт фразу на части из-за пауз в речи), макс. длина 14 с.
- **Время для VAD считать по сэмплам, а не по `time.time()`**: `vt += FRAME/SR` на кадр. Иначе при обработке пачкой (тесты, лаги) вся пачка попадает в один миг и срезы не срабатывают.
- **Буфер аудио — очередь кусков с `popleft()`, не индексы по `deque`**: при `maxlen` индексы съезжают, `total <= consumed` навсегда — STT молча замолкает через ~1.5 минуты. Это главная причина «перестало распознавать».
- Галлюцинации на тишине («Редактор субтитров А.Семкин…»): отбрасывать сегменты с `avg_logprob < -1.1 and no_speech_prob > 0.5` + чёрный список фраз.
- `initial_prompt` на языке разговора («Собеседование: опыт, проекты, технологии, метрики») улучшает длинную речь без риска зацикливания (при `condition_on_previous_text=False`).
- Язык: сначала `language=None`, запомнить `info.language` при вероятности >0.8 и зафиксировать.

## Подсказки
- Промпт-суфлёр: жёсткий формат (первая фраза, 3 тезиса, вопрос в ответ), лимит ~85 слов, стриминг через SSE (`stream: true`).
- Триггер: реплика собеседника (loopback) + эвристика вопроса (слово-boundary regex + минимум 3 слова). Пока модель пишет, новые вопросы складывать в `queued` и обрабатывать последний после завершения.
- Контекст: последние 6-8 реплик + файл профиля пользователя.

## Окно
- `pywebview` + `on_top=True` даёт always-on-top окно с локальным UI (FastAPI + WebSocket).
- **Под `pythonw.exe` окно создаётся скрытым**, а `sys.stdout=None` ломает конфиг логов uvicorn: подменять `sys.stdout/stderr` на лог-файл, ставить `threading.excepthook`, и отдельным потоком находить свой HWND (`EnumWindows` + pid + заголовок) → `ShowWindow(SW_SHOW)` + `SetWindowPos(HWND_TOPMOST, SWP_NOSIZE|SWP_NOMOVE|SWP_SHOWWINDOW)`, повторять раз в 8 с.
- Запуск без консоли: `.vbs` с `WScript.Shell.Run "pythonw.exe app.py", 0, False`.

## Проверка
- `test_inject.py`: подать wav прямо в буфер `call` (минуя звук) и слушать WebSocket — детерминированно проверяет VAD → STT → вопрос → подсказку.
- `test_e2e.py`: проиграть wav в колонки и поймать loopback (частая помеха — на ПК играет видео/музыка).
- Тестовую речь делать через SAPI: `powershell Add-Type System.Speech` + `SelectVoice('Microsoft Irina Desktop')` — быстрее локального TTS-моста.
