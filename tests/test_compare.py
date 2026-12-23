import pytest

from previdence.compare import Capture, classify, normalize
from previdence.config import Rule


def cap(out=b"", code=0, err=b"", files=None, error=None):
    return Capture(code, out, err, files or {}, error)


ROOTS = ("/b", "/b", "/h")


@pytest.mark.parametrize(
    "b1,b2,head,status",
    [
        (cap(b"1"), cap(b"1"), cap(b"1"), "unchanged"),
        (cap(b"1"), cap(b"1"), cap(b"2"), "changed"),
        (cap(b"1"), cap(b"2"), cap(b"1"), "unstable"),
        (cap(error="x"), cap(error="x"), cap(b"1"), "new"),
        (cap(b"1"), cap(b"1"), cap(error="x"), "failed"),
        (cap(error="x"), cap(error="x"), cap(error="x"), "failed"),
        (cap(error="x"), cap(b"1"), cap(b"1"), "unstable"),
        (cap(b"\xff\x00"), cap(b"\xff\x00"), cap(b"\xff\x01"), "changed"),
    ],
)
def test_classify(b1, b2, head, status):
    assert classify(b1, b2, head, [], ROOTS)[0] == status


@pytest.mark.parametrize(
    "base,head",
    [
        (cap(code=0), cap(code=1)),
        (cap(err=b"a"), cap(err=b"b")),
        (cap(files={"f": b"1"}), cap(files={"f": b"2"})),
        (cap(files={}), cap(files={"f": b"1"})),
        (cap(files={"f": b"1"}), cap(files={})),
    ],
)
def test_every_captured_part_counts(base, head):
    status, diff = classify(base, base, head, [], ROOTS)
    assert status == "changed" and diff


def test_diff_text():
    assert "-old\n+new" in classify(cap(b"old\n"), cap(b"old\n"), cap(b"new\n"), [], ROOTS)[1]
    assert "binary content differs" in classify(cap(b"\xff"), cap(b"\xff"), cap(b"\xfe"), [], ROOTS)[1]


def test_line_ending_change_has_a_visible_diff():
    status, diff = classify(cap(b"a\n"), cap(b"a\n"), cap(b"a"), [], ROOTS)
    assert status == "changed" and diff


def test_normalize_rules_and_root():
    rules = [Rule(r"\d{4}-\d{2}-\d{2}", "<date>")]
    assert normalize(b"/w/head/a.py 2026-01-01", rules, "/w/head") == b"<root>/a.py <date>"


def test_normalize_windows_root_in_either_slash_style():
    assert normalize(b"C:\\w\\h\\a.py C:/w/h/b.py", [], "C:\\w\\h") == b"<root>\\a.py <root>/b.py"
