#!/usr/bin/env python3
"""Verification suite for the local PC 5-Model Council DAG executor (scripts/run_local_council_graph.py)."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = APP_ROOT / "scripts"
DATA_DIR = APP_ROOT / "data" / "imports" / "enterprise_v2"
COUNCIL_FLOW_PATH = DATA_DIR / "langflow_v2_5model_council_flow.json"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Unable to load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


council_runner = _load_module(
    "run_local_council_graph",
    SCRIPTS_DIR / "run_local_council_graph.py",
)


class TestRunLocalCouncilGraph(unittest.TestCase):
    def test_topological_sort_order_and_cycle_rejection(self) -> None:
        flow = council_runner.load_council_flow_json(COUNCIL_FLOW_PATH)
        order = council_runner.topological_sort_council_flow(flow)
        self.assertEqual(len(order), 10)
        self.assertEqual(order[0], "C0_Field_Spec_Schema_Sampler")
        self.assertEqual(order[-4:], [
            "C6_Consensus_Merge",
            "C7_Schema_Dag_Audit",
            "C8_Self_Healing_Repair",
            "C9_Langfuse_SelfCheck_Promote",
        ])
        slot_nodes = set(order[1:6])
        self.assertEqual(
            slot_nodes,
            {
                "C1_Slot_Claude",
                "C2_Slot_OpenAI",
                "C3_Slot_Vertex_Gemini",
                "C4_Slot_Qwen_Token_Plan",
                "C5_Slot_Chinese_LLM",
            },
        )

        cyclic = copy.deepcopy(flow)
        cyclic["data"]["edges"].append(
            {
                "id": "edge-cycle",
                "source": "C9_Langfuse_SelfCheck_Promote",
                "target": "C0_Field_Spec_Schema_Sampler",
            }
        )
        with self.assertRaisesRegex(ValueError, "Cycle detected"):
            council_runner.topological_sort_council_flow(cyclic)

    def test_execute_council_graph_dry_run_l2_101_and_l1_000_bundle(self) -> None:
        for fid in ("L2-101", "L1-000"):
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / f"council_{fid}"
                report = council_runner.execute_council_graph(
                    flow_path=COUNCIL_FLOW_PATH,
                    field_id=fid,
                    dry_run=True,
                    output_dir=out_dir,
                    verbose=False,
                )
                self.assertEqual(report["status"], "ok")
                self.assertEqual(report["field_id"], fid)
                self.assertEqual(report["node_count"], 10)
                self.assertEqual(len(report["node_timings"]), 10)
                self.assertTrue(all(t["status"] == "OK" and t["elapsed_ms"] >= 0.0 for t in report["node_timings"]))

                verdict = report["promotion_verdict"]
                self.assertEqual(verdict["field_id"], fid)
                self.assertTrue(verdict["promoted"])
                self.assertGreaterEqual(verdict["selfcheck_score"], 0.9)
                self.assertEqual(verdict["promotion_label"], "production_candidate")
                self.assertTrue(verdict["defer_media"])
                self.assertTrue(verdict["text_only"])

                expected_files = [
                    "promotion_verdict.json",
                    "repaired_package.json",
                    "audit_report.json",
                    "merged_proposal.json",
                    "council_execution_report.json",
                ]
                for fname in expected_files:
                    fpath = out_dir / fname
                    self.assertTrue(fpath.exists(), f"Missing council output file: {fname}")
                    self.assertGreater(fpath.stat().st_size, 0, f"Empty council output file: {fname}")

                disk_verdict = json.loads((out_dir / "promotion_verdict.json").read_text(encoding="utf-8"))
                self.assertEqual(disk_verdict["field_id"], fid)
                self.assertTrue(disk_verdict["promoted"])

    def test_execute_12_node_chat_wrapped_council_dag(self) -> None:
        base_flow = council_runner.load_council_flow_json(COUNCIL_FLOW_PATH)
        wrapped = copy.deepcopy(base_flow)
        chat_in = {
            "id": "ChatInput",
            "type": "genericNode",
            "position": {"x": -640, "y": 1360},
            "data": {
                "id": "ChatInput",
                "type": "ChatInput",
                "node": {
                    "display_name": "Chat Input",
                    "outputs": [{"name": "message", "method": "message_response"}],
                    "template": {},
                },
            },
        }
        chat_out = {
            "id": "ChatOutput",
            "type": "genericNode",
            "position": {"x": 3920, "y": 1360},
            "data": {
                "id": "ChatOutput",
                "type": "ChatOutput",
                "node": {
                    "display_name": "Chat Output",
                    "outputs": [{"name": "message", "method": "message_response"}],
                    "template": {},
                },
            },
        }
        wrapped["data"]["nodes"] = [chat_in, *wrapped["data"]["nodes"], chat_out]
        wrapped["data"]["edges"] = [
            {
                "id": "edge-ChatInput-to-C0",
                "source": "ChatInput",
                "target": "C0_Field_Spec_Schema_Sampler",
                "sourceHandle": "{œidœ:œChatInputœ,œnameœ:œmessageœ}",
                "targetHandle": "{œfieldNameœ:œinput_valueœ,œidœ:œC0_Field_Spec_Schema_Samplerœ}",
                "data": {
                    "targetHandle": {"fieldName": "input_value", "id": "C0_Field_Spec_Schema_Sampler"},
                },
            },
            *wrapped["data"]["edges"],
            {
                "id": "edge-C9-to-ChatOutput",
                "source": "C9_Langfuse_SelfCheck_Promote",
                "target": "ChatOutput",
                "sourceHandle": "{œidœ:œC9_Langfuse_SelfCheck_Promoteœ,œnameœ:œselfcheck_and_promotion_recordœ}",
                "targetHandle": "{œfieldNameœ:œinput_valueœ,œidœ:œChatOutputœ}",
                "data": {
                    "targetHandle": {"fieldName": "input_value", "id": "ChatOutput"},
                },
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            wrapped_path = Path(tmp) / "council_12node.json"
            wrapped_path.write_text(json.dumps(wrapped, ensure_ascii=False), encoding="utf-8")
            report = council_runner.execute_council_graph(
                flow_path=wrapped_path,
                field_id="L2-101",
                dry_run=True,
                verbose=False,
            )
            self.assertEqual(report["node_count"], 12)
            self.assertEqual(report["execution_order"][0], "ChatInput")
            self.assertEqual(report["execution_order"][-1], "ChatOutput")
            self.assertTrue(report["promotion_verdict"]["promoted"])
            self.assertEqual(report["promotion_verdict"]["field_id"], "L2-101")

    def test_cli_main_dry_run_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cli_council"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = council_runner.main([
                    "--field-id",
                    "L2-101",
                    "--dry-run",
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["status"], "ok")
            self.assertEqual(parsed["field_id"], "L2-101")
            self.assertEqual(parsed["node_count"], 10)
            self.assertTrue(parsed["promotion_verdict"]["promoted"])
            self.assertEqual(len(parsed["written_files"]), 5)
            self.assertTrue((out_dir / "council_execution_report.json").exists())


if __name__ == "__main__":
    unittest.main()
