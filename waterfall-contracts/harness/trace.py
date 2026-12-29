"""Leak detection and number traceability checks for column outputs and prompts."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Tuple, Union

MIN_LEAF_LENGTH = 12

_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def _string_leaves(node: Any, path: Tuple = ()) -> Iterator[Tuple[Tuple, str]]:
    if isinstance(node, str):
        if len(node) >= MIN_LEAF_LENGTH:
            yield path, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _string_leaves(value, path + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _string_leaves(value, path + (index,))


def _ref_path(read: Union[str, Dict[str, Any]]) -> Tuple[str, ...]:
    ref = read["ref"] if isinstance(read, dict) else read
    return tuple(ref.split("."))


def leaked_values(prompt_user: str, context: Dict[str, Any], reads: List[Any]) -> List[str]:
    """Upstream strings (length >= 12) outside every read ref that appear in the prompt.

    A string that also sits under a read ref, or is part of such a string, is
    not a leak: the column was given it legitimately.
    """
    read_paths = [_ref_path(read) for read in reads]

    def covered(path: Tuple) -> bool:
        return any(path[: len(rp)] == rp for rp in read_paths if len(rp) <= len(path))

    allowed: List[str] = []
    unread: List[str] = []
    for path, text in _string_leaves(context):
        (allowed if covered(path) else unread).append(text)

    leaks: List[str] = []
    for text in unread:
        if text in leaks or text not in prompt_user:
            continue
        if any(text in value for value in allowed):
            continue
        leaks.append(text)
    return leaks


def _digit_count(token: str) -> int:
    return sum(1 for ch in token if ch.isdigit())


def _in_text(candidate: str, text: str) -> bool:
    return re.search(r"(?<!\d)" + re.escape(candidate) + r"(?!\d)", text) is not None


def _spellings(token: str) -> List[str]:
    """Plain and thousands-grouped spellings of one number token."""
    plain = token.replace(",", "")
    if "." in plain:
        whole, fraction = plain.split(".", 1)
        grouped = f"{int(whole):,}.{fraction}"
    else:
        grouped = f"{int(plain):,}"
    return list(dict.fromkeys([token, plain, grouped]))


def untraceable_numbers(output: Any, inputs_text: str) -> List[str]:
    """Numbers with 2+ digits in the output's string and numeric leaves that do not
    appear in inputs_text. Keys are not inspected."""
    found: List[str] = []

    def check(token: str, candidates: List[str]) -> None:
        if token in found:
            return
        if not any(_in_text(c, inputs_text) for c in candidates):
            found.append(token)

    def walk(node: Any) -> None:
        if isinstance(node, bool):
            return
        if isinstance(node, str):
            for match in _NUMBER.finditer(node):
                token = match.group(0)
                if _digit_count(token) >= 2:
                    check(token, _spellings(token))
        elif isinstance(node, (int, float)):
            magnitude = abs(node)
            if isinstance(magnitude, float) and magnitude.is_integer():
                magnitude = int(magnitude)
            token = str(magnitude)
            if _digit_count(token) >= 2:
                check(token, _spellings(token))
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(output)
    return found
