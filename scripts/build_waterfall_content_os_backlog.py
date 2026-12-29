#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib.util
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
README_ROOT = ROOT / "readme"
CONTRACT_PATH = README_ROOT / "README.md"
SCAFFOLD_ROOT = README_ROOT / "waterfall-content-os" / "waterfall-content-os"
PLANNING_DIR = README_ROOT / "waterfall-content-os" / "planning"

ACTIONS = [
    ("audit", "Audit current implementation and capture concrete gaps for {focus}."),
    ("requirements", "Map contract clauses and acceptance criteria for {focus}."),
    ("design", "Design the target interfaces and data flows for {focus}."),
    ("implement", "Implement the core code path for {focus}."),
    ("guardrails", "Add validation and error semantics for {focus}."),
    ("persistence", "Wire persistence, state transitions, and audit events for {focus}."),
    ("controls", "Expose operator controls and automation hooks for {focus}."),
    ("observability", "Add observability, security, and compliance checks for {focus}."),
    ("tests", "Add automated tests and fixtures for {focus}."),
    ("docs", "Update docs and handover notes for {focus}."),
]


@dataclass(frozen=True)
class Stream:
    sid: str
    name: str
    focus: list[str]
    paths: list[str]
    current: str
    target: str


STREAMS = [
    Stream("WS-01", "Contract Governance", ["traceability matrix", "done gates", "milestones", "handover playbooks"], [str(CONTRACT_PATH), str(PLANNING_DIR)], "Contract exists but backlog traceability is not normalized.", "A reusable contract-driven delivery baseline exists."),
    Stream("WS-02", "Workspace Tooling", ["package manifests", "build orchestration", "developer bootstrap", "release automation"], [str(SCAFFOLD_ROOT / "package.json"), str(SCAFFOLD_ROOT / "pnpm-workspace.yaml"), str(SCAFFOLD_ROOT / "turbo.json")], "Scaffold exists but tooling is starter-grade.", "Workspace install/build/test flows are predictable."),
    Stream("WS-03", "Environment And Secrets", ["service env contracts", "secret handling", "provider config policy", "local-cloud parity"], [str(SCAFFOLD_ROOT / ".env.example"), str(SCAFFOLD_ROOT / "infra" / "docker"), str(SCAFFOLD_ROOT / "infra" / "gcp")], "Env and deployment notes exist but contracts are incomplete.", "Every service has a complete env and secret policy."),
    Stream("WS-04", "DB Control Plane Schema", ["provider/model registries", "validation registry", "field versioning model", "content/media profile tables"], [str(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql")], "Core control-plane tables exist but some contract tables are missing.", "Control-plane schema fully represents editable config and governance."),
    Stream("WS-05", "DB Runtime And Experiment Schema", ["job/runtime lifecycle", "field values and events", "experiment execution tables", "compiled artifacts"], [str(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql")], "Runtime tables exist but experiment runs and artifacts are incomplete.", "Runtime execution and experiments are fully modeled."),
    Stream("WS-06", "DB Migrations And Backfills", ["migration framework", "rollback policy", "backfills", "schema verification"], [str(SCAFFOLD_ROOT / "packages" / "db"), str(SCAFFOLD_ROOT / "docs" / "DB_OWNERSHIP.md")], "Base SQL exists but migration discipline is not established.", "Forward migrations and safe repair flows exist."),
    Stream("WS-07", "DB Seeds And Importers", ["seed dataset breadth", "field import pipeline", "fixture generation", "idempotent loading"], [str(SCAFFOLD_ROOT / "packages" / "db" / "seeds.sql"), str(SCAFFOLD_ROOT / "packages" / "db" / "src" / "importFieldLibrary.ts"), str(SCAFFOLD_ROOT / "data" / "imports")], "Seeds cover only a starter subset.", "Seeds and importers can load large libraries safely."),
    Stream("WS-08", "Shared Types And Contracts", ["field/registry types", "job/runtime types", "experiment types", "artifact/media types"], [str(SCAFFOLD_ROOT / "packages" / "shared-types" / "src" / "index.ts")], "Shared types are partial.", "Cross-service contracts are typed and versioned."),
    Stream("WS-09", "Field Compiler And Manifesting", ["field normalization", "dependency diagnostics", "compiled manifests", "compile-time enforcement"], [str(SCAFFOLD_ROOT / "packages" / "field-compiler" / "src" / "index.ts"), str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "fields.ts")], "Compiler can topo-sort but compile artifacts are thin.", "Compiler emits validated manifests and diagnostics."),
    Stream("WS-10", "Prompt Renderer And DSL", ["prompt variables", "system assembly", "empty-value policy", "prompt previews"], [str(SCAFFOLD_ROOT / "packages" / "prompt-renderer" / "src" / "index.ts")], "Prompt rendering is basic interpolation.", "Prompt construction supports structured field contracts."),
    Stream("WS-11", "Validation Engine", ["rule semantics", "schema validation", "judge-based rules", "reporting stacks"], [str(SCAFFOLD_ROOT / "packages" / "validators" / "src" / "index.ts"), str(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql")], "Validator covers starter rules only.", "Validation is reusable and severity-aware."),
    Stream("WS-12", "API Fields Governance", ["field reads", "versioned updates", "clone/retire/promote", "field audit"], [str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "fields.ts")], "Field CRUD exists but versioning and promotion are missing.", "Field editing is controlled and auditable."),
    Stream("WS-13", "API Registries Templates And Media Profiles", ["provider/model endpoints", "validation endpoints", "template endpoints", "media profile endpoints"], [str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "registries.ts"), str(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql")], "Registry reads exist but CRUD is incomplete.", "All control-plane registries are fully managed."),
    Stream("WS-14", "API Jobs And Runtime", ["job creation", "job monitoring", "pause/resume/retry", "runtime exports"], [str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "jobs.ts")], "Job creation and readback exist but runtime control is thin.", "Operators can monitor and control runs fully."),
    Stream("WS-15", "API Compile Manifests And Governance", ["compile validation", "artifact persistence", "manifest compare", "release hooks"], [str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "fields.ts"), str(SCAFFOLD_ROOT / "packages" / "field-compiler" / "src" / "index.ts")], "Compile endpoint returns in-memory data only.", "Compile flows persist governed artifacts."),
    Stream("WS-16", "API Experiments And Scorecards", ["experiment lifecycle", "variant overrides", "dataset runs", "winner promotion"], [str(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "experiments.ts"), str(SCAFFOLD_ROOT / "docs" / "EXPERIMENT_WORKFLOW.md")], "Experiment endpoints are starter-only.", "API exposes the full experiment lifecycle."),
    Stream("WS-17", "Engine DAG Scheduler", ["job acquisition", "dependency policies", "field readiness", "scheduler recovery"], [str(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "index.ts"), str(SCAFFOLD_ROOT / "packages" / "field-compiler" / "src" / "index.ts")], "Engine uses a simple polling loop.", "Scheduler is durable and policy-aware."),
    Stream("WS-18", "Engine Field Execution", ["text execution", "image/video execution", "retry/timeout/failure", "token/cost audit"], [str(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "executor.ts"), str(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "providers" / "openai.ts")], "Single-field execution exists but runtime contracts are partial.", "Field execution is robust across modalities."),
    Stream("WS-19", "Engine Checkpointing And Resume", ["checkpoint storage", "resume semantics", "failure replay", "durability controls"], [str(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "index.ts"), str(SCAFFOLD_ROOT / "docs" / "ARCHITECTURE.md")], "Durability is required by contract but not implemented.", "Jobs survive crashes and resume safely."),
    Stream("WS-20", "Provider Adapters And Model Governance", ["provider abstraction", "registry enforcement", "fallback policy", "cost/compliance controls"], [str(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "providers"), str(SCAFFOLD_ROOT / "packages" / "db" / "seeds.sql")], "OpenAI calls exist but governance is incomplete.", "Provider routing is extensible and policy-driven."),
    Stream("WS-21", "Media Worker And Asset Lifecycle", ["image asset execution", "video polling", "asset propagation", "media controls"], [str(SCAFFOLD_ROOT / "apps" / "media-worker" / "src" / "index.ts"), str(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql")], "Media worker surface exists but lifecycle is incomplete.", "Media jobs are queued, polled, validated, and persisted."),
    Stream("WS-22", "Experiment Runner Service", ["service bootstrap", "dataset orchestration", "scoring/ranking", "promotion/archive"], [str(SCAFFOLD_ROOT / "apps"), str(SCAFFOLD_ROOT / "docs" / "EXPERIMENT_WORKFLOW.md")], "Contract references an experiment-runner app that is not present.", "Dedicated experiment execution service exists."),
    Stream("WS-23", "Admin UI Field Library And Graph", ["grid editing depth", "detail editors", "dependency graph", "compile/test actions"], [str(SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "App.tsx"), str(SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "screens" / "FieldLibrary.tsx"), str(SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "screens" / "DependencyGraph.tsx")], "UI fields and graph are scaffolded but shallow.", "UI works as a real control plane."),
    Stream("WS-24", "Admin UI Registries Jobs Experiments Media", ["registry screens", "job drill-down", "experiment scorecards", "media/manifest screens"], [str(SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "screens")], "Several required screens are absent or lightly scaffolded.", "Required admin screens are complete."),
    Stream("WS-25", "Infra QA Security And Handover", ["smoke and CI", "cloud rollout", "security/audit", "observability/handover"], [str(SCAFFOLD_ROOT / "infra" / "docker" / "docker-compose.yml"), str(SCAFFOLD_ROOT / "docs" / "GCP_DEPLOYMENT_MAP.md"), str(PLANNING_DIR)], "Infra and deployment notes exist but hardening is incomplete.", "The system can be validated, deployed, and handed over safely."),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def relative_files(root: Path) -> list[str]:
    if not root.exists():
        return []
    ignored = {"node_modules", "dist", ".pnpm", ".turbo", ".git"}
    files: list[str] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if any(part in ignored for part in p.parts):
            continue
        files.append(str(p.relative_to(root)))
    return sorted(files)


def import_from_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def present_capabilities() -> dict[str, bool]:
    checks = {
        "api_fields_route": SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "fields.ts",
        "api_jobs_route": SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "jobs.ts",
        "api_experiments_route": SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "experiments.ts",
        "api_registries_route": SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "registries.ts",
        "engine_loop": SCAFFOLD_ROOT / "apps" / "engine" / "src" / "index.ts",
        "engine_executor": SCAFFOLD_ROOT / "apps" / "engine" / "src" / "executor.ts",
        "experiment_runner": SCAFFOLD_ROOT / "apps" / "experiment-runner" / "src" / "index.ts",
        "admin_ui": SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "App.tsx",
        "field_compiler": SCAFFOLD_ROOT / "packages" / "field-compiler" / "src" / "index.ts",
        "prompt_renderer": SCAFFOLD_ROOT / "packages" / "prompt-renderer" / "src" / "index.ts",
        "validators": SCAFFOLD_ROOT / "packages" / "validators" / "src" / "index.ts",
        "db_schema": SCAFFOLD_ROOT / "packages" / "db" / "schema.sql",
        "db_seeds": SCAFFOLD_ROOT / "packages" / "db" / "seeds.sql",
        "docker_compose": SCAFFOLD_ROOT / "infra" / "docker" / "docker-compose.yml",
        "gcp_docs": SCAFFOLD_ROOT / "docs" / "GCP_DEPLOYMENT_MAP.md",
        "media_worker": SCAFFOLD_ROOT / "apps" / "media-worker" / "src" / "index.ts",
    }
    return {k: v.exists() for k, v in checks.items()}


def missing_items() -> list[str]:
    schema = load_text(SCAFFOLD_ROOT / "packages" / "db" / "schema.sql").lower()
    fields = load_text(SCAFFOLD_ROOT / "apps" / "api" / "src" / "routes" / "fields.ts").lower()
    engine = load_text(SCAFFOLD_ROOT / "apps" / "engine" / "src" / "index.ts").lower()
    ui = load_text(SCAFFOLD_ROOT / "apps" / "admin-ui" / "src" / "App.tsx").lower()
    items: list[str] = []
    for table in ("content_type_templates", "compiled_artifacts", "experiment_runs"):
        if f"create table if not exists {table}" not in schema:
            items.append(f"`{table}` is referenced by the contract but missing from the schema.")
    if not (SCAFFOLD_ROOT / "apps" / "experiment-runner").exists():
        items.append("`apps/experiment-runner` is referenced by the contract but not present in the scaffold.")
    if not ("valid_to = now()" in fields and "insert into field_library" in fields):
        items.append("Field updates still mutate the live row directly; temporal versioning and promotion-safe edits are missing.")
    if "langgraph" not in engine:
        items.append("The engine is still a polling loop; LangGraph durability and checkpoint-based resume are missing.")
    for label in ("model", "validation", "media", "manifest"):
        if label not in ui:
            items.append(f"The admin UI does not expose a dedicated `{label}` screen required by the contract.")
    field_library_path = SCAFFOLD_ROOT / "data" / "imports" / "complete_waterfall_field_library.json"
    if field_library_path.exists():
        try:
            payload = json.loads(field_library_path.read_text(encoding="utf-8"))
            field_ids = {str(row.get("field_id", "")) for row in payload if row.get("field_id")}
            missing_deps: list[str] = []
            for row in payload:
                current_id = str(row.get("field_id", ""))
                for dep in row.get("depends_on", []) or []:
                    dep_id = str(dep)
                    if dep_id and dep_id not in field_ids:
                        missing_deps.append(f"{current_id}->{dep_id}")
            if len(payload) < 25:
                items.append(f"The imported field library is still starter-scale ({len(payload)} fields) rather than a production field set.")
            if missing_deps:
                sample = ", ".join(missing_deps[:5])
                items.append(f"The imported field library still contains unresolved dependencies: {sample}.")
        except Exception as exc:
            items.append(f"The imported field library JSON could not be validated: {exc}.")
    return items


def build_audit() -> dict[str, Any]:
    return {
        "generated_at": now_iso(),
        "contract_path": str(CONTRACT_PATH),
        "scaffold_root": str(SCAFFOLD_ROOT),
        "implemented_now": [
            "Fastify API scaffold with fields, jobs, experiments, and registry routes.",
            "PostgreSQL schema and seed files for registries, field library, content templates, compiled artifacts, jobs, media jobs, and experiment runs.",
            "Admin UI control-plane tabs for fields, graph, models, validation, jobs, experiments, media, and manifests.",
            "Field compiler with normalization and topological sort.",
            "Field-library integrity reporting at the API and DB-script layers, including template-scoped validation.",
            "Prompt renderer and starter validation package.",
            "LangGraph-backed engine workflow with a Postgres checkpointer and resumable job threads.",
            "Experiment runner and media worker services for queued experiment/media work.",
            "Docker Compose local wiring and GCP deployment mapping docs.",
        ],
        "present_capabilities": present_capabilities(),
        "missing_or_partial": missing_items(),
        "inventory_counts": {
            "readme_files": len(relative_files(README_ROOT)),
            "scaffold_files": len(relative_files(SCAFFOLD_ROOT)),
        },
    }


def build_tasks(task_count: int) -> list[dict[str, Any]]:
    expected = len(STREAMS) * len(ACTIONS) * 4
    if task_count != expected:
        raise ValueError(f"Expected {expected} tasks but got {task_count}.")
    tasks: list[dict[str, Any]] = []
    seq = 1
    for stream in STREAMS:
        for focus_index, focus in enumerate(stream.focus, start=1):
            for action_index, (action_code, template) in enumerate(ACTIONS, start=1):
                objective = template.format(focus=focus)
                tasks.append(
                    {
                        "sequence": seq,
                        "task_key": f"{stream.sid}-F{focus_index:02d}-A{action_index:02d}",
                        "stream_id": stream.sid,
                        "stream_name": stream.name,
                        "focus_area": focus,
                        "action": action_code,
                        "objective": objective,
                        "current_state": stream.current,
                        "target_state": stream.target,
                        "target_paths": stream.paths,
                        "dependencies": {"previous_sequence": seq - 1 if seq > 1 else None, "sequential_only": True},
                        "acceptance_criteria": [
                            f"{focus} moves beyond the current starter implementation.",
                            "The output is captured in repo artifacts rather than only in chat.",
                            "A follow-on engineer or LLM can continue from the resulting state.",
                        ],
                        "taskbus": {
                            "task_type": "waterfall_os_step",
                            "priority": task_count - seq + 1,
                            "agent": "sequential_mcp",
                        },
                    }
                )
                seq += 1
    return tasks


def render_audit_md(audit: dict[str, Any]) -> str:
    present = "\n".join(f"- `{k}`: {'present' if v else 'missing'}" for k, v in sorted(audit["present_capabilities"].items()))
    implemented = "\n".join(f"- {x}" for x in audit["implemented_now"])
    missing = "\n".join(f"- {x}" for x in audit["missing_or_partial"])
    return (
        "# Waterfall Content OS Progress Audit\n\n"
        f"Generated: {audit['generated_at']}\n"
        f"Contract: `{audit['contract_path']}`\n"
        f"Scaffold: `{audit['scaffold_root']}`\n\n"
        "## What Exists Already\n\n"
        f"{implemented}\n\n"
        "## Capability Presence Check\n\n"
        f"{present}\n\n"
        "## Contract Gaps Or Partial Areas\n\n"
        f"{missing}\n\n"
        "## Inventory\n\n"
        f"- `readme` files scanned: {audit['inventory_counts']['readme_files']}\n"
        f"- scaffold files scanned: {audit['inventory_counts']['scaffold_files']}\n"
    )


def render_backlog_md(tasks: list[dict[str, Any]]) -> str:
    lines = [
        "# Waterfall Content OS 1000-Task Backlog",
        "",
        f"Generated: {now_iso()}",
        f"Total tasks: {len(tasks)}",
        "",
        "This backlog is sequential by design. Each task references the previous global sequence number in its payload.",
        "",
    ]
    by_stream: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        by_stream.setdefault(task["stream_id"], []).append(task)
    for stream in STREAMS:
        lines.extend(
            [
                f"## {stream.sid} {stream.name}",
                "",
                f"Current state: {stream.current}",
                f"Target state: {stream.target}",
                "",
            ]
        )
        for task in by_stream[stream.sid]:
            dep = task["dependencies"]["previous_sequence"]
            suffix = f" -> depends on {dep}" if dep else ""
            lines.append(f"- [{task['sequence']:04d}] `{task['task_key']}` {task['objective']}{suffix}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(audit: dict[str, Any], tasks: list[dict[str, Any]]) -> dict[str, Path]:
    PLANNING_DIR.mkdir(parents=True, exist_ok=True)
    outputs = {
        "audit_md": PLANNING_DIR / "WATERFALL_OS_PROGRESS_AUDIT.md",
        "audit_json": PLANNING_DIR / "WATERFALL_OS_PROGRESS_AUDIT.json",
        "backlog_json": PLANNING_DIR / "WATERFALL_OS_BACKLOG_1000.json",
        "backlog_md": PLANNING_DIR / "WATERFALL_OS_BACKLOG_1000.md",
    }
    outputs["audit_md"].write_text(render_audit_md(audit), encoding="utf-8")
    outputs["audit_json"].write_text(json.dumps(audit, indent=2), encoding="utf-8")
    outputs["backlog_json"].write_text(json.dumps({"generated_at": now_iso(), "task_count": len(tasks), "tasks": tasks}, indent=2), encoding="utf-8")
    outputs["backlog_md"].write_text(render_backlog_md(tasks), encoding="utf-8")
    return outputs


def enqueue_taskbus(tasks: list[dict[str, Any]], outputs: dict[str, Path]) -> dict[str, Any]:
    sqlite = import_from_path("sqlite_mcp_local", ROOT / ".mcp" / "sqlite_mcp.py")
    db = sqlite.TaskBusDB()
    run = db.create_run(cts_hash="waterfall-content-os-1000-task-backlog")
    task_ids: list[str] = []
    db_path = ROOT / ".ai" / "taskbus.db"
    conn = sqlite3.connect(db_path)
    try:
        now = now_iso()
        payload_rows = []
        for task in tasks:
            task_id = f"task_{uuid.uuid4().hex}"
            payload = json.dumps(task)
            payload_rows.append(
                (
                    task_id,
                    db.project_id,
                    run["run_id"],
                    "A",
                    task["taskbus"]["task_type"],
                    task["taskbus"]["task_type"],
                    task["taskbus"]["agent"],
                    "STAGED",
                    task["taskbus"]["priority"],
                    payload,
                    payload,
                    now,
                    now,
                )
            )
            task_ids.append(task_id)
        conn.executemany(
            "INSERT OR REPLACE INTO tasks (task_id, project_id, run_id, gate, task_type, role, agent, status, priority, deps, payload, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            payload_rows,
        )
        conn.commit()
    finally:
        conn.close()
    manifest = {
        "generated_at": now_iso(),
        "run_id": run["run_id"],
        "queued_task_count": len(task_ids),
        "first_task_id": task_ids[0] if task_ids else None,
        "last_task_id": task_ids[-1] if task_ids else None,
        "run_status": db.get_run_status(run["run_id"]),
        "task_storage_status": "STAGED",
        "artifacts": {k: str(v) for k, v in outputs.items()},
    }
    manifest_path = PLANNING_DIR / "WATERFALL_OS_TASKBUS_RUN.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def write_sequential_chain(run_id: str) -> dict[str, Any]:
    seq = import_from_path("sequential_thinking_local", ROOT / "sequential_thinking_persistent.py")
    server = seq.PersistentThinkingServer()
    chain_id = "waterfall_content_os_contract_backlog"
    server.start_chain(chain_id=chain_id, title="Waterfall Content OS audit and 1000-task backlog")
    thoughts = [
        "Scanned the readme contract and the Waterfall Content OS scaffold to establish current capability coverage and concrete contract gaps.",
        f"Generated reusable planning artifacts under {PLANNING_DIR}.",
        f"Queued the same 1000 tasks into the local SQLite TaskBus under run_id={run_id}.",
    ]
    for i, thought in enumerate(thoughts, start=1):
        server.add_thought(thought=thought, thought_number=i, total_thoughts=len(thoughts), next_thought_needed=i < len(thoughts))
    return {
        "chain_id": chain_id,
        "chain_path": str(ROOT / ".ai" / "sequential-thinking.json"),
        "thought_count": len(server.get_chain(chain_id).get("thoughts", [])),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-count", type=int, default=1000)
    args = parser.parse_args()
    audit = build_audit()
    tasks = build_tasks(args.task_count)
    outputs = write_outputs(audit, tasks)
    manifest = enqueue_taskbus(tasks, outputs)
    seq = write_sequential_chain(manifest["run_id"])
    print(
        json.dumps(
            {
                "generated_at": now_iso(),
                "planning_dir": str(PLANNING_DIR),
                "task_count": len(tasks),
                "run_id": manifest["run_id"],
                "queued_task_count": manifest["queued_task_count"],
                "sequential_chain": seq,
                "artifacts": {k: str(v) for k, v in outputs.items()},
                "taskbus_manifest": manifest["manifest_path"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
