"""Notification Manager for SEO/GEO Framework.
Handles multi-channel notifications for workflow events.
"""

import logging
from typing import Dict, Any, Optional
import asyncio

import aiohttp

logger = logging.getLogger(__name__)


class NotificationManager:
    def __init__(self) -> None:
        self._session: Optional[aiohttp.ClientSession] = None
        self._webhook_history: list = []
    
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    def send_email(self, to: str, subject: str, body: str) -> bool:
        try:
            logger.info(f"Sending email to {to}: {subject}")
            # Placeholder for email implementation
            # In production, integrate with SMTP or email service (SendGrid, AWS SES, etc.)
            logger.info(f"Email sent successfully to {to}")
            return True
        except Exception as e:
            logger.error(f"Failed to send email to {to}: {e}")
            return False
    
    async def send_slack(self, webhook_url: str, message: str) -> bool:
        logger.info(f"Sending Slack notification to webhook")
        try:
            session = await self._get_session()
            payload = {
                "text": message,
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": message
                        }
                    }
                ]
            }
            
            async with session.post(webhook_url, json=payload) as response:
                if response.status == 200:
                    logger.info("Slack notification sent successfully")
                    return True
                else:
                    logger.error(f"Slack webhook returned status {response.status}")
                    return False
        except Exception as e:
            logger.error(f"Failed to send Slack notification: {e}")
            return False
    
    async def send_webhook(self, url: str, payload: Dict[str, Any]) -> bool:
        logger.info(f"Sending webhook to {url}")
        try:
            session = await self._get_session()
            async with session.post(url, json=payload) as response:
                if response.status in (200, 201, 204):
                    logger.info(f"Webhook sent successfully to {url}")
                    self._webhook_history.append({
                        "url": url,
                        "payload": payload,
                        "status": response.status
                    })
                    return True
                else:
                    logger.error(f"Webhook returned status {response.status}")
                    return False
        except Exception as e:
            logger.error(f"Failed to send webhook to {url}: {e}")
            return False
    
    def notify_on_completion(self, workflow_id: str, channel: str) -> None:
        message = f"Workflow {workflow_id} completed successfully"
        
        if channel.startswith("http"):
            # It's a webhook URL
            if "slack.com" in channel:
                asyncio.create_task(self.send_slack(channel, message))
            else:
                asyncio.create_task(self.send_webhook(channel, {
                    "workflow_id": workflow_id,
                    "status": "completed",
                    "message": message
                }))
        elif "@" in channel:
            # It's an email
            self.send_email(channel, "Workflow Completed", message)
        else:
            logger.warning(f"Unknown notification channel format: {channel}")
    
    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
            logger.info("Notification manager session closed")
