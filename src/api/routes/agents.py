from fastapi import APIRouter, HTTPException
from datetime import datetime
from typing import Dict, Any, List
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

from src.api.schemas import AgentStatusResponse
from src.api.exceptions import NotFoundError

router = APIRouter(prefix="/api/v1", tags=["agents"])

# Agent registry with status tracking
AGENTS_REGISTRY: Dict[str, Dict[str, Any]] = {
    "ia_architect": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
    "master_copywriter": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
    "schema_engineer": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
    "media_studio": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
    "geo_researcher": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
    "quality_validator": {"is_available": True, "last_run": None, "metrics": {"runs": 0}},
}

@router.get("/agents", response_model=List[AgentStatusResponse], status_code=200)
async def list_agents():
    agents = []
    for name, data in AGENTS_REGISTRY.items():
        agents.append(AgentStatusResponse(
            agent_name=name,
            is_available=data["is_available"],
            last_run=data.get("last_run"),
            metrics=data.get("metrics", {})
        ))
    return agents

@router.get("/agents/{agent_name}", response_model=AgentStatusResponse, status_code=200)
async def get_agent_status(agent_name: str):
    if agent_name not in AGENTS_REGISTRY:
        raise NotFoundError(f"Agent '{agent_name}' not found")
    
    data = AGENTS_REGISTRY[agent_name]
    return AgentStatusResponse(
        agent_name=agent_name,
        is_available=data["is_available"],
        last_run=data.get("last_run"),
        metrics=data.get("metrics", {})
    )

@router.post("/agents/{agent_name}/reset", status_code=200)
async def reset_agent(agent_name: str):
    if agent_name not in AGENTS_REGISTRY:
        raise NotFoundError(f"Agent '{agent_name}' not found")
    
    AGENTS_REGISTRY[agent_name] = {
        "is_available": True,
        "last_run": None,
        "metrics": {"runs": 0}
    }
    
    return {"message": f"Agent '{agent_name}' reset successfully", "agent_name": agent_name}

@router.post("/agents/{agent_name}/disable", status_code=200)
async def disable_agent(agent_name: str):
    if agent_name not in AGENTS_REGISTRY:
        raise NotFoundError(f"Agent '{agent_name}' not found")
    
    AGENTS_REGISTRY[agent_name]["is_available"] = False
    
    return {"message": f"Agent '{agent_name}' disabled", "agent_name": agent_name}

@router.post("/agents/{agent_name}/enable", status_code=200)
async def enable_agent(agent_name: str):
    if agent_name not in AGENTS_REGISTRY:
        raise NotFoundError(f"Agent '{agent_name}' not found")
    
    AGENTS_REGISTRY[agent_name]["is_available"] = True
    
    return {"message": f"Agent '{agent_name}' enabled", "agent_name": agent_name}
