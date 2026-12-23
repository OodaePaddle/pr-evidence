from previdence.report import Result, ScenarioResult, render_html, render_markdown


def result(**kw):
    base = dict(
        base_sha="a" * 40,
        head_sha="b" * 40,
        scenarios=[],
        test_ok=True,
        lint_ok=True,
        changed_files=[],
        uncovered={},
        unmeasured=[],
        config_changed=False,
        expected=[],
        label="risk: high",
        reasons=[],
    )
    return Result(**(base | kw))


def test_html_escapes_diffs_and_names():
    html = render_html(result(scenarios=[ScenarioResult("<b>n", "changed", "+<script>x</script>")]))
    assert "<script>" not in html and "&lt;script&gt;" in html and "<b>n" not in html


def test_markdown_cannot_mention_or_leak_diffs():
    md = render_markdown(
        result(
            scenarios=[ScenarioResult("`x`\n@someone", "changed", "SECRET-DIFF")],
            uncovered={"a`@me\n.py": ["head:1"]},
            unmeasured=["@org/q.sql"],
            reasons=["scenario `@y` changed"],
        )
    )
    assert "SECRET-DIFF" not in md
    for line in md.splitlines():
        outside_code = "".join(line.split("`")[::2])
        assert "@" not in outside_code, line


def test_config_change_is_at_the_top():
    md = render_markdown(result(config_changed=True))
    assert md.index("scenarios or config changed") < md.index("| Scenario")
