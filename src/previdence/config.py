import re
from dataclasses import dataclass, field

import yaml


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Serve:
    command: str
    ready: str


@dataclass(frozen=True)
class Scenario:
    name: str
    run: str
    outputs: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Rule:
    pattern: str
    replace: str


@dataclass(frozen=True)
class Config:
    setup: str | None = None
    reset: str | None = None
    test: str | None = None
    lint: str | None = None
    protected: list[str] = field(default_factory=list)
    docs: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    serve: Serve | None = None
    scenarios: list[Scenario] = field(default_factory=list)
    normalize: list[Rule] = field(default_factory=list)


def _mapping(value, where: str, required: tuple, optional: tuple = ()) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping")
    unknown = set(value) - set(required) - set(optional)
    if unknown:
        raise ConfigError(f"unknown key in {where}: {', '.join(sorted(map(str, unknown)))}")
    for key in required:
        if key not in value:
            raise ConfigError(f"{where} needs '{key}'")
    return value


def _text(value, where: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{where} must be text")
    return value


def _list(value, where: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{where} must be a list")
    return value


def _texts(value, where: str) -> list[str]:
    return [_text(v, where) for v in _list(value, where)]


def load_config(text: str) -> Config:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"not valid YAML: {e}") from e
    commands = ("setup", "reset", "test", "lint")
    globs = ("protected", "docs", "tests")
    raw = _mapping(
        {} if raw is None else raw, "config", (), commands + globs + ("serve", "scenarios", "normalize")
    )

    serve = None
    if raw.get("serve") is not None:
        s = _mapping(raw["serve"], "serve", ("command", "ready"))
        serve = Serve(_text(s["command"], "serve.command"), _text(s["ready"], "serve.ready"))

    scenarios = []
    for item in _list(raw.get("scenarios"), "scenarios"):
        s = _mapping(item, "scenario", ("name", "run"), ("outputs",))
        scenarios.append(
            Scenario(_text(s["name"], "name"), _text(s["run"], "run"), _texts(s.get("outputs"), "outputs"))
        )
    names = [s.name for s in scenarios]
    if len(names) != len(set(names)):
        raise ConfigError("scenario names must be unique")

    rules = []
    for item in _list(raw.get("normalize"), "normalize"):
        r = _mapping(item, "normalize rule", ("pattern", "replace"))
        rule = Rule(_text(r["pattern"], "pattern"), _text(r["replace"], "replace"))
        try:
            re.compile(rule.pattern)
        except re.error as e:
            raise ConfigError(f"bad pattern {rule.pattern!r}: {e}") from e
        rules.append(rule)

    return Config(
        **{k: None if raw.get(k) is None else _text(raw[k], k) for k in commands},
        **{k: _texts(raw.get(k), k) for k in globs},
        serve=serve,
        scenarios=scenarios,
        normalize=rules,
    )
