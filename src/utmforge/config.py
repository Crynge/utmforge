"""Governance config: what your team agreed, written down once.

Loaded from TOML (``tomllib``) or JSON, both stdlib. Example::

    [rules]
    lowercase = true
    separator = "-"
    required = ["source", "medium", "campaign"]
    max_value_length = 100

    [allowed]
    source = ["google", "facebook", "newsletter"]
    medium = ["cpc", "paid-social", "email"]

    [aliases.source]
    fb = "facebook"

    [patterns]
    campaign = "^[a-z0-9]+(-[a-z0-9]+)*$"

    # optional: pin which mediums a source may use
    allowed_source_medium = ["google/cpc", "facebook/paid-social"]

Every key is optional. With no config at all, utmforge still enforces
the universal stuff (required params, lowercase, no spaces, known
aliases); allowed-value lists only exist if you declare them, because
a tool guessing your channel taxonomy would be worse than none.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

UTM_PARAMS = ("source", "medium", "campaign", "term", "content", "id")

# Aliases that are unambiguous in the wild. Deliberately short: "meta"
# vs "facebook" and "x" vs "twitter" are team decisions, not facts, so
# they are not decided here. Override or remove any of these in config
# (map a key to "" to remove it).
DEFAULT_ALIASES: dict[str, dict[str, str]] = {
    "source": {
        "fb": "facebook",
        "facebook-ads": "facebook",
        "ig": "instagram",
        "insta": "instagram",
        "yt": "youtube",
        "adwords": "google",
        "google-ads": "google",
        "googleads": "google",
        "google.com": "google",
        "bing-ads": "bing",
        "bingads": "bing",
        "linkedin-ads": "linkedin",
    },
    "medium": {
        "ppc": "cpc",
        "e-mail": "email",
        "e_mail": "email",
        "mail": "email",
        "social-media": "social",
        "organic-social": "social",
        "paid_search": "cpc",
        "paid-search": "cpc",
    },
}


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    lowercase: bool = True
    separator: str = "-"
    required: tuple[str, ...] = ("source", "medium", "campaign")
    max_value_length: int = 100
    allowed: dict[str, tuple[str, ...]] = field(default_factory=dict)
    aliases: dict[str, dict[str, str]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_ALIASES.items()})
    patterns: dict[str, str] = field(default_factory=dict)
    allowed_source_medium: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.separator not in ("-", "_"):
            raise ConfigError(
                f"separator must be '-' or '_', got {self.separator!r}")
        unknown = [p for p in self.required if p not in UTM_PARAMS]
        if unknown:
            raise ConfigError(
                f"required lists unknown UTM param(s) {unknown}; "
                f"valid: {', '.join(UTM_PARAMS)}")
        for param, pattern in self.patterns.items():
            if param not in UTM_PARAMS:
                raise ConfigError(f"patterns.{param}: not a UTM param")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ConfigError(f"patterns.{param}: bad regex: {exc}") from exc
        for param in self.allowed:
            if param not in UTM_PARAMS:
                raise ConfigError(f"allowed.{param}: not a UTM param")


def _pairs(raw) -> tuple[tuple[str, str], ...]:
    out = []
    for item in raw or []:
        if isinstance(item, str) and "/" in item:
            source, medium = item.split("/", 1)
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            source, medium = item
        else:
            raise ConfigError(
                f"allowed_source_medium entry {item!r}: use 'source/medium'")
        out.append((str(source).strip(), str(medium).strip()))
    return tuple(out)


def from_mapping(data: dict) -> Config:
    if not isinstance(data, dict):
        raise ConfigError("config root must be a table/object")
    rules = data.get("rules", {}) or {}
    if not isinstance(rules, dict):
        raise ConfigError("[rules] must be a table")
    # Top-level rule keys are accepted too, so a flat JSON file works.
    for key in ("lowercase", "separator", "required", "max_value_length"):
        if key in data:
            rules.setdefault(key, data[key])

    cfg = Config(
        lowercase=bool(rules.get("lowercase", True)),
        separator=str(rules.get("separator", "-")),
        required=tuple(str(p).removeprefix("utm_")
                       for p in rules.get("required",
                                          ("source", "medium", "campaign"))),
        max_value_length=int(rules.get("max_value_length", 100)),
        allowed={str(k).removeprefix("utm_"): tuple(str(v) for v in vals)
                 for k, vals in (data.get("allowed") or {}).items()},
        patterns={str(k).removeprefix("utm_"): str(v)
                  for k, v in (data.get("patterns") or {}).items()},
        allowed_source_medium=_pairs(
            data.get("allowed_source_medium")
            or rules.get("allowed_source_medium")),
    )
    for param, mapping in (data.get("aliases") or {}).items():
        param = str(param).removeprefix("utm_")
        if param not in UTM_PARAMS:
            raise ConfigError(f"aliases.{param}: not a UTM param")
        target = cfg.aliases.setdefault(param, {})
        for key, value in (mapping or {}).items():
            if str(value) == "":
                target.pop(str(key), None)  # "" removes a built-in alias
            else:
                target[str(key)] = str(value)
    cfg.__post_init__()
    return cfg


def load(path: str | Path) -> Config:
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"cannot read config {path}: {exc.strerror}") from exc
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(raw.decode("utf-8"))
        elif path.suffix.lower() in (".toml", ""):
            data = tomllib.loads(raw.decode("utf-8"))
        else:
            raise ConfigError(
                f"config {path}: use .toml or .json (got {path.suffix})")
    except (json.JSONDecodeError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"config {path} does not parse: {exc}") from exc
    return from_mapping(data)
