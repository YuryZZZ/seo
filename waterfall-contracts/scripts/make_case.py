#!/usr/bin/env python3
"""Build pipeline test cases from real search-silo research briefs.

CLI:
    python scripts/make_case.py --user-input my_input.json --brief brief.json \
        --brief-schema brief.schema.json --out cases/<name>.json [--label TEXT] \
        [--force] [--allow-incomplete]
    python scripts/make_case.py --check cases/

A case is {"_meta": {...}, "user_input": {...}, "research_brief": {...}}.
The brief is copied exactly as read; no brief value is filled, inferred or
corrected. Standard library only (Python 3.10+). Writes only the --out file.

Exit codes: 0 success, 1 refusal or malformed case, 2 bad command-line usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

WORKSPACE = Path(__file__).resolve().parent.parent
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from harness.schema import validate  # noqa: E402

USER_INPUT_FIELDS = ("raw_brief", "first_party_evidence", "site_url")
POINTER_FIELDS = ("research_brief_path", "research_brief_sha256")
EVIDENCE_FIELDS = ("type", "statement", "source")

# Keywords that harness.schema.validate enforces. Annotation keywords do not
# change validation. Anything else (for example $ref, anyOf, oneOf, const,
# format, $defs) means the full check cannot be trusted, so we fall back.
SUPPORTED_KEYWORDS = frozenset({
    "type", "properties", "required", "additionalProperties", "items", "enum",
    "minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum",
})
ANNOTATION_KEYWORDS = frozenset({"$schema", "$id", "$comment", "title", "description"})

META_TYPES = {
    "label": str,
    "created_at": str,
    "brief_file": str,
    "brief_sha256": str,
    "synthetic": bool,
    "brief_schema_check": str,
    "data_completeness": dict,
    "missing_data": list,
}
SHA_RE = re.compile(r"[0-9a-f]{64}")
PLACEHOLDER_RE = re.compile(r"<[^<>]+>")  # a whole value left as a template placeholder


class CaseError(Exception):
    """A refusal: the message says what to fix."""


# ---------------------------------------------------------------- inputs

def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {token}")


def _validate_path_arg(raw: Any, label: str) -> Path:
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise CaseError(f"invalid {label} path: {raw!r}")
    return Path(raw)


def parse_json_bytes(data: bytes, what: str) -> Any:
    try:
        return json.loads(data.decode("utf-8"), parse_constant=_reject_non_finite_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise CaseError(f"{what} is not valid UTF-8 JSON: {exc}") from exc


def read_json_file(path: Path, what: str) -> Tuple[bytes, Any]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CaseError(f"cannot read {what} {path}: {exc.strerror or exc}") from exc
    return data, parse_json_bytes(data, f"{what} {path}")


def parse_user_input(obj: Any, allow_pointer_fields: bool = False) -> Dict[str, Any]:
    """Validate the user input shape and return a normalised copy."""
    errors = user_input_errors(obj, allow_pointer_fields)
    if errors:
        raise CaseError("user input is invalid:\n  - " + "\n  - ".join(errors))
    out: Dict[str, Any] = {"raw_brief": obj["raw_brief"],
                           "first_party_evidence": list(obj.get("first_party_evidence", []))}
    if "site_url" in obj:
        out["site_url"] = obj["site_url"]
    return out


def user_input_errors(obj: Any, allow_pointer_fields: bool = False) -> List[str]:
    if not isinstance(obj, dict):
        return ["user input must be a JSON object"]
    errors: List[str] = []
    allowed = set(USER_INPUT_FIELDS) | (set(POINTER_FIELDS) if allow_pointer_fields else set())
    for key in obj:
        if key.startswith("_"):
            continue  # notes are ignored
        if key not in allowed:
            hint = " (make_case sets this field itself)" if key in POINTER_FIELDS else ""
            errors.append(f"unknown field '{key}'{hint}; allowed: {', '.join(USER_INPUT_FIELDS)}")
    raw = obj.get("raw_brief")
    if not isinstance(raw, str):
        errors.append("raw_brief is required and must be a string")
    elif not raw.strip():
        errors.append("raw_brief is empty")
    elif PLACEHOLDER_RE.fullmatch(raw.strip()):
        errors.append("raw_brief still holds a template placeholder; write the real brief")
    evidence = obj.get("first_party_evidence", [])
    if not isinstance(evidence, list):
        errors.append("first_party_evidence must be a list (use [] when there is none)")
    else:
        for i, item in enumerate(evidence):
            where = f"first_party_evidence[{i}]"
            if not isinstance(item, dict):
                errors.append(f"{where} must be an object with type, statement and source")
                continue
            for name in EVIDENCE_FIELDS:
                if name not in item:
                    errors.append(f"{where} is missing '{name}'")
                elif not isinstance(item[name], str):
                    errors.append(f"{where}.{name} must be a string")
            for name in item:
                if name not in EVIDENCE_FIELDS:
                    errors.append(f"{where} has unknown field '{name}'")
    if "site_url" in obj:
        if not isinstance(obj["site_url"], str):
            errors.append("site_url must be a string when given")
        elif PLACEHOLDER_RE.fullmatch(obj["site_url"].strip()):
            errors.append("site_url still holds a template placeholder; fill it in or remove it")
    if allow_pointer_fields:
        for name in POINTER_FIELDS:
            if name in obj and not isinstance(obj[name], str):
                errors.append(f"{name} must be a string")
    return errors


# ---------------------------------------------------------------- brief schema

def _walk_schema(node: Any, found: Set[str]) -> None:
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key in ANNOTATION_KEYWORDS:
            continue
        if key not in SUPPORTED_KEYWORDS:
            found.add(key)
            continue
        if key == "properties" and isinstance(value, dict):
            for sub in value.values():
                _walk_schema(sub, found)
        elif key == "items":
            for sub in (value if isinstance(value, list) else [value]):
                _walk_schema(sub, found)
        elif key == "additionalProperties":
            _walk_schema(value, found)


def schema_check_mode(schema: Any) -> Tuple[str, str]:
    """Return ("full", "") or ("top_level_only", reason)."""
    found: Set[str] = set()
    _walk_schema(schema, found)
    if not found:
        return "full", ""
    return "top_level_only", "schema uses unsupported keywords: " + ", ".join(sorted(found))


def brief_errors(brief: Any, schema: Any, mode: str) -> List[str]:
    if not isinstance(brief, dict):
        return ["brief must be a JSON object"]
    if mode == "full":
        try:
            return validate(brief, schema)
        except ValueError as exc:
            raise CaseError(f"brief schema is invalid: {exc}") from exc
    required = schema.get("required", []) if isinstance(schema, dict) else []
    if not isinstance(required, list) or not all(isinstance(k, str) for k in required):
        raise CaseError("brief schema 'required' must be a list of strings")
    return [f"$: missing required property '{key}'" for key in required if key not in brief]


# ---------------------------------------------------------------- build

def build_case(args: argparse.Namespace) -> Tuple[Dict[str, Any], str]:
    """Return (case, schema_reason). The reason is empty when the full check ran."""
    user_input_path = _validate_path_arg(args.user_input, "--user-input")
    brief_path = _validate_path_arg(args.brief, "--brief")
    schema_path = _validate_path_arg(args.brief_schema, "--brief-schema")
    out_path = _validate_path_arg(args.out, "--out")

    user_input = parse_user_input(read_json_file(user_input_path, "user input")[1])

    brief_bytes, brief = read_json_file(brief_path, "brief")
    _, schema = read_json_file(schema_path, "brief schema")
    if not isinstance(schema, (dict, bool)):
        raise CaseError("brief schema must be a JSON object")

    mode, reason = schema_check_mode(schema)
    errors = brief_errors(brief, schema, mode)
    if errors:
        raise CaseError("brief fails the schema check:\n  - " + "\n  - ".join(errors[:20]))

    keyword = brief.get("keyword")
    if not isinstance(keyword, str) or not keyword.strip():
        raise CaseError("brief keyword is missing or empty; refusing to build a case")

    completeness = brief.get("data_completeness")
    if not isinstance(completeness, dict):
        raise CaseError("brief has no data_completeness object")
    if completeness.get("serp") is not True and not args.allow_incomplete:
        raise CaseError("brief has no SERP data (data_completeness.serp is false); "
                        "pass --allow-incomplete to build it anyway")

    missing = brief.get("missing_data")
    if not isinstance(missing, list):
        raise CaseError("brief missing_data must be a list")

    digest = hashlib.sha256(brief_bytes).hexdigest()
    brief_file = args.brief
    user_input["research_brief_path"] = brief_file
    user_input["research_brief_sha256"] = digest

    label = args.label if args.label else out_path.stem
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    case = {
        "_meta": {
            "label": label,
            "created_at": created,
            "brief_file": brief_file,
            "brief_sha256": digest,
            "synthetic": False,
            "brief_schema_check": mode,
            "data_completeness": completeness,
            "missing_data": missing,
        },
        "user_input": user_input,
        "research_brief": brief,
    }
    return case, reason


def run_build(args: argparse.Namespace) -> int:
    out = _validate_path_arg(args.out, "--out")
    if out.is_dir():
        raise CaseError(f"--out path is a directory: {out}")
    if out.exists() and not args.force:
        raise CaseError(f"{out} already exists; pass --force to overwrite it")
    case, reason = build_case(args)
    try:
        serialized = json.dumps(case, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(serialized, encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise CaseError(f"cannot write {out}: {exc}") from exc

    meta = case["_meta"]
    flags = " ".join(f"{k}={str(v).lower()}" for k, v in meta["data_completeness"].items())
    print(f"wrote {out}")
    print(f"  label: {meta['label']}")
    print(f"  brief sha256: {meta['brief_sha256']}")
    print(f"  brief schema check: {meta['brief_schema_check']}"
          + (f" ({reason}; required top-level keys only)" if reason else ""))
    print(f"  data_completeness: {flags}")
    print(f"  missing_data: {len(meta['missing_data'])} item(s)")
    return 0


# ---------------------------------------------------------------- check

def find_brief(brief_file: str) -> Optional[Path]:
    if not isinstance(brief_file, str) or not brief_file.strip() or "\x00" in brief_file:
        return None
    try:
        given = Path(brief_file)
        candidates = [given] if given.is_absolute() else [Path.cwd() / given, WORKSPACE / given]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    except (OSError, ValueError):
        return None
    return None


def inspect_case(case: Any) -> Tuple[List[str], Dict[str, Any]]:
    """Return (errors, info). A case without _meta is legacy, not malformed."""
    errors: List[str] = []
    info: Dict[str, Any] = {"legacy": False, "sha": "not checked (brief not reachable)"}
    if not isinstance(case, dict):
        return ["top level must be a JSON object"], info

    user_input = case.get("user_input")
    research = case.get("research_brief")
    if not isinstance(user_input, dict):
        errors.append("user_input must be an object")
    else:
        errors.extend(user_input_errors(user_input, allow_pointer_fields=True))
    if not isinstance(research, dict):
        errors.append("research_brief must be an object")
    else:
        keyword = research.get("keyword")
        if not isinstance(keyword, str) or not keyword.strip():
            errors.append("research_brief.keyword is missing or empty")
        if not isinstance(research.get("data_completeness"), dict):
            errors.append("research_brief.data_completeness must be an object")
        if not isinstance(research.get("missing_data"), list):
            errors.append("research_brief.missing_data must be a list")

    if "_meta" not in case:
        info["legacy"] = True
        info.update(label=None, synthetic=True,
                    completeness=research.get("data_completeness") if isinstance(research, dict) else None)
        return errors, info

    meta = case["_meta"]
    if not isinstance(meta, dict):
        errors.append("_meta must be an object")
        return errors, info
    for key, kind in META_TYPES.items():
        if key not in meta:
            errors.append(f"_meta is missing '{key}'")
        elif not isinstance(meta[key], kind):
            errors.append(f"_meta.{key} has the wrong type")
    if "brief_schema_check" in meta and meta["brief_schema_check"] not in ("full", "top_level_only"):
        errors.append("_meta.brief_schema_check must be 'full' or 'top_level_only'")
    sha = meta.get("brief_sha256")
    if isinstance(sha, str) and not SHA_RE.fullmatch(sha):
        errors.append("_meta.brief_sha256 is not a 64-character lowercase hex digest")
    if isinstance(user_input, dict):
        if user_input.get("research_brief_sha256") != sha:
            errors.append("user_input.research_brief_sha256 differs from _meta.brief_sha256")
        if user_input.get("research_brief_path") != meta.get("brief_file"):
            errors.append("user_input.research_brief_path differs from _meta.brief_file")
    if isinstance(research, dict):
        if research.get("data_completeness") != meta.get("data_completeness"):
            errors.append("_meta.data_completeness differs from research_brief.data_completeness")
        if research.get("missing_data") != meta.get("missing_data"):
            errors.append("_meta.missing_data differs from research_brief.missing_data")

    info.update(label=meta.get("label"), synthetic=meta.get("synthetic"),
                completeness=meta.get("data_completeness"))
    if not errors and isinstance(meta.get("brief_file"), str) and isinstance(sha, str):
        found = find_brief(meta["brief_file"])
        if found is not None:
            try:
                actual = hashlib.sha256(found.read_bytes()).hexdigest()
            except OSError:
                info["sha"] = "not checked (brief unreadable)"
            else:
                if actual != sha:
                    errors.append("brief file changed since the case was made (sha256 mismatch)")
                else:
                    info["sha"] = "matches brief file"
    return errors, info


def _flags(completeness: Any) -> str:
    if not isinstance(completeness, dict):
        return "unknown"
    return " ".join(f"{k}={str(v).lower()}" for k, v in completeness.items())


def check_case_file(path: Path) -> Tuple[str, str]:
    try:
        case = parse_json_bytes(path.read_bytes(), str(path))
    except (OSError, CaseError) as exc:
        return "MALFORMED", f"MALFORMED {path}: {exc}"
    errors, info = inspect_case(case)
    if errors:
        return "MALFORMED", f"MALFORMED {path}: " + "; ".join(errors)
    if info["legacy"]:
        return "LEGACY", (f"LEGACY    {path}  label=(none) synthetic=true  "
                          f"data_completeness: {_flags(info['completeness'])}  "
                          "(no _meta: treated as synthetic legacy; sha not checked)")
    return "OK", (f"OK        {path}  label={info['label']!r} synthetic={str(info['synthetic']).lower()}  "
                  f"data_completeness: {_flags(info['completeness'])}  sha: {info['sha']}")


def run_check(target: Path) -> int:
    try:
        if target.is_dir():
            files = sorted(p for p in target.iterdir() if p.is_file() and p.suffix == ".json")
        elif target.is_file():
            files = [target]
        else:
            raise CaseError(f"{target} does not exist")
    except (OSError, ValueError) as exc:
        raise CaseError(f"cannot inspect {target}: {exc}") from exc
    if not files:
        print(f"no case files in {target}")
        return 0
    bad = 0
    for path in files:
        if path.name.endswith(".template.json"):
            print(f"SKIP      {path}  (input template, not a case)")
            continue
        status, line = check_case_file(path)
        print(line)
        if status == "MALFORMED":
            bad += 1
    print(f"{bad} malformed case(s)")
    return 1 if bad else 0


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build or check pipeline test cases.")
    parser.add_argument("--user-input", help="user input JSON (raw_brief, first_party_evidence, site_url)")
    parser.add_argument("--brief", help="research brief JSON written by search-silo")
    parser.add_argument("--brief-schema", help="JSON schema the brief is checked against")
    parser.add_argument("--out", help="case file to write, e.g. cases/<name>.json")
    parser.add_argument("--label", default=None, help="label stored in _meta (default: output file stem)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="build even when the brief has no SERP data")
    parser.add_argument("--check", metavar="PATH",
                        help="check every case file in a folder (or one file) and exit")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.check is not None:
            if any(v is not None for v in (args.user_input, args.brief, args.brief_schema, args.out)):
                parser.error("--check cannot be combined with the build options")
            return run_check(_validate_path_arg(args.check, "--check"))
        required = {"--user-input": args.user_input, "--brief": args.brief,
                    "--brief-schema": args.brief_schema, "--out": args.out}
        absent = [name for name, value in required.items() if value is None]
        if absent:
            parser.error("the following are required to build a case: " + ", ".join(absent))
        return run_build(args)
    except CaseError as exc:
        print(f"make_case: refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
