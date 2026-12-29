"""ML module for SEO/GEO Framework."""
from typing import Any

from .vector_search import VectorSearchEngine

__all__ = ['SEOTextVectorizer', 'VectorSearchEngine']


def __getattr__(name: str) -> Any:
    if name == 'SEOTextVectorizer':
        try:
            from .text_vectorizer import SEOTextVectorizer
        except ImportError:  # pragma: no cover - optional sklearn dependency
            return None
        return SEOTextVectorizer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
