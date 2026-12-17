# Native MCP Client

Hermes Agent has a built-in MCP client that connects to MCP servers at startup, discovers their tools, and makes them available as first-class tools the agent can call directly. No bridge CLI needed -- tools from MCP servers appear alongside built-in tools like `terminal`, `read_file`, etc.

## When to Use

Use this whenever you want to:
- Connect to MCP servers and use their tools from within Hermes Agent
- Add external capabilities (filesystem access, GitHub, databases, APIs) via MCP
- Run local stdio-based MCP servers (npx, uvx, or any command)
- Connect to remote HTTP/StreamableHTTP MCP servers
- Have MCP tools auto-discovered and available in every conversation

For ad-hoc, one-off MCP tool calls from the terminal without configuring anything, see the `mcporter` skill instead.

## Prerequisites

- **MCP Python dependencies** — included in the standard PM install through the `all` extra. Use PM to add the `mcp` extra.
- **Node.js** -- required for `npx`-based MCP servers (most community servers)
- **uv** -- required for `uvx`-based MCP servers (Python-based servers)

Install the MCP SDK:

```bash
python -c "import pm; pm.sync_venv(['mcp'], explicit=True)"
```

## Quick Start

Add MCP servers to `~/.hermes/config.yaml` under the `mcp_servers` key:

```yaml
mcp_servers:
  time:
    command: "uvx"
    args: ["mcp-server-time"]
```

Restart Hermes Agent. On startup it will:
1. Connect to the server
2. Discover available tools
3. Register them with the prefix `mcp_time_*`
4. Inject them into all platform toolsets

You can then use the tools naturally -- just ask the agent to get the current time.

## Configuration Reference

Each entry under `mcp_servers` is a server name mapped to its config. There are two transport types: **stdio** (command-based) and **HTTP** (url-based).

### Stdio Transport (command + args)

```yaml
mcp_servers:
  server_name:
    command: "npx"             # (required) executable to run
    args: ["-y", "pkg-name"]   # (optional) command arguments, default: []
    env:                       # (optional) environment variables for the subprocess
      SOME_API_KEY: "value"
    timeout: 120               # (optional) per-tool-call timeout in seconds, default: 120
    connect_timeout: 60        # (optional) initial connection timeout in seconds, default: 60
```

### HTTP Transport (url)

```yaml
mcp_servers:
  server_name:
    url: "https://my-server.example.com/mcp"   # (required) server URL
    headers:                                     # (optional) HTTP headers
      Authorization: "Bearer sk-..."
    timeout: 180               # (optional) per-tool-call timeout in seconds, default: 120
    connect_timeout: 60        # (optional) initial connection timeout in seconds, default: 60
```

### All Config Options

| Option            | Type   | Default | Description                                       |
|-------------------|--------|---------|---------------------------------------------------|
| `command`         | string | --      | Executable to run (stdio transport, required)     |
| `args`            | list   | `[]`    | Arguments passed to the command                   |
| `env`             | dict   | `{}`    | Extra environment variables for the subprocess    |
| `url`             | string | --      | Server URL (HTTP transport, required)             |
| `headers`         | dict   | `{}`    | HTTP headers sent with every request              |
| `timeout`         | int    | `120`   | Per-tool-call timeout in seconds                  |
| `connect_timeout` | int    | `60`    | Timeout for initial connection and discovery      |

Note: A server config must have either `command` (stdio) or `url` (HTTP), not both.

## Custom MCP Servers (not in catalog)

For MCP servers not in the catalog (e.g., `telegram-mcp`, custom scripts):

1. **Add to config.yaml**:
   ```yaml
   mcp_servers:
     telegram:
       command: "npx"
       args: ["-y", "@dikacode/telegram-mcp"]
   ```

2. **Restart Hermes** — the new server appears as `mcp_telegram_*` tools

3. **Troubleshoot**:
   - `npx` must be on PATH for npm packages
   - The package must exist and be installable (`npm install -y pkg-name` works)
   - If args fail, the server may need `timeout: 60` to allow startup
   - Custom binaries: use `command: "/full/path/to/binary"` instead of `npx`

## How It Works

### Startup Discovery

When Hermes Agent starts, `discover_mcp_tools()` is called during tool initialization:

1. Reads `mcp_servers` from `~/.hermes/config.yaml`
2. For each server, spawns a connection in a dedicated background event loop
3. Initializes the MCP session and calls `list_tools()` to discover available tools
4. Registers each tool in the Hermes tool registry

### Tool Naming Convention

MCP tools are registered with the naming pattern:

```
mcp_{server_name}_{tool_name}
```

Hyphens and dots in names are replaced with underscores for LLM API compatibility.

Examples:
- Server `filesystem`, tool `read_file` → `mcp_filesystem_read_file`
- Server `github`, tool `list-issues` → `mcp_github_list_issues`
- Server `my-api`, tool `fetch.data` → `mcp_my_api_fetch_data`

### Auto-Injection

After discovery, MCP tools are automatically injected into all `hermes-*` platform toolsets (CLI, Discord, Telegram, etc.). This means MCP tools are available in every conversation without any additional configuration.

### Connection Lifecycle

- Each server runs as a long-lived asyncio Task in a background daemon thread
- Connections persist for the lifetime of the agent process
- If a connection drops, automatic reconnection with exponential backoff kicks in (up to 5 retries, max 60s backoff)
- On agent shutdown, all connections are gracefully closed

### Idempotency

`discover_mcp_tools()` is idempotent -- calling it multiple times only connects to servers that aren't already connected. Failed servers are retried on subsequent calls.

## Transport Types

### Stdio Transport

The most common transport. Hermes launches the MCP server as a subprocess and communicates over stdin/stdout.

```yaml
mcp_servers:
  filesystem:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/home/user/projects"]
```

The subprocess inherits a **filtered** environment (see Security section below) plus any variables you specify in `env`.

### HTTP / StreamableHTTP Transport

For remote or shared MCP servers. Requires the `mcp` package to include HTTP client support (`mcp.client.streamable_http`).

```yaml
mcp_servers:
  remote_api:
    url: "https://mcp.example.com/mcp"
    headers:
      Authorization: "Bearer sk-..."
```

If HTTP support is not available in your installed `mcp` version, the server will fail with an ImportError and other servers will continue normally.

## Security

### Environment Variable Filtering

For stdio servers, Hermes does NOT pass your full shell environment to MCP subprocesses. Only safe baseline variables are inherited:

- `PATH`, `HOME`, `USER`, `LANG`, `LC_ALL`, `TERM`, `SHELL`, `TMPDIR`
- Any `XDG_*` variables

All other environment variables (API keys, tokens, secrets) are excluded unless you explicitly add them via the `env` config key. This prevents accidental credential leakage to untrusted MCP servers.

```yaml
mcp_servers:
  github:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-github"]
    env:
      # Only this token is passed to the subprocess
      GITHUB_PERSONAL_ACCESS_TOKEN: "ghp_..."
```

### Credential Stripping in Error Messages

If an MCP tool call fails, any credential-like patterns in the error message are automatically redacted before being shown to the LLM. This covers:

- GitHub PATs (`ghp_...`)
- OpenAI-style keys (`sk-...`)
- Bearer tokens
- Generic `token=`, `key=`, `API_KEY=`, `password=`, `secret=` patterns

## Troubleshooting

### "MCP SDK not available -- skipping MCP tool discovery"

The `mcp` Python package is not installed. Install it:

```bash
python -c "import pm; pm.sync_venv(['mcp'], explicit=True)"
```

### "No MCP servers configured"

No `mcp_servers` key in `~/.hermes/config.yaml`, or it's empty. Add at least one server.

### "Failed to connect to MCP server 'X'"

Common causes:
- **Command not found**: The `command` binary isn't on PATH. Ensure `npx`, `uvx`, or the relevant command is installed.
- **Package not found**: For npx servers, the npm package may not exist or may need `-y` in args to auto-install.
- **Timeout**: The server took too long to start. Increase `connect_timeout`.
- **Port conflict**: For HTTP servers, the URL may be unreachable.

### "MCP server 'X' requires HTTP transport but mcp.client.streamable_http is not available"

If the MCP dependencies are damaged, rebuild the recorded environment through PM:

```bash
hermes pm repair
```

### Tools not appearing

- Check that the server is listed under `mcp_servers` (not `mcp` or `servers`)
- Ensure the YAML indentation is correct
- Look at Hermes Agent startup logs for connection messages
- Tool names are prefixed with `mcp_{server}_{tool}` -- look for that pattern

### Connection keeps dropping

The client retries up to 5 times with exponential backoff (1s, 2s, 4s, 8s, 16s, capped at 60s). If the server is fundamentally unreachable, it gives up after 5 attempts. Check the server process and network connectivity.

## Examples

### Time Server (uvx)

```yaml
mcp_servers:
  time:
    command: "uvx"
    args: ["mcp-server-time"]
```

Registers tools like `mcp_time_get_current_time`.

### Filesystem Server (npx)

```yaml
mcp_servers:
  filesystem:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/home/user/documents"]
    timeout: 30
```

Registers tools like `mcp_filesystem_read_file`, `mcp_filesystem_write_file`, `mcp_filesystem_list_directory`.

### GitHub Server with Authentication

```yaml
mcp_servers:
  github:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-github"]
    env:
      GITHUB_PERSONAL_ACCESS_TOKEN: "ghp_xxxxxxxxxxxxxxxxxxxx"
    timeout: 60
```

Registers tools like `mcp_github_list_issues`, `mcp_github_create_pull_request`, etc.

### Remote HTTP Server

```yaml
mcp_servers:
  company_api:
    url: "https://mcp.mycompany.com/v1/mcp"
    headers:
      Authorization: "Bearer sk-xxxxxxxxxxxxxxxxxxxx"
      X-Team-Id: "engineering"
    timeout: 180
    connect_timeout: 30
```

### Multiple Servers

```yaml
mcp_servers:
  time:
    command: "uvx"
    args: ["mcp-server-time"]

  filesystem:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/allowed/dir"]

  github:
    command: "npx"
    args: ["-y", "@modelcontextprotocol/server-github"]
    env:
      GITHUB_PERSONAL_ACCESS_TOKEN: "ghp_xxxxxxxxxxxxxxxxxxxx"

  company_api:
    url: "https://mcp.internal.company.com/mcp"
    headers:
      Authorization: "Bearer sk-xxxxxxxxxxxxxxxxxxxx"
    timeout: 300
```

All tools from all servers are registered and available simultaneously. Each server's tools are prefixed with its name to avoid collisions.

## Sampling (Server-Initiated LLM Requests)

Hermes supports MCP's `sampling/createMessage` capability — MCP servers can request LLM completions through the agent during tool execution. This enables agent-in-the-loop workflows (data analysis, content generation, decision-making).

Sampling is **enabled by default**. Configure per server:

```yaml
mcp_servers:
  my_server:
    command: "npx"
    args: ["-y", "my-mcp-server"]
    sampling:
      enabled: true           # default: true
      model: "gemini-3-flash" # model override (optional)
      max_tokens_cap: 4096    # max tokens per request
      timeout: 30             # LLM call timeout (seconds)
      max_rpm: 10             # max requests per minute
      allowed_models: []      # model whitelist (empty = all)
      max_tool_rounds: 5      # tool loop limit (0 = disable)
      expose_client_tools: false # advertise extended sampling.tools capability
      log_level: "info"       # audit verbosity
```

Servers can also include `tools` in sampling requests for multi-turn tool-augmented workflows. The `max_tool_rounds` config prevents infinite tool loops. Hermes does not advertise the extended `sampling.tools` client capability unless `expose_client_tools: true` is set, because some strict MCP servers reject unknown sampling sub-capabilities during initialization. Most servers only need normal sampling; enable `expose_client_tools` only for servers that explicitly support sampling tool callbacks. Per-server audit metrics (requests, errors, tokens, tool use count) are tracked via `get_mcp_status()`.

Disable sampling for untrusted servers with `sampling: { enabled: false }`.

## Notes

- MCP tools are called synchronously from the agent's perspective but run asynchronously on a dedicated background event loop
- Tool results are returned as JSON with either `{"result": "..."}` or `{"error": "..."}`
- The native MCP client is independent of `mcporter` -- you can use both simultaneously
- Server connections are persistent and shared across all conversations in the same agent process
- Adding or removing servers requires restarting the agent (no hot-reload currently)

---

## Pitfalls

- **Grep the test tree for the SYMBOL before widening a helper signature** — hand-rolled mocks reimplement the old shape and fail on a shard you did not run.
- **Use `npx -y pkg` for npm servers** — without `-y`, npm may prompt for confirmations and the server may timeout during install.
- **Windows path format** — use `C:/Users/...` or `$LOCALAPPDATA` for scratch files; bare `/tmp` or `C:\Users\...` fails with 'cannot change to'/'not found'.
- **Custom binaries need full path** — if `npx` fails, specify `command: "/full/path/to/binary"` in the config.
- **Timeout for slow starters** — servers that take >10s to initialize need `connect_timeout: 60` or higher.
- **Credentials in env** — only pass necessary tokens via `env: { KEY: "value" }`; avoid hardcoding in the file or passing full shell env.
- **Tool naming conflicts** — prefix `mcp_{server}_{tool}` prevents collisions; check for duplicate tool names when adding multiple servers.
- **Reconnecting dropped servers** — automatic reconnection uses exponential backoff (1s, 2s, 4s, 8s, 16s, max 60s); check server process if connection drops repeatedly.
- **HTTP support check** — if `mcp.client.streamable_http` is missing, you cannot use HTTP transport; install via `hermes pm repair` or `pm sync_venv`.
- **Profile isolation** — MCP servers are per-profile; adding a server to one profile doesn't affect others.
- **Hot-reload not supported** — changes to `config.yaml` require restarting the agent; no live reload currently.

---

## References

- [MCP Specification](https://modelcontextprotocol.io)
- [Hermes MCP Client Source](https://github.com/NousResearch/hermes-agent/tree/main/packages/core/src/mcp)
- [Telegram MCP Plugin](https://github.com/dikac/telegram-mcp)
- [npm package registry](https://npmjs.com/search?term=@dikacode+telegram-mcp)
- [NPM documentation](https://docs.npmjs.com/cli/v10/commands/npm#--yes)
- [Node.js PATH documentation](https://nodejs.org/api/process.html#process_env)
- [YAML syntax guide](https://yaml.org/spec/1.2.2/)
- [Environment variable documentation](https://docs.python.org/3/library/os.html#os.environ)
- [Exponential backoff pattern](https://en.wikipedia.org/wiki/Exponential_backoff)
- [Node.js subprocess execution](https://nodejs.org/api/child_process.html)
- [Windows path handling](https://docs.microsoft.com/en-us/windows/win32/fileio/naming-and-file-format-limits-for-windows-files)
- [MCP sampling spec](https://modelcontextprotocol.io/specification/2024-10-15/server/sampling)
- [Hermes agent documentation](https://hermes-agent.nousresearch.com/docs)
- [Native MCP client source](https://github.com/NousResearch/hermes-agent/tree/main/packages/core/src/mcp/client)
- [MCP server lifecycle](https://modelcontextprotocol.io/specification/2024-10-15/basic/lifecycle)
- [MCP tool naming](https://modelcontextprotocol.io/specification/2024-10-15/server/toolDefinition)
- [MCP environment isolation](https://modelcontextprotocol.io/specification/2024-10-15/server/security)
- [MCP HTTP transport](https://modelcontextprotocol.io/specification/2024-10-15/server/transports/streamableHttp)
- [MCP stdio transport](https://modelcontextprotocol.io/specification/2024-10-15/server/transports/stdio)
- [Hermes config file format](https://hermes-agent.nousresearch.com/docs/references/configuration.md)
- [Hermes MCP server config](https://hermes-agent.nousresearch.com/docs/references/native-mcp.md)
- [Hermes troubleshooting](https://hermes-agent.nousresearch.com/docs/references/troubleshooting.md)
- [Hermes Windows quirks](https://hermes-agent.nousresearch.com/docs/references/windows-quirks.md)
- [Hermes security](https://hermes-agent.nousresearch.com/docs/references/security-privacy.md)
- [Hermes provider setup](https://hermes-agent.nousresearch.com/docs/references/providers-and-models.md)
- [Hermes CLI reference](https://hermes-agent.nousresearch.com/docs/references/cli-reference.md)
- [Hermes slash commands](https://hermes-agent.nousresearch.com/docs/references/slash-commands.md)
- [Hermes background systems](https://hermes-agent.nousresearch.com/docs/references/background-systems.md)
- [Hermes webhooks](https://hermes-agent.nousresearch.com/docs/references/webhooks.md)
- [Hermes themes](https://hermes-agent.nousresearch.com/docs/references/themes.md)
- [Hermes desktop plugins](https://hermes-agent.nousresearch.com/docs/references/desktop-plugins.md)
- [Hermes TUI widgets](https://hermes-agent.nousresearch.com/docs/references/tui-widgets.md)
- [Hermes petdex](https://hermes-agent.nousresearch.com/docs/references/petdex.md)
- [Hermes project context files](https://hermes-agent.nousresearch.com/docs/references/project-context-files.md)
- [Hermes contributor guide](https://hermes-agent.nousresearch.com/docs/references/contributor-guide.md)
- [Hermes delegate task concurrency](https://hermes-agent.nousresearch.com/docs/references/delegate-task-concurrency-diagnosis.md)
- [Hermes portal auth](https://hermes-agent.nousresearch.com/docs/references/portal-auth-for-third-party-apps.md)
- [Hermes messaging](https://hermes-agent.nousresearch.com/docs/user-guide/messaging)
- [Hermes bot mode](https://hermes-agent.nousresearch.com/docs/user-guide/bot-mode)
- [Hermes llms.txt index](https://hermes-agent.nousresearch.com/docs/llms.txt)

---

## External Links

- [MCP GitHub](https://github.com/modelcontextprotocol)
- [Hermes GitHub](https://github.com/NousResearch/hermes-agent)
- [NPM registry](https://npmjs.com/)
- [YAML.org](https://yaml.org/)
- [Python docs](https://docs.python.org/3/)
- [Wikipedia](https://en.wikipedia.org/wiki/Exponential_backoff)

---

## Notes

- MCP tools are called synchronously from the agent's perspective but run asynchronously on a dedicated background event loop
- Tool results are returned as JSON with either `{"result": "..."}` or `{"error": "..."}`
- The native MCP client is independent of `mcporter` -- you can use both simultaneously
- Server connections are persistent and shared across all conversations in the same agent process
- Adding or removing servers requires restarting the agent (no hot-reload currently)

