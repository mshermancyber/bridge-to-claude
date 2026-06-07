"""Async subprocess wrapper around `claude -p --output-format stream-json`.

Yields a unified event stream:
    {"type": "text_delta", "text": "…"}        — incremental text chunk
    {"type": "stop", "stop_reason": "…", "usage": {…}}  — terminal event
    {"type": "error", "message": "…"}          — error (auth failure, etc.)

Same protocol notes as Oracle's relay backend:
  • `--bare` is NOT used — it would disable OAuth (defeating the point
    of relaying through Claude Code).
  • Subprocess runs from a neutral cwd so CLAUDE.md auto-discovery
    doesn't leak project context.
  • `--include-partial-messages` gives us token-level deltas.
"""
from __future__ import annotations

import asyncio
import json
import shutil
from typing import AsyncIterator, Dict, Optional

from loguru import logger

from .config import BridgeConfig, RELAY_CWD


def claude_binary_available(binary: str) -> bool:
    """True if the given name resolves on PATH or as an absolute executable."""
    if not binary:
        return False
    return shutil.which(binary) is not None


async def stream_claude(
    cfg:           BridgeConfig,
    model:         str,
    user_prompt:   str,
    system_prompt: Optional[str] = None,
    max_tokens:    Optional[int] = None,
) -> AsyncIterator[Dict]:
    """Yield translated events from a single `claude -p` invocation."""
    RELAY_CWD.mkdir(parents=True, exist_ok=True)

    argv = [
        cfg.claude_binary,
        "-p", user_prompt,
        "--output-format", "stream-json",
        "--verbose",                       # required when stream-json + --print
        "--include-partial-messages",      # token-level text deltas
        "--model", model,
        "--disable-slash-commands",
    ]
    if max_tokens is not None:
        argv += ["--max-tokens", str(max_tokens)]
    if system_prompt:
        argv += ["--append-system-prompt", system_prompt]

    logger.debug(f"spawning: {argv[0]} -p <{len(user_prompt)} chars> --model {model} "
                 f"--append-system-prompt <{len(system_prompt or '')} chars>")

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL,
            cwd=str(RELAY_CWD),
        )
    except FileNotFoundError:
        yield {"type": "error",
               "message": f"`{cfg.claude_binary}` not found on PATH. "
                          "Install Claude Code or set --claude-binary."}
        return
    except OSError as e:
        yield {"type": "error", "message": f"Failed to launch claude: {e}"}
        return

    try:
        async for evt in _read_events(proc, timeout_s=cfg.timeout_s):
            yield evt
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


async def _read_events(proc, timeout_s: int) -> AsyncIterator[Dict]:
    """Parse the stream-json lines from `proc.stdout` and emit unified events."""
    stop_emitted = False
    buffer:      list = []
    final_assistant_text: Optional[str] = None
    deadline = asyncio.get_event_loop().time() + timeout_s

    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            yield {"type": "error", "message": f"Claude Code subprocess timed out ({timeout_s}s)."}
            return
        try:
            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
        except asyncio.TimeoutError:
            yield {"type": "error", "message": f"Claude Code subprocess timed out ({timeout_s}s)."}
            return
        if not raw:
            break
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue   # debug log lines etc.

        etype   = event.get("type")
        subtype = event.get("subtype")

        # session/init ping — ignore
        if etype == "system" and subtype in ("init", "status"):
            continue

        # Streaming text delta
        if etype == "stream_event":
            inner = event.get("event") or {}
            if inner.get("type") == "content_block_delta":
                delta = inner.get("delta") or {}
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    if text:
                        buffer.append(text)
                        yield {"type": "text_delta", "text": text}
            continue

        # Full assembled assistant message — used as fallback if no partial-message
        # events ever fired (rare, but possible if --include-partial-messages was
        # rejected for some reason).
        if etype == "assistant":
            msg = event.get("message") or {}
            if event.get("error"):
                text_blocks = [b.get("text", "") for b in (msg.get("content") or [])
                                if b.get("type") == "text"]
                err = " ".join(text_blocks).strip() or "unknown error"
                yield {"type": "error", "message": _friendly_error(err)}
                return
            if not buffer:
                text_blocks = [b.get("text", "") for b in (msg.get("content") or [])
                                if b.get("type") == "text"]
                final_assistant_text = "".join(text_blocks)
            continue

        # Terminal "result" event
        if etype == "result":
            if event.get("is_error"):
                yield {"type": "error", "message": _friendly_error(str(event.get("result") or "error"))}
                return
            stop_reason = event.get("stop_reason")
            usage = event.get("usage") or {}
            # If we never streamed any deltas, flush the full assistant text now
            if not buffer and final_assistant_text:
                yield {"type": "text_delta", "text": final_assistant_text}
            yield {
                "type":        "stop",
                "stop_reason": stop_reason,
                "usage": {
                    "input_tokens":  int(usage.get("input_tokens")  or 0),
                    "output_tokens": int(usage.get("output_tokens") or 0),
                },
            }
            stop_emitted = True
            continue

    # If the process exited without emitting a `result`, infer stop from exit code
    rc = await proc.wait()
    if not stop_emitted:
        if rc != 0:
            err = (await proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="replace")
            yield {"type": "error",
                   "message": _friendly_error(err.strip()
                       or f"claude exited with code {rc} and no output.")}
        else:
            yield {"type": "stop", "stop_reason": "end_turn",
                   "usage": {"input_tokens": 0, "output_tokens": 0}}


def _friendly_error(text: str) -> str:
    """Map known Claude Code error strings to clearer messages for clients."""
    t = (text or "").lower()
    if "not logged in" in t or "please run /login" in t:
        return ("Claude Code is not logged in. Run `claude /login` on the host "
                "where the bridge is running, or set ANTHROPIC_API_KEY in its environment.")
    if "authentication_failed" in t or "401" in t:
        return "Claude Code authentication failed. Re-run `claude /login`."
    if "rate" in t and "limit" in t:
        return "Rate-limited by Anthropic. Wait a moment and retry."
    return f"Claude Code error: {text.strip()}"
