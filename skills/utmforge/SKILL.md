---
name: utmforge
description: Build and govern UTM campaign links — tag URLs singly or in bulk CSV, lint/validate existing tagged links against a team's naming convention (allowed sources/mediums, lowercase, separator, campaign patterns), fix aliases/typos/spaces, and detect duplicate or inconsistently spelled campaigns before they pollute GA4. Use when the user asks for UTM links, campaign URL building, tagging cleanup, naming-convention enforcement, or why GA4 shows Facebook/facebook/FB as different channels. Local and free; no API keys or network.
---

# utmforge

Run the local `utmforge` CLI (this repo) and work from its JSON. Never
hand-assemble UTM URLs in your head when the tool will normalise,
validate and report every change — hand-built links are how the mess
starts.

## Running it

From the repo root (no install, no dependencies, no keys):

```bash
PYTHONPATH=src python3 -m utmforge build "https://…" --source … --medium … --campaign …
PYTHONPATH=src python3 -m utmforge build --csv campaigns.csv -o tagged.csv
PYTHONPATH=src python3 -m utmforge lint --csv links.csv --config utmforge.toml --json
PYTHONPATH=src python3 -m utmforge fix  --csv links.csv --config utmforge.toml -o fixed.csv
PYTHONPATH=src python3 -m utmforge init        # starter rules file
```

- **Ask for (or find) the rules file first.** If the team has a
  `utmforge.toml`, always pass `--config`. If they have a naming
  convention in a doc, translate it into a config and show it to them
  before linting against it. If they have neither, run without a
  config (universal checks only) and offer `init` — don't invent an
  allowed-source list for them.
- Exit codes: 0 clean, 1 findings at/above `--fail-on` (default
  error), 2 usage/file/config. A 1 from `lint` is a result, not a
  crash — read the findings.
- CSV row numbers are 1-based data rows (header excluded). If the URL
  column isn't auto-detected, the error lists the headers; pass
  `--url-column NAME` rather than editing the user's sheet.

## Working with the user

- **Building:** give them the tagged URL(s) and mention anything the
  tool changed (`FB -> facebook`) — silently "correcting" someone's
  campaign name without saying so causes the next argument. If a row
  errors (source not allowed, campaign breaks the pattern), surface
  it and ask; don't quietly pick a different value.
- **Linting:** lead with counts and the cross-row findings
  (`inconsistent_value` first — that's the one splitting their GA4
  reports), then errors by row, then warnings as a group. Explain
  severity plainly: errors = data wrong or missing in GA4, warnings =
  arrives but ugly.
- **Fixing:** `fix` is mechanical only and never invents a missing
  campaign/source/medium. Present the fixed sheet plus the short list
  of rows that still need a human, and ask the user for those values.
  Never fill them in by guessing from context.
- Be honest about history: utmforge stops new mess; it cannot re-tag
  sessions already in GA4. For the old data, suggest a custom channel
  grouping or a reporting-layer calculated field.

## Hard limits

- Campaign sheets are often client-confidential: keep them local,
  don't paste them into external services, don't commit them to git.
- Don't loosen the config to make findings disappear (adding `tiktok`
  to allowed sources is the user's governance decision — propose it,
  don't just do it).
- No link shortening, redirect following or network calls — the tool
  has none, and neither should your workflow around it unless the
  user explicitly asks.
