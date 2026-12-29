"""
Field Automators for SEO/GEO Framework.
"""

try:
    from .research_automators import (
        A1_SERPSnapshotAutomator,
        A2_PAAExtractionAutomator,
        A3_CompetitorGapsAutomator,
        A4_KeywordClusteringAutomator,
        A5_EntityExtractionAutomator,
        A6_SearchIntentAutomator,
        A7_TrendAnalysisAutomator,
        A8_SERPFeatureAutomator,
    )

    __all__ = [
        "A1_SERPSnapshotAutomator",
        "A2_PAAExtractionAutomator",
        "A3_CompetitorGapsAutomator",
        "A4_KeywordClusteringAutomator",
        "A5_EntityExtractionAutomator",
        "A6_SearchIntentAutomator",
        "A7_TrendAnalysisAutomator",
        "A8_SERPFeatureAutomator",
    ]
except Exception:  # pragma: no cover - keep package importable during incremental builds
    __all__ = []
