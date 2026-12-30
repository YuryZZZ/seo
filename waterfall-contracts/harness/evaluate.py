"""Batch evaluator: run contracts over cases, score the outputs, compare two runs.

CLI:
    python -m harness.evaluate --contracts contracts/L1.json contracts/L2.json \
        --cases 'cases/*.json' --writer-prefix EVAL_WRITER [--judge-prefix EVAL_JUDGE] [--out report.json]
    python -m harness.evaluate --contracts contracts --cases cases/sample_synthetic_case.json --echo
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

from harness.judge import CRITERIA, judge
from harness.models import ModelFn, from_env
from harness.prompt import build
from harness.runner import ModelFor, _echo_model_for, _load_columns, run_column

def _judge_result(contract: Dict[str, Any], prompt_user: str, output: Any, judge_model: ModelFn) -> Dict[str, Any]:
    if output is None:
        return {"verdict": "fail", "errors": ["output is not parseable JSON"]}
    return judge(contract, prompt_user, output, judge_model)


def evaluate(
    contracts: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
    writer_model: Optional[ModelFn] = None,
    judge_model: Optional[ModelFn] = None,
    *,
    writer_model_for: Optional[ModelFor] = None,
) -> Dict[str, Any]:
    """Run every column of every case in order; later columns read earlier outputs.

    Returns {"cases": [...], "summary": {field_id: stats}}. The judge runs only when
    a judge model is given and the writer model was actually called for that column.
    """
    if writer_model_for is None:
        if writer_model is None:
            raise ValueError("either writer_model or writer_model_for must be provided")
        model_for: ModelFor = lambda _contract: writer_model
    else:
        model_for = writer_model_for

    case_reports: List[Dict[str, Any]] = []
    rows: Dict[str, List[Dict[str, Any]]] = {c["field_id"]: [] for c in contracts}

    for index, case in enumerate(cases):
        context = dict(case)
        columns: List[Dict[str, Any]] = []
        for contract in contracts:
            prompt_user = build(contract, context)["user"]
            result = run_column(contract, context, model_for(contract))
            output = result["output"]
            context[contract["field_id"]] = output

            record: Dict[str, Any] = {
                "field_id": contract["field_id"],
                "called_model": result["called_model"],
                "schema_pass": not result["schema_errors"],
                "schema_errors": result["schema_errors"],
                "leaks": result["leaks"],
                "untraceable_numbers": result["untraceable_numbers"],
                "clean": not result["leaks"] and not result["untraceable_numbers"],
                "insufficient": isinstance(output, dict) and output.get("status") == "INSUFFICIENT_INPUT",
                "judge": None,
                "output": output,
            }
            if judge_model is not None and result["called_model"]:
                record["judge"] = _judge_result(contract, prompt_user, output, judge_model)
            columns.append(record)
            rows[contract["field_id"]].append(record)

        case_report: Dict[str, Any] = {"case_index": index, "columns": columns}
        if "case_id" in case:
            case_report["case_id"] = case["case_id"]
        case_reports.append(case_report)

    summary = {field_id: _summarise(records) for field_id, records in rows.items()}
    return {"cases": case_reports, "summary": summary}


def _summarise(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    judged = [r["judge"] for r in records if r["judge"] is not None and r["judge"].get("verdict") != "error"]
    judge_mean: Dict[str, Optional[float]] = {}
    for name in CRITERIA:
        values = [j["scores"][name] for j in judged if isinstance(j.get("scores"), dict)]
        judge_mean[name] = sum(values) / len(values) if values else None
    return {
        "runs": len(records),
        "schema_pass": sum(1 for r in records if r["schema_pass"]),
        "clean": sum(1 for r in records if r["clean"]),
        "insufficient": sum(1 for r in records if r["insufficient"]),
        "judged": len(judged),
        "judge_pass": sum(1 for j in judged if j.get("verdict") == "pass"),
        "judge_error": sum(
            1 for r in records if r["judge"] is not None and r["judge"].get("verdict") == "error"
        ),
        "judge_mean": judge_mean,
    }


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _compare_field(a: Dict[str, Any], b: Dict[str, Any]) -> str:
    """First criterion that differs decides; equal on all criteria is a tie.

    Counts are compared as rates so runs of different sizes are fair. Judge criteria
    are skipped unless both runs have judged outputs.
    """
    steps = [
        (_rate(a["schema_pass"], a["runs"]), _rate(b["schema_pass"], b["runs"])),
        (_rate(a["clean"], a["runs"]), _rate(b["clean"], b["runs"])),
    ]
    if a["judged"] and b["judged"]:
        steps.append((_rate(a["judge_pass"], a["judged"]), _rate(b["judge_pass"], b["judged"])))
        steps.append((a["judge_mean"]["usefulness"], b["judge_mean"]["usefulness"]))
    for left, right in steps:
        if left > right:
            return "a"
        if right > left:
            return "b"
    return "tie"


def compare(summary_a: Dict[str, Any], summary_b: Dict[str, Any]) -> Dict[str, str]:
    """Per field_id: "a" or "b" for the better run, "tie" when equal, "missing" when only one run has it."""
    result: Dict[str, str] = {}
    for field_id in list(summary_a) + [f for f in summary_b if f not in summary_a]:
        if field_id not in summary_a or field_id not in summary_b:
            result[field_id] = "missing"
            continue
        result[field_id] = _compare_field(summary_a[field_id], summary_b[field_id])
    return result


def load_contracts(paths: Sequence[str]) -> List[Dict[str, Any]]:
    return _load_columns(paths)


def load_cases(paths: Sequence[str]) -> List[Dict[str, Any]]:
    """Load case files; top-level keys starting with "_" are notes and are dropped."""
    cases: List[Dict[str, Any]] = []
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        items = data if isinstance(data, list) else [data]
        for item in items:
            cases.append({key: value for key, value in item.items() if not key.startswith("_")})
    return cases


def _expand(patterns: Sequence[str]) -> List[str]:
    paths: List[str] = []
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        paths.extend(matches if matches else [pattern])
    return paths


def _missing_vars(prefix: str) -> List[str]:
    names = [f"{prefix}_BASE_URL", f"{prefix}_API_KEY", f"{prefix}_MODEL"]
    return [name for name in names if not os.environ.get(name)]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate column contracts over cases.")
    parser.add_argument(
        "--contracts",
        nargs="+",
        required=True,
        help="stage file(s) or directory, e.g. contracts/L1.json or contracts",
    )
    parser.add_argument("--cases", nargs="+", required=True, help="case files (globs allowed)")
    parser.add_argument(
        "--writer-prefix",
        default=None,
        help="env prefix for the writer model, e.g. EVAL_WRITER (omit with --echo)",
    )
    parser.add_argument("--judge-prefix", default=None, help="env prefix for the judge model, e.g. EVAL_JUDGE")
    parser.add_argument(
        "--echo",
        action="store_true",
        help="use the built-in fake echo model offline (no API or EVAL_WRITER_* env vars)",
    )
    parser.add_argument("--out", default=None, help="write the report JSON here instead of stdout")
    args = parser.parse_args(argv)

    if not args.echo and not args.writer_prefix:
        parser.error("one of --writer-prefix or --echo is required")

    missing: List[str] = []
    if not args.echo:
        missing += _missing_vars(args.writer_prefix)
    if args.judge_prefix:
        missing += _missing_vars(args.judge_prefix)
    if missing:
        print("missing environment variables: " + ", ".join(missing), file=sys.stderr)
        return 2

    contracts = load_contracts(args.contracts)
    cases = load_cases(_expand(args.cases))
    judge_model = from_env(args.judge_prefix) if args.judge_prefix else None

    if args.echo:
        report = evaluate(contracts, cases, judge_model=judge_model, writer_model_for=_echo_model_for)
    else:
        writer = from_env(args.writer_prefix)
        report = evaluate(contracts, cases, writer, judge_model)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
