"""Resolve context refs and build the system and user prompts for a column."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Set, Tuple

NOT_PROVIDED = "(not provided)"
INSUFFICIENT = "INSUFFICIENT_INPUT"
_TOKEN = re.compile(r"\{\{([^{}]*)\}\}")
_FIELD_ID = re.compile(r"^L\d+-\d+$")


def resolve(ref: str, context: Dict[str, Any]) -> Tuple[bool, Any]:
    """Walk `<root>.<a>.<b>` through nested dicts. Returns (found, value)."""
    parts = ref.split(".")
    root = parts[0]
    if root not in context:
        return False, None
    node = context[root]
    for part in parts[1:]:
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return False, None
    return True, node


def is_empty(value: Any) -> bool:
    """None, "", [] and {} are empty; 0 and False are not."""
    if value is None:
        return True
    if isinstance(value, (str, list, dict)):
        return len(value) == 0
    return False


def _render(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _system_text(contract: Dict[str, Any]) -> str:
    instruction = contract["system_instruction"]
    rules = instruction.get("rules", [])
    schema_json = json.dumps(
        contract["output_schema"], separators=(",", ":"), ensure_ascii=False
    )
    lines = [instruction["role"]]
    if rules:
        lines.append("")
        lines.append("Rules:")
        lines.extend(f"{i}. {rule}" for i, rule in enumerate(rules, start=1))
    lines.append("")
    lines.append(instruction["output_rule"])
    lines.append("")
    lines.append("Output schema: " + schema_json)
    system = "\n".join(lines)
    if "{{" in system:
        raise ValueError("system_instruction must not contain {{...}} tokens")
    return system


def _upstream_insufficient(reads: List[Dict[str, Any]], context: Dict[str, Any]) -> Set[str]:
    """field_id roots read by this column whose context output has status INSUFFICIENT_INPUT."""
    roots: Set[str] = set()
    for read in reads:
        root = read["ref"].split(".")[0]
        if not _FIELD_ID.match(root) or root not in context:
            continue
        output = context[root]
        if isinstance(output, dict) and output.get("status") == INSUFFICIENT:
            roots.add(root)
    return roots


def _usable(ref: str, context: Dict[str, Any], insufficient: Set[str]) -> Tuple[bool, Any]:
    """A read is usable when it resolves to a non-empty value from a root that is not INSUFFICIENT.

    An INSUFFICIENT upstream output carries placeholder values (false, 0, "", []) that are not
    answers, so every read from its root counts as not provided, whatever the value.
    """
    if ref.split(".")[0] in insufficient:
        return False, None
    found, value = resolve(ref, context)
    return (found and not is_empty(value)), value


def build(contract: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Return {system, user, missing_required, used_refs, upstream_insufficient} for one column.

    Only refs listed in `reads` may be substituted into dynamic_prompt; any
    other token raises ValueError. Missing or empty values render as
    "(not provided)". `used_refs` lists the tokens that received real values.
    A read from a field_id whose output in `context` is INSUFFICIENT_INPUT is
    not provided, whatever placeholder value it holds. `upstream_insufficient`
    lists the field_id roots of this column's reads that were INSUFFICIENT.
    """
    reads = contract.get("reads", [])
    read_refs = {read["ref"] for read in reads}
    insufficient = _upstream_insufficient(reads, context)

    missing_required: List[str] = []
    for read in reads:
        if read.get("required"):
            usable, _ = _usable(read["ref"], context, insufficient)
            if not usable:
                missing_required.append(read["ref"])

    used_refs: List[str] = []

    def substitute(match: "re.Match[str]") -> str:
        ref = match.group(1).strip()
        if ref not in read_refs:
            raise ValueError(f"token {match.group(0)} is not listed in reads")
        usable, value = _usable(ref, context, insufficient)
        if not usable:
            return NOT_PROVIDED
        if ref not in used_refs:
            used_refs.append(ref)
        return _render(value)

    user = _TOKEN.sub(substitute, contract["dynamic_prompt"])
    return {
        "system": _system_text(contract),
        "user": user,
        "missing_required": missing_required,
        "used_refs": used_refs,
        "upstream_insufficient": sorted(insufficient),
    }
