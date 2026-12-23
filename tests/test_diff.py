from conftest import git

from previdence.diff import changes


def test_added_removed_binary_and_mode_only(git_repo):
    repo, base, head = git_repo(
        {"a.py": "1\n2\n3\n", "gone.py": "x\n", "b.bin": b"\x00\x01", "m.sh": "x\n", "sp ace é.py": "1\n"},
        {
            "a.py": "1\nTWO\n3\n4\n",
            "gone.py": None,
            "b.bin": b"\x00\x02",
            "new.py": "y\n",
            "sp ace é.py": "2\n",
        },
    )
    git(repo, "update-index", "--chmod=+x", "m.sh")
    git(repo, "commit", "-qm", "mode")
    found = {c.path: c for c in changes(repo, base, "HEAD")}
    assert (found["a.py"].removed, found["a.py"].added) == ({2}, {2, 4})
    assert (found["gone.py"].removed, found["gone.py"].added) == ({1}, set())
    assert (found["new.py"].removed, found["new.py"].added) == (set(), {1})
    assert found["sp ace é.py"].added == {1}
    assert found["b.bin"].binary and not found["a.py"].binary
    assert "m.sh" in found


def test_a_changed_file_that_is_not_utf8(git_repo):
    repo, base, head = git_repo({"a.txt": b"caf\xe9\n"}, {"a.txt": b"caf\xe9s\n"})
    [change] = changes(repo, base, head)
    assert (change.path, change.added) == ("a.txt", {1})
