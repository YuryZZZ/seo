"""Offline tests for search_silo.envfile. Temp files and a plain dict stand in for os.environ."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from search_silo import cli, envfile
from search_silo.registry import Registry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRET = "TOPSECRET-value-4242"


class ParseTests(unittest.TestCase):
    def test_blank_and_comment_lines_are_ignored(self):
        self.assertEqual(envfile.parse("\n   \n# comment\n   # indented comment\nA=1\n"), {"A": "1"})

    def test_export_prefix_is_allowed(self):
        self.assertEqual(envfile.parse("export A=1\nexport\tB=2\nexportC=3"), {"A": "1", "B": "2", "exportC": "3"})

    def test_quotes_are_stripped(self):
        self.assertEqual(envfile.parse("A=\"two words\"\nB='single'\nC=\"\""), {"A": "two words", "B": "single", "C": ""})

    def test_inline_comment_stripped_only_for_unquoted_values(self):
        text = "A=value # note\nB=\"keep # this\"\nC='keep # too' # trailing\nD=abc#nospace\nE= #only comment"
        self.assertEqual(envfile.parse(text), {"A": "value", "B": "keep # this", "C": "keep # too",
                                               "D": "abc#nospace", "E": ""})

    def test_invalid_keys_and_lines_without_equals_are_skipped(self):
        text = "1BAD=x\nbad-key=y\nno equals here\n=orphan\nGOOD_1=ok\n_UNDER=yes"
        self.assertEqual(envfile.parse(text), {"GOOD_1": "ok", "_UNDER": "yes"})

    def test_unclosed_quote_is_skipped(self):
        self.assertEqual(envfile.parse("A=\"open\nB=fine"), {"B": "fine"})

    def test_value_may_contain_equals_and_spaces_around_equals_are_allowed(self):
        self.assertEqual(envfile.parse("A=b=c\n  H  =  spaced  "), {"A": "b=c", "H": "spaced"})

    def test_last_assignment_in_a_file_wins(self):
        self.assertEqual(envfile.parse("A=first\nA=second"), {"A": "second"})


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name: str, text: str) -> str:
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_loads_values_into_the_mapping(self):
        path = self.write("a.env", "SERPER_API_KEY=abc123\nSEARCH_SILO_DB=x.db\n")
        env: dict[str, str] = {}
        report = envfile.load([path], environ=env, allow=envfile.KNOWN_KEYS)
        self.assertEqual(env, {"SERPER_API_KEY": "abc123", "SEARCH_SILO_DB": "x.db"})
        self.assertEqual(report, {"files_read": [path], "loaded": ["SEARCH_SILO_DB", "SERPER_API_KEY"],
                                  "skipped_already_set": []})

    def test_real_environment_wins(self):
        path = self.write("a.env", "SERPER_API_KEY=from-file\nSEARCH_SILO_DB=file.db\n")
        env = {"SERPER_API_KEY": "from-real-env"}
        report = envfile.load([path], environ=env, allow=envfile.KNOWN_KEYS)
        self.assertEqual(env["SERPER_API_KEY"], "from-real-env")
        self.assertEqual(env["SEARCH_SILO_DB"], "file.db")
        self.assertEqual(report["skipped_already_set"], ["SERPER_API_KEY"])
        self.assertEqual(report["loaded"], ["SEARCH_SILO_DB"])

    def test_empty_real_value_is_filled_from_file(self):
        path = self.write("a.env", "SERPER_API_KEY=from-file\n")
        env = {"SERPER_API_KEY": ""}
        envfile.load([path], environ=env, allow=envfile.KNOWN_KEYS)
        self.assertEqual(env["SERPER_API_KEY"], "from-file")

    def test_allow_list_filters_unrelated_names(self):
        path = self.write("a.env", "SERPER_API_KEY=k\nSOME_OTHER_SECRET=s\n")
        env: dict[str, str] = {}
        report = envfile.load([path], environ=env, allow={"SERPER_API_KEY"})
        self.assertEqual(env, {"SERPER_API_KEY": "k"})
        self.assertEqual(report["loaded"], ["SERPER_API_KEY"])
        self.assertNotIn("SOME_OTHER_SECRET", str(report))

    def test_no_allow_list_loads_everything(self):
        path = self.write("a.env", "ANY_NAME=1\n")
        env: dict[str, str] = {}
        envfile.load([path], environ=env)
        self.assertEqual(env, {"ANY_NAME": "1"})

    def test_missing_file_is_skipped_silently(self):
        missing = os.path.join(self.tmp, "nope.env")
        present = self.write("ok.env", "A_KEY=1\n")
        env: dict[str, str] = {}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            report = envfile.load([missing, present], environ=env)
        self.assertEqual(report["files_read"], [present])
        self.assertEqual(env, {"A_KEY": "1"})
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_multiple_files_earlier_file_wins(self):
        first = self.write("first.env", "SHARED=from-first\nONLY_FIRST=1\n")
        second = self.write("second.env", "SHARED=from-second\nONLY_SECOND=2\n")
        env: dict[str, str] = {}
        report = envfile.load([first, second], environ=env)
        self.assertEqual(env, {"SHARED": "from-first", "ONLY_FIRST": "1", "ONLY_SECOND": "2"})
        self.assertEqual(report["files_read"], [first, second])
        self.assertEqual(report["loaded"], ["ONLY_FIRST", "ONLY_SECOND", "SHARED"])
        self.assertEqual(report["skipped_already_set"], [])
        # reversed order: the other file wins
        env2: dict[str, str] = {}
        envfile.load([second, first], environ=env2)
        self.assertEqual(env2["SHARED"], "from-second")

    def test_search_silo_env_file_variable_selects_files(self):
        a = self.write("a.env", "FROM_A=a\n")
        b = self.write("b.env", "FROM_B=b\n")
        env = {envfile.ENV_FILE_VAR: os.pathsep.join([a, b])}
        report = envfile.load(environ=env)
        self.assertEqual(report["files_read"], [a, b])
        self.assertEqual(env["FROM_A"], "a")
        self.assertEqual(env["FROM_B"], "b")

    def test_default_is_dot_env_in_current_directory(self):
        self.write(".env", "FROM_DOT_ENV=yes\n")
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            env: dict[str, str] = {}
            report = envfile.load(environ=env)
        finally:
            os.chdir(cwd)
        self.assertEqual(report["files_read"], [".env"])
        self.assertEqual(env, {"FROM_DOT_ENV": "yes"})

    def test_report_and_repr_never_contain_a_value(self):
        path = self.write("a.env", f"SERPER_API_KEY={SECRET}\nSEARCH_SILO_DB=other.db\n")
        env = {"SEARCH_SILO_DB": "already-set-secret-value"}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            report = envfile.load([path], environ=env, allow=envfile.KNOWN_KEYS)
        self.assertEqual(env["SERPER_API_KEY"], SECRET)          # the value did reach the environment
        for text in (repr(report), str(report), json.dumps(report), out.getvalue(), err.getvalue()):
            self.assertNotIn(SECRET, text)
            self.assertNotIn("already-set-secret-value", text)
            self.assertNotIn("other.db", text)


class SplitArgvTests(unittest.TestCase):
    def test_both_forms_are_removed_wherever_they_appear(self):
        paths, rest = envfile.split_argv(["--env-file", "a.env", "status", "--env-file=b.env"])
        self.assertEqual(paths, ["a.env", "b.env"])
        self.assertEqual(rest, ["status"])

    def test_no_option_gives_none(self):
        self.assertEqual(envfile.split_argv(["status", "--db", "x.db"]), (None, ["status", "--db", "x.db"]))

    def test_dangling_option_is_left_for_argparse(self):
        self.assertEqual(envfile.split_argv(["status", "--env-file"]), (None, ["status", "--env-file"]))


class KnownKeysTests(unittest.TestCase):
    def test_every_provider_required_env_name_is_known(self):
        names = {name for prov in Registry().all() for name in prov.required_env}
        self.assertTrue(names)
        self.assertEqual(sorted(names - envfile.KNOWN_KEYS), [])

    def test_every_key_in_the_example_file_is_known(self):
        with open(os.path.join(ROOT, ".env.example"), encoding="utf-8") as fh:
            example = envfile.parse(fh.read())
        self.assertTrue(example)
        self.assertEqual(sorted(set(example) - envfile.KNOWN_KEYS), [])


class StartupWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_status_reports_file_and_names_only(self):
        path = os.path.join(self.tmp, "silo.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"SERPER_API_KEY={SECRET}\nNOT_A_SILO_KEY=nope\n")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SERPER_API_KEY", None)
            with contextlib.redirect_stdout(out):
                code = cli.main(["--env-file", path, "status"])
            self.assertEqual(os.environ.get("SERPER_API_KEY"), SECRET)
            self.assertNotIn("NOT_A_SILO_KEY", os.environ)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["env_files_read"], [path])
        self.assertEqual(payload["env_keys_loaded"], ["SERPER_API_KEY"])
        self.assertNotIn(SECRET, out.getvalue())

    def test_startup_strips_env_file_options_from_argv(self):
        path = os.path.join(self.tmp, "a.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("SEARCH_SILO_DB=from-file.db\n")
        env: dict[str, str] = {}
        report, rest = envfile.startup(["selfcheck", "--env-file", path, "--free-only"], environ=env)
        self.assertEqual(rest, ["selfcheck", "--free-only"])
        self.assertEqual(report["files_read"], [path])
        self.assertEqual(env, {"SEARCH_SILO_DB": "from-file.db"})


if __name__ == "__main__":
    unittest.main()
