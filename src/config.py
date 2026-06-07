"""Bridge configuration — populated from CLI args, passed into the FastAPI app."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


# Neutral working directory for the claude subprocess — keeps Claude Code's
# CLAUDE.md auto-discovery from inhaling unrelated project context.
DATA_DIR  = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "bridge_to_claude"
RELAY_CWD = DATA_DIR / "relay-cwd"


@dataclass
class BridgeConfig:
    host:           str            = "127.0.0.1"
    port:           int            = 7331
    claude_binary:  str            = "claude"
    default_model:  str            = "claude-sonnet-4-6"
    api_key:        Optional[str]  = None        # if set, clients must send Authorization: Bearer <api_key>
    max_tokens_cap: int            = 64_000      # safety ceiling on per-request max_tokens
    timeout_s:      int            = 600         # per-request subprocess timeout (10 minutes)
    verbose:        bool           = False
