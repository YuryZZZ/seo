"""Offline regression tests for TASK-139: numeric overflow and non-finite JSON
hardening in search_silo.log_analysis."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import json
import unittest
from datetime import datetime, timedelta, timezone

from search_silo import log_analysis as la

GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
COMBINED_VALID = (
    '66.249.66.1 - - [10/Oct/2026:13:55:36 +0000] "GET /docs/guide HTTP/1.1" 200 2048 '
    '"-" "' + GOOGLEBOT_UA + '"'
)


class ToIntHardeningTests(unittest.TestCase):
    def test_non_finite_floats_return_default(self) -> None:
        for val in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(val=val):
                self.assertIsNone(la._to_int(val, None))
                self.assertEqual(la._to_int(val, 0), 0)

    def test_overflow_integers_and_strings_return_default(self) -> None:
        for val in (10**400, -(10**400), "9" * 400, "-" + "9" * 400, "9" * 5000):
            with self.subTest(val=repr(val)[:32]):
                self.assertIsNone(la._to_int(val, None))
                self.assertEqual(la._to_int(val, 0), 0)

    def test_booleans_and_non_numeric_values_return_default(self) -> None:
        for val in (True, False, None, "", "-", "inf", "-inf", "nan", "abc"):
            with self.subTest(val=val):
                self.assertIsNone(la._to_int(val, None))
                self.assertEqual(la._to_int(val, 0), 0)

    def test_valid_numeric_happy_paths(self) -> None:
        self.assertEqual(la._to_int(200, None), 200)
        self.assertEqual(la._to_int("200", None), 200)
        self.assertEqual(la._to_int(200.0, None), 200)
        self.assertEqual(la._to_int(0, None), 0)
        self.assertEqual(la._to_int("5120", 0), 5120)
        self.assertEqual(la._to_int(10**18, 0), 10**18)


class ParseTimeHardeningTests(unittest.TestCase):
    def test_overflow_non_finite_and_bool_return_none(self) -> None:
        for val in (
            10**400,
            -(10**400),
            "9" * 400,
            float("inf"),
            float("-inf"),
            float("nan"),
            1e308,
            -1e308,
            True,
            False,
            None,
            "",
            "inf",
            "NaN",
        ):
            with self.subTest(val=repr(val)[:32]):
                self.assertIsNone(la._parse_time(val))

    def test_valid_epoch_iso_and_clf_happy_paths(self) -> None:
        expected_epoch = datetime.fromtimestamp(1786370136, tz=timezone.utc)
        self.assertEqual(la._parse_time(1786370136), expected_epoch)
        self.assertEqual(la._parse_time("1786370136"), expected_epoch)
        self.assertEqual(la._parse_time(1786370136000), expected_epoch)
        self.assertEqual(la._parse_time("1786370136000"), expected_epoch)

        expected_iso = datetime(2026, 10, 10, 13, 55, 36, tzinfo=timezone.utc)
        self.assertEqual(la._parse_time("2026-10-10T13:55:36Z"), expected_iso)
        self.assertEqual(la._parse_time("2026-10-10T13:55:36"), expected_iso)

        clf = la._parse_time("10/Oct/2026:13:55:36 -0700")
        self.assertIsNotNone(clf)
        assert clf is not None
        self.assertEqual(clf.utcoffset(), timedelta(hours=-7))
        self.assertEqual(clf.astimezone(timezone.utc).hour, 20)


class ParseLineAndAnalyseHardeningTests(unittest.TestCase):
    def test_parse_line_rejects_non_finite_bool_and_overflow_status(self) -> None:
        bad_lines = [
            '{"path":"/","status":Infinity}',
            '{"path":"/","status":-Infinity}',
            '{"path":"/","status":NaN}',
            '{"path":"/","status":true}',
            '{"path":"/","status":false}',
            '{"path":"/","status":' + "9" * 400 + "}",
            json.dumps({"path": "/", "status": float("inf")}),
            json.dumps({"path": "/", "status": float("nan")}),
        ]
        for line in bad_lines:
            with self.subTest(line=line[:60]):
                self.assertIsNone(la.parse_line(line))

    def test_parse_line_clamps_invalid_bytes_and_invalid_time_safely(self) -> None:
        rec_inf_bytes = la.parse_line('{"path":"/a","status":200,"bytes":Infinity,"ua":"GPTBot/1.0"}')
        self.assertIsNotNone(rec_inf_bytes)
        assert rec_inf_bytes is not None
        self.assertEqual(rec_inf_bytes["status"], 200)
        self.assertEqual(rec_inf_bytes["bytes"], 0)

        rec_nan_bytes = la.parse_line('{"path":"/b","status":200,"bytes":NaN,"time":NaN}')
        self.assertIsNotNone(rec_nan_bytes)
        assert rec_nan_bytes is not None
        self.assertEqual(rec_nan_bytes["bytes"], 0)
        self.assertIsNone(rec_nan_bytes["time"])

        rec_huge_bytes = la.parse_line('{"path":"/c","status":200,"bytes":' + "9" * 400 + "}")
        self.assertIsNotNone(rec_huge_bytes)
        assert rec_huge_bytes is not None
        self.assertEqual(rec_huge_bytes["bytes"], 0)

        rec_huge_time = la.parse_line('{"path":"/d","status":200,"time":' + "9" * 400 + "}")
        self.assertIsNotNone(rec_huge_time)
        assert rec_huge_time is not None
        self.assertEqual(rec_huge_time["status"], 200)
        self.assertIsNone(rec_huge_time["time"])

        rec_inf_time = la.parse_line('{"path":"/e","status":200,"time":Infinity}')
        self.assertIsNotNone(rec_inf_time)
        assert rec_inf_time is not None
        self.assertIsNone(rec_inf_time["time"])

    def test_analyse_handles_mixed_non_finite_overflow_and_valid_lines(self) -> None:
        valid_json = json.dumps({
            "timestamp": 1786370136,
            "path": "/pricing",
            "status": 200,
            "bytes": 1024,
            "ua": "ClaudeBot/1.0",
        })
        lines = [
            '{"path":"/","status":Infinity,"ua":"GPTBot/1.0"}',
            '{"path":"/","status":-Infinity,"ua":"GPTBot/1.0"}',
            '{"path":"/","status":NaN,"ua":"GPTBot/1.0"}',
            '{"path":"/","status":true,"ua":"GPTBot/1.0"}',
            '{"path":"/","status":' + "9" * 400 + ',"ua":"GPTBot/1.0"}',
            '{"path":"/safe","status":200,"bytes":Infinity,"time":' + "9" * 400 + ',"ua":"GPTBot/1.0"}',
            valid_json,
            COMBINED_VALID,
        ]
        summary = la.analyse(lines)
        self.assertEqual(summary["lines"], 8)
        self.assertEqual(summary["parsed"], 3)
        self.assertEqual(summary["unparsed"], 5)
        self.assertEqual(summary["bots"]["GPTBot"]["hits"], 1)
        self.assertEqual(summary["bots"]["GPTBot"]["bytes"], 0)
        self.assertEqual(summary["bots"]["ClaudeBot"]["hits"], 1)
        self.assertEqual(summary["bots"]["ClaudeBot"]["bytes"], 1024)
        self.assertEqual(summary["bots"]["Googlebot"]["hits"], 1)
        self.assertEqual(summary["bots"]["Googlebot"]["bytes"], 2048)
        self.assertIsNotNone(summary["period"]["first"])
        self.assertIsNotNone(summary["period"]["last"])


if __name__ == "__main__":
    unittest.main()
