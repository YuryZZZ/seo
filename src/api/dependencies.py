from typing import Generator, Annotated
from fastapi import Depends
import sys
import os

# Ensure src is in path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from src.orchestrator import SEOGEOOrchestrator

def get_orchestrator() -> Generator[SEOGEOOrchestrator, None, None]:
    orchestrator = SEOGEOOrchestrator()
    try:
        yield orchestrator
    finally:
        pass

OrchestratorDep = Annotated[SEOGEOOrchestrator, Depends(get_orchestrator)]
