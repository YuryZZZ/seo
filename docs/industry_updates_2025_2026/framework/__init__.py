"""
Reusable 2026 SEO, GEO & Web Sales Framework.

Provides zero-dependency helpers to load grouped pillar rules, check Google
update windows, and evaluate audit snapshots against verified 2025-2026 rules.
"""

from .runner import (
    evaluate_audit,
    list_pillars,
    load_catalog,
    load_pillar,
    matching_updates_for_date,
)

__all__ = [
    "evaluate_audit",
    "list_pillars",
    "load_catalog",
    "load_pillar",
    "matching_updates_for_date",
]
