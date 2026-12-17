# coding=utf-8
"""Расстановка ударений для русского текста перед синтезом.

Модель Qwen3-TTS ударения угадывает статистически и путает их. Проверено
на слух: апостроф ПОСЛЕ ударной гласной модель понимает ("догово'р"),
комбинируемый акут читает как "ё", плюсы и заглавные — игнорирует.

RUAccent расставляет "+" ПЕРЕД ударной гласной — конвертируем в апостроф
после неё. Модуль ленивый и необязательный: если ruaccent недоступен,
синтез идёт без пометок, ошибка только в лог.

Отключить: QWEN3_TTS_STRESS=off
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

_VOWELS = set("аеёиоуыэюяАЕЁИОУЫЭЮЯ")
_WORD_RE = re.compile(r"[А-Яа-яЁё+]+")

_lock = threading.Lock()
_acc = None
_failed = False
_loading = False
_done = threading.Event()


def enabled() -> bool:
    # Флаг-файл рядом с tts_active_voice.txt: создать — разметка выключена,
    # удалить — включена. Читается на каждый вызов, перезапуск сервера не нужен.
    if flag_path().exists():
        return False
    return (os.environ.get("QWEN3_TTS_STRESS", "").strip().lower() not in ("off", "0", "no", "false"))


def flag_path() -> Path:
    """<HERMES_HOME>/tts_stress_off — выключатель разметки на ходу."""
    home = os.environ.get("HERMES_HOME")
    if not home:
        la = os.environ.get("LOCALAPPDATA")
        home = str(Path(la) / "hermes") if la else str(Path.home() / ".hermes")
    return Path(home) / "tts_stress_off"


def _custom_dict() -> dict[str, str]:
    """Свой словарь ударений рядом с этим файлом (слова RuAccent, которых нет или он врёт)."""
    p = Path(__file__).with_name("tts_stress_dict.json")
    if not p.is_file():
        return {}
    try:
        import json

        raw = json.loads(p.read_text(encoding="utf-8"))
        out: dict[str, str] = {}
        for word, stressed in raw.items():
            word, stressed = str(word).strip(), str(stressed).strip()
            if word and stressed:
                out[word.lower()] = stressed.lower()
        print(f"[stress] свой словарь: {len(out)} слов", flush=True)
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[stress] свой словарь не прочитан: {exc}", flush=True)
        return {}


def _load() -> None:
    global _acc, _failed, _loading
    try:
        from ruaccent import RUAccent

        a = RUAccent()
        a.load(
            omograph_model_size="turbo3.1",
            use_dictionary=True,
            custom_dict=_custom_dict(),
            device="CPU",
        )
        _acc = a
        print("[stress] RUAccent загружен", flush=True)
    except Exception as exc:  # noqa: BLE001 — ударения не должны ломать озвучку
        _failed = True
        print(f"[stress] RUAccent недоступен ({exc}) — синтез без пометок", flush=True)
    finally:
        _loading = False
        _done.set()


def preload(wait: float = 0.0) -> bool:
    """Начать загрузку в фоне / подождать её. True — модель готова."""
    global _loading
    if _done.is_set():
        return _acc is not None
    with _lock:
        if not _loading and not _done.is_set():
            _loading = True
            threading.Thread(target=_load, daemon=True).start()
    if wait <= 0:
        return False
    return _done.wait(wait) and _acc is not None


def _one_mark_per_word(text: str) -> str:
    """RUAccent иногда ставит два плюса в слове ('к+омм+ит') — оставляем первый."""
    def fix(m: re.Match[str]) -> str:
        w = m.group(0)
        if w.count("+") > 1:
            i = w.index("+")
            return w[: i + 1] + w[i + 1:].replace("+", "")
        return w

    return _WORD_RE.sub(fix, text)


def _plus_to_apos(text: str) -> str:
    """'Догов+ор' -> "Догово'р": плюс перед гласной -> апостроф после неё."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "+" and i + 1 < n and text[i + 1] in _VOWELS:
            out.append(text[i + 1])
            out.append("'")
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def mark(text: str) -> str:
    """Текст с проставленными ударениями (или исходный, если не вышло)."""
    if not text or not enabled() or _failed:
        return text
    if _acc is None and not preload(wait=30.0):
        return text
    try:
        return _plus_to_apos(_one_mark_per_word(_acc.process_all(text)))
    except Exception as exc:  # noqa: BLE001
        print(f"[stress] не разметил текст ({exc})", flush=True)
        return text
