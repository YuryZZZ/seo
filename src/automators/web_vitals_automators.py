from row_payload import RowPayloadTemplate

# Mock vitals via PageSpeed; integrate real API
class INPScoreAutomator:
    def generate(self, payload):
        return 'good' if payload.lcp < 200 else 'needs_work'
