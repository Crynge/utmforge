# utmforge

**UTM builder + UTM governance validator for marketing teams — build campaign links in bulk, lint campaign tagging against your naming conventions, and catch the mess before it pollutes GA4.**

Google's Campaign URL Builder will happily generate `utm_source=FB&utm_medium=Paid_Social&utm_campaign=2026_Spring Sale` on Monday and `utm_source=facebook&utm_medium=paid-social&utm_campaign=2026-spring-sale` on Tuesday. GA4 is case-sensitive, so that is two sources, two mediums and two campaigns in every report from now on — and historical GA4 data cannot be re-tagged. utmforge is the missing half: your team's tagging agreement in one config file, a builder that enforces it, and a linter with CI-friendly exit codes that checks a whole sheet of links at once, including the cross-row problems no single-link tool can see ("this campaign is spelled three ways").

Local, free, stdlib-only Python. No API keys, no account, no AI, no network calls — your campaign sheet never leaves your machine.

Built by a performance marketer who has cleaned up one GA4 property too many where `Facebook`, `facebook`, `FB` and `fb` were four different channels.

## Who it's for

- **Performance / growth marketers** issuing links for Google Ads, Meta, LinkedIn, email and partners who want them right the first time.
- **Marketing ops / analytics** people who own the naming convention and are tired of being the human linter in a shared spreadsheet.
- **Agencies** who need a per-client rules file they can commit next to the campaign sheet and check a junior's link sheet in one command.
- **Anyone with CI**: `utmforge lint --csv links.csv` exits `1` on errors, so a bad link sheet can fail a pull request instead of a quarterly report.

## Quick start

Requires Python 3.11+. No dependencies, nothing to sign up for.

```bash
git clone https://github.com/Crynge/utmforge.git
cd utmforge
pip install -e .          # or skip this and use: PYTHONPATH=src python3 -m utmforge ...
utmforge build "https://example.com/spring" --source FB --medium "Paid Social" \
  --campaign "2026 Spring Sale" --content "Video 15s" --config examples/utmforge.toml
```

Real output (the URL goes to stdout, the notes to stderr, so piping it to your clipboard copies only the link):

```text
https://example.com/spring?utm_source=facebook&utm_medium=paid-social&utm_campaign=2026-spring-sale&utm_content=video-15s
  fixed utm_source: 'FB' -> 'facebook' (lowercased; alias 'fb' -> 'facebook')
  fixed utm_medium: 'Paid Social' -> 'paid-social' (lowercased; spaces/special characters -> '-')
  fixed utm_campaign: '2026 Spring Sale' -> '2026-spring-sale' (lowercased; spaces/special characters -> '-')
  fixed utm_content: 'Video 15s' -> 'video-15s' (lowercased; spaces/special characters -> '-')
```

Then check a whole sheet:

```bash
utmforge lint --csv examples/messy-links.csv --config examples/utmforge.toml
utmforge build --csv examples/campaigns.csv --config examples/utmforge.toml -o tagged.csv
utmforge init            # writes a starter utmforge.toml for your own team
```

## What the lint output looks like

Real output from the synthetic sample in `examples/` (invented shoe store, 7 links; this is the full report, exit code 1):

```text
utmforge: 7 URL(s), 9 error(s), 8 warning(s)

Row 2: https://example.com/spring?utm_source=FB&utm_medium=Paid_Social&utm_campaign=2026_Spring%20Sale&utm_content=video-15s
  [WARNING] uppercase: utm_source='FB' has uppercase — GA4 is case-sensitive, so this is a different row from 'fb'  -> facebook
  [WARNING] alias: utm_source='FB' is a known alias; the agreed value is 'facebook'  -> facebook
  [WARNING] uppercase: utm_medium='Paid_Social' has uppercase — GA4 is case-sensitive, so this is a different row from 'paid_social'  -> paid-social
  [WARNING] wrong_separator: utm_medium='Paid_Social' uses '_'; the team separator is '-'  -> paid-social
  [WARNING] uppercase: utm_campaign='2026_Spring Sale' has uppercase — GA4 is case-sensitive, so this is a different row from '2026_spring sale'  -> 2026-spring-sale
  [WARNING] spaces_or_specials: utm_campaign='2026_Spring Sale' contains spaces or special characters  -> 2026-spring-sale
  [WARNING] wrong_separator: utm_campaign='2026_Spring Sale' uses '_'; the team separator is '-'  -> 2026-spring-sale
  [ERROR] pattern_mismatch: utm_campaign='2026_Spring Sale' does not match the naming pattern '^20[0-9]{2}-[a-z0-9]+(-[a-z0-9]+)*$'  -> 2026-spring-sale

Row 3: https://example.com/spring?utm_source=google&utm_medium=cpc&utm_campain=2026-spring-sale
  [ERROR] misspelled_param: utm_campain is not a UTM parameter GA4 reads — its value is being thrown away  -> utm_campaign
  [ERROR] missing_required: utm_campaign is required and missing

Row 4: https://example.com/spring?utm_source=tiktok&utm_medium=social&utm_campaign=spring
  [ERROR] not_allowed: utm_source='tiktok' is not in the allowed list (google, facebook, instagram, linkedin, newsletter)
  [ERROR] pattern_mismatch: utm_campaign='spring' does not match the naming pattern '^20[0-9]{2}-[a-z0-9]+(-[a-z0-9]+)*$'
  [ERROR] pair_not_allowed: tiktok/social is not an agreed source/medium pair

Row 5: https://example.com/spring?utm_source=newsletter&utm_campaign=2026-spring-sale
  [ERROR] missing_required: utm_medium is required and missing

Row 6: https://example.com/spring
  [ERROR] untagged: no utm_* parameters at all; this traffic will land in GA4 as (direct) / (none) or a bare referral

Across rows:
  [WARNING] duplicate_url: identical tagged URL on rows 1, 7 — if these are different placements, utm_content should say so
  [ERROR] inconsistent_value: utm_campaign spelled 2 ways for the same thing: '2026-spring-sale' (rows 1, 5, 7); '2026_Spring Sale' (rows 2) — GA4 reports these separately  -> 2026-spring-sale
```

And `fix` repairs everything that can be repaired mechanically — including the misspelled parameter GA4 was throwing away:

```bash
utmforge fix "https://example.com/spring?utm_source=FB&utm_medium=Paid_Social&utm_campain=2026_Spring%20Sale" --config examples/utmforge.toml
```

```text
https://example.com/spring?utm_source=facebook&utm_medium=paid-social&utm_campaign=2026-spring-sale
  row 1 utm_source: 'FB' -> 'facebook' (lowercased; alias 'fb' -> 'facebook')
  row 1 utm_medium: 'Paid_Social' -> 'paid-social' (lowercased; '_' -> '-' (team separator))
  row 1 utm_campain: 'utm_campain' -> 'utm_campaign' (renamed misspelled parameter)
  row 1 utm_campaign: '2026_Spring Sale' -> '2026-spring-sale' (lowercased; spaces/special characters -> '-'; '_' -> '-' (team separator))
```

`fix` never invents a missing value. Only a human knows what the campaign was, and a guessed one pollutes GA4 as surely as a typo — so rows that need a human stay flagged, and the exit code stays 1 until someone deals with them.

## The rules file

`utmforge init` writes a commented starter. TOML or JSON, every key optional:

```toml
[rules]
lowercase = true
separator = "-"                       # or "_"
required = ["source", "medium", "campaign"]
max_value_length = 100
allowed_source_medium = ["google/cpc", "facebook/paid-social", "newsletter/email"]

[allowed]
source = ["google", "facebook", "instagram", "linkedin", "newsletter"]
medium = ["cpc", "paid-social", "social", "email", "referral"]

[aliases.source]
meta = "facebook"                     # on top of the built-ins; "" removes one

[patterns]
campaign = "^20[0-9]{2}-[a-z0-9]+(-[a-z0-9]+)*$"   # 2026-spring-sale
```

With **no** config, utmforge still enforces the universal stuff — required params, lowercase, no spaces, known aliases, typos, duplicates, inconsistent spellings. Allowed-value lists only exist if you declare them, because a tool guessing your channel taxonomy would be worse than none.

Built-in aliases are only the unambiguous ones (`fb` → `facebook`, `ig` → `instagram`, `adwords` → `google`, `ppc` → `cpc`, `e-mail` → `email`, …). `meta` vs `facebook` and `x` vs `twitter` are team decisions, so utmforge doesn't make them for you — add them to your config if your team has decided.

One deliberate detail: allowed lists are checked against the *normalised* value. `FB` when `facebook` is allowed is a warning (messy, fixable), not an error (wrong channel). Errors are reserved for data that will actually be wrong or missing in GA4.

## Bulk CSV in and out

`build --csv` reads a sheet with a URL column (`url`, `landing_page`, `destination`, … or `--url-column NAME`) plus `source`/`medium`/`campaign`/`term`/`content`/`id` columns (the `utm_` spellings work too). Command-line flags fill blank cells, so one campaign across forty placements is `--campaign 2026-spring-sale` and a mostly-empty column. The output keeps every original column and adds `tagged_url`, `status` (`ok`/`warning`/`error`), `findings` and `changes` — so the sheet that comes back shows exactly what was altered and which rows need a human.

`lint --csv` and `fix --csv` work on any export with a URL column: your link sheet, an ad platform export with final URLs, a redirect map. `fix` adds `fixed_url`, `changes` and `remaining_findings` and leaves the original column untouched. Row numbers are 1-based data rows (the header isn't row 1).

Non-UTM parameters, the path, and the fragment are never touched, in any command: `gclid`, `ref`, `#pricing` and a mixed-case path come out exactly as they went in, in the same order.

## In CI

```yaml
- name: Tagging governance
  run: |
    pip install -e ./utmforge   # or vendor it; there are no dependencies
    utmforge lint --csv marketing/links.csv --config marketing/utmforge.toml
    # stricter teams: --fail-on warning
```

Exit codes everywhere: `0` clean, `1` findings at or above `--fail-on` (default `error`), `2` usage/file/config problem. `--json` on every command gives `{summary, findings}` (or per-row results) for dashboards, bots and agents. There's also a bundled agent skill at [`skills/utmforge/SKILL.md`](skills/utmforge/SKILL.md).

## CLI reference

```text
utmforge build URL --source S --medium M --campaign C [--term T] [--content X] [--id I]
utmforge build --csv campaigns.csv [-o tagged.csv] [--url-column NAME] [flags fill blank cells]
utmforge lint URL [URL ...]            # alias: validate. '-' reads URLs from stdin
utmforge lint --csv links.csv [--url-column NAME]
utmforge fix  URL [URL ...] | --csv links.csv [-o fixed.csv]
utmforge init [utmforge.toml]

common: --config FILE.toml|FILE.json   --json   --fail-on error|warning|none
build:  --no-fix   use values exactly as given (still validated)
```

### Checks

| Code | Severity | Catches |
|---|---|---|
| `invalid_url` / `untagged` | error | relative URLs; links with no `utm_*` at all |
| `missing_required` / `empty_value` | error | required params absent or blank |
| `misspelled_param` | error | `utm_campain`, `utm_souce` — values GA4 silently discards |
| `not_allowed` / `pair_not_allowed` | error | sources/mediums (or combinations) outside the agreement |
| `pattern_mismatch` | error | campaign names that break the naming regex |
| `duplicate_param` | error | `utm_source` twice in one URL |
| `inconsistent_value` | error | the same campaign/source spelled several ways across rows |
| `uppercase` / `spaces_or_specials` / `wrong_separator` | warning | case, spaces, `-` vs `_` drift |
| `alias` | warning | `fb`, `ppc`, `e-mail`, … |
| `too_long` / `source_equals_medium` / `unknown_param` | warning | truncation bait; `email/email`; non-standard `utm_*` |
| `duplicate_url` / `same_tags_different_landing` | warning | one link issued twice; identical tags, different pages |

## Free — no key needed

utmforge is free forever, MIT-licensed, and needs **no API key, no account, no paid service and no network connection** — not for the core, not for anything. There is no telemetry and no "pro tier"; the whole tool is the free tool.

There's deliberately no AI in it, optional or otherwise. Tagging governance is deterministic: `FB` is an alias, `utm_campain` is a typo, and a campaign spelled three ways is three GA4 rows. A language model would add cost, latency and the occasional confident hallucination to answers a regex and a rules file already get right every time — and it would mean sending your campaign sheet somewhere. Instead, `--json` gives clean structured findings, so if *you* want an AI summary you can pipe them to whatever model you already pay for (or a local one) with your own key, on your terms. Your links, client names and campaign plans stay on your machine either way.

## FAQ

**Why not Google's Campaign URL Builder?** It's a fine form for one link, and it enforces nothing: no allowed values, no naming pattern, no memory of what you called the campaign last week, no bulk, no check of links other people made. Governance is the part that was missing, so that's the part utmforge is.

**Can it fix the mess already in my GA4?** No, and be suspicious of anything that says it can — GA4 doesn't let you re-tag historical sessions. What you *can* do is stop adding to it, and use `lint` on your current live link sheet so the split rows stop growing. (For reporting over the old mess, a GA4 custom channel grouping or a Looker Studio calculated field is the honest route.)

**We use auto-tagging (`gclid`) for Google Ads. Do we still need this?** For Google Ads into GA4, auto-tagging is usually enough. Everything else — Meta, LinkedIn, email, QR codes, partners, influencers, print — arrives only as well-tagged as the human who made the link. utmforge preserves `gclid` and friends untouched either way.

**`utm_term` turned my keyword's spaces into dashes.** By design, for consistency — `running shoes` and `running+shoes` and `Running Shoes` become one row instead of three. If your team wants raw keywords, use `--no-fix` for those builds (validation still runs), or say so in an issue and it can become a per-param rule.

**Hyphens or underscores?** Genuinely doesn't matter; mixing them does. Pick one in the config and utmforge converts the other. The default is `-` because it survives more copy-paste journeys intact.

**Does it shorten links or make QR codes?** No. It produces the correct long URL; feed that to whatever shortener/QR tool you already trust, and lint the destination, not the short link.

**Excel / Google Sheets?** Export CSV, run utmforge, re-import. The output keeps your columns and appends its own, so the round trip is boring in the good way. A Sheets add-on would mean accounts and OAuth for a job a CSV does fine.

**What does it send where?** Nothing, nowhere. No network code at all — grep it. Client campaign sheets are confidential and stay on your disk.

## Roadmap

- `audit` mode for a GA4 session source/medium CSV export: find the split rows already in the property and draft the config that would have prevented them.
- Per-param normalisation switches (e.g. leave `utm_term` raw), and value templates (`{yyyy}-{campaign}`) in bulk build.
- A `pre-commit` hook definition and a GitHub Action wrapper, so the CI snippet above becomes one line.
- Redirect-chain check as an explicit opt-in (the one feature that would need the network, so it will be off by default and clearly labelled).
- More built-in alias packs, contributed with evidence they're unambiguous.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Stdlib only, Python 3.11+, no build step. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [LICENSE](LICENSE).
