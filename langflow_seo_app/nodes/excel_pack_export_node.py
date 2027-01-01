from langflow.custom import Component
from langflow.io import DataInput, Output
from langflow.schema import Data


class ExcelPackExportNode(Component):
    display_name = "Export 63-Col Excel, CSV & Deliverable Pack"
    description = "Marks finalized state for 63-column .xlsx/.csv + article.html/article.md/faq_10_deep.json/schema_graph.json export."
    icon = "file-spreadsheet"
    name = "ExcelPackExportNode"

    inputs = [DataInput(name="upstream_data", display_name="Final State", required=True)]
    outputs = [Output(display_name="Export Package", name="export_out", method="export_pack")]

    def export_pack(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        fields = state.get("fields") or {}
        state["export_summary"] = {
            "columns_filled": sum(1 for v in fields.values() if v not in (None, "", [], {})),
            "export_columns_total": 63,
            "publish_status": ((fields.get("L6-502") or {}).get("publish_status") if isinstance(fields.get("L6-502"), dict) else "AWAITING_HUMAN_REVIEW"),
        }
        return Data(data=state)
