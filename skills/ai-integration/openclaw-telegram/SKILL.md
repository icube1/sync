---
name: openclaw-telegram
description: "Connect Hermes to OpenClaw via MCP for Telegram messaging."
version: 1.0.0
author: Hermes Agent + User
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [openclaw, mcp, telegram, messaging, gateway]
    related_skills: [hermes-agent, local-ai-infra]
---

# OpenClaw Telegram Integration

Connect Hermes Agent to OpenClaw for Telegram messaging via MCP (Model Context Protocol).

## Prerequisites

1. **OpenClaw installed** (`pip install openclaw`)
2. **Gateway configured** in `~/.openclaw/openclaw.json`
3. **Gateway token** saved to `~/.openclaw/gateway.token`
4. **Telegram bot token** configured in OpenClaw (`channels.telegram.botToken`)

## Setup Workflow

### Step 1: Configure Gateway Token

Extract the token from `~/.openclaw/openclaw.json` and save to token file:

```bash
cp ~/.openclaw/openclaw.json ~/.openclaw/openclaw.json.bak
# Extract token (grep line 48 in example)
echo "<TOKEN_FROM_JSON>" > ~/.openclaw/gateway.token
```

**Pitfall**: Never commit `gateway.token` to version control — it contains secrets.

### Step 2: Start OpenClaw MCP Server

Run OpenClaw as a background MCP server:

```bash
openclaw mcp serve --token-file ~/.openclaw/gateway.token --claude-channel-mode off
```

**Pitfall**: Without `--background` flag, the process exits immediately. Use `--background` for long-running sessions.

### Step 3: Add MCP Server to Hermes

Edit `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  openclaw:
    command: "openclaw"
    args:
      - mcp
      - serve
      - --token-file
      - ~/.openclaw/gateway.token
      - --claude-channel-mode
      - off
    type: stdio
```

**Pitfall**: Using HTTP transport (`url: "http://..."`) won't work for local OpenClaw — must use stdio with command/args.

### Step 4: Restart Hermes

Reload or restart Hermes for MCP server to take effect:

```bash
hermes reload-mcp  # or restart the desktop app
```

## Available Tools

Once connected, Hermes gains access to:

| Tool | Description |
|------|-------------|
| `messages_send` | Send text messages via Telegram (requires existing conversation route) |
| `conversations_list` | List recent Telegram conversations with route metadata |
| `messages_read` | Read transcript history for a conversation (limit: 20-200 messages) |
| `attachments_fetch` | Extract media metadata from messages (url, contentType, fileName, dimensions) |
| `events_poll` | Read queued live events since cursor |
| `events_wait` | Long-poll for new events (default 30s timeout) |
| `permissions_list_open` | List pending exec/plugin approval requests |
| `permissions_respond` | Resolve approval requests (allow-once, allow-always, deny) |

## Messaging Through Telegram

To send messages, Hermes uses the same Telegram route stored in OpenClaw:

```python
from hermes_tools import tool_call

# Send message via MCP tool
result = tool_call(name="messages_send", arguments={
    "message": "Hello from Hermes",
    "conversation_id": "<SESSION_KEY_FROM_CONVERSATIONS_LIST>"
})
```

**Pitfall**: `messages_send` only sends text, not images or files — use OpenClaw's native Telegram integration for media.

## Alternative: OpenClaw Bridge

For delegated task execution (Hermes thinks, OpenClaw acts), use the Bridge pattern:

```yaml
mcp_servers:
  openclaw-bridge:
    command: "python"
    args:
      - -m
      - bridge_server
    type: stdio
```

Run with:
```bash
pip install mcp fastapi uvicorn
python bridge_server.py
```

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| No conversations listed | Gateway session missing route metadata | Check `~/.openclaw/agents/telegram/` for active sessions |
| MCP connection timeout | Gateway not running or token invalid | Verify gateway with `netstat -an \| findstr 18789` |
| Messages not sending | Missing conversation route | Create channel binding: `bindings: [{agentId: "main", match: {accountId: "default", channel: "telegram"}}]` |
| Claude notifications missing | Wrong transport type | Use `type: stdio`, not `url: "http://..."` |

## File Layout

```
~/.openclaw/
├── openclaw.json           # Main config (botToken, gateway settings)
├── gateway.token           # Gateway token (never commit!)
├── agents/telegram/        # Active sessions
└── logs/                   # Gateway logs

~/.hermes/
├── config.yaml            # MCP server config
├── sessions/              # Hermes session data
└── logs/                  # Hermes logs

~/.hermes/skills/
└── openclaw-telegram/     # This skill (loaded on-demand)
```

## When to Use This Pattern

**Only when the user explicitly asks for OpenClaw** (they run it already and want
Hermes attached to its channels/approvals). Plain "connect me to my Telegram bot"
is NOT this skill — Hermes has its own in-process Telegram adapter that needs
nothing but `TELEGRAM_BOT_TOKEN` + `TELEGRAM_ALLOWED_USERS` in `$HERMES_HOME/.env`;
see `hermes-agent` → `references/telegram-gateway.md`. This user tried OpenClaw
telegram and rejected the extra layer, so default to native and treat an OpenClaw
proposal as a regression.

- ✅ The user already runs OpenClaw and wants Hermes to reuse its channels
- ✅ Want unified conversation history across OpenClaw channels
- ✅ Need OpenClaw's exec/plugin approval queue (`permissions_*`)
- ✅ Want real-time event delivery via `events_wait`

## When NOT to Use

- ❌ **Plain Telegram messaging** — use the native gateway (`hermes-agent` → `references/telegram-gateway.md`); this skill adds a process, a token file, and an MCP hop for nothing
- ❌ User wants attachments/voice — native gateway handles files, images, voice natively
- ❌ Just need simple HTTP API calls — use direct HTTP requests
- ❌ Need to run OpenClaw tasks (not just messaging) — use Bridge pattern
