"""
SEO/GEO Framework - Research Modules
All research modules for content analysis and optimization.
"""

from .base import BaseResearcher, ResearchResult
from .research_ai_detection import *
from .research_backlink_analysis import *
from .research_chatgpt_citations import *
from .research_competitor_gaps import CompetitorGapsResearcher, CompetitorGapSignals
from .research_content_freshness import *
from .research_core_web_vitals import *
from .research_eeat_2025 import EEAT2025Researcher, EEATSignals
from .research_entity_seo import *
from .research_google_ai_overviews import *
from .research_image_seo import *
from .research_internal_linking import *
from .research_local_seo import *
from .research_multimodal_search import MultimodalSearchResearcher, MultimodalSearchSignals
from .research_predictive_ranking import PredictiveRankingResearcher, RankingPredictionSignals
from .research_schema_markup import *
from .research_serp_features import SERPFeaturesResearcher, SERPFeatureSignals
from .research_technical_seo import TechnicalSEOResearcher, TechnicalSEOSignals
from .research_video_seo import *
from .research_voice_search import *

__all__ = [
    "BaseResearcher",
    "ResearchResult",
    "EEAT2025Researcher",
    "EEATSignals",
    "PredictiveRankingResearcher",
    "RankingPredictionSignals",
    "MultimodalSearchResearcher",
    "MultimodalSearchSignals",
    "CompetitorGapsResearcher",
    "CompetitorGapSignals",
    "SERPFeaturesResearcher",
    "SERPFeatureSignals",
    "TechnicalSEOResearcher",
    "TechnicalSEOSignals",
]
