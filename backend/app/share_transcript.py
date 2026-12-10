"""Reconcile Octane's structured frames with the visible shared transcript."""

import json
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

from .ingest import Message

ROLES = {"user", "assistant"}
SELECTORS = {"user": "[data-user-message-copy]", "assistant": "[data-assistant-markdown-root]"}
UI = ("button, nav, script, style, svg, template, [hidden], [aria-hidden=true], [role=button], "
      "[data-assistant-writing-block] header[data-conversation-part]")
WRITING_BLOCK = re.compile(
    r'^:::writing[ 	]*\{[ 	]*variant="[^"\n]*"[ \t]+id="[^"\n]*"[ 	]*\}[ 	]*(.*?):::[ 	]*$',
    re.MULTILINE | re.DOTALL,
)


@dataclass
class Transcript:
    title: str
    messages: list[Message]
    parser: str
    warnings: list[str] = field(default_factory=list)


def attachment_metadata(frame):
    result = []
    for key, kind in (("attachments", "image"), ("fileAttachments", "file")):
        entries = frame.get(key)
        if not isinstance(entries, list):
            continue
        for item in entries:
            if not isinstance(item, dict):
                continue
            entry = {"kind": kind}
            for target, aliases in (
                ("name", ("name", "filename", "fileName", "title", "altText")),
                ("media_type", ("mimeType", "mime_type", "contentType")),
            ):
                value = next((item.get(alias) for alias in aliases if isinstance(item.get(alias), str)), None)
                if value:
                    entry[target] = value[:256]
            size = item.get("size", item.get("sizeBytes"))
            if type(size) is int and size >= 0:
                entry["size"] = size
            if entry not in result:
                result.append(entry)
    return result


def code_language(pre):
    code = pre.find("code")
    for node in (pre, code):
        if node:
            for value in node.get("class", []):
                if re.fullmatch(r"language-[\w+#.-]+", value):
                    return value.removeprefix("language-")
    return ""


class TranscriptMarkdown(MarkdownConverter):
    def convert_pre(self, el, text, parent_tags):
        code = el.get_text().removesuffix("\n")
        fence = "`" * max(3, 1 + max((len(match) for match in re.findall(r"`+", code)), default=0))
        return f"\n\n{fence}{code_language(el)}\n{code}\n{fence}\n\n"


def fragment(root):
    for control in root.select(UI):
        control.decompose()
    for link in root.select("a[href]"):
        if not re.match(r"^(https?://|mailto:|/|#)", link["href"], re.I):
            link.unwrap()
    for image in root.select("img"):
        image.decompose()  # Attachment contents are deliberately not downloaded.
    converter = TranscriptMarkdown(
        heading_style="ATX", bullets="-", strip=["span", "div"],
        escape_asterisks=False, escape_underscores=False,
    )
    markdown = converter.convert_soup(root).strip()
    # Renderer directives are stripped outside fenced code only.
    segments = []
    start = 0
    for code in re.finditer(r"(?ms)^(`{3,})[^\n]*\n.*?^\1[ \t]*$", markdown):
        segments.append(WRITING_BLOCK.sub(lambda match: match[1].strip(), markdown[start:code.start()]))
        segments.append(code[0])
        start = code.end()
    segments.append(WRITING_BLOCK.sub(lambda match: match[1].strip(), markdown[start:]))
    return "".join(segments)


def comparable(value):
    # Ignore presentation markers, retaining case and literal technical identifiers.
    value = re.sub(r"(?m)^\s*(?:```[^\n]*|#{1,6}\s+|[-*+]\s+|\d+\.\s+)", "", value)
    return " ".join(value.replace("`", "").replace("**", "").split())


def visible_rows(soup):
    transcript = soup.select_one("ol[data-conversation-transcript]")
    if transcript is None:
        return [], False
    rows = []
    for item in list(transcript.select("li[data-message-role]")):
        if item.attrs is None:
            continue
        role = item.get("data-message-role")
        if role not in ROLES or item.has_attr("data-conversation-recovery"):
            continue
        if item.find_parent("li", attrs={"data-message-role": True}):
            continue
        roots = [root for root in item.select(SELECTORS[role])
                 if root.find_parent("li", attrs={"data-message-role": True}) is item]
        root_ids = {id(root) for root in roots}
        roots = [root for root in roots if not any(id(parent) in root_ids for parent in root.parents)]
        for nested in item.select("li[data-message-role]"):
            nested.decompose()
        text = "\n\n".join(part for root in roots if (part := fragment(root)))
        rows.append((item.get("id"), role, text))
    busy = transcript.get("aria-busy") == "true" or bool(
        transcript.select_one('li[data-message-role][data-is-streaming=true], [data-streaming-placeholder=true]')
    )
    return rows, busy


def json_frames(soup):
    script = soup.select_one("script#octane-conversation-transcript")
    if script is None:
        return [], False, False
    try:
        data = json.loads(script.string or "")
        rows = data["rows"]
        if not isinstance(rows, list):
            raise ValueError("Invalid transcript rows")
    except (TypeError, ValueError, KeyError, RecursionError):
        return [], False, True
    frames = []
    loading = data.get("streaming") is True
    for row in rows:
        frame = row.get("frame") if isinstance(row, dict) else None
        if not isinstance(frame, dict) or frame.get("role") not in ROLES:
            continue
        loading |= frame.get("isStreaming") is True or frame.get("showStreamingPlaceholder") is True
        key = frame.get("id") or row.get("key")
        text = frame.get("text")
        frames.append((key if isinstance(key, str) else None, frame["role"],
                       text.strip() if isinstance(text, str) else "", attachment_metadata(frame)))
    return frames, loading, False


def parse_octane(soup):
    rows, busy = visible_rows(soup)
    frames, streaming, invalid = json_frames(soup)
    if not rows and not frames:
        return None
    warnings = []
    if busy or streaming:
        warnings.append("The transcript was still loading when extraction ended.")
    if invalid:
        warnings.append("The structured transcript could not be validated.")
    records = []
    used = {}
    reserved = {key for key, *_ in [*rows, *frames] if key}

    def add(key, role, text, attachments=None):
        if key in used:
            record = used[key]
            if record["role"] != role:
                warnings.append("A message identifier appeared with conflicting roles.")
            elif text and text not in record["parts"]:
                combined = "\n\n".join(record["parts"])
                if combined and text.startswith(combined):
                    record["parts"] = [text]
                elif not combined.startswith(text):
                    record["parts"].append(text)
            return
        if not key:
            index = len(records) + 1
            while f"shared-{index}" in reserved:
                index += 1
            key = f"shared-{index}"
            reserved.add(key)
        record = {"id": key, "role": role, "parts": [text] if text else [], "attachments": attachments or []}
        records.append(record)
        used[key] = record

    for key, role, text in rows:
        add(key, role, text)
    matched = set()
    matched_order = []
    missing = 0
    json_only = []
    dom_count = len(records)
    for key, role, text, attachments in frames:
        if key and key in used:
            record = used[key]
            if record["role"] != role:
                warnings.append("Structured and visible messages disagreed on a role.")
                continue
            if key not in matched:
                matched_order.append(key)
                matched.add(key)
            record["attachments"].extend(item for item in attachments if item not in record["attachments"])
            if text and record["parts"] and comparable(text) != comparable("\n\n".join(record["parts"])):
                warnings.append("Structured and visible text differed. The preview uses the visible text.")
            elif text and not record["parts"]:
                record["parts"].append(text)
                warnings.append("A structured message had no visible text to verify.")
        elif not dom_count:
            add(key, role, text, attachments)
        else:
            missing += 1
            if key and (text or attachments):
                json_only.append((key, role, text, attachments))
    if matched_order != [record["id"] for record in records if record["id"] in matched]:
        warnings.append("Structured and visible ordering differed. The preview follows the visible order.")
    if json_only:
        positions = {key: i for i, (key, *_) in enumerate(frames) if key}
        for key, role, text, attachments in json_only:
            known = key in used
            add(key, role, text, attachments)
            if known:
                continue
            added = records.pop()
            next_visible = next((index for index, record in enumerate(records)
                                 if record["id"] in matched and positions[record["id"]] > positions[key]), len(records))
            records.insert(next_visible, added)
        warnings.append("Some structured messages were included without a visible match.")
    if missing or (frames and dom_count and len(matched) < dom_count):
        warnings.append("Some transcript messages could not be matched by identifier. Review the preview for completeness.")
    if not dom_count:
        warnings.append("The visible transcript was unavailable for comparison.")
    if any(not record["parts"] and not record["attachments"] for record in records):
        warnings.append("One or more message containers did not include readable content.")
    title = soup.select_one('meta[property="og:title"]')
    title = (title.get("content") if title else None) or (soup.title.get_text() if soup.title else None)
    messages = [
        Message(id=record["id"], role=record["role"], order=i, platform="chatgpt",
                content="\n\n".join(record["parts"]) or "[Attachment metadata only]",
                metadata={"attachments": record["attachments"]} if record["attachments"] else {})
        for i, record in enumerate(record for record in records if record["parts"] or record["attachments"])
    ]
    return Transcript((title or "Shared ChatGPT conversation")[:160], messages,
                      "json+dom" if matched else "dom" if dom_count else "json",
                      list(dict.fromkeys(warnings)))
