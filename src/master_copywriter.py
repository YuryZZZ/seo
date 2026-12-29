"""
Master Copywriter - SEO/GEO Framework
Generates optimized content with AI assistance.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

try:
    import openai
except ImportError:  # pragma: no cover
    openai = None


logger = logging.getLogger(__name__)

AI_TELL_WORDS = [
    "delve",
    "uncover",
    "unlock",
    "mastering",
    "realm",
    "tapestry",
    "ever-evolving",
    "comprehensive guide",
    "ultimate guide",
    "in conclusion",
]


class MasterCopywriter:
    """Generates SEO-optimized content using AI with deterministic fallbacks."""

    def __init__(self, config: Optional[Dict[str, Any]] = None, llm_client: Any | None = None):
        self.config = config or {}
        self.llm_client = llm_client
        self.client = llm_client

        if self.client is None and openai is not None:
            api_key = self.config.get("openai_api_key")
            if api_key:
                self.client = openai.OpenAI(api_key=api_key)
            else:
                logger.warning("OpenAI API key not provided, client not initialized")
        elif self.client is None:
            logger.warning("openai package not installed, running in degraded mode")

    def _generate_with_client(self, prompt: str, max_tokens: int) -> Optional[str]:
        if self.llm_client is not None and hasattr(self.llm_client, "generate"):
            for args, kwargs in (
                ((prompt,), {"max_tokens": max_tokens}),
                ((prompt, max_tokens), {}),
                ((prompt,), {}),
            ):
                try:
                    response = self.llm_client.generate(*args, **kwargs)
                    if isinstance(response, str):
                        return response.strip()
                except TypeError:
                    continue
                except Exception as exc:  # pragma: no cover
                    logger.error("LLM generate failed: %s", exc)
                    return None

        if self.client is not None and hasattr(self.client, "chat"):
            try:
                response = self.client.chat.completions.create(
                    model=self.config.get("model", "gpt-4"),
                    messages=[
                        {"role": "system", "content": "Write concise, helpful SEO website content."},
                        {"role": "user", "content": prompt},
                    ],
                    max_tokens=max_tokens,
                )
                return response.choices[0].message.content.strip()
            except Exception as exc:  # pragma: no cover
                logger.error("Chat completion failed: %s", exc)
        return None

    def detect_ai_tells(self, text: Optional[str]) -> List[str]:
        if not text:
            return []
        text_lower = text.lower()
        return [word for word in AI_TELL_WORDS if word in text_lower]

    def generate_bluf(self, content: Optional[str], max_length: int = 160) -> str:
        return self.generate_bluf_paragraph(content, None, max_length=max_length)

    def generate_bluf_paragraph(
        self,
        topic_or_content: Optional[str],
        context: Any = None,
        max_length: int = 160,
    ) -> str:
        topic = (topic_or_content or "").strip()
        context_text = ""
        if isinstance(context, str):
            context_text = context.strip()
        elif isinstance(context, Iterable) and not isinstance(context, (str, bytes, dict)):
            context_text = ", ".join(str(item) for item in context if item)
        elif context:
            context_text = str(context).strip()

        prompt = (
            f"Write a concise BLUF paragraph for topic '{topic or 'this page'}'. "
            f"Context: {context_text or 'No extra context provided.'} "
            f"Keep it clear, practical, and under {max_length} characters."
        )
        generated = self._generate_with_client(prompt, max_tokens=120)
        if generated:
            return generated[:max_length].strip()

        if not topic and not context_text:
            return "This page summarizes the key points, the practical next step, and the main reason the topic matters."

        base = (
            f"Bottom line: {topic or 'This topic'} matters because {context_text or 'it affects visibility, clarity, and conversion quality across the page'}. "
            f"Start with the clearest action, keep the copy useful, and remove vague filler so readers can act quickly."
        )
        if len(base) > max_length:
            return base[: max_length - 3].rstrip() + "..."
        return base

    def generate_snippet_bait(self, topic: str, supporting_points: Optional[Iterable[str]] = None) -> str:
        points = [str(point).strip() for point in (supporting_points or []) if str(point).strip()]
        if points:
            return f"Snippet bait: {topic} works best when you focus on {', '.join(points[:3])}."
        return f"Snippet bait: {topic} is most effective when the answer is direct, useful, and easy to scan."

    def create_snippet_bait_blocks(self, qa_pairs: Any) -> List[Dict[str, str]]:
        if not qa_pairs:
            return []

        blocks: List[Dict[str, str]] = []
        items = qa_pairs.items() if isinstance(qa_pairs, dict) else qa_pairs
        for item in items:
            if isinstance(item, dict):
                question = str(item.get("question", "")).strip()
                answer = str(item.get("answer", "")).strip()
            else:
                question = str(item[0]).strip() if len(item) > 0 else ""
                answer = str(item[1]).strip() if len(item) > 1 else ""
            if question and answer:
                blocks.append({"question": question, "answer": answer})
        return blocks

    def generate_markdown_tables(self, headers: List[str], rows: List[List[Any]]) -> str:
        if not headers:
            return ""
        header_row = "| " + " | ".join(str(header) for header in headers) + " |"
        separator = "|" + "|".join("---" for _ in headers) + "|"
        body_rows = [
            "| " + " | ".join(str(cell) for cell in row[: len(headers)]) + " |"
            for row in rows
        ]
        return "\n".join([header_row, separator, *body_rows])

    def create_bulleted_lists(self, items: List[str], ordered: bool = False) -> str:
        if not items:
            return ""
        if ordered:
            return "\n".join(f"{idx}. {item}" for idx, item in enumerate(items, start=1))
        return "\n".join(f"- {item}" for item in items)

    def generate_seo_content(self, topic: str, keyword: str) -> str:
        return (
            f"{topic}\n\n"
            f"This section is optimized around {keyword} and focuses on clear, practical guidance for website content automation."
        )

    def optimize_content(self, content: str, focus_keyword: str, target_length: int = 2000) -> Dict[str, Any]:
        result = {
            "optimized_content": content,
            "keyword_density": 0.0,
            "word_count": len(content.split()),
            "suggestions": [],
        }

        if not content:
            return result

        words = content.lower().split()
        keyword_count = words.count(focus_keyword.lower())
        result["keyword_density"] = (keyword_count / len(words) * 100) if words else 0.0

        if result["keyword_density"] < 1.0:
            result["suggestions"].append(f"Increase keyword density for '{focus_keyword}'")
        if result["keyword_density"] > 3.0:
            result["suggestions"].append(f"Reduce keyword stuffing for '{focus_keyword}'")
        if result["word_count"] < target_length * 0.8:
            result["suggestions"].append(
                f"Increase content length (current: {result['word_count']}, target: {target_length})"
            )
        return result

    def generate_meta_description(self, content: str, focus_keyword: str, max_length: int = 160) -> str:
        prompt = (
            f"Write an SEO meta description under {max_length} characters. "
            f"Focus keyword: {focus_keyword}. Content: {content[:500]}"
        )
        generated = self._generate_with_client(prompt, max_tokens=120)
        if generated:
            return generated[:max_length].strip()

        keyword = (focus_keyword or "SEO").strip() or "SEO"
        content_text = (content or "").strip()
        base = (
            f"{keyword}: practical guidance, clear steps, and usable website content improvements."
            if not content_text
            else f"{keyword}: {content_text}"
        )
        if len(base) < 120:
            filler = " Improve clarity, structure, and on-page performance with concise, actionable guidance."
            base = (base + filler)[:max_length]
        return base[:max_length].strip()

    def expand_content(self, content: str, target_sections: List[str]) -> str:
        if self.client is None:
            expansion = "\n\n"
            for section in target_sections:
                expansion += f"## {section}\n\n[Content to be added]\n\n"
            return content + expansion

        sections_text = ", ".join(target_sections)
        prompt = f"Expand this content with these sections: {sections_text}\n\n{content}"
        generated = self._generate_with_client(prompt, max_tokens=1000)
        return generated or content
