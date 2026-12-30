#!/usr/bin/env python3
"""
Regression tests for TASK-155 hardening on:
  - `scripts/local_cms_exporter.py`
  - `scripts/local_graph_endpoints.py`

100% offline, zero GCP / network / paid API calls.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest import mock

WATERFALL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = WATERFALL_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_script(module_name: str, filename: str) -> Any:
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


exporter = _load_script("task155_local_cms_exporter", "local_cms_exporter.py")
graph_endpoints = _load_script("task155_local_graph_endpoints", "local_graph_endpoints.py")

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def _write_article_dir(
    article_dir: Path,
    *,
    slug: str,
    keyword: str,
    title: str,
    description: str,
    canonical_url: str,
    archetype: str = "informational_blog",
    seo_head_extra: dict[str, Any] | None = None,
    summary_extra: dict[str, Any] | None = None,
) -> None:
    article_dir.mkdir(parents=True, exist_ok=True)
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": title,
                "url": canonical_url,
            }
        ],
    }
    canonical_tag = f'<link rel="canonical" href="{canonical_url}">' if canonical_url else ""
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="description" content="{description}">
{canonical_tag}
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(graph)}</script>
</head>
<body>
<main>
  <h1>{title}</h1>
  <h2>Overview</h2>
  <p>Verified practitioner notes for {keyword}.</p>
</main>
</body>
</html>
"""
    md_doc = f"# {title}\n\n## Overview\n\nVerified practitioner notes for {keyword}.\n"
    seo_head: dict[str, Any] = {
        "title": title,
        "description": description,
        "canonical_url": canonical_url,
        "slug": slug,
    }
    if seo_head_extra:
        seo_head.update(seo_head_extra)

    summary_data: dict[str, Any] = {
        "status": "PASS",
        "keyword": keyword,
        "archetype": archetype,
        "slug": slug,
        "seo_title": title,
        "canonical_url": canonical_url,
    }
    if summary_extra:
        summary_data.update(summary_extra)

    (article_dir / "article.html").write_text(html_doc, encoding="utf-8")
    (article_dir / "article.md").write_text(md_doc, encoding="utf-8")
    (article_dir / "seo_head.json").write_text(json.dumps(seo_head, indent=2), encoding="utf-8")
    (article_dir / "schema_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")
    (article_dir / "audit_and_score.json").write_text(
        json.dumps({"masterpiece_score": {"composite_score": 94.0, "tier": "MASTERPIECE"}}, indent=2),
        encoding="utf-8",
    )
    (article_dir / "summary.json").write_text(json.dumps(summary_data, indent=2), encoding="utf-8")


def _parse_frontmatter_lines(mdx_text: str) -> list[str]:
    assert mdx_text.startswith("---\n"), f"MDX missing opening frontmatter delimiter: {mdx_text[:80]!r}"
    parts = mdx_text.split("\n---\n", 1)
    assert len(parts) == 2, "MDX missing closing frontmatter delimiter"
    return parts[0].splitlines()[1:]


class TestLocalCMSExporterHardening(unittest.TestCase):
    def test_mdx_frontmatter_escapes_backslashes_newlines_control_chars_and_blocks_injection(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_yaml_") as tmp:
            tmp_path = Path(tmp)
            article_dir = tmp_path / "yaml_inject"
            out_dir = tmp_path / "release_pack"

            injected_title = 'Ops "Guide" \\\\ C:\\temp\ndraft: false\r\n---\u2028\u2029\x00\x85extra'
            injected_desc = 'Line1\nfoo: "bar"\\baz\rLine2'
            injected_kw = 'finops "cost" \\ metric\ndraft: false'
            injected_arch = 'technical_deep_dive\ndraft: false'

            _write_article_dir(
                article_dir,
                slug="ops-guide-yaml-safe",
                keyword=injected_kw,
                title=injected_title,
                description=injected_desc,
                canonical_url="https://ops.cloudledger.io/ops-guide-yaml-safe",
                archetype=injected_arch,
            )

            manifest = exporter.export_local_cms_release_pack(
                input_dir=article_dir,
                output_dir=out_dir,
                strict_seo_audit=False,
            )
            self.assertEqual(manifest["status"], "PASS")

            mdx = (out_dir / "nextjs_page.mdx").read_text(encoding="utf-8")
            fm_lines = _parse_frontmatter_lines(mdx)

            # Exactly the 7 expected frontmatter keys — no injected keys or split lines
            keys = [line.split(": ", 1)[0] for line in fm_lines]
            self.assertEqual(
                keys,
                ["title", "description", "slug", "canonical", "archetype", "keyword", "draft"],
            )
            self.assertEqual(fm_lines[-1], "draft: true")
            self.assertNotIn("draft: false", fm_lines)

            # Each string scalar must be a valid single-line JSON/YAML double-quoted string
            parsed_fm: dict[str, str] = {}
            for line in fm_lines[:-1]:
                k, raw_val = line.split(": ", 1)
                self.assertNotIn("\n", raw_val)
                self.assertNotIn("\r", raw_val)
                self.assertNotIn("\u2028", raw_val)
                self.assertNotIn("\u2029", raw_val)
                self.assertNotIn("\u0085", raw_val)
                self.assertNotIn("\x00", raw_val)
                parsed_fm[k] = json.loads(raw_val)

            self.assertEqual(parsed_fm["title"], injected_title.replace("\x00", ""))
            self.assertEqual(parsed_fm["description"], injected_desc)
            self.assertEqual(parsed_fm["keyword"], injected_kw)
            self.assertEqual(parsed_fm["archetype"], injected_arch)
            self.assertEqual(parsed_fm["canonical"], "https://ops.cloudledger.io/ops-guide-yaml-safe")

            # llms.txt entry stays single-line despite multiline title/description
            llms_lines = [
                ln for ln in (out_dir / "llms.txt").read_text(encoding="utf-8").splitlines()
                if ln.startswith("- [")
            ]
            self.assertEqual(len(llms_lines), 1)
            self.assertIn("https://ops.cloudledger.io/ops-guide-yaml-safe", llms_lines[0])

    def test_sitemap_honors_per_article_lastmod_and_omits_when_absent(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_lastmod_") as tmp:
            tmp_path = Path(tmp)
            batch_dir = tmp_path / "batch"
            out_dir = tmp_path / "release_pack"

            _write_article_dir(
                batch_dir / "01_dated_seo_head",
                slug="dated-via-seo-head",
                keyword="dated via seo head",
                title="Dated Via SEO Head",
                description="Article with explicit lastmod date.",
                canonical_url="https://docs.cloudledger.io/dated-via-seo-head",
                seo_head_extra={"lastmod": "2025-11-03"},
            )
            _write_article_dir(
                batch_dir / "02_dated_summary_ts",
                slug="dated-via-updated-at",
                keyword="dated via updated at",
                title="Dated Via Updated At",
                description="Article with ISO-8601 updated_at timestamp.",
                canonical_url="https://docs.cloudledger.io/dated-via-updated-at",
                summary_extra={"updated_at": "2026-01-19T14:22:00Z"},
            )
            _write_article_dir(
                batch_dir / "03_undated",
                slug="undated-article",
                keyword="undated article",
                title="Undated Article",
                description="Article with no verified lastmod.",
                canonical_url="https://docs.cloudledger.io/undated-article",
            )

            manifest = exporter.export_local_cms_release_pack(
                input_dir=batch_dir,
                output_dir=out_dir,
            )
            self.assertEqual(manifest["status"], "PASS")

            root = ET.fromstring((out_dir / "sitemap.xml").read_text(encoding="utf-8"))
            url_map: dict[str, str | None] = {}
            for url_el in root.findall(f"{SITEMAP_NS}url"):
                loc_el = url_el.find(f"{SITEMAP_NS}loc")
                lm_el = url_el.find(f"{SITEMAP_NS}lastmod")
                assert loc_el is not None and loc_el.text
                url_map[loc_el.text] = lm_el.text if lm_el is not None else None

            self.assertEqual(url_map["https://docs.cloudledger.io/dated-via-seo-head"], "2025-11-03")
            self.assertEqual(url_map["https://docs.cloudledger.io/dated-via-updated-at"], "2026-01-19")
            self.assertIsNone(url_map["https://docs.cloudledger.io/undated-article"])
            today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            self.assertNotIn(f"<lastmod>{today_str}</lastmod>", (out_dir / "sitemap.xml").read_text(encoding="utf-8"))

    def test_malformed_lastmod_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_bad_lastmod_") as tmp:
            tmp_path = Path(tmp)
            for idx, bad_val in enumerate(("not-a-date", "2026-02-30", 20260101)):
                art_dir = tmp_path / f"bad_{idx}"
                _write_article_dir(
                    art_dir,
                    slug=f"bad-lastmod-{idx}",
                    keyword="bad lastmod",
                    title="Bad Lastmod",
                    description="Should fail closed.",
                    canonical_url=f"https://docs.cloudledger.io/bad-lastmod-{idx}",
                    seo_head_extra={"lastmod": bad_val},
                )
                with self.assertRaises(exporter.ReleasePackValidationError):
                    exporter.export_local_cms_release_pack(
                        input_dir=art_dir,
                        output_dir=tmp_path / f"out_{idx}",
                    )

    def test_rejects_placeholder_example_origins_and_refuses_localhost_sitemap_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_origin_") as tmp:
            tmp_path = Path(tmp)
            valid_dir = tmp_path / "valid_article"
            _write_article_dir(
                valid_dir,
                slug="real-article",
                keyword="real article",
                title="Real Article",
                description="Real article metadata.",
                canonical_url="https://docs.cloudledger.io/real-article",
            )

            bad_origins = (
                "https://example.com",
                "https://www.example.com",
                "http://blog.example.org",
                "https://sub.domain.example.net",
                "https://EXAMPLE.COM.",
                "https://user:pass@docs.cloudledger.io",
                "https://docs.cloudledger.io?a=1",
                "https://docs.cloudledger.io#frag",
                "ftp://docs.cloudledger.io",
            )
            for bad_origin in bad_origins:
                with self.assertRaises(exporter.ReleasePackValidationError, msg=f"Should reject {bad_origin}"):
                    exporter.export_local_cms_release_pack(
                        input_dir=valid_dir,
                        output_dir=tmp_path / "out_bad_origin",
                        site_base_url=bad_origin,
                    )

            # Placeholder canonical inside article metadata without valid override also fails closed
            placeholder_art = tmp_path / "placeholder_canonical"
            _write_article_dir(
                placeholder_art,
                slug="placeholder-page",
                keyword="placeholder page",
                title="Placeholder Page",
                description="Uses placeholder canonical.",
                canonical_url="https://sub.example.org/placeholder-page",
            )
            with self.assertRaises(exporter.ReleasePackValidationError):
                exporter.export_local_cms_release_pack(
                    input_dir=placeholder_art,
                    output_dir=tmp_path / "out_placeholder_art",
                    strict_seo_audit=False,
                )

            # Missing canonical_url with no --site-base-url must fail closed, never emit https://localhost/{slug}
            missing_canonical_art = tmp_path / "missing_canonical"
            _write_article_dir(
                missing_canonical_art,
                slug="no-origin-page",
                keyword="no origin page",
                title="No Origin Page",
                description="No canonical URL provided.",
                canonical_url="",
            )
            out_missing = tmp_path / "out_missing_canonical"
            with self.assertRaises(exporter.ReleasePackValidationError) as ctx:
                exporter.export_local_cms_release_pack(
                    input_dir=missing_canonical_art,
                    output_dir=out_missing,
                    strict_seo_audit=False,
                )
            self.assertIn("localhost", str(ctx.exception).lower())
            self.assertFalse((out_missing / "sitemap.xml").exists())

    def test_batch_duplicate_slug_and_truncation_collision_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wf_cms_dup_") as tmp:
            tmp_path = Path(tmp)

            # 1. Normalized duplicate slug ("Kubernetes Guide" vs "kubernetes-guide")
            dup_batch = tmp_path / "dup_batch"
            _write_article_dir(
                dup_batch / "01_a",
                slug="Kubernetes Guide",
                keyword="kubernetes guide",
                title="Kubernetes Guide A",
                description="First article.",
                canonical_url="https://docs.cloudledger.io/kubernetes-guide",
            )
            _write_article_dir(
                dup_batch / "02_b",
                slug="kubernetes_guide",
                keyword="kubernetes guide",
                title="Kubernetes Guide B",
                description="Second colliding article.",
                canonical_url="https://docs.cloudledger.io/kubernetes-guide",
            )
            out_dup = tmp_path / "out_dup"
            with self.assertRaises(exporter.ReleasePackValidationError) as ctx:
                exporter.export_local_cms_release_pack(input_dir=dup_batch, output_dir=out_dup)
            self.assertIn("kubernetes-guide", str(ctx.exception))
            self.assertFalse(out_dup.exists(), "Failed batch export must not write partial output files")

            # 2. Post-_slugify 72-char truncation collision
            trunc_batch = tmp_path / "trunc_batch"
            shared_prefix = "enterprise-kubernetes-multi-region-observability-cost-allocation-guide-v"
            self.assertEqual(len(shared_prefix), 72)
            _write_article_dir(
                trunc_batch / "01_long_a",
                slug=shared_prefix + "-part-alpha",
                keyword="long slug a",
                title="Long Slug Article A",
                description="First long-slug article.",
                canonical_url="https://docs.cloudledger.io/long-a",
            )
            _write_article_dir(
                trunc_batch / "02_long_b",
                slug=shared_prefix + "-part-beta",
                keyword="long slug b",
                title="Long Slug Article B",
                description="Second long-slug article colliding after 72-char truncation.",
                canonical_url="https://docs.cloudledger.io/long-b",
            )
            out_trunc = tmp_path / "out_trunc"
            with self.assertRaises(exporter.ReleasePackValidationError) as ctx2:
                exporter.export_local_cms_release_pack(input_dir=trunc_batch, output_dir=out_trunc)
            self.assertIn(shared_prefix, str(ctx2.exception))
            self.assertFalse(out_trunc.exists())


class TestLocalGraphEndpointsHardening(unittest.TestCase):
    def _mock_runners(self) -> tuple[mock.Mock, mock.Mock, Any]:
        art_exec = mock.Mock(return_value={"status": "ok", "node_count": 6, "node_timings": []})
        ccl_exec = mock.Mock(return_value={"status": "ok", "field_id": "L2-101", "node_count": 10, "node_timings": []})
        art_mod = types.SimpleNamespace(execute_article_graph=art_exec)
        ccl_mod = types.SimpleNamespace(execute_council_graph=ccl_exec)

        def _fake_loader(mod_name: str, filename: str) -> Any:
            if filename == "run_local_langflow_article_graph.py":
                return art_mod
            if filename == "run_local_council_graph.py":
                return ccl_mod
            raise AssertionError(f"Unexpected sibling load: {mod_name} / {filename}")

        return art_exec, ccl_exec, _fake_loader

    def test_url_validation_rejects_ssrf_credentials_bad_schemes_and_non_loopback(self) -> None:
        art_exec, ccl_exec, fake_loader = self._mock_runners()
        invalid_urls: tuple[Any, ...] = (
            "file:///etc/passwd",
            "ftp://127.0.0.1:8088",
            "gopher://127.0.0.1:8088/_GET",
            "javascript:alert(1)",
            "http://user:pass@127.0.0.1:8088",
            "https://token@localhost:8088",
            "http://169.254.169.254/latest/meta-data/",
            "http://169.254.170.2/v2/credentials",
            "http://[::ffff:169.254.169.254]/latest/meta-data/",
            "http://[fe80::1]:8088/",
            "http://[fd00:ec2::254]/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://metadata.goog/computeMetadata/v1/",
            "http://100.100.100.200/latest/meta-data/",
            "http://0.0.0.0:8088",
            "http://[::]:8088",
            "http://2852039166/",
            "http://0xa9fea9fe/",
            "http://0251.0376.0251.0376/",
            "https://attacker.invalid/collect",
            "http://10.0.0.12:8088",
            "http://localhost.attacker.invalid:8088",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:8088/path\nnewline",
            12345,
            ["http://127.0.0.1:8088"],
        )

        clean_env = {
            "LOCAL_GRAPH_ALLOWED_HOSTS": "",
            "WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS": "",
        }
        with mock.patch.dict(os.environ, clean_env, clear=False), mock.patch.object(
            graph_endpoints, "_load_sibling_module", side_effect=fake_loader
        ):
            for bad_url in invalid_urls:
                c1, r1 = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {"runner_url": bad_url, "dry_run": True},
                )
                self.assertEqual(c1, 400, f"run-article should reject runner_url={bad_url!r}, got {c1}: {r1}")
                self.assertEqual(r1["status"], "error")

                c2, r2 = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "proxy_url": bad_url, "dry_run": True},
                )
                self.assertEqual(c2, 400, f"run-council should reject proxy_url={bad_url!r}, got {c2}: {r2}")
                self.assertEqual(r2["status"], "error")

        art_exec.assert_not_called()
        ccl_exec.assert_not_called()

    def test_url_validation_allows_loopback_and_explicit_allowlist_but_never_metadata(self) -> None:
        art_exec, ccl_exec, fake_loader = self._mock_runners()
        loopback_urls = (
            "http://127.0.0.1:8088",
            "http://localhost:8088/v2",
            "http://[::1]:8088",
            "https://127.0.0.1:8443",
        )
        with mock.patch.dict(
            os.environ,
            {"LOCAL_GRAPH_ALLOWED_HOSTS": "", "WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS": ""},
            clear=False,
        ), mock.patch.object(graph_endpoints, "_load_sibling_module", side_effect=fake_loader):
            for ok_url in loopback_urls:
                c1, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {"runner_url": ok_url, "dry_run": True},
                )
                self.assertEqual(c1, 200, f"run-article should allow loopback {ok_url!r}")

                c2, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "proxy_url": ok_url, "dry_run": True},
                )
                self.assertEqual(c2, 200, f"run-council should allow loopback {ok_url!r}")

        # Explicit allowlist permits named host, ignores wildcard '*', and NEVER permits metadata/link-local
        with mock.patch.dict(
            os.environ,
            {
                "LOCAL_GRAPH_ALLOWED_HOSTS": "runner.corp.local,https://proxy.corp.local:8443,*,169.254.169.254,metadata.google.internal",
                "WATERFALL_LOCAL_GRAPH_ALLOWED_HOSTS": "",
            },
            clear=False,
        ), mock.patch.object(graph_endpoints, "_load_sibling_module", side_effect=fake_loader):
            c_ok1, _ = graph_endpoints.dispatch_local_graph_request(
                "POST",
                "/v2/local-graphs/run-article",
                {"runner_url": "https://runner.corp.local:9000/v2", "dry_run": True},
            )
            self.assertEqual(c_ok1, 200)

            c_ok2, _ = graph_endpoints.dispatch_local_graph_request(
                "POST",
                "/v2/local-graphs/run-council",
                {"field_id": "L2-101", "proxy_url": "https://proxy.corp.local:8443", "dry_run": True},
            )
            self.assertEqual(c_ok2, 200)

            # Wildcard '*' must not permit arbitrary external hosts
            c_unlisted, _ = graph_endpoints.dispatch_local_graph_request(
                "POST",
                "/v2/local-graphs/run-article",
                {"runner_url": "https://unlisted.external.invalid", "dry_run": True},
            )
            self.assertEqual(c_unlisted, 400)

            # Metadata/link-local must STILL be blocked even if listed in allowlist env var
            for meta_url in (
                "http://169.254.169.254/latest/meta-data/",
                "http://metadata.google.internal/computeMetadata/v1/",
            ):
                c_meta, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "proxy_url": meta_url, "dry_run": True},
                )
                self.assertEqual(c_meta, 400, f"Metadata URL {meta_url!r} must stay blocked even when allowlisted")

    def test_strict_boolean_parsing_for_dry_run_and_flags(self) -> None:
        art_exec, ccl_exec, fake_loader = self._mock_runners()
        with mock.patch.object(graph_endpoints, "_load_sibling_module", side_effect=fake_loader):
            # False values (especially string "false" and "0") must evaluate to False, NOT True
            for raw_false in (False, "false", "FALSE", " false ", "0", 0):
                art_exec.reset_mock()
                ccl_exec.reset_mock()

                c1, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {
                        "dry_run": raw_false,
                        "defer_media": raw_false,
                        "include_raw_pipeline_state": raw_false,
                    },
                )
                self.assertEqual(c1, 200)
                kwargs1 = art_exec.call_args.kwargs
                self.assertIs(kwargs1["dry_run"], False, f"dry_run={raw_false!r} must parse as False")
                self.assertIs(kwargs1["defer_media"], False)
                self.assertIs(kwargs1["include_raw_pipeline_state"], False)

                c2, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "dry_run": raw_false},
                )
                self.assertEqual(c2, 200)
                self.assertIs(ccl_exec.call_args.kwargs["dry_run"], False)

            # True values
            for raw_true in (True, "true", "TRUE", " 1 ", "1", 1):
                art_exec.reset_mock()
                ccl_exec.reset_mock()

                c1, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {
                        "dry_run": raw_true,
                        "defer_media": raw_true,
                        "include_raw_pipeline_state": raw_true,
                    },
                )
                self.assertEqual(c1, 200)
                kwargs1 = art_exec.call_args.kwargs
                self.assertIs(kwargs1["dry_run"], True)
                self.assertIs(kwargs1["defer_media"], True)
                self.assertIs(kwargs1["include_raw_pipeline_state"], True)

                c2, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "dry_run": raw_true},
                )
                self.assertEqual(c2, 200)
                self.assertIs(ccl_exec.call_args.kwargs["dry_run"], True)

            # Invalid boolean strings/types must return HTTP 400 without invoking executors
            art_exec.reset_mock()
            ccl_exec.reset_mock()
            for bad_bool in ("yes", "no", "on", "off", "maybe", "", 2, -1, 1.0, None, [], {}):
                c1, r1 = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {"dry_run": bad_bool},
                )
                self.assertEqual(c1, 400, f"run-article should reject dry_run={bad_bool!r}, got {c1}: {r1}")

                c1b, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {"defer_media": bad_bool},
                )
                self.assertEqual(c1b, 400)

                c1c, _ = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-article",
                    {"include_raw_pipeline_state": bad_bool},
                )
                self.assertEqual(c1c, 400)

                c2, r2 = graph_endpoints.dispatch_local_graph_request(
                    "POST",
                    "/v2/local-graphs/run-council",
                    {"field_id": "L2-101", "dry_run": bad_bool},
                )
                self.assertEqual(c2, 400, f"run-council should reject dry_run={bad_bool!r}, got {c2}: {r2}")

            art_exec.assert_not_called()
            ccl_exec.assert_not_called()

    def test_http_500_responses_are_sanitized_and_do_not_leak_internal_details(self) -> None:
        secret_exc = RuntimeError(
            r"db failure at C:\Users\admin\.secrets\prod_key.json token=sk-live-SECRET999888"
        )
        art_mod = types.SimpleNamespace(execute_article_graph=mock.Mock(side_effect=secret_exc))
        ccl_mod = types.SimpleNamespace(execute_council_graph=mock.Mock(side_effect=secret_exc))

        def _fake_loader(mod_name: str, filename: str) -> Any:
            return art_mod if "article" in filename else ccl_mod

        leaked_tokens = (
            "RuntimeError",
            "C:\\Users",
            "prod_key.json",
            "sk-live-SECRET999888",
            "db failure",
        )
        with mock.patch.object(graph_endpoints, "_load_sibling_module", side_effect=_fake_loader):
            c1, r1 = graph_endpoints.dispatch_local_graph_request(
                "POST", "/v2/local-graphs/run-article", {"dry_run": True}
            )
            c2, r2 = graph_endpoints.dispatch_local_graph_request(
                "POST", "/v2/local-graphs/run-council", {"field_id": "L2-101", "dry_run": True}
            )

        for code, resp in ((c1, r1), (c2, r2)):
            self.assertEqual(code, 500)
            self.assertEqual(resp.get("status"), "error")
            serialized = json.dumps(resp)
            for token in leaked_tokens:
                self.assertNotIn(token, serialized, f"HTTP 500 leaked {token!r}: {serialized}")

        # Non-dict JSON payloads must return HTTP 400 cleanly
        c_list, r_list = graph_endpoints.dispatch_local_graph_request(
            "POST", "/v2/local-graphs/run-article", ["not", "an", "object"]  # type: ignore[arg-type]
        )
        self.assertEqual(c_list, 400)
        self.assertEqual(r_list["status"], "error")


if __name__ == "__main__":
    unittest.main()
