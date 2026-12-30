"""Regression tests for TASK-136 URL global-IP rejection and malformed extras_json handling. Offline."""
import os as _os

_os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)

import json
import unittest

from search_silo import export_brief, page_audit


class TestPublicUrlGlobalAddresses(unittest.TestCase):
    def _check(self, address):
        saved = page_audit.RESOLVE
        try:
            page_audit.RESOLVE = lambda host, port: [address]
            page_audit.validate_public_url("https://target.example/page")
        finally:
            page_audit.RESOLVE = saved

    def test_rejects_non_global_addresses(self):
        for address in ("100.64.0.1", "100.127.255.254", "198.18.0.1", "192.0.2.1", "2001:db8::1"):
            with self.subTest(address=address):
                with self.assertRaises(page_audit.UnsafeUrl):
                    self._check(address)

    def test_rejects_private_loopback_link_local_unchanged(self):
        for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "fd00::1", "224.0.0.1", "::"):
            with self.subTest(address=address):
                with self.assertRaises(page_audit.UnsafeUrl):
                    self._check(address)

    def test_allows_global_public_address(self):
        self.assertIsNone(self._check("93.184.216.34"))

    def test_any_unsafe_address_in_mixed_resolution_rejects(self):
        saved = page_audit.RESOLVE
        try:
            page_audit.RESOLVE = lambda host, port: ["93.184.216.34", "100.64.0.1"]
            with self.assertRaises(page_audit.UnsafeUrl):
                page_audit.validate_public_url("https://target.example/page")
        finally:
            page_audit.RESOLVE = saved


class TestMergeExtrasMalformedJson(unittest.TestCase):
    def _merge(self, raw, key="people_also_ask"):
        return export_brief._merge_extras({"google": {"extras_json": raw}}, key)

    def test_malformed_or_non_dict_payloads_do_not_raise_or_split(self):
        for raw in (
            "not-json",
            "[]",
            "null",
            '"str"',
            "123",
            "true",
            '{"people_also_ask": "bad"}',
            '{"people_also_ask": {"x": 1}}',
            '{"people_also_ask": [null, 123, {"question": " "}]}',
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self._merge(raw), [])

    def test_none_empty_and_missing_extras(self):
        self.assertEqual(self._merge(None), [])
        self.assertEqual(self._merge(""), [])
        self.assertEqual(self._merge("{}"), [])
        self.assertEqual(self._merge("{}", "related_searches"), [])
        self.assertEqual(export_brief._merge_extras({"google": {}}, "people_also_ask"), [])

    def test_mixed_valid_and_malformed_engines_merge_in_order(self):
        ok = {
            "bing": {"extras_json": json.dumps({"people_also_ask": [{"question": "Is X safe?"}]})},
            "google": {"extras_json": "not-json"},
            "duckduckgo": {"extras_json": json.dumps({"people_also_ask": [{"question": "is x safe?"}, {"query": "What is X?"}]})},
            "brave": {"extras_json": "[]"},
        }
        self.assertEqual(
            export_brief._merge_extras(ok, "people_also_ask"),
            ["Is X safe?", "What is X?"],
        )

    def test_valid_related_searches_and_string_items(self):
        ok = {
            "google": {
                "extras_json": json.dumps(
                    {"related_searches": ["X pricing", "x pricing", " ", {"title": "X reviews"}]}
                )
            }
        }
        self.assertEqual(
            export_brief._merge_extras(ok, "related_searches"),
            ["X pricing", "X reviews"],
        )


if __name__ == "__main__":
    unittest.main()
