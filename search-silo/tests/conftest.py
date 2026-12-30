"""Pytest configuration for search-silo tests.

Ensures the ``search-silo`` package root is on ``sys.path`` so running pytest
from the repository root without ``PYTHONPATH=search-silo`` resolves
``search_silo`` imports cleanly instead of failing or triggering silent skips.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SEARCH_SILO_ROOT = str(Path(__file__).resolve().parents[1])
if _SEARCH_SILO_ROOT not in sys.path:
    sys.path.insert(0, _SEARCH_SILO_ROOT)
