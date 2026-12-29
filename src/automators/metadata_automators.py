from row_payload import RowPayloadTemplate

class MetaDescriptionAutomator:
    def generate(self, payload: RowPayloadTemplate) -> str:
        return f'{payload.focus_keyword}: {payload.bluf_paragraph[:150]}...'
