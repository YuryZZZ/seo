"""Offline tests for search_silo.log_analysis. No network."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import gzip
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from search_silo import log_analysis as la
from search_silo.ai_visibility import AI_BOTS

GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
CHROME_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
COMBINED = ('66.249.66.1 - - [10/Oct/2026:13:55:36 +0000] "GET /loft/cost?utm=x HTTP/1.1" 200 5120 '
            '"-" "' + GOOGLEBOT_UA + '"')


def _combined(ts: str, path: str, status: int, size: int, ua: str) -> str:
    return f'1.2.3.4 - - [{ts}] "GET {path} HTTP/1.1" {status} {size} "-" "{ua}"'


class ParseLineTests(unittest.TestCase):
    def test_combined_format_with_timestamp_and_quoted_user_agent(self):
        rec = la.parse_line(COMBINED)
        self.assertEqual(rec["ip"], "66.249.66.1")
        self.assertEqual(rec["time"], datetime(2026, 10, 10, 13, 55, 36, tzinfo=timezone.utc))
        self.assertIsNotNone(rec["time"].tzinfo)
        self.assertEqual(rec["method"], "GET")
        self.assertEqual(rec["path"], "/loft/cost?utm=x")
        self.assertEqual(rec["status"], 200)
        self.assertEqual(rec["bytes"], 5120)
        self.assertEqual(rec["user_agent"], GOOGLEBOT_UA)

    def test_combined_timezone_offset_is_kept(self):
        rec = la.parse_line('1.2.3.4 - - [10/Oct/2026:13:55:36 -0700] "GET / HTTP/1.1" 200 1 "-" "x"')
        self.assertEqual(rec["time"].utcoffset(), timedelta(hours=-7))
        self.assertEqual(rec["time"].astimezone(timezone.utc).hour, 20)

    def test_combined_dash_bytes_and_escaped_quote_in_agent(self):
        rec = la.parse_line('1.2.3.4 - - [10/Oct/2026:13:55:36 +0000] "GET /x HTTP/1.1" 304 - "-" "a \\"quoted\\" agent"')
        self.assertEqual(rec["bytes"], 0)
        self.assertEqual(rec["user_agent"], 'a \\"quoted\\" agent')

    def test_common_format_has_empty_user_agent(self):
        rec = la.parse_line('203.0.113.5 - - [10/Oct/2026:13:55:36 +0000] "GET /a HTTP/1.1" 404 123')
        self.assertEqual(rec["ip"], "203.0.113.5")
        self.assertEqual(rec["path"], "/a")
        self.assertEqual(rec["status"], 404)
        self.assertEqual(rec["bytes"], 123)
        self.assertEqual(rec["user_agent"], "")
        self.assertEqual(rec["time"].year, 2026)

    def test_json_lines_with_alternate_key_names(self):
        rec = la.parse_line('{"@timestamp":"2026-10-10T13:55:36Z","request_uri":"/x?q=1","status_code":"301",'
                            '"body_bytes_sent":10,"http_user_agent":"ClaudeBot/1.0","client_ip":"1.2.3.4","method":"get"}')
        self.assertEqual(rec["time"], datetime(2026, 10, 10, 13, 55, 36, tzinfo=timezone.utc))
        self.assertEqual(rec["path"], "/x?q=1")
        self.assertEqual(rec["status"], 301)
        self.assertEqual(rec["bytes"], 10)
        self.assertEqual(rec["user_agent"], "ClaudeBot/1.0")
        self.assertEqual(rec["ip"], "1.2.3.4")
        self.assertEqual(rec["method"], "GET")

    def test_json_lines_epoch_time_and_short_keys(self):
        rec = la.parse_line('{"timestamp": 1786370136, "url": "/y", "status": 200, "size": 7, "ua": "GPTBot/1.1", "ip": "9.9.9.9"}')
        self.assertIsNotNone(rec["time"].tzinfo)
        self.assertEqual(rec["time"], datetime.fromtimestamp(1786370136, tz=timezone.utc))
        self.assertEqual((rec["path"], rec["status"], rec["bytes"]), ("/y", 200, 7))
        self.assertEqual(rec["user_agent"], "GPTBot/1.1")
        self.assertEqual(rec["ip"], "9.9.9.9")

    def test_garbage_lines_return_none(self):
        for line in ["not a log line at all", "", "   ", '{"broken": ', '{"path":"/x"}',
                     '[1,2,3]', '1.2.3.4 - - [10/Oct/2026:13:55:36 +0000] "-" 400 0 "-" "x"']:
            self.assertIsNone(la.parse_line(line), line)

    def test_analyse_counts_garbage_as_unparsed(self):
        out = la.analyse(["garbage line", COMBINED])
        self.assertEqual(out["lines"], 2)
        self.assertEqual(out["parsed"], 1)
        self.assertEqual(out["unparsed"], 1)


class ClassifyTests(unittest.TestCase):
    def test_claude_searchbot_is_not_claudebot(self):
        hit = la.classify("Mozilla/5.0 AppleWebKit/537.36 (compatible; Claude-SearchBot/1.0; +https://www.anthropic.com)")
        self.assertEqual(hit, {"bot": "Claude-SearchBot", "operator": "Anthropic (Claude search)", "role": "search"})
        training = la.classify("Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)")
        self.assertEqual(training["bot"], "ClaudeBot")
        self.assertEqual(training["role"], "training")
        self.assertEqual(la.classify("Claude-User/1.0")["bot"], "Claude-User")

    def test_oai_searchbot_gptbot_and_chatgpt_user_are_distinct(self):
        self.assertEqual(la.classify("Mozilla/5.0; OAI-SearchBot/1.0")["role"], "search")
        self.assertEqual(la.classify("Mozilla/5.0; GPTBot/1.1")["bot"], "GPTBot")
        self.assertEqual(la.classify("Mozilla/5.0; GPTBot/1.1")["role"], "training")
        user = la.classify("Mozilla/5.0; compatible; ChatGPT-User/1.0")
        self.assertEqual(user["bot"], "ChatGPT-User")
        self.assertEqual(user["role"], "user")

    def test_applebot_extended_is_not_plain_applebot(self):
        self.assertEqual(la.classify("Mozilla/5.0 (Applebot-Extended/0.1)")["bot"], "Applebot-Extended")
        self.assertIsNone(la.classify("Mozilla/5.0 (Applebot/0.1; +http://www.apple.com/go/applebot)"))

    def test_longer_token_wins_for_every_token(self):
        for token, _, _ in AI_BOTS:
            self.assertEqual(la.classify(f"Mozilla/5.0 compatible; {token}/1.0")["bot"], token)

    def test_match_is_case_insensitive(self):
        self.assertEqual(la.classify("mozilla; CLAUDE-SEARCHBOT/1.0")["bot"], "Claude-SearchBot")
        self.assertEqual(la.classify("gptbot/1.1")["bot"], "GPTBot")

    def test_ordinary_browser_and_empty_agent_return_none(self):
        self.assertIsNone(la.classify(CHROME_UA))
        self.assertIsNone(la.classify(""))


class AnalyseTests(unittest.TestCase):
    def setUp(self):
        self.lines = [
            _combined("10/Oct/2026:10:00:00 +0000", "/a?x=1", 200, 100, GOOGLEBOT_UA),
            _combined("10/Oct/2026:10:05:00 +0000", "/a?x=2", 200, 100, GOOGLEBOT_UA),
            _combined("10/Oct/2026:10:10:00 +0000", "/missing", 404, 0, GOOGLEBOT_UA),
            _combined("10/Oct/2026:10:20:00 +0000", "/boom", 500, 0, GOOGLEBOT_UA),
            _combined("10/Oct/2026:09:00:00 +0000", "/a", 200, 50, "Mozilla/5.0; OAI-SearchBot/1.0"),
            _combined("10/Oct/2026:10:15:00 +0000", "/b", 301, 0, "Mozilla/5.0; ChatGPT-User/1.0"),
            _combined("10/Oct/2026:10:16:00 +0000", "/private", 403, 0, "Mozilla/5.0; GPTBot/1.1"),
            _combined("10/Oct/2026:10:17:00 +0000", "/missing", 404, 0, "Mozilla/5.0; GPTBot/1.1"),
            _combined("10/Oct/2026:10:18:00 +0000", "/a", 200, 999, CHROME_UA),
            "garbage line",
        ]

    def test_aggregates_hits_status_paths_and_period(self):
        out = la.analyse(iter(self.lines))  # generator input is streamed
        self.assertEqual((out["lines"], out["parsed"], out["unparsed"]), (10, 9, 1))
        self.assertEqual(out["period"], {"first": "2026-10-10T09:00:00+00:00", "last": "2026-10-10T10:20:00+00:00"})
        self.assertEqual(out["note"], la.NOTE)

        g = out["bots"]["Googlebot"]
        self.assertEqual(g["operator"], "Google (Search, AI Overviews, AI Mode)")
        self.assertEqual(g["role"], "search")
        self.assertEqual(g["hits"], 4)
        self.assertEqual(g["status"], {"2xx": 2, "3xx": 0, "4xx": 1, "5xx": 1})
        self.assertEqual(g["unique_paths"], 3)
        self.assertEqual(g["top_paths"][0], {"path": "/a", "hits": 2})
        self.assertEqual(g["bytes"], 200)
        self.assertEqual(g["last_seen"], "2026-10-10T10:20:00+00:00")

        self.assertNotIn("Chrome", out["bots"])
        self.assertEqual(out["bots"]["OAI-SearchBot"]["hits"], 1)

    def test_by_role_totals_and_never_seen(self):
        out = la.analyse(self.lines)
        self.assertEqual(out["by_role"], {"search": 5, "user": 1, "training": 2})
        self.assertIn("Claude-SearchBot", out["never_seen"])
        self.assertIn("Bingbot", out["never_seen"])
        for seen in ("Googlebot", "OAI-SearchBot", "ChatGPT-User", "GPTBot"):
            self.assertNotIn(seen, out["never_seen"])

    def test_error_pages_for_bots_most_hits_first(self):
        out = la.analyse(self.lines)
        self.assertEqual(out["error_pages_for_bots"], [
            {"path": "/missing", "status": 404, "hits": 2},
            {"path": "/boom", "status": 500, "hits": 1},
            {"path": "/private", "status": 403, "hits": 1},
        ])

    def test_top_paths_capped_at_ten(self):
        lines = [_combined("10/Oct/2026:10:00:00 +0000", f"/p{i}", 200, 1, GOOGLEBOT_UA) for i in range(12)]
        out = la.analyse(lines)
        self.assertEqual(len(out["bots"]["Googlebot"]["top_paths"]), 10)
        self.assertEqual(out["bots"]["Googlebot"]["unique_paths"], 12)

    def test_empty_input(self):
        out = la.analyse([])
        self.assertEqual((out["lines"], out["parsed"], out["unparsed"]), (0, 0, 0))
        self.assertEqual(out["period"], {"first": None, "last": None})
        self.assertEqual(out["bots"], {})
        self.assertEqual(out["by_role"], {"search": 0, "user": 0, "training": 0})
        self.assertEqual(out["never_seen"], [t for t, _, _ in AI_BOTS])


class AnalyseFileTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name
        self.content = "\n".join([
            _combined("10/Oct/2026:10:00:00 +0000", "/a", 200, 10, GOOGLEBOT_UA),
            _combined("10/Oct/2026:10:01:00 +0000", "/b", 404, 0, "Mozilla/5.0; GPTBot/1.1"),
            "junk",
        ]) + "\n"

    def tearDown(self):
        self._dir.cleanup()

    def test_plain_file(self):
        path = os.path.join(self.dir, "access.log")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.content)
        out = la.analyse_file(path)
        self.assertEqual((out["lines"], out["parsed"], out["unparsed"]), (3, 2, 1))
        self.assertEqual(out["bots"]["Googlebot"]["hits"], 1)
        self.assertEqual(out["error_pages_for_bots"], [{"path": "/b", "status": 404, "hits": 1}])

    def test_gzip_file(self):
        path = os.path.join(self.dir, "access.log.gz")
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            fh.write(self.content)
        out = la.analyse_file(path)
        self.assertEqual((out["lines"], out["parsed"], out["unparsed"]), (3, 2, 1))
        self.assertEqual(out["bots"]["GPTBot"]["status"]["4xx"], 1)

    def test_plain_and_gzip_agree(self):
        plain = os.path.join(self.dir, "a.log")
        packed = os.path.join(self.dir, "a.log.gz")
        with open(plain, "w", encoding="utf-8") as fh:
            fh.write(self.content)
        with gzip.open(packed, "wt", encoding="utf-8") as fh:
            fh.write(self.content)
        self.assertEqual(la.analyse_file(plain), la.analyse_file(packed))


if __name__ == "__main__":
    unittest.main()
