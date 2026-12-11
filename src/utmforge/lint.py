"""The governance checks.

Severities mean something specific, because CI gates hang off them:

- **error** — the data will be wrong or missing in GA4: a required
  param absent, a value outside the team's allowed list, a misspelled
  ``utm_campain`` that GA4 silently ignores, one campaign spelled
  three ways so it reports as three campaigns.
- **warning** — the data will arrive but be ugly or split-prone:
  uppercase, spaces, the wrong separator, a known alias, an over-long
  value, an exact duplicate link.

``fix`` can repair every warning mechanically. Errors mostly need a
human (which campaign *was* this?), which is exactly why they are
errors.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .config import UTM_PARAMS, Config
from .core import _JUNK, normalize_value, split_url, typo_suggestion, utm_of

SEVERITIES = ("info", "warning", "error")


@dataclass(frozen=True)
class Finding:
    row: int | None          # 1-based input row; None = cross-row
    url: str
    severity: str
    code: str
    message: str
    param: str = ""
    suggestion: str = ""

    def as_dict(self) -> dict:
        return {"row": self.row, "url": self.url, "severity": self.severity,
                "code": self.code, "param": self.param,
                "message": self.message, "suggestion": self.suggestion}


def lint_url(url: str, cfg: Config, row: int | None = 1) -> list[Finding]:
    findings: list[Finding] = []

    def add(severity, code, message, param="", suggestion=""):
        findings.append(Finding(row, url, severity, code, message,
                                param, suggestion))

    parts, pairs = split_url(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        add("error", "invalid_url",
            "not an absolute http(s) URL — GA4 tagging needs the full "
            "landing page, scheme included")
        return findings

    utm = utm_of(pairs)
    if not utm:
        add("error", "untagged",
            "no utm_* parameters at all; this traffic will land in GA4 "
            "as (direct) / (none) or a bare referral")
        return findings

    normalized: dict[str, str] = {}
    for param, values in utm.items():
        key = f"utm_{param}"
        if param not in UTM_PARAMS:
            guess = typo_suggestion(param)
            if guess:
                add("error", "misspelled_param",
                    f"{key} is not a UTM parameter GA4 reads — its value "
                    f"is being thrown away", key, f"utm_{guess}")
            else:
                add("warning", "unknown_param",
                    f"{key} is not a standard UTM parameter; GA4 ignores it",
                    key)
            continue
        if len(values) > 1:
            add("error", "duplicate_param",
                f"{key} appears {len(values)} times ({', '.join(values)}); "
                f"which one wins depends on the parser", key, values[0])
        value = values[0]
        if value.strip() == "":
            add("error", "empty_value", f"{key} is present but empty", key)
            continue
        clean, reasons = normalize_value(param, value, cfg)
        normalized[param] = clean
        if cfg.lowercase and value != value.lower():
            add("warning", "uppercase",
                f"{key}={value!r} has uppercase — GA4 is case-sensitive, "
                f"so this is a different row from {value.lower()!r}",
                key, clean)
        if _JUNK.search(value.strip()):
            add("warning", "spaces_or_specials",
                f"{key}={value!r} contains spaces or special characters",
                key, clean)
        other = "_" if cfg.separator == "-" else "-"
        if other in value:
            add("warning", "wrong_separator",
                f"{key}={value!r} uses {other!r}; the team separator "
                f"is {cfg.separator!r}", key, clean)
        if any(r.startswith("alias ") for r in reasons):
            add("warning", "alias",
                f"{key}={value!r} is a known alias; the agreed value "
                f"is {clean!r}", key, clean)
        if len(value) > cfg.max_value_length:
            add("warning", "too_long",
                f"{key} is {len(value)} characters (limit "
                f"{cfg.max_value_length}); long values get truncated in "
                f"some ad platforms and unreadable in every report", key)
        allowed = cfg.allowed.get(param)
        if allowed:
            allowed_clean = {normalize_value(param, a, cfg)[0] for a in allowed}
            if clean not in allowed_clean:
                add("error", "not_allowed",
                    f"{key}={value!r} is not in the allowed list "
                    f"({', '.join(allowed)})", key)
        pattern = cfg.patterns.get(param)
        if pattern and not re.search(pattern, value):
            add("error", "pattern_mismatch",
                f"{key}={value!r} does not match the naming pattern "
                f"{pattern!r}", key, clean if clean != value else "")

    for param in cfg.required:
        if param not in utm or not utm[param][0].strip():
            if not any(f.code == "empty_value" and f.param == f"utm_{param}"
                       for f in findings):
                add("error", "missing_required",
                    f"utm_{param} is required and missing", f"utm_{param}")

    if (normalized.get("source") and
            normalized.get("source") == normalized.get("medium")):
        add("warning", "source_equals_medium",
            f"utm_source and utm_medium are both "
            f"{normalized['source']!r} — source is *where*, medium is "
            f"*how* (google/cpc, newsletter/email)", "utm_medium")

    if cfg.allowed_source_medium and "source" in normalized and "medium" in normalized:
        pairs_ok = {(normalize_value("source", s, cfg)[0],
                     normalize_value("medium", m, cfg)[0])
                    for s, m in cfg.allowed_source_medium}
        if (normalized["source"], normalized["medium"]) not in pairs_ok:
            add("error", "pair_not_allowed",
                f"{normalized['source']}/{normalized['medium']} is not an "
                f"agreed source/medium pair", "utm_medium")
    return findings


def lint_many(urls: list[str], cfg: Config) -> list[Finding]:
    """Per-URL checks plus the cross-row ones a single link can't show."""
    findings: list[Finding] = []
    for i, url in enumerate(urls, start=1):
        findings.extend(lint_url(url, cfg, row=i))

    # Exact duplicates: the same link issued twice (two ads, one row).
    by_url: dict[str, list[int]] = defaultdict(list)
    for i, url in enumerate(urls, start=1):
        by_url[url.strip()].append(i)
    for url, rows in by_url.items():
        if len(rows) > 1 and url:
            findings.append(Finding(
                None, url, "warning", "duplicate_url",
                f"identical tagged URL on rows {', '.join(map(str, rows))} "
                f"— if these are different placements, utm_content "
                f"should say so"))

    # One thing, several spellings: 'Spring Sale', 'spring-sale' and
    # 'spring_sale' are three campaigns in GA4 and one in real life.
    variants: dict[tuple[str, str], dict[str, list[int]]] = defaultdict(
        lambda: defaultdict(list))
    tag_landings: dict[tuple, dict[str, list[int]]] = defaultdict(
        lambda: defaultdict(list))
    for i, url in enumerate(urls, start=1):
        parts, pairs = split_url(url)
        utm = utm_of(pairs)
        clean = {}
        for param in UTM_PARAMS:
            if param in utm and utm[param][0].strip():
                raw = utm[param][0]
                clean[param] = normalize_value(param, raw, cfg)[0]
                variants[(param, clean[param])][raw].append(i)
        if all(p in clean for p in cfg.required):
            key = tuple(clean.get(p, "") for p in UTM_PARAMS)
            landing = f"{parts.scheme}://{parts.netloc}{parts.path}"
            tag_landings[key][landing].append(i)

    for (param, clean), raws in sorted(variants.items()):
        if len(raws) > 1:
            detail = "; ".join(f"{raw!r} (rows {', '.join(map(str, rows))})"
                               for raw, rows in sorted(raws.items()))
            findings.append(Finding(
                None, "", "error", "inconsistent_value",
                f"utm_{param} spelled {len(raws)} ways for the same "
                f"thing: {detail} — GA4 reports these separately",
                f"utm_{param}", clean))

    for key, landings in tag_landings.items():
        if len(landings) > 1:
            detail = "; ".join(f"{page} (rows {', '.join(map(str, rows))})"
                               for page, rows in sorted(landings.items()))
            findings.append(Finding(
                None, "", "warning", "same_tags_different_landing",
                f"identical UTM tags ({key[0]}/{key[1]}/{key[2]}) point at "
                f"{len(landings)} landing pages: {detail} — intended, or "
                f"a copy-paste?"))
    return findings


def worst(findings: list[Finding]) -> str | None:
    if not findings:
        return None
    return max((f.severity for f in findings), key=SEVERITIES.index)


def fails(findings: list[Finding], fail_on: str) -> bool:
    if fail_on == "none" or not findings:
        return False
    return SEVERITIES.index(worst(findings)) >= SEVERITIES.index(fail_on)
