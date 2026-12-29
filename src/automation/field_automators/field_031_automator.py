"""
Field 031 Automator: Video Transcripts (video_transcripts)
Determines whether video transcript content is available.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field031Automator(BaseAutomator):
    """Determine video transcript presence."""

    field_id = 31
    name = "Field 031 Automator"

    def __init__(self):
        super().__init__(field_name="field_031", field_config={})

    def automate(self, context: Dict[str, Any]) -> Any:
        if "video_transcripts" in context and context["video_transcripts"] is not None:
            raw = context["video_transcripts"]
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, (int, float)):
                return bool(raw)
            if isinstance(raw, str):
                return raw.strip().lower() in ("true", "1", "yes", "y", "on")
            return bool(raw)

        transcript = context.get("video_transcript", context.get("video_transcripts_text", ""))
        return bool(str(transcript).strip())

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, bool):
            return False, "Expected bool"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, bool):
            return 0.0
        return 1.0 if value is True else 0.4
