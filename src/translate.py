"""OpenAI ↔ Claude format translation.

OpenAI Chat Completions speaks `messages: [{role, content}, …]` arrays where
the caller owns conversation history. Claude Code's `-p` flag takes a single
prompt. We flatten the OpenAI history into:
    1. A composite system prompt   →  --append-system-prompt
    2. The final user message       →  -p <prompt>

Earlier user/assistant turns are folded into the system prompt as a
"Previous conversation:" preamble. This is the simplest correct mapping
for a stateless gateway; the client (VS Code / Continue / OpenWebUI) is
the source of truth for conversation state.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple


# ── Model name resolution ─────────────────────────────────────────────────
CLAUDE_MODEL_IDS = {
    "claude-opus-4-8",
    "claude-opus-4-7",
    "claude-opus-4-6",
    "claude-opus-4-5",
    "claude-sonnet-4-6",
    "claude-sonnet-4-5",
    "claude-haiku-4-5-20251001",
}

# Short aliases — convenient for clients that let the user type freely.
ALIASES: Dict[str, str] = {
    "opus":   "claude-opus-4-7",
    "sonnet": "claude-sonnet-4-6",
    "haiku":  "claude-haiku-4-5-20251001",
}

# Map common OpenAI model names → Claude IDs so editor extensions that
# hardcode "gpt-4" / "gpt-3.5-turbo" still route to a sensible Claude model.
OPENAI_FALLBACK: Dict[str, str] = {
    "gpt-4":             "claude-opus-4-7",
    "gpt-4-turbo":       "claude-opus-4-7",
    "gpt-4o":            "claude-opus-4-7",
    "gpt-4-32k":         "claude-opus-4-7",
    "gpt-4o-mini":       "claude-haiku-4-5-20251001",
    "gpt-3.5-turbo":     "claude-sonnet-4-6",
    "gpt-3.5-turbo-16k": "claude-sonnet-4-6",
}


def resolve_model(requested: str, default: str) -> str:
    """Map a model name from the OpenAI client to a Claude model ID."""
    if not requested:
        return default
    if requested in CLAUDE_MODEL_IDS:
        return requested
    lower = requested.lower()
    if lower in ALIASES:
        return ALIASES[lower]
    if lower in OPENAI_FALLBACK:
        return OPENAI_FALLBACK[lower]
    # `claude-*` prefix accepted even if not in our known set — let Claude
    # Code itself decide whether the model is valid (it will surface a
    # clearer error than we can).
    if requested.startswith("claude-"):
        return requested
    return default


# ── Message-array → claude args ───────────────────────────────────────────
def _content_to_text(content: Any) -> str:
    """Flatten OpenAI multimodal content arrays to plain text.

    OpenAI's vision API uses `content: [{type:'text',text:'…'}, {type:'image_url',…}]`.
    Claude Code's -p mode is text-only; image blocks are dropped here.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(content or "")


def openai_messages_to_claude(messages: List[Dict[str, Any]]) -> Tuple[str, str]:
    """Convert an OpenAI `messages` array to (system_prompt, user_prompt).

    Returns:
        (system_prompt, user_prompt) — system_prompt goes to
        --append-system-prompt, user_prompt becomes the -p argument.
    """
    system_parts: List[str] = []
    transcript:   List[str] = []
    last_user_msg = ""

    for m in messages or []:
        if not isinstance(m, dict):
            continue
        role = (m.get("role") or "").lower()
        content = _content_to_text(m.get("content"))
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        elif role == "user":
            if last_user_msg:
                transcript.append(f"User: {last_user_msg}")
            last_user_msg = content
        elif role == "assistant":
            transcript.append(f"Assistant: {content}")
        # 'tool' / 'function' roles are dropped — Claude Code's relay
        # mode doesn't surface tool-use back through this gateway.

    system_prompt = "\n\n".join(system_parts).strip()
    if transcript:
        preamble = "Previous conversation (the client is replaying full history per request):"
        joined = "\n\n".join(transcript)
        if system_prompt:
            system_prompt = f"{system_prompt}\n\n{preamble}\n{joined}"
        else:
            system_prompt = f"{preamble}\n{joined}"

    return system_prompt, last_user_msg


# ── Stop-reason mapping ──────────────────────────────────────────────────
def map_stop_reason(claude_reason: Any) -> str:
    """Translate Claude's stop_reason to OpenAI's finish_reason vocabulary."""
    if not claude_reason:
        return "stop"
    r = str(claude_reason).lower()
    if r in ("end_turn", "stop_sequence"):
        return "stop"
    if r == "max_tokens":
        return "length"
    if r in ("tool_use", "function_call"):
        return "tool_calls"
    return "stop"
