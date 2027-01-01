from langflow.custom import Component
from langflow.io import DataInput, Output
from langflow.schema import Data


class HTMLGateNode(Component):
    display_name = "L6-502 — HTML5 Gate & Human Review Manifest"
    description = "Enforces L6-501 audit PASS + deterministic HTML5/schema gate and outputs AWAITING_HUMAN_REVIEW or BLOCKED (never auto-publishes)."
    icon = "check-circle"
    name = "HTMLGateNode"

    inputs = [DataInput(name="upstream_data", display_name="Rendered State", required=True)]
    outputs = [Output(display_name="Gated Publish State", name="gate_out", method="evaluate_gate")]

    def evaluate_gate(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        fields = dict(state.get("fields") or {})
        l6_501 = fields.get("L6-501") if isinstance(fields.get("L6-501"), dict) else {}
        audit_fail = [it for it in (l6_501.get("items") or []) if isinstance(it, dict) and it.get("status") == "FAIL"]
        html_audit = state.get("html_audit") if isinstance(state.get("html_audit"), dict) else {}
        html_issues = list(html_audit.get("issues") or [])
        blockers = [f"L6-501.{it.get('check')}: {it.get('detail')}" for it in audit_fail] + [f"HTML: {x}" for x in html_issues]
        pub_status = "BLOCKED" if blockers else "AWAITING_HUMAN_REVIEW"
        fields["L6-502"] = {
            "status": "OK",
            "publish_status": pub_status,
            "gate_findings": blockers,
            "human_review": {"required": True, "approved_by": "", "approved_at": ""},
        }
        state["fields"] = fields
        return Data(data=state)
