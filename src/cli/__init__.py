"""Command-line interface for SEO/GEO Framework."""

import os
import sys
import importlib.util

from .main import CLI

# Re-export Click CLI commands from src/cli.py for unified CLI access
try:
    _cli_py = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cli.py")
    if os.path.exists(_cli_py):
        _spec = importlib.util.spec_from_file_location("src.cli", _cli_py)
        if _spec and _spec.loader:
            _mod = importlib.util.module_from_spec(_spec)
            sys.modules["src.cli"] = _mod
            _spec.loader.exec_module(_mod)
            cli = getattr(_mod, "cli", None)
            process_row = getattr(_mod, "process_row", None)
            batch_process = getattr(_mod, "batch_process", None)
            validate_payload = getattr(_mod, "validate_payload", None)
            automation_stats = getattr(_mod, "automation_stats", None)
            automate_field = getattr(_mod, "automate_field", None)
            automate_phase = getattr(_mod, "automate_phase", None)
            automate_all = getattr(_mod, "automate_all", None)
except Exception:
    pass

__all__ = [
    "CLI",
    "cli",
    "process_row",
    "batch_process",
    "validate_payload",
    "automation_stats",
    "automate_field",
    "automate_phase",
    "automate_all",
]
