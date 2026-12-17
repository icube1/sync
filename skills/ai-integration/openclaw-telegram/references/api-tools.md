# OpenClaw MCP API Tools

Detailed reference for OpenClaw MCP server tools available through Hermes.

## Standard Tools

### conversations_list

Lists recent session-backed conversations with route metadata.

**Parameters:**
- `limit` (max 500): Max conversations to return
- `search`: Filter by conversation name/title
- `channel`: Filter by channel (e.g., "telegram")
- `includeDerivedTitles`: Include derived titles
- `includeLastMessage`: Include last message preview

**Return:** List of conversation objects with `session_key`, `title`, `channel`, `last_message`

**Example:**
```yaml
call:
  name: conversations_list
  arguments:
    channel: "telegram"
    limit: 10
```

### conversation_get

Get details for one conversation by session_key.

**Parameters:**
- `session_key` (required): Conversation identifier

**Return:** Full conversation metadata including route (channel, recipient, account_id, thread_id)

### messages_read

Read transcript history for a conversation.

**Parameters:**
- `session_key` (required): Conversation identifier
- `limit` (default 20, max 200): Messages to read
- `after_cursor`: Resume reading from cursor (for large histories)

**Return:** Array of message objects with `role` (user/assistant), `content`, `timestamp`

### attachments_fetch

Extract media metadata from messages.

**Parameters:**
- `message_id` (required): Message identifier

**Return:** Media metadata including `url`, `contentType`, `kind`, `fileName`, dimensions, duration

**Example output:**
```json
{
  "type": "openclaw_media",
  "media": {
    "url": "https://t.me/image.jpg",
    "contentType": "image/jpeg",
    "kind": "image",
    "fileName": "screenshot.png",
    "dimensions": {"width": 1920, "height": 1080}
  }
}
```

### messages_send

Send text messages through the stored Telegram route.

**Parameters:**
- `conversation_id` (required): Session key
- `message` (required): Text to send

**Limitation**: Only supports text — no images or files.

**Example:**
```yaml
call:
  name: messages_send
  arguments:
    conversation_id: "<SESSION_KEY>"
    message: "Hello from Hermes"
```

### events_poll

Read live events queue from cursor.

**Parameters:**
- `after_cursor` (required): Numeric cursor to resume from
- `limit` (max 200): Events to read

**Return:** Array of event objects with `type`, `timestamp`, `payload`

### events_wait

Long-poll for new events.

**Parameters:**
- `timeout` (default 30s, max 300s): Wait time
- `after_cursor` (required): Starting cursor

**Return:** Array of new events or gap metadata if no new events

## Approval Tools

### permissions_list_open

List pending approval requests observed since bridge connected.

**Return:** Array of approval objects with `type`, `id`, `requested_at`

**Approval types:**
- `exec_approval_requested`: Executable execution approval
- `plugin_approval_requested`: Plugin installation approval
- `claude_permission_request`: Claude channel permission

### permissions_respond

Resolve a pending approval.

**Parameters:**
- `id` (required): 5-character approval ID (without "l")
- `action` (required): `allow-once`, `allow-always`, or `deny`

**Example:**
```yaml
call:
  name: permissions_respond
  arguments:
    id: "XXXXX"
    action: "allow-always"
```

## Important Notes

- **Live-only queue**: Events queue is in-memory; starts when bridge connects
- **No history replay**: `events_poll` and `events_wait` don't read old Gateway history
- **Route dependency**: `messages_send` requires existing conversation route in Gateway
- **Claude notifications**: Only work with clients supporting Claude-specific MCP notifications
- **Process lifecycle**: When MCP client disconnects, bridge exits and live queue is lost
- **Approval state**: Approval requests are live/in-memory only for current bridge session

## Tool Calling Patterns

### Typical Workflow

1. List conversations: `conversations_list`
2. Get session key from results
3. Read history: `messages_read` with that session_key
4. Send reply: `messages_send` with same session_key

### Large History Reading

```yaml
# Read recent messages
messages_read:
  session_key: "<KEY>"
  limit: 20

# If more history needed, get cursor from previous result
# Then resume from cursor - 1
messages_read:
  session_key: "<KEY>"
  limit: 100
  after_cursor: "<CURSOR_FROM_PREVIOUS>"
```

### Real-time Event Delivery

```yaml
# Poll for events
events_poll:
  after_cursor: "0"
  limit: 200

# Wait for new events
events_wait:
  after_cursor: "0"
  timeout: 60
```

### Approval Handling

```yaml
# Check for pending approvals
permissions_list_open

# Resolve approval
permissions_respond:
  id: "XXXXX"
  action: "allow-once"
```

## Security Considerations

- Token stored in `~/.openclaw/gateway.token` is read-only by MCP server
- No credentials are passed via tool calls — all auth is via Gateway token
- Approval requests should be handled with appropriate trust boundaries
- Never expose Gateway token in logs or public code

## Integration with Hermes

Tools are available as `hermes` tool calls:

```python
# Call MCP tool
result = tool_call(
    name="messages_send",
    arguments={"conversation_id": "key", "message": "Hello"}
)
```

Tool names are prefixed with `mcp_` internally but called directly by name.

## Version Info

- OpenClaw MCP Bridge: v2.0.2
- MCP Protocol: v1.0
- Claude channel notifications: Experimental (use `--claude-channel-mode off` for stable)
