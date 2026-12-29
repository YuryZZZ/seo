"""
SEO/GEO Framework: Topic Research Module
Handles all data gathering, competitor analysis, keyword clustering, and content brief generation.
"""

import json
import re
import math
import logging
from typing import List, Dict, Any, Optional
from collections import Counter

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class TopicResearcher:
    """
    Topic Researcher for the SEO/GEO Framework.
    Provides methods to analyze search intent, extract gaps, cluster keywords, and generate content briefs.
    """

    def __init__(self, api_keys: Optional[Dict[str, str]] = None):
        """
        Initialize the TopicResearcher with necessary API keys (e.g., Ahrefs, SEMrush, DataForSEO, OpenAI).
        """
        self.api_keys = api_keys or {}
        logger.info("TopicResearcher initialized.")

    def analyze_topic(self, topic: str, existing_content: str = "", existing_posts: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        """
        Main entry point for comprehensive topic research.
        Orchestrates keyword data fetching, SERP analysis, and content brief generation.
        """
        logger.info(f"Starting topic analysis for: {topic}")
        existing_posts = existing_posts or []
        
        # 1. Fetch Keyword Data
        keyword_data = self.fetch_keyword_data(topic)
        
        # 2. SERP Competitor Analysis
        serp_data = self.analyze_serp_competitors(topic)
        
        # 3. Content Gaps Extraction
        competitor_content = " ".join([res.get("snippet", "") for res in serp_data])
        gaps = self.extract_content_gaps(existing_content, competitor_content)
        
        # 4. Keyword Clustering (mocking a list of related keywords)
        related_keywords = [f"{topic} examples", f"what is {topic}", f"how to use {topic}"]
        clusters = self.cluster_keywords(related_keywords)
        
        # 5. Internal Linking Suggestions
        internal_links = self.suggest_internal_links(topic, existing_posts)
        
        # 6. Generate Content Brief
        brief = self.generate_content_brief(topic, keyword_data, serp_data, gaps, clusters, internal_links)
        
        return {
            "topic": topic,
            "keyword_metrics": keyword_data,
            "serp_analysis": serp_data,
            "content_gaps": gaps,
            "keyword_clusters": clusters,
            "internal_link_suggestions": internal_links,
            "brief": brief
        }

    def fetch_keyword_data(self, keyword: str) -> Dict[str, Any]:
        """
        Fetch search volume, keyword difficulty, CPC, and intent for the given keyword.
        Integrates with third-party SEO APIs.
        """
        logger.info(f"Fetching keyword data for: {keyword}")
        
        # Mocking actual API call implementation
        return {
            "keyword": keyword,
            "search_volume": 14500,
            "keyword_difficulty": 58,
            "cpc": 3.45,
            "search_intent": "Informational/Commercial",
            "trend": [10, 12, 15, 14, 16, 20] # Last 6 months trend
        }

    def cluster_keywords(self, keywords: List[str]) -> Dict[str, List[str]]:
        """
        Cluster keywords using LSI/NLP similarity heuristics to avoid cannibalization
        and group related terms for structured headings.
        """
        logger.info(f"Clustering {len(keywords)} keywords.")
        clusters = {}
        
        for kw in keywords:
            # Simple heuristic: cluster by the first root word. 
            # In production, use SentenceTransformers or SpaCy word vectors.
            words = kw.split()
            root = words[0].lower() if words else "general"
            
            if root not in clusters:
                clusters[root] = []
            clusters[root].append(kw)
            
        return clusters

    def analyze_serp_competitors(self, keyword: str) -> List[Dict[str, Any]]:
        """
        Analyze top 10 search results for the target keyword.
        Extracts Domain Authority, URLs, Titles, and Snippets.
        """
        logger.info(f"Analyzing SERP competitors for: {keyword}")
        
        # Mocking SERP API (e.g., DataForSEO or Serper.dev)
        return [
            {
                "rank": 1, 
                "url": f"https://example.com/guide-to-{keyword.replace(' ', '-')}", 
                "domain_authority": 82, 
                "title": f"The Ultimate Guide to {keyword.title()}",
                "snippet": f"Learn everything you need to know about {keyword} in this comprehensive guide."
            },
            {
                "rank": 2, 
                "url": f"https://competitor.com/what-is-{keyword.replace(' ', '-')}", 
                "domain_authority": 76, 
                "title": f"What is {keyword.title()}? Definition & Examples",
                "snippet": f"Understanding the basics and core concepts of {keyword}."
            }
        ]

    def extract_content_gaps(self, our_content: str, competitor_content: str) -> List[str]:
        """
        Identify missing topics or NLP entities by comparing our current content
        against aggregated competitor content.
        """
        logger.info("Extracting content gaps.")
        
        def tokenize(text: str) -> set:
            # Remove punctuation and lowercase
            clean_text = re.sub(r'[^\w\s]', '', text.lower())
            return set(clean_text.split())
            
        our_words = set(tokenize(our_content)) if our_content else set()
        comp_words = set(tokenize(competitor_content)) if competitor_content else set()
        
        # Stop words to ignore in real implementation
        stop_words = {"the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "is", "are", "with", "this", "that"}
        
        gaps = comp_words - our_words - stop_words
        
        # Return top 10 missing terms (in reality, sort by frequency or TF-IDF)
        return list(gaps)[:10]

    def generate_content_brief(self, topic: str, keyword_data: Dict[str, Any], serp_data: List[Dict], 
                               gaps: List[str], clusters: Dict[str, List[str]], internal_links: List[Dict[str, str]]) -> Dict[str, Any]:
        """
        Generate a full comprehensive content brief for a copywriter based on all gathered intelligence.
        """
        logger.info(f"Generating content brief for: {topic}")
        
        avg_da = sum(res["domain_authority"] for res in serp_data) / len(serp_data) if serp_data else 0
        
        return {
            "title_ideas": [
                f"The Ultimate Guide to {topic.title()} in 2026", 
                f"{topic.title()}: Everything You Need to Know",
                f"Mastering {topic.title()}: A Complete Walkthrough"
            ],
            "primary_keyword": keyword_data.get("keyword", topic),
            "search_volume": keyword_data.get("search_volume", 0),
            "difficulty": keyword_data.get("keyword_difficulty", 0),
            "target_word_count": 2000, # Can be dynamic based on SERP avg length
            "competitor_average_da": round(avg_da, 1),
            "must_include_topics": gaps,
            "lsi_clusters_to_include": clusters,
            "competitor_urls_to_beat": [res["url"] for res in serp_data],
            "recommended_internal_links": internal_links,
            "tone_and_voice": "Informative, authoritative, and actionable"
        }

    def calculate_keyword_density(self, content: str, target_keywords: List[str]) -> Dict[str, float]:
        """
        Calculate TF-IDF or frequency-based keyword density for a piece of content.
        Useful for auditing drafts against the brief.
        """
        logger.info(f"Calculating keyword density for {len(target_keywords)} keywords.")
        
        if not content:
            return {kw: 0.0 for kw in target_keywords}
            
        clean_content = re.sub(r'[^\w\s]', '', content.lower())
        words = clean_content.split()
        total_words = len(words)
        
        if total_words == 0:
            return {kw: 0.0 for kw in target_keywords}
            
        density = {}
        for kw in target_keywords:
            kw_lower = kw.lower()
            # Count exact substring occurrences in the raw text
            occurrences = clean_content.count(kw_lower)
            # Rough estimate: if keyword has N words, multiply by N to get total word share
            kw_word_count = len(kw_lower.split())
            
            percentage = (occurrences * kw_word_count / total_words) * 100
            density[kw] = round(percentage, 2)
            
        return density

    def suggest_internal_links(self, topic: str, existing_posts: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        Suggest related internal content for linking using topic overlap matching.
        Expects existing_posts as a list of dicts with 'url' and 'title'.
        """
        logger.info("Suggesting internal links.")
        suggestions = []
        topic_words = set(re.sub(r'[^\w\s]', '', topic.lower()).split())
        
        for post in existing_posts:
            post_title = post.get("title", "")
            post_title_words = set(re.sub(r'[^\w\s]', '', post_title.lower()).split())
            
            # If there's an overlap in non-stop words, suggest it
            overlap = topic_words.intersection(post_title_words)
            stop_words = {"the", "a", "and", "how", "what", "to", "in", "is", "of", "for"}
            meaningful_overlap = overlap - stop_words
            
            if meaningful_overlap:
                suggestions.append({
                    "title": post_title,
                    "url": post.get("url", ""),
                    "matched_terms": list(meaningful_overlap)
                })
                
        # Return top 5 suggestions
        return suggestions[:5]

if __name__ == "__main__":
    # Example usage
    researcher = TopicResearcher()
    
    mock_existing_posts = [
        {"url": "/blog/seo-basics", "title": "SEO Basics: How to Rank in 2026"},
        {"url": "/blog/content-marketing", "title": "Content Marketing Strategies"},
        {"url": "/blog/advanced-geo", "title": "Advanced GEO (Generative Engine Optimization)"}
    ]
    
    result = researcher.analyze_topic("advanced SEO and GEO strategies", existing_posts=mock_existing_posts)
    print(json.dumps(result, indent=2))
