#!/usr/bin/env python3
"""
Full Langfuse Client & Continuous Self-Improvement Loop for Enterprise Waterfall v2.

Connects to your GCP Langfuse server strictly via environment variables
(NEVER hardcode secrets):
  - LANGFUSE_HOST
  - LANGFUSE_PUBLIC_KEY
  - LANGFUSE_SECRET_KEY

Zero external dependencies (stdlib urllib only). Gracefully buffers payloads
locally in dry-run mode or when credentials are absent.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCAL_TRACE_FILE_LOCK = threading.Lock()


def _resolve_local_trace_path(path: str | Path | None = None) -> Path | None:
    if path is None:
        env_val = os.getenv("WATERFALL_LOCAL_TRACES_FILE", "").strip()
        if not env_val:
            return None
        return Path(env_val).expanduser()
    if isinstance(path, str):
        stripped = path.strip()
        if not stripped:
            return None
        return Path(stripped).expanduser()
    return Path(path).expanduser()


def _append_local_trace_jsonl(trace_path: Path, entry: dict[str, Any]) -> bool:
    """Thread-safe, fail-open single-write JSONL append (creates parent directories)."""
    try:
        line_bytes = (json.dumps(entry, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        with _LOCAL_TRACE_FILE_LOCK:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
            if hasattr(os, "O_BINARY"):
                flags |= os.O_BINARY
            fd = os.open(str(trace_path), flags, 0o644)
            try:
                view = memoryview(line_bytes)
                written_total = 0
                while written_total < len(line_bytes):
                    n = os.write(fd, view[written_total:])
                    if n <= 0:
                        break
                    written_total += n
            finally:
                os.close(fd)
        return True
    except Exception:
        return False


def read_local_traces(
    path: str | Path | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Reload persisted offline Langfuse JSONL events cleanly (returns up to `limit` most recent)."""
    return load_local_traces(path=path, limit=limit)


def load_local_traces(
    path: str | Path | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Load persisted offline Langfuse JSONL trace events from `path` (or `WATERFALL_LOCAL_TRACES_FILE`).

    Fail-open: returns an empty list if unset, missing, or unreadable, and skips blank
    or malformed lines. When `limit` is provided, returns up to the `limit` most recent events.
    """
    resolved = _resolve_local_trace_path(path)
    if resolved is None or not resolved.is_file():
        return []
    events: list[dict[str, Any]] = []
    try:
        with _LOCAL_TRACE_FILE_LOCK:
            text = resolved.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except Exception:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    if limit is not None:
        eff_limit = int(limit)
        if eff_limit <= 0:
            return []
        return events[-eff_limit:]
    return events


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _sanitize_model_parameters(params: dict[str, Any]) -> dict[str, str | int | float | bool | None]:
    """Coerce modelParameters strictly to Langfuse MapValue scalars (str/int/float/bool/None)."""
    clean: dict[str, str | int | float | bool | None] = {}
    for k, v in params.items():
        if v is None or isinstance(v, (str, int, float, bool)):
            clean[str(k)] = v
        elif isinstance(v, dict):
            for sk, sv in v.items():
                flat_k = f"{k}_{sk}"
                if sv is None or isinstance(sv, (str, int, float, bool)):
                    clean[flat_k] = sv
                else:
                    clean[flat_k] = json.dumps(sv, ensure_ascii=False)
        else:
            clean[str(k)] = json.dumps(v, ensure_ascii=False)
    return clean


class LangfuseClientV2:
    """Full Langfuse REST API wrapper: traces, spans, generations, scores, prompts, datasets."""

    def __init__(
        self,
        host: str | None = None,
        public_key: str | None = None,
        secret_key: str | None = None,
        *,
        dry_run: bool = False,
        timeout: int = 15,
        local_trace_path: str | Path | None = None,
    ) -> None:
        self.host = (host or os.getenv("LANGFUSE_HOST", "")).rstrip("/")
        self.public_key = public_key or os.getenv("LANGFUSE_PUBLIC_KEY", "")
        self.secret_key = secret_key or os.getenv("LANGFUSE_SECRET_KEY", "")
        self.timeout = timeout
        self.configured = bool(self.host and self.public_key and self.secret_key)
        self.dry_run = dry_run or not self.configured
        self.local_trace_path: Path | None = (
            _resolve_local_trace_path(local_trace_path)
            if (local_trace_path is not None or self.dry_run)
            else None
        )
        self._persisted_event_ids: set[int] = set()
        self.buffered_events: list[dict[str, Any]] = []
        self.events_sent: int = 0

    def read_local_traces(
        self,
        path: str | Path | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Reload persisted JSONL trace events from `path` or this client's `local_trace_path`."""
        target = path if path is not None else self.local_trace_path
        return read_local_traces(path=target, limit=limit)

    def load_local_traces(
        self,
        path: str | Path | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Load persisted JSONL trace events from `path` or this client's `local_trace_path`."""
        target = path if path is not None else self.local_trace_path
        return load_local_traces(path=target, limit=limit)

    def _dry_run_events(self) -> list[dict[str, Any]]:
        if self.local_trace_path is None:
            return self.buffered_events
        disk_events = load_local_traces(self.local_trace_path)
        unpersisted = [ev for ev in self.buffered_events if id(ev) not in self._persisted_event_ids]
        return disk_events + unpersisted

    def _auth_header(self) -> str:
        raw = f"{self.public_key}:{self.secret_key}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.dry_run:
            entry = {"method": method, "path": path, "payload": payload, "timestamp": _utc_now(), "mode": "buffered"}
            self.buffered_events.append(entry)
            if self.local_trace_path is not None and method.upper() == "POST":
                if _append_local_trace_jsonl(self.local_trace_path, entry):
                    self._persisted_event_ids.add(id(entry))
            return {"ok": True, "mode": "buffered", "path": path}

        url = f"{self.host}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Authorization": self._auth_header(), "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
                return {"ok": True, "status": resp.status, "data": json.loads(body) if body else {}}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "status": exc.code, "error": exc.reason}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def health_check(self) -> dict[str, Any]:
        if not self.host:
            return {"ok": False, "configured": False, "error": "LANGFUSE_HOST is not set."}
        req = urllib.request.Request(f"{self.host}/api/public/health", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
                return {"ok": resp.status == 200, "status": resp.status, "configured": self.configured, "body": body[:200]}
        except Exception as exc:
            return {"ok": False, "configured": self.configured, "error": str(exc)}

    def ingest_batch(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        resp = self._request("POST", "/api/public/ingestion", {"batch": events})
        if resp.get("ok") and not self.dry_run:
            self.events_sent += len(events)
        if resp.get("ok") and not self.dry_run:
            errs = (resp.get("data") or {}).get("errors") or []
            if errs:
                resp["ingestion_errors"] = errs
                resp["ok"] = False
        return resp

    def log_trace(
        self,
        trace_id: str,
        name: str,
        metadata: dict[str, Any],
        tags: list[str] | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        ts = _utc_now()
        body: dict[str, Any] = {
            "id": trace_id,
            "timestamp": ts,
            "name": name,
            "metadata": metadata,
            "tags": list(tags or []),
        }
        if user_id:
            body["userId"] = str(user_id)
        return self.ingest_batch([{
            "id": str(uuid.uuid4()),
            "type": "trace-create",
            "timestamp": ts,
            "body": body,
        }])

    def log_span(
        self,
        trace_id: str,
        span_id: str,
        name: str,
        *,
        parent_observation_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = _utc_now()
        body: dict[str, Any] = {"id": span_id, "traceId": trace_id, "name": name, "startTime": ts, "metadata": metadata or {}}
        if parent_observation_id:
            body["parentObservationId"] = parent_observation_id
        return self.ingest_batch([{"id": str(uuid.uuid4()), "type": "span-create", "timestamp": ts, "body": body}])

    def log_generation(
        self,
        trace_id: str,
        observation_id: str,
        name: str,
        *,
        parent_observation_id: str | None = None,
        model: str,
        temperature: float,
        thinking: dict[str, Any],
        system_instruction: dict[str, Any] | str,
        dynamic_prompt: str,
        output: Any,
        metadata: dict[str, Any] | None = None,
        latency_ms: float | None = None,
        render_model: str | None = None,
        modality: str | None = None,
        council_mix_id: str | None = None,
    ) -> dict[str, Any]:
        ts = _utc_now()
        meta = dict(metadata or {})
        if thinking:
            meta["thinking"] = thinking
        if latency_ms is not None:
            meta["latency_ms"] = round(float(latency_ms), 2)
        if render_model:
            meta["render_model"] = render_model
        if modality:
            meta["modality"] = modality
        if council_mix_id:
            meta["council_mix_id"] = council_mix_id
        raw_model_params: dict[str, Any] = {"temperature": float(temperature)}
        if isinstance(thinking, dict):
            raw_model_params["thinking"] = thinking
        if render_model:
            raw_model_params["render_model"] = render_model
        if modality:
            raw_model_params["modality"] = modality
        if council_mix_id:
            raw_model_params["council_mix_id"] = council_mix_id
        model_params = _sanitize_model_parameters(raw_model_params)
        body: dict[str, Any] = {
            "id": observation_id,
            "traceId": trace_id,
            "name": name,
            "model": model,
            "modelParameters": model_params,
            "input": {"system_instruction": system_instruction, "dynamic_prompt": dynamic_prompt},
            "output": output,
            "startTime": ts,
            "endTime": ts,
            "metadata": meta,
        }
        if parent_observation_id:
            body["parentObservationId"] = parent_observation_id
        return self.ingest_batch([{"id": str(uuid.uuid4()), "type": "generation-create", "timestamp": ts, "body": body}])

    def list_observations(
        self,
        limit: int = 50,
        page: int = 1,
        obs_type: str | None = "GENERATION",
        name: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Fetch logged observations/generations from Langfuse REST API (or buffered events in dry_run)."""
        eff_limit = max(1, int(limit))
        eff_page = max(1, int(page))
        if self.dry_run:
            allowed_event_types = {"generation-create", "span-create"}
            if obs_type:
                upper_type = str(obs_type).upper()
                if upper_type == "GENERATION":
                    allowed_event_types = {"generation-create"}
                elif upper_type == "SPAN":
                    allowed_event_types = {"span-create"}
            items: list[dict[str, Any]] = []
            for ev in self._dry_run_events():
                payload = ev.get("payload") or {}
                for b in payload.get("batch") or []:
                    if b.get("type") in allowed_event_types:
                        body = dict(b.get("body") or {})
                        if name and body.get("name") != name:
                            continue
                        if trace_id and body.get("traceId") != trace_id:
                            continue
                        items.append(body)
            start = (eff_page - 1) * eff_limit
            return {"ok": True, "mode": "buffered", "data": {"data": items[start : start + eff_limit]}}
        q: dict[str, Any] = {"limit": eff_limit, "page": eff_page}
        if obs_type:
            q["type"] = str(obs_type)
        if name:
            q["name"] = str(name)
        if trace_id:
            q["traceId"] = str(trace_id)
        return self._request("GET", f"/api/public/observations?{urllib.parse.urlencode(q)}")

    def list_scores(
        self,
        limit: int = 100,
        page: int = 1,
        name: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """Fetch recorded quality/validation/cohesion scores from Langfuse REST API (or buffered events in dry_run)."""
        eff_limit = max(1, int(limit))
        eff_page = max(1, int(page))
        if self.dry_run:
            items: list[dict[str, Any]] = []
            for ev in self._dry_run_events():
                if ev.get("path") == "/api/public/scores":
                    sc = dict(ev.get("payload") or {})
                    if name and sc.get("name") != name:
                        continue
                    if trace_id and sc.get("traceId") != trace_id:
                        continue
                    items.append(sc)
            start = (eff_page - 1) * eff_limit
            return {"ok": True, "mode": "buffered", "data": {"data": items[start : start + eff_limit]}}
        q: dict[str, Any] = {"limit": eff_limit, "page": eff_page}
        if name:
            q["name"] = str(name)
        if trace_id:
            q["traceId"] = str(trace_id)
        return self._request("GET", f"/api/public/scores?{urllib.parse.urlencode(q)}")

    def list_traces(
        self,
        limit: int = 50,
        page: int = 1,
        name: str | None = None,
        tags: list[str] | tuple[str, ...] | str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """Fetch pipeline traces from Langfuse REST API (or buffered events in dry_run)."""
        eff_limit = max(1, int(limit))
        eff_page = max(1, int(page))
        req_tags: list[str] = []
        if isinstance(tags, str):
            if tags.strip():
                req_tags = [tags.strip()]
        elif isinstance(tags, (list, tuple, set)):
            req_tags = [str(t).strip() for t in tags if str(t).strip()]

        if self.dry_run:
            items: list[dict[str, Any]] = []
            for ev in self._dry_run_events():
                payload = ev.get("payload") or {}
                for b in payload.get("batch") or []:
                    if b.get("type") == "trace-create":
                        body = dict(b.get("body") or {})
                        if name and body.get("name") != name:
                            continue
                        if user_id and body.get("userId") != user_id:
                            continue
                        if req_tags:
                            trace_tags = set(str(t) for t in (body.get("tags") or []))
                            if not all(rt in trace_tags for rt in req_tags):
                                continue
                        items.append(body)
            start = (eff_page - 1) * eff_limit
            return {"ok": True, "mode": "buffered", "data": {"data": items[start : start + eff_limit]}}

        params: list[tuple[str, Any]] = [("limit", eff_limit), ("page", eff_page)]
        if name:
            params.append(("name", str(name)))
        if user_id:
            params.append(("userId", str(user_id)))
        for tag in req_tags:
            params.append(("tags", tag))
        return self._request("GET", f"/api/public/traces?{urllib.parse.urlencode(params, doseq=True)}")

    def record_score(self, trace_id: str, name: str, value: float, *, observation_id: str | None = None, comment: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {"traceId": trace_id, "name": name, "value": value, "comment": comment}
        if observation_id:
            payload["observationId"] = observation_id
        return self._request("POST", "/api/public/scores", payload)

    def get_prompt(self, name: str, label: str = "production") -> dict[str, Any]:
        return self._request("GET", f"/api/public/v2/prompts/{name}?label={label}")

    def upsert_prompt_version(
        self,
        name: str,
        prompt_payload: dict[str, Any],
        *,
        labels: list[str] | None = None,
        approval_score: float | None = None,
        min_approval_score: float = 0.90,
    ) -> dict[str, Any]:
        final_labels = list(labels or ["staging"])
        if approval_score is not None and approval_score >= min_approval_score and "production" not in final_labels:
            final_labels.append("production")
        return self._request("POST", "/api/public/v2/prompts", {
            "name": name,
            "type": "text",
            "prompt": json.dumps(prompt_payload),
            "labels": final_labels,
            "config": {"approval_score": approval_score, "min_approval_score": min_approval_score},
        })

    def ensure_dataset(
        self,
        dataset_name: str,
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensured: set[str] = getattr(self, "_ensured_datasets", None)  # type: ignore[assignment]
        if ensured is None:
            ensured = set()
            self._ensured_datasets = ensured
        if dataset_name in ensured:
            return {"ok": True, "cached": True, "datasetName": dataset_name}
        body: dict[str, Any] = {"name": dataset_name}
        if description:
            body["description"] = description
        if metadata:
            body["metadata"] = metadata
        resp = self._request("POST", "/api/public/v2/datasets", body)
        if resp.get("ok"):
            ensured.add(dataset_name)
        return resp

    def record_improvement_example(
        self,
        dataset_name: str,
        input_data: dict[str, Any],
        expected_output: Any,
        metadata: dict[str, Any] | None = None,
        *,
        source_trace_id: str | None = None,
        source_observation_id: str | None = None,
        item_id: str | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        self.ensure_dataset(dataset_name, description=description)
        body: dict[str, Any] = {
            "datasetName": dataset_name,
            "input": input_data,
            "expectedOutput": expected_output,
            "metadata": metadata or {},
        }
        if item_id:
            body["id"] = str(item_id)
        if source_trace_id:
            body["sourceTraceId"] = str(source_trace_id)
        if source_observation_id:
            body["sourceObservationId"] = str(source_observation_id)
        return self._request("POST", "/api/public/dataset-items", body)


def main() -> int:
    parser = argparse.ArgumentParser(description="Langfuse v2 Client & Self-Improvement Helper")
    parser.add_argument("--check", action="store_true", help="Check live LANGFUSE_HOST health endpoint.")
    parser.add_argument("--status", action="store_true", help="Report whether env vars are configured (no secrets printed).")
    args = parser.parse_args()

    client = LangfuseClientV2()
    if args.status:
        print(json.dumps({
            "host_set": bool(client.host),
            "public_key_set": bool(client.public_key),
            "secret_key_set": bool(client.secret_key),
            "ready_for_live": client.configured,
            "mode": "live" if client.configured else "buffered_dry_run",
            "local_trace_path": str(client.local_trace_path) if client.local_trace_path else None,
        }, indent=2))
        return 0
    if args.check:
        print(json.dumps(client.health_check(), indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
