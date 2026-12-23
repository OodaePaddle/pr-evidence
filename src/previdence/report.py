import html
import json
from dataclasses import asdict, dataclass, field

MARKER = "<!-- pr-evidence -->"


@dataclass
class ScenarioResult:
    name: str
    status: str
    diff: str


@dataclass
class Result:
    base_sha: str
    head_sha: str
    scenarios: list[ScenarioResult]
    test_ok: bool | None
    lint_ok: bool | None
    changed_files: list[str]
    uncovered: dict[str, list[str]]
    unmeasured: list[str]
    config_changed: bool
    expected: list[str]
    label: str
    reasons: list[str] = field(default_factory=list)
    rules_version: int = 1
    exempt: list[str] = field(default_factory=list)  # added tests and scenarios, skipped by the file rules
    edited_tests: list[str] = field(default_factory=list)
    broken_on_base: list[str] = field(default_factory=list)  # old scenarios that only run on head

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Result":
        data = json.loads(text)
        data["scenarios"] = [ScenarioResult(**s) for s in data["scenarios"]]
        return cls(**data)


def _code(text: str) -> str:
    """A code span the text cannot break out of, so it cannot mention anyone or add markup."""
    clean = text.replace("`", "").replace("\r", " ").replace("\n", " ").replace("|", "/")
    return f"`{clean}`"


def _check(value: bool | None) -> str:
    return {True: "passed", False: "FAILED", None: "not configured"}[value]


def render_markdown(r: Result) -> str:
    out = [MARKER, f"## PR Evidence: {_code(r.label)}", ""]
    if r.config_changed:
        out += ["**The scenarios or config changed in this PR. Check them first.**", ""]
    # Reasons quote file and scenario names, so each goes in one code span.
    out += [f"- {_code(reason)}" for reason in r.reasons]
    out += [
        "",
        f"Tests: {_check(r.test_ok)}. Lint: {_check(r.lint_ok)}.",
        "",
        "| Scenario | Result |",
        "|---|---|",
    ]
    out += [f"| {_code(s.name)} | {_code(s.status)} |" for s in r.scenarios]
    if r.uncovered:
        out += ["", "**Changed lines no scenario ran**", ""]
        out += [f"- {_code(path)}: {_code(', '.join(lines))}" for path, lines in r.uncovered.items()]
    if r.unmeasured:
        out += ["", "**Coverage unavailable**", ""]
        out += [f"- {_code(path)}" for path in r.unmeasured]
    out += [
        "",
        f"Compared {_code(r.base_sha[:12])} with {_code(r.head_sha[:12])}. "
        f"Risk rules version {int(r.rules_version)}. `low` means the checks found nothing, "
        "not that the change is harmless.",
    ]
    return "\n".join(out) + "\n"


def render_html(r: Result) -> str:
    e = html.escape
    out = [
        "<!doctype html><meta charset='utf-8'><title>PR Evidence</title>",
        "<style>body{font-family:sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem}"
        "pre{background:#f4f4f4;padding:1rem;overflow:auto}</style>",
        f"<h1>PR Evidence: {e(r.label)}</h1>",
    ]
    if r.config_changed:
        out.append("<p><strong>The scenarios or config changed in this PR. Check them first.</strong></p>")
    out.append("<ul>" + "".join(f"<li>{e(x)}</li>" for x in r.reasons) + "</ul>")
    out.append(f"<p>Tests: {_check(r.test_ok)}. Lint: {_check(r.lint_ok)}.</p>")
    for s in r.scenarios:
        out.append(f"<h2>{e(s.name)}: {e(s.status)}</h2>")
        if s.diff:
            out.append(f"<pre>{e(s.diff)}</pre>")
    if r.uncovered:
        out.append("<h2>Changed lines no scenario ran</h2><ul>")
        out += [f"<li>{e(p)}: {e(', '.join(lines))}</li>" for p, lines in r.uncovered.items()]
        out.append("</ul>")
    if r.unmeasured:
        out.append(
            "<h2>Coverage unavailable</h2><ul>" + "".join(f"<li>{e(p)}</li>" for p in r.unmeasured) + "</ul>"
        )
    return "\n".join(out) + "\n"
