#!/usr/bin/env python3
"""
Thread-safe, atomic local filesystem state, checkpoint, and artifact store
for Enterprise Waterfall v2 (`LocalStateStore`).

Replaces GCS object/checkpoint/ledger/deliverable persistence when running
100% locally on a workstation with zero GCP/GCS spend while preserving GCS
compare-and-swap (CAS) `generation` semantics.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATE_DIR = APP_ROOT / "data" / "local_state"
DEFAULT_BUCKET = "local-waterfall-assets"


class LocalStateError(RuntimeError):
    """Base error for LocalStateStore failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        is_offline_metadata: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.is_offline_metadata = is_offline_metadata


class LocalStateReadError(LocalStateError):
    """Raised when a local state object cannot be read or decoded."""


class GenerationConflictError(LocalStateError):
    """Raised when an optimistic-concurrency CAS write fails (HTTP 412 equivalent)."""

    def __init__(
        self,
        message: str,
        *,
        expected_generation: int,
        actual_generation: int,
    ) -> None:
        super().__init__(message, status_code=412)
        self.expected_generation = expected_generation
        self.actual_generation = actual_generation


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token!r}")


def _has_control_or_null(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _normalize_site_url_and_domain(site_url: str) -> tuple[str, str]:
    """Normalize a site URL or bare domain into `(canonical_site_url, domain)` offline."""
    if not isinstance(site_url, str):
        raise ValueError("site_url must be a string.")
    raw = site_url.strip()
    if not raw:
        raise ValueError("site_url must not be empty.")
    if "\x00" in raw or _has_control_or_null(raw):
        raise ValueError("site_url contains forbidden null or control characters.")

    has_scheme = "://" in raw
    candidate = raw if has_scheme else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Malformed site_url {raw!r}: {exc}") from exc

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported site_url scheme {scheme!r}; expected 'http' or 'https'.")
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname or any(ch.isspace() for ch in hostname):
        raise ValueError(f"site_url is missing a valid hostname: {raw!r}")

    domain = hostname[4:] if hostname.startswith("www.") and len(hostname) > 4 else hostname
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None:
        default_port = 443 if scheme == "https" else 80
        if port != default_port:
            netloc = f"{netloc}:{port}"
    path = parsed.path or ""
    if path == "/":
        path = ""
    canonical_url = f"{scheme}://{netloc}{path}"
    return canonical_url, domain


def _compute_evidence_fingerprint(item_type: str, statement: str, source: str) -> str:
    payload = json.dumps(
        [item_type, statement, source],
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _normalize_evidence_item(raw_item: Any) -> dict[str, Any] | None:
    """Normalize an evidence item dict/string into a canonical vault record."""
    if isinstance(raw_item, str):
        stmt = raw_item.strip()
        if not stmt:
            return None
        if "\x00" in stmt:
            raise ValueError("Evidence statement must not contain null bytes.")
        item_type = "other"
        source = ""
        verified = False
        origin = "manual"
    elif isinstance(raw_item, dict):
        raw_stmt = raw_item.get("statement")
        if raw_stmt is None:
            raw_stmt = raw_item.get("claim")
        if raw_stmt is None:
            raw_stmt = raw_item.get("fact")
        if raw_stmt is None:
            raw_stmt = raw_item.get("text")
        stmt = str(raw_stmt or "").strip()
        if not stmt:
            return None
        item_type = str(raw_item.get("type") or raw_item.get("category") or "other").strip().lower() or "other"
        source = str(raw_item.get("source") or raw_item.get("url") or raw_item.get("citation") or "").strip()
        verified = bool(raw_item.get("verified", False))
        origin = str(raw_item.get("origin") or "manual").strip().lower() or "manual"
        for field_name, val in (("type", item_type), ("statement", stmt), ("source", source), ("origin", origin)):
            if "\x00" in val:
                raise ValueError(f"Evidence field {field_name!r} must not contain null bytes.")
    else:
        raise ValueError(f"Evidence item must be a dict or string, got {type(raw_item).__name__}.")

    fingerprint = _compute_evidence_fingerprint(item_type, stmt, source)
    return {
        "fingerprint": fingerprint,
        "type": item_type,
        "statement": stmt,
        "source": source,
        "verified": verified,
        "origin": origin,
    }


def _sanitize_segment(raw: str, fallback: str = "default") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._\-]+", "_", str(raw or "").strip())
    cleaned = cleaned.strip("._-")
    if not cleaned or cleaned in (".", ".."):
        return fallback
    return cleaned[:120]


_CONTENT_TYPES_BY_EXT: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".markdown": "text/markdown; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _guess_content_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in _CONTENT_TYPES_BY_EXT:
        return _CONTENT_TYPES_BY_EXT[ext]
    guessed, _enc = mimetypes.guess_type(filename)
    if guessed:
        if guessed.startswith("text/") and "charset=" not in guessed:
            return f"{guessed}; charset=utf-8"
        return guessed
    return "application/octet-stream"


def _normalize_rel_path(obj_name: str, *, strict: bool = False) -> tuple[str, list[str]]:
    """Normalize an object key into safe relative path parts (preventing traversal)."""
    if not isinstance(obj_name, str):
        raise ValueError("Object name must be a string.")
    if "\x00" in obj_name:
        raise ValueError("Null byte is not allowed in object name.")
    raw_in = obj_name.strip()
    if not raw_in:
        raise ValueError("Object name must be non-empty.")
    if re.match(r"^[A-Za-z]:", raw_in):
        raise ValueError(f"Absolute drive path is not allowed in object name: {obj_name!r}")
    if strict:
        if "\\" in raw_in:
            raise ValueError(f"Backslash is not allowed in artifact path: {obj_name!r}")
        if raw_in.startswith("/") or Path(raw_in).is_absolute():
            raise ValueError(f"Absolute path is not allowed in artifact path: {obj_name!r}")
        if re.search(r"[\x00-\x1f]", raw_in):
            raise ValueError(f"Control characters are not allowed in artifact path: {obj_name!r}")
    raw = raw_in.replace("\\", "/").strip("/")
    if not raw:
        raise ValueError("Object name must be non-empty.")
    parts: list[str] = []
    for seg in raw.split("/"):
        if not seg:
            if strict:
                raise ValueError(f"Empty path segment is not allowed in artifact path: {obj_name!r}")
            continue
        if seg == ".":
            if strict:
                raise ValueError(f"Dot segment is not allowed in artifact path: {obj_name!r}")
            continue
        if seg == "..":
            raise ValueError(f"Path traversal is not allowed in object name: {obj_name!r}")
        if strict and re.search(r'[<>:"|?*\x00-\x1f]', seg):
            raise ValueError(f"Invalid characters in artifact path segment {seg!r}: {obj_name!r}")
        safe = re.sub(r'[<>:"|?*\x00-\x1f]+', "_", seg)
        if not safe or safe in (".", ".."):
            raise ValueError(f"Invalid path segment {seg!r} in object name: {obj_name!r}")
        parts.append(safe)
    if not parts:
        raise ValueError(f"Object name resolved to empty path: {obj_name!r}")
    return "/".join(parts), parts


def _atomic_write_bytes(target_path: Path, payload: bytes) -> None:
    """Atomically write bytes to `target_path` via same-directory temp file + `os.replace`."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    do_fsync = os.getenv("WATERFALL_LOCAL_STATE_FSYNC", "").strip().lower() in ("1", "true", "yes") or (
        os.name != "nt" and os.getenv("WATERFALL_LOCAL_STATE_FSYNC", "").strip().lower() not in ("0", "false", "no")
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            if do_fsync:
                os.fsync(handle.fileno())
        for attempt in range(6):
            try:
                os.replace(tmp_name, target_path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.01 * (attempt + 1))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _bundle_files_from_compiled(compiled: dict[str, Any]) -> list[tuple[str, bytes, str]]:
    """Build standard deliverable files from a compiled deliverable dictionary."""
    files: list[tuple[str, bytes, str]] = []
    if "masterpiece_page_md" in compiled:
        files.append(
            (
                "masterpiece_page.md",
                str(compiled["masterpiece_page_md"] or "").encode("utf-8"),
                "text/markdown; charset=utf-8",
            )
        )
    if "masterpiece_page_ssr_html" in compiled:
        files.append(
            (
                "masterpiece_page.html",
                str(compiled["masterpiece_page_ssr_html"] or "").encode("utf-8"),
                "text/html; charset=utf-8",
            )
        )
    if "media_and_voice_production_pack" in compiled:
        files.append(
            (
                "media_and_voice_production_pack.json",
                json.dumps(compiled["media_and_voice_production_pack"], ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
        )
    if "agentic_commerce_and_paid_pack" in compiled:
        files.append(
            (
                "agentic_commerce_and_paid_pack.json",
                json.dumps(compiled["agentic_commerce_and_paid_pack"], ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
        )
    if files:
        summary_obj = compiled.get("summary") if isinstance(compiled.get("summary"), dict) else {}
        manifest = {
            "saved_at": _utc_now_iso(),
            "summary": summary_obj,
            "files": [
                {
                    "name": name,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "content_type": ct,
                }
                for name, raw, ct in files
            ],
        }
        files.append(
            (
                "deliverable_manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
        )
    return files


class LocalStateStore:
    """
    Thread-safe, atomic local filesystem state/checkpoint/artifact store.

    Directory layout under `root_dir`:
      - `objects/<bucket>/<object_path>`: stored binary/JSON objects
      - `meta/<bucket>/<object_path>.meta.json`: generation + metadata sidecars
      - `output/<job_id>/...`: published deliverable bundles
    """

    def __init__(self, root_dir: str | os.PathLike[str] | None = None) -> None:
        if root_dir is not None and str(root_dir).strip():
            resolved = Path(root_dir).expanduser().resolve()
        else:
            env_dir = os.getenv("WATERFALL_LOCAL_STATE_DIR", "").strip()
            resolved = Path(env_dir).expanduser().resolve() if env_dir else DEFAULT_STATE_DIR.resolve()
        self.root_dir: Path = resolved
        self.objects_dir: Path = self.root_dir / "objects"
        self.meta_dir: Path = self.root_dir / "meta"
        self.output_dir: Path = self.root_dir / "output"
        self.evidence_db_path: Path = self.root_dir / "evidence_vault.sqlite3"
        self._evidence_db_initialized: bool = False
        self._lock = threading.RLock()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.objects_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_object_paths(self, bucket: str, obj_name: str) -> tuple[str, str, Path, Path]:
        safe_bucket = _sanitize_segment(bucket or DEFAULT_BUCKET, fallback=DEFAULT_BUCKET)
        norm_key, parts = _normalize_rel_path(obj_name)
        obj_path = self.objects_dir.joinpath(safe_bucket, *parts)
        meta_path = self.meta_dir.joinpath(safe_bucket, *parts[:-1], f"{parts[-1]}.meta.json")
        # Defense-in-depth containment verification
        obj_resolved = obj_path.resolve()
        meta_resolved = meta_path.resolve()
        if self.objects_dir not in obj_resolved.parents:
            raise ValueError(f"Resolved object path escapes store root: {obj_name!r}")
        if self.meta_dir not in meta_resolved.parents:
            raise ValueError(f"Resolved metadata path escapes store root: {obj_name!r}")
        return safe_bucket, norm_key, obj_resolved, meta_resolved

    def _read_generation_unlocked(self, obj_path: Path, meta_path: Path) -> int:
        if not obj_path.exists():
            return 0
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                gen = int(meta.get("generation", 1))
                return max(1, gen)
            except Exception:
                return 1
        return 1

    def _write_object_unlocked(
        self,
        *,
        bucket: str,
        obj_name: str,
        payload: bytes,
        content_type: str = "application/octet-stream",
        if_generation_match: int | str | None = None,
    ) -> dict[str, Any]:
        safe_bucket, norm_key, obj_path, meta_path = self._resolve_object_paths(bucket, obj_name)
        current_gen = self._read_generation_unlocked(obj_path, meta_path)
        if if_generation_match is not None:
            expected_gen = int(if_generation_match)
            if expected_gen != current_gen:
                raise GenerationConflictError(
                    f"Generation mismatch for {safe_bucket}/{norm_key}: "
                    f"expected {expected_gen}, actual {current_gen}",
                    expected_generation=expected_gen,
                    actual_generation=current_gen,
                )
        new_gen = current_gen + 1
        sha256_hex = hashlib.sha256(payload).hexdigest()
        meta_doc = {
            "bucket": safe_bucket,
            "object": norm_key,
            "generation": new_gen,
            "bytes": len(payload),
            "sha256": sha256_hex,
            "content_type": content_type,
            "updated_at": _utc_now_iso(),
        }
        _atomic_write_bytes(obj_path, payload)
        _atomic_write_bytes(
            meta_path,
            json.dumps(meta_doc, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"),
        )
        return {
            **meta_doc,
            "local_path": str(obj_path),
            "gs_uri": f"gs://{safe_bucket}/{norm_key}",
        }

    # ------------------------------------------------------------------
    # High-level checkpoint API (optimistic concurrency with generation)
    # ------------------------------------------------------------------
    def save_checkpoint(
        self,
        key: str,
        data: Any,
        *,
        expected_generation: int | None = None,
        bucket: str = DEFAULT_BUCKET,
    ) -> dict[str, Any]:
        """Atomically save a JSON checkpoint with optional CAS `expected_generation`."""
        raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        with self._lock:
            written = self._write_object_unlocked(
                bucket=bucket,
                obj_name=key,
                payload=raw,
                content_type="application/json; charset=utf-8",
                if_generation_match=expected_generation,
            )
        return {"status": "saved", **written}

    def load_checkpoint(
        self,
        key: str,
        *,
        bucket: str = DEFAULT_BUCKET,
    ) -> tuple[Any | None, int]:
        """Load a JSON checkpoint and return `(data_or_none, generation)` (`0` when absent)."""
        meta: dict[str, Any] = {}
        parsed = self.read_json(bucket, key, meta_out=meta)
        return parsed, int(meta.get("generation", 0))

    # ------------------------------------------------------------------
    # GCS-compatible JSON/bytes API for seamless server wiring
    # ------------------------------------------------------------------
    def read_json(
        self,
        bucket: str,
        obj_name: str,
        timeout: float = 5.0,
        *,
        meta_out: dict[str, Any] | None = None,
        error_cls: type[Exception] = LocalStateReadError,
    ) -> Any | None:
        """
        Read a JSON object with GCS-compatible semantics:
        - Returns `None` cleanly when missing (`meta_out = {"not_found": True, "generation": 0}`).
        - Raises `error_cls` on corrupt JSON or I/O failure.
        """
        _ = timeout
        with self._lock:
            try:
                _safe_bucket, _norm_key, obj_path, meta_path = self._resolve_object_paths(bucket, obj_name)
            except ValueError as exc:
                raise error_cls(f"Invalid local state key {bucket}/{obj_name}: {exc}") from exc

            if not obj_path.exists():
                if meta_out is not None:
                    meta_out["not_found"] = True
                    meta_out["generation"] = 0
                return None

            gen = self._read_generation_unlocked(obj_path, meta_path)
            try:
                raw_bytes = obj_path.read_bytes()
            except OSError as exc:
                raise error_cls(f"Local state read failed for {obj_path}: {exc}") from exc

            try:
                parsed = json.loads(raw_bytes.decode("utf-8"))
            except Exception as exc:
                raise error_cls(
                    f"Local state invalid JSON in {bucket}/{obj_name}: {type(exc).__name__}: {exc}"
                ) from exc

            if meta_out is not None:
                meta_out["not_found"] = False
                meta_out["generation"] = gen
                meta_out["local_path"] = str(obj_path)
            return parsed

    def read_json_with_generation(
        self,
        bucket: str,
        obj_name: str,
        timeout: float = 5.0,
        *,
        error_cls: type[Exception] = LocalStateReadError,
    ) -> tuple[Any | None, int]:
        meta: dict[str, Any] = {}
        parsed = self.read_json(bucket, obj_name, timeout=timeout, meta_out=meta, error_cls=error_cls)
        return parsed, int(meta.get("generation", 0))

    def upload_bytes(
        self,
        objects: list[tuple[str, bytes, str]],
        bucket_name: str | None = None,
        prefix: str | None = None,
        dry_run: bool | None = None,
        if_generation_match: int | str | None = None,
    ) -> dict[str, Any]:
        """
        GCS-compatible `upload_bytes_to_gcs` drop-in writing atomically to local disk
        with `if_generation_match` CAS precondition enforcement (HTTP 412 parity).
        """
        bucket = _sanitize_segment(bucket_name or DEFAULT_BUCKET, fallback=DEFAULT_BUCKET)
        pfx = (prefix or "").strip("/")
        plan = [
            {
                "object": f"{pfx}/{name}" if pfx else name,
                "gs_uri": f"gs://{bucket}/{pfx + '/' if pfx else ''}{name}",
                "bytes": len(payload),
                "content_type": ct,
            }
            for name, payload, ct in objects
        ]
        if dry_run is None:
            dry_run = os.getenv("GCS_UPLOAD_DRY_RUN", "").strip().lower() in ("1", "true", "yes")
        if dry_run:
            return {
                "status": "dry_run",
                "reason": "GCS_UPLOAD_DRY_RUN requested",
                "source": "local_state_store",
                "bucket": bucket,
                "prefix": pfx,
                "objects": plan,
            }

        results: list[dict[str, Any]] = []
        with self._lock:
            for (_name, payload, ct), meta in zip(objects, plan):
                try:
                    written = self._write_object_unlocked(
                        bucket=bucket,
                        obj_name=meta["object"],
                        payload=payload,
                        content_type=ct,
                        if_generation_match=if_generation_match,
                    )
                    results.append(
                        {
                            **meta,
                            "status": "uploaded",
                            "http_status": 200,
                            "generation": written["generation"],
                            "local_path": written["local_path"],
                            "sha256": written["sha256"],
                        }
                    )
                except GenerationConflictError as exc:
                    results.append(
                        {
                            **meta,
                            "status": "error",
                            "http_status": 412,
                            "precondition_failed": True,
                            "error": str(exc),
                            "expected_generation": exc.expected_generation,
                            "actual_generation": exc.actual_generation,
                        }
                    )
                except Exception as exc:
                    results.append(
                        {
                            **meta,
                            "status": "error",
                            "http_status": 500,
                            "precondition_failed": False,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )

        ok = all(r["status"] == "uploaded" for r in results)
        precond_failed = any(bool(r.get("precondition_failed")) for r in results)
        return {
            "status": "uploaded" if ok else "partial_failure",
            "precondition_failed": precond_failed,
            "source": "local_state_store",
            "bucket": bucket,
            "prefix": pfx,
            "objects": results,
        }

    def upload_deliverable_bundle(
        self,
        compiled: dict[str, Any],
        bucket_name: str | None = None,
        prefix: str | None = None,
        dry_run: bool | None = None,
    ) -> dict[str, Any]:
        """GCS-compatible `upload_deliverable_bundle_to_gcs` drop-in."""
        summary = compiled.get("summary") if isinstance(compiled.get("summary"), dict) else {}
        if prefix is None:
            ct_slug = _sanitize_segment(str(summary.get("content_type") or "page"), fallback="page")
            page_slug = _sanitize_segment(str(summary.get("slug") or "page"), fallback="page")
            pfx = f"masterpiece/{ct_slug}/{page_slug}"
        else:
            pfx = str(prefix).strip("/")
        files = _bundle_files_from_compiled(compiled)
        return self.upload_bytes(files, bucket_name=bucket_name, prefix=pfx, dry_run=dry_run)

    # ------------------------------------------------------------------
    # Published deliverables (`output/<job_id>/...`)
    # ------------------------------------------------------------------
    def save_published_deliverables(
        self,
        job_id: str,
        deliverables: dict[str, Any],
        *,
        summary: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Atomically persist published deliverables under `<root_dir>/output/<job_id>/...`.

        Accepts either a compiled bundle (`masterpiece_page_md`, `masterpiece_page_ssr_html`,
        `media_and_voice_production_pack`, `agentic_commerce_and_paid_pack`, optional `summary`)
        or an arbitrary mapping of `{filename: str | bytes | dict | list}`.
        """
        safe_job_id = _sanitize_segment(job_id, fallback="job")
        out_dir = (self.output_dir / safe_job_id).resolve()
        if self.output_dir not in out_dir.parents:
            raise ValueError(f"Invalid job_id escapes output directory: {job_id!r}")

        payload_dict = dict(deliverables)
        if summary is not None and "summary" not in payload_dict:
            payload_dict["summary"] = summary

        bundle_files = _bundle_files_from_compiled(payload_dict)
        if not bundle_files:
            # Generic filename -> content mapping
            for raw_name, val in deliverables.items():
                norm_name, _parts = _normalize_rel_path(str(raw_name))
                if isinstance(val, bytes):
                    raw = val
                    ct = "application/octet-stream"
                elif isinstance(val, str):
                    raw = val.encode("utf-8")
                    ct = "text/plain; charset=utf-8"
                else:
                    raw = json.dumps(val, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
                    ct = "application/json; charset=utf-8"
                bundle_files.append((norm_name, raw, ct))

        written_files: list[dict[str, Any]] = []
        with self._lock:
            out_dir.mkdir(parents=True, exist_ok=True)
            for rel_name, raw, ct in bundle_files:
                norm_name, parts = _normalize_rel_path(rel_name)
                dest = out_dir.joinpath(*parts).resolve()
                if out_dir not in dest.parents:
                    raise ValueError(f"Deliverable path escapes job output directory: {rel_name!r}")
                _atomic_write_bytes(dest, raw)
                written_files.append(
                    {
                        "name": norm_name,
                        "path": str(dest),
                        "bytes": len(raw),
                        "sha256": hashlib.sha256(raw).hexdigest(),
                        "content_type": ct,
                    }
                )

        return {
            "status": "saved",
            "job_id": safe_job_id,
            "output_dir": str(out_dir),
            "file_count": len(written_files),
            "total_bytes": sum(f["bytes"] for f in written_files),
            "files": written_files,
        }

    # ------------------------------------------------------------------
    # Artifact listing (`/v2/published-artifacts` compatible)
    # ------------------------------------------------------------------
    def list_artifacts(
        self,
        *,
        bucket: str | None = None,
        prefix: str = "",
        max_results: int = 200,
        include_output: bool = True,
    ) -> dict[str, Any]:
        """List locally stored objects and published deliverable bundles."""
        norm_prefix = str(prefix or "").replace("\\", "/").strip("/")
        limit = max(1, min(1000, int(max_results)))
        items: list[dict[str, Any]] = []

        with self._lock:
            # 1. Stored objects under objects/<bucket>/...
            if bucket:
                safe_bucket = _sanitize_segment(bucket, fallback=DEFAULT_BUCKET)
                bucket_dirs = [self.objects_dir / safe_bucket]
            else:
                bucket_dirs = sorted(p for p in self.objects_dir.iterdir() if p.is_dir())

            for bdir in bucket_dirs:
                if not bdir.exists():
                    continue
                bname = bdir.name
                for file_path in sorted(bdir.rglob("*")):
                    if not file_path.is_file() or file_path.name.endswith(".tmp"):
                        continue
                    rel = file_path.relative_to(bdir).as_posix()
                    if norm_prefix and not rel.startswith(norm_prefix):
                        continue
                    st = file_path.stat()
                    items.append(
                        {
                            "name": rel,
                            "bucket": bname,
                            "size": st.st_size,
                            "local_path": str(file_path),
                            "kind": "object",
                        }
                    )
                    if len(items) >= limit:
                        break
                if len(items) >= limit:
                    break

            # 2. Published deliverables under output/<job_id>/...
            if include_output and len(items) < limit and self.output_dir.exists():
                for file_path in sorted(self.output_dir.rglob("*")):
                    if not file_path.is_file() or file_path.name.endswith(".tmp"):
                        continue
                    rel = f"output/{file_path.relative_to(self.output_dir).as_posix()}"
                    if norm_prefix and not rel.startswith(norm_prefix):
                        continue
                    st = file_path.stat()
                    items.append(
                        {
                            "name": rel,
                            "bucket": bucket or "local-output",
                            "size": st.st_size,
                            "local_path": str(file_path),
                            "kind": "published_deliverable",
                        }
                    )
                    if len(items) >= limit:
                        break

        grouped: dict[str, dict[str, Any]] = {}
        total_bytes = 0
        for obj in items:
            name = obj["name"]
            size = int(obj["size"])
            total_bytes += size
            parts = name.split("/")
            if len(parts) >= 3:
                bprefix = "/".join(parts[:2])
                fname = "/".join(parts[2:])
            elif len(parts) == 2:
                bprefix = parts[0]
                fname = parts[1]
            else:
                bprefix = "(root)"
                fname = name
            entry = grouped.setdefault(
                bprefix,
                {"bundle_prefix": bprefix, "object_count": 0, "total_bytes": 0, "files": []},
            )
            entry["object_count"] += 1
            entry["total_bytes"] += size
            entry["files"].append(fname)

        bundles = sorted(grouped.values(), key=lambda b: b["bundle_prefix"])
        return {
            "status": "ok",
            "source": "local_state_store",
            "root_dir": str(self.root_dir),
            "bucket": bucket or DEFAULT_BUCKET,
            "prefix": norm_prefix,
            "total_objects": len(items),
            "total_bytes": total_bytes,
            "bundle_count": len(bundles),
            "bundles": bundles,
            "artifacts": items,
        }

    # ------------------------------------------------------------------
    # Safe artifact byte read (`/v2/published-artifacts/file` backing API)
    # ------------------------------------------------------------------
    def read_artifact_bytes(
        self,
        name: str,
        *,
        bucket: str | None = None,
        raise_if_missing: bool = False,
    ) -> tuple[bytes, str, str] | None:
        """
        Read a stored artifact or published deliverable safely from local disk.

        Returns `(data, content_type, filename)` or `None` when missing (or raises
        `FileNotFoundError` when `raise_if_missing=True`).
        Raises `ValueError` on invalid paths, traversal attempts (`..`), null bytes,
        absolute paths, backslash escapes, or root containment violations.
        """
        _norm_name, parts = _normalize_rel_path(name, strict=True)
        raw_bucket: str | None = None
        safe_bucket: str | None = None
        if bucket is not None:
            if not isinstance(bucket, str):
                raise ValueError("Bucket name must be a string.")
            raw_bucket = bucket.strip()
            if raw_bucket:
                if (
                    any(ord(ch) < 32 for ch in raw_bucket)
                    or "/" in raw_bucket
                    or "\\" in raw_bucket
                    or ":" in raw_bucket
                    or ".." in raw_bucket
                    or raw_bucket in (".", "..")
                ):
                    raise ValueError(f"Invalid bucket name: {bucket!r}")
                safe_bucket = _sanitize_segment(raw_bucket, fallback=DEFAULT_BUCKET)
            else:
                raw_bucket = None

        with self._lock:
            # 1. Published deliverables under output/<job_id>/... (or explicit bucket='local-output')
            if parts[0] == "output" or raw_bucket == "local-output":
                out_parts = parts[1:] if parts[0] == "output" else parts
                if not out_parts:
                    if raise_if_missing:
                        raise FileNotFoundError(f"Artifact not found: {name!r}")
                    return None
                output_root = self.output_dir.resolve()
                candidate = output_root.joinpath(*out_parts).resolve()
                if output_root not in candidate.parents:
                    raise ValueError(f"Resolved artifact path escapes output directory: {name!r}")
                if candidate.is_file() and not candidate.name.endswith(".tmp"):
                    return candidate.read_bytes(), _guess_content_type(candidate.name), candidate.name
                if raise_if_missing:
                    raise FileNotFoundError(f"Artifact not found: {name!r}")
                return None

            # 2. Bucketed objects under objects/<bucket>/...
            objects_root = self.objects_dir.resolve()
            if safe_bucket is not None:
                bucket_candidates = [safe_bucket]
            else:
                bucket_candidates = []
                if (objects_root / DEFAULT_BUCKET).is_dir():
                    bucket_candidates.append(DEFAULT_BUCKET)
                for p in sorted(objects_root.iterdir()):
                    if p.is_dir() and p.name != DEFAULT_BUCKET:
                        bucket_candidates.append(p.name)

            meta_root = self.meta_dir.resolve()
            for bname in bucket_candidates:
                bdir = (objects_root / bname).resolve()
                if objects_root not in bdir.parents:
                    continue
                candidate = bdir.joinpath(*parts).resolve()
                if bdir not in candidate.parents or objects_root not in candidate.parents:
                    raise ValueError(f"Resolved artifact path escapes objects directory: {name!r}")
                if not candidate.exists() or not candidate.is_file() or candidate.name.endswith(".tmp"):
                    continue
                guessed_ct = _guess_content_type(candidate.name)
                content_type: str | None = None
                meta_path = meta_root.joinpath(bname, *parts[:-1], f"{parts[-1]}.meta.json").resolve()
                if meta_root in meta_path.parents and meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        ct = str(meta.get("content_type") or "").strip()
                        if ct and (ct != "application/octet-stream" or guessed_ct == "application/octet-stream"):
                            content_type = ct
                    except Exception:
                        content_type = None
                return candidate.read_bytes(), content_type or guessed_ct, candidate.name

        if raise_if_missing:
            raise FileNotFoundError(f"Artifact not found: {name!r}")
        return None

    # ------------------------------------------------------------------
    # Persistent Per-Site Evidence Vault & Interview Sessions (SQLite)
    # ------------------------------------------------------------------
    def _connect_evidence_db_unlocked(self) -> sqlite3.Connection:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.evidence_db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        if not self._evidence_db_initialized:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS site_evidence_vault (
                    domain TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    site_url TEXT NOT NULL,
                    type TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    source TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0,
                    origin TEXT NOT NULL DEFAULT 'manual',
                    updated_at_utc TEXT NOT NULL,
                    PRIMARY KEY (domain, fingerprint)
                );
                CREATE INDEX IF NOT EXISTS idx_site_evidence_vault_domain_updated
                    ON site_evidence_vault (domain, updated_at_utc DESC);
                CREATE TABLE IF NOT EXISTS site_interview_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    domain TEXT NOT NULL,
                    site_url TEXT NOT NULL,
                    keyword TEXT NOT NULL,
                    keyword_norm TEXT NOT NULL,
                    questions_json TEXT NOT NULL,
                    answers_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    updated_at_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_site_interview_sessions_domain_kw
                    ON site_interview_sessions (domain, keyword_norm, id DESC);
                """
            )
            conn.commit()
            self._evidence_db_initialized = True
        return conn

    def _row_to_evidence_record(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "domain": str(row["domain"]),
            "site_url": str(row["site_url"]),
            "fingerprint": str(row["fingerprint"]),
            "type": str(row["type"]),
            "statement": str(row["statement"]),
            "source": str(row["source"]),
            "verified": bool(row["verified"]),
            "origin": str(row["origin"]),
            "updated_at_utc": str(row["updated_at_utc"]),
        }

    def save_site_evidence(
        self,
        site_url: str,
        items: list[Any] | tuple[Any, ...],
        replace: bool = False,
    ) -> dict[str, Any]:
        """Persist deduplicated first-party evidence items for `site_url` into SQLite."""
        norm_url, domain = _normalize_site_url_and_domain(site_url)
        if not isinstance(items, (list, tuple)):
            raise ValueError("items must be a list or tuple of evidence records.")

        deduped_batch: dict[str, dict[str, Any]] = {}
        skipped_empty = 0
        deduped_in_batch = 0
        for raw_item in items:
            norm = _normalize_evidence_item(raw_item)
            if norm is None:
                skipped_empty += 1
                continue
            fp = norm["fingerprint"]
            if fp in deduped_batch:
                deduped_in_batch += 1
                if deduped_batch[fp]["verified"] and not norm["verified"]:
                    norm["verified"] = True
            deduped_batch[fp] = norm

        now_iso = _utc_now_iso()
        inserted_count = 0
        updated_count = 0

        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                with conn:
                    existing_fps: set[str] = set()
                    if replace:
                        conn.execute(
                            "DELETE FROM site_evidence_vault WHERE domain = ?",
                            (domain,),
                        )
                    else:
                        rows = conn.execute(
                            "SELECT fingerprint FROM site_evidence_vault WHERE domain = ?",
                            (domain,),
                        ).fetchall()
                        existing_fps = {str(r["fingerprint"]) for r in rows}

                    for fp, rec in deduped_batch.items():
                        if fp in existing_fps:
                            updated_count += 1
                        else:
                            inserted_count += 1
                        conn.execute(
                            """
                            INSERT INTO site_evidence_vault (
                                domain, fingerprint, site_url, type, statement, source,
                                verified, origin, updated_at_utc
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(domain, fingerprint) DO UPDATE SET
                                site_url = excluded.site_url,
                                type = excluded.type,
                                statement = excluded.statement,
                                source = excluded.source,
                                verified = excluded.verified,
                                origin = excluded.origin,
                                updated_at_utc = excluded.updated_at_utc
                            """,
                            (
                                domain,
                                fp,
                                norm_url,
                                rec["type"],
                                rec["statement"],
                                rec["source"],
                                1 if rec["verified"] else 0,
                                rec["origin"],
                                now_iso,
                            ),
                        )

                    all_rows = conn.execute(
                        """
                        SELECT domain, fingerprint, site_url, type, statement, source,
                               verified, origin, updated_at_utc
                        FROM site_evidence_vault
                        WHERE domain = ?
                        ORDER BY verified DESC, updated_at_utc DESC, fingerprint ASC
                        """,
                        (domain,),
                    ).fetchall()
            finally:
                conn.close()

        stored_items = [self._row_to_evidence_record(r) for r in all_rows]
        canonical_evidence = [
            {
                "type": it["type"],
                "statement": it["statement"],
                "source": it["source"],
            }
            for it in stored_items
        ]
        categories = sorted({it["type"] for it in stored_items})
        verified_count = sum(1 for it in stored_items if it["verified"])
        return {
            "status": "ok",
            "domain": domain,
            "site_url": norm_url,
            "replace": bool(replace),
            "inserted_count": inserted_count,
            "updated_count": updated_count,
            "deduped_in_batch": deduped_in_batch,
            "skipped_empty": skipped_empty,
            "total_count": len(stored_items),
            "verified_count": verified_count,
            "categories": categories,
            "updated_at_utc": now_iso,
            "items": stored_items,
            "first_party_evidence": canonical_evidence,
        }

    def get_site_evidence(
        self,
        site_url: str,
        verified_only: bool = False,
    ) -> dict[str, Any]:
        """Return canonical `first_party_evidence` items + rich vault records, counts, and categories."""
        norm_url, domain = _normalize_site_url_and_domain(site_url)
        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                all_rows = conn.execute(
                    """
                    SELECT domain, fingerprint, site_url, type, statement, source,
                           verified, origin, updated_at_utc
                    FROM site_evidence_vault
                    WHERE domain = ?
                    ORDER BY verified DESC, updated_at_utc DESC, fingerprint ASC
                    """,
                    (domain,),
                ).fetchall()
            finally:
                conn.close()

        all_items = [self._row_to_evidence_record(r) for r in all_rows]
        total_in_vault = len(all_items)
        total_verified = sum(1 for it in all_items if it["verified"])
        selected = [it for it in all_items if it["verified"]] if verified_only else all_items

        category_counts: dict[str, int] = {}
        for it in selected:
            category_counts[it["type"]] = category_counts.get(it["type"], 0) + 1

        canonical_evidence = [
            {
                "type": it["type"],
                "statement": it["statement"],
                "source": it["source"],
            }
            for it in selected
        ]
        return {
            "status": "ok",
            "domain": domain,
            "site_url": selected[0]["site_url"] if selected else norm_url,
            "verified_only": bool(verified_only),
            "first_party_evidence": canonical_evidence,
            "items": selected,
            "count": len(selected),
            "total_count": total_in_vault,
            "verified_count": total_verified,
            "unverified_count": total_in_vault - total_verified,
            "categories": sorted(category_counts.keys()),
            "category_counts": dict(sorted(category_counts.items())),
        }

    def delete_site_evidence_item(self, site_url: str, fingerprint: str) -> dict[str, Any]:
        """Delete a single evidence item by `(domain, fingerprint)`."""
        norm_url, domain = _normalize_site_url_and_domain(site_url)
        if not isinstance(fingerprint, str) or not fingerprint.strip():
            raise ValueError("fingerprint must be a non-empty string.")
        fp = fingerprint.strip()
        if "\x00" in fp or _has_control_or_null(fp):
            raise ValueError("fingerprint contains forbidden null or control characters.")

        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                with conn:
                    cur = conn.execute(
                        "DELETE FROM site_evidence_vault WHERE domain = ? AND fingerprint = ?",
                        (domain, fp),
                    )
                    deleted = cur.rowcount > 0
                    rem_row = conn.execute(
                        "SELECT COUNT(*) AS cnt FROM site_evidence_vault WHERE domain = ?",
                        (domain,),
                    ).fetchone()
                    remaining = int(rem_row["cnt"]) if rem_row is not None else 0
            finally:
                conn.close()

        return {
            "status": "ok",
            "domain": domain,
            "site_url": norm_url,
            "fingerprint": fp,
            "deleted": deleted,
            "remaining_count": remaining,
        }

    def list_evidence_sites(self) -> list[dict[str, Any]]:
        """List all sites stored in the evidence vault and/or interview sessions."""
        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                ev_rows = conn.execute(
                    """
                    SELECT domain, site_url, type, verified, updated_at_utc
                    FROM site_evidence_vault
                    ORDER BY domain ASC, updated_at_utc DESC
                    """
                ).fetchall()
                sess_rows = conn.execute(
                    """
                    SELECT domain, site_url, COUNT(*) AS session_count,
                           MAX(updated_at_utc) AS latest_session_at
                    FROM site_interview_sessions
                    GROUP BY domain
                    """
                ).fetchall()
            finally:
                conn.close()

        by_domain: dict[str, dict[str, Any]] = {}
        for row in ev_rows:
            dom = str(row["domain"])
            entry = by_domain.setdefault(
                dom,
                {
                    "domain": dom,
                    "site_url": str(row["site_url"]),
                    "evidence_count": 0,
                    "verified_count": 0,
                    "categories": set(),
                    "interview_session_count": 0,
                    "latest_updated_at_utc": str(row["updated_at_utc"]),
                },
            )
            entry["evidence_count"] += 1
            if bool(row["verified"]):
                entry["verified_count"] += 1
            entry["categories"].add(str(row["type"]))
            ts = str(row["updated_at_utc"])
            if ts > entry["latest_updated_at_utc"]:
                entry["latest_updated_at_utc"] = ts
                entry["site_url"] = str(row["site_url"])

        for row in sess_rows:
            dom = str(row["domain"])
            ts = str(row["latest_session_at"] or "")
            entry = by_domain.setdefault(
                dom,
                {
                    "domain": dom,
                    "site_url": str(row["site_url"]),
                    "evidence_count": 0,
                    "verified_count": 0,
                    "categories": set(),
                    "interview_session_count": 0,
                    "latest_updated_at_utc": ts,
                },
            )
            entry["interview_session_count"] = int(row["session_count"])
            if ts > entry["latest_updated_at_utc"]:
                entry["latest_updated_at_utc"] = ts

        results: list[dict[str, Any]] = []
        for entry in by_domain.values():
            results.append(
                {
                    "domain": entry["domain"],
                    "site_url": entry["site_url"],
                    "evidence_count": entry["evidence_count"],
                    "verified_count": entry["verified_count"],
                    "categories": sorted(entry["categories"]),
                    "interview_session_count": entry["interview_session_count"],
                    "latest_updated_at_utc": entry["latest_updated_at_utc"],
                }
            )
        results.sort(key=lambda r: (r["latest_updated_at_utc"], r["domain"]), reverse=True)
        return results

    def save_interview_session(
        self,
        site_url: str,
        keyword: str,
        questions: list[Any],
        answers: list[Any] | dict[str, Any],
        status: str = "in_progress",
    ) -> dict[str, Any]:
        """Persist an interactive evidence interview session for `(site_url, keyword)`."""
        norm_url, domain = _normalize_site_url_and_domain(site_url)
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("keyword must be a non-empty string.")
        clean_kw = keyword.strip()
        if "\x00" in clean_kw or _has_control_or_null(clean_kw):
            raise ValueError("keyword contains forbidden null or control characters.")
        if not isinstance(questions, list):
            raise ValueError("questions must be a list.")
        if not isinstance(answers, (list, dict)):
            raise ValueError("answers must be a list or dict.")
        if not isinstance(status, str) or not status.strip():
            raise ValueError("status must be a non-empty string.")
        clean_status = status.strip().lower()
        if "\x00" in clean_status or _has_control_or_null(clean_status):
            raise ValueError("status contains forbidden null or control characters.")

        questions_json = json.dumps(questions, ensure_ascii=False, allow_nan=False)
        answers_json = json.dumps(answers, ensure_ascii=False, allow_nan=False)
        now_iso = _utc_now_iso()
        kw_norm = clean_kw.lower()

        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                with conn:
                    cur = conn.execute(
                        """
                        INSERT INTO site_interview_sessions (
                            domain, site_url, keyword, keyword_norm,
                            questions_json, answers_json, status, updated_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            domain,
                            norm_url,
                            clean_kw,
                            kw_norm,
                            questions_json,
                            answers_json,
                            clean_status,
                            now_iso,
                        ),
                    )
                    session_id = int(cur.lastrowid or 0)
            finally:
                conn.close()

        return {
            "session_id": session_id,
            "domain": domain,
            "site_url": norm_url,
            "keyword": clean_kw,
            "questions": questions,
            "answers": answers,
            "status": clean_status,
            "updated_at_utc": now_iso,
        }

    def get_latest_interview_session(
        self,
        site_url: str,
        keyword: str | None = None,
    ) -> dict[str, Any] | None:
        """Retrieve the most recent interview session for `site_url` (optionally filtered by `keyword`)."""
        _norm_url, domain = _normalize_site_url_and_domain(site_url)
        kw_norm: str | None = None
        if keyword is not None:
            if not isinstance(keyword, str):
                raise ValueError("keyword must be a string or None.")
            stripped = keyword.strip()
            if "\x00" in stripped or _has_control_or_null(stripped):
                raise ValueError("keyword contains forbidden null or control characters.")
            if stripped:
                kw_norm = stripped.lower()

        with self._lock:
            conn = self._connect_evidence_db_unlocked()
            try:
                if kw_norm is not None:
                    row = conn.execute(
                        """
                        SELECT id, domain, site_url, keyword, questions_json, answers_json,
                               status, updated_at_utc
                        FROM site_interview_sessions
                        WHERE domain = ? AND keyword_norm = ?
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (domain, kw_norm),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        SELECT id, domain, site_url, keyword, questions_json, answers_json,
                               status, updated_at_utc
                        FROM site_interview_sessions
                        WHERE domain = ?
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (domain,),
                    ).fetchone()
            finally:
                conn.close()

        if row is None:
            return None

        questions = json.loads(str(row["questions_json"]), parse_constant=_reject_non_finite_constant)
        answers = json.loads(str(row["answers_json"]), parse_constant=_reject_non_finite_constant)
        return {
            "session_id": int(row["id"]),
            "domain": str(row["domain"]),
            "site_url": str(row["site_url"]),
            "keyword": str(row["keyword"]),
            "questions": questions,
            "answers": answers,
            "status": str(row["status"]),
            "updated_at_utc": str(row["updated_at_utc"]),
        }
