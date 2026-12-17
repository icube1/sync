# coding=utf-8
"""Постоянный TTS-сервер: модель грузится ОДИН раз, дальше только инференс.

POST /tts   {"text": "...", "voice": "имя или путь", "model": "1.7B", "lang": "Russian"}
            -> audio/wav байты
GET  /health -> {"ok": true, "engine": "...", "loaded": [...]}

Автовыход после --idle секунд простоя (освобождает VRAM).
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# Импорт моста задаёт HF_HOME/PYTHONPATH/PORTABLE и sys.path для qwen_tts.
from bridge_tts import PORTABLE, active_model, find_voice, split_text  # noqa: E402
from stress_ru import mark as mark_stress, preload as preload_stress  # noqa: E402
from text_normalize import normalize as normalize_text  # noqa: E402

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import Response  # noqa: E402
from huggingface_hub import snapshot_download  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from tts_engine import get_tts_backend  # noqa: E402

LANG_CODES = {
    "russian": "Russian", "русский": "Russian", "english": "English",
    "chinese": "Chinese", "japanese": "Japanese", "korean": "Korean",
    "french": "French", "german": "German", "spanish": "Spanish",
    "portuguese": "Portuguese", "italian": "Italian", "auto": "Auto",
}

_lock = threading.Lock()
_prompts: dict[tuple, object] = {}
_last_hit = time.time()

app = FastAPI(title="Qwen3-TTS server")


class TTSRequest(BaseModel):
    text: str
    voice: str | None = None
    model: str = "1.7B"
    lang: str = "Russian"
    max_chunk: int = 0


def _backend(model: str):
    path = snapshot_download(f"Qwen/Qwen3-TTS-12Hz-{model}-Base")
    return get_tts_backend("Base", model, path)


def _prompt(backend, voice: str | None, model: str):
    ref, ref_text = find_voice(voice)
    # model в ключе: промпт от 0.6B не подходит бэкенду 1.7B (падало на torch.cat).
    key = (model, str(ref), ref.stat().st_mtime, bool(ref_text))
    if key not in _prompts:
        _prompts[key] = backend.create_voice_clone_prompt(
            ref_audio=str(ref), ref_text=ref_text, x_vector_only_mode=not ref_text
        )
    return _prompts[key], ref, ref_text


def _parent_alive(pid: int) -> bool:
    """Жив ли процесс-владелец (Hermes). Нужен, чтобы сервер умирал вместе с ним."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes

    SYNCHRONIZE = 0x00100000
    handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _parent_watchdog(pid: int, every: int = 15) -> None:
    while True:
        time.sleep(every)
        if not _parent_alive(pid):
            print(f"[srv] хозяин {pid} ушёл — выгружаюсь", flush=True)
            os._exit(0)


def _warm_up() -> None:
    """Держим модель и голосовой промпт наготове: первый ответ не ждёт загрузки."""
    try:
        model = active_model() or "1.7B"
        t0 = time.time()
        with _lock:
            backend = _backend(model)
            _prompt_obj, ref, _ref_text = _prompt(backend, None, model)
        print(f"[srv] прогрев {model} ({ref.name}) за {time.time() - t0:.1f} с", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[srv] прогрев не удался: {exc}", flush=True)


@app.get("/health")
def health():
    return {"ok": True, "loaded": [str(k) for k in _prompts], "pid": os.getpid()}


@app.post("/tts")
def tts(req: TTSRequest):
    global _last_hit
    _last_hit = time.time()
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="empty text")
    normalized = normalize_text(text)
    if normalized != text:
        print(f"[srv] нормализация: {normalized[:120]}", flush=True)
        text = normalized
    marked = mark_stress(text)
    if marked != text:
        print(f"[srv] ударения: {marked[:100]}", flush=True)
        text = marked
    lang = LANG_CODES.get((req.lang or "").strip().lower(), req.lang or "Russian")
    try:
        with _lock:
            backend = _backend(req.model)
            prompt, ref, ref_text = _prompt(backend, req.voice, req.model)
            chunks = split_text(text, req.max_chunk or (400 if "1.7" in req.model else 550))
            audio: list[np.ndarray] = []
            sr = 24000
            for chunk in chunks:
                for pcm, rate in backend.stream_clone(
                    text=chunk, language=lang, voice_clone_prompt=prompt,
                    x_vector_only_mode=not ref_text, max_new_tokens=2048,
                ):
                    x = np.asarray(pcm, dtype=np.float32)
                    if x.ndim > 1:
                        x = x.mean(-1)
                    audio.append(x)
                    sr = int(rate)
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc

    if not audio:
        raise HTTPException(status_code=500, detail="no audio produced")
    wav = np.clip(np.concatenate(audio), -1.0, 1.0)
    import io
    buf = io.BytesIO()
    sf.write(buf, wav, sr, format="WAV", subtype="PCM_16")
    print(f"[srv] {len(text)} симв -> {len(wav)/sr:.1f} c, голос={ref.name}", flush=True)
    return Response(content=buf.getvalue(), media_type="audio/wav")


def _idle_watchdog(idle: int):
    while True:
        time.sleep(5)
        if time.time() - _last_hit > idle:
            print(f"[srv] простой {idle} c — выходим", flush=True)
            os._exit(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7870)
    ap.add_argument("--idle", type=int, default=1800)
    ap.add_argument("--parent-pid", type=int, default=0,
                    help="PID хозяина (Hermes): сервер выгрузится, когда тот умрёт")
    args = ap.parse_args()
    if args.idle > 0:
        threading.Thread(target=_idle_watchdog, args=(args.idle,), daemon=True).start()
    if args.parent_pid > 0:
        threading.Thread(target=_parent_watchdog, args=(args.parent_pid,), daemon=True).start()
    # Ударения грузим в фоне, пока сервер ещё ничего не синтезирует.
    preload_stress(0)
    # Модель и тембр держим тёплыми: старт долгий, но одноразовый.
    threading.Thread(target=_warm_up, daemon=True).start()
    import uvicorn
    print(f"[srv] слушаю 127.0.0.1:{args.port} (idle={args.idle}s)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
