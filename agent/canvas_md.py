"""Convert Slack mrkdwn to standard Markdown for Slack Canvas documents.

Chat messages use Slack mrkdwn (`*bold*`, `<url|label>` links, `•` bullets),
but the Canvas API's `document_content.markdown` expects standard Markdown
(`**bold**`, `[label](url)`, `-` bullets). Feeding raw Slack mrkdwn into a
Canvas renders links and bold literally, which looks broken. Normalize here so
one stored markdown string serves both surfaces.
"""

from __future__ import annotations

import re

_SLACK_LINK_LABELLED = re.compile(r"<(https?://[^|>]+)\|([^>]+)>")
_SLACK_LINK_BARE = re.compile(r"<(https?://[^>]+)>")
# Single-asterisk bold, not already part of a `**` and not a bullet/list marker.
_SLACK_BOLD = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")


def _convert_line(line: str) -> str:
    # Links first so bold conversion never touches the URL or label brackets.
    line = _SLACK_LINK_LABELLED.sub(r"[\2](\1)", line)
    line = _SLACK_LINK_BARE.sub(r"\1", line)
    # Slack bullet glyph -> Markdown list item.
    stripped = line.lstrip()
    indent = line[: len(line) - len(stripped)]
    if stripped.startswith("• "):
        line = f"{indent}- {stripped[2:]}"
        stripped = line.lstrip()
        indent = line[: len(line) - len(stripped)]
    # Slack single-asterisk bold -> Markdown double-asterisk bold.
    line = _SLACK_BOLD.sub(r"**\1**", line)
    return line


def to_canvas_markdown(md: str) -> str:
    """Return `md` with Slack mrkdwn normalized to standard Markdown.

    Idempotent on already-standard Markdown: `[a](b)` and `**b**` are left
    untouched because the Slack-specific patterns do not match them.
    """
    if not md:
        return md
    return "\n".join(_convert_line(ln) for ln in md.split("\n"))
