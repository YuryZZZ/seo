"""Tests for GoogleSheetsClient in src/google_integration/sheets_client.py."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.google_integration.sheets_client import GoogleSheetsClient


def test_init_defaults_and_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_SHEETS_API_KEY", "env-sheets-key")
    client = GoogleSheetsClient()
    assert client.api_key == "env-sheets-key"
    assert client.base_url == "https://sheets.googleapis.com/v4/spreadsheets"


def test_auth_headers_bearer_oauth_and_key():
    # Empty key raises ValueError
    empty_client = GoogleSheetsClient(api_key="")
    with pytest.raises(ValueError, match="Google Sheets API key or OAuth token is required"):
        empty_client._auth_headers()

    # Bearer token
    bearer_client = GoogleSheetsClient(api_key="Bearer ya29.sheets_token")
    headers = bearer_client._auth_headers()
    assert headers["Authorization"] == "Bearer ya29.sheets_token"
    assert headers["Accept"] == "application/json"

    # ya29 token directly
    token_client = GoogleSheetsClient(api_key="ya29.custom_oauth")
    headers_token = token_client._auth_headers()
    assert headers_token["Authorization"] == "Bearer ya29.custom_oauth"

    # Standard API Key
    key_client = GoogleSheetsClient(api_key="ai-sheets-key")
    key_headers = key_client._auth_headers()
    assert "Authorization" not in key_headers
    assert key_headers["X-goog-api-key"] == "ai-sheets-key"


@pytest.mark.asyncio
async def test_get_spreadsheet_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.get_spreadsheet(spreadsheet_id="")

    mock_data = {"spreadsheetId": "sheet-123", "sheets": []}
    client._request = AsyncMock(return_value=mock_data)

    res = await client.get_spreadsheet("sheet-123", ranges=["Sheet1!A1:B10"], include_grid_data=True)
    assert res == mock_data
    client._request.assert_called_once_with(
        "GET", "sheet-123", params={"includeGridData": "true", "ranges": ["Sheet1!A1:B10"]}
    )


@pytest.mark.asyncio
async def test_get_values_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.get_values(spreadsheet_id="", range_name="Sheet1!A1:B10")

    with pytest.raises(ValueError, match="Range name cannot be empty."):
        await client.get_values(spreadsheet_id="sheet-123", range_name="   ")

    mock_values = {"range": "Sheet1!A1:B2", "values": [["Keyword", "Volume"], ["seo", "5000"]]}
    client._request = AsyncMock(return_value=mock_values)

    res = await client.get_values("sheet-123", "Sheet1!A1:B2")
    assert res["range"] == "Sheet1!A1:B2"
    assert len(res["values"]) == 2
    client._request.assert_called_once_with(
        "GET", "sheet-123/values/Sheet1!A1:B2", params={"majorDimension": "ROWS"}
    )


@pytest.mark.asyncio
async def test_update_values_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.update_values(spreadsheet_id="", range_name="A1", values=[])

    with pytest.raises(ValueError, match="Range name cannot be empty."):
        await client.update_values(spreadsheet_id="sheet-123", range_name="", values=[])

    mock_result = {"updatedCells": 4}
    client._request = AsyncMock(return_value=mock_result)

    res = await client.update_values("sheet-123", "Sheet1!A1", [["a", "b"], ["c", "d"]])
    assert res["updatedCells"] == 4
    client._request.assert_called_once()


@pytest.mark.asyncio
async def test_append_values_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.append_values(spreadsheet_id="", range_name="A1", values=[])

    with pytest.raises(ValueError, match="Range name cannot be empty."):
        await client.append_values(spreadsheet_id="sheet-123", range_name="", values=[])

    mock_result = {"updates": {"updatedRows": 2}}
    client._request = AsyncMock(return_value=mock_result)

    res = await client.append_values("sheet-123", "Sheet1!A1", [["row1", "100"], ["row2", "200"]])
    assert res["updates"]["updatedRows"] == 2
    client._request.assert_called_once()


@pytest.mark.asyncio
async def test_create_spreadsheet_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet title cannot be empty."):
        await client.create_spreadsheet(title="")

    mock_create = {"spreadsheetId": "new-sheet-999"}
    client._request = AsyncMock(return_value=mock_create)

    res = await client.create_spreadsheet(title="SEO Audit 2026", sheet_titles=["Overview", "Backlinks"])
    assert res["spreadsheetId"] == "new-sheet-999"
    client._request.assert_called_once_with(
        "POST",
        "",
        json={
            "properties": {"title": "SEO Audit 2026"},
            "sheets": [
                {"properties": {"title": "Overview"}},
                {"properties": {"title": "Backlinks"}},
            ],
        },
    )


@pytest.mark.asyncio
async def test_batch_update_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.batch_update(spreadsheet_id="", requests=[{"addSheet": {}}])

    with pytest.raises(ValueError, match="Batch requests list cannot be empty."):
        await client.batch_update(spreadsheet_id="sheet-123", requests=[])

    mock_res = {"replies": [{}]}
    client._request = AsyncMock(return_value=mock_res)

    reqs = [{"addSheet": {"properties": {"title": "SEO"}}}]
    res = await client.batch_update("sheet-123", reqs)
    assert res == mock_res
    client._request.assert_called_once_with(
        "POST",
        "sheet-123:batchUpdate",
        json={"requests": reqs},
    )


@pytest.mark.asyncio
async def test_export_seo_report_validation_and_success():
    client = GoogleSheetsClient(api_key="test-key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty."):
        await client.export_seo_report("", "Technical Audit", ["URL"], [["https://example.com"]])

    with pytest.raises(ValueError, match="Sheet title cannot be empty."):
        await client.export_seo_report("sheet-123", "", ["URL", "Score"], [["https://example.com", 95]])

    client.update_values = AsyncMock(return_value={"updatedCells": 4})
    report = await client.export_seo_report(
        spreadsheet_id="sheet-123",
        sheet_title="Technical Audit",
        headers=["URL", "Score"],
        rows=[["https://example.com", 95]],
    )
    assert report["status"] == "ok"
    assert report["spreadsheet_id"] == "sheet-123"
    assert report["sheet_title"] == "Technical Audit"
    assert report["rows_exported"] == 1
    assert report["updated_cells"] == 4


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = GoogleSheetsClient(api_key="test-key")
    assert client.session is None

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = AsyncMock(return_value={"spreadsheetId": "sheet-xyz"})

    mock_session = MagicMock()
    mock_session.closed = False
    mock_session.request.return_value.__aenter__.return_value = mock_resp
    mock_session.close = AsyncMock()

    with patch("aiohttp.ClientSession", return_value=mock_session):
        res = await client._request("GET", "sheet-xyz")
        assert res == {"spreadsheetId": "sheet-xyz"}
        assert client.session is not None

    await client.close()
    mock_session.close.assert_awaited_once()
    assert client.session is None
