import difflib
import re
from dataclasses import dataclass, field

from .config import Rule


@dataclass
class Capture:
    exit_code: int
    stdout: bytes
    stderr: bytes
    files: dict[str, bytes] = field(default_factory=dict)
    error: str | None = None  # set when the command could not be run to completion


def normalize(data: bytes, rules: list[Rule], root: str) -> bytes:
    for form in {root, root.replace("\\", "/")}:
        data = data.replace(form.encode(), b"<root>")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    for rule in rules:
        text = re.sub(rule.pattern, rule.replace, text)
    return text.encode("utf-8")


def _parts(c: Capture, rules: list[Rule], root: str) -> dict[str, bytes]:
    if c.error is not None:
        return {"error": normalize(c.error.encode(), rules, root)}
    parts = {
        "exit code": str(c.exit_code).encode(),
        "stdout": normalize(c.stdout, rules, root),
        "stderr": normalize(c.stderr, rules, root),
    }
    for name, data in c.files.items():
        parts[f"file {name}"] = normalize(data, rules, root)
    return parts


def _diff(old: dict[str, bytes], new: dict[str, bytes]) -> str:
    out = []
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        if a == b:
            continue
        if a is None or b is None:
            out.append(f"{key}: {'added' if a is None else 'removed'}")
        try:
            lines_a = (a or b"").decode("utf-8").splitlines(keepends=True)
            lines_b = (b or b"").decode("utf-8").splitlines(keepends=True)
        except UnicodeDecodeError:
            out.append(f"{key}: binary content differs")
            continue
        for line in difflib.unified_diff(lines_a, lines_b, f"base {key}", f"head {key}"):
            out.append(line.rstrip("\r\n"))
            if not line.endswith("\n") and not line.startswith(("---", "+++", "@@")):
                out.append("\\ no newline at end")
    return "\n".join(out)


def classify(
    base1: Capture, base2: Capture, head: Capture, rules: list[Rule], roots: tuple[str, str, str]
) -> tuple[str, str]:
    a, b, h = (_parts(c, rules, r) for c, r in zip((base1, base2, head), roots, strict=False))
    # Base failed both times: nothing to compare against, whatever the error text was.
    if base1.error is not None and base2.error is not None:
        return ("failed", h["error"].decode("utf-8", "replace")) if head.error is not None else ("new", "")
    if a != b:
        return "unstable", _diff(a, b)
    if head.error is not None:
        return "failed", h["error"].decode("utf-8", "replace")
    return ("unchanged", "") if a == h else ("changed", _diff(a, h))
