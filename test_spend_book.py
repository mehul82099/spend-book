"""Tests for spend_book. Run: python -m unittest -v

All dates and months are explicit; nothing here reads the local clock or
timezone.
"""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import spend_book

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "spend_book.py")

ROWS = [
    ("2026-11-01", "UPI-SWIGGY-ORDER-8821", "499.00"),
    ("2026-11-02", "UBER RIDES TRIP", "232.50"),
    ("2026-11-03", "SWIGGY INSTAMART", "611.00"),
    ("2026-11-05", "AMAZON PAY PURCHASE", "1,299.00"),
    ("2026-11-06", "UBER RIDES TRIP", "248.00"),
    ("2026-11-08", "LOCAL KIRANA STORE", "850.00"),
    ("2026-11-12", "NETFLIX SUBSCRIPTION", "649.00"),
    ("2026-12-01", "SWIGGY INSTAMART", "455.00"),
]


class SpendBookTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="spend-book-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.store = os.path.join(self.dir, "book.json")
        self.csv_path = os.path.join(self.dir, "statement.csv")
        with open(self.csv_path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["date", "description", "amount"])
            writer.writerows(ROWS)

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, CLI, "--store", self.store] + list(argv),
            capture_output=True, text=True)

    def init_and_import(self):
        result = self.run_cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli("import", self.csv_path)
        self.assertEqual(result.returncode, 0, result.stderr)


class TestAmountParsing(unittest.TestCase):
    def test_plain_rupees(self):
        self.assertEqual(spend_book.parse_amount_paise("499"), 49900)

    def test_with_paise(self):
        self.assertEqual(spend_book.parse_amount_paise("232.50"), 23250)

    def test_thousands_separator(self):
        self.assertEqual(spend_book.parse_amount_paise("1,299.00"), 129900)

    def test_single_decimal_digit(self):
        self.assertEqual(spend_book.parse_amount_paise("10.5"), 1050)

    def test_rejects_bad_amounts(self):
        for bad in ("", "abc", "12.345", "-5", "Rs 100"):
            with self.assertRaises(ValueError, msg=bad):
                spend_book.parse_amount_paise(bad)

    def test_format_round_trip(self):
        self.assertEqual(spend_book.fmt_paise(23250), "232.50")
        self.assertEqual(spend_book.fmt_paise(0), "0.00")


class TestRules(unittest.TestCase):
    def test_longest_keyword_wins(self):
        rules = {"Food": ["swiggy"], "Groceries": ["swiggy instamart"]}
        self.assertEqual(
            spend_book.apply_rules("SWIGGY INSTAMART", rules), "Groceries")
        self.assertEqual(
            spend_book.apply_rules("upi-swiggy-order", rules), "Food")

    def test_no_match_returns_none(self):
        self.assertIsNone(spend_book.apply_rules("salary credit",
                                                 {"Food": ["swiggy"]}))


class TestCliFlow(SpendBookTestBase):
    def test_import_dedupes(self):
        self.init_and_import()
        result = self.run_cli("import", self.csv_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("imported 0 transaction(s), skipped 8", result.stdout)
        data = spend_book.load_store(self.store)
        self.assertEqual(len(data["transactions"]), 8)

    def test_rules_apply_on_import(self):
        self.run_cli("init")
        self.run_cli("rule", "add", "Food", "swiggy")
        self.run_cli("rule", "add", "Groceries", "swiggy instamart")
        self.run_cli("rule", "add", "Travel", "uber")
        self.run_cli("import", self.csv_path)
        data = spend_book.load_store(self.store)
        cats = {t["description"]: t["category"] for t in data["transactions"]}
        self.assertEqual(cats["UPI-SWIGGY-ORDER-8821"], "Food")
        self.assertEqual(cats["SWIGGY INSTAMART"], "Groceries")
        self.assertEqual(cats["UBER RIDES TRIP"], "Travel")
        self.assertIsNone(cats["LOCAL KIRANA STORE"])

    def test_categorize_after_new_rule(self):
        self.init_and_import()
        result = self.run_cli("rule", "add", "Shopping", "amazon")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli("categorize")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("categorized 1 transaction(s)", result.stdout)

    def test_month_summary_totals(self):
        self.init_and_import()
        self.run_cli("label", "6", "Groceries")
        result = self.run_cli("month", "2026-11")
        self.assertEqual(result.returncode, 0, result.stderr)
        # 499.00+232.50+611.00+1299.00+248.00+850.00+649.00 = 4388.50
        self.assertIn("total out: Rs 4388.50 across 7 transaction(s)",
                      result.stdout)
        # the December row must not leak into the November summary
        self.assertNotIn("455.00", result.stdout.split("total out")[0])

    def test_month_shares_add_up(self):
        self.init_and_import()
        result = self.run_cli("month", "2026-12")
        self.assertIn("total out: Rs 455.00 across 1 transaction(s)",
                      result.stdout)
        self.assertIn("100.0%", result.stdout)

    def test_top_payees(self):
        self.init_and_import()
        result = self.run_cli("top", "2026-11", "--n", "8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("uber rides", result.stdout)
        self.assertIn("480.50", result.stdout)

    def test_uncategorized_listing_and_label(self):
        self.init_and_import()
        result = self.run_cli("uncategorized", "--month", "2026-11")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("7 transaction(s) need a label", result.stdout)
        self.run_cli("label", "1", "Food")
        result = self.run_cli("uncategorized", "--month", "2026-11")
        self.assertIn("6 transaction(s) need a label", result.stdout)

    def test_months_listing(self):
        self.init_and_import()
        result = self.run_cli("months")
        self.assertIn("2026-11 (7 transaction(s))", result.stdout)
        self.assertIn("2026-12 (1 transaction(s))", result.stdout)

    def test_label_unknown_id_exits_2(self):
        self.init_and_import()
        result = self.run_cli("label", "999", "Food")
        self.assertEqual(result.returncode, 2)

    def test_bad_month_format_exits_2(self):
        self.init_and_import()
        result = self.run_cli("month", "Nov-2026")
        self.assertEqual(result.returncode, 2)

    def test_missing_month_arg_exits_2(self):
        result = self.run_cli("month")
        self.assertEqual(result.returncode, 2)

    def test_missing_store_exits_2(self):
        result = self.run_cli("months")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no spend-book store", result.stderr)

    def test_bad_csv_columns_exit_2(self):
        self.run_cli("init")
        bad = os.path.join(self.dir, "bad.csv")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("when,what,howmuch\n2026-11-01,x,10\n")
        result = self.run_cli("import", bad)
        self.assertEqual(result.returncode, 2)
        self.assertIn("date, description, amount", result.stderr)


class TestStoreDurability(SpendBookTestBase):
    def test_store_written_atomically(self):
        self.init_and_import()
        leftovers = [f for f in os.listdir(self.dir)
                     if f.startswith(".spend-book-")]
        self.assertEqual(leftovers, [])
        with open(self.store, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["version"], spend_book.STORE_VERSION)

    def test_init_refuses_overwrite(self):
        self.run_cli("init")
        result = self.run_cli("init")
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
