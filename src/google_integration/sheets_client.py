"""Google Sheets API v4 Client for SEO/GEO Framework.

Supports reading/writing keyword clusters, SEO rankings, schema audits,
and campaign data to Google Sheets workbooks.
"""

import logging
import os
from typing import Any, Dict, List, Optional
import aiohttp

from src.api.base_client import BaseAPIClient
from src.api.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

DEFAULT_SHEETS_BASE_URL = "https://sheets.googleapis.com/v4/spreadsheets"


class GoogleSheetsClient(BaseAPIClient):
    """Client for Google Sheets API v4."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_SHEETS_BASE_URL,
        timeout: int = 30,
        requests_per_second: float = 5.0,
    ):
        token = (
            api_key
            if api_key is not None
            else os.getenv("GOOGLE_SHEETS_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or os.getenv("GCP_ACCESS_TOKEN", "")
        )
        super().__init__(api_key=token, base_url=base_url.rstrip("/"), timeout=timeout)
        self.rate_limiter = RateLimiter(int(requests_per_second), 1)
        self._owns_session = False

    def _auth_headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise ValueError(
                "Google Sheets API key or OAuth token is required. "
                "Pass api_key or set GOOGLE_SHEETS_API_KEY / GOOGLE_API_KEY / GCP_ACCESS_TOKEN."
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.api_key.startswith("Bearer ") or self.api_key.startswith("ya29."):
            bearer = self.api_key.replace("Bearer ", "")
            headers["Authorization"] = f"Bearer {bearer}"
        else:
            headers["X-goog-api-key"] = self.api_key
        return headers

    async def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        await self.rate_limiter.acquire()
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
            self._owns_session = True

        url = f"{self.base_url}/{endpoint.lstrip('/')}" if endpoint else self.base_url
        headers = {**self._auth_headers(), **kwargs.pop("headers", {})}

        async with self.session.request(method, url, headers=headers, **kwargs) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def close(self):
        """Close the underlying HTTP session if owned by this client."""
        if self.session and self._owns_session and not self.session.closed:
            await self.session.close()
            self.session = None

    async def get_spreadsheet(
        self,
        spreadsheet_id: str,
        ranges: Optional[List[str]] = None,
        include_grid_data: bool = False,
    ) -> Dict[str, Any]:
        """Fetch spreadsheet metadata and optionally sheet grid data."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")

        params: Dict[str, Any] = {"includeGridData": str(include_grid_data).lower()}
        if ranges:
            params["ranges"] = ranges

        return await self._request(
            "GET",
            f"{spreadsheet_id.strip()}",
            params=params,
        )

    async def get_values(
        self,
        spreadsheet_id: str,
        range_name: str,
        major_dimension: str = "ROWS",
    ) -> Dict[str, Any]:
        """Read values from a specific cell range."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")
        if not range_name or not range_name.strip():
            raise ValueError("Range name cannot be empty.")

        params = {"majorDimension": major_dimension}
        return await self._request(
            "GET",
            f"{spreadsheet_id.strip()}/values/{range_name.strip()}",
            params=params,
        )

    async def update_values(
        self,
        spreadsheet_id: str,
        range_name: str,
        values: List[List[Any]],
        value_input_option: str = "USER_ENTERED",
    ) -> Dict[str, Any]:
        """Write values to a cell range."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")
        if not range_name or not range_name.strip():
            raise ValueError("Range name cannot be empty.")

        body = {
            "range": range_name.strip(),
            "majorDimension": "ROWS",
            "values": values,
        }
        params = {"valueInputOption": value_input_option}
        return await self._request(
            "PUT",
            f"{spreadsheet_id.strip()}/values/{range_name.strip()}",
            params=params,
            json=body,
        )

    async def append_values(
        self,
        spreadsheet_id: str,
        range_name: str,
        values: List[List[Any]],
        value_input_option: str = "USER_ENTERED",
        insert_data_option: str = "INSERT_ROWS",
    ) -> Dict[str, Any]:
        """Append rows to a sheet range."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")
        if not range_name or not range_name.strip():
            raise ValueError("Range name cannot be empty.")

        body = {
            "range": range_name.strip(),
            "majorDimension": "ROWS",
            "values": values,
        }
        params = {
            "valueInputOption": value_input_option,
            "insertDataOption": insert_data_option,
        }
        return await self._request(
            "POST",
            f"{spreadsheet_id.strip()}/values/{range_name.strip()}:append",
            params=params,
            json=body,
        )

    async def create_spreadsheet(
        self,
        title: str,
        sheet_titles: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Create a new Google Spreadsheet with optional sheet tabs."""
        if not title or not title.strip():
            raise ValueError("Spreadsheet title cannot be empty.")

        body: Dict[str, Any] = {
            "properties": {"title": title.strip()}
        }
        if sheet_titles:
            body["sheets"] = [
                {"properties": {"title": st.strip()}}
                for st in sheet_titles
                if st and st.strip()
            ]

        return await self._request("POST", "", json=body)

    async def batch_update(
        self,
        spreadsheet_id: str,
        requests: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Execute a batch of update requests against a spreadsheet."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")
        if not requests:
            raise ValueError("Batch requests list cannot be empty.")

        body = {"requests": requests}
        return await self._request(
            "POST",
            f"{spreadsheet_id.strip()}:batchUpdate",
            json=body,
        )

    async def export_seo_report(
        self,
        spreadsheet_id: str,
        sheet_title: str,
        headers: List[str],
        rows: List[List[Any]],
    ) -> Dict[str, Any]:
        """Export formatted SEO report (audit, rankings, etc.) into a spreadsheet sheet."""
        if not spreadsheet_id or not spreadsheet_id.strip():
            raise ValueError("Spreadsheet ID cannot be empty.")
        if not sheet_title or not sheet_title.strip():
            raise ValueError("Sheet title cannot be empty.")

        range_name = f"{sheet_title.strip()}!A1"
        all_data = [headers] + rows
        result = await self.update_values(
            spreadsheet_id=spreadsheet_id,
            range_name=range_name,
            values=all_data,
        )
        return {
            "status": "ok",
            "spreadsheet_id": spreadsheet_id,
            "sheet_title": sheet_title,
            "rows_exported": len(rows),
            "updated_cells": result.get("updatedCells", 0),
        }
