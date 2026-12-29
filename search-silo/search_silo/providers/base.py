from __future__ import annotations

import os

from ..errors import NotConfigured
from ..models import ProviderStatus


class Provider:
    name = "base"
    kind = "serp"            # serp | owned_site_data | page_quality | entity | submission
    required_env: list[str] = []
    capabilities: list[str] = []
    notes = ""

    def env(self, key: str) -> str:
        return (os.getenv(key) or "").strip()

    def missing(self) -> list[str]:
        return [k for k in self.required_env if not self.env(k)]

    def is_configured(self) -> bool:
        return not self.missing()

    def require(self) -> None:
        miss = self.missing()
        if miss:
            raise NotConfigured(self.name, miss)

    def status(self) -> ProviderStatus:
        return ProviderStatus(self.name, self.kind, self.is_configured(), self.missing(),
                              list(self.capabilities), self.notes)
