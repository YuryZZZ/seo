"""Unit tests for GoogleSheetsClient."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from src.google_integration.sheets_client import GoogleSheetsClient


@pytest.mark.asyncio
async def test_init_with_key():
    client = GoogleSheetsClient(
        api_key="test-key-123",
        base_url="https://sheets.googleapis.com/v4/spreadsheets/",
        timeout=45,
        requests_per_second=10.0,
    )
    assert client.api_key == "test-key-123"
    assert client.base_url == "https://sheets.googleapis.com/v4/spreadsheets"
    assert client.timeout == 45


@pytest.mark.asyncio
async def test_init_env_fallbacks(monkeypatch):
    monkeypatch.delenv("GOOGLE_SHEETS_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GCP_ACCESS_TOKEN", raising=False)

    # Fallback 1: GOOGLE_SHEETS_API_KEY
    monkeypatch.setenv("GOOGLE_SHEETS_API_KEY", "sheets-key")
    client = GoogleSheetsClient()
    assert client.api_key == "sheets-key"

    # Fallback 2: GOOGLE_API_KEY
    monkeypatch.delenv("GOOGLE_SHEETS_API_KEY")
    monkeypatch.setenv("GOOGLE_API_KEY", "google-api-key")
    client = GoogleSheetsClient()
    assert client.api_key == "google-api-key"

    # Fallback 3: GCP_ACCESS_TOKEN
    monkeypatch.delenv("GOOGLE_API_KEY")
    monkeypatch.setenv("GCP_ACCESS_TOKEN", "ya29.sample-token")
    client = GoogleSheetsClient()
    assert client.api_key == "ya29.sample-token"


@pytest.mark.asyncio
async def test_auth_headers_bearer():
    client = GoogleSheetsClient(api_key="ya29.access-token")
    headers = client._auth_headers()
    assert headers["Authorization"] == "Bearer ya29.access-token"

    client2 = GoogleSheetsClient(api_key="Bearer ya29.access-token-2")
    headers2 = client2._auth_headers()
    assert headers2["Authorization"] == "Bearer ya29.access-token-2"


@pytest.mark.asyncio
async def test_auth_headers_api_key():
    client = GoogleSheetsClient(api_key="AIzaSyDummyKey")
    headers = client._auth_headers()
    assert headers["X-goog-api-key"] == "AIzaSyDummyKey"
    assert "Authorization" not in headers


@pytest.mark.asyncio
async def test_auth_headers_missing_key():
    client = GoogleSheetsClient(api_key="")
    with pytest.raises(ValueError, match="Google Sheets API key or OAuth token is required"):
        client._auth_headers()


@pytest.mark.asyncio
async def test_get_spreadsheet_invalid_id():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.get_spreadsheet(spreadsheet_id="  ")


@pytest.mark.asyncio
async def test_get_values_invalid_inputs():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.get_values(spreadsheet_id="", range_name="Sheet1!A1:B10")

    with pytest.raises(ValueError, match="Range name cannot be empty"):
        await client.get_values(spreadsheet_id="sheet-123", range_name="")


@pytest.mark.asyncio
async def test_update_values_invalid_inputs():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.update_values(spreadsheet_id="", range_name="Sheet1!A1", values=[["val"]])

    with pytest.raises(ValueError, match="Range name cannot be empty"):
        await client.update_values(spreadsheet_id="sheet-123", range_name="", values=[["val"]])


@pytest.mark.asyncio
async def test_append_values_invalid_inputs():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.append_values(spreadsheet_id="", range_name="Sheet1!A1", values=[["val"]])

    with pytest.raises(ValueError, match="Range name cannot be empty"):
        await client.append_values(spreadsheet_id="sheet-123", range_name="", values=[["val"]])


@pytest.mark.asyncio
async def test_create_spreadsheet_invalid_title():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet title cannot be empty"):
        await client.create_spreadsheet(title="")


@pytest.mark.asyncio
async def test_batch_update_invalid_inputs():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.batch_update(spreadsheet_id="", requests=[{"dummy": 1}])

    with pytest.raises(ValueError, match="Batch requests list cannot be empty"):
        await client.batch_update(spreadsheet_id="sheet-123", requests=[])


@pytest.mark.asyncio
async def test_get_spreadsheet_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {
        "spreadsheetId": "sheet-abc",
        "properties": {"title": "SEO Campaign Tracker"},
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_spreadsheet(
            spreadsheet_id="sheet-abc",
            ranges=["Sheet1!A1:B10"],
            include_grid_data=True,
        )

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "sheet-abc")
        assert call_args[1]["params"] == {
            "includeGridData": "true",
            "ranges": ["Sheet1!A1:B10"],
        }


@pytest.mark.asyncio
async def test_get_values_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {
        "range": "Sheet1!A1:B2",
        "majorDimension": "ROWS",
        "values": [["Keyword", "Volume"], ["seo", "1000"]],
    }

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.get_values(spreadsheet_id="sheet-abc", range_name="Sheet1!A1:B2")

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("GET", "sheet-abc/values/Sheet1!A1:B2")
        assert call_args[1]["params"] == {"majorDimension": "ROWS"}


@pytest.mark.asyncio
async def test_update_values_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {"updatedRows": 2}

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.update_values(
            spreadsheet_id="sheet-abc",
            range_name="Sheet1!A1:B2",
            values=[["Col1", "Col2"]],
            value_input_option="USER_ENTERED",
        )

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("PUT", "sheet-abc/values/Sheet1!A1:B2")
        assert call_args[1]["params"] == {"valueInputOption": "USER_ENTERED"}
        assert call_args[1]["json"]["values"] == [["Col1", "Col2"]]


@pytest.mark.asyncio
async def test_append_values_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {"updates": {"updatedRows": 1}}

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.append_values(
            spreadsheet_id="sheet-abc",
            range_name="Sheet1!A1",
            values=[["new_keyword", "500"]],
        )

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("POST", "sheet-abc/values/Sheet1!A1:append")
        assert call_args[1]["params"] == {
            "valueInputOption": "USER_ENTERED",
            "insertDataOption": "INSERT_ROWS",
        }
        assert call_args[1]["json"]["values"] == [["new_keyword", "500"]]


@pytest.mark.asyncio
async def test_create_spreadsheet_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {"spreadsheetId": "new-sheet-id", "properties": {"title": "New Tracker"}}

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        res = await client.create_spreadsheet(
            title="New Tracker",
            sheet_titles=["Overview", "Keywords", ""],
        )

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("POST", "")
        payload = call_args[1]["json"]
        assert payload["properties"]["title"] == "New Tracker"
        assert payload["sheets"] == [
            {"properties": {"title": "Overview"}},
            {"properties": {"title": "Keywords"}},
        ]


@pytest.mark.asyncio
async def test_batch_update_success():
    client = GoogleSheetsClient(api_key="key")
    mock_data = {"replies": [{}]}

    with patch.object(client, "_request", new_callable=AsyncMock) as mock_req:
        mock_req.return_value = mock_data
        requests = [{"addSheet": {"properties": {"title": "Audits"}}}]
        res = await client.batch_update(spreadsheet_id="sheet-abc", requests=requests)

        assert res == mock_data
        mock_req.assert_awaited_once()
        call_args = mock_req.call_args
        assert call_args[0] == ("POST", "sheet-abc:batchUpdate")
        assert call_args[1]["json"] == {"requests": requests}


@pytest.mark.asyncio
async def test_lazy_session_and_close():
    client = GoogleSheetsClient(api_key="key")
    assert client.session is None

    mock_resp = AsyncMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = AsyncMock(return_value={"status": "ok"})

    mock_ctx = AsyncMock()
    mock_ctx.__aenter__.return_value = mock_resp
    mock_ctx.__aexit__.return_value = None

    with patch("aiohttp.ClientSession") as mock_session_cls:
        mock_session_instance = MagicMock()
        mock_session_instance.request.return_value = mock_ctx
        mock_session_instance.close = AsyncMock()
        mock_session_instance.closed = False
        mock_session_cls.return_value = mock_session_instance

        res = await client._request("GET", "test-endpoint")
        assert res == {"status": "ok"}
        assert client._owns_session is True
        assert client.session == mock_session_instance

        await client.close()
        mock_session_instance.close.assert_awaited_once()
        assert client.session is None


@pytest.mark.asyncio
async def test_export_seo_report_invalid_inputs():
    client = GoogleSheetsClient(api_key="key")
    with pytest.raises(ValueError, match="Spreadsheet ID cannot be empty"):
        await client.export_seo_report(
            spreadsheet_id="",
            sheet_title="SEO Report",
            headers=["Keyword", "Position"],
            rows=[["seo", "1"]],
        )

    with pytest.raises(ValueError, match="Sheet title cannot be empty"):
        await client.export_seo_report(
            spreadsheet_id="sheet-123",
            sheet_title="",
            headers=["Keyword", "Position"],
            rows=[["seo", "1"]],
        )


@pytest.mark.asyncio
async def test_export_seo_report_success():
    client = GoogleSheetsClient(api_key="key")
    mock_update_res = {"updatedCells": 4, "updatedRows": 2}

    with patch.object(client, "update_values", new_callable=AsyncMock) as mock_update:
        mock_update.return_value = mock_update_res
        res = await client.export_seo_report(
            spreadsheet_id="sheet-123",
            sheet_title="Audit",
            headers=["URL", "Status"],
            rows=[["https://example.com", "200"]],
        )

        assert res["status"] == "ok"
        assert res["spreadsheet_id"] == "sheet-123"
        assert res["sheet_title"] == "Audit"
        assert res["rows_exported"] == 1
        assert res["updated_cells"] == 4
        mock_update.assert_awaited_once_with(
            spreadsheet_id="sheet-123",
            range_name="Audit!A1",
            values=[["URL", "Status"], ["https://example.com", "200"]],
        )

