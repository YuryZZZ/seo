from ia_architect import IAArchitect
from row_payload import RowPayloadTemplate

class H2QuestionsAutomator:
    def __init__(self):
        self.ia = IAArchitect()
    def generate(self, payload: RowPayloadTemplate) -> list:
        return self.ia.generate_h2_questions(payload.post_title)

class ReadingTimeAutomator:
    pass
