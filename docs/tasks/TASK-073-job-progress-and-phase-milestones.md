# TASK-073: Real-Time Job Progress Tracking & Phase Milestone Reporting

## Status: IMPLEMENTATION
- **Date**: 2026-09-06
- **Autonomy Level**: L2 (Internal async progress engine & schema enhancements, >60% coverage, negative/error path testing, zero regressions)

## Objective
Enable fine-grained, real-time visibility into multi-phase background job executions:
1. **Pydantic Schema Extensions**:
   - Create `PhaseMilestone` schema with `phase: int`, `name: str`, `status: Literal["pending", "running", "completed", "failed", "skipped"]`, `started_at: Optional[datetime]`, `completed_at: Optional[datetime]`, and `duration_ms: Optional[float]`.
   - Add `progress: float` (0.0 to 100.0), `current_phase: Optional[int]`, and `phase_milestones: List[PhaseMilestone]` to `JobResponse`.
2. **Real-Time Progress Engine in Job Processor**:
   - Define standard 10-phase milestone registry for the SEOGEOOrchestrator pipeline (Phases 0 through 9).
   - Dynamically transition milestones (`pending` -> `running` -> `completed` / `failed`) and recalculate `progress` percentage as phases finish.
   - Persist updates to the pluggable job store (`job_store.update(job)`) so concurrent polling clients immediately receive up-to-date execution status.
3. **Resilience & Graceful Handling**:
   - Handle job failure or cancellation with immediate milestone failure status recording and duration measurement.
4. **Verification**:
   - Comprehensive test suite in `tests/test_job_progress.py`.
   - Coverage verification (>60% on modified files).
   - Zero regression across all existing framework suites.
