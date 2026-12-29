"""Tests for NotificationManager in SEO/GEO Framework."""

import os
import sys
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from automation.notification_manager import NotificationManager


class MockAsyncContextManager:
    def __init__(self, response=None, exception=None):
        self.response = response
        self.exception = exception

    async def __aenter__(self):
        if self.exception:
            raise self.exception
        return self.response

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None


def test_send_email_success():
    nm = NotificationManager()
    success = nm.send_email("test@example.com", "Test Subject", "Test Body")
    assert success is True


def test_send_email_failure():
    nm = NotificationManager()
    with patch("automation.notification_manager.logger.info", side_effect=RuntimeError("SMTP down")):
        success = nm.send_email("test@example.com", "Test Subject", "Test Body")
        assert success is False


@pytest.mark.asyncio
async def test_get_session_creates_and_reuses():
    nm = NotificationManager()
    assert nm._session is None
    session1 = await nm._get_session()
    assert session1 is not None
    session2 = await nm._get_session()
    assert session1 is session2
    await nm.close()
    assert session1.closed


@pytest.mark.asyncio
async def test_send_slack_success():
    nm = NotificationManager()
    mock_resp = MagicMock()
    mock_resp.status = 200

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_session.post.return_value = MockAsyncContextManager(response=mock_resp)

    nm._session = mock_session
    res = await nm.send_slack("https://hooks.slack.com/services/test", "Hello Slack")
    assert res is True
    await nm.close()


@pytest.mark.asyncio
async def test_send_slack_http_error():
    nm = NotificationManager()
    mock_resp = MagicMock()
    mock_resp.status = 500

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_session.post.return_value = MockAsyncContextManager(response=mock_resp)

    nm._session = mock_session
    res = await nm.send_slack("https://hooks.slack.com/services/test", "Hello Slack")
    assert res is False
    await nm.close()


@pytest.mark.asyncio
async def test_send_slack_exception():
    nm = NotificationManager()
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_session.post.return_value = MockAsyncContextManager(exception=Exception("Network error"))

    nm._session = mock_session
    res = await nm.send_slack("https://hooks.slack.com/services/test", "Hello Slack")
    assert res is False
    await nm.close()


@pytest.mark.asyncio
async def test_send_webhook_success_status_codes():
    nm = NotificationManager()

    for status_code in (200, 201, 204):
        mock_resp = MagicMock()
        mock_resp.status = status_code

        mock_session = MagicMock()
        mock_session.closed = False
        mock_session.close = AsyncMock()
        mock_session.post.return_value = MockAsyncContextManager(response=mock_resp)

        nm._session = mock_session
        payload = {"event": "completed"}
        res = await nm.send_webhook(f"https://api.example.com/hook/{status_code}", payload)
        assert res is True

    assert len(nm._webhook_history) == 3
    await nm.close()


@pytest.mark.asyncio
async def test_send_webhook_non_200():
    nm = NotificationManager()
    mock_resp = MagicMock()
    mock_resp.status = 404

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_session.post.return_value = MockAsyncContextManager(response=mock_resp)

    nm._session = mock_session
    res = await nm.send_webhook("https://api.example.com/hook", {"k": "v"})
    assert res is False
    await nm.close()


@pytest.mark.asyncio
async def test_send_webhook_exception():
    nm = NotificationManager()
    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.close = AsyncMock()
    mock_session.post.return_value = MockAsyncContextManager(exception=Exception("Connection refused"))

    nm._session = mock_session
    res = await nm.send_webhook("https://api.example.com/hook", {"k": "v"})
    assert res is False
    await nm.close()


def test_notify_on_completion_channels():
    nm = NotificationManager()

    with patch.object(nm, "send_email") as mock_email:
        nm.notify_on_completion("wf-100", "alerts@company.com")
        mock_email.assert_called_once_with("alerts@company.com", "Workflow Completed", "Workflow wf-100 completed successfully")

    with patch.object(nm, "send_slack", return_value=AsyncMock()) as mock_slack:
        with patch("asyncio.create_task") as mock_task:
            nm.notify_on_completion("wf-100", "https://hooks.slack.com/services/T00/B00/X00")
            assert mock_task.called

    with patch.object(nm, "send_webhook", return_value=AsyncMock()) as mock_webhook:
        with patch("asyncio.create_task") as mock_task:
            nm.notify_on_completion("wf-100", "https://api.internal.com/events")
            assert mock_task.called

    with patch("automation.notification_manager.logger.warning") as mock_warn:
        nm.notify_on_completion("wf-100", "invalid-channel-specifier")
        assert mock_warn.called
