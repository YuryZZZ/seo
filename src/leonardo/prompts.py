"""SEO prompt templates for Leonardo AI image generation."""

from typing import Optional


class SEOPromptTemplates:
    @staticmethod
    def blog_hero(topic: str, mood: str = "professional") -> str:
        return f"{mood} editorial illustration of {topic}, modern flat design, clean composition, warm lighting, high detail, 8k quality"

    @staticmethod
    def featured_image(subject: str, style: str = "editorial") -> str:
        return f"{style} product photography of {subject} on clean white background, studio lighting, {style} style, 8k quality"

    @staticmethod
    def social_card(topic: str) -> str:
        return f"eye-catching social media graphic for {topic}, vibrant colors, bold typography, modern design, attention-grabbing composition"

    @staticmethod
    def thumbnail(topic: str) -> str:
        return (
            f"small preview thumbnail of {topic}, clean design, simple composition, high contrast"
        )

    @staticmethod
    def open_graph(topic: str) -> str:
        return f"cinematic wide shot of {topic}, dramatic lighting, epic composition, suitable for social media sharing"

    @staticmethod
    def author_portrait(description: str) -> str:
        return f"professional portrait photography, {description}, soft lighting, editorial style, bokeh background"

    @staticmethod
    def infographic(topic: str) -> str:
        return f"clean infographic illustration about {topic}, minimal style, data visualization, icons and charts, professional design"

    @staticmethod
    def prompt_for_config(config_name: str, topic: str, **kwargs) -> str:
        generators = {
            "blog_hero": SEOPromptTemplates.blog_hero,
            "featured_image": SEOPromptTemplates.featured_image,
            "social_card": SEOPromptTemplates.social_card,
            "thumbnail": SEOPromptTemplates.thumbnail,
            "open_graph": SEOPromptTemplates.open_graph,
            "author_portrait": SEOPromptTemplates.author_portrait,
            "infographic": SEOPromptTemplates.infographic,
        }
        gen = generators.get(config_name)
        if gen is None:
            raise ValueError(f"Unknown config: {config_name}")
        return gen(topic, **kwargs)
