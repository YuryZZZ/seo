"""Content pipeline package and legacy content-pipeline compatibility exports."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from .chunk_processor import ChunkProcessor, Chunk
from .streaming_generator import StreamingContentGenerator

_LEGACY_PIPELINE_PATH = Path(__file__).resolve().parents[1] / "pipeline.py"
_legacy_spec = importlib.util.spec_from_file_location("src._legacy_content_pipeline", _LEGACY_PIPELINE_PATH)
if _legacy_spec is None or _legacy_spec.loader is None:  # pragma: no cover
    raise ImportError(f"Unable to load legacy content pipeline from {_LEGACY_PIPELINE_PATH}")

_legacy_module = importlib.util.module_from_spec(_legacy_spec)
_legacy_spec.loader.exec_module(_legacy_module)

ContentPipeline = _legacy_module.ContentPipeline
PipelineConfig = _legacy_module.PipelineConfig
RowPayload = _legacy_module.RowPayload
generate_content = _legacy_module.generate_content

__all__ = [
    "StreamingContentGenerator",
    "ChunkProcessor",
    "Chunk",
    "ContentPipeline",
    "PipelineConfig",
    "RowPayload",
    "generate_content",
]
