"""Agent Registry with Capability Negotiation

Centralized registry for agent discovery and capability-based routing.
Enables dynamic agent registration, health monitoring, and capability matching.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Type, Set, Any
from enum import Enum
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class AgentCapability(Enum):
    """Available agent capabilities in the SEO/GEO framework."""
    KEYWORD_ANALYSIS = "keyword_analysis"
    CONTENT_GENERATION = "content_generation"
    TECHNICAL_AUDIT = "technical_audit"
    BACKLINK_ANALYSIS = "backlink_analysis"
    SCHEMA_MARKUP = "schema_markup"
    GEO_OPTIMIZATION = "geo_optimization"
    MEDIA_OPTIMIZATION = "media_optimization"
    RESEARCH_ANALYSIS = "research_analysis"
    CONTENT_OPTIMIZATION = "content_optimization"
    QUALITY_ASSURANCE = "quality_assurance"


@dataclass
class AgentMetadata:
    """Metadata for registered agents."""
    name: str
    agent_class: Type
    capabilities: Set[AgentCapability]
    priority: int = 0
    max_concurrent_tasks: int = 1
    current_tasks: int = 0
    healthy: bool = True
    last_health_check: Optional[datetime] = None
    config: Dict[str, Any] = field(default_factory=dict)
    
    def can_accept_task(self) -> bool:
        """Check if agent can accept additional tasks."""
        return self.healthy and self.current_tasks < self.max_concurrent_tasks
    
    def increment_tasks(self) -> None:
        """Increment current task count."""
        if self.current_tasks < self.max_concurrent_tasks:
            self.current_tasks += 1
        else:
            logger.warning(f"Agent {self.name} at max capacity ({self.max_concurrent_tasks})")
    
    def decrement_tasks(self) -> None:
        """Decrement current task count."""
        if self.current_tasks > 0:
            self.current_tasks -= 1


class AgentRegistry:
    """Singleton registry for agent management and capability-based discovery."""
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._agents: Dict[str, AgentMetadata] = {}
            cls._instance._capability_index: Dict[AgentCapability, List[str]] = {
                capability: [] for capability in AgentCapability
            }
            cls._instance._logger = logger
        return cls._instance
    
    def register(self, name: str, agent_class: Type, capabilities: Set[AgentCapability], **kwargs) -> None:
        """Register agent with capabilities.
        
        Args:
            name: Unique agent identifier
            agent_class: Agent class type
            capabilities: Set of capabilities the agent provides
            **kwargs: Additional metadata (priority, max_concurrent_tasks, config)
        """
        if name in self._agents:
            self._logger.warning(f"Agent '{name}' already registered. Overwriting.")
        
        # Create agent metadata
        metadata = AgentMetadata(
            name=name,
            agent_class=agent_class,
            capabilities=capabilities,
            priority=kwargs.get('priority', 0),
            max_concurrent_tasks=kwargs.get('max_concurrent_tasks', 1),
            config=kwargs.get('config', {})
        )
        
        # Store in registry
        self._agents[name] = metadata
        
        # Update capability index
        for capability in capabilities:
            if name not in self._capability_index[capability]:
                self._capability_index[capability].append(name)
        
        self._logger.info(f"Registered agent '{name}' with capabilities: {[c.value for c in capabilities]}")
    
    def unregister(self, name: str) -> bool:
        """Remove agent from registry.
        
        Args:
            name: Agent identifier
            
        Returns:
            True if agent was removed, False if not found
        """
        if name not in self._agents:
            self._logger.warning(f"Agent '{name}' not found in registry")
            return False
        
        # Remove from capability index
        agent_capabilities = self._agents[name].capabilities
        for capability in agent_capabilities:
            if name in self._capability_index[capability]:
                self._capability_index[capability].remove(name)
        
        # Remove from agents dict
        del self._agents[name]
        
        self._logger.info(f"Unregistered agent '{name}'")
        return True
    
    def get_agent(self, name: str) -> Optional[AgentMetadata]:
        """Get agent by name.
        
        Args:
            name: Agent identifier
            
        Returns:
            AgentMetadata if found, None otherwise
        """
        return self._agents.get(name)
    
    def find_by_capability(self, capability: AgentCapability) -> List[AgentMetadata]:
        """Find all agents with specific capability.
        
        Args:
            capability: Required capability
            
        Returns:
            List of agents with the capability (healthy agents first)
        """
        agent_names = self._capability_index.get(capability, [])
        agents = [self._agents[name] for name in agent_names if name in self._agents]
        
        # Sort by health status (healthy first), then priority (descending)
        agents.sort(key=lambda a: (not a.healthy, -a.priority))
        return agents
    
    def find_best_for_task(self, required_capabilities: Set[AgentCapability]) -> Optional[AgentMetadata]:
        """Find best agent matching all required capabilities.
        
        Args:
            required_capabilities: Set of capabilities required for the task
            
        Returns:
            Best matching AgentMetadata, or None if no suitable agent
        """
        if not required_capabilities:
            return None
        
        # Start with all agents
        candidates = list(self._agents.values())
        
        # Filter by required capabilities
        for capability in required_capabilities:
            candidates = [agent for agent in candidates if capability in agent.capabilities]
        
        if not candidates:
            self._logger.warning(
                f"No agents found with all required capabilities: {[c.value for c in required_capabilities]}"
            )
            return None
        
        # Filter by health and capacity
        available_candidates = [agent for agent in candidates if agent.can_accept_task()]
        
        if not available_candidates:
            self._logger.warning(
                f"Agents with required capabilities found but none are available: {[a.name for a in candidates]}"
            )
            return None
        
        # Score agents: higher priority, lower current load
        def score_agent(agent: AgentMetadata) -> float:
            priority_score = agent.priority * 100
            load_ratio = agent.current_tasks / max(agent.max_concurrent_tasks, 1)
            load_score = (1 - load_ratio) * 50
            return priority_score + load_score
        
        # Return best scoring agent
        best_agent = max(available_candidates, key=score_agent)
        
        self._logger.debug(
            f"Selected agent '{best_agent.name}' for capabilities: {[c.value for c in required_capabilities]}"
        )
        return best_agent
    
    def get_all_healthy(self) -> List[AgentMetadata]:
        """Get all healthy agents.
        
        Returns:
            List of healthy agents sorted by priority (descending)
        """
        healthy_agents = [agent for agent in self._agents.values() if agent.healthy]
        healthy_agents.sort(key=lambda a: -a.priority)
        return healthy_agents
    
    def update_health(self, name: str, healthy: bool) -> None:
        """Update agent health status.
        
        Args:
            name: Agent identifier
            healthy: New health status
        """
        if name not in self._agents:
            self._logger.error(f"Cannot update health for unknown agent '{name}'")
            return
        
        agent = self._agents[name]
        agent.healthy = healthy
        agent.last_health_check = datetime.now()
        
        status = "healthy" if healthy else "unhealthy"
        self._logger.info(f"Updated agent '{name}' health status to '{status}'")
    
    def list_all(self) -> List[Dict[str, Any]]:
        """Get summary of all registered agents.
        
        Returns:
            List of agent summaries
        """
        summaries = []
        for name, agent in self._agents.items():
            summaries.append({
                'name': name,
                'capabilities': [c.value for c in agent.capabilities],
                'priority': agent.priority,
                'healthy': agent.healthy,
                'current_tasks': agent.current_tasks,
                'max_concurrent_tasks': agent.max_concurrent_tasks,
                'last_health_check': agent.last_health_check
            })
        return summaries
    
    def get_agent_count(self) -> int:
        """Get total number of registered agents."""
        return len(self._agents)
    
    def clear(self) -> None:
        """Clear all registered agents (for testing)."""
        self._agents.clear()
        for capability in self._capability_index:
            self._capability_index[capability].clear()
        self._logger.info("Cleared all agents from registry")
