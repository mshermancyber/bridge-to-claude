#!/usr/bin/env bash
# Bridge to Claude — one-button Docker deployment.
#
# Run on the target machine after extracting the release tarball:
#   tar -xzf BridgeToClaude_Docker_*.tar.gz
#   cd bridge_to_claude
#   ./setup.sh
#
# What it does:
#   1. Verifies docker + docker compose are present
#   2. Optionally prompts for an API key (recommended for 0.0.0.0 bind)
#   3. Builds the image + starts the container
#   4. Prints the URL + login instructions

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

GREEN="\033[0;32m"; YELLOW="\033[0;33m"; RED="\033[0;31m"; BOLD="\033[1m"; NC="\033[0m"
say()  { printf "${GREEN}[setup]${NC} %s\n"   "$*"; }
warn() { printf "${YELLOW}[setup]${NC} %s\n"  "$*"; }
die()  { printf "${RED}[setup]${NC} %s\n" "$*" >&2; exit 1; }

# ---------- 1. preflight ----------
say "Checking prerequisites…"
command -v docker >/dev/null 2>&1 || die "docker is not installed. Install Docker Engine first: https://docs.docker.com/engine/install/"

# `docker compose` (v2 plugin) is the supported form. Fall back to legacy
# `docker-compose` if a user is on an older host.
if docker compose version >/dev/null 2>&1; then
    COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE="docker-compose"
    warn "Using legacy docker-compose v1. v2 (\`docker compose\`) is recommended."
else
    die "docker compose plugin not found. Install with: \`sudo apt install docker-compose-plugin\` (or equivalent)."
fi

# Make sure the daemon is actually reachable.
docker info >/dev/null 2>&1 || die "Cannot talk to Docker daemon. Is it running, and are you in the docker group?"

# Required files in the bundle.
for f in Dockerfile docker-compose.yml bridge.py requirements.txt src/server.py; do
    [[ -e "$f" ]] || die "Missing required file: $f (extract the tarball cleanly?)"
done

# ---------- 2. optional API key ----------
ENV_FILE="$SCRIPT_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
    echo
    printf "${BOLD}Bridge will bind on 0.0.0.0:7331 — reachable from any host on your LAN.${NC}\n"
    printf "Set an API key so unauthorized callers can't drive your Claude subscription?\n"
    read -r -p "  [Y/n] (press Enter to auto-generate one) " ans
    ans="${ans:-Y}"
    if [[ "$ans" =~ ^[Yy]$ ]]; then
        # /dev/urandom → 32 base64 chars, no padding/newlines
        KEY="$(head -c 24 /dev/urandom | base64 | tr -d '=+/\n' | head -c 32)"
        printf "BRIDGE_API_KEY=%s\n" "$KEY" > "$ENV_FILE"
        say "Generated key, saved to .env:"
        printf "    ${BOLD}BRIDGE_API_KEY=%s${NC}\n" "$KEY"
        printf "    Clients must send:  Authorization: Bearer %s\n" "$KEY"
    else
        : > "$ENV_FILE"
        warn "Continuing WITHOUT auth. The bridge will reject nothing on its LAN-exposed port."
    fi
else
    say "Reusing existing .env"
fi

# ---------- 3. build + up ----------
say "Building image (first run pulls ~400 MB of base layers — be patient)…"
$COMPOSE build

say "Starting container…"
$COMPOSE up -d

# Wait briefly for healthcheck to flip.
sleep 2
$COMPOSE ps

# ---------- 4. login instructions ----------
HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
HOST_IP="${HOST_IP:-<this-machine-ip>}"

cat <<EOF

${BOLD}Bridge is up.${NC}

  Endpoint:  http://${HOST_IP}:7331        (also: http://localhost:7331)
  Health:    curl http://${HOST_IP}:7331/health
  Models:    curl http://${HOST_IP}:7331/v1/models

${BOLD}One-time login (required before first request):${NC}
  $COMPOSE exec bridge claude /login

${BOLD}Logs / control:${NC}
  $COMPOSE logs -f bridge          # follow output
  $COMPOSE restart bridge          # restart
  $COMPOSE down                    # stop + remove (volumes survive)
  $COMPOSE down -v                 # nuke everything (incl. login)

${BOLD}Test it (after /login):${NC}
  curl -sS http://${HOST_IP}:7331/v1/chat/completions \\
    -H "Content-Type: application/json" \\
EOF

if [[ -s "$ENV_FILE" ]] && grep -q '^BRIDGE_API_KEY=' "$ENV_FILE"; then
    KEY="$(grep '^BRIDGE_API_KEY=' "$ENV_FILE" | cut -d= -f2-)"
    printf '    -H "Authorization: Bearer %s" \\\n' "$KEY"
fi

cat <<'EOF'
    -d '{"model":"sonnet","messages":[{"role":"user","content":"hello"}]}'

EOF
