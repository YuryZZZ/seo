"""
Orchestrator Agent for SEO/GEO Framework

This agent coordinates the 10-agent orchestration system for comprehensive
SEO and GEO content optimization.
"""

import asyncio
import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class AgentType(Enum):
    """Types of agents in the SEO/GEO orchestration system."""
    RESEARCH_AGENT = "research_agent"
    ENTITY_AGENT = "entity_agent"
    CONTENT_AGENT = "content_agent"
    SEO_AGENT = "seo_agent"
    VALIDATION_AGENT = "validation_agent"
    OPTIMIZATION_AGENT = "optimization_agent"
    GEO_AGENT = "geo_agent"
    SCHEMA_AGENT = "schema_agent"
    BACKLINK_AGENT = "backlink_agent"
    ANALYTICS_AGENT = "analytics_agent"


@dataclass
class AgentStatus:
    """Status of an individual agent."""
    agent_type: AgentType
    is_running: bool = False
    last_execution: Optional[float] = None
    success_count: int = 0
    error_count: int = 0
    current_task: Optional[str] = None


@dataclass
class OrchestrationResult:
    """Result of orchestration process."""
    success: bool
    results: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    execution_time: float = 0.0
    agent_statuses: Dict[AgentType, AgentStatus] = field(default_factory=dict)


class OrchestratorAgent:
    """Main orchestrator agent that coordinates all SEO/GEO agents."""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize the orchestrator agent.
        
        Args:
            config: Configuration dictionary for the orchestrator
        """
        self.config = config or {}
        self.agents: Dict[AgentType, Any] = {}
        self.agent_statuses: Dict[AgentType, AgentStatus] = {}
        self.workflow_registry: Dict[str, List[AgentType]] = {}
        
        # Initialize agent statuses
        for agent_type in AgentType:
            self.agent_statuses[agent_type] = AgentStatus(agent_type=agent_type)
        
        # Define default workflows
        self._register_default_workflows()
        
        logger.info(f"OrchestratorAgent initialized with {len(AgentType)} agent types")
    
    def _register_default_workflows(self) -> None:
        """Register default workflows for SEO/GEO processing."""
        # Full SEO/GEO workflow
        self.workflow_registry["full_seo_geo"] = [
            AgentType.RESEARCH_AGENT,
            AgentType.ENTITY_AGENT,
            AgentType.GEO_AGENT,
            AgentType.CONTENT_AGENT,
            AgentType.SEO_AGENT,
            AgentType.SCHEMA_AGENT,
            AgentType.OPTIMIZATION_AGENT,
            AgentType.VALIDATION_AGENT,
            AgentType.BACKLINK_AGENT,
            AgentType.ANALYTICS_AGENT
        ]
        
        # Quick SEO audit workflow
        self.workflow_registry["quick_audit"] = [
            AgentType.RESEARCH_AGENT,
            AgentType.SEO_AGENT,
            AgentType.VALIDATION_AGENT
        ]
        
        # Content creation workflow
        self.workflow_registry["content_creation"] = [
            AgentType.RESEARCH_AGENT,
            AgentType.ENTITY_AGENT,
            AgentType.CONTENT_AGENT,
            AgentType.SEO_AGENT,
            AgentType.VALIDATION_AGENT
        ]
        
        # Geo-targeting workflow
        self.workflow_registry["geo_targeting"] = [
            AgentType.GEO_AGENT,
            AgentType.CONTENT_AGENT,
            AgentType.SEO_AGENT,
            AgentType.VALIDATION_AGENT
        ]

        # SEO template build workflow (pillar/spokes/templates/apps)
        self.workflow_registry["seo_template_build"] = [
            AgentType.RESEARCH_AGENT,
            AgentType.ENTITY_AGENT,
            AgentType.CONTENT_AGENT,
            AgentType.SEO_AGENT,
            AgentType.SCHEMA_AGENT,
            AgentType.VALIDATION_AGENT,
        ]

        # SEO app rollout workflow (tracking + iteration)
        self.workflow_registry["seo_app_rollout"] = [
            AgentType.RESEARCH_AGENT,
            AgentType.SEO_AGENT,
            AgentType.SCHEMA_AGENT,
            AgentType.BACKLINK_AGENT,
            AgentType.ANALYTICS_AGENT,
            AgentType.OPTIMIZATION_AGENT,
            AgentType.VALIDATION_AGENT,
        ]

        # Local SEO growth workflow
        self.workflow_registry["local_seo_growth"] = [
            AgentType.GEO_AGENT,
            AgentType.RESEARCH_AGENT,
            AgentType.CONTENT_AGENT,
            AgentType.SEO_AGENT,
            AgentType.SCHEMA_AGENT,
            AgentType.ANALYTICS_AGENT,
        ]
    
    def register_agent(self, agent_type: AgentType, agent_instance: Any) -> None:
        """Register an agent instance with the orchestrator.
        
        Args:
            agent_type: Type of agent to register
            agent_instance: The agent instance
        """
        self.agents[agent_type] = agent_instance
        logger.info(f"Registered agent: {agent_type.value}")
    
    def get_agent(self, agent_type: AgentType) -> Optional[Any]:
        """Get a registered agent by type.
        
        Args:
            agent_type: Type of agent to retrieve
            
        Returns:
            Agent instance or None if not registered
        """
        return self.agents.get(agent_type)
    
    def update_agent_status(self, agent_type: AgentType, 
                           is_running: bool = None,
                           task: Optional[str] = None,
                           success: bool = None) -> None:
        """Update the status of an agent.
        
        Args:
            agent_type: Type of agent to update
            is_running: Whether the agent is currently running
            task: Current task description
            success: Whether the last operation was successful
        """
        status = self.agent_statuses[agent_type]
        
        if is_running is not None:
            status.is_running = is_running
        
        if task is not None:
            status.current_task = task
        
        if success is not None:
            if success:
                status.success_count += 1
            else:
                status.error_count += 1
        
        status.last_execution = asyncio.get_event_loop().time() if asyncio.get_event_loop() else None
    
    async def execute_workflow(self, workflow_name: str, 
                             input_data: Dict[str, Any]) -> OrchestrationResult:
        """Execute a registered workflow.
        
        Args:
            workflow_name: Name of the workflow to execute
            input_data: Input data for the workflow
            
        Returns:
            OrchestrationResult with execution results
        """
        if workflow_name not in self.workflow_registry:
            return OrchestrationResult(
                success=False,
                errors=[f"Workflow '{workflow_name}' not found"]
            )
        
        workflow = self.workflow_registry[workflow_name]
        results = {}
        errors = []
        
        import time
        start_time = time.time()
        
        logger.info(f"Starting workflow '{workflow_name}' with {len(workflow)} agents")
        
        # Execute agents in sequence
        for agent_type in workflow:
            agent = self.get_agent(agent_type)
            if not agent:
                error_msg = f"Agent {agent_type.value} not registered"
                errors.append(error_msg)
                logger.error(error_msg)
                continue
            
            try:
                # Update agent status
                self.update_agent_status(agent_type, is_running=True, 
                                       task=f"Executing {workflow_name}")
                
                # Execute agent
                # Note: This assumes agents have an async execute method
                if hasattr(agent, 'execute'):
                    agent_result = await agent.execute(input_data)
                    results[agent_type.value] = agent_result
                else:
                    # Try sync execution
                    agent_result = agent.execute(input_data)
                    results[agent_type.value] = agent_result
                
                # Update status
                self.update_agent_status(agent_type, is_running=False, success=True)
                logger.info(f"Agent {agent_type.value} completed successfully")
                
            except Exception as e:
                error_msg = f"Agent {agent_type.value} failed: {str(e)}"
                errors.append(error_msg)
                self.update_agent_status(agent_type, is_running=False, success=False)
                logger.error(error_msg, exc_info=True)
        
        execution_time = time.time() - start_time
        
        return OrchestrationResult(
            success=len(errors) == 0,
            results=results,
            errors=errors,
            execution_time=execution_time,
            agent_statuses=self.agent_statuses.copy()
        )
    
    def get_workflow_names(self) -> List[str]:
        """Get list of registered workflow names.
        
        Returns:
            List of workflow names
        """
        return list(self.workflow_registry.keys())
    
    def create_custom_workflow(self, name: str, agent_sequence: List[AgentType]) -> bool:
        """Create a custom workflow.
        
        Args:
            name: Name of the workflow
            agent_sequence: Sequence of agents to execute
            
        Returns:
            True if created successfully, False otherwise
        """
        if name in self.workflow_registry:
            logger.warning(f"Workflow '{name}' already exists, overwriting")
        
        self.workflow_registry[name] = agent_sequence
        logger.info(f"Created custom workflow '{name}' with {len(agent_sequence)} agents")
        return True
    
    def get_system_status(self) -> Dict[str, Any]:
        """Get current system status.
        
        Returns:
            Dictionary with system status information
        """
        total_agents = len(AgentType)
        registered_agents = len(self.agents)
        running_agents = sum(1 for status in self.agent_statuses.values() 
                           if status.is_running)
        
        return {
            "total_agent_types": total_agents,
            "registered_agents": registered_agents,
            "running_agents": running_agents,
            "workflows_registered": len(self.workflow_registry),
            "agent_statuses": {
                agent_type.value: {
                    "is_running": status.is_running,
                    "success_count": status.success_count,
                    "error_count": status.error_count,
                    "current_task": status.current_task
                }
                for agent_type, status in self.agent_statuses.items()
            }
        }
    
    async def health_check(self) -> Dict[str, Any]:
        """Perform health check on all registered agents.
        
        Returns:
            Dictionary with health check results
        """
        health_results = {}
        
        for agent_type, agent in self.agents.items():
            try:
                # Check if agent has health_check method
                if hasattr(agent, 'health_check'):
                    if asyncio.iscoroutinefunction(agent.health_check):
                        health_status = await agent.health_check()
                    else:
                        health_status = agent.health_check()
                else:
                    # Basic health check - just see if agent exists
                    health_status = {"status": "unknown", "message": "No health_check method"}
                
                health_results[agent_type.value] = {
                    "status": "healthy",
                    "details": health_status
                }
                
            except Exception as e:
                health_results[agent_type.value] = {
                    "status": "unhealthy",
                    "error": str(e)
                }
        
        return health_results


# Example usage
if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(level=logging.INFO)
    
    # Create orchestrator
    orchestrator = OrchestratorAgent()
    
    # Print available workflows
    print("Available workflows:", orchestrator.get_workflow_names())
    
    # Print system status
    status = orchestrator.get_system_status()
    print(f"System Status: {status['registered_agents']}/{status['total_agent_types']} agents registered")
