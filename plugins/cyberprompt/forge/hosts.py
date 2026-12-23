"""What differs between Claude Code, Codex and agy: input, history and output."""
import json
import re

from .provenance import machine_tag

_TAIL = 3_000_000
_AGY_REQUEST = re.compile(r"<USER_REQUEST>\n?(.*?)\n?</USER_REQUEST>", re.S)


def transcript(path):
    """The last few megabytes of a session's JSONL, skipping unreadable lines."""
    rows = []
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            start = max(0, f.tell() - _TAIL)
            f.seek(start)
            lines = f.read().split(b"\n")[1 if start else 0:]
    except (OSError, TypeError):
        return rows
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def first_row(path):
    try:
        with open(path, encoding="utf-8") as f:
            row = json.loads(f.readline())
            return row if isinstance(row, dict) else {}
    except (OSError, TypeError, ValueError):
        return {}


def _texts(content, *kinds):
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or []
                     if isinstance(c, dict) and c.get("type") in kinds)


def _turns(host, rows):
    for r in rows:
        if host == "claude":
            if r.get("isMeta") or r.get("isSidechain") or r.get("isCompactSummary"):
                continue
            msg = r.get("message") or {}
            if r.get("type") == "user" and isinstance(msg.get("content"), str):
                yield "operator", msg["content"]
            elif r.get("type") == "assistant":
                yield "assistant", _texts(msg.get("content"), "text")
        elif host == "codex":
            p = r.get("payload") or {}
            if r.get("type") == "response_item" and p.get("type") == "message":
                if p.get("role") == "user":
                    yield "operator", _texts(p.get("content"), "input_text")
                elif p.get("role") == "assistant":
                    yield "assistant", _texts(p.get("content"), "output_text")
        else:
            text = r.get("content") if isinstance(r.get("content"), str) else ""
            if r.get("type") == "USER_INPUT":
                m = _AGY_REQUEST.search(text)
                yield "operator", m.group(1) if m else text
            elif r.get("type") == "PLANNER_RESPONSE" and r.get("status") == "DONE":
                yield "assistant", text


def _short(text, head, tail):
    return text if len(text) <= head + tail + 20 else f"{text[:head]} […] {text[-tail:]}"


def history(host, rows, prompt, turns):
    """The person's last few prompts and the last reply, to resolve "it" and "that"."""
    said, reply = [], None
    for role, text in _turns(host, rows):
        text = text.strip()
        if not text:
            continue
        if role == "assistant":
            reply = text
        elif (text != prompt.strip() and text[0] not in "/!#" and not machine_tag(text)
              and not text.startswith("# AGENTS.md") and said[-1:] != [text]):
            said.append(text)
    out = [{"role": "operator", "text": _short(t, 300, 180)} for t in said[-turns:]] if turns else []
    if turns and reply:
        out.append({"role": "assistant", "text": _short(reply, 480, 200)})
    return out


def target_model(host, payload, rows):
    if host == "codex":
        return payload.get("model") or "gpt"
    if host == "agy":
        return payload.get("modelName") or "gemini"
    for r in reversed(rows):
        model = (r.get("message") or {}).get("model") if r.get("type") == "assistant" else None
        if model and model.startswith("claude"):
            return model
    return "claude"


def is_new_agy_turn(payload, rows):
    """agy runs the hook before every model call; act only on a fresh user message."""
    if payload.get("invocationNum", 0) != 0:
        return False
    kinds = [r.get("type") for r in rows if r.get("type") in ("USER_INPUT", "PLANNER_RESPONSE", "SYSTEM_MESSAGE")]
    return not kinds or kinds[-1] == "USER_INPUT"


def reply(host, *, context=None, notice=None):
    """The JSON a hook prints: context for the model, notice for the person."""
    if host == "agy":
        message = {"systemMessage": context or ""}
        if notice:
            message["metadata"] = {"user_markdown": notice}
        return {"injectSteps": [{"systemMessage": message}]} if context or notice else {}
    out = {}
    if context:
        out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit", "additionalContext": context}
    if notice:
        out["systemMessage"] = notice
        if host == "claude":
            out["suppressOutput"] = True
    return out
