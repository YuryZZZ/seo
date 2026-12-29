from typing import Dict
from ..base_automator import BaseAutomator
import re


class InternalLinksAutomator(BaseAutomator):
    COLUMN_NAME = "internal_links_count"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        domain = context.get("site_domain", "")
        # Count links to same domain
        count = len(re.findall(rf'href=["'']https?://{domain}', content, re.I))
        word_count = len(content.split())
        recommended = max(3, min(10, word_count // 100))
        return {"success": True, self.COLUMN_NAME: count, "recommended": recommended}


class ExternalLinksAutomator(BaseAutomator):
    COLUMN_NAME = "external_links_count"
    
    def run(self, context: Dict) -> Dict:
        content = context.get("post_content", "")
        domain = context.get("site_domain", "")
        # Count links to external domains
        count = len(re.findall(r'href=["'']https?://', content, re.I)) - \
                len(re.findall(rf'href=["'']https?://{domain}', content, re.I))
        return {"success": True, self.COLUMN_NAME: count}
