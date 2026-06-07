# Bridge to Claude — containerized OpenAI-compatible gateway.
#
# Image bundles:
#   - Python 3.12 + bridge dependencies (fastapi, uvicorn, loguru)
#   - Node.js 20 + Anthropic Claude Code CLI (`claude`)
#
# Auth: Claude Code OAuth credentials are persisted via the `claude-config`
# volume mounted at /root/.claude. Run `claude /login` once inside the
# container after `docker compose up` (see setup.sh / DOCKER_DEPLOY.md).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# Node.js 20 (for `npm install -g @anthropic-ai/claude-code`) + curl/ca-certs.
# git is sometimes required by the Claude CLI for repo-aware features.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      curl ca-certificates gnupg git \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code \
 && claude --version || true

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY bridge.py ./
COPY src/ ./src/

EXPOSE 7331

# Default command — bound to 0.0.0.0 inside the container so the host can
# publish it via `ports:`. Override in docker-compose.yml to add --api-key.
CMD ["python", "bridge.py", "--host", "0.0.0.0", "--port", "7331"]
