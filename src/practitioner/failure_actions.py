"""
SEO/GEO Practitioner OS - Failure Action Handler

Handles failure actions during pipeline execution.
Based on json_file.txt specification.
"""

from dataclasses import dataclass
from typing import Dict, List, Any
from .models import FailureAction, GateResult


@dataclass
class FailureContext:
    """Context for failure handling."""
    action: FailureAction
    error_message: str
    retry_count: int
    max_retries: int = 3


@dataclass
class FailureResult:
    """Result of failure action handling."""
    action_taken: FailureAction
    success: bool
    message: str
    retry_allowed: bool
    escalate: bool


class FailureActionHandler:
    """Handles failure actions during pipeline execution."""
    
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
    
    def handle_failure(
        self,
        gate_result: GateResult,
        retry_count: int,
        error_message: str
    ) -> FailureResult:
        """Handle failure based on gate result and retry count."""
        
        # Determine action based on failure severity
        action = self._determine_action(gate_result, retry_count)
        
        # Execute action
        if action == FailureAction.HARD_FAIL:
            return self._hard_fail(gate_result, error_message)
        elif action == FailureAction.REWRITE_WITHIN_STEP:
            return self._rewrite_within_step(retry_count)
        elif action == FailureAction.RETURN_TO_PREVIOUS_STEP:
            return self._return_to_previous_step(gate_result)
        elif action == FailureAction.HALT_AND_REPORT:
            return self._halt_and_report(gate_result, error_message)
        
        return FailureResult(
            action_taken=action,
            success=False,
            message="Unknown failure action",
            retry_allowed=False,
            escalate=True
        )
    
    def _determine_action(
        self,
        gate_result: GateResult,
        retry_count: int
    ) -> FailureAction:
        """Determine which failure action to take."""
        
        # Check if max retries exceeded
        if retry_count >= self.max_retries:
            return FailureAction.HARD_FAIL
        
        # Check severity of errors
        for error in gate_result.errors:
            # Hard fail conditions
            if "identity leak" in error.lower():
                return FailureAction.HARD_FAIL
            if "fabricated biography" in error.lower():
                return FailureAction.HARD_FAIL
            if "below threshold" in error.lower():
                return FailureAction.HARD_FAIL
        
        # Soft fail - allow retry
        if retry_count < self.max_retries:
            return FailureAction.REWRITE_WITHIN_STEP
        
        # Exceeded retries - escalate
        return FailureAction.HALT_AND_REPORT
    
    def _hard_fail(
        self,
        gate_result: GateResult,
        error_message: str
    ) -> FailureResult:
        """Execute HARD_FAIL action."""
        return FailureResult(
            action_taken=FailureAction.HARD_FAIL,
            success=False,
            message=f"HARD_FAIL: {error_message}",
            retry_allowed=False,
            escalate=True
        )
    
    def _rewrite_within_step(
        self,
        retry_count: int
    ) -> FailureResult:
        """Execute REWRITE_WITHIN_STEP action."""
        return FailureResult(
            action_taken=FailureAction.REWRITE_WITHIN_STEP,
            success=True,
            message=f"Retry {retry_count + 1} of {self.max_retries}",
            retry_allowed=True,
            escalate=False
        )
    
    def _return_to_previous_step(
        self,
        gate_result: GateResult
    ) -> FailureResult:
        """Execute RETURN_TO_PREVIOUS_STEP action."""
        return FailureResult(
            action_taken=FailureAction.RETURN_TO_PREVIOUS_STEP,
            success=True,
            message="Returning to previous step for re-execution",
            retry_allowed=True,
            escalate=False
        )
    
    def _halt_and_report(
        self,
        gate_result: GateResult,
        error_message: str
    ) -> FailureResult:
        """Execute HALT_AND_REPORT action."""
        return FailureResult(
            action_taken=FailureAction.HALT_AND_REPORT,
            success=False,
            message=f"HALT_AND_REPORT: {error_message}",
            retry_allowed=False,
            escalate=True
        )
    
    def determine_failure_action(
        self,
        gate_result: GateResult
    ) -> FailureAction:
        """Determine failure action based on gate result."""
        return self._determine_action(gate_result, 0)
