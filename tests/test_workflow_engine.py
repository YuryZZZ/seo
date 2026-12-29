"""Tests for WorkflowEngine and Automation Core Components."""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.workflow_engine import (
    WorkflowEngine,
    WorkflowStep,
    WorkflowStatus,
    WorkflowInstance,
)
from automation.validator import DataValidator
from automation.workflow_manager import WorkflowManager


def test_workflow_creation():
    engine = WorkflowEngine()
    step1 = WorkflowStep(name="step1", action=lambda: None)
    step2 = WorkflowStep(name="step2", action=lambda: None, depends_on=["step1"])

    workflow_id = engine.create_workflow("test_flow", [step1, step2])
    assert isinstance(workflow_id, str)
    assert len(workflow_id) > 0

    status = engine.get_workflow_status(workflow_id)
    assert status == WorkflowStatus.PENDING


def test_workflow_linear_execution():
    engine = WorkflowEngine()
    execution_log = []

    step1 = WorkflowStep(name="init", action=lambda: execution_log.append("init"))
    step2 = WorkflowStep(name="process", action=lambda: execution_log.append("process"), depends_on=["init"])
    step3 = WorkflowStep(name="finalize", action=lambda: execution_log.append("finalize"), depends_on=["process"])

    wf_id = engine.create_workflow("linear_flow", [step1, step2, step3])
    result = engine.execute_workflow(wf_id)

    assert result["status"] == WorkflowStatus.COMPLETED.value
    assert execution_log == ["init", "process", "finalize"]
    assert result["completed_steps"] == ["init", "process", "finalize"]
    assert result["failed_step"] is None
    assert result["error"] is None

    assert engine.get_workflow_status(wf_id) == WorkflowStatus.COMPLETED


def test_workflow_branching_and_joining():
    engine = WorkflowEngine()
    executed = set()

    step_root = WorkflowStep(name="root", action=lambda: executed.add("root"))
    step_b1 = WorkflowStep(name="branch1", action=lambda: executed.add("b1"), depends_on=["root"])
    step_b2 = WorkflowStep(name="branch2", action=lambda: executed.add("b2"), depends_on=["root"])
    step_join = WorkflowStep(name="join", action=lambda: executed.add("join"), depends_on=["branch1", "branch2"])

    wf_id = engine.create_workflow("dag_flow", [step_root, step_b1, step_b2, step_join])
    result = engine.execute_workflow(wf_id)

    assert result["status"] == WorkflowStatus.COMPLETED.value
    assert executed == {"root", "b1", "b2", "join"}


def test_workflow_step_action_failure():
    engine = WorkflowEngine()
    execution_log = []

    def failing_action():
        raise RuntimeError("Disk write failed")

    step1 = WorkflowStep(name="good_step", action=lambda: execution_log.append("good"))
    step2 = WorkflowStep(name="bad_step", action=failing_action, depends_on=["good_step"])
    step3 = WorkflowStep(name="unreachable", action=lambda: execution_log.append("unreachable"), depends_on=["bad_step"])

    wf_id = engine.create_workflow("failing_flow", [step1, step2, step3])
    result = engine.execute_workflow(wf_id)

    assert result["status"] == WorkflowStatus.FAILED.value
    assert result["failed_step"] == "bad_step"
    assert "Disk write failed" in result["error"]
    assert execution_log == ["good"]
    assert engine.get_workflow_status(wf_id) == WorkflowStatus.FAILED


def test_workflow_circular_dependency():
    engine = WorkflowEngine()
    step_a = WorkflowStep(name="step_a", action=lambda: None, depends_on=["step_b"])
    step_b = WorkflowStep(name="step_b", action=lambda: None, depends_on=["step_a"])

    wf_id = engine.create_workflow("circular_flow", [step_a, step_b])
    result = engine.execute_workflow(wf_id)

    assert result["status"] == WorkflowStatus.FAILED.value
    assert "Circular dependency" in result["error"]


def test_workflow_unresolved_dependency():
    engine = WorkflowEngine()
    step = WorkflowStep(name="step_orphan", action=lambda: None, depends_on=["non_existent_step"])

    wf_id = engine.create_workflow("orphan_flow", [step])
    result = engine.execute_workflow(wf_id)

    assert result["status"] == WorkflowStatus.FAILED.value
    assert "unresolved dependencies" in result["error"]


def test_workflow_not_found_errors():
    engine = WorkflowEngine()

    with pytest.raises(ValueError, match="not found"):
        engine.execute_workflow("invalid_id")

    with pytest.raises(ValueError, match="not found"):
        engine.get_workflow_status("invalid_id")

    assert engine.pause_workflow("invalid_id") is False
    assert engine.resume_workflow("invalid_id") is False


def test_workflow_already_running():
    engine = WorkflowEngine()
    wf_id = engine.create_workflow("dummy", [WorkflowStep("step", lambda: None)])
    engine._workflows[wf_id].status = WorkflowStatus.RUNNING

    with pytest.raises(RuntimeError, match="already running"):
        engine.execute_workflow(wf_id)


def test_workflow_pause_and_resume():
    engine = WorkflowEngine()
    log = []

    def pausing_action():
        log.append("step1")
        # trigger pause on current workflow
        engine.pause_workflow(wf_id)

    step1 = WorkflowStep("step1", action=pausing_action)
    step2 = WorkflowStep("step2", action=lambda: log.append("step2"), depends_on=["step1"])

    wf_id = engine.create_workflow("pausable", [step1, step2])

    # Attempt to pause when PENDING (should return False)
    assert engine.pause_workflow(wf_id) is False

    # Attempt to resume when PENDING (should return False)
    assert engine.resume_workflow(wf_id) is False

    # Execute workflow - step 1 will trigger pause before step 2 runs in the next loop iteration
    res = engine.execute_workflow(wf_id)
    assert res["status"] == WorkflowStatus.PAUSED.value
    assert log == ["step1"]
    assert engine.get_workflow_status(wf_id) == WorkflowStatus.PAUSED

    # Resume the workflow
    resumed = engine.resume_workflow(wf_id)
    assert resumed is True
    assert log == ["step1", "step2"]
    assert engine.get_workflow_status(wf_id) == WorkflowStatus.COMPLETED


# ==============================================================================
# DataValidator & WorkflowManager Tests
# ==============================================================================

def test_data_validator_full_valid():
    validator = DataValidator()
    full_row = {col: "value" for col in validator.all_required}
    res = validator.validate_row(full_row)
    assert res["is_valid"] is True
    assert res["missing_count"] == 0
    assert res["missing_columns"] == []
    assert res["column_count"] == len(validator.all_required)


def test_data_validator_missing_columns():
    validator = DataValidator()
    partial_row = {"post_id": 1, "post_title": "Example Title"}
    res = validator.validate_row(partial_row)
    assert res["is_valid"] is False
    assert res["missing_count"] > 0
    assert "canonical_url" in res["missing_columns"]


def test_workflow_manager_pipeline_run():
    wm = WorkflowManager()
    # verify run_pipeline executes cleanly
    wm.run_pipeline("SEO_Test_Pipeline")
    assert wm.logger.name == "WorkflowManager"
