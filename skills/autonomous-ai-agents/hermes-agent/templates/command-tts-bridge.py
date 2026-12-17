# coding=utf-8
"""Template: Hermes `tts.providers.<name>: {type: command}` bridge.

Contract (tools/tts_command_provider.py): Hermes runs the configured template,
substituting shell-quoted placeholders, with the reply text already written to
{input_path} as UTF-8. The command MUST leave a non-empty audio file at
{output_path} and exit 0; any exception must exit non-zero.

Usage in config.yaml:
  tts:
    provider: mycpp
    providers:
      mycpp:
        type: command
        command: C:/path/to/python.exe C:/path/to/bridge_tts.py --input {input_path} --output {output_path}
        output_format: wav
        timeout: 600
        voice_compatible: true

Copy this file NEXT TO nothing — keep it in its own folder so the project it
imports is never modified.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# --- 1. point at the existing project (override with an env var) ------------
PROJECT = Path(os.environ.get("TTS_PROJECT_DIR") or r"C:\path\to\project\portable").resolve()

# --- 2. replicate the launcher's cache isolation BEFORE importing torch ----
for var, sub in (("HF_HOME", "models"), ("HUGGINGFACE_HUB_CACHE", "models"),
                 ("TORCH_HOME", "models/torch"), ("XDG_CACHE_HOME", "cache"),
                 ("TEMP", "temp"), ("TMP", "temp")):
    os.environ.setdefault(var, str(PROJECT / sub))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUNBUFFERED", "1")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT.parent))  # vendored libs, if any

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402


# --- 3. chunking: the model degrades on very long inputs -------------------
def split_text(text: str, max_chars: int) -> list[str]:
    import re
    text = re.sub(r"[ \t]+", " ", text.strip())
    if not text:
        return []
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    chunks, cur = [], ""
    for s in sentences:
        while len(s) > max_chars:            # hard-wrap an oversized sentence
            cut = s.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(s[:cut])
            s = s[cut:].lstrip()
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


def build_backend(model_size: str):
    """Import the project's engine lazily; adapt to whatever it exposes."""
    from huggingface_hub import snapshot_download
    from tts_engine import get_tts_backend  # project module

    path = snapshot_download(f"ORG/Model-{model_size}")
    return get_tts_backend("Base", model_size, path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--model", default=os.environ.get("TTS_MODEL_SIZE", "1.7B"))
    ap.add_argument("--max-chunk", type=int, default=400)
    args = ap.parse_args()

    text = Path(args.input).read_text(encoding="utf-8", errors="replace")
    chunks = split_text(text, args.max_chunk)
    if not chunks:
        raise SystemExit("empty input text")

    backend = build_backend(args.model)

    # Build the expensive voice prompt ONCE, not per chunk.
    prompt = None  # e.g. backend.create_voice_clone_prompt(ref_audio=..., ref_text=...)

    audio = np.zeros(0, dtype=np.float32)
    sr = 24000
    for i, chunk in enumerate(chunks, 1):
        print(f"[bridge] {i}/{len(chunks)}", flush=True)  # output resets the idle timeout
        pieces = []
        for pcm, rate in backend.stream_clone(
            text=chunk, language="Russian", voice_clone_prompt=prompt,
            x_vector_only_mode=True,
        ):
            x = np.asarray(pcm, dtype=np.float32)
            pieces.append(np.mean(x, axis=-1) if x.ndim > 1 else x)
            sr = int(rate)
        if pieces:
            audio = np.concatenate([audio, np.concatenate(pieces)])

    if audio.size == 0:
        raise SystemExit("model returned no audio")

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), np.clip(audio, -1.0, 1.0), sr, subtype="PCM_16")
    print(f"[bridge] OK {audio.size / sr:.1f}s -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
