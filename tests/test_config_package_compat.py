"""Compatibility tests for the ``src.config`` package entrypoint."""

from src.config import EnvConfig, get_config, get_env_config


def test_src_config_get_config_exposes_rich_and_env_fields():
    config = get_config()

    assert hasattr(config, "industry_leading")
    assert hasattr(config, "content")
    assert hasattr(config, "retry")
    assert hasattr(config, "concurrency")
    assert hasattr(config, "api")

    assert hasattr(config, "debug")
    assert hasattr(config, "log_level")
    assert hasattr(config, "api_timeout")
    assert hasattr(config, "max_retries")

    assert config.industry_leading.min_page_words >= 1
    assert config.api_timeout == config.concurrency.request_timeout
    assert config.max_retries == config.retry.max_retries


def test_src_config_get_env_config_returns_env_shape():
    config = get_env_config()

    assert isinstance(config, EnvConfig)
