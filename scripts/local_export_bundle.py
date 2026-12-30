#!/usr/bin/env python3
"""Standalone Offline Local Handoff Bundle Packager & Verifier CLI (TASK-255).

Packages local SEO/GEO run artifacts (Search Silo brief JSON, Waterfall article
JSON/MD/HTML, Root SEO audit JSON, and optional `local_doctor` diagnostics
snapshot) into a deterministic, portable offline handoff directory containing:

  1. `bundle_manifest.json` — strict RFC-8259 JSON (`allow_nan=False`) with
     SHA-256 checksums, byte sizes, roles, UTC ISO-8601 timestamp, and
     `zero_gcp: true`.
  2. `HANDOFF_SUMMARY.md` — human-readable operator summary with portable
     relative links (zero `file:///` links) and a SHA-256 checksum table.

Supports `--verify <bundle_dir>` to verify manifest schema, path safety
(zero path traversal / symlink escapes), strict JSON integrity, and SHA-256
checksums of every packaged artifact.

Strictly stdlib-only, zero GCP, zero external network, zero paid APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = "local_handoff_bundle_v1"
MANIFEST_FILENAME = "bundle_manifest.json"
SUMMARY_FILENAME = "HANDOFF_SUMMARY.md"
ARTIFACTS_SUBDIR = "artifacts"

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_FILE_URI_RE = re.compile(r"file:///", re.IGNORECASE)


class BundleError(ValueError):
    """Raised when bundle inputs, paths, or JSON payloads are invalid."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _validate_path_arg(raw: str | Path, label: str) -> Path:
    if isinstance(raw, Path):
        raw_str = str(raw)
    elif isinstance(raw, str):
        raw_str = raw
    else:
        raise BundleError(f"{label} must be a path string.")

    if not raw_str or not raw_str.strip():
        raise BundleError(f"{label} must not be empty.")
    if "\x00" in raw_str or _has_control_or_null(raw_str):
        raise BundleError(f"{label} contains forbidden null or control characters.")
    try:
        return Path(raw_str).expanduser().resolve()
    except (OSError, ValueError) as exc:
        raise BundleError(f"Invalid {label}: {exc}") from exc


def _validate_relative_bundle_path(rel_path: Any, bundle_root: Path) -> Path:
    """Resolve a manifest relative path strictly inside `bundle_root` (no traversal/escapes)."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise BundleError("Manifest artifact relative_path must be a non-empty string.")
    if "\x00" in rel_path or _has_control_or_null(rel_path):
        raise BundleError(f"Manifest relative_path contains control/null characters: {rel_path!r}")
    if "\\" in rel_path:
        raise BundleError(f"Manifest relative_path must use POSIX '/' separators: {rel_path!r}")
    if rel_path.startswith("/") or PureWindowsPath(rel_path).drive:
        raise BundleError(f"Manifest relative_path must be relative, not absolute: {rel_path!r}")

    posix = PurePosixPath(rel_path)
    parts = posix.parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise BundleError(f"Manifest relative_path contains forbidden traversal segment: {rel_path!r}")

    resolved_root = bundle_root.resolve()
    candidate = resolved_root.joinpath(*parts)
    if candidate.is_symlink():
        raise BundleError(f"Symlink artifact not permitted inside bundle: {rel_path!r}")
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise BundleError(f"Could not resolve bundle artifact path {rel_path!r}: {exc}") from exc

    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise BundleError(f"Manifest relative_path escapes bundle directory: {rel_path!r}") from exc

    return resolved


def _safe_filename(name: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", name.strip()).strip("._")
    if not cleaned:
        return "artifact.dat"
    return cleaned[:120]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _read_strict_json(path: Path, label: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BundleError(f"Failed to read {label} ({path.name}): {exc}") from exc
    try:
        return json.loads(text, parse_constant=_reject_non_finite_constant)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise BundleError(f"Invalid strict RFC-8259 JSON in {label} ({path.name}): {exc}") from exc


def _summarize_artifact(path: Path, role: str) -> tuple[str, dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        parsed = _read_strict_json(path, f"{role} JSON")
        summary: dict[str, Any] = {"json_type": type(parsed).__name__}
        if isinstance(parsed, dict):
            summary["top_level_keys"] = len(parsed)
            for key in ("status", "ok", "schema_version", "tool", "domain", "own_domain", "keyword"):
                val = parsed.get(key)
                if isinstance(val, (str, bool, int)):
                    summary[key] = val
        elif isinstance(parsed, list):
            summary["item_count"] = len(parsed)
        return "json", summary

    if suffix in (".md", ".markdown", ".txt", ".html", ".htm", ".xml", ".csv", ".yaml", ".yml"):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise BundleError(f"Failed to read UTF-8 text artifact {path.name}: {exc}") from exc
        if "\x00" in text:
            raise BundleError(f"Text artifact {path.name} contains null bytes.")
        return suffix.lstrip("."), {
            "line_count": len(text.splitlines()),
            "word_count": len(text.split()),
        }

    return "binary", {}


def _capture_local_doctor_snapshot() -> dict[str, Any]:
    """Run scripts/local_doctor.py in-process (zero GCP / zero network)."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import local_doctor  # type: ignore[import-not-found]

    return local_doctor.run_doctor(repo_root=REPO_ROOT)


def _render_handoff_summary(manifest: dict[str, Any]) -> str:
    lines: list[str] = [
        f"# Local Handoff Bundle — {manifest['bundle_name']}",
        "",
        f"- **Schema Version:** `{manifest['schema_version']}`",
        f"- **Created (UTC):** `{manifest['created_at_utc']}`",
        f"- **Zero GCP / Zero Network / Zero Paid APIs:** `{manifest['zero_gcp']}` / `{manifest['zero_network']}` / `{manifest['zero_paid_apis']}`",
        f"- **Artifacts:** `{manifest['artifact_count']}` (`{manifest['total_bytes']}` bytes total)",
        f"- **Manifest:** [`{MANIFEST_FILENAME}`]({MANIFEST_FILENAME})",
        "",
        "## Packaged Artifacts & SHA-256 Checksums",
        "",
        "| Role | Artifact | Kind | Bytes | SHA-256 |",
        "|---|---|---|---:|---|",
    ]
    for item in manifest["artifacts"]:
        rel = item["relative_path"]
        lines.append(
            f"| `{item['role']}` | [`{rel}`]({rel}) | `{item['content_kind']}` "
            f"| {item['size_bytes']} | `{item['sha256']}` |"
        )
    lines.extend(
        [
            "",
            "## Offline Integrity Verification",
            "",
            "```bash",
            "python scripts/local_export_bundle.py --verify . --json",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def package_handoff_bundle(
    *,
    output_dir: str | Path,
    brief_path: str | Path | None = None,
    article_path: str | Path | None = None,
    audit_path: str | Path | None = None,
    doctor_path: str | Path | None = None,
    include_doctor: bool = False,
    extra_paths: Sequence[str | Path] = (),
    bundle_name: str = "",
) -> dict[str, Any]:
    """Package validated local run artifacts into a checksummed offline handoff bundle."""
    out_dir = _validate_path_arg(output_dir, "output_dir")
    if out_dir.exists() and not out_dir.is_dir():
        raise BundleError(f"output_dir exists and is not a directory: {out_dir}")

    inputs: list[tuple[str, Path]] = []
    for role, raw in (
        ("brief", brief_path),
        ("article", article_path),
        ("audit", audit_path),
        ("doctor", doctor_path),
    ):
        if raw is not None:
            resolved = _validate_path_arg(raw, f"--{role}")
            if not resolved.is_file():
                raise BundleError(f"--{role} file not found: {resolved}")
            inputs.append((role, resolved))

    for idx, raw_extra in enumerate(extra_paths):
        resolved = _validate_path_arg(raw_extra, f"--extra[{idx}]")
        if not resolved.is_file():
            raise BundleError(f"--extra file not found: {resolved}")
        inputs.append(("extra", resolved))

    if not inputs and not include_doctor:
        raise BundleError(
            "At least one artifact input (--brief, --article, --audit, --doctor, --include-doctor, or --extra) is required."
        )

    # Validate all input artifacts BEFORE writing anything to output_dir.
    validated_entries: list[tuple[str, Path, str, dict[str, Any]]] = []
    for role, src_path in inputs:
        kind, summary = _summarize_artifact(src_path, role)
        validated_entries.append((role, src_path, kind, summary))

    doctor_payload: dict[str, Any] | None = None
    if include_doctor:
        doctor_payload = _capture_local_doctor_snapshot()
        # Validate strict RFC-8259 serializability before creating files.
        json.dumps(doctor_payload, indent=2, ensure_ascii=False, allow_nan=False)

    artifacts_dir = out_dir / ARTIFACTS_SUBDIR
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    used_names: set[str] = set()
    manifest_artifacts: list[dict[str, Any]] = []

    def _allocate_dest(role: str, source_name: str) -> tuple[str, Path]:
        base_safe = _safe_filename(source_name)
        candidate_name = f"{role}__{base_safe}"
        if candidate_name in used_names:
            stem = Path(base_safe).stem
            suffix = Path(base_safe).suffix
            counter = 2
            while f"{role}__{stem}_{counter}{suffix}" in used_names:
                counter += 1
            candidate_name = f"{role}__{stem}_{counter}{suffix}"
        used_names.add(candidate_name)
        rel_posix = f"{ARTIFACTS_SUBDIR}/{candidate_name}"
        dest = _validate_relative_bundle_path(rel_posix, out_dir)
        return rel_posix, dest

    for role, src_path, kind, summary in validated_entries:
        rel_posix, dest_path = _allocate_dest(role, src_path.name)
        if src_path.resolve() != dest_path.resolve():
            shutil.copyfile(src_path, dest_path)
        size_bytes = dest_path.stat().st_size
        checksum = _sha256_file(dest_path)
        manifest_artifacts.append(
            {
                "role": role,
                "relative_path": rel_posix,
                "source_filename": src_path.name,
                "size_bytes": size_bytes,
                "sha256": checksum,
                "content_kind": kind,
                "summary": summary,
            }
        )

    if doctor_payload is not None:
        rel_posix, dest_path = _allocate_dest("doctor", "local_doctor_snapshot.json")
        raw_doc = json.dumps(doctor_payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        dest_path.write_text(raw_doc, encoding="utf-8")
        size_bytes = dest_path.stat().st_size
        checksum = _sha256_file(dest_path)
        manifest_artifacts.append(
            {
                "role": "doctor",
                "relative_path": rel_posix,
                "source_filename": "local_doctor_snapshot.json",
                "size_bytes": size_bytes,
                "sha256": checksum,
                "content_kind": "json",
                "summary": {
                    "json_type": "dict",
                    "tool": str(doctor_payload.get("tool", "local_doctor")),
                    "ok": bool(doctor_payload.get("ok")),
                },
            }
        )

    manifest_artifacts.sort(key=lambda item: (item["role"], item["relative_path"]))
    total_bytes = sum(int(item["size_bytes"]) for item in manifest_artifacts)
    display_name = bundle_name.strip() if isinstance(bundle_name, str) and bundle_name.strip() else out_dir.name

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": "local_export_bundle",
        "bundle_name": display_name,
        "created_at_utc": _utc_now_iso(),
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "artifact_count": len(manifest_artifacts),
        "total_bytes": total_bytes,
        "artifacts": manifest_artifacts,
    }

    manifest_path = out_dir / MANIFEST_FILENAME
    summary_path = out_dir / SUMMARY_FILENAME
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    summary_path.write_text(_render_handoff_summary(manifest), encoding="utf-8")

    return {
        "tool": "local_export_bundle",
        "mode": "package",
        "status": "ok",
        "ok": True,
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "bundle_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "summary_path": str(summary_path),
        "artifact_count": len(manifest_artifacts),
        "total_bytes": total_bytes,
        "manifest": manifest,
    }


def verify_handoff_bundle(bundle_dir: str | Path) -> dict[str, Any]:
    """Verify manifest integrity, path safety, and SHA-256 checksums for an existing bundle."""
    root = _validate_path_arg(bundle_dir, "bundle_dir")
    errors: list[str] = []
    missing_files: list[str] = []
    checksum_mismatches: list[dict[str, Any]] = []
    path_violations: list[str] = []
    file_results: list[dict[str, Any]] = []

    if not root.exists() or not root.is_dir():
        raise BundleError(f"Bundle directory not found: {root}")

    manifest_path = root / MANIFEST_FILENAME
    summary_path = root / SUMMARY_FILENAME

    if not manifest_path.is_file():
        errors.append(f"Missing {MANIFEST_FILENAME}")
        return {
            "tool": "local_export_bundle",
            "mode": "verify",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "zero_network": True,
            "zero_paid_apis": True,
            "bundle_dir": str(root),
            "verified_count": 0,
            "failed_count": 1,
            "missing_files": [MANIFEST_FILENAME],
            "checksum_mismatches": [],
            "path_violations": [],
            "errors": errors,
            "files": [],
        }

    try:
        manifest = _read_strict_json(manifest_path, MANIFEST_FILENAME)
    except BundleError as exc:
        errors.append(str(exc))
        manifest = None

    if not isinstance(manifest, dict):
        if not errors:
            errors.append(f"{MANIFEST_FILENAME} root must be a JSON object.")
        return {
            "tool": "local_export_bundle",
            "mode": "verify",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "zero_network": True,
            "zero_paid_apis": True,
            "bundle_dir": str(root),
            "verified_count": 0,
            "failed_count": 1,
            "missing_files": [],
            "checksum_mismatches": [],
            "path_violations": [],
            "errors": errors,
            "files": [],
        }

    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"Unsupported schema_version: {manifest.get('schema_version')!r} (expected {SCHEMA_VERSION!r})."
        )
    if manifest.get("zero_gcp") is not True:
        errors.append("Manifest must declare zero_gcp=true.")

    if not summary_path.is_file():
        missing_files.append(SUMMARY_FILENAME)
        errors.append(f"Missing {SUMMARY_FILENAME}")
    else:
        summary_text = summary_path.read_text(encoding="utf-8", errors="replace")
        if _FILE_URI_RE.search(summary_text):
            errors.append(f"{SUMMARY_FILENAME} contains non-portable file:/// link.")

    raw_artifacts = manifest.get("artifacts")
    if not isinstance(raw_artifacts, list) or len(raw_artifacts) == 0:
        errors.append("Manifest 'artifacts' must be a non-empty list.")
        raw_artifacts = []

    verified_count = 0
    failed_count = 0

    for idx, entry in enumerate(raw_artifacts):
        if not isinstance(entry, dict):
            failed_count += 1
            errors.append(f"Manifest artifacts[{idx}] must be an object.")
            continue

        rel_path = entry.get("relative_path")
        expected_sha = entry.get("sha256")
        expected_size = entry.get("size_bytes")

        try:
            resolved = _validate_relative_bundle_path(rel_path, root)
        except BundleError as exc:
            failed_count += 1
            path_violations.append(str(rel_path))
            errors.append(str(exc))
            continue

        if not isinstance(expected_sha, str) or not _SHA256_HEX_RE.match(expected_sha):
            failed_count += 1
            errors.append(f"Invalid sha256 digest format for {rel_path!r}.")
            continue

        if not resolved.is_file():
            failed_count += 1
            missing_files.append(str(rel_path))
            errors.append(f"Missing artifact file: {rel_path}")
            continue

        actual_size = resolved.stat().st_size
        actual_sha = _sha256_file(resolved)
        size_ok = isinstance(expected_size, int) and not isinstance(expected_size, bool) and actual_size == expected_size
        sha_ok = actual_sha == expected_sha

        json_ok = True
        if resolved.suffix.lower() == ".json":
            try:
                _read_strict_json(resolved, str(rel_path))
            except BundleError as exc:
                json_ok = False
                errors.append(str(exc))

        if size_ok and sha_ok and json_ok:
            verified_count += 1
            file_results.append(
                {
                    "relative_path": rel_path,
                    "ok": True,
                    "size_bytes": actual_size,
                    "sha256": actual_sha,
                }
            )
        else:
            failed_count += 1
            if not sha_ok or not size_ok:
                mismatch = {
                    "relative_path": rel_path,
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                    "expected_size_bytes": expected_size,
                    "actual_size_bytes": actual_size,
                }
                checksum_mismatches.append(mismatch)
                errors.append(
                    f"Integrity mismatch for {rel_path}: sha_ok={sha_ok}, size_ok={size_ok}"
                )
            file_results.append(
                {
                    "relative_path": rel_path,
                    "ok": False,
                    "size_bytes": actual_size,
                    "sha256": actual_sha,
                }
            )

    if isinstance(manifest.get("artifact_count"), int) and manifest["artifact_count"] != len(raw_artifacts):
        errors.append(
            f"Manifest artifact_count ({manifest['artifact_count']}) does not match artifacts list length ({len(raw_artifacts)})."
        )

    ok = len(errors) == 0 and failed_count == 0 and verified_count > 0
    return {
        "tool": "local_export_bundle",
        "mode": "verify",
        "status": "ok" if ok else "error",
        "ok": ok,
        "zero_gcp": True,
        "zero_network": True,
        "zero_paid_apis": True,
        "bundle_dir": str(root),
        "verified_count": verified_count,
        "failed_count": failed_count,
        "missing_files": missing_files,
        "checksum_mismatches": checksum_mismatches,
        "path_violations": path_violations,
        "errors": errors,
        "files": file_results,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_export_bundle.py",
        description="Standalone offline local handoff bundle packager & SHA-256 verifier (zero GCP).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Destination directory for the packaged handoff bundle.",
    )
    parser.add_argument(
        "--brief",
        default=None,
        help="Path to Search Silo brief JSON artifact.",
    )
    parser.add_argument(
        "--article",
        default=None,
        help="Path to Waterfall article JSON/MD/HTML artifact.",
    )
    parser.add_argument(
        "--audit",
        default=None,
        help="Path to Root SEO/GEO audit JSON artifact.",
    )
    parser.add_argument(
        "--doctor",
        default=None,
        help="Optional path to an existing local_doctor JSON snapshot.",
    )
    parser.add_argument(
        "--include-doctor",
        action="store_true",
        help="Capture and include a fresh offline local_doctor snapshot in the bundle.",
    )
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        help="Repeatable path to additional local artifact files.",
    )
    parser.add_argument(
        "--name",
        default="",
        help="Optional human-readable bundle display name.",
    )
    parser.add_argument(
        "--verify",
        default=None,
        metavar="BUNDLE_DIR",
        help="Verify manifest schema, path safety, and SHA-256 checksums of an existing bundle directory.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit strict RFC-8259 JSON output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.verify is not None:
            if args.output_dir or args.brief or args.article or args.audit or args.doctor or args.include_doctor or args.extra:
                raise BundleError("--verify cannot be combined with packaging flags.")
            report = verify_handoff_bundle(args.verify)
            if args.json_output:
                print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
            else:
                state = "VERIFIED" if report["ok"] else "FAILED"
                print(
                    f"[local-export-bundle] {state}: {report['verified_count']} verified, "
                    f"{report['failed_count']} failed ({report['bundle_dir']})"
                )
                for err in report["errors"]:
                    print(f"  - {err}")
            return 0 if report["ok"] else 1

        if not args.output_dir:
            raise BundleError("--output-dir is required unless --verify <bundle_dir> is used.")

        report = package_handoff_bundle(
            output_dir=args.output_dir,
            brief_path=args.brief,
            article_path=args.article,
            audit_path=args.audit,
            doctor_path=args.doctor,
            include_doctor=bool(args.include_doctor),
            extra_paths=args.extra,
            bundle_name=args.name,
        )
        if args.json_output:
            print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
        else:
            print(
                f"[local-export-bundle] PACKAGED {report['artifact_count']} artifacts "
                f"({report['total_bytes']} bytes) -> {report['bundle_dir']}"
            )
            print(f"  manifest: {report['manifest_path']}")
            print(f"  summary : {report['summary_path']}")
        return 0
    except BundleError as exc:
        err_payload = {
            "tool": "local_export_bundle",
            "status": "error",
            "ok": False,
            "zero_gcp": True,
            "zero_network": True,
            "zero_paid_apis": True,
            "error": str(exc),
        }
        if args.json_output:
            print(json.dumps(err_payload, indent=2, ensure_ascii=False, allow_nan=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
