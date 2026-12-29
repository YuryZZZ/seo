"""
SEO/GEO Framework Constants Module.
Contains widely used constants for SEO optimization, content generation, and web standards.
"""

# Common English Stop Words (used for NLP and slug generation)
STOP_WORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are", "aren't", "as",
    "at", "be", "because", "been", "before", "being", "below", "between", "both", "but", "by", "can't", "cannot",
    "could", "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during", "each",
    "few", "for", "from", "further", "had", "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd",
    "he'll", "he's", "her", "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i",
    "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself", "let's", "me",
    "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or",
    "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shan't", "she", "she'd",
    "she'll", "she's", "should", "shouldn't", "so", "some", "such", "than", "that", "that's", "the", "their",
    "theirs", "them", "themselves", "then", "there", "there's", "these", "they", "they'd", "they'll", "they're",
    "they've", "this", "those", "through", "to", "too", "under", "until", "up", "very", "was", "wasn't", "we",
    "we'd", "we'll", "we're", "we've", "were", "weren't", "what", "what's", "when", "when's", "where", "where's",
    "which", "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would", "wouldn't", "you",
    "you'd", "you'll", "you're", "you've", "your", "yours", "yourself", "yourselves"
}

# AI-Generated "Tells" to avoid in content
AI_TELL_PHRASES = {
    "delve into",
    "in conclusion",
    "it is important to note",
    "a testament to",
    "in the ever-evolving landscape",
    "in today's digital age",
    "unlock the power of",
    "embark on a journey",
    "navigating the complexities",
    "a tapestry of",
    "seamless integration",
    "fostering a culture",
    "revolutionary",
    "transformative",
    "unleash your potential",
    "at the end of the day",
    "when all is said and done",
    "it's crucial to understand",
    "let's dive in",
    "dive deep into",
    "buckle up",
    "picture this",
    "in summary",
    "to summarize",
    "crucial",
    "vital",
    "essential",
    "a myriad of",
    "plethora",
    "moreover",
    "furthermore",
    "additionally",
    "it's worth noting",
    "pivotal"
}

# Valid Schema.org Types commonly used
SCHEMA_TYPES = {
    "Article",
    "BlogPosting",
    "NewsArticle",
    "FAQPage",
    "HowTo",
    "Person",
    "Organization",
    "Product",
    "Review",
    "VideoObject",
    "ImageObject",
    "BreadcrumbList",
    "LocalBusiness",
    "Event",
    "Recipe",
    "SoftwareApplication",
    "Course",
    "Dataset",
    "JobPosting",
    "CollectionPage",
    "ProfilePage"
}

# Search Intent Types
SEARCH_INTENT_TYPES = [
    "Informational",
    "Navigational",
    "Transactional",
    "Commercial Investigation"
]

# Content Types
CONTENT_TYPES = [
    "How-To Guide",
    "Listicle",
    "Review",
    "Comparison",
    "Case Study",
    "Interview",
    "Infographic",
    "Podcast Show Notes",
    "News Article",
    "Opinion Piece",
    "E-book",
    "Whitepaper",
    "Video Script",
    "Pillar Page",
    "Cheatsheet"
]

# Meta Robots Directives
ROBOTS_DIRECTIVES = {
    "index",
    "noindex",
    "follow",
    "nofollow",
    "noarchive",
    "nosnippet",
    "notranslate",
    "noimageindex",
    "max-snippet:-1",
    "max-image-preview:large",
    "max-video-preview:-1"
}

# Social Media Platforms
SOCIAL_PLATFORMS = [
    "Facebook",
    "Twitter",
    "LinkedIn",
    "Instagram",
    "Pinterest",
    "YouTube",
    "TikTok",
    "Reddit",
    "Medium",
    "Quora",
    "Tumblr",
    "Snapchat",
    "Threads"
]

# Common HTTP Status Codes
HTTP_STATUS_CODES = {
    200: "OK",
    201: "Created",
    301: "Moved Permanently",
    302: "Found",
    304: "Not Modified",
    307: "Temporary Redirect",
    308: "Permanent Redirect",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    410: "Gone",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout"
}

# Common MIME Types
MIME_TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "application/javascript",
    ".json": "application/json",
    ".xml": "application/xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".txt": "text/plain",
    ".csv": "text/csv"
}

# Common ISO 3166-1 alpha-2 Country Codes
COUNTRY_CODES = {
    "US": "United States",
    "GB": "United Kingdom",
    "CA": "Canada",
    "AU": "Australia",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "ES": "Spain",
    "IN": "India",
    "JP": "Japan",
    "CN": "China",
    "BR": "Brazil",
    "MX": "Mexico",
    "ZA": "South Africa",
    "NL": "Netherlands",
    "SE": "Sweden",
    "CH": "Switzerland",
    "SG": "Singapore",
    "NZ": "New Zealand",
    "IE": "Ireland"
}

# Common ISO 639-1 Language Codes
LANGUAGE_CODES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "pt": "Portuguese",
    "zh": "Chinese",
    "ja": "Japanese",
    "ru": "Russian",
    "ar": "Arabic",
    "hi": "Hindi",
    "ko": "Korean",
    "nl": "Dutch",
    "tr": "Turkish",
    "pl": "Polish",
    "sv": "Swedish"
}
