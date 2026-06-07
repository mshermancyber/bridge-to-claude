# Bridge to Claude -- Project Directives

## Backups

Before making any changes to source files, create a backup archive.

- **Location:** `./backups/`
- **Format:** `tar.gz` named `backup_<description>_<YYYYMMDD_HHMMSS>.tar.gz`
- **Contents:** All source files (`bridge.py`, `run.sh`, `setup.sh`, `requirements.txt`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `README.md`, `USAGE.md`, `DOCKER_DEPLOY.md`, `src/`). Exclude `.venv/`, `__pycache__/`, `releases/`, `backups/`, `.claude/`, `bridge.log`.
- **Retention:** Keep at most **7** backup archives. After creating a new one, delete the oldest if the count exceeds 7.
- **When:** Create a backup before starting any batch of file modifications -- not after.

## Build and Release Constraints

Do not change any of the following during builds or releases:

- **Installed package versions** in `requirements.txt` -- pin to what is already there.
- **Port numbers** -- the default port is `7331`. Do not change it in source, Dockerfile, docker-compose.yml, or documentation.
- **Dockerfile base image** -- do not change the Python or Node.js versions in the Dockerfile.
- **docker-compose.yml service configuration** -- do not modify volume names, healthcheck parameters, or restart policy.
- **The running container** -- never modify an installed/running Docker container or its volumes. All changes go through source files, rebuild, and redeploy.

Release artifacts go in `./releases/{version}/` as a directory containing all distributable files, plus a companion `.tar.gz` archive.

## Identifiable Information Scrub

Before every commit or release, scrub all files for personally identifiable information:

- **No real names** -- do not include personal names (first, last, or usernames beyond the GitHub handle `mshermancyber`).
- **No real IP addresses** -- use `127.0.0.1`, `localhost`, or `<bridge-ip>` as placeholders. Never include LAN IPs, public IPs, or server hostnames.
- **No API keys or tokens** -- never commit real `sk-ant-...` keys, Bearer tokens, or `.env` files containing secrets. Use placeholder formats like `your-api-key` in documentation.
- **No employer or organization references** -- do not mention specific employers, agencies, or organizations.
- **No email addresses** -- do not include personal email addresses anywhere in the repository.
- **Preserve:** GitHub links to `mshermancyber`, the Oracle Chat project reference, and the Oracle SVG logo/assets.

Run this check across all `.py`, `.sh`, `.md`, `.yml`, `.json`, and `.txt` files before finalizing any release.

## Repository

- **GitHub:** `mshermancyber/bridge-to-claude`
- **License:** GPL-3.0 (see LICENSE)
