"""Offline unit tests for URL-split hardening in prepare_costs_contracts_silo_shards.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "prepare_costs_contracts_silo_shards.py"


def _load_script_module() -> Any:
    spec = importlib.util.spec_from_file_location("prepare_costs_contracts_silo_shards", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_extract_live_links_skips_malformed_ipv6_urls_and_keeps_valid_links() -> None:
    mod = _load_script_module()
    html = """
    <html>
      <body>
        <a href="http://[invalid/path">Broken Bracket 1</a>
        <a href="http://[::1">Broken Bracket 2</a>
        <a href="https://[bad::host]/services/dispute-resolution">Broken Host</a>
        <a href="/services/dispute-resolution/adjudication">Adjudication</a>
        <a href="https://www.costsandcontracts.co.uk/guides/pay-less-notice">Pay Less Guide</a>
        <a href="https://example.com/external">External</a>
        <a href="#section">Anchor</a>
        <a href="/services/dispute-resolution/adjudication?utm_source=test">Query Skipped</a>
      </body>
    </html>
    """

    items = mod.extract_live_links(html)
    by_path = {item["url_path"]: item for item in items}

    assert "/" in by_path
    assert "/overview" in by_path
    assert "/services/dispute-resolution/adjudication" in by_path
    assert "/guides/pay-less-notice" in by_path
    assert by_path["/services/dispute-resolution/adjudication"]["anchor_label"] == "Adjudication"
    assert by_path["/services/dispute-resolution/adjudication"]["shard_id"] == 1
    assert by_path["/guides/pay-less-notice"]["canonical_url"] == (
        "https://www.costsandcontracts.co.uk/guides/pay-less-notice"
    )
    assert by_path["/guides/pay-less-notice"]["shard_id"] == 10
    assert len(by_path) == 4


def test_audit_single_live_page_skips_malformed_ipv6_urls_with_mocked_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = _load_script_module()
    target_url = "https://www.costsandcontracts.co.uk/services/dispute-resolution/adjudication"
    page_html = """
    <html lang="en">
      <head>
        <title>Construction Adjudication | Costs &amp; Contracts</title>
        <meta name="description" content="Specialist UK construction adjudication representation." />
      </head>
      <body>
        <h1>Construction Adjudication</h1>
        <p>Expert advice on adjudication notices, referrals, and enforcement.</p>
        <a href="http://[invalid/path">Malformed IPv6</a>
        <a href="https://[::1/broken">Unclosed IPv6</a>
        <a href="/services/dispute-resolution/smash-and-grab">Smash and Grab</a>
        <a href="https://www.costsandcontracts.co.uk/services/contract-management/nec4">NEC4</a>
        <a href="https://otherdomain.co.uk/article">External</a>
      </body>
    </html>
    """

    def _fake_fetch_html(url: str) -> tuple[int, str, str]:
        assert url == target_url
        return 200, page_html, target_url

    monkeypatch.setattr(mod, "fetch_html", _fake_fetch_html)

    entry = {
        "url_path": "/services/dispute-resolution/adjudication",
        "canonical_url": target_url,
        "anchor_label": "Adjudication",
        "page_role": "commercial_subservice",
        "dev_status": "live_unpublished_dev",
        "shard_id": 1,
        "silo_group": "services/dispute-resolution",
    }

    result = mod.audit_single_live_page(entry)

    assert result["fetch_status"] == "ok"
    assert result["status_code"] == 200
    assert result["audit_error"] is None
    assert result["same_silo_links"] == 1
    assert result["cross_silo_links"] == 1
    assert result["same_silo_targets"] == ["/services/dispute-resolution/smash-and-grab"]
    assert result["cross_silo_targets_sample"] == ["/services/contract-management/nec4"]
    assert result["parsed_audit"]["same_silo_links"] == 1
    assert result["parsed_audit"]["cross_silo_links"] == 1
