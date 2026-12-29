"""Mock SERP API responses for testing."""

MOCK_SERP_SUCCESS = {
    "search_metadata": {
        "id": "test_serp_123",
        "status": "Success",
        "created_at": "2024-03-09 22:00:00 UTC",
        "processed_at": "2024-03-09 22:00:05 UTC"
    },
    "search_parameters": {
        "q": "test keyword",
        "location": "New York,New York,United States",
        "hl": "en",
        "gl": "us",
        "google_domain": "google.com",
        "num": 10
    },
    "search_information": {
        "organic_results_state": "Results found",
        "total_results": 1000000,
        "time_taken_displayed": 0.52
    },
    "organic_results": [
        {
            "position": 1,
            "title": "Test Result 1",
            "link": "https://example.com/test1",
            "displayed_link": "https://example.com/test1",
            "snippet": "This is a test snippet for result 1.",
            "snippet_highlighted_words": ["test"],
            "cached_page_link": "https://webcache.googleusercontent.com/...",
            "related_pages_link": "https://www.google.com/search?q=related:..."
        },
        {
            "position": 2,
            "title": "Test Result 2",
            "link": "https://example.com/test2",
            "displayed_link": "https://example.com/test2",
            "snippet": "This is a test snippet for result 2.",
            "snippet_highlighted_words": ["test"],
            "cached_page_link": "https://webcache.googleusercontent.com/...",
            "related_pages_link": "https://www.google.com/search?q=related:..."
        }
    ],
    "related_searches": [
        {"query": "test keyword variations"},
        {"query": "test keyword tutorial"}
    ],
    "people_also_ask": [
        {
            "question": "What is test keyword?",
            "snippet": "Test keyword is a sample keyword for testing.",
            "title": "Test Keyword Definition",
            "link": "https://example.com/definition"
        },
        {
            "question": "How to use test keyword?",
            "snippet": "You can use test keyword by following these steps.",
            "title": "Test Keyword Usage",
            "link": "https://example.com/usage"
        }
    ]
}

MOCK_SERP_EMPTY = {
    "search_metadata": {
        "id": "test_serp_empty",
        "status": "Success",
        "created_at": "2024-03-09 22:01:00 UTC",
        "processed_at": "2024-03-09 22:01:05 UTC"
    },
    "search_parameters": {
        "q": "nonexistentkeywordxyz123",
        "location": "New York,New York,United States",
        "hl": "en",
        "gl": "us",
        "google_domain": "google.com",
        "num": 10
    },
    "search_information": {
        "organic_results_state": "No results",
        "total_results": 0,
        "time_taken_displayed": 0.48
    },
    "organic_results": [],
    "related_searches": [],
    "people_also_ask": []
}

MOCK_SERP_ERROR = {
    "error": "Invalid API key",
    "code": 401,
    "status": "Unauthorized"
}
