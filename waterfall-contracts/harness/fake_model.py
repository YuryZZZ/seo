"""Deterministic fake model for plumbing tests (standard library only, no API).

`schema_filler()` returns a model callable (system, user) -> str. The callable
recovers the column's output_schema from the system prompt built by
harness.prompt.build (which ends with the schema as compact JSON) and returns a
schema-valid JSON object: status "OK", missing [], and every required property
filled with a deterministic non-empty value of the declared type.
"""
from __future__ import annotations

import json
import math
from typing import Any, Callable, Iterable, Mapping, Optional, Union

from harness.prompt import build

ModelFn = Callable[[str, str], str]
ContractLookup = Union[None, Mapping[str, Any], Iterable[Any]]

_STRING_FILL = "x"
_NUMBER_FILL = 1


def _extract_schema(system: str) -> Any:
    """Return the final balanced JSON object at the end of the system text.

    Every '{' is tried as the start of a JSON object. The object that runs to
    the end of the text (ignoring trailing whitespace) is the schema. If none
    does, the last decodable object that looks like a schema is used.
    """
    text = system.rstrip()
    decoder = json.JSONDecoder()
    decodable = []
    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        if text[end:].strip() == "":
            return value
        decodable.append(value)
    for value in reversed(decodable):
        if "type" in value or "properties" in value:
            return value
    raise ValueError("no output schema found at the end of the system prompt")


def _schema_for(system: str, contract_lookup: ContractLookup) -> Any:
    """Prefer the contract whose rendered system prompt matches; otherwise parse the text."""
    if contract_lookup is not None:
        contracts = contract_lookup.values() if isinstance(contract_lookup, Mapping) else contract_lookup
        for contract in contracts:
            if build(contract, {})["system"] == system:
                return contract["output_schema"]
    return _extract_schema(system)


def _pick_type(kind: Any) -> Optional[str]:
    if isinstance(kind, str):
        return kind
    if isinstance(kind, list):
        for name in kind:
            if name != "null":
                return name
    return None


def _non_empty(option: Any) -> bool:
    return option is not None and not (isinstance(option, (str, list, dict)) and len(option) == 0)


def _fill_value(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return _STRING_FILL
    if "enum" in schema and schema["enum"]:
        options = schema["enum"]
        for option in options:
            if _non_empty(option):
                return option
        return options[0]
    kind = _pick_type(schema.get("type"))
    if kind is None:
        if "properties" in schema or "required" in schema:
            kind = "object"
        elif "items" in schema:
            kind = "array"
        else:
            kind = "string"
    if kind == "string":
        return _fill_string(schema)
    if kind in ("integer", "number"):
        return _fill_number(schema, kind == "integer")
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    if kind == "array":
        return _fill_array(schema)
    if kind == "object":
        return _fill_object(schema)
    raise ValueError(f"unsupported schema type: {kind!r}")


def _fill_string(schema: dict) -> str:
    value = _STRING_FILL * max(1, int(schema.get("minLength", 0)))
    if "maxLength" in schema:
        value = value[: int(schema["maxLength"])]
    return value


def _fill_number(schema: dict, integer: bool) -> Union[int, float]:
    value: float = _NUMBER_FILL
    if "minimum" in schema and value < schema["minimum"]:
        value = math.ceil(schema["minimum"]) if integer else schema["minimum"]
    if "maximum" in schema and value > schema["maximum"]:
        value = math.floor(schema["maximum"]) if integer else schema["maximum"]
    return int(value) if integer else value


def _fill_array(schema: dict) -> list:
    items = schema.get("items")
    if isinstance(items, list):
        return [_fill_value(sub) for sub in items]
    count = max(1, int(schema.get("minItems", 0)))
    if "maxItems" in schema:
        count = min(count, int(schema["maxItems"]))
    if count == 0:
        return []
    return [_fill_value(items if items is not None else {}) for _ in range(count)]


def _fill_object(schema: dict, top_level: bool = False) -> dict:
    properties = schema.get("properties", {})
    result = {}
    for key in schema.get("required", []):
        result[key] = _fill_value(properties.get(key, {}))
    if top_level:
        if "status" in result:
            status_enum = properties.get("status", {}).get("enum")
            if status_enum is None or "OK" in status_enum:
                result["status"] = "OK"
        if "missing" in result:
            result["missing"] = []
    return result


def fill(schema: Any) -> Any:
    """Return a schema-valid object for a column's output_schema.

    At the top level, status is "OK" when the schema allows it and missing is [].
    Required properties are filled recursively; strings are "x" (or the first
    non-empty enum option), numbers and integers are 1 clamped to their bounds,
    booleans are true, and arrays hold one generated item.
    """
    if not isinstance(schema, dict):
        raise ValueError("output schema must be an object")
    if schema.get("type", "object") != "object":
        raise ValueError("output schema must describe an object")
    return _fill_object(schema, top_level=True)


def schema_filler(contract_lookup: ContractLookup = None) -> ModelFn:
    """Model callable (system, user) -> JSON text that satisfies the column's output_schema.

    `contract_lookup` may be None, a mapping of field_id -> contract, or an iterable of
    contracts. When given, the system prompt is matched against the rebuilt prompts of
    those contracts first; otherwise (or when nothing matches) the schema is parsed from
    the end of the system prompt.
    """

    def model(system: str, user: str) -> str:
        del user  # the fake model needs only the schema
        return json.dumps(fill(_schema_for(system, contract_lookup)), ensure_ascii=False)

    return model
