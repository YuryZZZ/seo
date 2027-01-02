#!/usr/bin/env python3
"""Offline tests for scripts/search_silo_pages.py (Search Silo GCS reader + contract gate)."""

from __future__ import annotations

import copy
import io
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = APP_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import search_silo_pages as ssp  # noqa: E402


def _make_valid_page(
    page_id: str,
    *,
    keyword: str,
    priority: str = "medium",
    label: str | None = None,
    first_party_evidence: list[dict[str, Any]] | None = None,
    site_url: str | None = None,
) -> dict[str, Any]:
    ui: dict[str, Any] = {
        "raw_brief": (
            f"Site: Example building company for {keyword}. "
            f"Page type: main_service_page. "
            f"Main keyword: {keyword}. "
            f"Topics: Overview of {keyword}; Pricing and timelines; Frequently asked questions. "
            f"Target outcome: request a quote. "
            f"Market: United Kingdom, en. Areas: Leeds."
        ),
        "first_party_evidence": copy.deepcopy(first_party_evidence)
        if first_party_evidence is not None
        else [],
    }
    if site_url is not None:
        ui["site_url"] = site_url

    return {
        "_meta": {
            "label": label or keyword,
            "created_at": "2027-01-01T17:11:38+00:00",
            "map_page": page_id,
            "priority": priority,
            "synthetic": False,
        },
        "user_input": ui,
        "research_brief": {
            "keyword": keyword,
            "own_domain": "example-site.project",
            "country": "gb",
            "generated_at": "2027-01-01T17:11:38+00:00",
            "data_completeness": {
                "serp": True,
                "competitor_pages": True,
                "owned_metrics": False,
                "ai_citations": False,
            },
            "serp": {
                "engines": {
                    "brave": [
                        {
                            "position": 1,
                            "url": "https://competitor-a.co.uk/guide",
                            "domain": "competitor-a.co.uk",
                            "title": f"{keyword} competitor",
                        }
                    ]
                },
                "people_also_ask": [],
                "related_searches": [],
            },
            "own": {
                "positions": {},
                "ranking_url": None,
                "search_console": None,
                "ai_feature_clicks": None,
            },
            "competitors": [
                {
                    "domain": "competitor-a.co.uk",
                    "best_position": 1,
                    "url": "https://competitor-a.co.uk/guide",
                    "word_count": 1500,
                    "h2_count": 8,
                    "schema_types": ["WebPage"],
                    "has_author": False,
                    "date_modified": "",
                }
            ],
            "benchmark": {
                "word_count": 1500.0,
                "h2_count": 8.0,
                "h3_count": 4.0,
                "images": 6.0,
                "internal_links": 12.0,
                "external_links": 2.0,
                "tables": 0.0,
                "lists": 4.0,
                "videos": 0.0,
                "common_schema_types": ["WebPage"],
                "share_with_author": 0.0,
                "share_with_dates": 0.0,
            },
            "gaps": [
                {
                    "issue": "not_ranking",
                    "detail": "own site absent from top 10 on every engine checked",
                }
            ],
            "ai_citations": {},
            "missing_data": [
                "no People Also Ask stored for this keyword",
                "no Search Console rows for this keyword",
            ],
        },
    }


class FakeBucket:
    """In-memory fake GCS JSON API responder for offline tests."""

    def __init__(
        self,
        *,
        bucket: str = "test-bucket",
        refuse_status: int | None = None,
    ) -> None:
        self.bucket = bucket
        self.refuse_status = refuse_status
        self.objects: dict[str, tuple[str, bytes]] = {}
        self.requested_urls: list[str] = []

    def put_json(self, object_name: str, payload: Any, *, generation: str = "1001") -> None:
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.objects[object_name] = (generation, raw)

    def put_raw(self, object_name: str, raw: bytes, *, generation: str = "1001") -> None:
        self.objects[object_name] = (generation, raw)

    def fetcher(self, url: str) -> tuple[int, bytes]:
        self.requested_urls.append(url)
        if self.refuse_status is not None:
            return self.refuse_status, json.dumps({"error": {"code": self.refuse_status}}).encode("utf-8")

        parsed = urllib.parse.urlsplit(url)
        prefix_path = f"/storage/v1/b/{urllib.parse.quote(self.bucket, safe='')}/o"
        if parsed.path == prefix_path:
            qs = urllib.parse.parse_qs(parsed.query)
            prefix = (qs.get("prefix") or [""])[0]
            items = [
                {"name": name, "generation": gen}
                for name, (gen, _) in sorted(self.objects.items())
                if name.startswith(prefix)
            ]
            return 200, json.dumps({"kind": "storage#objects", "items": items}).encode("utf-8")

        if parsed.path.startswith(prefix_path + "/"):
            encoded_name = parsed.path[len(prefix_path) + 1 :]
            obj_name = urllib.parse.unquote(encoded_name)
            if obj_name not in self.objects:
                return 404, b'{"error": {"code": 404, "message": "Not Found"}}'
            gen, raw = self.objects[obj_name]
            qs = urllib.parse.parse_qs(parsed.query)
            if (qs.get("alt") or [""])[0] == "media":
                return 200, raw
            return 200, json.dumps({"name": obj_name, "generation": gen}).encode("utf-8")

        return 404, b"{}"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_real_sample_passes_contract_check() -> None:
    sample_path = REPO_ROOT / "silo-app" / "imported" / "page-loft-conversion-leeds.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    assert ssp.check_handoff_page(sample) == []


def test_new_page_dry_run_vs_go_and_records_generation(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "acme.project"
    page_data = _make_valid_page("loft-guide", keyword="loft conversion guide", priority="high")
    fb.put_json(
        f"briefs/{project}/content_map.json",
        {
            "site": project,
            "pages": [
                {
                    "id": "loft-guide",
                    "topic": "Loft conversion guide",
                    "primary_keyword": "loft conversion guide",
                    "priority": "high",
                    "points": 6,
                }
            ],
            "handoff_problems": {},
        },
        generation="10",
    )
    fb.put_json(f"briefs/{project}/page-loft-guide.json", page_data, generation="gen-501")
    state_file = tmp_path / "state.json"

    called: list[dict[str, Any]] = []

    def _fake_gen(**kwargs: Any) -> dict[str, Any]:
        called.append(kwargs)
        return {"status": "PASS"}

    # Dry-run default: must NOT invoke generator and must NOT write state file
    dry_report = ssp.run_project(
        project,
        bucket=fb.bucket,
        state_path=state_file,
        output_dir=tmp_path / "out",
        fetcher=fb.fetcher,
        generator=_fake_gen,
    )
    assert dry_report["dry_run"] is True
    assert dry_report["counts"] == {"processed": 0, "would_process": 1, "skipped": 0, "failed": 0}
    assert dry_report["pages"][0]["action"] == "WOULD_PROCESS"
    assert dry_report["pages"][0]["generation"] == "gen-501"
    assert called == []
    assert not state_file.exists()

    # --go mode: invokes generator with verbatim user_input & research_brief and records generation
    go_report = ssp.run_project(
        project,
        go=True,
        bucket=fb.bucket,
        state_path=state_file,
        output_dir=tmp_path / "out",
        fetcher=fb.fetcher,
        generator=_fake_gen,
    )
    assert go_report["dry_run"] is False
    assert go_report["counts"] == {"processed": 1, "would_process": 0, "skipped": 0, "failed": 0}
    assert go_report["pages"][0]["action"] == "PROCESSED"
    assert len(called) == 1
    assert called[0]["user_input"] == page_data["user_input"]
    assert called[0]["user_input"]["first_party_evidence"] == []
    assert called[0]["research_brief"] == page_data["research_brief"]
    assert state_file.is_file()

    saved_state = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved_state["projects"][project]["loft-guide"]["generation"] == "gen-501"


def test_unchanged_page_skipped_and_changed_generation_reprocessed(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "acme.project"
    page_data = _make_valid_page("loft-guide", keyword="loft conversion guide", priority="high")
    fb.put_json(
        f"briefs/{project}/content_map.json",
        {"pages": [{"id": "loft-guide", "topic": "Loft guide", "priority": "high", "points": 5}]},
    )
    fb.put_json(f"briefs/{project}/page-loft-guide.json", page_data, generation="gen-100")
    state_file = tmp_path / "state.json"

    calls: list[str] = []

    def _gen(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs["page_id"])
        return {"status": "PASS"}

    # First --go processes gen-100
    r1 = ssp.run_project(
        project, go=True, bucket=fb.bucket, state_path=state_file, fetcher=fb.fetcher, generator=_gen
    )
    assert r1["counts"]["processed"] == 1
    assert calls == ["loft-guide"]

    # Second --go with same generation skips without calling generator
    listed = ssp.list_pages(project, bucket=fb.bucket, fetcher=fb.fetcher, state_path=state_file)
    assert len(listed) == 1
    assert listed[0]["processed"] is True
    assert listed[0]["generation"] == "gen-100"

    r2 = ssp.run_project(
        project, go=True, bucket=fb.bucket, state_path=state_file, fetcher=fb.fetcher, generator=_gen
    )
    assert r2["counts"]["skipped"] == 1
    assert r2["pages"][0]["action"] == "SKIP"
    assert "unchanged generation gen-100" in r2["pages"][0]["reasons"][0]
    assert calls == ["loft-guide"]

    # Update object generation -> list_pages marks processed=False and --go re-processes
    fb.put_json(f"briefs/{project}/page-loft-guide.json", page_data, generation="gen-200")
    listed_changed = ssp.list_pages(project, bucket=fb.bucket, fetcher=fb.fetcher, state_path=state_file)
    assert listed_changed[0]["processed"] is False
    assert listed_changed[0]["generation"] == "gen-200"

    r3 = ssp.run_project(
        project, go=True, bucket=fb.bucket, state_path=state_file, fetcher=fb.fetcher, generator=_gen
    )
    assert r3["counts"]["processed"] == 1
    assert calls == ["loft-guide", "loft-guide"]
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["projects"][project]["loft-guide"]["generation"] == "gen-200"


def test_page_with_handoff_problems_and_malformed_case_skipped(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "acme.project"

    good_page = _make_valid_page("good-page", keyword="good page", priority="medium")
    flagged_by_filename = _make_valid_page("flagged-file", keyword="flagged file", priority="high")
    flagged_by_id = _make_valid_page("flagged-id", keyword="flagged id", priority="high")

    malformed_page = _make_valid_page("bad-contract", keyword="bad contract", priority="high")
    malformed_page["user_input"]["raw_brief"] = malformed_page["user_input"]["raw_brief"].replace(
        "Pricing and timelines", "overview of bad contract"
    )
    malformed_page["user_input"]["first_party_evidence"] = [
        {"type": "owner_statement", "statement": "TODO fill this in", "source": "someone else"}
    ]
    malformed_page["research_brief"]["data_completeness"]["serp"] = False

    fb.put_json(
        f"briefs/{project}/content_map.json",
        {
            "pages": [
                {"id": "flagged-file", "topic": "Flagged file", "priority": "high", "points": 7},
                {"id": "flagged-id", "topic": "Flagged id", "priority": "high", "points": 6},
                {"id": "bad-contract", "topic": "Bad contract", "priority": "high", "points": 5},
                {"id": "good-page", "topic": "Good page", "priority": "medium", "points": 4},
            ],
            "handoff_problems": {
                "page-flagged-file.json": ["Main keyword in raw_brief is missing."],
                "flagged-id": ["Section name repeated in Topics."],
            },
        },
    )
    fb.put_json(f"briefs/{project}/page-flagged-file.json", flagged_by_filename, generation="g1")
    fb.put_json(f"briefs/{project}/page-flagged-id.json", flagged_by_id, generation="g2")
    fb.put_json(f"briefs/{project}/page-bad-contract.json", malformed_page, generation="g3")
    fb.put_json(f"briefs/{project}/page-good-page.json", good_page, generation="g4")

    generated: list[str] = []

    def _gen(**kwargs: Any) -> dict[str, Any]:
        generated.append(kwargs["page_id"])
        return {"status": "PASS"}

    report = ssp.run_project(
        project,
        go=True,
        bucket=fb.bucket,
        state_path=tmp_path / "state.json",
        fetcher=fb.fetcher,
        generator=_gen,
    )
    assert generated == ["good-page"]
    assert report["counts"] == {"processed": 1, "would_process": 0, "skipped": 3, "failed": 0}

    by_id = {p["id"]: p for p in report["pages"]}
    assert by_id["flagged-file"]["action"] == "SKIP"
    assert "Main keyword in raw_brief is missing." in by_id["flagged-file"]["reasons"]
    assert by_id["flagged-id"]["action"] == "SKIP"
    assert "Section name repeated in Topics." in by_id["flagged-id"]["reasons"]

    assert by_id["bad-contract"]["action"] == "SKIP"
    bad_reasons = " | ".join(by_id["bad-contract"]["reasons"])
    assert "appears more than once in Topics" in bad_reasons
    assert "does not say it was entered by the site owner" in bad_reasons
    assert "placeholder text 'TODO'" in bad_reasons
    assert "data_completeness.serp is False" in bad_reasons


def test_empty_project_returns_empty_without_error(tmp_path: Path) -> None:
    fb = FakeBucket()
    pages = ssp.list_pages(
        "empty.project",
        bucket=fb.bucket,
        fetcher=fb.fetcher,
        state_path=tmp_path / "state.json",
    )
    assert pages == []

    report = ssp.run_project(
        "empty.project",
        bucket=fb.bucket,
        state_path=tmp_path / "state.json",
        fetcher=fb.fetcher,
    )
    assert report["total_in_map"] == 0
    assert report["selected"] == 0
    assert report["pages"] == []
    assert report["counts"] == {"processed": 0, "would_process": 0, "skipped": 0, "failed": 0}


def test_bucket_refuses_access_403_raises_clean_error_naming_account(tmp_path: Path) -> None:
    fb = FakeBucket(bucket="redbuilt-websites-search-silo", refuse_status=403)
    acct = "waterfall-reader@example-proj.iam.gserviceaccount.com"

    with pytest.raises(ssp.BucketAccessDeniedError) as exc_info:
        ssp.list_pages(
            "example.project",
            bucket="redbuilt-websites-search-silo",
            fetcher=fb.fetcher,
            state_path=tmp_path / "state.json",
            account_resolver=lambda: acct,
        )
    msg = str(exc_info.value)
    assert "403" in msg
    assert acct in msg
    assert "SERVICE ACCOUNT NEEDED:" in msg
    assert "redbuilt-websites-search-silo" in msg

    # Verify CLI exits 2 and prints the account email cleanly on stderr
    stderr_buf = io.StringIO()
    with mock.patch("search_silo_pages._gcs_http_get", return_value=(403, b"Forbidden")), mock.patch(
        "search_silo_pages.get_active_gcp_account", return_value=acct
    ), mock.patch("sys.stderr", stderr_buf):
        rc = ssp.main(["run", "example.project", "--state-file", str(tmp_path / "state.json")])
    assert rc == 2
    assert acct in stderr_buf.getvalue()
    assert "SERVICE ACCOUNT NEEDED:" in stderr_buf.getvalue()


def test_priority_ordering_and_filters(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "order.project"
    pages_spec = [
        ("low-z", "low", 1),
        ("med-3", "medium", 3),
        ("high-5", "high", 5),
        ("low-a", "low", 2),
        ("high-9", "high", 9),
        ("med-4", "medium", 4),
    ]
    fb.put_json(
        f"briefs/{project}/content_map.json",
        {
            "pages": [
                {"id": pid, "topic": pid, "priority": prio, "points": pts}
                for pid, prio, pts in pages_spec
            ]
        },
    )
    for pid, prio, _ in pages_spec:
        fb.put_json(
            f"briefs/{project}/page-{pid}.json",
            _make_valid_page(pid, keyword=f"kw {pid}", priority=prio),
            generation=f"gen-{pid}",
        )

    listed = ssp.list_pages(
        project, bucket=fb.bucket, fetcher=fb.fetcher, state_path=tmp_path / "state.json"
    )
    assert [p["id"] for p in listed] == [
        "high-9",
        "high-5",
        "med-4",
        "med-3",
        "low-a",
        "low-z",
    ]

    # --priority filter
    med_only = ssp.run_project(
        project,
        priority="medium",
        bucket=fb.bucket,
        state_path=tmp_path / "state.json",
        fetcher=fb.fetcher,
    )
    assert [p["id"] for p in med_only["pages"]] == ["med-4", "med-3"]

    # --page filter
    single_only = ssp.run_project(
        project,
        page_id="low-a",
        bucket=fb.bucket,
        state_path=tmp_path / "state.json",
        fetcher=fb.fetcher,
    )
    assert [p["id"] for p in single_only["pages"]] == ["low-a"]


def test_load_page_preserves_empty_first_party_evidence_and_research_brief_verbatim(
    tmp_path: Path,
) -> None:
    fb = FakeBucket()
    project = "verbatim.project"
    original = _make_valid_page(
        "loft-leeds",
        keyword="loft conversion leeds",
        priority="medium",
        first_party_evidence=[],
    )
    fb.put_json(
        f"briefs/{project}/page-loft-leeds.json",
        original,
        generation="gen-777",
    )

    loaded = ssp.load_page(project, "loft-leeds", bucket=fb.bucket, fetcher=fb.fetcher)
    assert loaded["generation"] == "gen-777"
    assert loaded["user_input"] == original["user_input"]
    assert loaded["user_input"]["first_party_evidence"] == []
    assert loaded["research_brief"] == original["research_brief"]


def test_load_page_rejects_non_finite_json(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "nan.project"
    fb.put_raw(
        f"briefs/{project}/page-bad.json",
        b'{"_meta": {}, "user_input": {}, "research_brief": {"val": NaN}}',
        generation="1",
    )
    with pytest.raises(ssp.SearchSiloError, match="Non-finite JSON constant"):
        ssp.load_page(project, "bad", bucket=fb.bucket, fetcher=fb.fetcher)


def test_go_failure_does_not_record_generation(tmp_path: Path) -> None:
    fb = FakeBucket()
    project = "fail.project"
    fb.put_json(
        f"briefs/{project}/content_map.json",
        {"pages": [{"id": "p1", "topic": "P1", "priority": "high", "points": 5}]},
    )
    fb.put_json(
        f"briefs/{project}/page-p1.json",
        _make_valid_page("p1", keyword="p1 keyword", priority="high"),
        generation="gen-fail-1",
    )
    state_file = tmp_path / "state.json"

    def _failing_gen(**kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("LLM endpoint timeout")

    report = ssp.run_project(
        project,
        go=True,
        bucket=fb.bucket,
        state_path=state_file,
        fetcher=fb.fetcher,
        generator=_failing_gen,
    )
    assert report["counts"] == {"processed": 0, "would_process": 0, "skipped": 0, "failed": 1}
    assert report["pages"][0]["action"] == "FAILED"
    assert not state_file.exists()


def test_check_handoff_page_enforces_contract_rules() -> None:
    bad = _make_valid_page("p1", keyword="test kw", priority="urgent")
    bad["research_brief"]["own"]["positions"] = {"brave": 3}
    bad["research_brief"]["ai_citations"] = {
        "perplexity": {"own_cited": True, "cited_domains": ["other.co.uk"]}
    }
    bad["user_input"]["site_url"] = "example.com/no-scheme"
    problems = ssp.check_handoff_page(bad)
    joined = " | ".join(problems)
    assert "_meta.priority is 'urgent'" in joined
    assert "own.positions.brave is 3" in joined
    assert "ai_citations.perplexity.own_cited" in joined
    assert "user_input.site_url is not a web address starting with http:// or https://" in joined
