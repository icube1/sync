---
name: local-ai-infra
description: "Run local AI models and integrate them with Hermes Agent."
version: 1.0.0
author: Hermes Agent + User
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [local-models, tts, stt, gradio, fastapi, ollama, llama-cpp, integration]
    related_skills: [hermes-agent]
---

# Local AI Infrastructure

Use when you need to run AI models locally and connect them to Hermes Agent for synthesis, transcription, or inference.

## Core Patterns

### 1. Gradio Servers (Qwen3-TTS, Ollama WebUI)

Gradio apps run a Python-only event dispatcher. Standard HTTP APIs don't work.

**Launch**:
```bash
cd path/to/model
python app.py  # or run.bat on Windows
```

**Verify**:
```bash
netstat -an | findstr "LISTENING" | findstr "7860"
```

**Hermes Integration**:
```yaml
tts:
  provider: openai
  openai:
    model: "local-tts"
    base_url: "http://127.0.0.1:7860"
    voice: "alloy"  # ignored by Gradio; required by Hermes schema
```

**Pitfall**: Gradio's `/api/` endpoints return 404. Use direct Python import or a wrapper proxy.

**Pitfall**: Port conflicts are silent. If 7860 is busy, Hermes will timeout; check with netstat first.

### 2. FastAPI/Flask Wrappers

Create a thin HTTP layer that forwards Hermes-compatible requests to the local model.

```python
from fastapi import FastAPI
import requests

app = FastAPI()

@app.post("/v1/audio/speech")
async def tts(text: str):
    return requests.post("http://127.0.0.1:7860/generate", json={"text": text})
```

Run with:
```bash
uvicorn app:app --host 127.0.0.1 --port 11434
```

Hermes config:
```yaml
tts:
  provider: openai
  openai:
    model: "local-tts"
    base_url: "http://127.0.0.1:11434/v1/audio/speech"
    voice: "alloy"
```

### 3. Direct Python Integration

When the local model has a Python SDK, call it from `execute_code` tool calls.

```python
import sys
sys.path.insert(0, '/path/to/model')
from qwen_tts import Qwen3TTSModel

model = Qwen3TTSModel.load_model('VoiceDesign', '1.7B')
wav, sr = model.generate(text='Hello world')
```

**Pitfall**: Never import the model directly in the main Hermes session (blocks streaming). Use `execute_code` for isolated calls.

### 4. Ollama (Llama.cpp backend)

```bash
ollama run qwen3-tts
```

**Hermes Integration**:
```yaml
tts:
  provider: openai
  openai:
    model: "qwen3-tts"
    base_url: "http://127.0.0.1:11434"
    voice: "alloy"
```

### 5. llama.cpp Direct API

```bash
./llama-server -m model.gguf -c 2048 -port 8080
```

## Workflow Checklist

1. **Start local model** → Verify port with netstat
2. **Set Hermes provider** → Use `openai` wrapper for any HTTP endpoint
3. **Set base_url** → Match local server (127.0.0.1:PORT)
4. **Set placeholder key** → `"dummy"` or any string (required by schema)
5. **Test with short text** → Verify audio plays before full setup

## Dependency Quick-Start

```bash
pip install faster-qwen3-tts transformers accelerate einops onnxruntime \
         librosa soundfile torchaudio gradio huggingface_hub

# For Gradio servers
pip install uvicorn
```

**Pitfall**: Missing librosa/soundfile → Python import fails silently. Check with:
```bash
python -c "import librosa, soundfile; print('OK')"
```

## File Layout Reference

```
/path/to/model/
├── app.py           # Gradio/FastAPI entrypoint
├── run.bat          # Windows launcher
├── requirements.txt # Python dependencies
├── hermes_adapter.py # Optional: Hermes-specific wrapper
├── output/          # Generated audio files
└── models/          # Downloaded model weights
```

## Common Issues

| Symptom | Cause | Fix |
|---------|-------|-----|
| 404 on API calls | Gradio event dispatch, not HTTP | Use Python import or wrapper |
| Timeout/Hang | Port conflict or model loading | Check netstat, wait for startup |
| No audio output | Wrong model_size or voice_type | Verify against model docs |
| "Module not found" | PYTHONPATH not set | Use `sys.path.insert(0, '..')` in code |

## Pitfall Summary

- **Gradio ≠ HTTP API** — it's a Python event system. No standard curl works.
- **Port conflicts are silent** — verify with netstat before trusting Hermes.
- **Hermes requires a provider key** — set `"dummy"` to satisfy the schema; it's ignored by local servers.
- **Direct Python import is safest** — bypass HTTP entirely for Gradio apps.
- **Never leave API key blank** — Hermes rejects empty strings; always provide placeholder.