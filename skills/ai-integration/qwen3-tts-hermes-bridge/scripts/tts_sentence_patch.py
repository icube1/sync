# coding=utf-8
"""Патч десктопа Hermes: по-фразовая озвучка вместо одного POST на весь ответ.

Зачем: автоозвучка (`use-auto-speak-replies.ts`) ждёт, пока ответ допишется, и
отдаёт весь текст в `playSpeechText` → WS-релей для `type: command` провайдеров
молча падает → фолбэк POST /api/audio/speak с полным текстом. Итог: первый звук
через 50–100 секунд. Патч добавляет в `voice-playback.ts` фолбэк, который режет
текст на предложения и озвучивает их по одному (следующее синтезируется, пока
играет текущее).

Использование (запускать ИЗ ЭТОЙ ПАПКИ, когда Hermes закрыт):
    python tts_sentence_patch.py status    # что сейчас: патч в исходниках / в сборке
    python tts_sentence_patch.py apply     # наложить патч на исходники (идемпотентно)
    python tts_sentence_patch.py revert    # откатить исходники
    python tts_sentence_patch.py build     # npm run pack: пересобрать приложение
    python tts_sentence_patch.py verify    # есть ли патч в собранном бандле
    python tts_sentence_patch.py all       # apply + build + verify

После обновления Hermes исходники перетираются — повторить `apply` + `build`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

DESKTOP = Path(r"C:/Users/USER/AppData/Local/hermes/hermes-agent/apps/desktop")
SOURCE = DESKTOP / "src" / "lib" / "voice-playback.ts"
BUNDLE_DIR = DESKTOP / "release" / "win-unpacked" / "resources"

MARKER = "hermes-tts-sentence-patch"
RUNTIME_MARKER = "__hermesTtsSentencePatch"  # переживает минификацию, в отличие от комментария
BEGIN = f"// ---- {MARKER}: BEGIN (per-sentence relay playback) ----"
END = f"// ---- {MARKER}: END ----"
ANCHOR = "export async function playSpeechText("
FALLBACK_OLD = "    const played = await playSpeechDataUrl(speakableText, options, isCurrent)"
FALLBACK_NEW = (
    f"    // {MARKER}: по-фразовая озвучка вместо одного POST на весь ответ\n"
    "    const sentencePlayed = await openRelaySentenceSpeechSession(speakableText, options, isCurrent)\n"
    "    const played = sentencePlayed || (await playSpeechDataUrl(speakableText, options, isCurrent))"
)

PATCH_BLOCK = f"""{BEGIN}
// Автоозвучка иначе ждёт весь ответ и POST-ит его целиком. Здесь текст режется
// на предложения, каждое озвучивается отдельным запросом, а следующее
// синтезируется, пока играет текущее. Первый звук — через одну фразу.
async function openRelaySentenceSpeechSession(
  speakableText: string,
  options: VoicePlaybackOptions,
  isCurrent: () => boolean
): Promise<boolean> {{
  // Маркер для `verify`: строка переживает минификацию (комментарии — нет).
  ;(window as unknown as Record<string, string>).{RUNTIME_MARKER} = 'per-sentence/1'

  const sentences = cutSentences(speakableText, true, 20).sentences.filter(s => s.trim())

  if (sentences.length === 0) {{
    return false
  }}

  let started = false
  let barged = false

  const markBarged = () => {{
    barged = true
  }}

  liveStops.add(markBarged)

  const synthAt = (index: number) =>
    index < sentences.length
      ? speakText(sentences[index], options).catch(() => null)
      : Promise.resolve(null)

  try {{
    let pending = synthAt(0)

    for (let index = 0; index < sentences.length; index += 1) {{
      const response = await pending
      const next = synthAt(index + 1)

      if (barged || !isCurrent() || !response?.data_url) {{
        void next

        return started
      }}

      const audio = new Audio(response.data_url)

      currentAudio = audio
      started = true
      setVoicePlaybackState(currentState('speaking', options, audio))

      await new Promise<void>(resolve => {{
        let stall: number | null = null

        const finish = () => {{
          if (stall !== null) {{
            window.clearTimeout(stall)
            stall = null
          }}

          audio.removeEventListener('ended', finish)
          audio.removeEventListener('error', finish)
          audio.removeEventListener('timeupdate', rearm)
          liveStops.delete(cut)
          resolve()
        }}

        const cut = () => {{
          audio.pause()
          audio.src = ''
          finish()
        }}

        const rearm = () => {{
          if (stall !== null) {{
            window.clearTimeout(stall)
          }}

          stall = window.setTimeout(finish, PLAYBACK_STALL_MS)
        }}

        audio.addEventListener('ended', finish, {{ once: true }})
        audio.addEventListener('error', finish, {{ once: true }})
        audio.addEventListener('timeupdate', rearm)
        liveStops.add(cut)
        rearm()
        void audio.play().catch(finish)
      }})

      pending = next

      if (barged || !isCurrent()) {{
        return started
      }}
    }}

    return started
  }} finally {{
    liveStops.delete(markBarged)
    currentAudio = null
  }}
}}
{END}"""


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def source_patched(text: str) -> bool:
    return BEGIN in text and END in text and MARKER in text and FALLBACK_NEW.splitlines()[0] in text


def bundle_has_patch() -> bool | None:
    """Есть ли рантайм-маркер в собранном renderer-бандле (None — сборки нет)."""
    if not BUNDLE_DIR.is_dir():
        return None
    needle = RUNTIME_MARKER.encode()
    for js in sorted(BUNDLE_DIR.rglob("*.js")):
        try:
            if js.is_file() and needle in js.read_bytes():
                return True
        except OSError:
            continue
    return False


def cmd_status() -> int:
    if not SOURCE.is_file():
        print(f"✗ не нашёл {SOURCE}")
        return 1
    text = _read(SOURCE)

    print(f"исходник: {SOURCE}")
    print(f"  патч: {'есть' if source_patched(text) else 'НЕТ'}")
    print(f"  якорь вставки: {'ок' if ANCHOR in text else 'не найден (файл переписали?)'}")
    if FALLBACK_OLD in text:
        print("  фолбэк-строка: оригинальная (патч не применён)")
    elif FALLBACK_NEW.splitlines()[0] in text:
        print("  фолбэк-строка: пропатчена")
    else:
        print("  фолбэк-строка: не распознана (другая версия Hermes)")

    in_bundle = bundle_has_patch()
    print(f"сборка: {'содержит патч' if in_bundle else ('без патча' if in_bundle is False else 'не найдена')}")
    return 0


def cmd_apply() -> int:
    text = _read(SOURCE)

    if source_patched(text):
        print("✓ патч уже наложен — ничего не делаю")
        return 0
    if ANCHOR not in text:
        print(f"✗ не нашёл якорь `{ANCHOR}` — версия файла другая, патч не наложен")
        return 2
    if FALLBACK_OLD not in text:
        print("✗ не нашёл строку фолбэка — версия файла другая, патч не наложен")
        return 2

    text = text.replace(ANCHOR, PATCH_BLOCK + "\n\n" + ANCHOR, 1)
    text = text.replace(FALLBACK_OLD, FALLBACK_NEW, 1)

    if not source_patched(text):
        print("✗ после правки маркеры не на месте — отмена")
        return 3

    backup = SOURCE.with_suffix(".ts.bak-tts-patch")
    if not backup.exists():
        shutil.copy2(SOURCE, backup)
        print(f"бэкап: {backup.name}")

    _write(SOURCE, text)
    print("✓ патч наложен на исходник")
    return 0


def cmd_revert() -> int:
    text = _read(SOURCE)

    if BEGIN not in text:
        print("патча в исходнике нет — нечего откатывать")
        return 0

    start = text.index(BEGIN)
    end = text.index(END) + len(END)
    text = text[:start] + text[end:]
    text = text.replace(FALLBACK_NEW, FALLBACK_OLD, 1)
    text = text.replace("\n\n\n\n", "\n\n")
    _write(SOURCE, text)
    print("✓ патч снят с исходника (сборка всё ещё старая — нужен build)")
    return 0


def hermes_running() -> bool:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process -Name electron,hermes,'Hermes' -ErrorAction SilentlyContinue | "
             "Select-Object -First 1 -ExpandProperty Id"],
            capture_output=True, text=True, timeout=30,
        )
        return bool(out.stdout.strip())
    except Exception:
        return False


def cmd_build(force: bool = False) -> int:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        print("✗ npm не найден в PATH")
        return 1
    if hermes_running() and not force:
        print("✗ Hermes запущен — файлы приложения заняты. Закрой Hermes и повтори,")
        print("  либо запусти с --force (тогда сборка может упасть на блокировке)")
        return 4

    print("собираю (npm run pack) — это несколько минут…")
    result = subprocess.run([npm, "run", "pack"], cwd=str(DESKTOP))
    if result.returncode != 0:
        print(f"✗ сборка упала с кодом {result.returncode}")
        return result.returncode
    print("✓ собрано")
    cmd_verify()
    return 0


def cmd_verify() -> int:
    in_bundle = bundle_has_patch()
    if in_bundle:
        print("✓ в собранном бандле патч есть")
        return 0
    print("✗ в собранном бандле патча нет" if in_bundle is False else "✗ сборка не найдена")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Патч по-фразовой озвучки для десктопа Hermes")
    ap.add_argument("command", choices=["status", "apply", "revert", "build", "verify", "all"])
    ap.add_argument("--force", action="store_true", help="собирать даже если Hermes запущен")
    args = ap.parse_args()

    if not (DESKTOP / "package.json").is_file():
        print(f"✗ не нашёл проект десктопа: {DESKTOP}")
        return 1

    if args.command == "status":
        return cmd_status()
    if args.command == "apply":
        return cmd_apply()
    if args.command == "revert":
        return cmd_revert()
    if args.command == "build":
        return cmd_build(args.force)
    if args.command == "verify":
        return cmd_verify()

    rc = cmd_apply()
    if rc != 0:
        return rc
    return cmd_build(args.force)


if __name__ == "__main__":
    sys.exit(main())
