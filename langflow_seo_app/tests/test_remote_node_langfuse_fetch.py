"""Unit tests for standalone Langfuse prompt fetch, DeepSeek Reasoner FAQ routing, and FAQ self-heal retries."""
from __future__ import annotations

import ast
import base64
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langflow_seo_app.run_flows import _DataShim, _shims

NODES_DIR = REPO_ROOT / "langflow_seo_app" / "nodes"


@pytest.fixture(autouse=True)
def _clear_prompt_cache() -> Any:
    sys.modules.pop("_langflow_seo_prompt_cache", None)
    yield
    sys.modules.pop("_langflow_seo_prompt_cache", None)


def _exec_namespace(filename: str) -> dict[str, Any]:
    code = (NODES_DIR / filename).read_text(encoding="utf-8")
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("langflow_seo_app"):
            raise AssertionError(f"{filename} must be standalone (found import from {node.module})")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("langflow_seo_app"):
                    raise AssertionError(f"{filename} must be standalone (found import {alias.name})")
    ns: dict[str, Any] = {}
    exec(compile(code, str(NODES_DIR / filename), "exec"), ns)
    return ns


def _exec_node(filename: str, class_name: str, **attrs: Any) -> Any:
    ns = _exec_namespace(filename)
    inst = ns[class_name]()
    for k, v in attrs.items():
        setattr(inst, k, v)
    return inst


class _FakeHTTPResp:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _base_live_state() -> dict[str, Any]:
    return {
        "dry_run": False,
        "brief": {
            "main_keyword": "uk construction adjudication and contract advisory",
            "brand_name": "Costs & Contracts",
            "site_base_url": "https://costsandcontracts.co.uk",
            "overall_site_description": "Specialist UK construction adjudication and JCT 2016/2024 contract advisory.",
            "engagement_flow_rule": "Free confidential enquiry and written fee proposal before paid work.",
            "source_text": "JCT 2016/2024 and HGCRA 1996 adjudication advisory.",
        },
        "fields": {
            "L4-901": "## Part 01: Overview\n\n### Statutory Adjudication\n\nUK construction adjudication under HGCRA 1996.\n",
            "L4-902": "## Part 02: Core Scope\n\n### JCT 2016/2024 Notices\n\nPayment Notice and Pay Less Notice reviews.\n",
            "L4-903": "## Part 03: Process & Engagement\n\n### Free Initial Enquiry\n\nWritten fee proposal before any paid work.\n",
            "L4-904": "## Part 04: Pricing Criteria\n\n### Fixed-Scope Tiers\n\nQuote-driven fixed-scope fee proposals.\n",
            "L4-905": "## Part 05: Pitfalls & Boundaries\n\n### Scope Limits\n\nAdvisory support only.\n",
            "L4-906": "## Part 06: Next Steps\n\n### Request a Proposal\n\nSubmit contract details for review.\n",
        },
    }


def _clean_faq_items(count: int = 10) -> list[dict[str, str]]:
    return [
        {
            "question": f"How does step {i + 1} of JCT 2016/2024 adjudication work under HGCRA 1996?",
            "answer": (
                f"Step {i + 1} follows the published UK construction adjudication workflow under JCT 2016/2024 and HGCRA 1996. "
                "The statutory 7-day period applies to the Referral Notice, while Response and Reply timelines are set by adjudicator directions. "
                "Extending the 28-day decision by up to 14 days requires only the referring party's consent under HGCRA s.108(2)(d), and both parties' consent only beyond 14 days."
            ),
            "grounded_in": f"L4-90{(i % 6) + 1}",
            "seo_intent": f"intent-{i + 1}",
        }
        for i in range(count)
    ]


def test_column_llm_node_langfuse_fetch_hit_cache_and_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    monkeypatch.setenv("LANGFUSE_HOST", "https://lf-cache.example.test")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-cache")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-cache")

    overlay_text = "LIVE_OVERLAY_L4_901_STRICT_RULE: Always ground scope in JCT 2016/2024."
    prompt_get_calls: list[tuple[str, str]] = []
    llm_calls: list[tuple[str, str]] = []

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        url = req.full_url
        method = req.get_method()
        if method == "GET" and "/api/public/v2/prompts/" in url:
            prompt_get_calls.append((url, req.get_header("Authorization") or ""))
            return _FakeHTTPResp({"name": "seo-L4-901", "prompt": overlay_text, "version": 7})
        body = json.loads(req.data.decode("utf-8"))
        if "/api/public/ingestion" in url:
            return _FakeHTTPResp({"successes": ["ok"]})
        if "api.deepseek.com" in url:
            llm_calls.append((body["messages"][0]["content"], body["messages"][1]["content"]))
            return _FakeHTTPResp(
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    "## Part 01: Overview\n\n### Contract Scope\n\n"
                                    "Specialist JCT 2016/2024 adjudication support without fabricated rates.\n"
                                )
                            }
                        }
                    ]
                }
            )
        raise AssertionError(f"Unexpected URL: {method} {url}")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    # 1. First live call -> HTTP GET hit + appended to prompt_full + prompt_sources == "langfuse"
    with _shims():
        n1 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-901",
            field_name="longform_part_01_hero_intro",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Follow brief facts.",
            dynamic_prompt="Write Part 01.",
            is_deterministic=False,
        )
        out1 = n1.run_column().data

    assert len(prompt_get_calls) == 1
    assert prompt_get_calls[0][0] == "https://lf-cache.example.test/api/public/v2/prompts/seo-L4-901?label=production"
    assert prompt_get_calls[0][1].startswith("Basic ")
    assert out1["prompt_sources"]["L4-901"] == "langfuse"
    assert overlay_text in llm_calls[0][1]

    # 2. Second live call (fresh _exec_node in same process) -> 0 extra GET calls (process cache hit!)
    with _shims():
        n2 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-901",
            field_name="longform_part_01_hero_intro",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Follow brief facts.",
            dynamic_prompt="Write Part 01.",
            is_deterministic=False,
        )
        out2 = n2.run_column().data

    assert len(prompt_get_calls) == 1
    assert out2["prompt_sources"]["L4-901"] == "langfuse"
    assert overlay_text in llm_calls[1][1]

    # 3. Third live call where overlay is ALREADY embedded in system_instruction -> deduped (not appended to user prompt)
    with _shims():
        n3 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-901",
            field_name="longform_part_01_hero_intro",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction=f"Follow brief facts.\n{overlay_text}",
            dynamic_prompt="Write Part 01.",
            is_deterministic=False,
        )
        out3 = n3.run_column().data

    assert len(prompt_get_calls) == 1
    assert out3["prompt_sources"]["L4-901"] == "langfuse"
    assert overlay_text in llm_calls[2][0]
    assert "LANGFUSE PRODUCTION OVERLAY" not in llm_calls[2][1]
    assert overlay_text not in llm_calls[2][1]


def test_column_llm_node_langfuse_safe_fallback_on_404_timeout_missing_creds(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")

    def _ok_llm_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        url = req.full_url
        if "api.deepseek.com" in url:
            return _FakeHTTPResp({"choices": [{"message": {"content": "## Part 02: Core Scope\n\n### Clean Heading\n\nAccurate copy.\n"}}]})
        if "/api/public/ingestion" in url:
            return _FakeHTTPResp({"successes": ["ok"]})
        raise AssertionError(f"Unexpected URL: {url}")

    # A. Missing creds -> 0 Langfuse GET calls, local_node
    for k in ("LANGFUSE_HOST", "SEO_LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _ok_llm_urlopen)
    with _shims():
        n_missing = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-902",
            field_name="longform_part_02_core_deep_dive",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Sys.",
            dynamic_prompt="Dyn.",
            is_deterministic=False,
        )
        out_missing = n_missing.run_column().data
    assert out_missing["prompt_sources"]["L4-902"] == "local_node"

    # B. HTTP 404 on Langfuse GET -> safe fallback to local_node, no secrets leaked
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://lf-fb.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-secret-404")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-secret-404")

    def _404_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        if req.get_method() == "GET" and "/api/public/v2/prompts/" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"not found"))
        return _ok_llm_urlopen(req, timeout=timeout)

    monkeypatch.setattr(urllib.request, "urlopen", _404_urlopen)
    with _shims():
        n_404 = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-902",
            field_name="longform_part_02_core_deep_dive",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Sys.",
            dynamic_prompt="Dyn.",
            is_deterministic=False,
        )
        out_404 = n_404.run_column().data
    assert out_404["prompt_sources"]["L4-902"] == "local_node"

    # C. TimeoutError on Langfuse GET -> safe fallback to local_node
    def _timeout_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        if req.get_method() == "GET" and "/api/public/v2/prompts/" in req.full_url:
            raise TimeoutError("Langfuse GET timed out")
        return _ok_llm_urlopen(req, timeout=timeout)

    monkeypatch.setattr(urllib.request, "urlopen", _timeout_urlopen)
    with _shims():
        n_to = _exec_node(
            "column_llm_node.py",
            "ColumnLLMNode",
            upstream_data=_DataShim(_base_live_state()),
            field_id="L4-903",
            field_name="longform_part_03_process_steps",
            output_type="markdown",
            model_name="deepseek-chat",
            fallback_model="deepseek-reasoner",
            system_instruction="Sys.",
            dynamic_prompt="Dyn.",
            is_deterministic=False,
        )
        out_to = n_to.run_column().data
    assert out_to["prompt_sources"]["L4-903"] == "local_node"

    captured = capsys.readouterr()
    assert "sk-secret-404" not in captured.out + captured.err
    assert "pk-secret-404" not in captured.out + captured.err


def test_deep_faq_author_langfuse_fetch_dedup_and_deepseek_reasoner_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anth-test-key")
    monkeypatch.setenv("SEO_LANGFUSE_HOST", "https://lf-faq.example.test")
    monkeypatch.setenv("SEO_LANGFUSE_PUBLIC_KEY", "pk-lf-faq")
    monkeypatch.setenv("SEO_LANGFUSE_SECRET_KEY", "sk-lf-faq")

    faq_overlay = "FAQ_OVERLAY_USE_EXACT_JCT_CLAUSES"
    get_urls: list[str] = []
    sent_bodies: list[dict[str, Any]] = []

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        url = req.full_url
        if req.get_method() == "GET" and "/api/public/v2/prompts/" in url:
            get_urls.append(url)
            return _FakeHTTPResp({"name": "seo-L4-907", "prompt": faq_overlay, "version": 2})
        body = json.loads(req.data.decode("utf-8"))
        sent_bodies.append(body)
        return _FakeHTTPResp({"choices": [{"message": {"content": json.dumps({"summary": "10 grounded FAQs.", "items": _clean_faq_items(10)})}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    state = _base_live_state()
    state["faq_plan"] = [{"index": i + 1, "question": f"Question {i + 1}?", "grounded_in": f"L4-90{(i % 6) + 1}"} for i in range(10)]

    with _shims():
        author = _exec_node("faq_deep_node.py", "DeepFAQAuthorNode", upstream_data=_DataShim(state))
        out = author.author_faqs().data

    assert len(get_urls) == 1
    assert get_urls[0] == "https://lf-faq.example.test/api/public/v2/prompts/seo-L4-907?label=production"
    assert out["prompt_sources"]["L4-907"] == "langfuse"
    assert len(sent_bodies) == 1
    assert sent_bodies[0]["model"] == "deepseek-reasoner"
    assert "response_format" not in sent_bodies[0]
    assert faq_overlay in sent_bodies[0]["messages"][1]["content"]
    assert len(out["fields"]["L4-907"]["items"]) == 10

    # Dedup when overlay is already embedded + cache reuse (0 extra GET calls)
    state_dedup = _base_live_state()
    state_dedup["dynamic_prompt"] = f"Existing instructions containing {faq_overlay}"
    state_dedup["faq_plan"] = state["faq_plan"]
    with _shims():
        author2 = _exec_node("faq_deep_node.py", "DeepFAQAuthorNode", upstream_data=_DataShim(state_dedup))
        out2 = author2.author_faqs().data
    assert len(get_urls) == 1
    assert out2["prompt_sources"]["L4-907"] == "langfuse"
    assert "LANGFUSE PRODUCTION OVERLAY" not in sent_bodies[1]["messages"][1]["content"]

    # Fallback order check: deepseek-reasoner fails -> deepseek-chat keeps response_format json_object
    with _shims():
        ns = _exec_namespace("faq_deep_node.py")
        seen_models: list[tuple[str, bool]] = []

        def _fallback_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
            body = json.loads(req.data.decode("utf-8"))
            seen_models.append((body["model"], "response_format" in body))
            if body["model"] == "deepseek-reasoner":
                raise OSError("reasoner temporarily busy")
            return _FakeHTTPResp({"choices": [{"message": {"content": json.dumps({"summary": "Fallback ok.", "items": _clean_faq_items(10)})}}]})

        monkeypatch.setattr(urllib.request, "urlopen", _fallback_urlopen)
        fb_res = ns["_call_faq_llm"]("System JSON.", "Prompt JSON.")
        assert len(fb_res["items"]) == 10
        assert seen_models == [("deepseek-reasoner", False), ("deepseek-chat", True)]


def test_deep_faq_author_self_heal_retries_count_leaks_and_hgcra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    for k in ("LANGFUSE_HOST", "SEO_LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "SEO_LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)

    bad_11_items = _clean_faq_items(11)
    bad_11_items[0]["question"] = "How do SEO FAQs reference L4-901 and {{row.L4-902}}?"
    bad_11_items[0]["answer"] = (
        "Under HGCRA 1996, the statutory 7-day Response applies strictly, and extending the 28-day adjudication decision "
        "by 14 days requires both parties' consent."
    )

    prompts_seen: list[str] = []
    responses = [
        {"summary": "Bad attempt 1", "items": bad_11_items},
        {"summary": "Clean attempt 2", "items": _clean_faq_items(10)},
    ]

    def _fake_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        prompts_seen.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": json.dumps(responses.pop(0))}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    state = _base_live_state()
    state["faq_plan"] = [{"index": i + 1, "question": f"Q{i + 1}?", "grounded_in": f"L4-90{(i % 6) + 1}"} for i in range(10)]

    with _shims():
        author = _exec_node("faq_deep_node.py", "DeepFAQAuthorNode", upstream_data=_DataShim(state))
        out = author.author_faqs().data

    assert out["prompt_sources"]["L4-907"] == "local_node"
    assert len(prompts_seen) == 2
    assert "SELF-HEAL FIX REQUIRED" in prompts_seen[1]
    assert "VAL_FAQ_COUNT" in prompts_seen[1]
    assert "L4-901" in prompts_seen[1]
    assert "VAL_TEMPLATE_LEAK" in prompts_seen[1]
    assert "SEO FAQs" in prompts_seen[1]
    assert "VAL_HGCRA_STATUTORY_MISSTATEMENT" in prompts_seen[1]
    assert len(out["fields"]["L4-907"]["items"]) == 10

    # Verify max 2 self-heal retries (3 total calls) when all attempts stay invalid, plus b64 extractor -> grounder compatibility
    retry_prompts: list[str] = []

    def _always_bad_urlopen(req: urllib.request.Request, timeout: int = 240) -> _FakeHTTPResp:
        body = json.loads(req.data.decode("utf-8"))
        retry_prompts.append(body["messages"][1]["content"])
        return _FakeHTTPResp({"choices": [{"message": {"content": json.dumps({"summary": "11 items", "items": _clean_faq_items(11)})}}]})

    monkeypatch.setattr(urllib.request, "urlopen", _always_bad_urlopen)
    b64_payload = "b64:" + base64.b64encode(json.dumps(state).encode("utf-8")).decode("ascii")
    with _shims():
        extractor = _exec_node("faq_deep_node.py", "ArticleSectionExtractorNode", upstream_data=None, upstream_state_json=b64_payload)
        ext_state = extractor.extract_sections().data
        ext_state["faq_expected_count"] = 10
        author_cap = _exec_node("faq_deep_node.py", "DeepFAQAuthorNode", upstream_data=_DataShim(ext_state))
        cap_out = author_cap.author_faqs().data
        grounder = _exec_node("faq_deep_node.py", "FAQAnchorGrounderNode", upstream_data=_DataShim(cap_out))
        grounded_out = grounder.ground_faqs().data

    assert len(retry_prompts) == 3
    assert grounded_out["faq_items_count"] == 11
    assert grounded_out["fields"]["L4-907"]["items"][0]["grounded_href"].startswith("#")


@pytest.mark.parametrize(
    "bad_model",
    [
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "claude-haiku-5-5",
        "legalai-v19.6",
        "my-sft-endpoint",
    ],
)
def test_call_faq_llm_rejects_unapproved_models(monkeypatch: pytest.MonkeyPatch, bad_model: str) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    called = False

    def _never_urlopen(*args: Any, **kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("Should never invoke HTTP for unapproved model")

    monkeypatch.setattr(urllib.request, "urlopen", _never_urlopen)
    with _shims():
        ns = _exec_namespace("faq_deep_node.py")
        with pytest.raises(ValueError, match="Unapproved model"):
            ns["_call_faq_llm"]("System JSON.", "Prompt JSON.", preferred_model=bad_model)
    assert called is False
