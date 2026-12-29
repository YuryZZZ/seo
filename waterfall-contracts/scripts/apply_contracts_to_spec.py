#!/usr/bin/env python3
"""Merge column contracts into a copy of a pipeline spec.

Usage:
    python scripts/apply_contracts_to_spec.py <input_spec.json> <contracts_dir> <output_spec.json>

The input spec is never written. The output is a deep-copied spec in which every
column that has a contract (matched by field_id) gets its system_instruction,
dynamic_prompt, output_contract, input_contract and upstream tokens rewritten
from that contract. Columns without a contract are left unchanged.
"""

import argparse
import copy
import glob
import json
import os
import re
import sys
from typing import Any, Dict, Iterator, List, Optional, Tuple

BRIEF_ROOTS = ("research_brief", "user_input")
SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"
TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
# A whole-column reference: {{row.<field_id>.<one segment>}} with nothing deeper.
WHOLE_COLUMN_TOKEN_RE = re.compile(r"\{\{\s*row\.([^.{}\s]+)\.([^.{}\s]+)\s*\}\}")


def _stage_key(stage: str) -> Tuple[str, int, str]:
    match = re.match(r"^([A-Za-z]*)(\d+)(.*)$", stage)
    if not match:
        return (stage, 0, "")
    return (match.group(1), int(match.group(2)), match.group(3))


def _iter_strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _iter_strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_strings(item)


def load_contracts(directory: str) -> Dict[str, Any]:
    """Load every contracts/L*.json present, keyed by the file stem (e.g. 'L1')."""
    if not os.path.isdir(directory):
        raise ValueError(f"contracts directory not found: {directory}")
    contracts: Dict[str, Any] = {}
    for path in sorted(glob.glob(os.path.join(directory, "L*.json"))):
        stage = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding="utf-8") as fh:
            try:
                contracts[stage] = json.load(fh)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    return contracts


def _rewrite_ref(ref: str, known_ids: set, fid: str) -> str:
    """Return the rewritten token for one <root>.<path> reference."""
    root, sep, path = ref.partition(".")
    if not sep or not path or "" in path.split("."):
        raise ValueError(f"{fid}: token {ref!r} must be <root>.<field>")
    if root in BRIEF_ROOTS:
        return "{{" + ref + "}}"
    if root not in known_ids:
        raise ValueError(f"{fid}: token {ref!r} names unknown field_id {root!r}")
    return "{{row." + ref + "}}"


def _rewrite_prompt(text: str, known_ids: set, fid: str) -> Tuple[str, List[str]]:
    """Rewrite every token in a dynamic prompt. Returns (new_text, field-root tokens)."""
    field_tokens: List[str] = []

    def replace(match: "re.Match[str]") -> str:
        ref = match.group(1).strip()
        if not ref:
            raise ValueError(f"{fid}: empty {{{{}}}} token in dynamic_prompt")
        new = _rewrite_ref(ref, known_ids, fid)
        if ref.partition(".")[0] not in BRIEF_ROOTS:
            field_tokens.append(new)
        return new

    return TOKEN_RE.sub(replace, text), field_tokens


def _build_schema(field_id: str, field_name: str, output_schema: Dict[str, Any]) -> Dict[str, Any]:
    schema: Dict[str, Any] = {
        "$schema": SCHEMA_URI,
        "title": f"{field_id} \u2014 {field_name}",
    }
    for key, value in output_schema.items():
        if key not in ("$schema", "title"):
            schema[key] = copy.deepcopy(value)
    return schema


def apply(spec: Dict[str, Any], contracts_by_stage: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Return (new_spec, change_log). The input spec and contracts are not mutated."""
    columns_in = spec.get("columns") if isinstance(spec, dict) else None
    if not isinstance(columns_in, list):
        raise ValueError("spec must be an object with a top-level 'columns' list")

    log: List[str] = []
    contracts: Dict[str, Tuple[str, str, Dict[str, Any]]] = {}
    versions = set()
    for stage in sorted(contracts_by_stage, key=_stage_key):
        doc = contracts_by_stage[stage]
        version = doc.get("contract_version")
        if version is None:
            raise ValueError(f"contract for stage {stage} has no contract_version")
        versions.add(version)
        for contract in doc.get("columns", []):
            fid = contract["field_id"]
            if fid in contracts:
                raise ValueError(f"duplicate contract for field_id {fid}")
            contracts[fid] = (stage, version, contract)
    if len(versions) > 1:
        raise ValueError(f"contracts disagree on contract_version: {sorted(versions)}")
    contract_version = next(iter(versions)) if versions else None

    out = copy.deepcopy(spec)
    known_ids = set(contracts) | {col.get("field_id") for col in out["columns"]}

    stages_used = set()
    matched = set()
    columns_with = 0
    columns_without = 0
    field_level_refs = 0

    for col in out["columns"]:
        fid = col.get("field_id")
        if fid not in contracts:
            columns_without += 1
            continue

        stage, version, contract = contracts[fid]
        matched.add(fid)
        columns_with += 1
        stages_used.add(stage)
        reads = contract.get("reads", [])
        field_level_refs += len(reads)
        depends_on = col.get("depends_on", [])

        for read in reads:
            ref = read["ref"]
            _rewrite_ref(ref, known_ids, fid)  # validates the root
            root = ref.partition(".")[0]
            if root not in BRIEF_ROOTS and root not in depends_on:
                log.append(f"WARNING {fid}: reads {ref} but {root} is not in depends_on")

        new_prompt, field_tokens = _rewrite_prompt(contract["dynamic_prompt"], known_ids, fid)
        upstream = sorted(set(field_tokens))

        si = contract["system_instruction"]
        col["system_instruction"] = {
            "role": copy.deepcopy(si["role"]),
            "rules": copy.deepcopy(si["rules"]),
            "output_rule": si["output_rule"],
            "objective": contract["purpose"],
            "on_missing_input": contract["on_missing_input"],
            "contract_version": version,
        }
        col["dynamic_prompt"] = new_prompt
        col["upstream_left_to_right_tokens"] = upstream

        output_contract = col.setdefault("output_contract", {})
        output_contract["output_type"] = "json"
        output_contract["json_schema"] = _build_schema(fid, contract["field_name"], contract["output_schema"])

        col["input_contract"] = {
            "reads": copy.deepcopy(reads),
            "contract_version": version,
        }

        log.append(
            f"applied {fid} ({contract['field_name']}): "
            f"{len(field_tokens)} field token(s), {len(reads)} read(s)"
        )

    for fid in sorted(set(contracts) - matched, key=_stage_key):
        log.append(f"WARNING contract {fid} matches no spec column; skipped")

    whole_column_refs = 0
    for col in out["columns"]:
        if col.get("field_id") in contracts:
            continue
        for text in _iter_strings(col):
            whole_column_refs += len(WHOLE_COLUMN_TOKEN_RE.findall(text))

    out["contracts_applied"] = {
        "contract_version": contract_version,
        "stages": sorted(stages_used, key=_stage_key),
        "columns_with_contract": columns_with,
        "columns_without_contract": columns_without,
        "field_level_refs": field_level_refs,
        "whole_column_refs_remaining": whole_column_refs,
    }
    return out, log


def _same_path(a: str, b: str) -> bool:
    if os.path.realpath(a) == os.path.realpath(b):
        return True
    return os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Merge column contracts into a copy of a pipeline spec.")
    parser.add_argument("input_spec")
    parser.add_argument("contracts_dir")
    parser.add_argument("output_spec")
    args = parser.parse_args(argv)

    if _same_path(args.input_spec, args.output_spec):
        print("error: output path equals input path; refusing to overwrite the input spec", file=sys.stderr)
        return 2

    try:
        with open(args.input_spec, encoding="utf-8") as fh:
            spec = json.load(fh)
        contracts = load_contracts(args.contracts_dir)
        new_spec, log = apply(spec, contracts)
        with open(args.output_spec, "w", encoding="utf-8") as fh:
            json.dump(new_spec, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for line in log:
        print(line)
    print(json.dumps(new_spec["contracts_applied"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
