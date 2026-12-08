"""What a session's records say: its tool calls, the skills it was shown, where it ran, where its file tools pointed."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

PATH_KEYS = ("file_path", "path", "notebook_path", "pattern")
ToolCall = Tuple[str, Dict[str, object]]


def records(transcript: str) -> List[Dict[str, object]]:
    found: List[Dict[str, object]] = []
    for line in transcript.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            found.append(record)
    return found


def tool_calls(transcript: str) -> List[ToolCall]:
    """Every tool call of a session, in order: the tool's name and its input."""
    calls: List[ToolCall] = []
    for record in records(transcript):
        message = record.get("message")
        content = message.get("content") if record.get("type") == "assistant" and isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tool_input = block.get("input")
                calls.append((str(block.get("name", "")), tool_input if isinstance(tool_input, dict) else {}))
    return calls


def skills_listed(transcript: str) -> List[str]:
    """The names in every skill listing the session was sent."""
    names: List[str] = []
    for record in records(transcript):
        attachment = record.get("attachment")
        if isinstance(attachment, dict) and attachment.get("type") == "skill_listing":
            listed = attachment.get("names")
            names += [str(name) for name in (listed if isinstance(listed, list) else []) if name not in names]
    return names


def ran_in(transcript: str) -> Optional[Path]:
    """The directory the session ran in, as its own records name it."""
    for record in records(transcript):
        directory = record.get("cwd")
        if isinstance(directory, str) and directory.startswith("/"):
            return Path(directory)
    return None


def roots_of(work: Path, plugins: Path, transcript: Optional[str]) -> List[Path]:
    """Where a session's file tools may point: the directory it ran in and the plugin copy of its batch.

    The session's own records name the directory, so a batch scores the same after its records are moved.
    A session that left no such record is held to where its records lie now.
    """
    directory = ran_in(transcript or "")
    if directory is None or len(directory.parents) < 3:
        return [work, plugins]
    return [directory, directory.parents[2] / "plugins"]


def paths_outside(calls: Iterable[ToolCall], roots: Sequence[Path]) -> List[str]:
    """The absolute paths a session's file tools were pointed at that lie under none of the roots."""
    allowed = sorted({text for root in roots for text in (str(root), str(root.resolve()))})
    outside: List[str] = []
    for name, tool_input in calls:
        if name.startswith("mcp__"):
            continue
        for key in PATH_KEYS:
            value = tool_input.get(key)
            if not isinstance(value, str) or not value.startswith("/"):
                continue
            if not any(value == root or value.startswith(root + "/") for root in allowed):
                outside.append("%s %s" % (name, value))
    return outside


def read_json(file: Path) -> Optional[Dict[str, object]]:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def strings(value: object) -> List[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0
