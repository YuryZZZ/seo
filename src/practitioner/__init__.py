"""
SEO/GEO Practitioner OS - Module Exports

Implements a 5-step sequential execution pipeline with gates.
Based on json_file.txt specification.
"""

from .models import (
    StepStatus,
    GateStatus,
    FailureAction,
    TruthMode,
    ExecutionState,
    GateResult,
    QualityScorecard,
    ValidationSummary,
    ExecutionTrace,
    FinalOutput
)

from .step_1_identity import (
    PersonaConfig,
    IdentityConfiguration,
    PractitionerIdentity,
    TruthModeManager,
    IdentityValidator
)

from .step_2_research import (
    ResearchConfig,
    ResearchOutput,
    ResearchGapSynthesizer
)

from .step_3_outline import (
    OutlineConfig,
    SectionPlan,
    OutlineArtifact,
    OutlineGenerator
)

from .step_4_content import (
    ContentConfig,
    SectionContent,
    ContentArtifact,
    ContentExecutor,
    ContentValidator
)

from .step_5_finalization import (
    FinalizationConfig,
    SchemaValidator,
    QualityScorer,
    FinalValidator,
    execute_step_5
)

from .state_machine import PractitionerOS

from .missing_input_policy import MissingInputPolicyManager

from .failure_actions import FailureActionHandler, FailureResult, FailureContext

from .database import PractitionerDatabase, RunRecord

__all__ = [
    # Enums
    "StepStatus",
    "GateStatus",
    "FailureAction",
    "TruthMode",
    # Models
    "ExecutionState",
    "GateResult",
    "QualityScorecard",
    "ValidationSummary",
    "ExecutionTrace",
    "FinalOutput",
    # Step 1
    "PersonaConfig",
    "IdentityConfiguration",
    "PractitionerIdentity",
    "TruthModeManager",
    "IdentityValidator",
    # Step 2
    "ResearchConfig",
    "ResearchOutput",
    "ResearchGapSynthesizer",
    # Step 3
    "OutlineConfig",
    "SectionPlan",
    "OutlineArtifact",
    "OutlineGenerator",
    # Step 4
    "ContentConfig",
    "SectionContent",
    "ContentArtifact",
    "ContentExecutor",
    "ContentValidator",
    # Step 5
    "FinalizationConfig",
    "SchemaValidator",
    "QualityScorer",
    "FinalValidator",
    "execute_step_5",
    # Main
    "PractitionerOS",
    "MissingInputPolicyManager",
    "FailureActionHandler",
       "FailureResult",
    "FailureContext",
    "PractitionerDatabase",
    "RunRecord"
 ]
