import pytest

from previdence.config import ConfigError, Rule, Serve, load_config


def test_defaults():
    c = load_config("scenarios:\n  - {name: a, run: echo hi}\n")
    assert (c.test, c.lint, c.docs) == (None, None, [])


def test_full_config():
    c = load_config(
        "setup: s\nreset: r\ntest: t\nlint: l\nprotected: [p]\ndocs: ['*.md']\ntests: ['tests/**']\n"
        "serve: {command: c, ready: 'http://localhost:1'}\n"
        "scenarios:\n  - {name: a, run: x, outputs: [o.txt]}\n"
        "normalize:\n  - {pattern: '\\d+', replace: N}\n"
    )
    assert c.serve == Serve("c", "http://localhost:1")
    assert c.scenarios[0].outputs == ["o.txt"]
    assert c.normalize == [Rule(r"\d+", "N")]


def test_empty_file_is_valid_and_has_no_scenarios():
    assert load_config("").scenarios == []


@pytest.mark.parametrize("text", [
    "scenarios:\n  - {name: a}\n",                                  # no run
    "scenarios:\n  - {name: a, run: x}\n  - {name: a, run: y}\n",   # duplicate name
    "scenaros: []\n",                                               # unknown key
    "scenarios:\n  - {name: a, run: x, output: [o]}\n",             # unknown nested key
    "scenarios: hello\n",
    "protected: src/**\n",                                          # not a list
    "normalize:\n  - {pattern: '(', replace: x}\n",                 # bad regex
    "serve: {command: c}\n",
    "- a\n",
    "a: [\n",
])
def test_rejects(text):
    with pytest.raises(ConfigError):
        load_config(text)
