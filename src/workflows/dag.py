"""
DAG (Directed Acyclic Graph) implementation for workflow orchestration.
"""
import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Set, Callable, Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class DAGNode:
    """Represents a node in the workflow DAG."""
    id: str
    task: Callable
    dependencies: Set[str] = field(default_factory=set)
    status: str = "pending"  # pending, running, completed, failed
    result: Any = None
    error: Optional[Exception] = None

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        if isinstance(other, DAGNode):
            return self.id == other.id
        return False


class WorkflowDAG:
    """
    Directed Acyclic Graph for workflow orchestration.
    Supports parallel execution of independent tasks.
    """

    def __init__(self, name: str):
        self.name = name
        self.nodes: Dict[str, DAGNode] = {}
        self._execution_context: Dict[str, Any] = {}

    def add_task(self, id: str, task: Callable, dependencies: list = None) -> None:
        """Add a task node to the DAG."""
        if id in self.nodes:
            raise ValueError(f"Task with id '{id}' already exists")

        deps = set(dependencies) if dependencies else set()
        
        # Validate dependencies exist
        for dep in deps:
            if dep not in self.nodes:
                raise ValueError(f"Dependency '{dep}' does not exist")

        node = DAGNode(id=id, task=task, dependencies=deps)
        self.nodes[id] = node
        logger.debug(f"Added task '{id}' with dependencies: {deps}")

    def validate(self) -> List[str]:
        """
        Validate the DAG structure.
        Returns list of validation errors (empty if valid).
        """
        errors = []

        # Check for cycles using DFS
        visited = set()
        rec_stack = set()

        def has_cycle(node_id: str) -> bool:
            visited.add(node_id)
            rec_stack.add(node_id)

            node = self.nodes.get(node_id)
            if node:
                for dep in node.dependencies:
                    if dep not in visited:
                        if has_cycle(dep):
                            return True
                    elif dep in rec_stack:
                        return True

            rec_stack.remove(node_id)
            return False

        for node_id in self.nodes:
            if node_id not in visited:
                if has_cycle(node_id):
                    errors.append(f"Cycle detected involving task '{node_id}'")

        # Check for missing dependencies
        for node_id, node in self.nodes.items():
            for dep in node.dependencies:
                if dep not in self.nodes:
                    errors.append(f"Task '{node_id}' has missing dependency '{dep}'")

        # Check for orphan nodes (no path to them)
        if len(self.nodes) > 1:
            roots = self._get_root_nodes()
            if not roots:
                errors.append("No root nodes found - all tasks have dependencies")

        return errors

    def _get_root_nodes(self) -> List[str]:
        """Get nodes with no dependencies (entry points)."""
        return [
            node_id for node_id, node in self.nodes.items()
            if not node.dependencies
        ]

    def get_execution_order(self) -> List[str]:
        """
        Get topological order for sequential execution.
        For parallel execution, use execute() directly.
        """
        # Kahn's algorithm for topological sort
        in_degree = defaultdict(int)
        graph = defaultdict(list)

        # Build graph and in-degree count
        for node_id, node in self.nodes.items():
            in_degree[node_id]  # Ensure all nodes are in the dict
            for dep in node.dependencies:
                graph[dep].append(node_id)
                in_degree[node_id] += 1

        # Start with nodes that have no dependencies
        queue = [node_id for node_id in self.nodes if in_degree[node_id] == 0]
        result = []

        while queue:
            # Sort for deterministic order
            queue.sort()
            node_id = queue.pop(0)
            result.append(node_id)

            for dependent in graph[node_id]:
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    queue.append(dependent)

        if len(result) != len(self.nodes):
            raise ValueError("Graph contains a cycle")

        return result

    async def execute(self) -> Dict:
        """
        Execute the DAG with maximum parallelism.
        Returns execution results for all nodes.
        """
        errors = self.validate()
        if errors:
            raise ValueError(f"DAG validation failed: {errors}")

        # Reset all nodes
        for node in self.nodes.values():
            node.status = "pending"
            node.result = None
            node.error = None

        self._execution_context = {}
        completed: Set[str] = set()
        failed: Set[str] = set()

        while len(completed) + len(failed) < len(self.nodes):
            # Find tasks ready to run (all dependencies completed)
            ready = []
            for node_id, node in self.nodes.items():
                if node.status == "pending":
                    if node.dependencies.issubset(completed):
                        ready.append(node_id)

            if not ready:
                # Check if we're stuck (some dependencies failed)
                stuck = [
                    node_id for node_id, node in self.nodes.items()
                    if node.status == "pending" and 
                    any(d in failed for d in node.dependencies)
                ]
                if stuck:
                    for node_id in stuck:
                        self.nodes[node_id].status = "failed"
                        self.nodes[node_id].error = Exception("Dependency failed")
                        failed.add(node_id)
                    continue

                # No ready tasks and no stuck tasks - something is wrong
                break

            # Execute ready tasks in parallel
            tasks = [self._execute_node(node_id) for node_id in ready]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for node_id, result in zip(ready, results):
                node = self.nodes[node_id]
                if isinstance(result, Exception):
                    node.status = "failed"
                    node.error = result
                    failed.add(node_id)
                    logger.error(f"Task '{node_id}' failed: {result}")
                else:
                    node.status = "completed"
                    node.result = result
                    completed.add(node_id)
                    self._execution_context[node_id] = result
                    logger.debug(f"Task '{node_id}' completed")

        return {
            "workflow": self.name,
            "completed": list(completed),
            "failed": list(failed),
            "results": {
                node_id: {
                    "status": node.status,
                    "result": node.result,
                    "error": str(node.error) if node.error else None
                }
                for node_id, node in self.nodes.items()
            }
        }

    async def _execute_node(self, node_id: str) -> Any:
        """Execute a single node's task."""
        node = self.nodes[node_id]
        node.status = "running"
        logger.info(f"Executing task '{node_id}'")

        try:
            # Get results from dependencies
            dep_results = {
                dep: self._execution_context.get(dep)
                for dep in node.dependencies
            }

            # Execute the task
            if asyncio.iscoroutinefunction(node.task):
                result = await node.task(context=dep_results, node_id=node_id)
            else:
                result = node.task(context=dep_results, node_id=node_id)

            return result
        except Exception as e:
            logger.exception(f"Task '{node_id}' raised exception")
            raise

    def get_node(self, node_id: str) -> Optional[DAGNode]:
        """Get a node by ID."""
        return self.nodes.get(node_id)

    def get_status(self) -> Dict[str, str]:
        """Get status of all nodes."""
        return {node_id: node.status for node_id, node in self.nodes.items()}
