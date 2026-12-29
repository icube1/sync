---
name: qwen3-tts-voice-design-ru
description: "Use when generating expressive Russian TTS with Qwen3-TTS"
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [tts, qwen3, voicedesign, russian, stress, moans, local-ai, streaming]
---

# Qwen3-TTS VoiceDesign — выразительная русская озвучка (со стонами и ударениями)

Итоги подбора локальной озвучки эмоционального русского текста (декабрь 2026). Финальная схема: **Qwen3-TTS 1.7B VoiceDesign + описание голоса + разметка ударений апострофом + стриминговый вызов**.

## When to Use

- Нужна локальная русская TTS с эмоциями, вздохами, стонами (не путать с `qwen3-tts-hermes-bridge` — там Base-клон для обычных ответов Hermes).
- Нужно чинить ударения при синтезе Qwen3-TTS.
- Работа с материалами в `C:\Users\USER\Desktop\Hermes\espeech_tts\`.

## Финальная схема

- Модель: `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` (лежит в `portable/models`). Голос создаётся из ОПИСАНИЯ, клон-референс не используется. Base-клон эмоции из референса почти не переносит (плоский), instruct на стоновом тексте не помогает.
- Описание голоса (зашло пользователю, «аниме»):
  `Young woman, 25 years old, passionate, aroused, breathy and hot voice, moaning with pleasure, emotional, intense, with sighs and gasps.`
  Отвергнутые варианты (mature/husky/documentary) — менее выразительные.
- Вызов ТОЛЬКО стриминговый: `backend.stream_design(text, "Russian", DESC, max_new_tokens=2048, temperature=0.9, top_p=0.95, chunk_size=8)` — генератор `(pcm, sr)`.
  RTF: прямой `inner.generate_voice_design` ≈ 2.3 (медленнее реального времени), `stream_design` ≈ 0.65. Та же разница у Base: прямой `generate_voice_clone` ≈ 2.6, серверный `stream_clone` ≈ 0.67. Причина отставания — не модель, а нестримовый путь.
- Ударения: Qwen понимает **апостроф ПОСЛЕ ударной гласной** (`догово'р`), комбинируемый акут U+0301 читает как «ё», `+` и капс игнорирует. Разметка: `hermes_bridge/stress_ru.mark(text)` (RUAccent). НО: он выключен флагом `<HERMES_HOME>/tts_stress_off`; чтобы работал в скрипте — `os.environ["HERMES_HOME"] = <пустая папка>` ДО импорта `stress_ru`. RUAccent путает омографы («За'мок на двери»)— проверять спорные слова, есть `tts_stress_dict.json`.

## Стоны и вздохи

- GigaAM v4 стоны словами не пишет → в тексте их не будет. Вставлять вручную.
- Где вставлять: между словами ищем паузы `next.t - prev.e >= 0.55 s`, где RMS звука >= 0.12 (без речи, но громко). Слова с таймкодами — `osoba_full_words.json`, кандидаты — `osoba_vocal_fragments.json`.
- Вставки: `Ааах...`, `Ооох...`, `Ммм...`, `Ах...` (длинные паузы ≥1.5 с — «Ааах... ооох...»). С разметкой ударений VoiceDesign такое тянет нормально.
- В Base-клоне растянутые гласные («Ааах») читаются по буквам, если их нет в референсе; «ммм» проглатывается; кодовые слова («хм», «хым») на длинном тексте читаются как слова — не использовать.
- Текст референса клон-модели должен совпадать с аудио один-в-один; растяжки в подписи референса ломают выравнивание — писать канонично (`ах`, `мм`, `ох`); склейка разных референсов в один ломает модель.

## Пайплайн по фазам (сценарий «по нарастающей»)

- Полный файл → GigaAM longform с таймкодами → `osoba_phases.json` (10 фаз: intro 0:00–1:07, meet 1:07–2:48, flirt 2:48–4:42, prep 4:42–6:39, undress 6:39–8:02, foreplay 8:02–9:59, sex 9:59–12:27, climax 12:27–13:01, oral 13:01–14:40, final 14:40–15:07).
- На каждую фазу — свой референс `ref_phaseN.wav` (12–20 с, до конца предложения) + `ref_phaseN.txt`; пользователь проверяет текст каждой фазы. Для VoiceDesign референс не нужен — выбирается описание/тон.
- Образцы/рефы и все промежуточные файлы — в `espeech_tts\`, `phase_refs.json` маппит номер фазы на референс.

## Грабли

- Запускать только portable-python, cwd = `portable`, `unset PYTHONPATH PYTHONHOME`, в `sys.path` вставить `PORTABLE` и `PORTABLE/..` (иначе `qwen_tts` не импортируется).
- `tts_server.py` держит ~5.7 ГБ VRAM — перед загрузкой второй 1.7B модели (VoiceDesign, ru-stress) его убить (иначе OOM на 3060 12 ГБ).
- `max_new_tokens=2048` ≈ 170 с аудио; длинный текст резать на куски или принимать потерю хвоста.
- ESpeech-TTS-1 RL-V2 (F5) на интонациях обычного текста лучше, но стоны у него роботные и он повторяет фразы — отклонён. ru-stress fine-tune скачан в `espeech_tts/ru_stress`, но не используется.

## Real-time (идеи, TODO)

- Цепочка: VAD (Silero) → GigaAM v4 STT (RTF 0.03, ~0.8 с на 23 с) → LLM-стрим → разбивка по предложениям → VoiceDesign `stream_design` → плеер.
- VRAM: GigaAM на CPU + VoiceDesign 1.7B (~5 ГБ) помещается; tts_server одновременно не держать.
- Hermes voice chained уже умеет локальный STT (провайдер `giga`); для TTS нужен отдельный провайдер на `stream_design`, а не текущий Base-клон `qwen3`.
- VoiceDesign RTF 0.65 — чуть быстрее реального времени; первый звук ~2–4 с (не замерялось точно).

## Ключевые файлы

- `espeech_tts/stream_design_anime_stress.py` — эталон: описание голоса + разметка ударений + stream_design.
- `espeech_tts/compare_final.py`, `vd_phase7short.py`, `vd_voice_variants_short.py` — эксперименты.
- `hermes_bridge/stress_ru.py`, `hermes_bridge/tts_server.py`, `bridge_tts.py` — сервер/мост Hermes.
- Python-окружения: STT `Desktop/Hermes/giga_stt/venv`, ESpeech `Desktop/Hermes/espeech_tts`.
