# coding=utf-8
"""Hermes plugin: tts-warm

Держит локальный Qwen3-TTS сервер тёплым, пока запущен Hermes:

- при загрузке плагина (старт Hermes/гейтвея) проверяет /health на 127.0.0.1:7870
  и, если сервера нет, поднимает его скрыто с `--idle 0 --parent-pid <pid Hermes>`;
- сервер сам выгружается, когда процесс Hermes исчезает (watchdog в tts_server.py),
  поэтому видеопамять освобождается сразу после закрытия Hermes — можно играть.

Сервер пишет лог в <portable>/temp/tts_server.log, плагин — в gateway-лог.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

BRIDGE_DIR = Path(r"C:\Users\USER\Desktop\hermes_bridge")
PORTABLE_PY = Path(
    r"C:\Users\USER\Desktop\Qwen3-TTS_portable_rus_installer"
    r"\Qwen3-TTS_portable_rus\portable\python\python.exe"
)
PORTABLE = Path(
    r"C:\Users\USER\Desktop\Qwen3-TTS_portable_rus_installer\Qwen3-TTS_portable_rus\portable"
)
SERVER = BRIDGE_DIR / "tts_server.py"
LOG = PORTABLE / "temp" / "tts_server.log"
HEALTH_URL = "http://127.0.0.1:7870/health"


def _healthy(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _spawn() -> None:
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
    LOG.parent.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(
        [str(PORTABLE_PY), str(SERVER), "--idle", "0", "--parent-pid", str(os.getpid())],
        cwd=str(BRIDGE_DIR),
        stdout=open(LOG, "a", encoding="utf-8"),
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )


def ensure_server_async() -> None:
    """Не блокируем загрузку плагина: старт сервера идёт фоном."""
    if not SERVER.is_file() or not PORTABLE_PY.is_file():
        print(f"[tts-warm] нет файлов: {SERVER} / {PORTABLE_PY}", flush=True)
        return
    if _healthy():
        print("[tts-warm] сервер уже работает, прогрев не нужен", flush=True)
        return
    try:
        _spawn()
        print("[tts-warm] сервер запущен под Hermes (parent-pid watchdog)", flush=True)
        # Сообщим, когда реально прогреется (не обязательно, но видно в логе).
        for _ in range(60):
            time.sleep(2)
            if _healthy():
                print("[tts-warm] сервер отвечает, модель греется", flush=True)
                return
        print("[tts-warm] сервер не ответил за 120 с, см. tts_server.log", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[tts-warm] запуск не удался: {exc}", flush=True)


PATCH_DIR = Path(r"C:\Users\USER\Desktop\hermes_bridge\desktop_patch")
PATCH_SOURCE = Path(
    r"C:\Users\USER\AppData\Local\hermes\hermes-agent\apps\desktop\src\lib\voice-playback.ts"
)
PATCH_MARKER = b"hermes-tts-sentence-patch"
BUNDLE = Path(
    r"C:\Users\USER\AppData\Local\hermes\hermes-agent\apps\desktop\release\win-unpacked"
    r"\resources\app.asar"
)


def ensure_desktop_patch() -> None:
    """Проверить патч по-фразовой озвучки: после обновления Hermes его перетирает.

    Исходник правим молча (это дешево и без сборки ничего не ломает), а про
    необходимость пересборки только предупреждаем — её юзер запускает сам.
    """
    try:
        if not PATCH_SOURCE.is_file():
            return
        src = PATCH_SOURCE.read_text(encoding="utf-8", errors="replace")
        if "hermes-tts-sentence-patch" not in src:
            script = PATCH_DIR / "tts_sentence_patch.py"
            if script.is_file():
                res = subprocess.run(["python", str(script), "apply"],
                                     cwd=str(PATCH_DIR), capture_output=True, text=True, timeout=120)
                print(f"[tts-warm] патч озвучки: {res.stdout.strip() or res.stderr.strip()}", flush=True)
            else:
                print("[tts-warm] патч озвучки: нет tts_sentence_patch.py", flush=True)
            return
        # Исходник пропатчен — а приложение? Если бандл старый, озвучка всё ещё разом.
        try:
            if BUNDLE.is_file() and PATCH_MARKER not in BUNDLE.read_bytes():
                print("[tts-warm] исходник пропатчен, но приложение собрано без патча — "
                      "закрой Hermes и запусти desktop_patch\\rebuild_hermes.bat", flush=True)
                return
        except Exception:
            pass
        print("[tts-warm] патч по-фразовой озвучки на месте", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[tts-warm] проверка патча не удалась: {exc}", flush=True)


def register(ctx) -> None:
    threading.Thread(target=ensure_server_async, daemon=True).start()
    threading.Thread(target=ensure_desktop_patch, daemon=True).start()
