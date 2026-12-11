import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utmforge.cli import main
from utmforge.config import Config, ConfigError, from_mapping, load
from utmforge.core import build, fix_url, normalize_value
from utmforge.lint import fails, lint_many, lint_url

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CLEAN = ("https://example.com/a?utm_source=google&utm_medium=cpc"
         "&utm_campaign=2026-spring-sale")


def codes(findings):
    return [f.code for f in findings]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Normalize(unittest.TestCase):
    def setUp(self):
        self.cfg = Config()

    def test_lowercase_spaces_and_alias(self):
        self.assertEqual(normalize_value("source", "FB", self.cfg)[0], "facebook")
        self.assertEqual(normalize_value("source", "Facebook Ads", self.cfg)[0],
                         "facebook")
        self.assertEqual(normalize_value("medium", "PPC", self.cfg)[0], "cpc")

    def test_separator_conversion_both_ways(self):
        self.assertEqual(
            normalize_value("campaign", "2026_Spring  Sale!", self.cfg)[0],
            "2026-spring-sale")
        snake = Config(separator="_")
        self.assertEqual(
            normalize_value("campaign", "2026-Spring Sale", snake)[0],
            "2026_spring_sale")

    def test_idempotent(self):
        for value in ("FB", "2026_Spring Sale", "a--b", "  x  "):
            once = normalize_value("campaign", value, self.cfg)[0]
            self.assertEqual(normalize_value("campaign", once, self.cfg)[0], once)

    def test_lowercase_can_be_turned_off(self):
        cfg = Config(lowercase=False)
        self.assertEqual(normalize_value("campaign", "SpringSale", cfg)[0],
                         "SpringSale")


class Build(unittest.TestCase):
    def test_build_normalises_and_reports_changes(self):
        url, changes = build("https://example.com/spring",
                             {"source": "FB", "medium": "Paid Social",
                              "campaign": "2026 Spring Sale"}, Config())
        self.assertEqual(url, "https://example.com/spring?utm_source=facebook"
                              "&utm_medium=paid-social"
                              "&utm_campaign=2026-spring-sale")
        self.assertEqual({c.param for c in changes},
                         {"utm_source", "utm_medium", "utm_campaign"})

    def test_non_utm_params_fragment_and_path_untouched(self):
        url, _ = build("https://example.com/A%20B?gclid=XyZ&ref=Home#Pricing",
                       {"source": "google", "medium": "cpc",
                        "campaign": "x"}, Config())
        self.assertIn("/A%20B?gclid=XyZ&ref=Home&utm_source=google", url)
        self.assertTrue(url.endswith("#Pricing"))

    def test_existing_utm_replaced_not_duplicated(self):
        url, _ = build(CLEAN, {"source": "bing", "medium": "cpc",
                               "campaign": "new"}, Config())
        self.assertEqual(url.count("utm_source="), 1)
        self.assertIn("utm_source=bing", url)

    def test_no_fix_keeps_values(self):
        url, changes = build("https://example.com/",
                             {"source": "FB", "medium": "cpc", "campaign": "X"},
                             Config(), fix=False)
        self.assertIn("utm_source=FB", url)
        self.assertEqual(changes, [])

    def test_blank_optional_params_omitted(self):
        url, _ = build("https://example.com/",
                       {"source": "google", "medium": "cpc", "campaign": "x",
                        "term": "  ", "content": ""}, Config())
        self.assertNotIn("utm_term", url)
        self.assertNotIn("utm_content", url)


class Lint(unittest.TestCase):
    def test_clean_url_has_no_findings(self):
        self.assertEqual(lint_url(CLEAN, Config()), [])

    def test_untagged_and_invalid(self):
        self.assertEqual(codes(lint_url("https://example.com/a", Config())),
                         ["untagged"])
        self.assertEqual(codes(lint_url("example.com/a?utm_source=x", Config())),
                         ["invalid_url"])

    def test_missing_required_and_empty(self):
        found = lint_url("https://e.com/?utm_source=google&utm_medium=",
                         Config())
        self.assertIn("empty_value", codes(found))
        self.assertIn("missing_required", codes(found))  # campaign

    def test_misspelled_param_suggests_real_one(self):
        found = lint_url("https://e.com/?utm_source=google&utm_medium=cpc"
                         "&utm_campain=x", Config())
        typo = [f for f in found if f.code == "misspelled_param"]
        self.assertEqual(typo[0].suggestion, "utm_campaign")
        self.assertEqual(typo[0].severity, "error")

    def test_allowed_list_checks_normalised_value(self):
        cfg = from_mapping({"allowed": {"source": ["facebook"]}})
        # FB is messy (warnings) but it IS an allowed source, not an error.
        found = lint_url("https://e.com/?utm_source=FB&utm_medium=cpc"
                         "&utm_campaign=x", cfg)
        self.assertNotIn("not_allowed", codes(found))
        self.assertIn("alias", codes(found))
        found = lint_url("https://e.com/?utm_source=tiktok&utm_medium=cpc"
                         "&utm_campaign=x", cfg)
        self.assertIn("not_allowed", codes(found))

    def test_pattern_pair_and_duplicate_param(self):
        cfg = from_mapping({
            "patterns": {"campaign": "^20[0-9]{2}-[a-z-]+$"},
            "allowed_source_medium": ["google/cpc"]})
        found = lint_url("https://e.com/?utm_source=google&utm_medium=email"
                         "&utm_campaign=spring&utm_campaign=other", cfg)
        self.assertTrue({"pattern_mismatch", "pair_not_allowed",
                         "duplicate_param"} <= set(codes(found)))

    def test_source_equals_medium_and_too_long(self):
        found = lint_url("https://e.com/?utm_source=email&utm_medium=email"
                         "&utm_campaign=" + "x" * 120, Config())
        self.assertIn("source_equals_medium", codes(found))
        self.assertIn("too_long", codes(found))

    def test_cross_row_inconsistent_duplicate_and_landing(self):
        found = lint_many([
            CLEAN,
            CLEAN,  # exact duplicate
            "https://example.com/a?utm_source=google&utm_medium=cpc"
            "&utm_campaign=2026_Spring%20Sale",
            "https://example.com/other?utm_source=google&utm_medium=cpc"
            "&utm_campaign=2026-spring-sale",
        ], Config())
        self.assertIn("duplicate_url", codes(found))
        self.assertIn("inconsistent_value", codes(found))
        self.assertIn("same_tags_different_landing", codes(found))
        cross = [f for f in found if f.code == "inconsistent_value"][0]
        self.assertIsNone(cross.row)
        self.assertEqual(cross.suggestion, "2026-spring-sale")

    def test_fail_on_thresholds(self):
        warnings = lint_url("https://e.com/?utm_source=Google&utm_medium=cpc"
                            "&utm_campaign=x", Config())
        self.assertFalse(fails(warnings, "error"))
        self.assertTrue(fails(warnings, "warning"))
        self.assertFalse(fails(warnings, "none"))


class Fix(unittest.TestCase):
    def test_fix_cleans_typo_duplicates_and_empties(self):
        fixed, changes = fix_url(
            "https://e.com/a?gclid=AbC&utm_source=FB&utm_source=google"
            "&utm_medium=Paid_Social&utm_campain=2026_Spring%20Sale"
            "&utm_term=", Config())
        self.assertEqual(fixed, "https://e.com/a?gclid=AbC&utm_source=facebook"
                                "&utm_medium=paid-social"
                                "&utm_campaign=2026-spring-sale")
        self.assertGreaterEqual(len(changes), 4)

    def test_fix_never_invents_missing_values(self):
        fixed, _ = fix_url("https://e.com/?utm_source=google", Config())
        self.assertNotIn("utm_campaign", fixed)
        self.assertIn("missing_required", codes(lint_url(fixed, Config())))

    def test_fix_is_idempotent_and_keeps_unknown_params(self):
        once, _ = fix_url("https://e.com/?utm_source=FB&utm_medium=cpc"
                          "&utm_campaign=X%20Y&utm_creative=blue", Config())
        twice, changes = fix_url(once, Config())
        self.assertEqual(once, twice)
        self.assertEqual(changes, [])
        self.assertIn("utm_creative=blue", once)


class ConfigLoading(unittest.TestCase):
    def test_toml_and_json_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "c.toml"
            toml.write_text('[rules]\nseparator = "_"\n'
                            '[allowed]\nsource = ["google"]\n')
            js = Path(tmp) / "c.json"
            js.write_text(json.dumps({"separator": "_",
                                      "allowed": {"source": ["google"]}}))
            self.assertEqual(load(toml).separator, load(js).separator)
            self.assertEqual(load(toml).allowed, load(js).allowed)

    def test_alias_removal_and_team_alias(self):
        cfg = from_mapping({"aliases": {"medium": {"ppc": ""},
                                        "source": {"meta": "facebook"}}})
        self.assertEqual(normalize_value("medium", "ppc", cfg)[0], "ppc")
        self.assertEqual(normalize_value("source", "Meta", cfg)[0], "facebook")

    def test_bad_configs_raise_config_error(self):
        for bad in ({"separator": "/"},
                    {"required": ["audience"]},
                    {"patterns": {"campaign": "([unclosed"}},
                    {"allowed_source_medium": ["google-cpc"]}):
            with self.assertRaises(ConfigError):
                from_mapping(bad)


class Cli(unittest.TestCase):
    def test_build_single_stdout_is_only_the_url(self):
        code, out, err = run("build", "https://example.com/spring",
                             "--source", "FB", "--medium", "Paid Social",
                             "--campaign", "2026 Spring Sale")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("utm_source=facebook", out)
        self.assertIn("fixed utm_source", err)

    def test_lint_exit_codes_and_json(self):
        self.assertEqual(run("lint", CLEAN)[0], 0)
        self.assertEqual(run("validate", "https://e.com/")[0], 1)
        code, out, _ = run("lint", "--csv", str(EXAMPLES / "messy-links.csv"),
                           "--config", str(EXAMPLES / "utmforge.toml"),
                           "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["summary"]["urls"], 7)
        self.assertIn("inconsistent_value",
                      [f["code"] for f in data["findings"]])
        self.assertEqual(run("lint", "--csv",
                             str(EXAMPLES / "messy-links.csv"),
                             "--fail-on", "none")[0], 0)

    def test_bulk_build_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_csv = Path(tmp) / "tagged.csv"
            code, _, _ = run("build", "--csv", str(EXAMPLES / "campaigns.csv"),
                             "--config", str(EXAMPLES / "utmforge.toml"),
                             "-o", str(out_csv))
            self.assertEqual(code, 0)
            rows = list(csv.DictReader(io.StringIO(out_csv.read_text())))
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(r["status"] == "ok" for r in rows))
            # The output must lint clean under the same rules.
            self.assertEqual(run("lint", "--csv", str(out_csv),
                                 "--url-column", "tagged_url",
                                 "--config",
                                 str(EXAMPLES / "utmforge.toml"))[0], 0)

    def test_bulk_build_flags_fill_blank_cells_and_bad_rows_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.csv"
            src.write_text("url,medium,campaign\n"
                           "https://e.com/a,cpc,2026-x\n"
                           "https://e.com/b,cpc,\n")
            code, out, _ = run("build", "--csv", str(src),
                               "--source", "google", "--json")
            self.assertEqual(code, 1)  # second row has no campaign
            data = json.loads(out)
            self.assertIn("utm_source=google", data["rows"][0]["tagged_url"])
            self.assertTrue(data["rows"][1]["findings"])

    def test_fix_csv_and_remaining_errors(self):
        code, out, _ = run("fix", "--csv", str(EXAMPLES / "messy-links.csv"),
                           "--config", str(EXAMPLES / "utmforge.toml"))
        self.assertEqual(code, 1)  # untagged + tiktok rows need a human
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertIn("utm_source=facebook", rows[1]["fixed_url"])
        self.assertIn("utm_campaign=2026-spring-sale", rows[2]["fixed_url"])
        self.assertTrue(rows[5]["remaining_findings"])

    def test_init_writes_parseable_config_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "utmforge.toml")
            self.assertEqual(run("init", path)[0], 0)
            self.assertIn("google", load(path).allowed["source"])
            self.assertEqual(run("init", path)[0], 2)

    def test_usage_and_file_errors_are_exit_2(self):
        self.assertEqual(run("lint", "--csv", "/nope/missing.csv")[0], 2)
        self.assertEqual(run("build")[0], 2)
        with tempfile.TemporaryDirectory() as tmp:
            weird = Path(tmp) / "x.csv"
            weird.write_text("name,notes\na,b\n")
            code, _, err = run("lint", "--csv", str(weird))
            self.assertEqual(code, 2)
            self.assertIn("--url-column", err)


if __name__ == "__main__":
    unittest.main()
