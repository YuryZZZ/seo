"""LLM judge for one column output: scores it against its contract and its exact inputs."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Tuple

from harness.schema import validate

CRITERIA = ("follows_rules", "uses_only_inputs", "completeness", "usefulness")

JUDGE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["scores", "violations", "verdict"],
    "properties": {
        "scores": {
            "type": "object",
            "additionalProperties": False,
            "required": list(CRITERIA),
            "properties": {name: {"type": "integer", "minimum": 1, "maximum": 5} for name in CRITERIA},
        },
        "violations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["rule", "evidence"],
                "properties": {
                    "rule": {"type": "string"},
                    "evidence": {"type": "string"},
                },
            },
        },
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
    },
}

_FENCE = re.compile(r"```[ \t]*(?:json|JSON)?[ \t]*\n?(.*?)\n?[ \t]*```", re.DOTALL)

_SYSTEM_ROLE = (
    "You are a strict reviewer. You check one generated output against the rules of the "
    "column that produced it and against the exact inputs that column received."
)

_SYSTEM_STEPS = [
    "Score each criterion from 1 (poor) to 5 (excellent): follows_rules, uses_only_inputs, completeness, usefulness.",
    "follows_rules: the output obeys every rule and the output rule of the column.",
    "uses_only_inputs: every fact in the output is present in the inputs the column received.",
    "completeness: every required output field is filled with what the inputs support.",
    "usefulness: a downstream column could act on the output without asking again.",
    "For every violation, quote a short exact fragment of the output in evidence and name the broken rule in rule.",
    "Fail the output if any fact in it is not present in the inputs, even if the fact looks plausible.",
    "Do not reward length or style. Do not add facts of your own.",
]


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    match = _FENCE.fullmatch(stripped)
    return match.group(1).strip() if match else stripped


def judge_prompt(contract: Dict[str, Any], prompt_user: str, output: Any) -> Tuple[str, str]:
    """Return (system, user) for judging one output of `contract` given the exact inputs `prompt_user`."""
    instruction = contract["system_instruction"]
    rules: List[str] = list(instruction.get("rules", []))
    schema_json = json.dumps(JUDGE_SCHEMA, separators=(",", ":"), ensure_ascii=False)

    system_lines = [_SYSTEM_ROLE, "", "Judging steps:"]
    system_lines.extend(f"{i}. {step}" for i, step in enumerate(_SYSTEM_STEPS, start=1))
    system_lines.append("")
    system_lines.append("Reply with one JSON object matching this schema and nothing else: " + schema_json)
    system = "\n".join(system_lines)

    user_lines = [
        "Column purpose: " + str(contract.get("purpose", "")),
        "",
        "Column rules:",
    ]
    user_lines.extend(f"{i}. {rule}" for i, rule in enumerate(rules, start=1))
    user_lines.append("Output rule: " + str(instruction.get("output_rule", "")))
    user_lines.append("When inputs are missing: " + str(contract.get("on_missing_input", "")))
    user_lines.extend([
        "",
        "Inputs the column received (exact):",
        prompt_user,
        "",
        "Output to review:",
        json.dumps(output, ensure_ascii=False, indent=2),
    ])
    return system, "\n".join(user_lines)


def _error(errors: List[str]) -> Dict[str, Any]:
    return {"verdict": "error", "errors": errors}


def judge(contract: Dict[str, Any], prompt_user: str, output: Any, judge_model) -> Dict[str, Any]:
    """Ask the judge model and return its validated verdict, or {"verdict": "error", "errors": [...]}."""
    system, user = judge_prompt(contract, prompt_user, output)
    raw = judge_model(system, user)
    if not isinstance(raw, str):
        return _error([f"judge returned {type(raw).__name__}, expected str"])
    try:
        parsed = json.loads(_strip_fence(raw))
    except json.JSONDecodeError as exc:
        return _error([f"invalid JSON: {exc}"])
    errors = validate(parsed, JUDGE_SCHEMA)
    if errors:
        return _error(errors)
    return parsed
