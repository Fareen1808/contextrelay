import json
from pathlib import Path

from app.shared_import import extract_share_page

FIXTURE = Path(__file__).parent / "fixtures/octane-sanitized.html"


def page(rows, frames=(), *, streaming=False):
    markup = []
    for key, role, text in rows:
        attribute = "data-user-message-copy" if role == "user" else "data-assistant-markdown-root"
        identifier = f' id="{key}"' if key else ""
        markup.append(f'<li{identifier} data-message-role="{role}"><div {attribute}>{text}</div></li>')
    data = {"streaming": streaming, "rows": [{"frame": frame} for frame in frames]}
    return '<ol data-conversation-transcript>' + "".join(markup) + '</ol>' + (
        f'<script id="octane-conversation-transcript" type="application/json">{json.dumps(data)}</script>'
    )


def test_sanitized_capture_preserves_structure_and_ignores_recovery_controls():
    result = extract_share_page(FIXTURE.read_text())
    assert len(result.messages) == 8
    assert [message.role for message in result.messages] == ["user", "assistant"] * 4
    assert [message.id for message in result.messages] == [f"fixture-{i}" for i in range(1, 9)]
    assert result.parser == "json+dom" and not result.warnings
    answer = result.messages[1].content
    assert "## Answer" in answer
    assert "First paragraph.\n\nSecond paragraph." in answer
    assert "- Item" in answer and "| Key | Value |" in answer
    assert "```python\nwidget_id = 42\n```" in answer
    assert all("Copy" not in m.content and "Recovery notice" not in m.content for m in result.messages)


def test_subset_duplicates_fragments_idless_and_chronology():
    result = extract_share_page(page([
        ("u", "user", "<p>Repeat</p>"),
        ("a", "assistant", "<p>First fragment</p>"),
        ("a", "assistant", "<p>First fragment</p>"),
        ("a", "assistant", "<p>Second fragment</p>"),
        (None, "user", "<p>Repeat</p>"),
        (None, "user", "<p>Repeat</p>"),
    ], [{"id": "u", "role": "user", "text": "Repeat"}, {"id": "a", "role": "assistant"}]))
    assert [message.id for message in result.messages] == ["u", "a", "shared-3", "shared-4"]
    assert [message.order for message in result.messages] == list(range(4))
    assert result.messages[1].content == "First fragment\n\nSecond fragment"
    assert "identifier" in " ".join(result.warnings)
    assert [message.content for message in result.messages if message.role == "user"] == ["Repeat"] * 3


def test_streaming_conflict_and_attachment_metadata():
    result = extract_share_page(page([
        ("u", "user", "<p>Visible prompt</p>"),
        ("a", "assistant", "<p>Partial response</p>"),
    ], [
        {"id": "u", "role": "user", "text": "Different prompt", "fileAttachments": [
            {"fileName": "sample.txt", "mimeType": "text/plain", "sizeBytes": 12, "url": "https://example.invalid/file"},
        ]},
        {"id": "a", "role": "assistant", "isStreaming": True},
    ], streaming=True))
    assert result.messages[0].content == "Visible prompt"
    assert result.messages[0].metadata["attachments"] == [{"kind": "file", "name": "sample.txt", "media_type": "text/plain", "size": 12}]
    assert any("still loading" in warning for warning in result.warnings)
    assert any("differed" in warning for warning in result.warnings)


def test_nested_duplicate_keeps_only_outer_answer():
    result = extract_share_page(page([
        ("a", "assistant", '<p>Visible answer</p><ol><li id="a" data-message-role="assistant"><p data-assistant-markdown-root>Duplicate UI</p></li></ol>'),
    ]))
    assert [message.content for message in result.messages] == ["Visible answer"]


def test_json_only_text_is_kept_between_visible_anchors_and_warned():
    result = extract_share_page(page([
        ("u1", "user", "<p>First</p>"),
        ("u2", "user", "<p>Third</p>"),
    ], [
        {"id": "u1", "role": "user", "text": "First"},
        {"id": "a1", "role": "assistant", "text": "Second"},
        {"id": "u2", "role": "user", "text": "Third"},
    ]))
    assert [message.content for message in result.messages] == ["First", "Second", "Third"]
    assert any("visible match" in warning for warning in result.warnings)


def test_writing_block_controls_and_renderer_directives_are_removed():
    result = extract_share_page(page([
        ("a1", "assistant", '<section data-assistant-writing-block><header data-conversation-part>Writing</header>'
                              '<p>Rendered answer</p></section>'),
        ("a2", "assistant", '<p>:::writing{variant="standard" id="renderer-id"}Draft text:::</p>'),
    ]))
    assert [message.content for message in result.messages] == ["Rendered answer", "Draft text"]
