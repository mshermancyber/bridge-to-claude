"""FastAPI app exposing OpenAI-compatible /v1 endpoints, backed by Claude Code."""
from __future__ import annotations

import asyncio
import hmac
import json
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from loguru import logger

from . import __version__
from .claude_client import claude_binary_available, stream_claude
from .config import BridgeConfig
from .translate import (
    CLAUDE_MODEL_IDS, map_stop_reason, openai_messages_to_claude, resolve_model,
)


def create_app(cfg: BridgeConfig) -> FastAPI:
    """Construct the FastAPI app bound to the given BridgeConfig."""
    app = FastAPI(
        title="Bridge to Claude",
        version=__version__,
        description="OpenAI-compatible HTTP gateway that relays through Claude Code.",
    )

    # Permissive CORS — this gateway is meant for localhost / LAN use; browser
    # apps (OpenWebUI etc.) talking to it need the headers. Tighten via reverse
    # proxy if you front it.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Auth helper ───────────────────────────────────────────────────────
    def _check_auth(authorization: Optional[str]) -> None:
        if not cfg.api_key:
            return
        expected = f"Bearer {cfg.api_key}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail={
                "error": {
                    "message": "Invalid API key.",
                    "type": "invalid_request_error",
                    "code": "invalid_api_key",
                }
            })

    # ── /health ───────────────────────────────────────────────────────────
    @app.get("/health")
    async def health():
        binary_ok = claude_binary_available(cfg.claude_binary)
        return {
            "status":         "ok" if binary_ok else "degraded",
            "version":        __version__,
            "claude_binary":  cfg.claude_binary,
            "claude_present": binary_ok,
            "default_model":  cfg.default_model,
        }

    # ── /v1/models ────────────────────────────────────────────────────────
    @app.get("/v1/models")
    async def list_models(authorization: Optional[str] = Header(None)):
        _check_auth(authorization)
        created = int(time.time())
        return {
            "object": "list",
            "data": [
                {"id": mid, "object": "model", "created": created, "owned_by": "anthropic"}
                for mid in sorted(CLAUDE_MODEL_IDS)
            ],
        }

    # ── /v1/chat/completions ──────────────────────────────────────────────
    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request,
                                authorization: Optional[str] = Header(None)):
        _check_auth(authorization)
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise HTTPException(400, "Body is not valid JSON.")
        if not isinstance(body, dict):
            raise HTTPException(400, "Body must be a JSON object.")

        messages = body.get("messages") or []
        if not isinstance(messages, list) or not messages:
            raise HTTPException(400, "`messages` must be a non-empty array.")

        requested_model = body.get("model") or cfg.default_model
        claude_model    = resolve_model(requested_model, cfg.default_model)
        stream          = bool(body.get("stream", False))
        max_tokens      = body.get("max_tokens")
        if max_tokens is not None:
            try:
                max_tokens = max(1, min(int(max_tokens), cfg.max_tokens_cap))
            except (TypeError, ValueError):
                max_tokens = None

        system_prompt, user_prompt = openai_messages_to_claude(messages)
        if not user_prompt:
            raise HTTPException(400, "No user message found in `messages`.")

        logger.info(
            f"chat.completions  client_model={requested_model}  →  claude_model={claude_model}  "
            f"messages={len(messages)}  stream={stream}  user_prompt_len={len(user_prompt)}  "
            f"system_prompt_len={len(system_prompt)}"
        )

        if stream:
            return StreamingResponse(
                _sse_stream(cfg, claude_model, user_prompt, system_prompt,
                            requested_model_for_response=requested_model,
                            max_tokens=max_tokens),
                media_type="text/event-stream",
            )

        # Non-streaming: collect all deltas before responding
        full_text = []
        stop_reason: Optional[str] = None
        usage = {"input_tokens": 0, "output_tokens": 0}
        async for ev in stream_claude(cfg, claude_model, user_prompt, system_prompt, max_tokens):
            if ev["type"] == "text_delta":
                full_text.append(ev["text"])
            elif ev["type"] == "stop":
                stop_reason = ev.get("stop_reason")
                usage = ev.get("usage") or usage
            elif ev["type"] == "error":
                raise HTTPException(502, detail={
                    "error": {"message": ev["message"], "type": "upstream_error"}
                })

        finish_reason = map_stop_reason(stop_reason)
        return JSONResponse({
            "id":      f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "object":  "chat.completion",
            "created": int(time.time()),
            "model":   requested_model,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": "".join(full_text)},
                "finish_reason": finish_reason,
            }],
            "usage": {
                "prompt_tokens":     usage.get("input_tokens",  0),
                "completion_tokens": usage.get("output_tokens", 0),
                "total_tokens":      usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
            },
        })

    return app


# ── SSE stream generator ────────────────────────────────────────────────
async def _sse_stream(cfg:           BridgeConfig,
                       claude_model:  str,
                       user_prompt:   str,
                       system_prompt: str,
                       requested_model_for_response: str,
                       max_tokens:    Optional[int]):
    """Yield OpenAI-style Server-Sent Events for /v1/chat/completions?stream=true."""
    chat_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())

    def _envelope(delta: Dict[str, Any], finish_reason: Optional[str] = None) -> str:
        chunk = {
            "id":      chat_id,
            "object":  "chat.completion.chunk",
            "created": created,
            "model":   requested_model_for_response,
            "choices": [{
                "index":         0,
                "delta":         delta,
                "finish_reason": finish_reason,
            }],
        }
        return f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

    # First chunk announces the role
    yield _envelope({"role": "assistant"})

    stop_reason: Optional[str] = None
    error_msg:   Optional[str] = None
    try:
        async for ev in stream_claude(cfg, claude_model, user_prompt, system_prompt, max_tokens):
            if ev["type"] == "text_delta":
                yield _envelope({"content": ev["text"]})
            elif ev["type"] == "stop":
                stop_reason = ev.get("stop_reason")
            elif ev["type"] == "error":
                error_msg = ev["message"]
                break
    except asyncio.CancelledError:
        # Client disconnected mid-stream — propagate via finish_reason
        stop_reason = "stop"
        raise

    if error_msg:
        # Surface error inside the SSE stream — OpenAI tooling generally
        # handles `{error: {...}}` payloads inside `data:` lines.
        err_chunk = {"error": {"message": error_msg, "type": "upstream_error"}}
        yield f"data: {json.dumps(err_chunk)}\n\n"

    # Closing chunk with finish_reason
    yield _envelope({}, finish_reason=map_stop_reason(stop_reason))
    yield "data: [DONE]\n\n"
