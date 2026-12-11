# Changelog

All notable changes to utmforge are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

- GA4 session source/medium export audit, per-param normalisation
  switches, and bulk-build value templates are on the roadmap (see the
  README) — none of them exist yet.

## [0.1.0] - 2026-12-11

First release.

### Added

- `build` — tag one URL or a whole CSV. Values are normalised by
  default (lowercase, team separator, known aliases) with every change
  reported on stderr; `--no-fix` keeps values exactly as given.
  Existing `utm_*` params are replaced; non-UTM params, path and
  fragment are preserved untouched. In bulk mode, command-line flags
  fill blank cells and the output CSV keeps the original columns plus
  `tagged_url`, `status`, `findings` and `changes`.
- `lint` (alias `validate`) — per-row findings with severities for
  URLs, stdin, or a CSV export: untagged/invalid URLs, missing or
  empty required params, misspelled parameter names (`utm_campain`),
  allowed-list and source/medium-pair violations, naming-pattern
  mismatches, duplicate params, uppercase, spaces, wrong separator,
  known aliases, over-long values, `source == medium`, and unknown
  `utm_*` params. Cross-row checks catch inconsistent spellings of
  the same value, exact duplicate links, and identical tags pointing
  at different landing pages.
- `fix` — mechanical cleanup for single URLs or CSVs: normalise
  values, resolve aliases, rename obvious parameter typos, drop
  duplicates and empties. Never invents a missing value; remaining
  findings stay flagged.
- `init` — writes a commented starter `utmforge.toml`, refusing to
  overwrite an existing one.
- Governance config in TOML or JSON (both stdlib): lowercase,
  separator, required params, max value length, allowed values per
  param, team aliases on top of (or removing) the built-ins, naming
  regexes per param, and agreed source/medium pairs.
- `--json` on every command, and CI-friendly exit codes everywhere:
  0 clean, 1 findings at or above `--fail-on` (default `error`),
  2 usage/file/config problems.
- Synthetic examples, a bundled agent skill
  (`skills/utmforge/SKILL.md`), and a stdlib `unittest` suite.

Free, MIT, offline, no API keys, no telemetry, no dependencies.
