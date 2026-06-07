# Bridge to Claude -- Usage Guide

Practical walkthroughs for connecting clients to the bridge. Start the bridge first, then follow the section for your client.

---

## Starting the Bridge

### Local only (default)

```bash
cd bridge_to_claude
./run.sh
```

The bridge listens on `127.0.0.1:7331`. Only your machine can reach it.

### LAN access

```bash
./run.sh --host 0.0.0.0 --api-key my-secret-key
```

Any device on your network can now reach `http://<your-ip>:7331`. The API key is required on every request via `Authorization: Bearer my-secret-key`.

### Docker

```bash
./setup.sh                                   # build + start + optional key generation
docker compose exec bridge claude /login     # one-time login
```

See [DOCKER_DEPLOY.md](DOCKER_DEPLOY.md) for full details.

### Verify it works

```bash
curl http://localhost:7331/health
```

Expected output:

```json
{"status":"ok","version":"0.2.0","claude_binary":"claude","claude_present":true,"default_model":"claude-sonnet-4-6"}
```

If `claude_present` is `false`, the `claude` binary is not on PATH. Install Claude Code or use `--claude-binary /path/to/claude`.

---

## Oracle Chat (Recommended Desktop Client)

[Oracle Chat](https://github.com/mshermancyber/oracle-chat) is a native Linux desktop client with streaming, file uploads, code execution, voice I/O, web search, and 130+ features. Bridge mode connects Oracle to your Claude Code subscription.

### Step 1 -- Install Oracle

```bash
git clone https://github.com/mshermancyber/oracle-chat.git
cd oracle-chat
./install.sh
oracle
```

### Step 2 -- Start the bridge

On the same machine:

```bash
cd bridge_to_claude
./run.sh
```

Or on another machine on your LAN:

```bash
./run.sh --host 0.0.0.0 --api-key my-secret-key
```

### Step 3 -- Configure Oracle

1. Open Oracle and press **Ctrl+,** (Settings)
2. Go to the **Auth** tab
3. Set **Authentication mode** to **Bridge (OpenAI-compatible gateway)**
4. Set **Bridge IP address** to:
   - `127.0.0.1` if the bridge runs on the same machine
   - The bridge host's LAN IP (e.g. `<bridge-ip>`) if it runs elsewhere
5. Set **Bridge API key** to your `--api-key` value, or leave blank if you didn't set one
6. Click **OK** -- Oracle restarts

### Step 4 -- Chat

- Pick a model from the dropdown (top right): Opus, Sonnet, or Haiku
- Type a message and press **Enter**
- Responses stream in real-time with token-per-second display

### Oracle Features That Work Over Bridge

| Feature | Status | Notes |
|---------|--------|-------|
| Streaming responses | Works | Live token-per-second counter |
| Model switching | Works | Dropdown or `/model sonnet` |
| System prompts | Works | Global (Settings) or per-chat (`/chatprompt`) |
| Personas | Works | `/persona reviewer`, `/persona tutor`, etc. |
| Response format | Works | `/format code`, `/format bullets`, etc. |
| Auto-continue | Works | Detects `finish_reason: length` from bridge |
| Auto-retry | Works | Retries on rate limit with 5s delay |
| Conversation memory | Works | Injected into system prompt |
| Project context | Works | Injected into system prompt |
| Multi-turn history | Works | Oracle replays full history per request |
| Quick replies | Works | Suggested follow-ups after each response |
| Bookmarks, pins, tags | Works | Local to Oracle's database |
| Export (Markdown/HTML) | Works | Local to Oracle |
| Voice output (Speak) | Works | Uses local `espeak-ng` |
| Web search | Works | Uses local SearXNG instance |

### Oracle Features NOT Available Over Bridge

| Feature | Why |
|---------|-----|
| File uploads (images, PDF, docx) | Bridge is text-only; files become `[Attachment: ...]` markers |
| Extended thinking (`/thinking`) | Requires direct Anthropic API |
| Session resume (`--resume`) | Bridge is stateless per request |
| Cost estimation (`/cost`) | Bridge doesn't report token usage from Claude Code |

### Common Issues

**Oracle shows "Cannot reach the bridge"**

The bridge is not running or Oracle has the wrong IP.

```bash
# From the machine running Oracle:
curl http://127.0.0.1:7331/health         # if bridge is local
curl http://<bridge-ip>:7331/health      # if bridge is on LAN
```

If this fails, the bridge isn't running. Start it with `./run.sh`.

**Oracle shows "Bridge returned 401"**

The bridge requires `--api-key` but Oracle isn't sending one. Open Settings > Auth and enter the key in the **Bridge API key** field.

**Responses are empty**

Run `claude /login` on the machine hosting the bridge. The Claude Code session may have expired.

**Auto-continue doesn't trigger**

Make sure you're running the latest bridge version. The bridge must return `finish_reason: "length"` in the SSE stream for auto-continue to work reliably.

---

## curl

### List models

```bash
curl http://localhost:7331/v1/models | python3 -m json.tool
```

### Non-streaming chat

```bash
curl http://localhost:7331/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "sonnet",
    "messages": [{"role": "user", "content": "Explain recursion in one sentence."}]
  }' | python3 -m json.tool
```

### Streaming chat

```bash
curl -N http://localhost:7331/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "sonnet",
    "messages": [{"role": "user", "content": "Count to 5, one number per line."}],
    "stream": true
  }'
```

### With API key

```bash
curl http://localhost:7331/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer my-secret-key' \
  -d '{"model": "sonnet", "messages": [{"role": "user", "content": "Hello"}]}'
```

### Multi-turn conversation

```bash
curl http://localhost:7331/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "sonnet",
    "messages": [
      {"role": "system", "content": "You are a helpful math tutor."},
      {"role": "user", "content": "What is 2+2?"},
      {"role": "assistant", "content": "2+2 equals 4."},
      {"role": "user", "content": "Now multiply that by 3."}
    ]
  }'
```

---

## OpenAI Python SDK

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:7331/v1",
    api_key="not-needed",              # any string; required by the SDK but ignored unless bridge has --api-key
)

# Non-streaming
response = client.chat.completions.create(
    model="claude-sonnet-4-6",
    messages=[{"role": "user", "content": "What is the capital of France?"}],
)
print(response.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(
    model="claude-sonnet-4-6",
    messages=[{"role": "user", "content": "Write a haiku about Linux."}],
    stream=True,
)
for chunk in stream:
    delta = chunk.choices[0].delta
    if delta.content:
        print(delta.content, end="", flush=True)
print()
```

If the bridge uses `--api-key`, pass the same value as `api_key`:

```python
client = OpenAI(
    base_url="http://localhost:7331/v1",
    api_key="my-secret-key",
)
```

---

## VS Code -- Continue Extension

Edit `~/.continue/config.json`:

```json
{
  "models": [
    {
      "title": "Claude via Bridge",
      "provider": "openai",
      "model": "claude-sonnet-4-6",
      "apiBase": "http://localhost:7331/v1",
      "apiKey": "not-needed"
    }
  ]
}
```

If the bridge uses `--api-key`, set the same value in `apiKey`.

Restart VS Code. "Claude via Bridge" appears in the Continue model picker.

---

## Open WebUI

1. Run Open WebUI ([docs](https://docs.openwebui.com/))
2. Go to **Settings > Connections > OpenAI API**
3. Set **URL** to `http://localhost:7331/v1`
4. Set **API Key** to any string (or your `--api-key` value)
5. Save

The bridge's models appear in the model selector. Select one and start chatting.

If the bridge runs on a different machine, use `http://<bridge-ip>:7331/v1` and make sure the bridge was started with `--host 0.0.0.0`.

---

## Cline / Cursor / Other Extensions

Any tool that supports a custom OpenAI-compatible endpoint works with the bridge.

| Setting | Value |
|---------|-------|
| API Base URL | `http://localhost:7331/v1` |
| API Key | Any string (or your `--api-key` value) |
| Model | `claude-sonnet-4-6`, `claude-opus-4-7`, `sonnet`, `opus`, etc. |

---

## LAN Setup (Multiple Machines)

Run the bridge on one machine and connect from others on your network.

### On the bridge host

```bash
./run.sh --host 0.0.0.0 --api-key my-secret-key
```

Find the host's IP:

```bash
hostname -I | awk '{print $1}'
# Prints your LAN IP -- use this as <bridge-ip> for client configuration
```

### On client machines

Use `http://<bridge-ip>:7331/v1` as the API base URL and `my-secret-key` as the API key.

### Oracle on a client machine

Settings > Auth:
- Mode: **Bridge**
- Bridge IP: `<bridge-ip>`
- Bridge API key: `my-secret-key`

### Firewall

If clients can't connect, check the bridge host's firewall:

```bash
# UFW (Debian/Ubuntu)
sudo ufw allow from <your-subnet>/24 to any port 7331

# firewalld (Fedora)
sudo firewall-cmd --add-port=7331/tcp --permanent
sudo firewall-cmd --reload
```

---

## Model Selection Guide

The bridge supports all Claude models. Choose based on your task:

| Model | Best for | Speed | Cost |
|-------|----------|-------|------|
| `claude-opus-4-8` | Complex reasoning, long code generation, architecture | Slowest | Highest |
| `claude-opus-4-7` | Complex reasoning, code, analysis | Slow | High |
| `claude-sonnet-4-6` | Everyday coding, writing, Q&A (default) | Fast | Moderate |
| `claude-haiku-4-5-20251001` | Simple questions, summaries, quick lookups | Fastest | Lowest |

Short aliases work everywhere: `opus`, `sonnet`, `haiku`.

OpenAI model names are mapped automatically:
- `gpt-4` / `gpt-4o` -> Claude Opus
- `gpt-3.5-turbo` -> Claude Sonnet
- `gpt-4o-mini` -> Claude Haiku

---

## Troubleshooting

### Bridge won't start

**"Module not found"** -- The virtualenv is missing or broken.

```bash
rm -rf .venv
./run.sh    # recreates it
```

**"Address already in use"** -- Another process is on port 7331.

```bash
./run.sh --port 8080
```

### Requests fail

**401 Unauthorized** -- The bridge has `--api-key` set but the client isn't sending it. Add `Authorization: Bearer <key>` to your requests.

**502 Bad Gateway** -- Claude Code returned an error. Common causes:
- Not logged in: run `claude /login`
- Rate limited: wait and retry
- Model not available: check the model name

**Timeout** -- The default is 600 seconds (10 minutes). For very long responses:

```bash
./run.sh --timeout 1200
```

### Performance

**Slow first response** -- Each request spawns a `claude -p` subprocess with ~100-500ms cold start. This is inherent to the relay architecture.

**Streaming lag** -- Check network latency between client and bridge. On localhost this should be negligible.
