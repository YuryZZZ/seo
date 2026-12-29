from typing import Dict, List, Optional
import re
from .base_automator import BaseAutomator

class NAPDataAutomator(BaseAutomator):
    def __init__(self, config: dict = None):
        super().__init__()
    def automate(self, data: dict) -> dict:
        content = data.get('post_content', '')
        nap_match = re.search(r"([A-Z][^\n]+)\n([0-9]+[^\n]+)\n([A-Z][a-z]+,? ([A-Z]{2}) ([0-9]{5}))", content)
        return {'nap_found': bool(nap_match), 'consistency_score': 1.0 if nap_match else 0.0}

class LocalBusinessSchemaAutomator(BaseAutomator):
    def __init__(self, config: dict = None):
        super().__init__()
    def automate(self, data: dict) -> dict:
        return {'schema_type': 'LocalBusiness', 'has_schema': True}

class LocalKeywordAutomator(BaseAutomator):
    def __init__(self, config: dict = None):
        super().__init__()
    def automate(self, data: dict) -> dict:
        content = data.get('post_content', '').lower()
        signals = ['near me', 'local', 'nearby']
        found = [s for s in signals if s in content]
        return {'local_keywords': found, 'score': len(found) / len(signals)}

class LocationIntentAutomator(BaseAutomator):
    def __init__(self, config: dict = None):
        super().__init__()
    def automate(self, data: dict) -> dict:
        content = data.get('post_content', '')
        has_intent = any(x in content for x in ['directions', 'hours', 'location'])
        return {'intent_score': 1.0 if has_intent else 0.5}
