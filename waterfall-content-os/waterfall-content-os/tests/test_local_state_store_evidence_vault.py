"""Tests for Persistent Per-Site Evidence Vault & Interview Sessions in `local_state_store.py` (TASK-266).

Covers:
1. SQLite table creation (`site_evidence_vault`, `site_interview_sessions`) and persistence
   across `LocalStateStore` re-instantiation inside isolated `tmp_path`.
2. `save_site_evidence(site_url, items, replace=False)`: fingerprint deduplication (in-batch
   and across calls), upsert of `verified`/`origin`, domain normalization (`www.` / bare
   domain / full URL), `replace=True` domain isolation.
3. `get_site_evidence(site_url, verified_only=False)`: canonical `first_party_evidence`
   structure, `verified_only` filtering, counts, categories, and category_counts.
4. `delete_site_evidence_item(site_url, fingerprint)` & `list_evidence_sites()`.
5. `save_interview_session(...)` & `get_latest_interview_session(site_url, keyword=None)`:
   multi-keyword history, case-insensitive lookup, `in_progress` -> `completed`, strict
   `allow_nan=False` rejection of `NaN`/`Infinity`.
6. Malformed URL (`http://[::1`, `:99999`, `:abc`, `ftp://`), null-byte/control-char,
   and invalid type guards.
7. Multi-threaded concurrency safety via `ThreadPoolExecutor`.

Strictly local PC + `tmp_path` (zero GCP, zero external network, zero paid APIs).
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import sys
import warnings
from pathlib import Path
from typing import Any

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from local_state_store import LocalStateStore  # noqa: E402
import site_discovery  # noqa: E402


def test_save_and_get_site_evidence_dedupe_replace_and_persistence(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path)
    items = [
        {
            "type": "credential",
            "statement": "Gas Safe Registered engineers (#543210) covering Greater Manchester.",
            "source": "https://www.acme-boilers.example.uk/about",
            "verified": True,
            "origin": "interview",
        },
        {
            "type": "pricing",
            "statement": "Fixed annual boiler service from £89 inc. VAT with written quote.",
            "source": "https://www.acme-boilers.example.uk/pricing",
            "verified": False,
            "origin": "extracted",
        },
        # Duplicate in-batch (same type/statement/source) should dedupe cleanly
        {
            "type": "CREDENTIAL",
            "statement": "Gas Safe Registered engineers (#543210) covering Greater Manchester.",
            "source": "https://www.acme-boilers.example.uk/about",
            "verified": False,
            "origin": "extracted",
        },
    ]

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        saved = store.save_site_evidence("https://www.Acme-Boilers.example.uk/services", items)

    assert saved["status"] == "ok"
    assert saved["domain"] == "acme-boilers.example.uk"
    assert saved["inserted_count"] == 2
    assert saved["updated_count"] == 0
    assert saved["deduped_in_batch"] == 1
    assert saved["total_count"] == 2
    assert saved["verified_count"] == 1
    assert saved["categories"] == ["credential", "pricing"]
    assert saved["updated_at_utc"].endswith("Z")

    # Verify SQLite schema directly
    assert store.evidence_db_path.is_file()
    conn = sqlite3.connect(str(store.evidence_db_path))
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "site_evidence_vault" in tables
        assert "site_interview_sessions" in tables
        row_count = conn.execute("SELECT COUNT(*) FROM site_evidence_vault").fetchone()[0]
        assert row_count == 2
    finally:
        conn.close()

    # Re-open fresh LocalStateStore on same root_dir & query with bare domain
    reloaded_store = LocalStateStore(tmp_path)
    all_ev = reloaded_store.get_site_evidence("acme-boilers.example.uk", verified_only=False)
    assert all_ev["domain"] == "acme-boilers.example.uk"
    assert all_ev["count"] == 2
    assert all_ev["total_count"] == 2
    assert all_ev["verified_count"] == 1
    assert all_ev["unverified_count"] == 1
    assert all_ev["categories"] == ["credential", "pricing"]
    assert all_ev["category_counts"] == {"credential": 1, "pricing": 1}
    assert len(all_ev["first_party_evidence"]) == 2
    for canon in all_ev["first_party_evidence"]:
        assert set(canon.keys()) == {"type", "statement", "source"}

    # Canonical items must normalize cleanly through site_discovery
    norm = site_discovery.normalize_first_party_evidence(all_ev["first_party_evidence"])
    assert norm["canonical_count"] == 2

    # verified_only=True returns only verified items
    ver_ev = reloaded_store.get_site_evidence("https://acme-boilers.example.uk/", verified_only=True)
    assert ver_ev["count"] == 1
    assert ver_ev["total_count"] == 2
    assert ver_ev["verified_count"] == 1
    assert ver_ev["categories"] == ["credential"]
    assert ver_ev["items"][0]["verified"] is True

    # Upsert existing item to mark verified=True & add a second domain
    upserted = reloaded_store.save_site_evidence(
        "https://acme-boilers.example.uk",
        [
            {
                "type": "pricing",
                "statement": "Fixed annual boiler service from £89 inc. VAT with written quote.",
                "source": "https://www.acme-boilers.example.uk/pricing",
                "verified": True,
                "origin": "interview",
            }
        ],
    )
    assert upserted["inserted_count"] == 0
    assert upserted["updated_count"] == 1
    assert upserted["verified_count"] == 2

    reloaded_store.save_site_evidence(
        "https://other-saas.example.com",
        [{"type": "measurement", "statement": "99.98% uptime SLA over 12 months.", "source": "status page", "verified": True}],
    )

    # replace=True replaces only target domain, preserving other domains
    replaced = reloaded_store.save_site_evidence(
        "https://acme-boilers.example.uk",
        [{"type": "case_study", "statement": "Replaced 24kW combi boiler in Didsbury in 5 hours.", "source": "job log", "verified": True}],
        replace=True,
    )
    assert replaced["total_count"] == 1
    assert replaced["categories"] == ["case_study"]
    assert reloaded_store.get_site_evidence("https://other-saas.example.com")["total_count"] == 1


def test_delete_site_evidence_item_and_list_evidence_sites(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path)
    saved = store.save_site_evidence(
        "https://alpha.example.com",
        [
            {"type": "credential", "statement": "ISO 27001 certified.", "source": "trust center", "verified": True},
            {"type": "testimonial", "statement": "Cut deployment time by 40%.", "source": "G2", "verified": False},
        ],
    )
    fp_to_delete = saved["items"][0]["fingerprint"]

    del_ok = store.delete_site_evidence_item("https://www.alpha.example.com/about", fp_to_delete)
    assert del_ok["deleted"] is True
    assert del_ok["remaining_count"] == 1

    del_missing = store.delete_site_evidence_item("https://alpha.example.com", "deadbeef00000000")
    assert del_missing["deleted"] is False
    assert del_missing["remaining_count"] == 1

    # Add a site that only has an interview session (no vault evidence yet)
    store.save_interview_session(
        "https://beta.example.org",
        "cloud migration audit",
        questions=[{"id": "q1", "category": "case_study", "question": "Share one migration outcome."}],
        answers=[],
        status="in_progress",
    )

    sites = store.list_evidence_sites()
    by_dom = {s["domain"]: s for s in sites}
    assert "alpha.example.com" in by_dom
    assert by_dom["alpha.example.com"]["evidence_count"] == 1
    assert by_dom["alpha.example.com"]["interview_session_count"] == 0
    assert "beta.example.org" in by_dom
    assert by_dom["beta.example.org"]["evidence_count"] == 0
    assert by_dom["beta.example.org"]["interview_session_count"] == 1


def test_interview_sessions_save_and_get_latest(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path)
    assert store.get_latest_interview_session("https://acme.example.com") is None

    s1 = store.save_interview_session(
        "https://www.acme.example.com/services",
        "Boiler Repair Manchester",
        questions=[{"id": "q1", "category": "pricing", "question": "What is your call-out fee?"}],
        answers={"q1": ""},
        status="in_progress",
    )
    assert s1["session_id"] >= 1
    assert s1["domain"] == "acme.example.com"
    assert s1["status"] == "in_progress"

    s2 = store.save_interview_session(
        "https://acme.example.com",
        "boiler repair manchester",
        questions=[{"id": "q1", "category": "pricing", "question": "What is your call-out fee?"}],
        answers={"q1": "£75 fixed diagnostic call-out."},
        status="completed",
    )
    assert s2["session_id"] > s1["session_id"]

    s3 = store.save_interview_session(
        "https://acme.example.com",
        "heat pump installation",
        questions=[{"id": "q1", "category": "credential", "question": "Are you MCS certified?"}],
        answers=[{"id": "q1", "answer": "Yes, MCS #98765."}],
        status="in_progress",
    )

    latest_any = store.get_latest_interview_session("acme.example.com")
    assert latest_any is not None
    assert latest_any["session_id"] == s3["session_id"]
    assert latest_any["keyword"] == "heat pump installation"

    latest_boiler = store.get_latest_interview_session("https://acme.example.com", keyword="BOILER REPAIR MANCHESTER")
    assert latest_boiler is not None
    assert latest_boiler["session_id"] == s2["session_id"]
    assert latest_boiler["status"] == "completed"
    assert latest_boiler["answers"] == {"q1": "£75 fixed diagnostic call-out."}

    assert store.get_latest_interview_session("https://acme.example.com", keyword="nonexistent keyword") is None

    # Non-finite floats in questions/answers must be rejected (allow_nan=False)
    with pytest.raises(ValueError):
        store.save_interview_session(
            "https://acme.example.com",
            "nan test",
            questions=[{"score": float("nan")}],
            answers=[],
        )
    with pytest.raises(ValueError):
        store.save_interview_session(
            "https://acme.example.com",
            "inf test",
            questions=[],
            answers={"latency": float("inf")},
        )


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "http://[::1",
        "http://example.com:99999",
        "http://example.com:abc",
        "ftp://example.com/resource",
        "https://example.com/\x00bad",
        "https://example.com/\r\nX:1",
        "https://bad host.example.com",
    ],
)
def test_malformed_site_urls_rejected_cleanly(tmp_path: Path, bad_url: str) -> None:
    store = LocalStateStore(tmp_path)
    with pytest.raises(ValueError):
        store.save_site_evidence(bad_url, [])
    with pytest.raises(ValueError):
        store.get_site_evidence(bad_url)
    with pytest.raises(ValueError):
        store.save_interview_session(bad_url, "kw", [], [])


def test_invalid_inputs_and_null_byte_guards(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path)
    with pytest.raises(ValueError):
        store.save_site_evidence("https://acme.example.com", "not-a-list")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        store.save_site_evidence("https://acme.example.com", [{"statement": "bad\x00value"}])
    with pytest.raises(ValueError):
        store.delete_site_evidence_item("https://acme.example.com", "")
    with pytest.raises(ValueError):
        store.delete_site_evidence_item("https://acme.example.com", "abc\x00def")
    with pytest.raises(ValueError):
        store.save_interview_session("https://acme.example.com", "", [], [])
    with pytest.raises(ValueError):
        store.save_interview_session("https://acme.example.com", "kw\x00", [], [])
    with pytest.raises(ValueError):
        store.save_interview_session("https://acme.example.com", "kw", "not-a-list", [])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        store.save_interview_session("https://acme.example.com", "kw", [], "not-list-or-dict")  # type: ignore[arg-type]


def test_concurrent_evidence_vault_and_sessions_thread_safety(tmp_path: Path) -> None:
    store = LocalStateStore(tmp_path)

    def _worker(idx: int) -> dict[str, Any]:
        site = f"https://site-{idx % 3}.example.com"
        store.save_site_evidence(
            site,
            [
                {
                    "type": "measurement",
                    "statement": f"Measured throughput #{idx}: {100 + idx} req/s.",
                    "source": f"benchmark-{idx}",
                    "verified": idx % 2 == 0,
                    "origin": "interview",
                }
            ],
        )
        store.save_interview_session(
            site,
            f"keyword-{idx % 2}",
            questions=[{"id": f"q{idx}", "question": "Verified metric?"}],
            answers={"idx": idx},
            status="completed",
        )
        ev = store.get_site_evidence(site)
        sess = store.get_latest_interview_session(site)
        assert sess is not None
        json.dumps({"ev": ev, "sess": sess}, allow_nan=False)
        return ev

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(24)))

    assert len(results) == 24
    sites = store.list_evidence_sites()
    assert len(sites) == 3
    assert sum(s["evidence_count"] for s in sites) == 24
    assert sum(s["interview_session_count"] for s in sites) == 24


def test_local_state_store_ast_hygiene() -> None:
    target = SCRIPTS_DIR / "local_state_store.py"
    tree = ast.parse(target.read_text(encoding="utf-8"), filename=str(target))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("utcnow", "utcfromtimestamp")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("dumps", "dump"):
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            assert "allow_nan" in kw and isinstance(kw["allow_nan"], ast.Constant) and kw["allow_nan"].value is False
