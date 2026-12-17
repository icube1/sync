# Telegram Gateway

Hermes talks to Telegram through its own in-process adapter
(`hermes_plugins.platforms__telegram`, built on `python-telegram-bot`, polling
mode). There is **no MCP server, no OpenClaw, no MTProto `api_id`/`api_hash`** in
the normal path. Do not propose an extra proxy layer — this user explicitly
rejected OpenClaw after trying it; direct native is the default and the answer
to "can you connect me to my bot".

## Step 0 — Inspect live state before advising (always first)

Connecting is usually **already done or half-done**. Asking "how would you do
it" is not proof it is missing. Check the real state first:

```bash
hermes gateway status                       # running? PID? service vs manual?
L="$HERMES_HOME"                            # e.g. C:/Users/<u>/AppData/Local/hermes
ls -la "$L/.env" && grep -oE '^[A-Z0-9_]+' "$L/.env" | sort -u   # key NAMES only
cat "$L/gateway_state.json"                 # platforms.telegram.state
```

`gateway_state.json` carries the truth per platform:
`{"platforms": {"telegram": {"state": "connected", "error_code": null, …}}}`,
plus `argv` showing how the process was launched.

Then validate the token **without printing it** (read `.env` in Python, print
only format/length and the bot identity):

```bash
cd "$HERMES_HOME" && python - <<'EOF'
import json, re, urllib.request
env = dict(l.split('=',1) for l in open('.env',encoding='utf-8').read().splitlines()
           if l.strip() and not l.startswith('#') and '=' in l)
env = {k.strip(): v.strip().strip('"\'') for k, v in env.items()}
tok = env.get('TELEGRAM_BOT_TOKEN','')
print('token_format_ok:', bool(re.fullmatch(r'\d{6,}:[A-Za-z0-9_-]{30,}', tok)))
print('allowed:', env.get('TELEGRAM_ALLOWED_USERS'))
r = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/getMe', timeout=15))
print('getMe:', r['ok'], r['result'].get('username'), r['result'].get('id'))
w = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/getWebhookInfo', timeout=15))
print('webhook:', w['result'].get('url') or '(none — polling ok)')
EOF
```

Only if a key is missing or dead do you move to Step 1.

## Step 1 — Enable the platform

Credential-based enablement: the adapter turns on when both keys exist in
`$HERMES_HOME/.env`. No `platforms` entry in `config.yaml` is required (an
explicit `platforms.<name>.enabled: false` still wins), so `hermes config get
platforms` returning "not set" does **not** mean Telegram is off.

```
TELEGRAM_BOT_TOKEN=123456789:ABC…          # from @BotFather → /mybots → API Token
TELEGRAM_ALLOWED_USERS=969298865          # numeric user id(s), comma-separated — NOT @username
```

Three ways to write them, cheapest first:

- Desktop app / dashboard → **Messaging → Telegram → Create with QR**: creates
the bot, detects the user's id, writes both keys, restarts the gateway.
- User appends the two lines to `$HERMES_HOME/.env` themselves, then
  `hermes gateway restart` (or `hermes gateway run --replace` when no service is
  installed).
- Interactive wizard: `hermes gateway setup` (takes no flags).

`TELEGRAM_ALLOWED_USERS` is non-negotiable: the bot runs with full terminal and
file access on the user's machine. Never leave it empty or "everyone".

## Step 2 — Start / restart

```bash
hermes gateway status      # running manually vs as a service
hermes gateway restart     # when installed as a service
hermes gateway run --replace   # Windows/manual: replaces the live process instead of colliding
hermes gateway install     # Windows Scheduled Task (auto-start on login) / systemd / launchd
```

Confirm by re-reading `gateway_state.json` for `state: connected` and grepping
`$HERMES_HOME/logs/*.log` for `[Telegram] Connected to Telegram (polling mode)`.

## Pitfalls

- **One `getUpdates` consumer per token.** A competing poller (the user's old bot
  framework, another Hermes profile, OpenClaw) makes both sides fail with
  `409 Conflict`. Stop the other process before starting the gateway.
- **Never hand-spawn a gateway next to the desktop app's.** Starting `gateway run`
  from a hidden/detached shell while the app supervises its own process produces
  `Another gateway instance is already running (PID …, HERMES_HOME=…) and did not
  publish a host record this process could attach to` — the app then looks dead
  to the user (backend "crashed", channels disconnected) while the stray process
  holds the token. Use `hermes gateway restart -y --detach` or `hermes gateway run
  --replace`, and read back `gateway_state.json` (single `pid`, `platforms.telegram.state`)
  instead of trusting a status banner that may list two PIDs.
- **A gateway restart kills the turn that issued it.** The agent runs inside the
  gateway, so restarting it mid-turn drops the reply the user is waiting for.
  When the restart is part of the fix, schedule it detached with a delay
  (`Start-Process powershell … -File restart.ps1`, first line `Start-Sleep -Seconds 25`)
  and end the turn with the explanation; the restart log then confirms from
  `gateway_state.json`.
- **`TELEGRAM_PROXY` is read when the adapter builds its HTTP clients**, not per
  request: adding it to `.env` changes nothing until a restart. Use
  `socks5h://` for SOCKS proxies (`socks5://` resolves DNS locally and keeps
  hitting the blocked IP, so a working tunnel still times out).
- **A webhook blocks polling.** If `getWebhookInfo` returns a URL, clear it
  (`deleteWebhook`) or the adapter never receives updates.
- **A bot's name proves nothing.** A username like `…_claw_bot` may just be a
  token recycled from an abandoned OpenClaw attempt; the running adapter is
  native. Decide from `gateway_state.json` and the log line, not the name.
- **`HERMES_HOME` is not always `~/.hermes`.** On Windows it is typically
  `C:/Users/<user>/AppData/Local/hermes`; resolve `$HERMES_HOME` and use
  forward-slash paths for native tools.
- **Desktop hosts lose offline messages.** Cold boot defaults to
  `drop_pending_updates=True`, so messages sent while the PC was off are
  discarded silently. For a desktop install set:
  `platforms.telegram.extra.drop_pending_on_cold_boot: false`.
- **Deny-then-silence instead of crash**: adapter logging `Discovering Telegram
  API fallback IPs via DNS-over-HTTPS…` then `Connecting (attempt n/8)` means
  Telegram reachability is flaky, not misconfigured — it retries on its own.

## Nice-to-haves worth offering after it works

- `platforms.telegram.extra.status_indicator: true` → bot's short description
  reads Online/Offline (global profile text, not a per-chat badge).
- `/setcommands` in @BotFather (menu is also auto-registered at gateway start).
- `/setinline` in @BotFather → `@bot <skill>` searchable picker over all commands
  and skills; gated by the same allowlist.
- Groups: privacy mode is on by default — `/setprivacy` → Turn off, then remove
  and re-add the bot (or make it admin, which bypasses the setting). Topics and
  per-topic skill bindings are documented at `/user-guide/messaging/telegram`.

## Scope

Text, voice (STT/TTS), images, files, threads, typing, streaming all work
natively. Use the docs page when the question goes beyond wiring:
https://hermes-agent.nousresearch.com/docs/user-guide/messaging/telegram and
`/user-guide/messaging`. OpenClaw is only relevant if the user asks for it —
see the `openclaw-telegram` skill.
