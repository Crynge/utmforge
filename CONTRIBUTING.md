# Contributing to utmforge

Thanks for looking. This is a small, deliberately boring tool; the best contributions keep it that way.

## Ground rules

- **Stdlib only, Python 3.11+.** No dependencies, no network calls, no telemetry, no API keys. If a feature needs any of those, open an issue first — it probably belongs in a different tool.
- **Deterministic over clever.** Every finding must be explainable in one sentence and reproducible from the config. No heuristics that fire "sometimes".
- **Never invent data.** `fix` may clean, rename an obvious typo, and drop duplicates/empties. It may not guess a missing campaign, source or medium. Pull requests that add guessing will be declined, kindly.
- **Never touch non-UTM parameters**, the path, or the fragment. There are tests for this; keep them passing.
- **Aliases need evidence.** A new built-in alias should be unambiguous in the wild (`fb` → `facebook`). Team decisions (`meta` vs `facebook`, `x` vs `twitter`) belong in config examples, not in defaults.

## Working on it

```bash
git clone https://github.com/Crynge/utmforge.git
cd utmforge
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m utmforge lint --csv examples/messy-links.csv --config examples/utmforge.toml
```

No install step, no formatter config to fight with — match the surrounding style, keep functions small, and explain *why* in comments where a rule isn't obvious (the severity split in `lint.py` is the model).

## Pull requests

- One change per PR, with a test that fails without it.
- New lint rule? Include: the code, the severity and why (error = data wrong/missing in GA4; warning = data arrives but ugly), a row in the README checks table, and a test.
- Changed output? Re-capture the README examples by actually running the commands. Hand-typed "example output" is how docs start lying.
- Don't commit real campaign sheets, client names or live URLs. Synthetic `example.com` data only.

## Issues

Bug reports are gold when they include the exact URL or a two-row CSV, the config (or "no config"), the command, and what you expected. Redact the domain if you need to — `example.com` reproduces just as well.

Naming-convention disagreements are welcome too, with one caveat: utmforge's job is to enforce *your* convention, so "my team uses underscores" is a config, not a bug. "There's no way to express my convention" is a real issue — file that one.
