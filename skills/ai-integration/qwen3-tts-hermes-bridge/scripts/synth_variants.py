# coding=utf-8
"""Пробные синтезы напрямую через портативный движок (минуя bridge и сервер).

Зачем: bridge отдаёт один голос/модель за вызов, а для A/B нужны несколько
вариантов ОДНОГО текста. Здесь модель грузится один раз на размер, варианты
пишутся подряд.

    python synth_variants.py --text-file in.txt --out-dir C:/tmp/tests \
        --variant QD_Alisa_Playful:1.7B:0.6 \
        --variant QD_Tease_Soft:1.7B:0.95 \
        --design "breathy young female, close to the mic, slow"

Спека варианта: <голос>:<размер>:<temperature>. Голос берётся из
<portable>/voices/<голос>.wav (+ одноимённый .txt -> ICL-режим, клон точнее).

Зашитые правила, которые легко забыть:
- vendored `qwen_tts` лежит в PORTABLE.parent: без него `from tts_engine import`
  падает с ModuleNotFoundError.
- HF_HOME/TORCH_HOME/XDG_CACHE_HOME/TEMP — в каталоги портативки, иначе модель
  полезет искать кэш в профиль пользователя.
- У открытого `sf.SoundFile` НЕТ сеттера samplerate: собрать чанки в список,
  потом один `sf.write`.
- Загрузка 1.7B + warmup CUDA-графов легко > 3 мин -> запускать в фоне
  (terminal background=true), а не в foreground-таймауте.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

PORTABLE = Path(
    os.environ.get("QWEN3_TTS_PORTABLE")
    or r"C:\Users\USER\Desktop\Qwen3-TTS_portable_rus_installer\Qwen3-TTS_portable_rus\portable"
)

for _var, _val in {
    "HF_HOME": PORTABLE / "models",
    "HUGGINGFACE_HUB_CACHE": PORTABLE / "models",
    "TORCH_HOME": PORTABLE / "models" / "torch",
    "XDG_CACHE_HOME": PORTABLE / "cache",
    "TEMP": PORTABLE / "temp",
    "TMP": PORTABLE / "temp",
    "PYTHONIOENCODING": "utf-8",
    "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
}.items():
    os.environ.setdefault(_var, str(_val))

sys.path.insert(0, str(PORTABLE))
sys.path.insert(0, str(PORTABLE.parent))  # vendored qwen_tts
os.chdir(PORTABLE)

from tts_engine import get_tts_backend  # noqa: E402

MODELS = PORTABLE / "models"
VOICES = PORTABLE / "voices"


def snap(repo: str) -> str:
    base = MODELS / f"models--Qwen--{repo}" / "snapshots"
    return str(sorted(d for d in base.iterdir() if d.is_dir())[-1])


def write_wav(chunks, out: Path) -> None:
    parts, sr = [], 24000
    for pcm, s in chunks:
        sr = int(s)
        parts.append(np.asarray(pcm, dtype=np.float32).reshape(-1))
    audio = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), audio, sr, subtype="PCM_16")
    print(f"[ok] {out} {out.stat().st_size} bytes", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text")
    ap.add_argument("--text-file")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--lang", default="Russian")
    ap.add_argument("--variant", action="append", default=[], help="голос:размер:temperature")
    ap.add_argument("--design", action="append", default=[], help="instruct для VoiceDesign")
    args = ap.parse_args()

    text = args.text or (
        Path(args.text_file).read_text(encoding="utf-8", errors="replace") if args.text_file else ""
    )
    text = (text or "").strip()
    if not text:
        raise SystemExit("Нужен --text или --text-file")

    out_dir = Path(args.out_dir)
    cache: dict[str, object] = {}

    def backend(size: str, kind: str = "Base"):
        key = f"{kind}{size}"
        if key not in cache:
            cache[key] = get_tts_backend(kind, size, snap(f"Qwen3-TTS-12Hz-{size}-{kind}"))
        return cache[key]

    for spec in args.variant:
        voice, size, temp = (spec.split(":") + ["1.7B", "0.7"])[:3]
        ref = VOICES / f"{voice}.wav"
        if not ref.is_file():
            print(f"[skip] нет голоса {ref.name}", flush=True)
            continue
        txt = VOICES / f"{voice}.txt"
        ref_text = txt.read_text(encoding="utf-8", errors="replace").strip() if txt.is_file() else None
        print(f"[go] {voice} {size} T={temp} icl={bool(ref_text)}", flush=True)
        be = backend(size)
        write_wav(
            be.stream_clone(
                text, args.lang,
                ref_audio=str(ref), ref_text=ref_text, x_vector_only_mode=not ref_text,
                temperature=float(temp), top_p=0.95,
            ),
            out_dir / f"{voice}-{size}-T{temp}.wav",
        )

    for i, instruct in enumerate(args.design, 1):
        print(f"[go] design #{i}: {instruct[:60]}", flush=True)
        be = backend("1.7B", "VoiceDesign")
        out = out_dir / f"design-{i}.wav"
        write_wav(be.stream_design(text, args.lang, instruct, temperature=0.7), out)
        out.with_suffix(".txt").write_text(text, encoding="utf-8")

    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
