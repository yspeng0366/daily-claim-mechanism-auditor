import datetime
import math
import sys
import os
import unittest

# Ensure src is importable when running `python -m unittest discover -s tests`
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(BASE_DIR)

from src.auditor import audit_obligation, audit_obligations, summarize

# Helper to build a minimal item dict
def make_item(
    name="test",
    assigned_date=datetime.date(2023, 1, 1),
    mechanism_type="cron",
    last_success_date=None,
    last_attempt_date=None,
    daily_value=1.0,
    expiry=None,
):
    return {
        "name": name,
        "assigned_date": assigned_date,
        "mechanism_type": mechanism_type,
        "last_success_date": last_success_date,
        "last_attempt_date": last_attempt_date,
        "daily_value": daily_value,
        "expiry": expiry,
    }


class TestAuditObligation(unittest.TestCase):
    def setUp(self):
        self.today = datetime.date(2023, 1, 10)

    def test_covered(self):
        item = make_item(
            last_success_date=self.today - datetime.timedelta(days=1)
        )
        res = audit_obligation(item, self.today)
        self.assertEqual(res["verdict"], "covered")
        self.assertEqual(res["missed_days"], 0)

    def test_missed_yesterday_gap2(self):
        item = make_item(
            last_success_date=self.today - datetime.timedelta(days=2)
        )
        res = audit_obligation(item, self.today)
        self.assertEqual(res["verdict"], "missed_yesterday")
        self.assertEqual(res["missed_days"], 1)

    def test_missed_yesterday_gap3_custom_stale(self):
        # gap = 3, stale_after_days = 5 -> still missed_yesterday
        item = make_item(
            last_success_date=self.today - datetime.timedelta(days=3)
        )
        res = audit_obligation(item, self.today, stale_after_days=5)
        self.assertEqual(res["verdict"], "missed_yesterday")
        self.assertEqual(res["missed_days"], 2)

    def test_stale_success(self):
        item = make_item(
            last_success_date=self.today - datetime.timedelta(days=5)
        )
        res = audit_obligation(item, self.today)  # default stale_after_days=3
        self.assertEqual(res["verdict"], "stale_success")
        self.assertEqual(res["missed_days"], 4)

    def test_assigned_no_mechanism(self):
        item = make_item(mechanism_type="none")
        res = audit_obligation(item, self.today)
        self.assertEqual(res["verdict"], "assigned_no_mechanism")
        self.assertEqual(res["severity"], "critical")

    def test_mechanism_never_ran(self):
        item = make_item(last_success_date=None, last_attempt_date=self.today - datetime.timedelta(days=3))
        res = audit_obligation(item, self.today)
        self.assertEqual(res["verdict"], "mechanism_never_ran")
        self.assertEqual(res["severity"], "high")

    def test_expired(self):
        expiry = self.today - datetime.timedelta(days=1)
        item = make_item(
            assigned_date=self.today - datetime.timedelta(days=10),
            expiry=expiry,
            last_success_date=self.today - datetime.timedelta(days=8),
        )
        res = audit_obligation(item, self.today)
        self.assertEqual(res["verdict"], "expired")
        self.assertEqual(res["severity"], "low")
        # missed days run from the day after last success up to expiry
        expected_missed = (expiry - item["last_success_date"]).days
        self.assertEqual(res["missed_days"], expected_missed)

    def test_future_assigned_date_error(self):
        future = self.today + datetime.timedelta(days=1)
        item = make_item(assigned_date=future)
        with self.assertRaises(ValueError):
            audit_obligation(item, self.today)

    def test_invalid_daily_value_bool(self):
        item = make_item(daily_value=True)
        with self.assertRaises(TypeError):
            audit_obligation(item, self.today)

    def test_invalid_daily_value_nan(self):
        item = make_item(daily_value=math.nan)
        with self.assertRaises(ValueError):
            audit_obligation(item, self.today)


class TestAuditObligations(unittest.TestCase):
    def setUp(self):
        self.today = datetime.date(2023, 1, 15)

    def test_duplicate_name_error(self):
        items = [
            make_item(name="dup"),
            make_item(name="dup"),
        ]
        with self.assertRaises(ValueError):
            audit_obligations(items, self.today)

    def test_sorting_by_severity_and_value(self):
        items = [
            make_item(
                name="low",
                mechanism_type="cron",
                last_success_date=self.today - datetime.timedelta(days=1),
                daily_value=1,
            ),  # covered (ok)
            make_item(
                name="high",
                mechanism_type="none",
                assigned_date=self.today - datetime.timedelta(days=5),
                daily_value=10,
            ),  # critical
            make_item(
                name="medium",
                mechanism_type="cron",
                last_success_date=self.today - datetime.timedelta(days=3),
                daily_value=5,
            ),  # stale_success (high)
        ]
        results = audit_obligations(items, self.today)
        self.assertEqual([r["name"] for r in results], ["high", "medium", "low"])

    def test_invalid_items_type(self):
        with self.assertRaises(TypeError):
            audit_obligations("not a list", self.today)


class TestSummarize(unittest.TestCase):
    def setUp(self):
        self.today = datetime.date(2023, 2, 1)

    def test_basic_summary(self):
        items = [
            make_item(name="a", last_success_date=self.today - datetime.timedelta(days=1)),
            make_item(name="b", mechanism_type="none", assigned_date=self.today - datetime.timedelta(days=3)),
        ]
        results = audit_obligations(items, self.today)
        summary = summarize(results)
        self.assertEqual(summary["counts"]["covered"], 1)
        self.assertEqual(summary["counts"]["assigned_no_mechanism"], 1)
        self.assertFalse(summary["all_covered"])
        self.assertIn("b", summary["worst"])

    def test_all_covered(self):
        items = [
            make_item(name="c", last_success_date=self.today - datetime.timedelta(days=1)),
            make_item(name="d", last_success_date=self.today),
        ]
        results = audit_obligations(items, self.today)
        summary = summarize(results)
        self.assertTrue(summary["all_covered"])
        self.assertEqual(summary["worst"], [])

    def test_empty_results(self):
        summary = summarize([])
        self.assertFalse(summary["all_covered"])
        self.assertIn("note", summary)

    def test_invalid_result_structure(self):
        bad = [{"name": "x"}]  # missing many keys
        with self.assertRaises(ValueError):
            summarize(bad)


if __name__ == "__main__":
    unittest.main()


class TestSelfCheckRegressions(unittest.TestCase):
    TODAY = datetime.date(2024, 1, 10)

    def test_future_expiry_is_valid_and_covered(self):
        r = audit_obligation(make_item(last_success_date=self.TODAY,
                                       expiry=datetime.date(2025, 1, 1)), self.TODAY)
        self.assertEqual(r["verdict"], "covered")

    def test_expired_missed_days_capped_at_expiry(self):
        r = audit_obligation(make_item(assigned_date=datetime.date(2024, 1, 1),
                                       last_success_date=datetime.date(2024, 1, 2),
                                       expiry=datetime.date(2024, 1, 4)), self.TODAY)
        self.assertEqual(r["verdict"], "expired")
        self.assertEqual(r["missed_days"], 2)  # Jan 3 and Jan 4 only

    def test_datetime_rejected_as_date(self):
        with self.assertRaises(TypeError):
            audit_obligation(make_item(assigned_date=datetime.datetime(2024, 1, 1)), self.TODAY)

    def test_whitespace_name_rejected(self):
        with self.assertRaises(ValueError):
            audit_obligation(make_item(name="   "), self.TODAY)

    def test_huge_daily_value_rejected_not_overflow(self):
        with self.assertRaises((ValueError, TypeError)):
            audit_obligation(make_item(daily_value=10**400), self.TODAY)

    def test_summarize_unknown_verdict_rejected(self):
        bad = [{"name": "x", "verdict": "bogus", "severity": "ok", "missed_days": 0,
                "estimated_missed_value": 0.0, "mechanism_type": "cron",
                "manual_coverage": False, "reason": "x"}]
        with self.assertRaises(ValueError):
            summarize(bad)

    def test_non_dict_item_rejected_cleanly(self):
        with self.assertRaises(TypeError):
            audit_obligations(["nope"], self.TODAY)

    def test_attempted_but_never_succeeded_reason(self):
        r = audit_obligation(make_item(last_attempt_date=datetime.date(2024, 1, 9)), self.TODAY)
        self.assertEqual(r["verdict"], "mechanism_never_ran")
        self.assertIn("attempted", r["reason"])

    def test_estimated_value_overflow_rejected(self):
        with self.assertRaises(ValueError):
            audit_obligation(make_item(assigned_date=datetime.date(2024, 1, 1),
                                       daily_value=1e308), self.TODAY)
