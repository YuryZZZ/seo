"""Unit tests for BaseAPIClient resilience patterns and ConfigValidator."""

import pytest
import time
from unittest.mock import patch, MagicMock

from src.services.base_client import (
    BaseAPIClient,
    APIError,
    CircuitBreaker,
    CircuitState,
    RetryConfig,
)
from src.config_validator import ConfigValidator, ConfigField


class TestCircuitBreaker:
    def test_initial_state_is_closed(self):
        cb = CircuitBreaker()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 0

    def test_opens_after_threshold_failures(self):
        cb = CircuitBreaker(failure_threshold=3)
        for _ in range(3):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_half_open_after_recovery_timeout(self):
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=0.01)
        cb.record_failure()
        assert cb.state == CircuitState.OPEN
        time.sleep(0.02)
        assert cb.allow_request() is True
        assert cb.state == CircuitState.HALF_OPEN

    def test_closes_on_success(self):
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=0.01)
        cb.record_failure()
        time.sleep(0.02)
        cb.allow_request()
        cb.record_success()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 0

    def test_rejects_when_open(self):
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=60)
        cb.record_failure()
        assert cb.allow_request() is False


class TestRetryConfig:
    def test_defaults(self):
        rc = RetryConfig()
        assert rc.max_retries == 3
        assert rc.base_delay == 1.0
        assert rc.max_delay == 30.0


class TestBaseAPIClient:
    def setup_method(self):
        self.client = BaseAPIClient(
            api_key="test-key-1234567890",
            base_url="https://api.example.com",
            timeout=5.0,
            rate_limit_per_minute=1000,
            retry_config=RetryConfig(max_retries=2, base_delay=0.01),
        )

    def test_client_init(self):
        assert self.client.api_key == "test-key-1234567890"
        assert self.client.base_url == "https://api.example.com"
        assert self.client.timeout == 5.0

    def test_rate_limiting(self):
        client = BaseAPIClient("key", "https://api.example.com", rate_limit_per_minute=60000)
        start = time.time()
        client._enforce_rate_limit()
        elapsed = time.time() - start
        assert elapsed < 0.1

    def test_circuit_breaker_blocks_when_open(self):
        self.client.circuit_breaker.failure_threshold = 1
        self.client.circuit_breaker.recovery_timeout = 60
        self.client.circuit_breaker.record_failure()
        with pytest.raises(APIError, match="Circuit breaker"):
            self.client.get("/test")

    def test_api_error_attributes(self):
        err = APIError("test error", status_code=500, response={"detail": "fail"})
        assert err.status_code == 500
        assert err.response == {"detail": "fail"}
        assert str(err) == "test error"


class TestConfigValidator:
    def test_validator_import(self):
        from src.config_validator import ConfigValidator, validate_config

        validator = ConfigValidator()
        assert validator is not None

    def test_missing_required_vars(self):
        fields = [ConfigField("test_var", env_var="NONEXISTENT_VAR_12345", required=True)]
        v = ConfigValidator(fields)
        config = v.validate()
        assert v.errors
        assert "test_var" in v.get_missing()

    def test_optional_var_no_error(self):
        fields = [ConfigField("opt_var", env_var="NONEXISTENT_OPT_12345", required=False)]
        v = ConfigValidator(fields)
        v.validate()
        assert not v.errors

    def test_pattern_validation(self):
        import os

        os.environ["TEST_PATTERN_VAR"] = "invalid-value"
        try:
            fields = [ConfigField("test", env_var="TEST_PATTERN_VAR", pattern=r"^sk-")]
            v = ConfigValidator(fields)
            v.validate()
            assert v.errors
        finally:
            del os.environ["TEST_PATTERN_VAR"]


class TestHealthServer:
    def test_health_server_import(self):
        from src.health_server import start_health_server, HealthCheckHandler

        assert start_health_server is not None

    def test_health_handler_class(self):
        from src.health_server import HealthCheckHandler

        handler = HealthCheckHandler.__new__(HealthCheckHandler)
        assert hasattr(handler, "do_GET")
        assert hasattr(handler, "_respond")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
