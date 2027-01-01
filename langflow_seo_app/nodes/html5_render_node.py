from langflow.custom import Component
from langflow.io import DataInput, Output
from langflow.schema import Data


class HTML5RenderNode(Component):
    display_name = "Clean HTML5 & Markdown Renderer"
    description = (
        "Marks the flow state for deterministic HTML5 SSR + Markdown assembly via shared/html5_renderer.py "
        "(valid ToC nesting, full H2/H3 coverage, clean Offer Stack, #request-review form, clickable FAQ anchors, zero empty aria-hidden divs)."
    )
    icon = "layout-template"
    name = "HTML5RenderNode"

    inputs = [DataInput(name="upstream_data", display_name="Audited State", required=True)]
    outputs = [Output(display_name="Rendered State", name="render_out", method="render_page")]

    def render_page(self) -> Data:
        state = dict(self.upstream_data.data if hasattr(self.upstream_data, "data") else (self.upstream_data or {}))
        state["render_requested"] = True
        return Data(data=state)
