"""Offline tests for malformed absolute-form request targets in search_silo.log_analysis."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import unittest

from search_silo import log_analysis as la

GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def _combined(target: str, ua: str = GOOGLEBOT_UA, status: int = 200, size: int = 12) -> str:
    return f'1.2.3.4 - - [30/Dec/2026:02:00:00 +0000] "GET {target} HTTP/1.1" {status} {size} "-" "{ua}"'


class MalformedRequestTargetTests(unittest.TestCase):
    def test_json_malformed_ipv6_target_returns_none(self):
        line = '{"path":"http://[::1","status":200,"ua":"GPTBot/1.0"}'
        self.assertIsNone(la.parse_line(line))

    def test_combined_malformed_ipv6_target_returns_none(self):
        self.assertIsNone(la.parse_line(_combined("http://[::1")))

    def test_valid_absolute_target_still_reduces_to_path_and_query(self):
        rec = la.parse_line(_combined("http://example.com/a?b=1"))
        self.assertIsNotNone(rec)
        self.assertEqual(rec["path"], "/a?b=1")

    def test_uppercase_https_absolute_target_is_normalised(self):
        rec = la.parse_line(_combined("HTTPS://Example.com/path?q=2"))
        self.assertIsNotNone(rec)
        self.assertEqual(rec["path"], "/path?q=2")

    def test_analyse_skips_malformed_targets_as_unparsed(self):
        lines = [
            '{"path":"http://[::1","status":200,"ua":"GPTBot/1.0"}',
            _combined("http://[::1"),
            _combined("https://example.com/ok?x=1"),
        ]
        out = la.analyse(lines)
        self.assertEqual((out["lines"], out["parsed"], out["unparsed"]), (3, 1, 2))
        self.assertEqual(out["bots"]["Googlebot"]["hits"], 1)
        self.assertEqual(out["bots"]["Googlebot"]["top_paths"], [{"path": "/ok", "hits": 1}])


if __name__ == "__main__":
    unittest.main()
