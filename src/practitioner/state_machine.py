"""
SEO/GEO Practitioner OS - State Machine Orchestrator

Main state machine that coordinates the 5-step sequential execution pipeline.
Based on json_file.txt specification.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Callable
import logging

from .models import (
    ExecutionState, StepStatus, GateStatus, FailureAction, TruthMode,
    GateResult, FinalOutput, QualityScorecard
)

logger = logging.getLogger(__name__)


class PractitionerOS:
    """Main state machine orchestrator for SEO/GEO Practitioner OS.
    
    Implements a 5-step sequential execution pipeline with gates:
    - Step 1: Identity and Truth Setup
    - Step 2: Research and Gap Synthesis
    - Step 3: Outline Generation
    - Step 4: Content Execution
    - Step 5: Schema Validation and Finalization
    """
    
    MAX_RETRIES = 3
    
    def __init__(self):
        self.state = ExecutionState()
        self.outputs: Dict[str, Any] = {}
        self.final_output: Optional[FinalOutput] = None
    
    def execute_pipeline(self, input_data: Dict[str, Any]) -> Optional[FinalOutput]:
        """Execute the complete 5-step pipeline.
        
        Args:
            input_data: Complete input data for content generation
            
        Returns:
            FinalOutput if successful, None if failed
        """
        try:
            for step in range(1, 6):
                success = self._execute_step(step, input_data)
                if not success:
                    logger.error(f"Pipeline failed at step {step}")
                    return None
            
            return self.final_output
            
        except Exception as e:
            logger.error(f"Pipeline execution failed: {e}")
            self.state.accumulated_errors.append(str(e))
            return None
    
    def _execute_step(self, step: int, input_data: Dict[str, Any]) -> bool:
        """Execute a single step with retry logic."""
        self.state.step_status[step] = StepStatus.IN_PROGRESS
        self.state.current_phase = step
        
        for attempt in range(self.MAX_RETRIES):
            try:
                result = self._run_step_handler(step, input_data)
                self.state.retry_counters[step] = attempt
                
                # Store output
                if result:
                    self.outputs[f"step_{step}"] = result
                
                # Validate gate
                gate_result = self._validate_gate(step)
                if gate_result.passed:
                    self.state.step_status[step] = StepStatus.COMPLETED
                    return True
                else:
                    self.state.accumulated_errors.extend(gate_result.errors)
                    if attempt < self.MAX_RETRIES - 1:
                        logger.warning(f"Step {step} gate failed, retrying...")
                        continue
                    else:
                        self.state.step_status[step] = StepStatus.FAILED
                        return False
                        
            except Exception as e:
                logger.warning(f"Step {step} attempt {attempt + 1} failed: {e}")
                self.state.accumulated_errors.append(f"Step {step} attempt {attempt + 1}: {str(e)}")
                if attempt == self.MAX_RETRIES - 1:
                    self.state.step_status[step] = StepStatus.FAILED
                    return False
        
        return False
    
    def _run_step_handler(self, step: int, input_data: Dict[str, Any]) -> Any:
        """Run the handler for a specific step."""
        if step == 1:
            return self._execute_step_1(input_data)
        elif step == 2:
            return self._execute_step_2(input_data)
        elif step == 3:
            return self._execute_step_3(input_data)
        elif step == 4:
            return self._execute_step_4(input_data)
        elif step == 5:
            return self._execute_step_5(input_data)
        return None
    
    def _validate_gate(self, step: int) -> GateResult:
        """Validate the gate for a specific step."""
        gate_map = {
            1: "gate_1_identity_integrity",
            2: "gate_2_research_completeness",
            3: "gate_3_outline_validity",
            4: "gate_4_content_integrity",
            5: "gate_5_final_compliance"
        }
        
        gate_id = gate_map.get(step)
        if not gate_id:
            return GateResult(gate_id=f"gate_{step}", passed=True)
        
        # Simplified gate validation - in real implementation, would call validators
        passed = self.outputs.get(f"step_{step}") is not None
        self.state.gate_status[gate_id] = GateStatus.PASSED if passed else GateStatus.FAILED
        
        return GateResult(
            gate_id=gate_id,
            passed=passed,
            errors=[] if passed else [f"Step {step} output not generated"]
        )
    
    def _execute_step_1(self, input_data: Dict[str, Any]) -> Any:
        """Step 1: Identity and Truth Setup."""
        from .step_1_identity import (
            PersonaConfig, PractitionerIdentity, TruthModeManager, IdentityConfiguration
        )
        
        config = PersonaConfig(
            persona_name=input_data.get("persona_name", "SEO Practitioner"),
            persona_profession=input_data.get("persona_profession", "SEO Specialist"),
            persona_industry=input_data.get("persona_industry", "Digital Marketing"),
            persona_years_experience=input_data.get("persona_years_experience"),
            persona_background=input_data.get("persona_background"),
            brand_formality_level=input_data.get("brand_formality_level", "professional"),
            personality_traits=input_data.get("personality_traits", [])
        )
        
        identity = PractitionerIdentity(config)
        truth_manager = TruthModeManager(input_data.get("experience_source_data"))
        
        result = IdentityConfiguration(
            persona_voice_locked=identity.lock_persona(),
            truth_mode=truth_manager.determine_truth_mode(),
            formality_level=config.brand_formality_level,
            authorized_phrases=identity.get_authorized_phrases(),
            prohibited_references=[]
        )
        
        self.state.truth_mode = result.truth_mode
        return result
    
    def _execute_step_2(self, input_data: Dict[str, Any]) -> Any:
        """Step 2: Research and Gap Synthesis."""
        from .step_2_research import ResearchConfig, ResearchGapSynthesizer
        
        config = ResearchConfig(
            serp_snapshot_raw=input_data.get("serp_snapshot_raw"),
            paa_extraction=input_data.get("paa_extraction", []),
            competitor_analysis=input_data.get("competitor_analysis"),
            content_gaps=input_data.get("content_gaps", []),
            external_source_targets=input_data.get("external_source_targets"),
            internal_link_targets=input_data.get("internal_link_targets")
        )
        
        synthesizer = ResearchGapSynthesizer(config)
        return synthesizer.analyze_serp_data(input_data)
    
    def _execute_step_3(self, input_data: Dict[str, Any]) -> Any:
        """Step 3: Outline Generation."""
        from .step_3_outline import OutlineConfig, OutlineGenerator
        
        research_output = self.outputs.get("step_2")
        
        config = OutlineConfig(
            research_output=research_output,
            content_type=input_data.get("content_type", "article"),
            target_word_count=input_data.get("target_word_count", 2000)
        )
        
        generator = OutlineGenerator(config)
        return generator.generate()
    
    def _execute_step_4(self, input_data: Dict[str, Any]) -> Any:
        """Step 4: Content Execution."""
        from .step_4_content import ContentConfig, ContentExecutor
        
        outline_artifact = self.outputs.get("step_3")
        identity_config = self.outputs.get("step_1")
        
        config = ContentConfig(
            outline_artifact=outline_artifact,
            truth_mode=self.state.truth_mode or TruthMode.EXPLANATORY_AUTHORITY_ONLY,
            formality_level=identity_config.formality_level if identity_config else "professional",
            min_word_count=input_data.get("min_word_count", 2000),
            max_word_count=input_data.get("max_word_count", 10000)
        )
        
        executor = ContentExecutor(config)
        return executor.execute()
    
    def _execute_step_5(self, input_data: Dict[str, Any]) -> Any:
        """Step 5: Schema Validation and Finalization."""
        from .step_5_finalization import execute_step_5
        
        content_artifact = self.outputs.get("step_4")
        research_output = self.outputs.get("step_2")
        identity_config = self.outputs.get("step_1")
        
        result = execute_step_5(
            content_artifact=content_artifact,
            schema_type=input_data.get("schema_type", "Article"),
            meta_title=input_data.get("meta_title"),
            meta_description=input_data.get("meta_description"),
            research_output=research_output,
            identity_config=identity_config
        )
        
        self.final_output = result.get("final_output")
        self.state.schema_type = input_data.get("schema_type", "Article")
        self.state.validation_status = "passed" if result.get("gate_result", GateResult("", False)).passed else "failed"
        
        return result
    
    def get_execution_state(self) -> Dict[str, Any]:
        """Get current execution state."""
        return self.state.to_dict()
    
    def get_quality_scorecard(self) -> Optional[QualityScorecard]:
        """Get quality scorecard from final output."""
        if self.final_output:
            return self.final_output.quality_scorecard
        return None
