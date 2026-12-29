"""Workflow Engine for SEO/GEO Framework.
Manages workflow execution with dependency tracking and state management.
"""

import uuid
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Callable, Optional, Any
from enum import Enum
from datetime import datetime

logger = logging.getLogger(__name__)


class WorkflowStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"


@dataclass
class WorkflowStep:
    name: str
    action: Callable
    depends_on: List[str] = field(default_factory=list)


@dataclass
class WorkflowInstance:
    workflow_id: str
    name: str
    steps: Dict[str, WorkflowStep]
    status: WorkflowStatus = WorkflowStatus.PENDING
    completed_steps: List[str] = field(default_factory=list)
    failed_step: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class WorkflowEngine:
    def __init__(self) -> None:
        self._workflows: Dict[str, WorkflowInstance] = {}
        self._paused: set = set()
    
    def create_workflow(self, name: str, steps: List[WorkflowStep]) -> str:
        workflow_id = str(uuid.uuid4())
        steps_dict = {step.name: step for step in steps}
        workflow = WorkflowInstance(
            workflow_id=workflow_id,
            name=name,
            steps=steps_dict
        )
        self._workflows[workflow_id] = workflow
        logger.info(f"Created workflow '{name}' with ID: {workflow_id}")
        return workflow_id
    
    def execute_workflow(self, workflow_id: str, resume: bool = False) -> Dict[str, Any]:
        if workflow_id not in self._workflows:
            raise ValueError(f"Workflow {workflow_id} not found")
        
        workflow = self._workflows[workflow_id]
        if workflow.status == WorkflowStatus.RUNNING:
            raise RuntimeError(f"Workflow {workflow_id} is already running")
        
        workflow.status = WorkflowStatus.RUNNING
        if not resume:
            workflow.started_at = datetime.now()
            workflow.completed_steps = []
        workflow.failed_step = None
        workflow.error_message = None
        
        try:
            pending_steps = set(workflow.steps.keys()) - set(workflow.completed_steps)
            
            while pending_steps:
                if workflow_id in self._paused:
                    workflow.status = WorkflowStatus.PAUSED
                    return {
                        "workflow_id": workflow_id,
                        "status": workflow.status.value,
                        "message": "Workflow paused"
                    }
                
                executable = []
                for step_name in pending_steps:
                    step = workflow.steps[step_name]
                    if all(dep in workflow.completed_steps for dep in step.depends_on):
                        executable.append(step_name)
                
                if not executable:
                    raise RuntimeError("Circular dependency detected or unresolved dependencies")
                
                for step_name in executable:
                    step = workflow.steps[step_name]
                    try:
                        logger.info(f"Executing step '{step_name}' in workflow {workflow_id}")
                        step.action()
                        workflow.completed_steps.append(step_name)
                        pending_steps.remove(step_name)
                    except Exception as e:
                        workflow.failed_step = step_name
                        workflow.error_message = str(e)
                        workflow.status = WorkflowStatus.FAILED
                        logger.error(f"Step '{step_name}' failed: {e}")
                        return {
                            "workflow_id": workflow_id,
                            "status": workflow.status.value,
                            "failed_step": step_name,
                            "error": str(e)
                        }
            
            workflow.status = WorkflowStatus.COMPLETED
            workflow.completed_at = datetime.now()
            logger.info(f"Workflow {workflow_id} completed successfully")
            
        except Exception as e:
            workflow.status = WorkflowStatus.FAILED
            workflow.error_message = str(e)
            logger.error(f"Workflow {workflow_id} failed: {e}")
        
        return {
            "workflow_id": workflow_id,
            "status": workflow.status.value,
            "completed_steps": workflow.completed_steps,
            "failed_step": workflow.failed_step,
            "error": workflow.error_message
        }
    
    def pause_workflow(self, workflow_id: str) -> bool:
        if workflow_id not in self._workflows:
            return False
        workflow = self._workflows[workflow_id]
        if workflow.status != WorkflowStatus.RUNNING:
            return False
        self._paused.add(workflow_id)
        workflow.status = WorkflowStatus.PAUSED
        logger.info(f"Workflow {workflow_id} paused")
        return True
    
    def resume_workflow(self, workflow_id: str) -> bool:
        if workflow_id not in self._workflows:
            return False
        workflow = self._workflows[workflow_id]
        if workflow.status != WorkflowStatus.PAUSED:
            return False
        self._paused.discard(workflow_id)
        logger.info(f"Workflow {workflow_id} resumed")
        result = self.execute_workflow(workflow_id, resume=True)
        return result["status"] == WorkflowStatus.COMPLETED.value
    
    def get_workflow_status(self, workflow_id: str) -> WorkflowStatus:
        if workflow_id not in self._workflows:
            raise ValueError(f"Workflow {workflow_id} not found")
        return self._workflows[workflow_id].status
