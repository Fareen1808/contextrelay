import json
import re
from typing import Literal

from pydantic import BaseModel

ROLE = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(user|human|assistant|chatgpt|claude|gemini|system|tool)(?:\*\*)?(?:\s*:\s*(?:\*\*)?|\s*$)(.*)$", re.I)


class Message(BaseModel):
    id: str
    role: str
    content: str
    order: int
    parent: str | None = None
    timestamp: float | str | None = None
    platform: str = "generic"
    metadata: dict = {}


def content_of(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return content_of(value.get("parts", value.get("text", "")))
    if isinstance(value, list):
        return "\n".join(filter(None, (content_of(part) for part in value)))
    return ""


def parse_text(text):
    messages = []
    role, lines, fence = "user", [], None
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        boundary = ROLE.match(line) if not fence and not marker else None
        if boundary:
            if "\n".join(lines).strip():
                messages.append({"role": role, "content": "\n".join(lines)})
            role, inline = boundary.groups()
            lines = [inline] if inline else []
        else:
            lines.append(line)
        if marker:
            symbol = marker.group(1)
            if not fence:
                fence = symbol
            elif symbol[0] == fence[0] and len(symbol) >= len(fence):
                fence = None
    if "\n".join(lines).strip():
        messages.append({"role": role, "content": "\n".join(lines)})
    return messages


def parse(text: str, kind: Literal["text", "json"], document=0, branch=None):
    raw = json.loads(text) if kind == "json" else parse_text(text)
    return parse_conversation(raw, document, branch)


def parse_conversation(raw, document=0, branch=None):
    documents = []
    if isinstance(raw, list) and raw and all(isinstance(item, dict) and "mapping" in item for item in raw):
        documents = [str(item.get("title") or f"Conversation {i + 1}") for i, item in enumerate(raw)]
        if document >= len(raw):
            raise ValueError("Unknown conversation in export")
        raw = raw[document]
    branches = []
    platform = "generic"
    if isinstance(raw, dict) and "mapping" in raw:
        mapping = raw["mapping"]
        if not isinstance(mapping, dict) or not mapping or not all(isinstance(node, dict) for node in mapping.values()):
            raise ValueError("Invalid ChatGPT conversation mapping")
        platform = "chatgpt"
        parents = {node.get("parent") for node in mapping.values() if isinstance(node.get("parent"), str)}
        branches = [key for key, node in mapping.items() if key not in parents and node.get("message")]
        selected = branch or raw.get("current_node") or next(iter(branches), None)
        if selected not in mapping or (branch and branch not in branches):
            raise ValueError("Unknown conversation branch")
        if selected not in branches:
            branches.append(selected)
        chain, seen = [], set()
        while selected is not None:
            if not isinstance(selected, str) or selected in seen or selected not in mapping:
                raise ValueError("Broken or cyclic conversation branch")
            seen.add(selected)
            node = mapping[selected]
            message = node.get("message")
            if isinstance(message, dict):
                chain.append({**message, "id": selected, "parent": node.get("parent")})
            selected = node.get("parent")
        raw = list(reversed(chain))
    elif isinstance(raw, dict):
        raw = raw.get("messages")
    if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
        raise ValueError("Expected a messages array or ChatGPT export")
    messages = []
    for item in raw:
        content = content_of(item.get("content", item.get("text")))
        if not content.strip():
            continue
        actor = item.get("author")
        role = str(item.get("role") or (actor.get("role") if isinstance(actor, dict) else None) or "user").lower()
        role = {"human": "user", "chatgpt": "assistant", "claude": "assistant", "gemini": "assistant"}.get(role, role)
        messages.append(Message(id=str(item.get("id") or f"m{len(messages)+1}"), content=content, role=role,
                                order=len(messages), parent=item.get("parent"),
                                timestamp=item.get("timestamp", item.get("create_time")), platform=platform))
    if not messages:
        raise ValueError("The conversation contains no readable messages")
    if len({message.id for message in messages}) != len(messages):
        raise ValueError("Message IDs must be unique within a conversation")
    return messages, branches, documents
