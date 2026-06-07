# Bridge to Claude

**OpenAI-compatible HTTP gateway that relays chat-completion requests through the local [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) CLI.**

Point any tool that speaks the OpenAI API at `http://localhost:7331/v1` and your requests flow through your `claude /login` session -- no separate Anthropic API key required.

Works with [Oracle Chat](https://github.com/mshermancyber/oracle-chat), VS Code Continue, OpenWebUI, Cline, Cursor, the OpenAI Python SDK, curl, and anything else that targets `/v1/chat/completions`.

> **Experimental.** Claude Code's `-p` print mode is designed for scripting and agent loops, not as a general-purpose API gateway. Your Claude subscription's terms of service are the authority on whether relay use is permitted. If you want a sanctioned high-volume API, use an `sk-ant-...` key from [console.anthropic.com](https://console.anthropic.com) directly.

---

## How It Works

```
+---------------------------+    HTTP /v1/chat/completions    +--------------------------+
|  OpenAI-API client        | ------------------------------> |  Bridge (FastAPI)        |
|  - Oracle Chat            |                                 |  127.0.0.1:7331          |
|  - VS Code Continue       |                                 |                          |
|  - OpenWebUI              |                                 |  asyncio.subprocess      |
|  - Cline / Cursor         |                                 |         |                |
|  - curl / OpenAI SDK      | <---- Server-Sent Events ----- |         v                |
+---------------------------+                                 |  claude -p               |
                                                              |  --output-format         |
                                                              |  stream-json             |
                                                              +--------------------------+
                                                                        |
                                                              Claude API via your
                                                              claude /login session
```

The bridge translates OpenAI-format `messages` arrays into a single `claude -p` invocation per request, streams the response back as standard Server-Sent Events, and maps Claude's model names and stop reasons into the OpenAI vocabulary so clients work without modification.

---

## Quick Start

### Prerequisites

- **Python 3.10+**
- **Claude Code CLI** on PATH, logged in via `claude /login` (or with `ANTHROPIC_API_KEY` in its environment)

### Install and Run

```bash
cd bridge_to_claude
./run.sh                     # creates venv, installs deps, starts the server
```

Or manually:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python bridge.py
```

### Verify

```bash
curl http://localhost:7331/health
curl http://localhost:7331/v1/models | python3 -m json.tool
curl http://localhost:7331/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"sonnet","messages":[{"role":"user","content":"Say hello."}]}'
```

---

## Configuration

All settings are CLI flags -- no config files.

| Flag | Default | Purpose |
|------|---------|---------|
| `--host` | `127.0.0.1` | Bind address. Use `0.0.0.0` for LAN access (**set `--api-key` first**). |
| `--port` | `7331` | Listen port. |
| `--claude-binary` | `claude` | Path or PATH-resolvable name of the Claude Code binary. |
| `--default-model` | `claude-sonnet-4-6` | Model used when the client sends an unknown or missing model name. |
| `--api-key` | *(none)* | Shared secret. When set, clients must send `Authorization: Bearer <key>`. |
| `--max-tokens-cap` | `64000` | Safety ceiling on per-request `max_tokens`. |
| `--timeout` | `600` | Per-request subprocess wall-clock timeout in seconds. |
| `-v / --verbose` | off | DEBUG-level logging. |
| `-q / --quiet` | off | Suppress all loguru and uvicorn output. Takes precedence over `-v`. |

Example:

```bash
./run.sh --host 0.0.0.0 --port 7331 --api-key my-secret-key --default-model claude-opus-4-7
```

---

## Using with Oracle Chat

[Oracle Chat](https://github.com/mshermancyber/oracle-chat) is a native Linux desktop client for Claude and other AI providers. Bridge mode lets Oracle use your Claude Code subscription without a separate API key.

### Setup

1. **Start the bridge** on the same machine (or another host on your LAN):

   ```bash
   cd bridge_to_claude
   ./run.sh
   # Or, if exposing to the LAN:
   ./run.sh --host 0.0.0.0 --api-key my-secret-key
   ```

2. **Configure Oracle** -- open Settings (**Ctrl+,**) and go to the **Auth** tab:

   | Field | Value |
   |-------|-------|
   | Authentication mode | **Bridge (OpenAI-compatible gateway)** |
   | Bridge IP address | `127.0.0.1` (same machine) or the bridge host's LAN IP |
   | Bridge API key | The `--api-key` value, or leave blank if none was set |

3. Click **OK**. Oracle restarts and connects through the bridge.

### What Works

- Streaming responses with live token-per-second display
- All Claude models available in the model picker dropdown
- Model aliasing (`sonnet`, `opus`, `haiku` resolve correctly)
- Multi-turn conversations (Oracle replays full history per request)
- System prompts, personas, response format hints
- Auto-continue when responses are truncated (`finish_reason: length`)
- Auto-retry on rate limits
- Max tokens setting honored by the bridge

### What Doesn't Work (Bridge Limitations)

- **File uploads** -- images and documents are replaced with `[Attachment: ...]` text markers so Claude knows a file was intended but cannot see it. Use Anthropic API mode for native file support.
- **Extended thinking** -- the `/thinking` command requires the direct Anthropic API.
- **Tool/function calling** -- not surfaced through the bridge.
- **Session resume** -- the bridge is stateless; each request is a fresh `claude -p` invocation. Oracle's Claude Code relay mode (`--resume`) is not available through the bridge.

### Troubleshooting

**"Cannot reach the bridge"** -- The bridge isn't running, or Oracle has the wrong IP. Check with `curl http://<ip>:7331/health`.

**"Bridge returned 401"** -- The bridge was started with `--api-key` but Oracle isn't sending it. Open Settings > Auth and enter the key in the "Bridge API key" field.

**Empty responses with no error** -- Upgrade to the latest bridge version. Older versions silently dropped SSE error payloads.

**"Claude Code is not logged in"** -- Run `claude /login` in a terminal on the machine running the bridge.

---

## API Surface

### Endpoints

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/v1/chat/completions` | POST | Yes | Chat completion (streaming SSE or JSON) |
| `/v1/models` | GET | Yes | List available Claude models |
| `/health` | GET | No | Health check (version, binary status) |

### Model Name Aliasing

The bridge accepts Claude model IDs directly, short aliases, and common OpenAI model names:

| Client sends | Resolves to |
|---|---|
| `claude-opus-4-8` / `claude-sonnet-4-6` / `claude-haiku-4-5-20251001` | passthrough |
| `opus` / `sonnet` / `haiku` | respective full model ID |
| `gpt-4` / `gpt-4-turbo` / `gpt-4o` | `claude-opus-4-7` |
| `gpt-4o-mini` | `claude-haiku-4-5-20251001` |
| `gpt-3.5-turbo` / `gpt-3.5-turbo-16k` | `claude-sonnet-4-6` |
| `claude-*` (any unknown) | passed through to Claude Code for validation |
| anything else | `--default-model` value |

### Multi-Turn Conversations

The bridge is stateless. Clients send the full `messages` array on every request. The bridge flattens it as:

- `role: "system"` messages -- joined and sent as `--append-system-prompt`
- Prior `user` / `assistant` turns -- folded into a "Previous conversation:" preamble in the system prompt
- Final `role: "user"` message -- sent as the `-p` prompt argument

---

## Security

| Scenario | Recommendation |
|----------|----------------|
| **Local only** (default `127.0.0.1`) | No auth needed. Only your machine can connect. |
| **LAN access** (`--host 0.0.0.0`) | **Always** set `--api-key`. Without it, anyone on your network can drive your Claude subscription. |
| **Internet access** | **Do not expose directly.** Use a reverse proxy with real auth (Caddy, nginx, Cloudflare Tunnel). |

The bridge is not a hardened multi-tenant gateway. It is designed for personal use on trusted networks.

---

## Docker Deployment

For containerized deployment on a server or always-on machine, see [DOCKER_DEPLOY.md](DOCKER_DEPLOY.md).

Quick version:

```bash
./setup.sh                                   # builds image, starts container, generates API key
docker compose exec bridge claude /login     # one-time OAuth login inside the container
curl http://<host-ip>:7331/health            # verify
```

---

## Limitations

| # | Limitation | Reason |
|---|-----------|--------|
| 1 | No tool / function calling | Claude Code's relay surface doesn't propagate tool-use back through `-p` |
| 2 | No image / document inputs | `-p` mode is text-only; non-text blocks are dropped |
| 3 | No embeddings endpoint | Claude doesn't offer embeddings on this path |
| 4 | Stateless per request | The client owns conversation state; OpenAI clients send full history |
| 5 | Subprocess cold-start (~100-500 ms / turn) | A `claude -p` process is spawned per request; no warm pool |
| 6 | CLI schema can change | Claude Code updates may break the stream-json parser; pin a known-good version if running unattended |
| 7 | Subscription terms apply | See the experimental note at the top |

---

## Architecture

```
bridge_to_claude/
  bridge.py                 CLI entry point -- argparse + uvicorn.run
  run.sh                    venv-aware launcher (foreground)
  setup.sh                  Docker one-button installer
  requirements.txt          fastapi, uvicorn, loguru
  Dockerfile                Python 3.12 + Node 20 + Claude Code CLI
  docker-compose.yml        Service definition with volumes and healthcheck
  src/
    server.py               FastAPI app -- /health, /v1/models, /v1/chat/completions
    claude_client.py         Async subprocess wrapper for claude -p --output-format stream-json
    translate.py             OpenAI messages <-> Claude CLI args + model aliasing
    config.py                BridgeConfig dataclass
```

---

## License

This project is licensed under the [GNU General Public License v3.0](LICENSE).
