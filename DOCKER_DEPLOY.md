# Bridge to Claude — Docker Deployment

Containerized form of `bridge_to_claude`. Same OpenAI-compatible surface
(`/v1/chat/completions`, `/v1/models`, `/health`) as the bare-metal version,
but bound to `0.0.0.0:7331` so any host on your network can reach it.

## What's in the bundle

```
bridge_to_claude/
├── Dockerfile              # Python 3.12 + Node 20 + @anthropic-ai/claude-code
├── docker-compose.yml      # service def, volumes, healthcheck, env wiring
├── setup.sh                # one-button installer (build + up + login hint)
├── .dockerignore           # keep build context small
├── bridge.py               # CLI entry — unchanged from upstream
├── requirements.txt        # fastapi + uvicorn + loguru
├── src/                    # FastAPI app + claude subprocess wrapper
├── README.md               # original bare-metal docs
└── DOCKER_DEPLOY.md        # this file
```

## Quick start (target machine)

```bash
tar -xzf BridgeToClaude_Docker_2026-05-24.tar.gz
cd bridge_to_claude
./setup.sh
```

`setup.sh`:
1. Verifies `docker` and `docker compose` are installed and the daemon is reachable.
2. Offers to generate an API key (recommended for any LAN-exposed bind). Saves to `.env`.
3. `docker compose build` + `docker compose up -d`.
4. Prints the URL, login command, and a working `curl` smoke test.

After it finishes, log Claude Code into the container **once**:

```bash
docker compose exec bridge claude /login
```

This opens the OAuth flow inside the container; the resulting credentials
land in the `claude-config` named volume, so they survive `docker compose
down` / `up` and image rebuilds. Run `docker compose down -v` to wipe them
(you'll have to log in again).

## Configuration

All knobs are env vars consumed by `docker-compose.yml`. Either export them
before running, or drop them into `.env`:

| Var                    | Default              | Meaning |
|------------------------|----------------------|---------|
| `BRIDGE_BIND_ADDR`     | `0.0.0.0`            | Host interface to publish on. Set `127.0.0.1` for host-local only. |
| `BRIDGE_PORT`          | `7331`               | Host port. Container internal port is always 7331. |
| `BRIDGE_API_KEY`       | *(empty)*            | Bearer token clients must send. Empty = no auth. |
| `BRIDGE_DEFAULT_MODEL` | `claude-sonnet-4-6`  | Used when client sends unknown / missing model. |

After editing `.env`:

```bash
docker compose up -d        # picks up the new env on next start
```

## Security — read this before binding to 0.0.0.0

Without `BRIDGE_API_KEY`, **anyone who can reach port 7331 can drive your
Claude subscription**. The bridge prints a warning on startup if you bind
0.0.0.0 unauthenticated. Pick one:

- **Set `BRIDGE_API_KEY`** in `.env` (setup.sh offers to do this).
- **Bind to 127.0.0.1** by setting `BRIDGE_BIND_ADDR=127.0.0.1` — then only
  the host machine itself can connect.
- **Firewall the port** to your trusted subnet (`ufw allow from <your-subnet>/24 to
  any port 7331`).

The Anthropic subscription ToS applies — this is not designed as a
high-volume gateway.

## Daily operations

```bash
docker compose ps                          # status + healthcheck
docker compose logs -f bridge              # tail logs
docker compose restart bridge              # restart (after .env change)
docker compose exec bridge bash            # shell inside container
docker compose exec bridge claude /login   # re-login if session expires
docker compose down                        # stop, keep volumes (login survives)
docker compose down -v                     # stop + nuke volumes (login lost)
docker compose build --no-cache            # full rebuild
```

Smoke test:

```bash
curl -sS http://<host-ip>:7331/health
curl -sS http://<host-ip>:7331/v1/models | jq .
curl -sS http://<host-ip>:7331/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $BRIDGE_API_KEY" \
  -d '{"model":"sonnet","messages":[{"role":"user","content":"hello"}]}'
```

## Troubleshooting

**`Claude Code is not logged in` on every request**
You haven't run `/login` yet, the session expired, or you ran `down -v`.
Re-run `docker compose exec bridge claude /login`.

**Container restarts forever**
`docker compose logs bridge` will show the exception. Usually one of:
- bind address conflict (port 7331 already in use → change `BRIDGE_PORT`)
- claude binary not on PATH inside the container (npm install failed during build → `docker compose build --no-cache`)

**Healthcheck stuck `(starting)`**
`/health` is unauthenticated, but it returns 200 only once uvicorn finishes
starting. Give it 10–20s on a cold start.

**Slow per-request latency**
Cold-start overhead (~100–500 ms) per `claude -p` subprocess is unchanged
from the bare-metal version. There's no warm pool.

**Bridge works from the host but not the LAN**
Check the host firewall: `sudo ufw status` / `sudo iptables -L`. Compose's
`ports:` mapping is correct if `docker compose ps` shows `0.0.0.0:7331->7331/tcp`.

## What this does NOT include

Same caveats as the bare-metal bridge:
- ❌ No tool/function calling
- ❌ No vision / image inputs
- ❌ No embeddings or `/v1/completions`
- ❌ Stateless — full `messages` array flattened per request
- ❌ Schema fragility — relay may break silently when Claude Code CLI updates
