# Field Automators Package
from .base_automator import (
    BaseFieldAutomator,
    FieldAutomatorRegistry,
    FieldSpec,
    FieldType,
    AutomationLevel,
    ValidationResult,
    registry,
)

# Alias for backward compatibility
BaseAutomator = BaseFieldAutomator

# Section A: Core Automators
from .section_a.core_automators import (
    SEOTitleAutomator,
    URLSlugAutomator,
    KeywordDifficultyScoreAutomator,
    TopicalAuthorityScoreAutomator,
    CTRPredictionScoreAutomator,
    ContentFreshnessScoreAutomator,
)

# Section B: Metadata Automators
from .section_b.metadata_automators import (
    MetaDescriptionAutomator,
    CanonicalURLAutomator,
    RobotsDirectivesAutomator,
    FocusKeywordAutomator,
    SecondaryKeywordsAutomator,
)

# Section C: Content Structure Automators
from .section_c.content_structure_automators import (
    H2QuestionsAutomator,
    CitableBlocksAutomator,
    TableOfContentsAutomator,
    BLUFParagraphAutomator,
    SnippetBaitAutomator,
    ContentLengthAutomator,
)

# Section E: GEO Automators
from .section_e.geo_automators import (
    GEOCitationScoreAutomator,
    AIOverviewEligibilityAutomator,
    VoiceQueryMatchScoreAutomator,
    ConversationalKeywordScoreAutomator,
)

# Section I: EEAT Automators
from .section_i.eeat_automators import (
    EEATScoreAutomator,
    AuthorSchemaAutomator,
    TrustworthinessScoreAutomator,
    AuthoritativenessScoreAutomator,
    ExperienceDemonstrationAutomator,
)

# Section J: Entity Automators
from .section_j.entity_automators import (
    EntityCoverageScoreAutomator,
    SchemaCompletenessScoreAutomator,
    KnowledgeGraphMIDAutomator,
    EntityDisambiguationScoreAutomator,
    SemanticRelevanceScoreAutomator,
)

# Section K: Core Web Vitals Automators
from .section_k.cwv_automators import (
    INPScoreAutomator,
    LCPScoreAutomator,
    CLSScoreAutomator,
    PageExperienceScoreAutomator,
)

# Section L: Content Splitting Automators
from .section_l.content_splitting_automators import (
    PartCountAutomator,
    CurrentPartNumberAutomator,
    PartTitleAutomator,
    PartSlugAutomator,
    PartSummaryAutomator,
    SeriesTitleAutomator,
    SeriesDescriptionAutomator,
    PreviousPartURLAutomator,
    NextPartURLAutomator,
    PartNavigationSchemaAutomator,
    PartWordCountAutomator,
    PartReadingTimeAutomator,
    PartFeaturedImageAutomator,
    PartKeyTakeawaysAutomator,
    SeriesCanonicalStrategyAutomator,
)

# Section M: Quality Scoring Automators
from .section_m.quality_scoring_automators import (
    ClarityScoreAutomator,
    CoherenceScoreAutomator,
    FluencyScoreAutomator,
    FactualAccuracyScoreAutomator,
    RelevanceScoreAutomator,
    ConsistencyScoreAutomator,
    HumanLikenessScoreAutomator,
    SafetyScoreAutomator,
    StructureScoreAutomator,
    ConcisenessScoreAutomator,
    OverallQualityScoreAutomator,
    QualityGateStatusAutomator,
)

# Section N: Persona Automators
from .section_n.persona_automators import (
    PersonaToneAutomator,
    HumorLevelAutomator,
    ExpertiseLevelAutomator,
    PersonalVoiceElementsAutomator,
    EmotionalDepthScoreAutomator,
    CulturalNuanceScoreAutomator,
    AdaptabilityScoreAutomator,
    PersonalInsightCountAutomator,
    HumorInstancesAutomator,
    VoiceAuthenticityScoreAutomator,
)

# Section P: Media Automators
from .section_p.media_automators import (
    PartImageAutomator,
    PartVideoAutomator,
    MediaOptimizationAutomator,
    ImageAltTextAutomator,
    ImageFilenameAutomator,
    ImageCaptionAutomator,
    VideoThumbnailAutomator,
    VideoTranscriptAutomator,
    ImageDimensionsAutomator,
    ImageFormatAutomator,
    VideoLengthAutomator,
    ImageCompressionAutomator,
    MediaSchemaAutomator,
    SocialImageAutomator,
    InfographicAutomator,
)

__all__ = [
    # Base classes
    "BaseFieldAutomator",
    "FieldAutomatorRegistry",
    "FieldSpec",
    "FieldType",
    "AutomationLevel",
    "ValidationResult",
    "registry",
    # Section A
    "SEOTitleAutomator",
    "URLSlugAutomator",
    "KeywordDifficultyScoreAutomator",
    "TopicalAuthorityScoreAutomator",
    "CTRPredictionScoreAutomator",
    "ContentFreshnessScoreAutomator",
    # Section B
    "MetaDescriptionAutomator",
    "CanonicalURLAutomator",
    "RobotsDirectivesAutomator",
    "FocusKeywordAutomator",
    "SecondaryKeywordsAutomator",
    # Section C
    "H2QuestionsAutomator",
    "CitableBlocksAutomator",
    "TableOfContentsAutomator",
    "BLUFParagraphAutomator",
    "SnippetBaitAutomator",
    "ContentLengthAutomator",
    # Section E
    "GEOCitationScoreAutomator",
    "AIOverviewEligibilityAutomator",
    "VoiceQueryMatchScoreAutomator",
    "ConversationalKeywordScoreAutomator",
    # Section I
    "EEATScoreAutomator",
    "AuthorSchemaAutomator",
    "TrustworthinessScoreAutomator",
    "AuthoritativenessScoreAutomator",
    "ExperienceDemonstrationAutomator",
    # Section J
    "EntityCoverageScoreAutomator",
    "SchemaCompletenessScoreAutomator",
    "KnowledgeGraphMIDAutomator",
    "EntityDisambiguationScoreAutomator",
    "SemanticRelevanceScoreAutomator",
    # Section K
    "INPScoreAutomator",
    "LCPScoreAutomator",
    "CLSScoreAutomator",
    "PageExperienceScoreAutomator",
    # Section L
    "PartCountAutomator",
    "CurrentPartNumberAutomator",
    "PartTitleAutomator",
    "PartSlugAutomator",
    "PartSummaryAutomator",
    "SeriesTitleAutomator",
    "SeriesDescriptionAutomator",
    "PreviousPartURLAutomator",
    "NextPartURLAutomator",
    "PartNavigationSchemaAutomator",
    "PartWordCountAutomator",
    "PartReadingTimeAutomator",
    "PartFeaturedImageAutomator",
    "PartKeyTakeawaysAutomator",
    "SeriesCanonicalStrategyAutomator",
    # Section M
    "ClarityScoreAutomator",
    "CoherenceScoreAutomator",
    "FluencyScoreAutomator",
    "FactualAccuracyScoreAutomator",
    "RelevanceScoreAutomator",
    "ConsistencyScoreAutomator",
    "HumanLikenessScoreAutomator",
    "SafetyScoreAutomator",
    "StructureScoreAutomator",
    "ConcisenessScoreAutomator",
    "OverallQualityScoreAutomator",
    "QualityGateStatusAutomator",
    # Section N
    "PersonaToneAutomator",
    "HumorLevelAutomator",
    "ExpertiseLevelAutomator",
    "PersonalVoiceElementsAutomator",
    "EmotionalDepthScoreAutomator",
    "CulturalNuanceScoreAutomator",
    "AdaptabilityScoreAutomator",
    "PersonalInsightCountAutomator",
    "HumorInstancesAutomator",
    "VoiceAuthenticityScoreAutomator",
    # Section P
    "PartImageAutomator",
    "PartVideoAutomator",
    "MediaOptimizationAutomator",
    "ImageAltTextAutomator",
    "ImageFilenameAutomator",
    "ImageCaptionAutomator",
    "VideoThumbnailAutomator",
    "VideoTranscriptAutomator",
    "ImageDimensionsAutomator",
    "ImageFormatAutomator",
    "VideoLengthAutomator",
    "ImageCompressionAutomator",
    "MediaSchemaAutomator",
    "SocialImageAutomator",
    "InfographicAutomator",
]
