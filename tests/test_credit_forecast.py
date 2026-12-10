import copy
import html
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "shell-cowork-advisor" / "shared" / "credit_forecast.py"
spec = importlib.util.spec_from_file_location("credit_forecast", SCRIPT)
forecast = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True  # Keep __pycache__ out of the packaged source directory.
spec.loader.exec_module(forecast)
sys.path.insert(0, str(ROOT / "scripts"))
import build_plugin as build
from render_examples import ReportParser, report_kit


def scenario():
    return {
        "version": "2",
        "as_of": "2026-11-08",
        "scenario": "Synthetic weekly project briefing",
        "task": {
            "summary": "Read synthetic notes, draft one briefing and one question list for review.",
            "model": "Auto (organisation default); exact model not disclosed",
            "sources": "Three synthetic documents and one synthetic Teams thread from the past week",
            "outputs": "One briefing document and one question list, both as drafts",
            "tools": ["Read SharePoint documents", "Read Teams channel", "Draft Word document"],
            "deliverables": 2,
            "consequential_actions": 0,
            "systems": 2,
            "history": "week_project",
            "max_retries": 1,
            "max_revisions": 1,
        },
        "bands": {"source": "published", "checked_on": "2026-11-08"},
        "usage": {"users": 3, "runs_per_user_per_month": 4, "confirmed": True},
        "price": {"use": "published_list", "checked_on": "2026-11-08"},
    }


def measured(samples):
    return {
        "type": "measured",
        "unit": "credits_per_run",
        "source": "Synthetic comparable /cost session totals",
        "as_of": "2026-11-08",
        "scope": "whole_run",
        "comparable": True,
        "covers_all_credits": True,
        "includes_planning": False,
        "samples": samples,
    }


def in_file(brief):
    """Everything a reader can open, as text: entities decoded, the machine-readable block left out."""
    return html.unescape(brief.split("<details>\n<summary>Machine-readable")[0])


def visible(brief):
    """What a reader sees before opening anything: fold titles stay, fold bodies go."""
    page = brief.split("<details>\n<summary>Machine-readable")[0]
    page = re.sub(r"(?s)<details\b[^>]*>\s*<summary>(.*?)</summary>.*?</details>", r" \1 ", page)
    return html.unescape(page)


class CreditForecastTests(unittest.TestCase):
    def test_medium_task_is_predicted_from_the_published_band(self):
        data = scenario()
        result = forecast.estimate(data)
        self.assertEqual(result, forecast.estimate(copy.deepcopy(data)))
        self.assertEqual(result["task"]["tier"], "medium")
        self.assertEqual(result["per_run"]["status"], "predicted")
        self.assertEqual(result["per_run"]["credits"], ["300", "700"])
        self.assertEqual(result["per_run"]["basis"]["kind"], "published_band")
        self.assertIn("November 2026", result["per_run"]["basis"]["source"])
        self.assertEqual(result["per_run"]["published_band"]["checked_on"], "2026-11-08")
        self.assertIs(result["per_run"]["published_band"]["stale"], False)
        self.assertEqual(result["monthly"]["runs"], "12")
        self.assertEqual(result["monthly"]["first_month_credits"], ["3600", "8400"])
        self.assertEqual(result["monthly"]["following_month_credits"], ["3600", "8400"])
        self.assertEqual(result["monthly"]["first_year_credits"], ["43200", "100800"])
        cost = result["monthly"]["cost"]
        self.assertEqual(cost["kind"], "published_list")
        self.assertEqual(cost["currency"], "USD")
        self.assertEqual(cost["rate_per_credit"], "0.01")
        self.assertEqual(cost["first_month"], ["36", "84"])
        self.assertEqual(cost["first_year"], ["432", "1008"])
        self.assertEqual(cost["first_year_against_prepurchase_tier_1"], "below")
        self.assertEqual(cost["first_year_share_of_prepurchase_tier_1_percent"], ["14.4", "33.6"])
        self.assertEqual(result["gaps"]["task"], [])
        self.assertEqual(result["gaps"]["monthly"], [])
        self.assertEqual(result["gaps"]["cost"], [])
        self.assertIn("list price", " ".join(result["assumptions"]))

    def test_highest_signal_sets_the_tier(self):
        light = scenario()
        light["task"].update({"deliverables": 1, "systems": 1, "history": "thread_day"})
        self.assertEqual(forecast.estimate(light)["task"]["tier"], "light")
        self.assertEqual(forecast.estimate(light)["per_run"]["credits"], ["100", "300"])
        for key, value in (("deliverables", 4), ("consequential_actions", 6), ("systems", 4), ("history", "quarter_broad")):
            with self.subTest(signal=key):
                data = scenario()
                data["task"][key] = value
                result = forecast.estimate(data)
                self.assertEqual(result["task"]["tier"], "heavy")
                self.assertEqual(result["per_run"]["status"], "predicted_lower_bound")
                self.assertEqual(result["per_run"]["credits"], ["700", None])
                self.assertEqual(result["monthly"]["following_month_credits"], ["8400", None])
                self.assertEqual(result["monthly"]["cost"]["first_month"], ["84", None])
                self.assertIsNone(result["per_run"]["sensitivity"]["heavier_tier"])
                self.assertTrue(any("no published upper limit" in text for text in result["assumptions"]))

    def test_missing_signal_blocks_the_per_run_figure_only(self):
        data = scenario()
        del data["task"]["history"]
        result = forecast.estimate(data)
        self.assertIsNone(result["task"]["tier"])
        self.assertEqual(result["per_run"]["status"], "not_estimated")
        self.assertIsNone(result["per_run"]["credits"])
        self.assertIsNone(result["monthly"]["first_month_credits"])
        self.assertIsNone(result["monthly"]["cost"])
        self.assertEqual(result["gaps"]["task"], ["Complexity signal task.history is missing"])
        self.assertEqual(result["monthly"]["users"], 3)
        brief = visible(forecast.render_brief(result))
        self.assertIn("Not predicted yet", brief)
        self.assertIn("Open, blocks a figure", brief)
        answer = brief.split('aria-label="Findings">')[0]
        self.assertIn('aria-label="In short">', answer)
        self.assertNotIn("300 to 700", answer)  # The ladder still shows all bands below.
        self.assertNotIn("list price", answer)  # No money figure, so no price assumption.

    def test_band_check_is_required_and_staleness_is_flagged(self):
        data = scenario()
        del data["bands"]
        result = forecast.estimate(data)
        self.assertEqual(result["per_run"]["status"], "not_estimated")
        self.assertTrue(any("bands.checked_on" in gap for gap in result["gaps"]["task"]))
        self.assertEqual(result["per_run"]["published_band"]["range"], ["300", "700"])  # Shown, not used.
        stale = scenario()
        stale["bands"]["checked_on"] = "2026-07-01"
        result = forecast.estimate(stale)
        self.assertEqual(result["per_run"]["status"], "predicted")
        self.assertIs(result["per_run"]["published_band"]["stale"], True)
        self.assertTrue(any("re-check" in text for text in result["assumptions"]))
        self.assertIn("re-check advised", in_file(forecast.render_brief(result)))

    def test_measured_runs_override_the_band_and_are_compared_with_it(self):
        inside = scenario()
        inside["basis"] = measured([310, 420, 560])
        result = forecast.estimate(inside)
        self.assertEqual(result["per_run"]["credits"], ["310", "560"])
        self.assertEqual(result["per_run"]["basis"]["kind"], "measured")
        self.assertEqual(result["per_run"]["basis"]["sample_size"], 3)
        self.assertEqual(result["per_run"]["basis"]["against_published_band"], "inside the published band")
        self.assertEqual(result["monthly"]["following_month_credits"], ["3720", "6720"])
        brief = visible(forecast.render_brief(result))
        self.assertIn("3 observed whole-run total(s)", brief)
        self.assertIn("inside the published band", brief)
        below = scenario()
        below["basis"] = measured([50, 80, 90])
        self.assertEqual(forecast.estimate(below)["per_run"]["basis"]["against_published_band"], "below the published band")
        single = scenario()
        single["basis"] = measured([900])
        result = forecast.estimate(single)
        self.assertEqual(result["per_run"]["basis"]["kind"], "published_band")
        self.assertEqual(result["per_run"]["credits"], ["300", "700"])
        reference = result["per_run"]["reference_basis"]
        self.assertEqual(reference["range"], ["900", "900"])
        self.assertEqual(reference["against_published_band"], "above the published band")
        self.assertTrue(any("only 1 observation(s)" in text for text in reference["not_used_because"]))
        self.assertTrue(any("not 1 supplied observation(s) (900 credits)" in text for text in result["assumptions"]))
        self.assertIn("shown for reference only and do not drive this forecast", visible(forecast.render_brief(result)))
        official = scenario()
        official["basis"] = {**measured([1]), "type": "official", "range": [250, 650], "includes_planning": True}
        del official["basis"]["samples"]
        result = forecast.estimate(official)
        self.assertEqual(result["per_run"]["credits"], ["250", "650"])
        self.assertEqual(result["per_run"]["planning"]["treatment"], "included_in_basis")
        official["planning"] = {"type": "measured", "source": "x", "as_of": "2026-11-08", "frequency": "per_run", "samples": [10]}
        with self.assertRaisesRegex(ValueError, "planning"):
            forecast.estimate(official)

    def test_unconfirmed_usage_is_an_assumption_not_a_block(self):
        data = scenario()
        data["usage"]["confirmed"] = False
        result = forecast.estimate(data)
        self.assertEqual(result["monthly"]["following_month_credits"], ["3600", "8400"])
        self.assertIs(result["monthly"]["confirmed"], False)
        self.assertTrue(any("planning assumption" in text for text in result["assumptions"]))
        self.assertIn("(planning assumption)", visible(forecast.render_brief(result)))
        data["usage"] = None
        result = forecast.estimate(data)
        self.assertIsNone(result["monthly"]["following_month_credits"])
        self.assertIsNone(result["monthly"]["cost"])
        self.assertTrue(result["gaps"]["monthly"])
        self.assertIn("Add the number of users and runs per month", visible(forecast.render_brief(result)))

    def test_planning_once_and_per_run_are_counted_correctly(self):
        once = scenario()
        once["planning"] = {
            "type": "measured", "source": "Synthetic set-up sessions", "as_of": "2026-11-08",
            "frequency": "once", "count": 2, "samples": [120, 260],
        }
        result = forecast.estimate(once)
        self.assertEqual(result["per_run"]["inclusive_credits"], ["300", "700"])
        self.assertEqual(result["monthly"]["first_month_credits"], ["3840", "8920"])
        self.assertEqual(result["monthly"]["following_month_credits"], ["3600", "8400"])
        self.assertEqual(result["monthly"]["first_year_credits"], ["43440", "101320"])
        brief = visible(forecast.render_brief(result))
        self.assertIn("one-time set-up 120 to 260 credits x 2", brief)
        per_run = scenario()
        per_run["planning"] = {
            "type": "official", "source": "Synthetic", "as_of": "2026-11-08",
            "frequency": "per_run", "range": [120, 260],
        }
        result = forecast.estimate(per_run)
        self.assertEqual(result["per_run"]["inclusive_credits"], ["420", "960"])
        self.assertEqual(result["monthly"]["following_month_credits"], ["5040", "11520"])
        self.assertIn("plus planning per run 120 to 260 credits", visible(forecast.render_brief(result)))
        per_run["planning"]["count"] = 1
        with self.assertRaisesRegex(ValueError, "count"):
            forecast.estimate(per_run)

    def test_confirmed_price_replaces_the_list_price(self):
        data = scenario()
        data["price"] = {
            "rate": 0.009, "currency": "EUR", "source": "Synthetic contract rate", "as_of": "2026-11-08",
            "purchase_option": "Synthetic pre-purchase plan", "scope": "Copilot Credits only",
        }
        result = forecast.estimate(data)
        cost = result["monthly"]["cost"]
        self.assertEqual(cost["kind"], "confirmed")
        self.assertEqual(cost["currency"], "EUR")
        self.assertEqual(cost["first_month"], ["32.4", "75.6"])
        self.assertIn("EUR 32.40 to 75.60", visible(forecast.render_brief(result)))
        self.assertFalse(any("list price" in text for text in result["assumptions"]))
        del data["price"]["scope"]
        result = forecast.estimate(data)
        self.assertIsNone(result["monthly"]["cost"])
        self.assertIn("price.scope is missing", result["gaps"]["cost"])
        data = scenario()
        data["price"] = None
        result = forecast.estimate(data)
        self.assertIsNone(result["monthly"]["cost"])
        self.assertEqual(result["monthly"]["following_month_credits"], ["3600", "8400"])

    def test_sensitivity_rows_use_stated_retries(self):
        result = forecast.estimate(scenario())
        sensitivity = result["per_run"]["sensitivity"]
        self.assertEqual(sensitivity["heavier_tier"]["tier"], "heavy")
        self.assertEqual(sensitivity["heavier_tier"]["credits_per_month"], ["8400", None])
        self.assertEqual(sensitivity["retries_exhausted"]["retries"], 1)
        self.assertEqual(sensitivity["retries_exhausted"]["credits_per_run"], ["600", "1400"])
        self.assertEqual(sensitivity["retries_exhausted"]["credits_per_month"], ["7200", "16800"])
        none = scenario()
        none["task"]["max_retries"] = 0
        self.assertEqual(forecast.estimate(none)["per_run"]["sensitivity"]["retries_exhausted"]["credits_per_run"], ["300", "700"])
        unstated = scenario()
        del unstated["task"]["max_retries"]
        result = forecast.estimate(unstated)
        self.assertEqual(result["per_run"]["sensitivity"]["retries_exhausted"]["retries"], 1)
        self.assertTrue(any("max_retries not stated" in text for text in result["assumptions"]))

    def test_large_volume_notes_the_first_prepurchase_tier(self):
        data = scenario()
        data["usage"] = {"users": 300, "runs_per_user_per_month": 10, "confirmed": True}
        result = forecast.estimate(data)
        self.assertEqual(result["monthly"]["first_year_credits"], ["10800000", "25200000"])
        self.assertEqual(result["monthly"]["cost"]["first_year_against_prepurchase_tier_1"], "reaches")
        brief = visible(forecast.render_brief(result))
        self.assertIn("3,600 to 8,400 percent of the first pre-purchase plan tier", in_file(forecast.render_brief(result)))
        self.assertIn("so at or above that tier on its own", in_file(forecast.render_brief(result)))
        self.assertIn("tenant-wide pooled consumption", in_file(forecast.render_brief(result)))
        self.assertIn("10,800,000 to 25,200,000 credits", brief)
        self.assertIn("USD 108,000.00 to 252,000.00", brief)

    def test_persona_benchmark_stays_separate_from_the_task(self):
        data = scenario()
        data["benchmark"] = {
            "unit": "credits_per_user_day", "source": "Synthetic estimator reading", "as_of": "2026-11-08",
            "assumptions": "Illustrative persona, not this task", "range": [100, 280], "users": 2, "days_per_month": 22,
        }
        result = forecast.estimate(data)
        self.assertEqual(result["benchmark"]["monthly_credits"], ["4400", "12320"])
        self.assertEqual(result["per_run"]["credits"], ["300", "700"])
        brief = visible(forecast.render_brief(result))
        self.assertIn("Team-level reference, not this task", brief)
        self.assertIn("4,400 to 12,320 credits per month", brief)

    def test_calibration_counts_hits_and_misses(self):
        data = scenario()
        data["calibration"] = {
            "source": "Synthetic independent /cost observations", "forecast_issued_on": "2026-11-01",
            "observed_as_of": "2026-11-08", "independent": True, "comparable": True,
            "forecast": [300, 700], "observed": [280, 410, 760],
        }
        result = forecast.estimate(data)
        calibration = result["calibration"]
        self.assertEqual((calibration["within_range"], calibration["below_range"], calibration["above_range"]), (1, 1, 1))
        self.assertEqual(calibration["max_overestimate"], "20")
        self.assertEqual(calibration["max_underestimate"], "60")
        brief = forecast.render_brief(result)
        self.assertIn("1 / 1 / 1", in_file(brief))
        risks = visible(brief).split('aria-label="Risks">')[1].split("</section>")[0]
        self.assertIn(
            "The forecast of 2026-11-01 (300 to 700 credits) missed 2 of 3 observed runs: 1 above, 1 below; "
            "largest underestimate 60 credits, largest overestimate 20 credits.", risks,
        )
        self.assertIn("Nothing blocks the figures, but observed runs disagree with the forecast.", risks)
        self.assertNotIn("<p>Nothing blocks the figures.</p>", risks)
        data["calibration"]["independent"] = False
        result = forecast.estimate(data)
        self.assertIsNone(result["calibration"])
        self.assertTrue(result["gaps"]["calibration"])
        self.assertIn("run the task three times", in_file(forecast.render_brief(result)))

    def test_invalid_inputs_are_errors_not_zero_estimates(self):
        cases = []
        data = scenario()
        data["version"] = "1"
        cases.append(data)
        data = scenario()
        data["task"]["history"] = "forever"
        cases.append(data)
        data = scenario()
        data["task"]["tools"].append("Read Teams channel")
        cases.append(data)
        data = scenario()
        data["task"]["deliverables"] = -1
        cases.append(data)
        data = scenario()
        data["task"]["systems"] = 0
        cases.append(data)
        data = scenario()
        data["bands"]["source"] = "guess"
        cases.append(data)
        data = scenario()
        data["bands"]["checked_on"] = "2026-11-09"  # After as_of.
        cases.append(data)
        data = scenario()
        data["price"]["use"] = "contract"
        cases.append(data)
        data = scenario()
        data["price"] = {"rate": 0, "currency": "EUR", "source": "x", "as_of": "2026-11-08", "purchase_option": "x", "scope": "x"}
        cases.append(data)
        data = scenario()
        data["usage"]["users"] = True
        cases.append(data)
        data = scenario()
        data["usage"]["runs_per_user_per_month"] = 0
        cases.append(data)
        data = scenario()
        data["basis"] = measured([])
        cases.append(data)
        data = scenario()
        data["basis"] = measured([float("nan")])
        cases.append(data)
        data = scenario()
        data["task"]["summary"] = "Briefing\u202e for review"  # Bidi override.
        cases.append(data)
        data = scenario()
        data["scenario"] = "Briefing\x00"
        cases.append(data)
        for data in cases:
            with self.subTest(data=data), self.assertRaises((ValueError, TypeError)):
                forecast.estimate(data)

    def test_packaged_script_matches_source_and_executes_with_stdin(self):
        products = build.outputs()
        source = SCRIPT.read_bytes()
        for name in ("shell-platform-recommendation", "shell-cowork-usecase-handbook"):
            product = next(data for archive, (data, _) in products.items()
                           if archive.startswith(f"skill-{name}-"))
            with self.subTest(skill=name), ZipFile(io.BytesIO(product)) as archive:
                packaged = archive.read("scripts/credit_forecast.py")
                self.assertEqual(packaged, source)
                with tempfile.TemporaryDirectory(prefix="shell-forecast-") as directory:
                    script = Path(directory) / "credit_forecast.py"
                    script.write_bytes(packaged)
                    completed = subprocess.run(
                        [sys.executable, str(script)],
                        input=json.dumps(scenario()), text=True, capture_output=True, check=True,
                    )
                self.assertEqual(json.loads(completed.stdout), forecast.estimate(scenario()))
                self.assertEqual(completed.stderr, "")

    def test_brief_answers_first_and_escapes_untrusted_text(self):
        data = scenario()
        data["scenario"] = '<script>alert(1)</script> & "briefing"'
        data["task"]["tools"][0] = "<img src=x onerror=alert(1)>"
        brief = forecast.render_brief(forecast.estimate(data))
        self.assertTrue(brief.startswith("<!doctype html>"))
        self.assertTrue(brief.endswith("</html>\n"))
        self.assertEqual(brief.count("<script>"), 3)  # Only the rich-html-report template engine.
        self.assertNotIn("<img", brief)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;briefing&quot;", brief)
        parser = ReportParser()
        parser.feed(brief)
        self.assertEqual(parser.resources, [])
        self.assertEqual(parser.logos, 1)
        self.assertEqual(brief.count(report_kit().SHELL_LOGO_SVG), 1)
        self.assertEqual(parser.links, [])  # The contents bar is built by the template's script.
        self.assertEqual(parser.scripts, list(report_kit().TEMPLATE_SCRIPTS))
        self.assertNotRegex(brief, r"(?i)@import|url\(|https?://")
        self.assertNotIn("$0.01", brief)
        shown = visible(brief)
        for text in (
            "Predicted", "Medium task", "300 to 700 credits", "3,600 to 8,400 credits",
            "43,200 to 100,800 credits", "USD 36.00 to 84.00", "USD 432.00 to 1,008.00",
            "3 users x 4 runs each = 12 runs per month (confirmed)",
            ("Before deployment, plan for <strong>USD 36.00 to 84.00 a month</strong> and USD 432.00 to 1,008.00 "
             "in the first year at list price. That is 12 runs a month at 300 to 700 credits each."),
            "What this Cowork task is expected to cost, worked out before anyone runs it.",
            "Plan for, each month (list price)", "How firm is this", "Planning estimate",
            "From Microsoft's published planning figures, before anything has run. Not a guarantee.",
            "What a month could cost", "How the number is built",
            "Credits are the unit Microsoft bills Cowork in; a run is one complete execution of the task.",
            "The task", "What the forecast rests on", "Microsoft's published planning figures, checked 2026-11-08.",
            "Price: 0.01 USD per credit, Microsoft list price, not a Shell rate.",
            "Nothing has run: no credits spent, no tenant contacted.",
            "Why this task size", "November 2026 edition",
            "Decision or commitment", "Not assigned", "No date",
            "Nothing blocks the figures. These could still raise the cost:", "Path forward", "Open, path known",
            "If the task turns out heavy: 700+ credits per run, 8,400+ credits a month (USD 84.00+)",
            "If every run uses its retry: 600 to 1,400 credits per run, 7,200 to 16,800 credits a month (USD 72.00 to 168.00)",
            "Keep the retry limit low; the pilot shows how often runs retry.",
            "Measure three pilot runs before rollout; they show the real size.",
            "Owner: not assigned",
            "Money and purchasing", "Credits only; licences excluded.",
            "guide check attested 2026-11-08",
            "The task as planned", "each run, credit spend, purchase or tenant access needs its own approval.",
            "After approval: measure three pilot runs",
            "/cost and the bill show credits only once spent",
            "assumptions and limits behind the figures", "Internal planning draft",
        ):
            with self.subTest(text=text):
                self.assertIn(text, shown)
        opened = in_file(brief)
        for text in (
            "rough planning estimates", "The highest tier triggered by any signal decides the band",
            "Not a Shell contract rate", "14.4 to 33.6 percent of the first pre-purchase plan tier",
            "so below that tier on its own", "tenant-wide pooled consumption",
            "planning heuristic, deliberately conservative", "Dispute any signal",
            "Credit Estimator showed tighter per-prompt bands", "needs its own approval at run time",
            "Neither is a guaranteed limit",
        ):
            with self.subTest(folded=text):
                self.assertIn(text, opened)
                self.assertNotIn(text, shown)
        self.assertIn("Machine-readable result", brief)
        # The ladder marks exactly one chosen tier and draws three bars with class-based widths only.
        self.assertEqual(opened.count('class="chosen"'), 1)
        ladder = opened.split('<ol class="ladder">')[1].split("</ol>")[0]
        self.assertEqual(len(re.findall(r'<span class="fill[^"]*"></span>', ladder)), 3)

    def test_unqualified_measurements_are_reference_only(self):
        for key in ("comparable", "covers_all_credits"):
            with self.subTest(flag=key):
                data = scenario()
                data["basis"] = measured([1, 2, 3])
                data["basis"][key] = False
                result = forecast.estimate(data)
                self.assertEqual(result["per_run"]["credits"], ["300", "700"])
                self.assertEqual(result["per_run"]["basis"]["kind"], "published_band")
                self.assertIn(f"basis.{key} is not confirmed as true", result["per_run"]["reference_basis"]["not_used_because"])
                self.assertEqual(result["gaps"]["task"], [])
        partial = scenario()
        partial["basis"] = {**measured([300, 400, 500]), "scope": "partial", "includes_planning": True}
        partial["planning"] = {"type": "official", "source": "x", "as_of": "2026-11-08", "frequency": "per_run", "range": [10, 20]}
        result = forecast.estimate(partial)  # The rejected basis no longer dictates the planning treatment.
        self.assertEqual(result["per_run"]["planning"]["treatment"], "separate_per_run")
        self.assertEqual(result["per_run"]["inclusive_credits"], ["310", "720"])
        no_band = scenario()
        del no_band["bands"]
        no_band["basis"] = measured([50])
        result = forecast.estimate(no_band)
        self.assertEqual(result["per_run"]["status"], "not_estimated")
        self.assertTrue(any("The supplied basis cannot drive the forecast" in gap for gap in result["gaps"]["task"]))

    def test_prepurchase_sentence_states_the_share_and_only_at_list_price(self):
        crossing = scenario()
        crossing["usage"] = {"users": 10, "runs_per_user_per_month": 4, "confirmed": True}
        result = forecast.estimate(crossing)
        self.assertEqual(result["monthly"]["first_year_credits"], ["144000", "336000"])
        self.assertEqual(result["monthly"]["cost"]["first_year_against_prepurchase_tier_1"], "crosses")
        brief = visible(forecast.render_brief(result))
        self.assertIn("48 to 112 percent of the first pre-purchase plan tier", in_file(forecast.render_brief(result)))
        self.assertIn("so around that tier on its own", in_file(forecast.render_brief(result)))
        self.assertNotIn("stays below", brief)
        heavy = scenario()
        heavy["task"]["deliverables"] = 4
        self.assertEqual(forecast.estimate(heavy)["monthly"]["cost"]["first_year_against_prepurchase_tier_1"], "crosses")
        contract = scenario()
        contract["price"] = {
            "rate": 0.009, "currency": "EUR", "source": "Synthetic", "as_of": "2026-11-08",
            "purchase_option": "Synthetic pre-purchase plan", "scope": "Copilot Credits only",
        }
        result = forecast.estimate(contract)
        self.assertEqual(result["monthly"]["cost"]["kind"], "confirmed")
        self.assertNotIn("pre-purchase plan tier", in_file(forecast.render_brief(result)))

    def test_lower_bound_and_sensitivity_follow_the_inclusive_figure(self):
        open_planning = scenario()
        open_planning["planning"] = {"type": "official", "source": "x", "as_of": "2026-11-08", "frequency": "per_run", "range": [120, None]}
        result = forecast.estimate(open_planning)
        self.assertEqual(result["per_run"]["status"], "predicted_lower_bound")
        self.assertEqual(result["per_run"]["lower_bound_reason"], "The planning allowance per run has no upper limit")
        self.assertIn("The planning allowance per run has no upper limit, so these are minimums, not ranges.", visible(forecast.render_brief(result)))
        official_open = scenario()
        official_open["basis"] = {**measured([1]), "type": "official", "range": [200, None]}
        del official_open["basis"]["samples"]
        self.assertEqual(forecast.estimate(official_open)["per_run"]["lower_bound_reason"], "The supplied per-run range has no upper limit")
        with_planning = scenario()
        with_planning["planning"] = {"type": "official", "source": "x", "as_of": "2026-11-08", "frequency": "per_run", "range": [1000, 2000]}
        result = forecast.estimate(with_planning)
        self.assertEqual(result["per_run"]["inclusive_credits"], ["1300", "2700"])
        self.assertEqual(result["per_run"]["sensitivity"]["heavier_tier"]["credits_per_run"], ["1700", None])
        self.assertTrue(any("double counting" in text for text in result["assumptions"]))
        heavy_measured = scenario()
        heavy_measured["basis"] = measured([800, 900, 950])
        result = forecast.estimate(heavy_measured)
        self.assertIsNone(result["per_run"]["sensitivity"]["heavier_tier"])  # 700+ is not heavier than 800.
        lighter_measured = scenario()
        lighter_measured["basis"] = measured([310, 420, 560])
        self.assertEqual(
            forecast.estimate(lighter_measured)["per_run"]["sensitivity"]["heavier_tier"]["basis"],
            "published band instead of your measured runs",
        )
        two_retries = scenario()
        two_retries["task"]["max_retries"] = 2
        self.assertIn("If every run uses its 2 retries", visible(forecast.render_brief(forecast.estimate(two_retries))))

    def test_missing_details_do_not_block_and_are_listed_separately(self):
        data = scenario()
        del data["task"]["model"]
        del data["task"]["max_revisions"]
        result = forecast.estimate(data)
        self.assertEqual(result["per_run"]["status"], "predicted")
        self.assertEqual(result["gaps"]["task"], [])
        self.assertIn("task.model is missing", result["gaps"]["details"])
        self.assertTrue(any("task.max_revisions not stated" in text for text in result["assumptions"]))
        self.assertFalse(any("assumes one retry" in text and "revisions" in text for text in result["assumptions"]))
        brief = visible(forecast.render_brief(result))
        self.assertNotIn("Open, blocks a figure", brief)
        self.assertIn("Missing details (do not block the figures)", brief)
        self.assertEqual(forecast._fmt("3E-7"), "0.0000003")
        self.assertEqual(forecast._fmt("8400"), "8,400")
        self.assertEqual(forecast._fmt("60.50"), "60.5")

    def test_cli_reports_rendering_failures_instead_of_tracebacks(self):
        data = scenario()
        data["usage"] = {"users": 1000000, "runs_per_user_per_month": 10**12, "confirmed": True}
        data["price"] = {"rate": 10**12, "currency": "EUR", "source": "x", "as_of": "2026-11-08", "purchase_option": "x", "scope": "x"}
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--html"], input=json.dumps(data), text=True, capture_output=True, check=False,
        )
        self.assertNotIn("Traceback", completed.stderr)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("EUR 300,000,000,000,000,000,000,000,000,000,000.00", completed.stdout)  # Rendered under full precision.

    def test_builder_no_longer_relies_on_a_price_spelling_check(self):
        self.assertNotIn(r"\$0\.01", build.FORBIDDEN)
        text = (ROOT / "shell-cowork-advisor" / "shared" / "sizing.md").read_text(encoding="utf-8")
        self.assertIn("USD 0.01 per credit", text)
        self.assertIn("Checked 8 November 2026", text)
        self.assertEqual(forecast.PUBLISHED_LIST_PRICE["edition"], forecast.PUBLISHED_BANDS["edition"])

    def test_next_actions_follow_the_state_of_the_forecast(self):
        def actions(data):
            brief = in_file(forecast.render_brief(forecast.estimate(data)))
            section = brief.split('aria-label="Next actions">')[1].split("</section>")[0]
            return re.findall(r"<li><div><strong>([^<]+)</strong>", section), section

        titles, section = actions(scenario())
        self.assertEqual(titles, [
            "Replace the list price with a confirmed Shell rate", "After approval: measure three pilot runs", "Reconcile against billing",
        ])
        self.assertEqual(section.count("Owner: not assigned"), 3)  # A calculator assigns nobody.
        self.assertIn("First step: Ask the licence owner for the contracted rate", section)  # On the page, not folded.
        blocked = scenario()
        del blocked["task"]["history"]
        self.assertEqual(actions(blocked)[0][0], "Supply the missing task inputs")
        self.assertIn("Complexity signal task.history is missing.", actions(blocked)[1])
        guessed = scenario()
        guessed["usage"]["confirmed"] = False
        del guessed["price"]
        self.assertEqual(actions(guessed)[0][:2], ["Confirm the usage volume", "Decide whether you need money"])
        no_usage = scenario()
        del no_usage["usage"]
        self.assertEqual(actions(no_usage)[0][0], "Add users and runs per month")
        stale = scenario()
        stale["bands"]["checked_on"] = "2026-06-01"
        self.assertEqual(actions(stale)[0][0], "Check the current Copilot Credits Guide")
        piloted = scenario()
        piloted["basis"] = measured([310, 420, 560])
        self.assertNotIn("After approval: measure three pilot runs", actions(piloted)[0])
        self.assertEqual(actions(piloted)[0][-1], "Reconcile against billing")

    def test_brief_needs_the_report_kit_but_the_forecast_does_not(self):
        with tempfile.TemporaryDirectory(prefix="shell-forecast-") as directory:
            script = Path(directory) / "credit_forecast.py"
            script.write_bytes(SCRIPT.read_bytes())
            plain = subprocess.run(
                [sys.executable, "-I", str(script)], input=json.dumps(scenario()), text=True, capture_output=True, check=False,
            )
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertEqual(json.loads(plain.stdout), forecast.estimate(scenario()))
            brief = subprocess.run(
                [sys.executable, "-I", str(script), "--html"], input=json.dumps(scenario()), text=True,
                capture_output=True, check=False,
            )
            self.assertEqual(brief.returncode, 2)
            self.assertEqual(brief.stdout, "")
            self.assertIn("FORECAST ERROR: the brief could not be rendered: report_kit.py must sit next to", brief.stderr)
            self.assertNotIn("Traceback", brief.stderr)

    def test_answer_shows_the_calculation_flow_in_order(self):
        def first_section(data):
            brief = visible(forecast.render_brief(forecast.estimate(data)))
            return brief.split('aria-label="In short">')[1].split("</section>")[0]

        answer = first_section(scenario())
        flow = answer.split('<ol class="flow"')[1].split("</ol>")[0]
        self.assertEqual(
            re.findall(r'<span class="label">([^<]+)</span>', flow),
            ["Task size", "Credits per run", "Runs a month", "Credits a month", "Money a month (list price)"],
        )
        self.assertEqual(
            re.findall(r"<strong>([^<]+)</strong>", flow),
            ["Medium task", "300 to 700 credits", "x 12", "3,600 to 8,400 credits", "USD 36.00 to 84.00"],
        )
        self.assertLess(answer.index('<ol class="flow"'), answer.index('class="upfront-line"'))
        self.assertNotIn("Money per month", answer)  # The flow already shows it; no repeated tile.
        self.assertIn("this forecast is made before the task runs; /cost and the bill show credits only once spent.", answer)
        # Money leads: the cards come before the chart, the chart before the calculation.
        self.assertLess(answer.index('<div class="answer">'), answer.index('<ol class="bars"'))
        self.assertLess(answer.index('<ol class="bars"'), answer.index('<ol class="flow"'))
        self.assertNotIn("only narrows", answer)
        once = scenario()
        once["planning"] = {"type": "official", "source": "x", "as_of": "2026-11-08", "frequency": "once", "count": 1, "range": [120, 260]}
        self.assertIn('<span class="label">Each following month</span>', first_section(once))

    def test_upfront_wording_follows_the_state_of_the_forecast(self):
        def answer(data):
            brief = visible(forecast.render_brief(forecast.estimate(data)))
            return brief.split('aria-label="In short">')[1].split("</section>")[0]

        blocked = scenario()
        del blocked["task"]["history"]
        text = answer(blocked)
        self.assertIn('<span class="tag blocked">Not predicted yet</span>', text)
        self.assertIn("Not predicted yet: inputs are missing, see risks and blockers. Nothing has run.", text)
        self.assertNotIn('<ol class="flow"', text)
        self.assertNotIn("estimated from the task description", text)
        self.assertIn("No forecast yet: 1 input is missing. It is listed under risks and blockers.", text)
        self.assertNotIn('<ol class="bars"', text)  # No chart without a figure.
        piloted = scenario()
        piloted["basis"] = measured([310, 420, 560])
        text = answer(piloted)
        self.assertIn('<span class="tag predicted">Predicted</span>', text)
        self.assertIn("From 3 measured pilot runs, before rollout. Not a guarantee.", text)
        self.assertIn('<span class="big">Measured</span>', text)
        self.assertNotIn("before anything runs", text)
        heavy = scenario()
        heavy["task"]["deliverables"] = 4
        self.assertIn("Minimums until a pilot bounds the task.", answer(heavy))
        self.assertIn("this forecast is made before the task runs;", answer(scenario()))

    def test_cost_range_chart_shows_what_a_month_could_reach(self):
        def bars(data):
            brief = forecast.render_brief(forecast.estimate(data))
            chart = brief.split('<ol class="bars"')[1].split("</ol>")[0]
            return re.findall(
                r'<li class="(\w+)"><span class="name">([^<]+)</span><span class="track"><span class="fill([^"]*)"></span>'
                r'</span><span class="val"><strong>([^<]+)</strong>', chart,
            )

        self.assertEqual(bars(scenario()), [
            ("expected", "Expected", " l20 w30", "USD 36.00 to 84.00"),
            ("retries", "If every run uses its retry", " l45 w55", "USD 72.00 to 168.00"),
            ("heavier", "If the task turns out heavy", " open l50 w50", "USD 84.00+"),
        ])
        unpriced = scenario()
        del unpriced["price"]
        rows = bars(unpriced)
        self.assertEqual([row[3] for row in rows], ["3,600 to 8,400 credits", "7,200 to 16,800 credits", "8,400+ credits"])
        shown = visible(forecast.render_brief(forecast.estimate(unpriced)))
        self.assertIn("No price was supplied, so there is no money figure yet.", shown)
        self.assertIn("No credit price supplied: add price.use published_list or a confirmed rate.", shown)
        self.assertEqual(forecast._cost_of(["3600", "8400"], {"rate_per_credit": "0.01"}), ["36.00", "84.00"])
        self.assertEqual(forecast._cost_of(["8400", None], {"rate_per_credit": "0.01"}), ["84.00", None])
        self.assertIsNone(forecast._cost_of(["1", "2"], None))

    def test_evidence_against_the_band_stays_on_the_page(self):
        above = scenario()
        above["basis"] = measured([900, 1000, 1200])
        shown = visible(forecast.render_brief(forecast.estimate(above)))
        self.assertIn("Your measured runs sit <strong>above the published band</strong> for a medium task", shown)
        single = scenario()
        single["basis"] = measured([900])
        shown = visible(forecast.render_brief(forecast.estimate(single)))
        self.assertIn("are shown for reference only and do not drive this forecast", shown)
        self.assertIn("They sit <strong>above the published band</strong>.", shown)

    def test_counts_read_as_plain_english(self):
        single = scenario()
        single["usage"] = {"users": 1, "runs_per_user_per_month": 1, "confirmed": False}
        brief = visible(forecast.render_brief(forecast.estimate(single)))
        self.assertIn("1 user x 1 run each = 1 run per month", brief)
        self.assertIn("That is 1 run a month at", brief)
        self.assertIn("Usage of 1 user x 1 run per month", in_file(forecast.render_brief(forecast.estimate(single))))
        self.assertNotRegex(brief, r"\b1 (runs|users|inputs)\b|input\(s\)")

    def test_validation_heading_appears_only_with_observed_runs(self):
        self.assertNotIn("Forecast against observed runs", visible(forecast.render_brief(forecast.estimate(scenario()))))
        data = scenario()
        data["calibration"] = {
            "forecast_issued_on": "2026-11-01", "observed_as_of": "2026-11-08", "forecast": [300, 700],
            "observed": [350, 500, 650], "source": "Synthetic independent /cost totals", "independent": True, "comparable": True,
        }
        self.assertIn("Forecast against observed runs", visible(forecast.render_brief(forecast.estimate(data))))

    def test_plugin_version_in_the_brief_matches_the_manifest(self):
        manifest, _, _ = build.collect()
        self.assertEqual(report_kit().PLUGIN_VERSION, manifest["version"])
        brief = forecast.render_brief(forecast.estimate(scenario()))
        self.assertIn(f"Cost forecast before deployment | version {manifest['version']}", brief)
        self.assertIn(f"Shell Impact MatchMaker {manifest['version']}", brief)
        self.assertIn(f"credit forecast calculator {forecast.CALCULATOR_VERSION}", brief)

    def test_cli_html_flag_renders_the_brief_and_rejects_unknown_flags(self):
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--html"],
            input=json.dumps(scenario()), text=True, capture_output=True, check=True,
        )
        self.assertEqual(completed.stdout, forecast.render_brief(forecast.estimate(scenario())))
        self.assertEqual(completed.stderr, "")
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "--pdf"],
            input=json.dumps(scenario()), text=True, capture_output=True, check=False,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage", completed.stderr)

    def test_documented_synthetic_input_matches_the_calculator_and_the_guide(self):
        text = (ROOT / "shell-cowork-advisor" / "shared" / "sizing.md").read_text(encoding="utf-8")
        data = json.loads(re.search(r"```json\n(.*?)\n```", text, re.DOTALL)[1])
        result = forecast.estimate(data)
        self.assertEqual(result["task"]["tier"], "medium")
        self.assertEqual(result["monthly"]["first_month_credits"], ["3600", "8400"])
        self.assertEqual(result["monthly"]["cost"]["first_month"], ["36", "84"])
        # The reference documents the same bands and edition the calculator carries.
        self.assertIn("100 to 300 credits", text)
        self.assertIn("300 to 700 credits", text)
        self.assertIn("more than 700 credits", text)
        self.assertIn(forecast.PUBLISHED_BANDS["edition"], text)
        self.assertIn(forecast.PUBLISHED_BANDS["disclaimer"], " ".join(text.split()))

    def test_cli_rejects_malformed_input_with_nonzero_exit(self):
        for invalid in (
            "{invalid", '{"version":"2","version":"1"}', '{"x":NaN}', "[" * 100000,
        ):
            with self.subTest(invalid=invalid):
                completed = subprocess.run(
                    [sys.executable, str(SCRIPT)], input=invalid, text=True, capture_output=True,
                    check=False,
                )
                self.assertNotEqual(completed.returncode, 0)
                self.assertEqual(completed.stdout, "")
                self.assertIn("FORECAST ERROR", completed.stderr)


if __name__ == "__main__":
    unittest.main()
