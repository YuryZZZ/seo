"""
Field 014 Automator: SSL Status
Evaluates HTTPS and certificate hygiene signals.
"""

from typing import Any, Dict, Tuple

from .base_automator import BaseAutomator


class Field014Automator(BaseAutomator):
    """Generate SSL status payload."""

    def automate(self, context: Dict[str, Any]) -> Any:
        url = str(context.get("canonical_url", context.get("page_url", context.get("target_url", ""))))
        cert_valid = bool(context.get("ssl_cert_valid", True))
        tls_version = str(context.get("tls_version", "TLS 1.3"))

        https = url.startswith("https://") if url else cert_valid
        return {
            "ssl_enabled": https,
            "certificate_valid": cert_valid,
            "tls_version": tls_version,
        }

    def validate(self, value: Any) -> Tuple[bool, str]:
        if not isinstance(value, dict):
            return False, "SSL status must be a dictionary"
        for key in ("ssl_enabled", "certificate_valid", "tls_version"):
            if key not in value:
                return False, f"SSL status missing key: {key}"
        if not isinstance(value["ssl_enabled"], bool) or not isinstance(value["certificate_valid"], bool):
            return False, "ssl_enabled and certificate_valid must be boolean"
        return True, ""

    def score(self, value: Any) -> float:
        if not isinstance(value, dict):
            return 0.0
        score = 0.2
        if value.get("ssl_enabled"):
            score += 0.4
        if value.get("certificate_valid"):
            score += 0.3
        if "1.3" in str(value.get("tls_version", "")):
            score += 0.1
        return min(score, 1.0)
