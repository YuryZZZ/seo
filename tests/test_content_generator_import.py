"""Smoke test for content generator module importability."""

from src.content_generator import ContentBlock, MetaTags


def test_content_generator_module_imports():
    block = ContentBlock(
        type="paragraph",
        heading="Intro",
        content="Example content",
        keywords_used=["seo"],
    )
    meta = MetaTags(
        title="SEO Title",
        description="SEO description",
        keywords=["seo", "automation"],
    )

    assert block.heading == "Intro"
    assert meta.title == "SEO Title"
