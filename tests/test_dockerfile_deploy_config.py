"""Verify root Dockerfile startup and port configuration match Cloud Run / cloudbuild.yaml."""
from __future__ import annotations

from pathlib import Path
import yaml


ROOT = Path(__file__).resolve().parent.parent


def test_dockerfile_exposes_8080_and_runs_uvicorn_with_port_fallback() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    cloudbuild = yaml.safe_load((ROOT / "cloudbuild.yaml").read_text(encoding="utf-8"))

    assert "EXPOSE 8080" in dockerfile
    assert "EXPOSE 8000" not in dockerfile
    assert 'CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]' in dockerfile

    deploy_args = cloudbuild["steps"][3]["args"]
    port_idx = deploy_args.index("--port")
    assert deploy_args[port_idx + 1] == "8080"

    env_idx = deploy_args.index("--set-env-vars")
    env_arg = deploy_args[env_idx + 1]
    assert "SEO_LOG_LEVEL=INFO" in env_arg
    assert "LOG_LEVEL=INFO" in env_arg

    assert cloudbuild["substitutions"]["_TAG"] == "latest"
    assert "$SHORT_SHA" not in (ROOT / "cloudbuild.yaml").read_text(encoding="utf-8")
    assert "$_TAG" in (ROOT / "cloudbuild.yaml").read_text(encoding="utf-8")


def test_src_api_main_exposes_fastapi_app() -> None:
    import src.api.main as api_main

    assert hasattr(api_main, "app")
    assert api_main.app.title
