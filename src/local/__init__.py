"""Local SEO module for SEO/GEO Framework.
Provides local business schema generation and citation checking.
"""
from .schema_generator import LocalSchemaGenerator
from .citation_checker import CitationChecker, ConsistencyReport

__all__ = [
    "LocalSchemaGenerator",
    "CitationChecker",
    "ConsistencyReport",
]
