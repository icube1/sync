# coding=utf-8
"""Мост Hermes -> Qwen3-TTS (портативка).

Запускается СНАРУЖИ проекта, ничего в нём не меняет:
  python bridge_tts.py --input "C:\\...\\input.txt" --output "C:\\...\\out.wav" \
      [--voice RU_Female_YandexAlisa] [--model 1.7B] [--lang Russian]

Читает текст UTF-8 из --input, пишет wav в --output.
Голос = имя файла из <portable>/voices без расширения (клонирование).
По умолчанию: первый RU-голос из библиотеки.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

PORTABLE = Path(
    os.environ.get("QWEN3_TTS_PORTABLE")
    or r"C:\Users\USER\Desktop\Qwen3-TTS_portable_rus_installer\Qwen3-TTS_portable_rus\portable"
).resolve()

# Изоляция кэша — как в run.bat, чтобы не мусорить в профиле пользователя.
os.environ.setdefault("HF_HOME", str(PORTABLE / "models"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(PORTABLE / "models"))
os.environ.setdefault("TORCH_HOME", str(PORTABLE / "models" / "torch"))
os.environ.setdefault("XDG_CACHE_HOME", str(PORTABLE / "cache"))
os.environ.setdefault("TEMP", str(PORTABLE / "temp"))
os.environ.setdefault("TMP", str(PORTABLE / "temp"))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUNBUFFERED", "1")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

sys.path.insert(0, str(PORTABLE))
sys.path.insert(0, str(PORTABLE.parent))  # вендорный qwen_tts

# Тяжёлые импорты (torch/hf) грузятся ТОЛЬКО в локальном режиме — при работе
# через сервер они стоят ~9 с на каждый вызов.

LANG_CODES = {
    "russian": "Russian", "русский": "Russian",
    "english": "English", "английский": "English",
    "chinese": "Chinese", "japanese": "Japanese", "korean": "Korean",
    "french": "French", "german": "German", "spanish": "Spanish",
    "portuguese": "Portuguese", "italian": "Italian",
    "auto": "Auto",
}
_AUDIO_EXT = (".mp3", ".wav", ".flac", ".m4a", ".ogg")


def voices_dir() -> Path:
    return PORTABLE / "voices"


def active_voice_path() -> Path:
    """Файл с активным голосом, который пишет слэш-команда /tvoice."""
    home = os.environ.get("HERMES_HOME")
    if not home:
        la = os.environ.get("LOCALAPPDATA")
        home = str(Path(la) / "hermes") if la else str(Path.home() / ".hermes")
    return Path(home) / "tts_active_voice.txt"


def active_model_path() -> Path:
    """Файл с активным размером модели (0.6B / 1.7B), пишет /tvoice model."""
    return active_voice_path().with_name("tts_active_model.txt")


def active_model() -> str | None:
    try:
        p = active_model_path()
        if p.is_file():
            v = p.read_text(encoding="utf-8", errors="replace").strip()
            if v:
                return v
    except Exception:
        pass
    return None


def voice_map_path() -> Path:
    """Карта «персона -> голос»: {"girl": "RU_Female_YandexAlisa", "guy": "..."}."""
    return active_voice_path().with_name("tts_voice_map.json")


def _config_personality() -> str:
    """display.personality из config.yaml без зависимости от yaml-модуля."""
    try:
        cfg = active_voice_path().with_name("config.yaml")
        if not cfg.is_file():
            return ""
        text = cfg.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^\s*personality:\s*['\"]?([A-Za-z0-9_.-]+)", text, re.M)
        return (m.group(1) if m else "").strip()
    except Exception:
        return ""


def sync_voice_with_personality() -> str | None:
    """При смене персоны подставить её голос в tts_active_voice.txt.

    Ручной выбор /tvoice остаётся сильнее: он живёт до следующей смены персоны.
    Возвращает имя подставленного голоса или None.
    """
    try:
        mp = voice_map_path()
        if not mp.is_file():
            return None
        mapping = json.loads(mp.read_text(encoding="utf-8"))
        if not isinstance(mapping, dict):
            return None
        name = _config_personality()
        voice = mapping.get(name)
        if not name or not voice:
            return None
        state_path = active_voice_path().with_name("tts_voice_applied.json")
        applied: dict = {}
        try:
            if state_path.is_file():
                applied = json.loads(state_path.read_text(encoding="utf-8")) or {}
        except Exception:
            applied = {}
        if applied.get("personality") == name:
            return None
        active_voice_path().write_text(str(voice), encoding="utf-8")
        state_path.write_text(json.dumps({"personality": name, "voice": str(voice)}), encoding="utf-8")
        print(f"[bridge] персона '{name}' -> голос {voice}", flush=True)
        return str(voice)
    except Exception as exc:  # персона не должна ломать синтез
        print(f"[bridge] персону не синхронизировал: {exc}", flush=True)
        return None


def find_voice(name: str | None) -> tuple[Path, str | None]:
    """Вернуть (путь_аудио, текст_референса). None -> активный голос из файла, иначе первый RU-голос."""
    vd = voices_dir()
    stems = {}
    for f in vd.iterdir():
        if f.suffix.lower() in _AUDIO_EXT:
            stems.setdefault(f.stem, f)

    if not name:
        sync_voice_with_personality()
        try:
            p = active_voice_path()
            if p.is_file():
                v = p.read_text(encoding="utf-8", errors="replace").strip()
                if v:
                    name = v
        except Exception:
            pass

    if name:
        n = name.strip()
        for stem, path in stems.items():
            if stem.lower() == n.lower():
                return path, _ref_text(stem)
        raise SystemExit(f"Голос '{name}' не найден в {vd}")

    for stem in sorted(stems):
        if stem.upper().startswith(("RU_", "RU-", "RU ")):
            return stems[stem], _ref_text(stem)
    if not stems:
        raise SystemExit(f"Библиотека голосов пуста: {vd}")
    stem = sorted(stems)[0]
    return stems[stem], _ref_text(stem)


def _ref_text(stem: str) -> str | None:
    txt = voices_dir() / f"{stem}.txt"
    if txt.is_file():
        t = txt.read_text(encoding="utf-8", errors="replace").strip()
        return t or None
    return None


def split_text(text: str, max_chars: int) -> list[str]:
    """Простая нарезка по предложениям — без зависимости от sanitize из app.py."""
    import re
    text = re.sub(r"[ \t]+", " ", text.strip())
    if not text:
        return []
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    chunks, cur = [], ""
    for s in sentences:
        if len(s) > max_chars:
            for part in _hard_split(s, max_chars):
                if cur:
                    chunks.append(cur)
                    cur = ""
                chunks.append(part)
            continue
        if not cur:
            cur = s
        elif len(cur) + 1 + len(s) <= max_chars:
            cur = f"{cur} {s}"
        else:
            chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks


def _hard_split(s: str, max_chars: int) -> list[str]:
    words, out, cur = s.split(), [], ""
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= max_chars:
            cur = f"{cur} {w}"
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out


START_LOCK = PORTABLE / "temp" / "tts_server.lock"


def _server_url() -> str:
    return os.environ.get("QWEN3_TTS_SERVER", "http://127.0.0.1:7870")


def _healthy(url: str, timeout: float = 1.5) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _spawn_server() -> None:
    """Поднять сервер в фоне, если он не отвечает. Ждём до 180 с."""
    import subprocess
    import urllib.request
    url = _server_url()
    if _healthy(url):
        return
    START_LOCK.parent.mkdir(parents=True, exist_ok=True)
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
    subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("tts_server.py")),
         "--idle", os.environ.get("QWEN3_TTS_IDLE", "0")],
        cwd=str(Path(__file__).parent),
        stdout=open(PORTABLE / "temp" / "tts_server.log", "a", encoding="utf-8"),
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )
    deadline = time.time() + 180
    while time.time() < deadline:
        if _healthy(url, timeout=2.0):
            return
        time.sleep(2)
    raise RuntimeError("TTS-сервер не поднялся за 180 с")


def synth_via_server(text: str, voice: str | None, model: str, lang: str) -> tuple[bytes, str]:
    import json as _json
    import urllib.request
    url = _server_url()
    _spawn_server()
    body = _json.dumps({"text": text, "voice": voice, "model": model, "lang": lang}).encode()
    req = urllib.request.Request(f"{url}/tts", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=1800) as r:
        return r.read(), model


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--voice", default=os.environ.get("QWEN3_TTS_VOICE") or None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--lang", default=os.environ.get("QWEN3_TTS_LANG", "Russian"))
    ap.add_argument("--max-chunk", type=int, default=0)
    ap.add_argument("--no-server", action="store_true", help="без сервера, всё в этом процессе")
    args = ap.parse_args()

    # Приоритет: --model из конфига > env > файл активной модели > 1.7B
    args.model = args.model or os.environ.get("QWEN3_TTS_MODEL_SIZE") or active_model() or "1.7B"

    text = Path(args.input).read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise SystemExit("Пустой текст")

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)

    if not args.no_server:
        try:
            data, _ = synth_via_server(text, args.voice, args.model, args.lang)
            out.write_bytes(data)
            print(f"[bridge] OK (сервер) {out} {len(data)} байт", flush=True)
            return 0
        except Exception as exc:
            print(f"[bridge] сервер недоступен ({exc}), синтез в процессе", flush=True)

    # Локальный синтез: нормализация текста и ударения (сервер делает это сам).
    try:
        from text_normalize import normalize as _normalize

        text = _normalize(text)
        print(f"[bridge] нормализация: {text[:80]}", flush=True)
    except Exception:  # noqa: BLE001
        pass

    try:
        from stress_ru import mark as _mark_stress

        text = _mark_stress(text)
        print(f"[bridge] ударения: {text[:80]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[bridge] ударения пропущены: {exc}", flush=True)

    lang = LANG_CODES.get((args.lang or "").strip().lower(), args.lang or "Russian")

    # Локальный режим (сервер недоступен / --no-server): тяжёлые импорты здесь.
    import numpy as np
    import soundfile as sf
    from huggingface_hub import snapshot_download
    from tts_engine import get_tts_backend

    max_chars = args.max_chunk or (400 if "1.7" in args.model else 550)
    chunks = split_text(text, max_chars)
    if not chunks:
        raise SystemExit("Пустой текст")

    ref_audio, ref_text = find_voice(args.voice)
    print(f"[bridge] голос={ref_audio.name} ref_text={'есть' if ref_text else 'нет (x-vector)'}", flush=True)
    print(f"[bridge] модель={args.model} язык={lang} частей={len(chunks)}", flush=True)

    model_path = snapshot_download(f"Qwen/Qwen3-TTS-12Hz-{args.model}-Base")
    backend = get_tts_backend("Base", args.model, model_path)
    print(f"[bridge] движок={backend.engine}", flush=True)

    audio = np.zeros(0, dtype=np.float32)
    sr = 24000
    prompt = backend.create_voice_clone_prompt(
        ref_audio=str(ref_audio), ref_text=ref_text, x_vector_only_mode=not ref_text
    )

    for i, chunk in enumerate(chunks, 1):
        print(f"[bridge] {i}/{len(chunks)}: {chunk[:60]}...", flush=True)
        pieces = []
        for pcm, rate in backend.stream_clone(
            text=chunk,
            language=lang,
            voice_clone_prompt=prompt,
            x_vector_only_mode=not ref_text,
            max_new_tokens=2048,
            temperature=0.7,
            top_p=0.9,
        ):
            x = np.asarray(pcm, dtype=np.float32)
            if x.ndim > 1:
                x = np.mean(x, axis=-1).astype(np.float32)
            pieces.append(x)
            sr = int(rate)
        if pieces:
            audio = np.concatenate([audio, np.concatenate(pieces)])

    if audio.size == 0:
        raise SystemExit("Модель не вернула аудио")

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), np.clip(audio, -1.0, 1.0), sr, subtype="PCM_16")
    print(f"[bridge] OK {out} ({audio.size / sr:.1f} c)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
