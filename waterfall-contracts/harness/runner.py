"""Run one or more pipeline stages (lists of column contracts) through a model callable.

CLI (no API needed):
    python -m harness.runner --contracts contracts/L1.json --case cases/x.json --echo
    python -m harness.runner --contracts contracts --case cases/x.json --echo
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from harness.prompt import build
from harness.schema import validate
from harness.trace import leaked_values, untraceable_numbers

ModelFn = Callable[[str, str], str]
ModelFor = Callable[[Dict[str, Any]], ModelFn]

_FENCE = re.compile(r"```[ \t]*(?:json|JSON)?[ \t]*\n?(.*?)\n?[ \t]*```", re.DOTALL)


def _without_self_scores(value: Any) -> Any:
    """Drop the model's own `confidence` scores: they are judgements, not facts to trace to an input."""
    if isinstance(value, dict):
        return {k: _without_self_scores(v) for k, v in value.items() if k != "confidence"}
    if isinstance(value, list):
        return [_without_self_scores(v) for v in value]
    return value


def _empty_for(schema: Any) -> Any:
    """Empty value for a schema's type; required object properties are filled recursively."""
    if not isinstance(schema, dict):
        return None
    kind = schema.get("type")
    if kind is None:
        if "properties" not in schema:
            return None
        kind = "object"
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:      # the empty state must be a member of the enum
        for candidate in (None, "", "unknown"):
            if candidate in enum:
                return candidate
        return enum[0]
    if not isinstance(kind, str):
        if "null" in kind:                   # a nullable field is empty as null
            return None
        kind = kind[0] if kind else None
    if kind == "string":
        return ""
    if kind == "array":
        return []
    if kind == "object":
        return _fill_object(schema, {})
    if kind in ("integer", "number"):
        return 0
    if kind == "boolean":
        return False
    return None


def _fill_object(schema: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    properties = schema.get("properties") if isinstance(schema, dict) and isinstance(schema.get("properties"), dict) else {}
    required = schema.get("required") if isinstance(schema, dict) and isinstance(schema.get("required"), list) else []
    result: Dict[str, Any] = {}
    for key in required:
        if isinstance(key, str):
            result[key] = _empty_for(properties.get(key, {}))
    result.update(overrides)
    return result


def _insufficient_object(schema: Dict[str, Any], missing: List[str]) -> Dict[str, Any]:
    return _fill_object(schema, {"status": "INSUFFICIENT_INPUT", "missing": list(missing)})


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    match = _FENCE.fullmatch(stripped)
    return match.group(1).strip() if match else stripped


def _result(
    field_id: str,
    called: bool,
    output: Any,
    schema_errors: List[str],
    leaks: List[str],
    untraceable: List[str],
    upstream_insufficient: List[str],
) -> Dict[str, Any]:
    return {
        "field_id": field_id,
        "called_model": called,
        "output": output,
        "schema_errors": schema_errors,
        "leaks": leaks,
        "untraceable_numbers": untraceable,
        "upstream_insufficient": list(upstream_insufficient),
        "passed": not schema_errors and not leaks and not untraceable,
    }


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {token!r}")


def run_column(contract: Dict[str, Any], context: Dict[str, Any], model: ModelFn) -> Dict[str, Any]:
    """Build the prompt, call the model (unless a required read is missing), and check the output."""
    built = build(contract, context)
    schema = contract["output_schema"]
    field_id = contract["field_id"]
    upstream = built["upstream_insufficient"]
    leaks = leaked_values(built["user"], context, contract["reads"])
    # Numbers may legitimately come from the prompt text or from the read refs themselves.
    inputs_text = built["user"] + "\n" + "\n".join(read["ref"] for read in contract["reads"])

    if built["missing_required"]:
        output = _insufficient_object(schema, built["missing_required"])
        schema_errors = validate(output, schema)
        untraceable = untraceable_numbers(_without_self_scores(output), inputs_text)
        return _result(field_id, False, output, schema_errors, leaks, untraceable, upstream)

    raw = model(built["system"], built["user"])
    if not isinstance(raw, str):
        raise TypeError(f"model must return str, got {type(raw).__name__}")
    try:
        output = json.loads(_strip_fence(raw), parse_constant=_reject_non_finite_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        return _result(field_id, True, None, [f"invalid JSON: {exc}"], leaks, [], upstream)

    schema_errors = validate(output, schema)
    untraceable = untraceable_numbers(_without_self_scores(output), inputs_text)
    return _result(field_id, True, output, schema_errors, leaks, untraceable, upstream)


def _run_stage_with(contracts: List[Dict[str, Any]], context: Dict[str, Any], model_for: ModelFor) -> List[Dict[str, Any]]:
    ctx = dict(context)
    results: List[Dict[str, Any]] = []
    for contract in contracts:
        result = run_column(contract, ctx, model_for(contract))
        results.append(result)
        ctx[contract["field_id"]] = result["output"]
    return results


def run_stage(contracts: List[Dict[str, Any]], context: Dict[str, Any], model: ModelFn) -> List[Dict[str, Any]]:
    """Run columns in order; each output is added to a copy of context under its field_id."""
    return _run_stage_with(contracts, context, lambda _contract: model)


def _echo_model_for(contract: Dict[str, Any]) -> ModelFn:
    payload = json.dumps(_fill_object(contract["output_schema"], {"status": "OK", "missing": []}))

    def echo(_system: str, _user: str) -> str:
        return payload

    return echo


_STAGE_FILE_RE = re.compile(r"L(\d+)\.json$")


def _stage_sort_key(path: Path) -> Tuple[int, int, str]:
    match = _STAGE_FILE_RE.fullmatch(path.name)
    if match:
        return (0, int(match.group(1)), path.name)
    return (1, 0, path.name)


def _expand_contract_paths(paths: Sequence[Union[str, Path]]) -> List[Path]:
    resolved: List[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            resolved.extend(sorted(path.glob("L*.json"), key=_stage_sort_key))
        else:
            resolved.append(path)
    return resolved


def _load_columns(path: Union[str, Path, Sequence[Union[str, Path]]]) -> List[Dict[str, Any]]:
    if isinstance(path, (str, Path)):
        targets = _expand_contract_paths([path])
    else:
        targets = _expand_contract_paths(path)
    if not targets:
        raise ValueError("no contract files found")
    columns: List[Dict[str, Any]] = []
    for target in targets:
        if "\x00" in str(target):
            raise ValueError(f"invalid contract path: {target!r}")
        with open(target, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            cols = data.get("columns")
            if not isinstance(cols, list):
                raise ValueError(f"{target}: expected a top-level 'columns' list")
        elif isinstance(data, list):
            cols = data
        else:
            raise ValueError(f"{target}: expected a JSON object or list of column contracts")
        for col in cols:
            if not isinstance(col, dict) or not col.get("field_id"):
                raise ValueError(f"{target}: each column contract must be an object with 'field_id'")
            columns.append(col)
    return columns


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run one or more pipeline stages from column contracts.")
    parser.add_argument(
        "--contracts",
        nargs="+",
        required=True,
        help="stage file(s) or directory, e.g. contracts/L1.json or contracts",
    )
    parser.add_argument("--case", required=True, help="case file with user_input and research_brief")
    parser.add_argument("--echo", action="store_true", help="use the built-in fake model (no API)")
    args = parser.parse_args(argv)

    if not args.echo:
        parser.error("only --echo is available from the CLI; call run_stage() from Python with a model")

    try:
        if not args.case.strip() or "\x00" in args.case:
            raise ValueError(f"invalid case path: {args.case!r}")
        columns = _load_columns(args.contracts)
        with open(args.case, encoding="utf-8") as handle:
            raw_case = json.load(handle)
        if not isinstance(raw_case, dict):
            raise ValueError(f"{args.case}: case file must contain a JSON object")
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    context = {key: value for key, value in raw_case.items() if not key.startswith("_")}

    results = _run_stage_with(columns, context, _echo_model_for)
    for result in results:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0 if all(result["passed"] for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
