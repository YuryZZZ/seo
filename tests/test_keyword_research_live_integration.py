"""Tests for live-provider integration path in KeywordResearch."""

from src.keyword_research import KeywordResearch


class _MockBraveClient:
    def search_web(self, query: str, count: int = 5):
        return {
            "data": {
                "web": {
                    "results": [
                        {"title": f"{query} tools", "description": f"{query} checklist"},
                        {"title": f"{query} implementation guide", "description": f"best {query}"},
                    ]
                }
            }
        }


class _MockGoogleClient:
    def search(self, query: str, num: int = 5):
        return {
            "data": {
                "items": [
                    {"title": f"{query} overview", "snippet": f"How to {query}"},
                ]
            }
        }

    def get_search_metadata(self, keyword: str):
        return {"total_results": "500000"}

def test_live_brave_terms_are_merged():
    kr = KeywordResearch(enable_live=True)
    kr.live_clients = {"brave_search": _MockBraveClient()}
    keywords = kr.get_related_keywords("contract management costs", max_results=20)

    terms = [k.keyword for k in keywords]
    assert any("tools" in t for t in terms)
    assert any("checklist" in t for t in terms)


def test_live_metric_enrichment_updates_keyword_data():
    kr = KeywordResearch(enable_live=True)
    kr.live_clients = {"google_custom_search": _MockGoogleClient()}
    keywords = kr.get_related_keywords("contract management costs", max_results=5)

    first = keywords[0]
    assert first.search_volume > 1000
    assert first.difficulty >= 50
