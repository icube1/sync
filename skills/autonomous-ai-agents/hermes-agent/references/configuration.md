# Configuration, Toolsets & Voice

Edit with `hermes config edit` or `hermes config set section.key value`.
Full reference: https://hermes-agent.nousresearch.com/docs/user-guide/configuration

### Config Sections (most-used keys)

| Section | Key options |
|---------|-------------|
| `model` | `default`, `provider`, `base_url`, `api_key`, `context_length`, `aliases` |
| `agent` | `max_turns` (90), `tool_use_enforcement`, `service_tier`, `verify_on_stop` |
| `terminal` | `backend` (local/docker/ssh/modal/daytona/singularity), `cwd`, `timeout` (180) |
| `compression` | `enabled`, `threshold` (0.50), `target_ratio` (0.20) |
| `display` | `skin`, `interface` (cli/tui), `language`, `show_reasoning`, `show_cost`, `pet` |
| `approvals` | `mode` (smart/manual/off), `timeout`, `cron_mode` |
| `stt` | `enabled`, `provider` (local/groq/openai/mistral/elevenlabs/deepinfra) |
| `tts` | `provider` (edge/elevenlabs/openai/minimax/mistral/neutts/gemini/piper/kittentts/deepinfra/xai) |
| `memory` | `memory_enabled`, `user_profile_enabled`, `provider`, `write_approval` |
| `security` | `redact_secrets`, `website_blocklist` |
| `delegation` | `model`, `provider`, `max_concurrent_children`, `max_iterations` (50), `max_spawn_depth` |
| `checkpoints` | `enabled`, `max_snapshots` (50) |
| `curator` | `enabled`, `consolidate` (false, opt-in aux-model consolidation), `interval_hours`, `stale_after_days` |

`hermes config check` reports sections missing from an older config.

### Toolsets

Enable/disable via `hermes tools` (interactive) or `hermes tools enable/disable NAME`.
Full enumeration: `TOOLSETS` dict in `toolsets.py` (`_HERMES_CORE_TOOLS` is the default bundle most platforms inherit).

| Toolset | What it provides |
|---------|-----------------|
| `web` / `search` | Web search + extraction / search-only subset |
| `browser` | Browser automation (Browserbase, Camofox, or local Chromium) |
| `terminal` | Shell commands and process management |
| `file` | File read/write/search/patch |
| `code_execution` | Sandboxed Python execution |
| `coding` | Code-editing helpers (LSP-backed) |
| `computer_use` | Desktop GUI control (cua-driver) |
| `vision` | Image analysis |
| `image_gen` | Image generation and image-to-image editing |
| `video` / `video_gen` | Video analysis / video generation |
| `x_search` | X (Twitter) search (X OAuth or API key) |
| `tts` | Text-to-speech |
| `skills` | Skill browsing and management |
| `memory` | Persistent cross-session memory |
| `session_search` | Search past conversations |
| `context_engine` | Pluggable context-engine hooks |
| `project` | Named multi-folder workspace tools |
| `delegation` | Subagent task delegation |
| `cronjob` | Scheduled task management |
| `clarify` | Ask user clarifying questions |
| `todo` | In-session task planning |
| `kanban` | Multi-agent work-queue tools (gated to workers) |
| `debugging` | Extra introspection tools (off by default) |
| `safe` | Minimal low-risk toolset for locked-down sessions |
| `discord`, `discord_admin`, `feishu_doc`, `feishu_drive`, `yuanbao` | Service integrations (gated on their credentials). `homeassistant` (`ha_*` tools) and `spotify` (`spotify_*` tools) are not built in: they come from the `homeassistant` / `spotify` catalog plugins (`hermes plugins install <name>`) |

Tool changes take effect on `/reset` (new session) — never mid-conversation, to preserve prompt caching.

## Voice

### STT (Voice → Text)

Voice messages from messaging platforms are auto-transcribed.

```yaml
stt:
  enabled: true
  provider: local   # local (faster-whisper, free) | groq | openai | mistral | elevenlabs | deepinfra
  local:
    model: base     # tiny, base, small, medium, large-v3, turbo
```

Auto-detect priority: local faster-whisper (`python -c "import pm; pm.sync_venv(['stt-whisper'], explicit=True)"`) → Groq (`GROQ_API_KEY`, free tier) → OpenAI (`VOICE_TOOLS_OPENAI_KEY`) → Mistral Voxtral (`MISTRAL_API_KEY`).

### TTS (Text → Voice)

| Provider | Env var | Free? |
|----------|---------|-------|
| Edge TTS (default) | None | Yes |
| ElevenLabs | `ELEVENLABS_API_KEY` | Free tier |
| OpenAI | `VOICE_TOOLS_OPENAI_KEY` | Paid |
| MiniMax | `MINIMAX_API_KEY` | Paid |
| Mistral | `MISTRAL_API_KEY` | Paid |
| Gemini | `GOOGLE_API_KEY` | Free tier |
| NeuTTS / Piper / KittenTTS (local) | None | Free |

Voice commands: `/voice on` (voice-to-voice), `/voice tts` (always voice), `/voice off`.

### Custom / local TTS backend: `type: command` (the supported path)

A local model behind a Gradio UI is NOT OpenAI-compatible, so pointing
`tts.provider: openai` + `base_url: http://127.0.0.1:7860` at it is a dead end.
Hermes has a first-class route: a **command provider**. Hermes writes the text to
a temp file, shells out a template with quote-aware placeholders, and expects a
non-empty audio file back. No wrapper server, no plugin, no code changes.

```yaml
tts:
  provider: qwen3                 # any name not reserved by a builtin
  providers:
    qwen3:
      type: command
      command: C:/path/to/python.exe C:/path/to/bridge_tts.py --input {input_path} --output {output_path}
      output_format: wav          # mp3 wav ogg flac m4a aac amr opus (path suffix wins)
      timeout: 600                # IDLE timeout: resets whenever the child prints output
      voice_compatible: true      # opt in -> gateway converts to Opus (Telegram voice bubble)
      max_text_length: 20000      # Hermes truncates text before the call
```

Placeholders: `{input_path}` / `{text_path}` (UTF-8 file holding the text — read
the FILE, never expect text in argv), `{output_path}` (parent dirs pre-created,
existing file deleted first), `{format}`, `{voice}`, `{model}`, `{speed}` (all
three come from the provider config block). Unknown keys are ignored.

Rules that bite:
- **`hermes config set` rejects nested provider keys**: `tts.providers.<name>`
  fails with "is not a recognized config key". Pass `--force`:
  `hermes config set tts.providers.qwen3 '{"type":"command","command":"..."}' --force`
  then `hermes config set tts.provider qwen3`.
- **Builtin names always win** — `edge, elevenlabs, openai, minimax, xai,
  mistral, gemini, neutts, kittentts, piper, deepinfra` cannot be shadowed by a
  `providers` entry; pick a distinct name.
- **Exit 0 with no file = failure** ("produced no output at ..."). Make the
  script's last action the `sf.write`, and let exceptions exit non-zero.
- **`timeout` is idle-based, not total** — a slow-but-chatty job survives; give
  real headroom (600s) for GPU synthesis.
- **Verify through `text_to_speech`, not by running the command by hand** — the
  tool call proves placeholder rendering, format conversion and platform
  delivery all work.

### Bridging a project that must keep working as-is

When the user already uses the project interactively (a Gradio app they read
long texts with), never edit its `app.py`, launcher, or bundled environment.
Write a standalone CLI bridge in its OWN folder that does
`sys.path.insert(0, <project>/portable)` and imports the project's engine
modules, then call that CLI from the provider template. Replicate the
launcher's cache isolation in the bridge before importing torch/HF
(`HF_HOME`, `HUGGINGFACE_HUB_CACHE`, `TORCH_HOME`, `TEMP`/`TMP` → the project's
own dirs) so the bridge reuses downloaded weights instead of re-fetching them or
littering the user profile. Starter: `templates/command-tts-bridge.py`.

- Chunk long text in the bridge and build an expensive clone/voice prompt ONCE
  per process — rebuilding it per chunk adds minutes to long reads.
- Voice-clone backends take `ref_audio` + `ref_text`; when no reference
transcript exists, pass `x_vector_only_mode=True` instead of an empty string.
- Announce the change as additive and say what was NOT touched — users with a
  working pipeline are scared of a rewrite, and rightly so.

**Pitfall**: Gradio's event dispatch is Python-only. There is no
`/v1/audio/speech` to curl — don't probe endpoints on a Gradio port; go straight
for a command provider or direct import.

**Pitfall**: Port conflicts are silent. Check `netstat -an | findstr "LISTENING"
| findstr "7860"` before assuming a local server is reachable at all.