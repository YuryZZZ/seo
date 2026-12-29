"""Regression tests for L10 robots.txt User-agent matching, UnsafeUrl status, and M8 post-redirect robots checks."""
import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import unittest

from search_silo import ai_visibility, page_audit


class Base(unittest.TestCase):
    def setUp(self):
        self.hooks = (page_audit.FETCH, page_audit.RESOLVE, page_audit.allowed_by_robots, page_audit._default_fetch)
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()

    def tearDown(self):
        (page_audit.FETCH, page_audit.RESOLVE, page_audit.allowed_by_robots, page_audit._default_fetch) = self.hooks
        page_audit._robots.clear()
        page_audit.X_ROBOTS.clear()

    def _access(self, robots_txt: str, path: str = "/") -> dict:
        def fake_fetch(url: str):
            if url.endswith("/robots.txt"):
                return 200, robots_txt, url
            return 404, "", url

        page_audit.FETCH = fake_fetch
        out = ai_visibility.ai_crawler_access("https://example.com", path=path)
        return {row["bot"]: row for row in out["bots"]}


class TestRobotsMatchingL10(Base):
    def test_googlebot_positive_rfc9309_variants(self):
        cases = [
            ("standard", "User-agent: Googlebot\nDisallow: /\n", False),
            ("lowercase", "user-agent: googlebot\nAllow: /\n", True),
            ("uppercase", "USER-AGENT: GOOGLEBOT\nAllow: /\n", True),
            ("no_space_after_colon", "User-agent:Googlebot\nDisallow: /\n", False),
            ("spaces_and_tabs_around_colon", "  \tUser-agent \t: \t Googlebot  \nAllow: /\n", True),
            ("inline_comment_with_space", "User-agent: Googlebot # Google Search\nAllow: /\n", True),
            ("inline_comment_no_space", "User-agent: Googlebot#comment\nDisallow: /\n", False),
            ("crlf_endings", "User-agent: *\r\nAllow: /\r\n\r\nUser-agent:Googlebot\r\nDisallow: /private\r\n", True),
            ("cr_endings", "User-agent: Googlebot\rAllow: /\r", True),
            ("utf8_bom", "\ufeffUser-agent: Googlebot\nDisallow: /\n", False),
        ]
        for label, robots_txt, expected_allowed in cases:
            with self.subTest(label=label):
                bots = self._access(robots_txt)
                self.assertTrue(bots["Googlebot"]["named_in_robots"], label)
                self.assertEqual(bots["Googlebot"]["allowed"], expected_allowed, label)

    def test_googlebot_negative_prefix_comment_and_multiline_cases(self):
        cases = [
            ("googlebot_news", "User-agent: Googlebot-News\nDisallow: /\n"),
            ("googlebot_image", "User-agent: Googlebot-Image\nDisallow: /\n"),
            ("googlebot_no_hyphen", "User-agent: GooglebotNews\nDisallow: /\n"),
            ("prefix_word", "User-agent: MyGooglebot\nDisallow: /\n"),
            ("version_suffix", "User-agent: Googlebot/2.1\nDisallow: /\n"),
            ("wildcard_suffix", "User-agent: Googlebot*\nDisallow: /\n"),
            ("commented_out", "# User-agent: Googlebot\nUser-agent: *\nAllow: /\n"),
            ("indented_comment", "  # User-agent: Googlebot\nAllow: /\n"),
            ("wildcard_with_comment", "User-agent: * # Googlebot\nAllow: /\n"),
            ("wrong_directive", "User-agent: *\nDisallow: /user-agent: googlebot\n"),
            ("extra_token_on_line", "User-agent: Googlebot Bingbot\nAllow: /\n"),
            ("google_extended_only", "User-agent: Google-Extended\nDisallow: /\n"),
        ]
        for label, robots_txt in cases:
            with self.subTest(label=label):
                bots = self._access(robots_txt)
                self.assertFalse(bots["Googlebot"]["named_in_robots"], label)
                self.assertTrue(bots["Googlebot"]["allowed"], label)

        # Horizontal-whitespace-only regex must never match across a newline after ':'
        bots = self._access("User-agent:\nGooglebot\nDisallow: /\n")
        self.assertFalse(bots["Googlebot"]["named_in_robots"])

    def test_ai_bots_no_cross_matching(self):
        robots_txt = "User-agent: Claude-User\nDisallow: /\nUser-agent:Google-Extended\nAllow: /\n"
        bots = self._access(robots_txt)
        self.assertTrue(bots["Claude-User"]["named_in_robots"])
        self.assertFalse(bots["Claude-User"]["allowed"])
        self.assertFalse(bots["ClaudeBot"]["named_in_robots"])
        self.assertFalse(bots["Claude-SearchBot"]["named_in_robots"])
        self.assertTrue(bots["Google-Extended"]["named_in_robots"])
        self.assertFalse(bots["Googlebot"]["named_in_robots"])

    def test_unsafe_url_surfaces_blocked_unsafe_url(self):
        page_audit.RESOLVE = lambda host, port: ["127.0.0.1"]
        res = ai_visibility.ai_crawler_access("http://internal.example")
        self.assertEqual(res["status"], "blocked_unsafe_url")

        res_file = ai_visibility.ai_crawler_access("file:///etc/passwd")
        self.assertEqual(res_file["status"], "blocked_unsafe_url")


class TestPostRedirectRobotsM8(Base):
    HTML = "<html><head><title>Secret</title></head><body><h1>Secret</h1><p>content</p></body></html>"

    def test_same_host_redirect_to_disallowed_path_is_blocked(self):
        def fetch(url: str, timeout: float = 20.0):
            if url == "https://site.example/robots.txt":
                return 200, "User-agent: *\nDisallow: /private\n", url
            return 200, self.HTML, "https://site.example/private"

        page_audit._default_fetch = fetch
        page_audit.FETCH = fetch
        out = page_audit.audit_url("https://site.example/public")
        self.assertEqual(out["status"], "blocked_by_robots")
        self.assertEqual(out["final_url"], "https://site.example/private")
        self.assertNotIn("title", out)

    def test_cross_host_redirect_rechecks_target_robots(self):
        def fetch(url: str, timeout: float = 20.0):
            if url == "https://origin.example/robots.txt":
                return 200, "User-agent: *\nAllow: /\n", url
            if url == "https://target.example/robots.txt":
                return 200, "User-agent: *\nDisallow: /\n", url
            page_audit.X_ROBOTS["https://target.example/landing"] = "index"
            return 200, self.HTML, "https://target.example/landing"

        page_audit._default_fetch = fetch
        page_audit.FETCH = fetch
        out = page_audit.audit_url("https://origin.example/go")
        self.assertEqual(out["status"], "blocked_by_robots")
        self.assertNotIn("title", out)
        self.assertNotIn("https://target.example/landing", page_audit.X_ROBOTS)

    def test_cross_host_redirect_allowed_and_no_redundant_check_when_unchanged(self):
        checked = []

        def fake_allowed(url: str) -> bool:
            checked.append(url)
            return True

        page_audit.allowed_by_robots = fake_allowed
        page_audit.FETCH = lambda url: (200, self.HTML, url)
        same = page_audit.audit_url("https://origin.example/same")
        self.assertEqual(same["status"], "ok")
        self.assertEqual(checked, ["https://origin.example/same"])

        checked.clear()
        page_audit.FETCH = lambda url: (200, self.HTML, "https://other.example/dest")
        moved = page_audit.audit_url("https://origin.example/go")
        self.assertEqual(moved["status"], "ok")
        self.assertEqual(checked, ["https://origin.example/go", "https://other.example/dest"])

    def test_cross_host_redirect_to_unsafe_url_in_robots_check_is_blocked_unsafe(self):
        def fake_allowed(url: str) -> bool:
            if "127.0.0.1" in url:
                raise page_audit.UnsafeUrl("non-public")
            return True

        page_audit.allowed_by_robots = fake_allowed
        page_audit.FETCH = lambda url: (200, self.HTML, "http://127.0.0.1/admin")
        out = page_audit.audit_url("https://origin.example/go")
        self.assertEqual(out["status"], "blocked_unsafe_url")


if __name__ == "__main__":
    unittest.main()
