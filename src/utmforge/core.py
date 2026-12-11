"""Normalising values, building tagged URLs, and fixing messy ones.

One principle throughout: utmforge only ever rewrites UTM parameter
*values* (and, in ``fix``, an obvious ``utm_*`` typo in a parameter
name). The scheme, host, path, fragment and every non-UTM query
parameter come out exactly as they went in, in the same order — a
tagging tool that quietly mangles a landing page or drops a ``gclid``
would do more damage than the messy campaign name it was fixing.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from .config import UTM_PARAMS, Config

_SAFE = "-_.~"
_JUNK = re.compile(r"[^A-Za-z0-9._~-]+")


@dataclass(frozen=True)
class Change:
    param: str
    before: str
    after: str
    reason: str

    def as_dict(self) -> dict:
        return {"param": self.param, "before": self.before,
                "after": self.after, "reason": self.reason}


def normalize_value(param: str, value: str, cfg: Config) -> tuple[str, list[str]]:
    """Return (clean value, reasons it changed). Idempotent by design."""
    reasons: list[str] = []
    out = value.strip()
    if out != value:
        reasons.append("trimmed whitespace")
    if cfg.lowercase and out != out.lower():
        out = out.lower()
        reasons.append("lowercased")
    # Spaces and any other junk characters become the team separator;
    # the *other* separator is converted too, so a team that chose "-"
    # does not end up with half its campaigns in snake_case.
    other = "_" if cfg.separator == "-" else "-"
    cleaned = _JUNK.sub(cfg.separator, out)
    if cleaned != out:
        reasons.append(f"spaces/special characters -> {cfg.separator!r}")
        out = cleaned
    if other in out:
        out = out.replace(other, cfg.separator)
        reasons.append(f"{other!r} -> {cfg.separator!r} (team separator)")
    collapsed = re.sub(re.escape(cfg.separator) + r"{2,}", cfg.separator, out)
    collapsed = collapsed.strip(cfg.separator)
    if collapsed != out:
        reasons.append("collapsed repeated separators")
        out = collapsed
    # Alias lookup last, on the cleaned value, so "FB", "fb" and
    # "Facebook Ads" all land in the same place. Config aliases are
    # matched after the same cleaning, so "paid_search" in config still
    # matches when the separator is "-".
    aliases = {}
    for key, target in cfg.aliases.get(param, {}).items():
        k = key.strip().lower() if cfg.lowercase else key.strip()
        k = _JUNK.sub(cfg.separator, k).replace(other, cfg.separator)
        aliases[k.strip(cfg.separator)] = target
    if out in aliases and aliases[out] != out:
        reasons.append(f"alias {out!r} -> {aliases[out]!r}")
        out = aliases[out]
    return out, reasons


def split_url(url: str):
    """(urlsplit parts, [(key, value), ...]) keeping blanks and order."""
    parts = urlsplit(url.strip())
    return parts, parse_qsl(parts.query, keep_blank_values=True)


def join_url(parts, pairs: list[tuple[str, str]]) -> str:
    query = "&".join(f"{quote(k, safe=_SAFE)}={quote(v, safe=_SAFE)}"
                     for k, v in pairs)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query,
                       parts.fragment))


def utm_of(pairs: list[tuple[str, str]]) -> dict[str, list[str]]:
    """param -> every value present (a list, because duplicates happen)."""
    out: dict[str, list[str]] = {}
    for key, value in pairs:
        if key.startswith("utm_"):
            out.setdefault(key[4:], []).append(value)
    return out


def typo_suggestion(param: str) -> str | None:
    """'campain' -> 'campaign'; None when nothing is close."""
    close = difflib.get_close_matches(param, UTM_PARAMS, n=1, cutoff=0.7)
    return close[0] if close else None


def build(url: str, values: dict[str, str], cfg: Config,
          fix: bool = True) -> tuple[str, list[Change]]:
    """Tag ``url``. Existing utm_* params are replaced, the rest kept.

    With ``fix=True`` (the default) values are normalised first and
    every change is reported, never applied silently.
    """
    parts, pairs = split_url(url)
    pairs = [(k, v) for k, v in pairs if not k.startswith("utm_")]
    changes: list[Change] = []
    for param in UTM_PARAMS:
        raw = values.get(param)
        if raw is None or str(raw).strip() == "":
            continue
        raw = str(raw)
        value, reasons = normalize_value(param, raw, cfg) if fix else (raw, [])
        if value != raw:
            changes.append(Change(f"utm_{param}", raw, value, "; ".join(reasons)))
        pairs.append((f"utm_{param}", value))
    return join_url(parts, pairs), changes


def fix_url(url: str, cfg: Config) -> tuple[str, list[Change]]:
    """Clean an already-tagged URL without inventing what is missing.

    Normalises values, resolves aliases, drops empty and duplicate
    utm_* params (first wins), and renames an obvious typo
    (``utm_campain``) when the real param is absent. A missing
    ``utm_campaign`` stays missing — only a human knows what the
    campaign was, and a guessed one pollutes GA4 as surely as a typo.
    """
    parts, pairs = split_url(url)
    changes: list[Change] = []
    present = {k[4:] for k, _ in pairs if k.startswith("utm_")}
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for key, value in pairs:
        if not key.startswith("utm_"):
            out.append((key, value))
            continue
        param = key[4:]
        if param not in UTM_PARAMS:
            suggestion = typo_suggestion(param)
            if suggestion and suggestion not in present and suggestion not in seen:
                changes.append(Change(key, key, f"utm_{suggestion}",
                                      "renamed misspelled parameter"))
                param, key = suggestion, f"utm_{suggestion}"
            else:
                out.append((key, value))  # unknown but not ours to delete
                continue
        if param in seen:
            changes.append(Change(key, value, "", "dropped duplicate (first wins)"))
            continue
        if value.strip() == "":
            changes.append(Change(key, value, "", "dropped empty parameter"))
            continue
        seen.add(param)
        cleaned, reasons = normalize_value(param, value, cfg)
        if cleaned != value:
            changes.append(Change(key, value, cleaned, "; ".join(reasons)))
        out.append((key, cleaned))
    return join_url(parts, out), changes
