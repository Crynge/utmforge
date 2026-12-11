"""Command line: build / lint (alias: validate) / fix / init.

Exit codes, everywhere, so this drops into CI without wrapper scripts:
0 = clean, 1 = findings at or above --fail-on (default: error),
2 = usage, file or config problem. Tagged URLs and CSV/JSON go to
stdout; notes about what was changed go to stderr, so
``utmforge build ... | pbcopy`` copies a URL and nothing else.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from . import __version__
from .config import UTM_PARAMS, Config, ConfigError, load
from .core import build as build_url
from .core import fix_url
from .lint import Finding, fails, lint_many, lint_url

URL_COLUMNS = ("url", "tagged_url", "link", "landing_page", "landing page",
               "destination", "destination_url", "final_url", "final url")

SAMPLE_CONFIG = '''\
# utmforge.toml — your team's campaign-tagging agreement, in one file.
# Commit it next to the campaign sheet it governs. Every key is optional;
# delete what you do not want enforced.

[rules]
lowercase = true
separator = "-"                       # or "_"
required = ["source", "medium", "campaign"]
max_value_length = 100

# Only listed values pass. Keep these short: a list nobody can remember
# is a list people route around.
[allowed]
source = ["google", "facebook", "instagram", "linkedin", "newsletter", "partner"]
medium = ["cpc", "paid-social", "social", "email", "referral", "display"]

# Team aliases on top of the built-ins (fb -> facebook, ppc -> cpc, ...).
# Map a built-in to "" to remove it.
[aliases.source]
meta = "facebook"

# Naming patterns, as regexes checked against the raw value.
# Example: 2026-q1-spring-sale
[patterns]
# campaign = "^20[0-9]{2}-q[1-4]-[a-z0-9]+(-[a-z0-9]+)*$"

# Optional: pin which mediums each source may use.
# allowed_source_medium = ["google/cpc", "facebook/paid-social", "newsletter/email"]
'''


def _err(message: str) -> int:
    print(f"utmforge: {message}", file=sys.stderr)
    return 2


def _config(args) -> Config:
    return load(args.config) if args.config else Config()


def _read_csv(path: str) -> tuple[list[str], list[dict]]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path}: empty, or no header row")
        rows = [{(k or "").strip(): (v or "") for k, v in row.items()}
                for row in reader if any((v or "").strip() for v in row.values())]
        return [f.strip() for f in reader.fieldnames], rows


def _column(fields: list[str], wanted: str | None, candidates) -> str | None:
    lowered = {f.lower(): f for f in fields}
    if wanted:
        return lowered.get(wanted.lower())
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    return fields[0] if len(fields) == 1 else None


def _urls_from(args) -> tuple[list[str], tuple[list[str], list[dict], str] | None]:
    """URLs from positionals, '-', or a CSV. Returns CSV context too."""
    if args.csv:
        fields, rows = _read_csv(args.csv)
        column = _column(fields, args.url_column, URL_COLUMNS)
        if column is None:
            raise ValueError(
                f"{args.csv}: cannot tell which column holds the URLs "
                f"(saw {', '.join(fields)}); pass --url-column NAME")
        return [r[column].strip() for r in rows], (fields, rows, column)
    urls: list[str] = []
    for item in args.urls:
        if item == "-":
            urls += [line.strip() for line in sys.stdin if line.strip()]
        else:
            urls.append(item)
    return urls, None


def _summary(findings: list[Finding], count: int) -> dict:
    return {"urls": count,
            "errors": sum(f.severity == "error" for f in findings),
            "warnings": sum(f.severity == "warning" for f in findings),
            "findings": len(findings)}


def _print_findings(findings: list[Finding], urls: list[str], stream) -> None:
    s = _summary(findings, len(urls))
    print(f"utmforge: {s['urls']} URL(s), {s['errors']} error(s), "
          f"{s['warnings']} warning(s)", file=stream)
    if not findings:
        print("Clean — every link matches the rules.", file=stream)
        return
    current: object = object()
    for f in findings:
        if f.row != current:
            current = f.row
            print(file=stream)
            if f.row is None:
                print("Across rows:", file=stream)
            else:
                print(f"Row {f.row}: {urls[f.row - 1]}", file=stream)
        line = f"  [{f.severity.upper()}] {f.code}: {f.message}"
        if f.suggestion:
            line += f"  -> {f.suggestion}"
        print(line, file=stream)


def _write_csv(fields: list[str], rows: list[dict], out: str | None) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    if out:
        Path(out).write_text(buffer.getvalue(), encoding="utf-8")
        print(f"utmforge: wrote {len(rows)} row(s) to {out}", file=sys.stderr)
    else:
        sys.stdout.write(buffer.getvalue())


# ---------------------------------------------------------------- build

def cmd_build(args) -> int:
    cfg = _config(args)
    if args.csv and args.url:
        return _err("give either a URL or --csv, not both")
    if args.csv:
        fields, rows = _read_csv(args.csv)
        url_col = _column(fields, args.url_column, URL_COLUMNS)
        if url_col is None:
            return _err(f"{args.csv}: no URL column found "
                        f"(saw {', '.join(fields)}); pass --url-column NAME")
        columns = {}
        for param in UTM_PARAMS:
            columns[param] = _column(fields, None, (param, f"utm_{param}"))
        results, all_findings = [], []
        for i, row in enumerate(rows, start=1):
            values = {p: row[c] for p, c in columns.items() if c and row[c].strip()}
            # Flags act as defaults a CSV cell can override.
            for param in UTM_PARAMS:
                if getattr(args, param) and param not in values:
                    values[param] = getattr(args, param)
            tagged, changes = build_url(row[url_col].strip(), values, cfg,
                                        fix=not args.no_fix)
            findings = lint_url(tagged, cfg, row=i)
            all_findings += findings
            results.append({"row": i, "input": row, "tagged_url": tagged,
                            "changes": changes, "findings": findings})
        if args.json:
            print(json.dumps({
                "summary": _summary(all_findings, len(rows)),
                "rows": [{"row": r["row"], "tagged_url": r["tagged_url"],
                          "changes": [c.as_dict() for c in r["changes"]],
                          "findings": [f.as_dict() for f in r["findings"]]}
                         for r in results]}, indent=2))
        else:
            extra = [c for c in ("tagged_url", "status", "findings", "changes")
                     if c not in fields]
            out_rows = []
            for r in results:
                row = dict(r["input"])
                row.update(
                    tagged_url=r["tagged_url"],
                    status=("error" if any(f.severity == "error" for f in r["findings"])
                            else "warning" if r["findings"] else "ok"),
                    findings="; ".join(f"{f.code}: {f.message}" for f in r["findings"]),
                    changes="; ".join(f"{c.param}: {c.before!r} -> {c.after!r}"
                                      for c in r["changes"]))
                out_rows.append(row)
            _write_csv(fields + extra, out_rows, args.out)
            s = _summary(all_findings, len(rows))
            print(f"utmforge: {s['urls']} link(s) built, {s['errors']} "
                  f"error(s), {s['warnings']} warning(s)", file=sys.stderr)
        return 1 if fails(all_findings, args.fail_on) else 0

    if not args.url:
        return _err("build needs a URL (or --csv FILE)")
    values = {p: getattr(args, p) for p in UTM_PARAMS if getattr(args, p)}
    tagged, changes = build_url(args.url, values, cfg, fix=not args.no_fix)
    findings = lint_url(tagged, cfg, row=1)
    if args.json:
        print(json.dumps({"url": tagged,
                          "changes": [c.as_dict() for c in changes],
                          "findings": [f.as_dict() for f in findings]}, indent=2))
    else:
        print(tagged, flush=True)
        for c in changes:
            print(f"  fixed {c.param}: {c.before!r} -> {c.after!r} ({c.reason})",
                  file=sys.stderr)
        for f in findings:
            print(f"  [{f.severity.upper()}] {f.code}: {f.message}",
                  file=sys.stderr)
    return 1 if fails(findings, args.fail_on) else 0


# ----------------------------------------------------------------- lint

def cmd_lint(args) -> int:
    cfg = _config(args)
    urls, _ = _urls_from(args)
    if not urls:
        return _err("lint needs at least one URL, --csv FILE, or '-' for stdin")
    findings = lint_many(urls, cfg)
    if args.json:
        print(json.dumps({"summary": _summary(findings, len(urls)),
                          "findings": [f.as_dict() for f in findings]}, indent=2))
    else:
        _print_findings(findings, urls, sys.stdout)
    return 1 if fails(findings, args.fail_on) else 0


# ------------------------------------------------------------------ fix

def cmd_fix(args) -> int:
    cfg = _config(args)
    urls, context = _urls_from(args)
    if not urls:
        return _err("fix needs at least one URL, --csv FILE, or '-' for stdin")
    results = []
    remaining: list[Finding] = []
    for i, url in enumerate(urls, start=1):
        fixed, changes = fix_url(url, cfg)
        left = lint_url(fixed, cfg, row=i)
        remaining += left
        results.append({"row": i, "before": url, "after": fixed,
                        "changes": changes, "remaining": left})
    if args.json:
        print(json.dumps({
            "summary": _summary(remaining, len(urls)),
            "rows": [{"row": r["row"], "before": r["before"], "after": r["after"],
                      "changes": [c.as_dict() for c in r["changes"]],
                      "remaining": [f.as_dict() for f in r["remaining"]]}
                     for r in results]}, indent=2))
    elif context:
        fields, rows, _ = context
        extra = [c for c in ("fixed_url", "changes", "remaining_findings")
                 if c not in fields]
        out_rows = []
        for row, r in zip(rows, results):
            row = dict(row)
            row.update(fixed_url=r["after"],
                       changes="; ".join(
                           f"{c.param}: {c.before!r} -> {c.after!r} ({c.reason})"
                           for c in r["changes"]),
                       remaining_findings="; ".join(
                           f"{f.code}: {f.message}" for f in r["remaining"]))
            out_rows.append(row)
        _write_csv(fields + extra, out_rows, args.out)
    else:
        for r in results:
            print(r["after"], flush=True)
            for c in r["changes"]:
                print(f"  row {r['row']} {c.param}: {c.before!r} -> "
                      f"{c.after!r} ({c.reason})", file=sys.stderr)
            for f in r["remaining"]:
                print(f"  row {r['row']} [{f.severity.upper()}] still "
                      f"{f.code}: {f.message}", file=sys.stderr)
    return 1 if fails(remaining, args.fail_on) else 0


def cmd_init(args) -> int:
    path = Path(args.path)
    if path.exists():
        return _err(f"{path} already exists — not overwriting your rules")
    path.write_text(SAMPLE_CONFIG, encoding="utf-8")
    print(f"Wrote {path}. Edit the allowed lists, then: "
          f"utmforge lint --csv links.csv --config {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="utmforge",
        description="UTM link builder and campaign-tagging governance "
                    "validator — catch messy tagging before it pollutes GA4.")
    parser.add_argument("--version", action="version",
                        version=f"utmforge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, fail_on=True):
        p.add_argument("--config", help="governance config (.toml or .json)")
        p.add_argument("--json", action="store_true", help="machine-readable output")
        if fail_on:
            p.add_argument("--fail-on", choices=("error", "warning", "none"),
                           default="error",
                           help="exit 1 at this severity or worse (default: error)")

    p = sub.add_parser("build", help="tag one URL, or a whole CSV")
    p.add_argument("url", nargs="?", help="landing page URL")
    for param in UTM_PARAMS:
        p.add_argument(f"--{param}", help=f"utm_{param}"
                       + (" (default for blank CSV cells)" if param == "source" else ""))
    p.add_argument("--csv", help="CSV with a url column plus source/medium/campaign/... columns")
    p.add_argument("--url-column", help="name of the URL column, if not obvious")
    p.add_argument("-o", "--out", help="write bulk CSV here instead of stdout")
    p.add_argument("--no-fix", action="store_true",
                   help="use values exactly as given (still validated)")
    common(p)
    p.set_defaults(func=cmd_build)

    for name, aliases, help_text in (
            ("lint", ["validate"], "validate tagged URLs or a CSV export"),
            ("fix", [], "mechanically clean tagged URLs (never invents missing values)")):
        p = sub.add_parser(name, aliases=aliases, help=help_text)
        p.add_argument("urls", nargs="*", help="URLs, or '-' to read stdin")
        p.add_argument("--csv", help="CSV export to check")
        p.add_argument("--url-column", help="name of the URL column, if not obvious")
        if name == "fix":
            p.add_argument("-o", "--out", help="write fixed CSV here instead of stdout")
        common(p)
        p.set_defaults(func=cmd_lint if name == "lint" else cmd_fix)

    p = sub.add_parser("init", help="write a starter utmforge.toml")
    p.add_argument("path", nargs="?", default="utmforge.toml")
    p.set_defaults(func=cmd_init)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        return _err(str(exc))
    except FileNotFoundError as exc:
        return _err(f"no such file: {exc.filename}")
    except (ValueError, OSError) as exc:
        return _err(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
