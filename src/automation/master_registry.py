"""
Master Automation Registry for SEO/GEO Framework
Registers all 200+ field automators and provides unified access.
"""
from typing import Dict, Any, List, Optional
import importlib
import os
import logging

from .fields.base_automator import (
    BaseFieldAutomator, FieldAutomatorRegistry, ValidationResult, registry
)

logger = logging.getLogger(__name__)


class MasterAutomationRegistry:
    """
    Master registry that manages all field automators.
    Provides unified access to automate any of the 127+ fields.
    """
    
    def __init__(self):
        self.registry = FieldAutomatorRegistry()
        self._cache: Dict[str, ValidationResult] = {}
        self._cache_hits: int = 0
        self._cache_misses: int = 0
        self.cache_enabled: bool = True
        self.cache_max_size: int = 2000
        self._register_all_automators()
        logger.info(f"MasterAutomationRegistry initialized with {len(self.registry._automators)} automators")
    
    def _register_all_automators(self):
        """Register all available field automators from field_automators directory."""
        for i in range(1, 201):
            field_id = f"{i:03d}"
            module_name = f"field_{field_id}_automator"
            class_name = f"Field{field_id}Automator"

            automator_class = None
            for pkg in ("automation.field_automators", "src.automation.field_automators"):
                try:
                    mod = importlib.import_module(f"{pkg}.{module_name}")
                    automator_class = getattr(mod, class_name)
                    break
                except (ImportError, AttributeError):
                    continue

            if automator_class is None:
                try:
                    mod = importlib.import_module(f".field_automators.{module_name}", package=__package__)
                    automator_class = getattr(mod, class_name)
                except (ImportError, AttributeError) as e:
                    logger.debug(f"Could not load {class_name}: {e}")
                    continue

            if automator_class:
                try:
                    self.registry.register(field_id, automator_class())
                except Exception as e:
                    logger.debug(f"Could not instantiate {class_name}: {e}")

        # Also register section-based automators
        self._register_section_automators()

        logger.info(f"Registered {len(self.registry._automators)} field automators")
    
    def _register_section_automators(self):
        """Register section-based automators from fields/sections directories."""
        
        # Section A: Core Fundamentals
        try:
            from .fields.section_a.core_automators import (
                SEOTitleAutomator, URLSlugAutomator, MetaDescriptionAutomator,
                BLUFParagraphAutomator, KeywordDifficultyScoreAutomator,
                TopicalAuthorityScoreAutomator, CTRPredictionScoreAutomator,
                ContentFreshnessScoreAutomator
            )
            self.registry.register("A7", SEOTitleAutomator())
            self.registry.register("A9", URLSlugAutomator())
            self.registry.register("B1", MetaDescriptionAutomator())
            self.registry.register("C13", BLUFParagraphAutomator())
            self.registry.register("A16", KeywordDifficultyScoreAutomator())
            self.registry.register("A17", TopicalAuthorityScoreAutomator())
            self.registry.register("A18", CTRPredictionScoreAutomator())
            self.registry.register("A19", ContentFreshnessScoreAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section A automators: {e}")
        
        # Section E: GEO/AI Optimization
        try:
            from .fields.section_e.geo_automators import (
                GEOCitationScoreAutomator, AIOverviewEligibilityAutomator,
                VoiceQueryMatchScoreAutomator, ConversationalKeywordScoreAutomator
            )
            self.registry.register("E12", GEOCitationScoreAutomator())
            self.registry.register("E13", AIOverviewEligibilityAutomator())
            self.registry.register("E16", VoiceQueryMatchScoreAutomator())
            self.registry.register("E17", ConversationalKeywordScoreAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section E automators: {e}")
        
        # Section I: E-E-A-T
        try:
            from .field_automators.eeat_automators import (
                EEATScoreAutomator, AuthorSchemaAutomator, TrustworthinessScoreAutomator,
                AuthoritativenessScoreAutomator, ExperienceDemonstrationAutomator
            )
            self.registry.register("I1", EEATScoreAutomator())
            self.registry.register("I2", AuthorSchemaAutomator())
            self.registry.register("I3", TrustworthinessScoreAutomator())
            self.registry.register("I4", AuthoritativenessScoreAutomator())
            self.registry.register("I5", ExperienceDemonstrationAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section I automators: {e}")
        
        # Section J: Entity SEO
        try:
            from .fields.section_j.entity_automators import (
                EntityCoverageScoreAutomator, SchemaCompletenessScoreAutomator,
                KnowledgeGraphMIDAutomator, EntityDisambiguationScoreAutomator,
                SemanticRelevanceScoreAutomator
            )
            self.registry.register("J1", EntityCoverageScoreAutomator())
            self.registry.register("J2", SchemaCompletenessScoreAutomator())
            self.registry.register("J3", KnowledgeGraphMIDAutomator())
            self.registry.register("J4", EntityDisambiguationScoreAutomator())
            self.registry.register("J5", SemanticRelevanceScoreAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section J automators: {e}")
        
        # Section L: Content Splitting
        try:
            from .fields.section_l.content_splitting_automators import (
                PartCountAutomator, CurrentPartNumberAutomator
            )
            self.registry.register("L1", PartCountAutomator())
            self.registry.register("L2", CurrentPartNumberAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section L automators: {e}")
        
        # Section M: Quality Scoring
        try:
            from .fields.section_m.quality_scoring_automators import ClarityScoreAutomator
            self.registry.register("M1", ClarityScoreAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section M automators: {e}")
        
        # Section N: Professional Persona
        try:
            from .fields.section_n.persona_automators import (
                PersonaToneAutomator, HumorLevelAutomator
            )
            self.registry.register("N1", PersonaToneAutomator())
            self.registry.register("N2", HumorLevelAutomator())
        except ImportError as e:
            logger.debug(f"Could not load Section N automators: {e}")
    
    def _payload_signature(self, input_data: Any, context: Any) -> str:
        """Compute a deterministic signature for (input_data, context) once per batch."""
        import json

        def _hash_obj(obj: Any) -> int:
            try:
                return hash(json.dumps(obj, sort_keys=True, default=repr, separators=(",", ":")))
            except Exception:
                def _normalize(val: Any) -> Any:
                    if isinstance(val, dict):
                        return tuple(sorted((str(k), _normalize(v)) for k, v in val.items()))
                    if isinstance(val, (list, tuple)):
                        return tuple(_normalize(x) for x in val)
                    if isinstance(val, (str, int, float, bool)) or val is None:
                        return val
                    return repr(val)

                try:
                    return hash(_normalize(obj))
                except Exception:
                    return id(obj)

        h_in = _hash_obj(input_data)
        h_ctx = h_in if context is input_data else _hash_obj(context)
        return str(hash((h_in, h_ctx)))

    def _make_cache_key(self, field_id: str, input_data: Any, context: Any) -> str:
        """Generate a deterministic cache key from field_id, input_data, and context."""
        return f"{field_id}::{self._payload_signature(input_data, context)}"

    def automate_field(
        self, 
        field_id: str, 
        input_data: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
        _payload_sig: Optional[str] = None,
    ) -> ValidationResult:
        """
        Automate a specific field with optional caching.
        
        Args:
            field_id: Field ID (e.g., "001", "050", "100", "A7", "E12", "J1")
            input_data: Input data dictionary
            context: Optional context from previous automations
            use_cache: Whether to use cached result if available (default: True)
            
        Returns:
            ValidationResult with validated/converted value
        """
        if self.cache_enabled and use_cache:
            sig = _payload_sig if _payload_sig is not None else self._payload_signature(input_data, context)
            cache_key = f"{field_id}::{sig}"
            if cache_key in self._cache:
                self._cache_hits += 1
                return self._cache[cache_key]

            self._cache_misses += 1
            result = self.registry.automate_field(field_id, input_data, context)
            if len(self._cache) < self.cache_max_size:
                self._cache[cache_key] = result
            return result

        return self.registry.automate_field(field_id, input_data, context)
    
    def automate_all(
        self, 
        input_data: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        field_ids: Optional[List[str]] = None,
        use_cache: bool = True
    ) -> Dict[str, ValidationResult]:
        """
        Automate multiple fields with optional caching.
        
        Args:
            input_data: Input data dictionary
            context: Optional context from previous automations
            field_ids: Optional list of specific fields to automate (defaults to all)
            use_cache: Whether to use cached result if available (default: True)
            
        Returns:
            Dictionary of field_id -> ValidationResult
        """
        target_ids = field_ids if field_ids is not None else list(self.registry._automators.keys())
        payload_sig = self._payload_signature(input_data, context) if (self.cache_enabled and use_cache) else None
        results = {}
        for fid in target_ids:
            results[fid] = self.automate_field(
                fid,
                input_data,
                context,
                use_cache=use_cache,
                _payload_sig=payload_sig,
            )
        return results
    
    def clear_cache(self) -> int:
        """Clear all cached automation execution results."""
        cleared_count = len(self._cache)
        self._cache.clear()
        self._cache_hits = 0
        self._cache_misses = 0
        return cleared_count

    def get_cache_stats(self) -> Dict[str, Any]:
        """Get statistics on automation cache hits, misses, and utilization."""
        total_requests = self._cache_hits + self._cache_misses
        hit_rate = round(self._cache_hits / max(1, total_requests), 4)
        return {
            "enabled": self.cache_enabled,
            "size": len(self._cache),
            "max_size": self.cache_max_size,
            "hits": self._cache_hits,
            "misses": self._cache_misses,
            "total_requests": total_requests,
            "hit_rate": hit_rate,
        }

    def get_registered_fields(self) -> List[str]:
        """Get list of all registered field IDs."""
        return list(self.registry._automators.keys())
    
    def get_automation_stats(self) -> Dict[str, Any]:
        """Get statistics about automation coverage and cache performance."""
        total_fields = 200  # Total core numbered fields in the SEO/GEO framework
        registered = len(self.registry._automators)
        
        return {
            "total_fields": total_fields,
            "registered_automators": registered,
            "coverage_percentage": round((registered / total_fields) * 100, 1),
            "missing_fields": max(0, total_fields - registered),
            "registered_field_ids": self.get_registered_fields(),
            "cache_stats": self.get_cache_stats(),
        }


# Global master registry instance
master_registry = MasterAutomationRegistry()


def get_master_registry() -> MasterAutomationRegistry:
    """Get the global master registry instance."""
    return master_registry
