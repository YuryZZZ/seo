import pytest
from master_copywriter import MasterCopywriter

class TestMasterCopywriter:
    def test_generate_bluf_paragraph(self):
        copywriter = MasterCopywriter()
        result = copywriter.generate_bluf_paragraph('Main topic', 'Key insight')
        assert len(result) > 50
        assert 'topic' in result.lower() or 'insight' in result.lower()

    def test_detect_ai_tells(self):
        copywriter = MasterCopywriter()
        text_with_tell = 'In conclusion, this is a comprehensive guide.'
        tells = copywriter.detect_ai_tells(text_with_tell)
        assert len(tells) >= 1

    def test_generate_snippet_bait(self):
        copywriter = MasterCopywriter()
        result = copywriter.generate_snippet_bait('How to X', ['step1', 'step2'])
        assert 'snippet' in result.lower() or 'bait' in result.lower()
