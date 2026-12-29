"""Enterprise Job Result Export & Multi-Format Serialization Engine.

Provides multi-format transformation for completed SEO/GEO pipeline results:
- Markdown with YAML frontmatter, headings, BLUF callouts, FAQs, and metadata
- Valid semantic HTML5 with <head> meta tags, JSON-LD script, and <article> structure
- Schema.org JSON-LD graph structures (Article, FAQPage, BreadcrumbList)
- Tabular CSV exports for single jobs or high-volume batches
- Normalized JSON serialization
"""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union
from uuid import UUID

from src.api.schemas import ExportFormat, JobResponse, RowPayloadResponse


class JobExportEngine:
    """Multi-format serialization engine for SEO/GEO background job results."""

    FORMAT_CONTENT_TYPES: Dict[str, str] = {
        "markdown": "text/markdown; charset=utf-8",
        "md": "text/markdown; charset=utf-8",
        "html": "text/html; charset=utf-8",
        "jsonld": "application/ld+json; charset=utf-8",
        "csv": "text/csv; charset=utf-8",
        "json": "application/json; charset=utf-8",
    }

    FORMAT_EXTENSIONS: Dict[str, str] = {
        "markdown": "md",
        "md": "md",
        "html": "html",
        "jsonld": "jsonld",
        "csv": "csv",
        "json": "json",
    }

    @classmethod
    def get_content_type(cls, export_format: Union[str, ExportFormat]) -> str:
        """Return the standard MIME content type for the given export format."""
        fmt = str(export_format).lower().replace("exportformat.", "")
        return cls.FORMAT_CONTENT_TYPES.get(fmt, "text/plain; charset=utf-8")

    @classmethod
    def get_file_extension(cls, export_format: Union[str, ExportFormat]) -> str:
        """Return the standard file extension without dot for the given export format."""
        fmt = str(export_format).lower().replace("exportformat.", "")
        return cls.FORMAT_EXTENSIONS.get(fmt, "txt")

    @classmethod
    def _normalize_job_data(cls, job: Union[JobResponse, Dict[str, Any]]) -> Dict[str, Any]:
        """Normalize JobResponse or dict into a canonical dictionary representation."""
        if hasattr(job, "model_dump"):
            data = job.model_dump(mode="python")
        elif isinstance(job, dict):
            data = dict(job)
        else:
            raise TypeError(f"Expected JobResponse or dict, got {type(job).__name__}")

        # Ensure datetime fields are converted or preserved
        for dt_field in ("created_at", "completed_at"):
            val = data.get(dt_field)
            if isinstance(val, datetime):
                data[dt_field] = val.isoformat()
            elif val is None and dt_field == "created_at":
                data[dt_field] = datetime.now(timezone.utc).isoformat()

        if isinstance(data.get("job_id"), UUID):
            data["job_id"] = str(data["job_id"])

        # Normalize result if it is a model
        res = data.get("result")
        if hasattr(res, "model_dump"):
            data["result"] = res.model_dump(mode="python")
        elif res is not None and not isinstance(res, dict):
            data["result"] = {}

        return data

    @classmethod
    def _validate_completion(cls, job_data: Dict[str, Any], allow_partial: bool = False) -> None:
        """Validate that the job has finished and has results, unless allow_partial is True."""
        status = job_data.get("status", "unknown")
        result = job_data.get("result")
        job_id = job_data.get("job_id", "unknown")

        if not allow_partial:
            if status != "completed":
                raise ValueError(
                    f"Job {job_id} is in '{status}' status and has not completed yet. "
                    f"Use allow_partial=True to export partial metadata."
                )
            if not result:
                raise ValueError(
                    f"Job {job_id} is marked '{status}' but contains no result payload to export."
                )

    @classmethod
    def to_markdown(
        cls, job: Union[JobResponse, Dict[str, Any]], allow_partial: bool = False
    ) -> str:
        """Serialize job result to production-ready Markdown with YAML frontmatter."""
        job_data = cls._normalize_job_data(job)
        cls._validate_completion(job_data, allow_partial=allow_partial)

        res = job_data.get("result") or {}
        job_id = job_data.get("job_id", "")
        status = job_data.get("status", "")
        created_at = job_data.get("created_at", "")
        completed_at = job_data.get("completed_at", "")
        priority = job_data.get("priority", 3)
        target_domain = job_data.get("target_domain", "")

        post_title = res.get("post_title") or res.get("seo_title") or f"SEO Article - {job_id}"
        seo_title = res.get("seo_title") or post_title
        meta_desc = res.get("meta_description") or ""
        focus_kw = res.get("focus_keyword") or ""
        canonical_url = res.get("canonical_url") or ""
        url_slug = res.get("url_slug") or ""
        schema_type = res.get("schema_type") or "Article"
        bluf = res.get("bluf_paragraph") or ""
        excerpt = res.get("post_excerpt") or ""
        content = res.get("post_content") or ""
        paa = res.get("paa_extraction")
        snippet_bait = res.get("snippet_bait_block")
        gaps = res.get("competitor_missing_gaps")

        lines: List[str] = ["---"]
        lines.append(f'title: "{seo_title.replace(chr(34), chr(92)+chr(34))}"')
        lines.append(f'description: "{meta_desc.replace(chr(34), chr(92)+chr(34))}"')
        lines.append(f'focus_keyword: "{focus_kw.replace(chr(34), chr(92)+chr(34))}"')
        if canonical_url:
            lines.append(f'canonical_url: "{canonical_url}"')
        if url_slug:
            lines.append(f'slug: "{url_slug}"')
        lines.append(f'schema_type: "{schema_type}"')
        lines.append(f'job_id: "{job_id}"')
        lines.append(f'status: "{status}"')
        lines.append(f'priority: {priority}')
        if target_domain:
            lines.append(f'target_domain: "{target_domain}"')
        if created_at:
            lines.append(f'created_at: "{created_at}"')
        if completed_at:
            lines.append(f'completed_at: "{completed_at}"')
        lines.append("---\n")

        if status != "completed":
            lines.append(f"> ⚠️ **Notice**: Job `{job_id}` is in `{status}` state. Output may be incomplete.\n")

        lines.append(f"# {post_title}\n")

        if bluf:
            lines.append(f"> **Summary (BLUF):** {bluf}\n")

        if excerpt and excerpt != bluf:
            lines.append(f"*{excerpt}*\n")

        if snippet_bait:
            if isinstance(snippet_bait, dict):
                sb_text = snippet_bait.get("text") or snippet_bait.get("content") or json.dumps(snippet_bait)
            else:
                sb_text = str(snippet_bait)
            lines.append(f"## Key Takeaways\n\n{sb_text}\n")

        if content:
            lines.append(f"{content}\n")

        # Render PAA FAQ Section if available
        if paa:
            lines.append("## Frequently Asked Questions\n")
            if isinstance(paa, list):
                for item in paa:
                    if isinstance(item, dict):
                        q = item.get("question") or item.get("q") or "Question"
                        a = item.get("answer") or item.get("a") or ""
                        lines.append(f"### {q}\n\n{a}\n")
                    else:
                        lines.append(f"- {str(item)}")
                lines.append("")
            elif isinstance(paa, dict):
                for q, a in paa.items():
                    lines.append(f"### {q}\n\n{a}\n")

        # Render Competitor Gaps if available
        if gaps and isinstance(gaps, list):
            lines.append("## Additional Insights\n")
            for gap in gaps:
                if isinstance(gap, dict):
                    gap_text = gap.get("topic") or gap.get("gap") or json.dumps(gap)
                else:
                    gap_text = str(gap)
                lines.append(f"- {gap_text}")
            lines.append("")

        lines.append("---\n*Generated by SEO/GEO Multi-Phase Automation Engine*")
        return "\n".join(lines)

    @classmethod
    def to_jsonld(
        cls, job: Union[JobResponse, Dict[str, Any]], allow_partial: bool = False
    ) -> Dict[str, Any]:
        """Extract and structure Schema.org JSON-LD graph objects from job result."""
        job_data = cls._normalize_job_data(job)
        cls._validate_completion(job_data, allow_partial=allow_partial)

        res = job_data.get("result") or {}
        post_title = res.get("post_title") or res.get("seo_title") or "Article"
        seo_title = res.get("seo_title") or post_title
        meta_desc = res.get("meta_description") or ""
        focus_kw = res.get("focus_keyword") or ""
        canonical_url = res.get("canonical_url") or ""
        schema_type = res.get("schema_type") or "Article"
        created_at = job_data.get("created_at") or datetime.now(timezone.utc).isoformat()
        completed_at = job_data.get("completed_at") or created_at
        schema_markup = res.get("schema_markup")

        graph: List[Dict[str, Any]] = []

        # If existing schema_markup is provided, incorporate it
        custom_markup = None
        if isinstance(schema_markup, str) and schema_markup.strip():
            try:
                custom_markup = json.loads(schema_markup)
            except Exception:
                custom_markup = None
        elif isinstance(schema_markup, dict):
            custom_markup = schema_markup

        if custom_markup:
            if isinstance(custom_markup, dict) and "@graph" in custom_markup:
                graph.extend(custom_markup["@graph"])
            elif isinstance(custom_markup, dict):
                graph.append(custom_markup)
            elif isinstance(custom_markup, list):
                graph.extend(custom_markup)

        # Ensure core Article/WebPage is in graph
        has_primary = any(item.get("@type") == schema_type for item in graph if isinstance(item, dict))
        if not has_primary:
            primary_entity: Dict[str, Any] = {
                "@type": schema_type,
                "headline": seo_title,
                "description": meta_desc,
                "datePublished": created_at,
                "dateModified": completed_at,
            }
            if canonical_url:
                primary_entity["mainEntityOfPage"] = {
                    "@type": "WebPage",
                    "@id": canonical_url,
                }
                primary_entity["url"] = canonical_url
            if focus_kw:
                primary_entity["keywords"] = focus_kw
            graph.insert(0, primary_entity)

        # Extract PAA as FAQPage if present
        paa = res.get("paa_extraction")
        if paa and not any(item.get("@type") == "FAQPage" for item in graph if isinstance(item, dict)):
            faq_entities: List[Dict[str, Any]] = []
            if isinstance(paa, list):
                for item in paa:
                    if isinstance(item, dict):
                        q = item.get("question") or item.get("q")
                        a = item.get("answer") or item.get("a") or ""
                        if q:
                            faq_entities.append({
                                "@type": "Question",
                                "name": q,
                                "acceptedAnswer": {
                                    "@type": "Answer",
                                    "text": a,
                                },
                            })
                    elif isinstance(item, str) and item.strip():
                        faq_entities.append({
                            "@type": "Question",
                            "name": item,
                            "acceptedAnswer": {
                                "@type": "Answer",
                                "text": "See full guide for comprehensive answer.",
                            },
                        })
            if faq_entities:
                graph.append({
                    "@type": "FAQPage",
                    "mainEntity": faq_entities,
                })

        return {
            "@context": "https://schema.org",
            "@graph": graph,
        }

    @classmethod
    def to_html(
        cls, job: Union[JobResponse, Dict[str, Any]], allow_partial: bool = False
    ) -> str:
        """Serialize job result to valid, semantic HTML5 with metadata and injected JSON-LD."""
        job_data = cls._normalize_job_data(job)
        cls._validate_completion(job_data, allow_partial=allow_partial)

        res = job_data.get("result") or {}
        job_id = job_data.get("job_id", "")
        status = job_data.get("status", "")
        post_title = res.get("post_title") or res.get("seo_title") or f"SEO Article - {job_id}"
        seo_title = res.get("seo_title") or post_title
        meta_desc = res.get("meta_description") or ""
        focus_kw = res.get("focus_keyword") or ""
        canonical_url = res.get("canonical_url") or ""
        bluf = res.get("bluf_paragraph") or ""
        content = res.get("post_content") or ""
        paa = res.get("paa_extraction")

        jsonld_data = cls.to_jsonld(job_data, allow_partial=allow_partial)
        jsonld_str = json.dumps(jsonld_data, indent=2)

        # Prepare content blocks
        body_blocks: List[str] = []
        if status != "completed":
            body_blocks.append(
                f'<aside class="alert alert-warning"><p><strong>Notice:</strong> Job <code>{html.escape(job_id)}</code> is in <code>{html.escape(status)}</code> state. Content may be incomplete.</p></aside>'
            )

        if bluf:
            body_blocks.append(
                f'<section class="bluf-summary"><h2>Summary (BLUF)</h2><p>{html.escape(bluf)}</p></section>'
            )

        if content:
            # If content appears to already be HTML markup, preserve it; otherwise format paragraphs
            if "<p>" in content or "<h" in content or "<div>" in content:
                body_blocks.append(f'<div class="article-content">{content}</div>')
            else:
                paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
                formatted_p = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
                body_blocks.append(f'<div class="article-content">{formatted_p}</div>')

        if paa:
            faq_html: List[str] = ['<section class="faq-section"><h2>Frequently Asked Questions</h2>']
            if isinstance(paa, list):
                for item in paa:
                    if isinstance(item, dict):
                        q = item.get("question") or item.get("q") or "Question"
                        a = item.get("answer") or item.get("a") or ""
                        faq_html.append(
                            f'<details><summary><strong>{html.escape(q)}</strong></summary><p>{html.escape(a)}</p></details>'
                        )
                    else:
                        faq_html.append(f'<p>• {html.escape(str(item))}</p>')
            faq_html.append("</section>")
            body_blocks.append("".join(faq_html))

        canonical_tag = f'<link rel="canonical" href="{html.escape(canonical_url)}">\n  ' if canonical_url else ""

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(seo_title)}</title>
  <meta name="description" content="{html.escape(meta_desc)}">
  <meta name="keywords" content="{html.escape(focus_kw)}">
  {canonical_tag}<script type="application/ld+json">
{jsonld_str}
  </script>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; color: #1a202c; max-width: 860px; margin: 0 auto; padding: 2rem 1rem; }}
    header h1 {{ font-size: 2.25rem; margin-bottom: 0.5rem; }}
    .bluf-summary {{ background-color: #f7fafc; border-left: 4px solid #3182ce; padding: 1rem; margin: 1.5rem 0; border-radius: 0 4px 4px 0; }}
    .alert-warning {{ background-color: #fffaf0; border: 1px solid #feebc8; color: #7b341e; padding: 0.75rem 1rem; border-radius: 4px; margin-bottom: 1.5rem; }}
    .faq-section details {{ margin: 0.5rem 0; padding: 0.5rem; background: #edf2f7; border-radius: 4px; }}
    footer {{ margin-top: 3rem; border-top: 1px solid #e2e8f0; padding-top: 1rem; font-size: 0.875rem; color: #718096; }}
  </style>
</head>
<body>
  <article>
    <header>
      <h1>{html.escape(post_title)}</h1>
    </header>
    <main>
      {"".join(body_blocks)}
    </main>
    <footer>
      <p>Generated by SEO/GEO Multi-Phase Automation Engine &bull; Job ID: <code>{html.escape(job_id)}</code></p>
    </footer>
  </article>
</body>
</html>"""
        return html_doc

    @classmethod
    def to_csv(
        cls,
        jobs: Union[JobResponse, Dict[str, Any], List[Union[JobResponse, Dict[str, Any]]]],
        allow_partial: bool = False,
    ) -> str:
        """Export single or multiple jobs to tabular CSV format."""
        if not isinstance(jobs, list):
            job_list = [jobs]
        else:
            job_list = jobs

        fieldnames = [
            "job_id",
            "status",
            "created_at",
            "completed_at",
            "priority",
            "target_domain",
            "post_id",
            "seo_title",
            "focus_keyword",
            "canonical_url",
            "url_slug",
            "meta_description",
            "schema_type",
            "ai_tell_score",
            "word_count",
        ]

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fieldnames, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()

        for j in job_list:
            data = cls._normalize_job_data(j)
            status = data.get("status", "unknown")
            res = data.get("result") or {}

            # If not allow_partial and incomplete, skip or raise depending on list vs single
            if not allow_partial and status != "completed":
                if len(job_list) == 1:
                    cls._validate_completion(data, allow_partial=allow_partial)
                continue

            content = res.get("post_content") or ""
            word_count = len(content.split()) if content else 0

            ai_score = res.get("ai_tell_score")
            if isinstance(ai_score, dict):
                ai_score = ai_score.get("overall") or json.dumps(ai_score)

            row = {
                "job_id": data.get("job_id", ""),
                "status": status,
                "created_at": data.get("created_at", ""),
                "completed_at": data.get("completed_at", ""),
                "priority": data.get("priority", 3),
                "target_domain": data.get("target_domain", ""),
                "post_id": res.get("post_id", ""),
                "seo_title": res.get("seo_title", ""),
                "focus_keyword": res.get("focus_keyword", ""),
                "canonical_url": res.get("canonical_url", ""),
                "url_slug": res.get("url_slug", ""),
                "meta_description": res.get("meta_description", ""),
                "schema_type": res.get("schema_type", ""),
                "ai_tell_score": ai_score if ai_score is not None else "",
                "word_count": word_count,
            }
            writer.writerow(row)

        return buffer.getvalue()

    @classmethod
    def to_json(
        cls,
        jobs: Union[JobResponse, Dict[str, Any], List[Union[JobResponse, Dict[str, Any]]]],
        allow_partial: bool = False,
    ) -> str:
        """Export job or list of jobs to formatted JSON string."""
        if isinstance(jobs, list):
            normalized_list = []
            for j in jobs:
                data = cls._normalize_job_data(j)
                if not allow_partial and data.get("status") != "completed":
                    continue
                normalized_list.append(data)
            payload = {
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "total_jobs": len(normalized_list),
                "jobs": normalized_list,
            }
            return json.dumps(payload, indent=2, default=str)
        else:
            job_data = cls._normalize_job_data(jobs)
            cls._validate_completion(job_data, allow_partial=allow_partial)
            return json.dumps(job_data, indent=2, default=str)

    @classmethod
    def export_job(
        cls,
        job: Union[JobResponse, Dict[str, Any]],
        export_format: Union[str, ExportFormat] = ExportFormat.MARKDOWN,
        allow_partial: bool = False,
        **kwargs: Any,
    ) -> Tuple[str, str]:
        """Transform a single job result into specified format and return (body, content_type)."""
        target_fmt = kwargs.get("format", export_format)
        fmt = str(target_fmt).lower().replace("exportformat.", "")
        content_type = cls.get_content_type(fmt)

        if fmt in ("markdown", "md"):
            return cls.to_markdown(job, allow_partial=allow_partial), content_type
        elif fmt == "html":
            return cls.to_html(job, allow_partial=allow_partial), content_type
        elif fmt == "jsonld":
            data = cls.to_jsonld(job, allow_partial=allow_partial)
            return json.dumps(data, indent=2), content_type
        elif fmt == "csv":
            return cls.to_csv(job, allow_partial=allow_partial), content_type
        elif fmt == "json":
            return cls.to_json(job, allow_partial=allow_partial), content_type
        else:
            raise ValueError(f"Unsupported export format '{target_fmt}'. Supported: markdown, html, jsonld, csv, json")

    @classmethod
    def export_jobs_batch(
        cls,
        jobs: List[Union[JobResponse, Dict[str, Any]]],
        export_format: Union[str, ExportFormat] = ExportFormat.CSV,
        allow_partial: bool = False,
        **kwargs: Any,
    ) -> Tuple[str, str]:
        """Transform multiple jobs into consolidated format and return (body, content_type)."""
        target_fmt = kwargs.get("format", export_format)
        fmt = str(target_fmt).lower().replace("exportformat.", "")
        content_type = cls.get_content_type(fmt)

        if fmt == "csv":
            return cls.to_csv(jobs, allow_partial=allow_partial), content_type
        elif fmt == "json":
            return cls.to_json(jobs, allow_partial=allow_partial), content_type
        elif fmt in ("markdown", "md"):
            sections = [cls.to_markdown(j, allow_partial=allow_partial) for j in jobs]
            return "\n\n---\n\n".join(sections), content_type
        elif fmt == "html":
            docs = [cls.to_html(j, allow_partial=allow_partial) for j in jobs]
            return "\n<!-- PAGE BREAK -->\n".join(docs), content_type
        elif fmt == "jsonld":
            graphs = []
            for j in jobs:
                jd = cls.to_jsonld(j, allow_partial=allow_partial)
                graphs.extend(jd.get("@graph", []))
            return json.dumps({"@context": "https://schema.org", "@graph": graphs}, indent=2), content_type
        else:
            raise ValueError(f"Unsupported batch export format '{export_format}'. Supported: csv, json, markdown, html, jsonld")
