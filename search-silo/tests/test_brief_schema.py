"""Keeps docs/brief.schema.json honest against the real exporter output. Offline; temp Store.

The briefs are built with the same seed data as tests/test_export_brief.py. A small validator
(standard library only) checks each brief against the schema for the subset of draft 2020-12
keywords the schema uses."""
from __future__ import annotations

import os as _os; _os.environ.setdefault("SEARCH_SILO_ENV_FILE", _os.devnull)  # tests never read a local .env
import copy
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime

from search_silo import export_brief
from search_silo.store import Store

try:
    from test_export_brief import KW, seed_full, seed_serp_only
except ImportError:                      # imported as tests.test_brief_schema
    from tests.test_export_brief import KW, seed_full, seed_serp_only

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "brief.schema.json")

_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "null": lambda v: v is None,
}


def check(node: dict, value, root: dict, path: str = "$") -> list[str]:
    """Problems found in value against node; an empty list means valid."""
    if "$ref" in node:
        target = root
        for part in node["$ref"][2:].split("/"):          # only local refs such as #/$defs/name
            target = target[part]
        return check(target, value, root, path)
    problems: list[str] = []
    if "const" in node and value != node["const"]:
        problems.append(f"{path}: expected {node['const']!r}")
    if "enum" in node and value not in node["enum"]:
        problems.append(f"{path}: {value!r} is not one of the allowed values")
    if "type" in node:
        types = node["type"] if isinstance(node["type"], list) else [node["type"]]
        if not any(_TYPE_CHECKS[t](value) for t in types):
            return problems + [f"{path}: expected {'/'.join(types)}, got {type(value).__name__}"]
    if isinstance(value, str) and node.get("format") == "date-time":
        try:
            datetime.fromisoformat(value)
        except ValueError:
            problems.append(f"{path}: not an ISO 8601 date-time")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in node and value < node["minimum"]:
            problems.append(f"{path}: below minimum {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            problems.append(f"{path}: above maximum {node['maximum']}")
    if isinstance(value, dict):
        if "maxProperties" in node and len(value) > node["maxProperties"]:
            problems.append(f"{path}: more than {node['maxProperties']} keys")
        for name in node.get("required", []):
            if name not in value:
                problems.append(f"{path}: missing required key {name!r}")
        props = node.get("properties", {})
        extra = node.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                problems += check(props[key], item, root, f"{path}.{key}")
            elif extra is False:
                problems.append(f"{path}: unexpected key {key!r}")
            elif isinstance(extra, dict):
                problems += check(extra, item, root, f"{path}.{key}")
    if isinstance(value, list) and "items" in node:
        for i, item in enumerate(value):
            problems += check(node["items"], item, root, f"{path}[{i}]")
    if "anyOf" in node and not any(not check(s, value, root, path) for s in node["anyOf"]):
        problems.append(f"{path}: matches no anyOf branch")
    if "oneOf" in node:
        matches = sum(1 for s in node["oneOf"] if not check(s, value, root, path))
        if matches != 1:
            problems.append(f"{path}: matches {matches} oneOf branches, expected 1")
    return problems


class BriefSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            self.schema = json.load(fh)
        self.store = Store(os.path.join(self.tmp, "silo.db"))
        seed_full(self.store)
        # a second, separate database: here the competitor page is never measured, so the nulls appear
        self.sparse = Store(os.path.join(self.tmp, "sparse.db"))
        seed_serp_only(self.sparse, "Loft Conversion Cost UK")
        self.briefs = {
            "full": export_brief.keyword_brief(self.store, KW, "https://www.red.example"),
            "serp_only": export_brief.keyword_brief(self.sparse, "Loft Conversion Cost UK", "red.example"),
            "never_searched": export_brief.keyword_brief(self.sparse, "never searched", "red.example"),
        }

    def tearDown(self):
        self.store.close()
        self.sparse.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_is_draft_2020_12_and_every_property_is_required(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(sorted(self.schema["required"]), sorted(self.schema["properties"]))

    def test_top_level_keys_of_real_briefs_match_schema(self):
        expected = set(self.schema["properties"])
        for name, brief in self.briefs.items():
            with self.subTest(brief=name):
                self.assertEqual(set(brief), expected)
                self.assertTrue(set(self.schema["required"]) <= set(brief))

    def test_nested_keys_match_schema(self):
        props = self.schema["properties"]
        defs = self.schema["$defs"]
        for name, brief in self.briefs.items():
            with self.subTest(brief=name):
                self.assertEqual(set(brief["serp"]), set(props["serp"]["properties"]))
                self.assertEqual(set(brief["own"]), set(props["own"]["properties"]))
                self.assertEqual(set(brief["data_completeness"]), set(props["data_completeness"]["properties"]))
                if brief["own"]["search_console"] is not None:
                    self.assertEqual(set(brief["own"]["search_console"]), set(defs["searchConsole"]["properties"]))
                for comp in brief["competitors"]:
                    self.assertEqual(set(comp), set(defs["competitor"]["properties"]))
                for items in brief["serp"]["engines"].values():
                    for item in items:
                        self.assertEqual(set(item), set(defs["serpItem"]["properties"]))
                for cit in brief["ai_citations"].values():
                    self.assertEqual(set(cit), set(defs["aiCitation"]["properties"]))
                if brief["benchmark"]:
                    self.assertEqual(set(brief["benchmark"]), set(defs["benchmark"]["properties"]))

    def test_real_briefs_validate_against_schema(self):
        for name, brief in self.briefs.items():
            with self.subTest(brief=name):
                self.assertEqual(check(self.schema, brief, self.schema), [])

    def test_nullable_fields_are_exercised_and_allowed(self):
        serp_only = self.briefs["serp_only"]
        self.assertIsNone(serp_only["own"]["search_console"])
        self.assertIsNone(serp_only["competitors"][0]["word_count"])
        self.assertEqual(serp_only["country"], "gb")
        never = self.briefs["never_searched"]
        self.assertIsNone(never["country"])
        self.assertEqual(check(self.schema, never, self.schema), [])

    def test_gap_variants_validate_and_unknown_issue_fails(self):
        brief = copy.deepcopy(self.briefs["full"])
        brief["gaps"] = [
            {"issue": "not_ranking", "detail": "own site absent from top 10 on every engine checked"},
            {"issue": "h2_count", "own": 2, "competitor_median": 5.0},
            {"issue": "schema_types_missing", "detail": ["FAQPage"]},
            {"issue": "no_author_markup"},
        ]
        self.assertEqual(check(self.schema, brief, self.schema), [])
        brief["gaps"] = [{"issue": "invented_issue"}]
        self.assertTrue(check(self.schema, brief, self.schema))

    def test_validator_rejects_invented_and_mistyped_fields(self):
        base = self.briefs["full"]
        extra_top = copy.deepcopy(base)
        extra_top["invented_field"] = 1
        self.assertTrue(check(self.schema, extra_top, self.schema))
        extra_own = copy.deepcopy(base)
        extra_own["own"]["owned_url"] = "https://red.example/"
        self.assertTrue(check(self.schema, extra_own, self.schema))
        wrong_type = copy.deepcopy(base)
        wrong_type["data_completeness"]["serp"] = "yes"
        self.assertTrue(check(self.schema, wrong_type, self.schema))
        missing = copy.deepcopy(base)
        del missing["generated_at"]
        self.assertTrue(check(self.schema, missing, self.schema))


if __name__ == "__main__":
    unittest.main()
