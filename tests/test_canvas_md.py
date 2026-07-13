from agent.canvas_md import to_canvas_markdown


def test_slack_link_becomes_markdown_link():
    out = to_canvas_markdown("• <https://x.slack.com/p1|PM in #general> — killed it")
    assert "[PM in #general](https://x.slack.com/p1)" in out
    assert "<https://" not in out
    assert out.lstrip().startswith("- ")


def test_single_asterisk_bold_becomes_double():
    out = to_canvas_markdown("Status: *decided* now")
    assert "**decided**" in out
    assert "*decided*" not in out.replace("**decided**", "")


def test_headings_and_standard_markdown_untouched():
    src = "# Decision Record\n\n## Decision\nWe shipped [docs](https://d) and **kept** it."
    out = to_canvas_markdown(src)
    assert "# Decision Record" in out
    assert "## Decision" in out
    assert "[docs](https://d)" in out
    assert "**kept**" in out


def test_bare_link_unwrapped():
    assert to_canvas_markdown("see <https://a.b/c>") == "see https://a.b/c"


def test_empty_is_safe():
    assert to_canvas_markdown("") == ""
