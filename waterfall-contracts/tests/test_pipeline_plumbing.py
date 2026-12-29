"""End-to-end plumbing tests for the contract-driven pipeline harness.

Every contracts/L*.json present at run time is discovered and run in stage order
(L1, L2, ...). The model is the deterministic schema filler in harness/fake_model.py,
so no API is needed. Run from the workspace root:

    python3 -m unittest tests.test_pipeline_plumbing
    PLUMBING_VERBOSE=1 python3 -m unittest tests.test_pipeline_plumbing
"""
import functools
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from harness.fake_model import schema_filler  # noqa: E402
from harness.prompt import build  # noqa: E402
from harness.runner import run_stage  # noqa: E402
from harness.schema import validate  # noqa: E402

CONTRACTS_DIR = os.path.join(ROOT, "contracts")
CASE_PATH = os.path.join(ROOT, "cases", "sample_synthetic_case.json")
MAX_PROMPT_CHARS = 60000
_TOKEN = re.compile(r"\{\{([^{}]*)\}\}")


def _discover_stages():
    """(stage_name, columns) for every contracts/L<n>.json, sorted by the number n."""
    names = [name for name in os.listdir(CONTRACTS_DIR) if re.fullmatch(r"L\d+\.json", name)]
    stages = []
    for name in sorted(names, key=lambda item: int(item[1:-5])):
        with open(os.path.join(CONTRACTS_DIR, name), encoding="utf-8") as handle:
            data = json.load(handle)
        stages.append((name[:-5], data["columns"]))
    return stages


def _base_context():
    """The synthetic case as runner context. Top-level keys starting with '_' are notes, not data."""
    with open(CASE_PATH, encoding="utf-8") as handle:
        case = json.load(handle)
    return {key: value for key, value in case.items() if not key.startswith("_")}


def _path_overlaps(read_ref, path):
    """True when a read ref and a '<field_id>.<prop>' path share a prefix (either direction)."""
    ref_parts = read_ref.split(".")
    count = min(len(ref_parts), len(path))
    return ref_parts[:count] == list(path[:count])


def _print_size_table(rows):
    """Print (field_id, chars) rows. Called once, from the cached full run, when PLUMBING_VERBOSE=1."""
    width = max(len(field_id) for field_id, _ in rows)
    print(f"\n{'field_id':<{width}}  {'chars':>7}")
    for field_id, chars in rows:
        print(f"{field_id:<{width}}  {chars:>7}")


class _RecordingModel:
    """Wraps a model callable and keeps every (system, user) pair it was given, in call order."""

    def __init__(self, model):
        self._model = model
        self.calls = []

    def __call__(self, system, user):
        self.calls.append((system, user))
        return self._model(system, user)


@functools.lru_cache(maxsize=None)
def _full_run():
    """Run every stage in order with the schema filler; cached so the run happens once per process.

    Each entry holds the column contract, the result from runner.run_stage, the context the
    column saw (a snapshot before its own output was added), and the prompts rebuilt from it.
    """
    lookup = {}
    stages = _discover_stages()
    for _, columns in stages:
        for contract in columns:
            lookup[contract["field_id"]] = contract
    model = schema_filler(lookup)

    context = _base_context()
    entries = []
    for stage_name, columns in stages:
        recorder = _RecordingModel(model)
        running = dict(context)
        results = run_stage(columns, context, recorder)
        called_prompts = iter(recorder.calls)
        for contract, result in zip(columns, results):
            snapshot = dict(running)
            built = build(contract, snapshot)
            seen_by_model = None
            if result["called_model"]:
                seen_by_model = next(called_prompts)
            entries.append({
                "stage": stage_name,
                "field_id": contract["field_id"],
                "contract": contract,
                "result": result,
                "context": snapshot,
                "system": built["system"],
                "user": built["user"],
                "model_saw_same_prompt": seen_by_model is None or seen_by_model == (built["system"], built["user"]),
            })
            running[contract["field_id"]] = result["output"]
        context = running

    if os.environ.get("PLUMBING_VERBOSE") == "1":
        _print_size_table([(entry["field_id"], len(entry["system"]) + len(entry["user"])) for entry in entries])
    return entries


class PipelinePlumbingTests(unittest.TestCase):

    def test_contract_stages_are_discovered(self):
        stages = _discover_stages()
        self.assertTrue(stages, "no contracts/L*.json stage files were found")

    def test_full_run_outputs_validate_and_do_not_leak(self):
        problems = []
        for entry in _full_run():
            field_id = entry["field_id"]
            output = entry["result"]["output"]
            schema = entry["contract"]["output_schema"]
            errors = validate(output, schema)
            if errors:
                problems.append(f"{field_id}: output fails its schema: {errors[:3]}")
            if entry["result"]["leaks"]:
                problems.append(f"{field_id}: upstream text outside its reads reached the prompt: {entry['result']['leaks'][:2]}")
            for part in ("system", "user"):
                if "{{" in entry[part]:
                    problems.append(f"{field_id}: unresolved '{{{{' in the {part} prompt")
            if not entry["model_saw_same_prompt"]:
                problems.append(f"{field_id}: the model was given a prompt different from build()")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_empty_context_is_insufficient_without_model_call(self):
        def refuse(system, user):
            raise AssertionError("the model was called although a required read is missing")

        context = {"user_input": {}, "research_brief": {}}
        bad_schema = []
        not_insufficient = []
        for _, columns in _discover_stages():
            results = run_stage(columns, context, refuse)
            for contract, result in zip(columns, results):
                context[contract["field_id"]] = result["output"]
                if not any(read["required"] for read in contract["reads"]):
                    continue
                field_id = contract["field_id"]
                output = result["output"]
                if result["called_model"] or output.get("status") != "INSUFFICIENT_INPUT":
                    not_insufficient.append(field_id)
                errors = validate(output, contract["output_schema"])
                if errors:
                    bad_schema.append(f"{field_id}: {errors[:2]}")
        self.assertEqual(not_insufficient, [], f"columns that did not return INSUFFICIENT_INPUT: {not_insufficient}")
        self.assertEqual(
            bad_schema, [],
            "insufficient objects that fail their own schema (field_id: errors): " + "; ".join(bad_schema),
        )

    def test_placeholders_match_reads(self):
        problems = []
        for _, columns in _discover_stages():
            for contract in columns:
                field_id = contract["field_id"]
                prompt = contract["dynamic_prompt"]
                tokens = [token.strip() for token in _TOKEN.findall(prompt)]
                if prompt.count("{{") != len(tokens) or prompt.count("}}") != len(tokens):
                    problems.append(f"{field_id}: malformed or unclosed {{{{ }}}} token in dynamic_prompt")
                token_set = set(tokens)
                ref_set = {read["ref"].strip() for read in contract["reads"]}
                for token in sorted(token_set - ref_set):
                    problems.append(f"{field_id}: token {token} is not listed in reads")
                for ref in sorted(ref_set - token_set):
                    problems.append(f"{field_id}: reads ref {ref} is not a token in dynamic_prompt")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_prompt_size_under_limit(self):
        oversize = [
            f"{entry['field_id']}: {len(entry['system']) + len(entry['user'])} chars"
            for entry in _full_run()
            if len(entry["system"]) + len(entry["user"]) > MAX_PROMPT_CHARS
        ]
        self.assertEqual(oversize, [], f"prompts above {MAX_PROMPT_CHARS} characters: {oversize}")

    def test_unread_upstream_property_stays_out_of_prompt(self):
        schemas = {}
        for _, columns in _discover_stages():
            for contract in columns:
                schemas[contract["field_id"]] = contract["output_schema"]

        problems = []
        checked = 0
        skipped = []
        for entry in _full_run():
            contract = entry["contract"]
            field_id = entry["field_id"]
            read_refs = [read["ref"] for read in contract["reads"]]
            target = None
            for upstream_id, value in entry["context"].items():
                if upstream_id not in schemas or not isinstance(value, dict):
                    continue
                properties = schemas[upstream_id].get("properties", {})
                for prop, prop_schema in properties.items():
                    if prop_schema.get("type") != "string" or "enum" in prop_schema:
                        continue
                    if not isinstance(value.get(prop), str):
                        continue
                    path = (upstream_id, prop)
                    if any(_path_overlaps(ref, path) for ref in read_refs):
                        continue
                    target = (upstream_id, prop)
                    break
                if target:
                    break
            if target is None:
                skipped.append(field_id)
                continue

            upstream_id, prop = target
            marker = f"LEAKMARKER_{field_id}_{upstream_id}_{prop}"
            poisoned = dict(entry["context"])
            poisoned[upstream_id] = dict(poisoned[upstream_id], **{prop: marker})
            rebuilt = build(contract, poisoned)
            checked += 1
            if marker in rebuilt["user"] or marker in rebuilt["system"]:
                problems.append(f"{field_id}: unread {upstream_id}.{prop} reached the prompt")

        self.assertGreater(checked, 0, "no column had an unread upstream string property to test")
        self.assertEqual(
            problems, [],
            f"isolation failures: {problems} (checked {checked}, no candidate property for {skipped})",
        )


if __name__ == "__main__":
    unittest.main()
