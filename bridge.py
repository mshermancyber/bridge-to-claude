#!/usr/bin/env python3
"""Bridge to Claude — CLI entry point.

Starts a FastAPI server that exposes OpenAI-compatible /v1 endpoints and
relays incoming chat-completion requests through the local `claude` CLI.

Usage:
    python bridge.py
    python bridge.py --host 0.0.0.0 --port 8080
    python bridge.py --default-model claude-opus-4-7 --api-key secret-12345
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running directly from source tree without installation
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from loguru import logger

from src import __version__
from src.config import BridgeConfig
from src.server import create_app


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="bridge",
        description="OpenAI-compatible HTTP gateway that relays through Claude Code (experimental).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--host",            default="127.0.0.1",
                   help="Bind address. Use 0.0.0.0 to expose on the LAN (NOT recommended without --api-key).")
    p.add_argument("--port",            default=7331,    type=int)
    p.add_argument("--claude-binary",   default="claude",
                   help="Path to the claude executable, or just `claude` to resolve via PATH.")
    p.add_argument("--default-model",   default="claude-sonnet-4-6",
                   help="Model used when the client doesn't specify one (or sends an unknown name).")
    p.add_argument("--api-key",         default=None,
                   help="Optional shared secret. When set, clients must send `Authorization: Bearer <key>`.")
    p.add_argument("--max-tokens-cap",  default=64_000,  type=int,
                   help="Safety ceiling on per-request max_tokens.")
    p.add_argument("--timeout",         default=600,      type=int,
                   help="Per-request subprocess timeout in seconds.")
    p.add_argument("-v", "--verbose",   action="store_true",
                   help="Enable DEBUG-level loguru output.")
    p.add_argument("-q", "--quiet",     action="store_true",
                   help="Suppress all loguru + uvicorn output (sets uvicorn log_level=critical and removes the loguru sink). Takes precedence over -v.")
    p.add_argument("--version",         action="version", version=f"bridge-to-claude {__version__}")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    # Loguru level (--quiet wins over --verbose)
    logger.remove()
    if not args.quiet:
        logger.add(sys.stderr, level="DEBUG" if args.verbose else "INFO")

    cfg = BridgeConfig(
        host=args.host,
        port=args.port,
        claude_binary=args.claude_binary,
        default_model=args.default_model,
        api_key=args.api_key,
        max_tokens_cap=args.max_tokens_cap,
        timeout_s=args.timeout,
        verbose=args.verbose,
    )

    # Sanity warnings
    if cfg.host == "0.0.0.0" and not cfg.api_key:
        logger.warning("Binding to 0.0.0.0 WITHOUT --api-key — anyone on your LAN "
                       "can drive your Claude subscription. Strongly recommended: "
                       "either bind 127.0.0.1 (default) or set --api-key.")

    app = create_app(cfg)
    logger.info(f"Bridge to Claude v{__version__}  serving on http://{cfg.host}:{cfg.port}")
    logger.info(f"  endpoints: GET /health · GET /v1/models · POST /v1/chat/completions")
    logger.info(f"  default model: {cfg.default_model}")
    logger.info(f"  claude binary: {cfg.claude_binary}")
    logger.info(f"  auth required: {'yes (Bearer)' if cfg.api_key else 'no'}")

    # uvicorn.run() blocks until shutdown; access logs go to stderr too
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="critical" if args.quiet else "warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
