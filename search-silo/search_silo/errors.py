class SiloError(Exception):
    """Base error."""


class NotConfigured(SiloError):
    """Provider has no credentials. Never fall back to synthetic data."""

    def __init__(self, provider: str, missing: list[str]):
        self.provider, self.missing = provider, missing
        super().__init__(f"{provider} not configured; missing: {', '.join(missing)}")


class NotSupported(SiloError):
    """The provider's official API does not offer this capability."""


class ProviderError(SiloError):
    def __init__(self, provider: str, status: int | None, message: str):
        self.provider, self.status = provider, status
        super().__init__(f"{provider} HTTP {status}: {message}")
