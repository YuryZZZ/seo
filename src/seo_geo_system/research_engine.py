"""
SEO/GEO Complete System - Research Engine

Handles unlimited keyword research, topic expansion, service discovery.
Integrates with external APIs for SERP data, search volume, etc.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Set
from datetime import datetime, timezone
import uuid

from .database import (
    SEOGEDatabase, Keyword, Topic, Service, ContentPiece
)


@dataclass
class ResearchConfig:
    """Configuration for research operations."""
    max_keywords_per_topic: int = 100
    max_subtopics_per_topic: int = 20
    max_subservices_per_service: int = 10
    max_related_keywords: int = 50
    max_questions: int = 20
    max_competitors: int = 10
    min_search_volume: int = 10
    max_difficulty: float = 100.0


class KeywordResearcher:
    """Researches keywords with full data expansion."""
    
    def __init__(self, db: SEOGEDatabase, config: ResearchConfig = None):
        self.db = db
        self.config = config or ResearchConfig()
    
    def add_seed_keyword(self, keyword: str, topic_id: str = None, 
                         service_id: str = None, priority: int = 0) -> Keyword:
        """Add a seed keyword to the database."""
        kw = Keyword(
            keyword_id=f"kw_{uuid.uuid4().hex[:8]}",
            keyword=keyword.lower().strip(),
            parent_topic_id=topic_id,
            parent_service_id=service_id,
            priority=priority,
            created_at=datetime.now(timezone.utc).isoformat()
        )
        self.db.add_keyword(kw)
        return kw
    
    def expand_keyword(self, keyword: Keyword) -> List[str]:
        """Expand a keyword into related keywords and questions."""
        expanded = []
        
        # Generate question variations
        question_prefixes = [
            "what is", "how to", "why", "when", "where", "which",
            "can", "does", "should", "best way to", "how do i"
        ]
        
        for prefix in question_prefixes:
            question = f"{prefix} {keyword.keyword}"
            expanded.append(question)
        
        # Generate long-tail variations
        suffixes = [
            "guide", "tips", "strategies", "best practices", "examples",
            "tools", "software", "services", "cost", "pricing",
            "for beginners", "advanced", "2024", "2025", "tutorial"
        ]
        
        for suffix in suffixes:
            longtail = f"{keyword.keyword} {suffix}"
            expanded.append(longtail)
        
        # Generate intent variations
        intent_modifiers = {
            "informational": ["what is", "how does", "guide to"],
            "transactional": ["buy", "hire", "best", "top"],
            "commercial": ["vs", "comparison", "review", "alternative"],
            "navigational": ["login", "download", "sign up"]
        }
        
        for intent, modifiers in intent_modifiers.items():
            for mod in modifiers:
                variation = f"{mod} {keyword.keyword}"
                expanded.append(variation)
        
        return expanded[:self.config.max_related_keywords]
    
    def bulk_add_keywords(self, keywords: List[str], topic_id: str = None,
                          service_id: str = None, priority: int = 0) -> int:
        """Bulk add keywords to database."""
        count = 0
        for kw_text in keywords:
            kw_text = kw_text.lower().strip()
            if not self.db.get_keyword(keyword=kw_text):
                self.add_seed_keyword(kw_text, topic_id, service_id, priority)
                count += 1
        return count
    
    def research_serp(self, keyword: Keyword) -> Dict[str, Any]:
        """Research SERP data for a keyword (placeholder for API integration)."""
        # In production, this would call SERP APIs
        return {
            "keyword_id": keyword.keyword_id,
            "keyword": keyword.keyword,
            "serp_features": ["organic", "featured_snippet", "people_also_ask"],
            "top_results": [],
            "questions": self._generate_questions(keyword.keyword),
            "related_searches": [],
            "researched_at": datetime.now(timezone.utc).isoformat()
        }
    
    def _generate_questions(self, keyword: str) -> List[str]:
        """Generate PAA-style questions for a keyword."""
        templates = [
            f"What is {keyword}?",
            f"How does {keyword} work?",
            f"Why is {keyword} important?",
            f"When should I use {keyword}?",
            f"What are the benefits of {keyword}?",
            f"How much does {keyword} cost?",
            f"Who provides the best {keyword}?",
            f"What are common mistakes with {keyword}?"
        ]
        return templates[:self.config.max_questions]


class TopicResearcher:
    """Researches and expands topics with subtopics."""
    
    def __init__(self, db: SEOGEDatabase, config: ResearchConfig = None):
        self.db = db
        self.config = config or ResearchConfig()
    
    def create_topic(self, name: str, description: str = "",
                     parent_id: str = None) -> Topic:
        """Create a new topic."""
        topic = Topic(
            topic_id=f"topic_{uuid.uuid4().hex[:8]}",
            topic_name=name,
            description=description,
            parent_topic_id=parent_id,
            created_at=datetime.now(timezone.utc).isoformat()
        )
        self.db.add_topic(topic)
        return topic
    
    def expand_topic(self, topic: Topic) -> List[str]:
        """Expand a topic into subtopics."""
        subtopics = []
        
        # Generate subtopic variations
        variations = [
            f"{topic.topic_name} basics",
            f"{topic.topic_name} advanced",
            f"{topic.topic_name} strategies",
            f"{topic.topic_name} tools",
            f"{topic.topic_name} best practices",
            f"{topic.topic_name} mistakes to avoid",
            f"{topic.topic_name} case studies",
            f"{topic.topic_name} for beginners",
            f"{topic.topic_name} trends",
            f"{topic.topic_name} examples"
        ]
        
        # Industry-specific expansions
        industry_suffixes = [
            "in healthcare", "in finance", "in retail", "in technology",
            "for small business", "for enterprise", "for startups"
        ]
        
        for suffix in industry_suffixes:
            subtopics.append(f"{topic.topic_name} {suffix}")
        
        return subtopics[:self.config.max_subtopics_per_topic]
    
    def create_topic_hierarchy(self, root_topic: str, 
                               subtopics: List[str] = None) -> Topic:
        """Create a topic with its hierarchy."""
        parent = self.create_topic(root_topic)
        
        if subtopics:
            for sub_name in subtopics:
                child = self.create_topic(sub_name, parent_id=parent.topic_id)
                parent.subtopics.append(child.topic_id)
        
        # Update parent with subtopic IDs
        self.db.add_topic(parent)
        return parent


class ServiceResearcher:
    """Researches and expands services with subservices."""
    
    def __init__(self, db: SEOGEDatabase, config: ResearchConfig = None):
        self.db = db
        self.config = config or ResearchConfig()
    
    def create_service(self, name: str, description: str = "",
                       parent_id: str = None) -> Service:
        """Create a new service."""
        service = Service(
            service_id=f"svc_{uuid.uuid4().hex[:8]}",
            service_name=name,
            description=description,
            parent_service_id=parent_id,
            created_at=datetime.now(timezone.utc).isoformat()
        )
        self.db.add_service(service)
        return service
    
    def expand_service(self, service: Service) -> List[str]:
        """Expand a service into subservices."""
        subservices = []
        
        # Common service variations
        variations = [
            f"{service.service_name} consultation",
            f"{service.service_name} audit",
            f"{service.service_name} implementation",
            f"{service.service_name} management",
            f"{service.service_name} optimization",
            f"{service.service_name} training",
            f"{service.service_name} support",
            f"{service.service_name} packages"
        ]
        
        # Industry-specific
        industry_prefixes = [
            "enterprise", "small business", "startup", "e-commerce", "B2B", "B2C"
        ]
        
        for prefix in industry_prefixes:
            subservices.append(f"{prefix} {service.service_name}")
        
        return subservices[:self.config.max_subservices_per_service]
    
    def create_service_hierarchy(self, root_service: str,
                                 subservices: List[str] = None) -> Service:
        """Create a service with its hierarchy."""
        parent = self.create_service(root_service)
        
        if subservices:
            for sub_name in subservices:
                child = self.create_service(sub_name, parent_id=parent.service_id)
                parent.subservices.append(child.service_id)
        
        self.db.add_service(parent)
        return parent


class ResearchOrchestrator:
    """Orchestrates all research operations."""
    
    def __init__(self, db_path: str = None):
        self.db = SEOGEDatabase(db_path)
        self.config = ResearchConfig()
        self.keyword_researcher = KeywordResearcher(self.db, self.config)
        self.topic_researcher = TopicResearcher(self.db, self.config)
        self.service_researcher = ServiceResearcher(self.db, self.config)
    
    def seed_from_keywords(self, keywords: List[str], 
                           topic_name: str = None) -> Dict[str, Any]:
        """Seed the system with initial keywords."""
        results = {
            "keywords_added": 0,
            "topic_id": None,
            "expanded_keywords": []
        }
        
        # Create topic if provided
        if topic_name:
            topic = self.topic_researcher.create_topic(topic_name)
            results["topic_id"] = topic.topic_id
            
            # Add keywords to topic
            for kw in keywords:
                self.keyword_researcher.add_seed_keyword(
                    kw, topic_id=topic.topic_id, priority=100
                )
                results["keywords_added"] += 1
                
                # Expand each keyword
                expanded = self.keyword_researcher.expand_keyword(
                    self.db.get_keyword(keyword=kw.lower().strip())
                )
                for exp_kw in expanded:
                    self.keyword_researcher.add_seed_keyword(
                        exp_kw, topic_id=topic.topic_id, priority=50
                    )
                    results["expanded_keywords"].append(exp_kw)
        else:
            # Add keywords without topic
            for kw in keywords:
                self.keyword_researcher.add_seed_keyword(kw, priority=100)
                results["keywords_added"] += 1
        
        return results
    
    def seed_from_services(self, services: List[str]) -> Dict[str, Any]:
        """Seed the system with services hierarchy."""
        results = {
            "services_created": 0,
            "subservices_created": 0,
            "total_keywords": 0
        }
        
        for svc_name in services:
            # Create main service
            service = self.service_researcher.create_service(svc_name)
            results["services_created"] += 1
            
            # Expand into subservices
            subservices = self.service_researcher.expand_service(service)
            for sub_name in subservices:
                sub = self.service_researcher.create_service(
                    sub_name, parent_id=service.service_id
                )
                service.subservices.append(sub.service_id)
                results["subservices_created"] += 1
                
                # Create keywords for subservice
                kw = self.keyword_researcher.add_seed_keyword(
                    sub_name, service_id=sub.service_id, priority=80
                )
                results["total_keywords"] += 1
            
            # Create keywords for main service
            kw = self.keyword_researcher.add_seed_keyword(
                svc_name, service_id=service.service_id, priority=100
            )
            results["total_keywords"] += 1
            
            self.db.add_service(service)
        
        return results
    
    def seed_from_topics(self, topics: Dict[str, List[str]]) -> Dict[str, Any]:
        """Seed from topic hierarchy {parent: [children]}."""
        results = {
            "topics_created": 0,
            "keywords_created": 0
        }
        
        for parent_name, children in topics.items():
            # Create parent topic
            parent = self.topic_researcher.create_topic(parent_name)
            results["topics_created"] += 1
            
            # Create keyword for parent
            self.keyword_researcher.add_seed_keyword(
                parent_name, topic_id=parent.topic_id, priority=100
            )
            results["keywords_created"] += 1
            
            # Create child topics
            for child_name in children:
                child = self.topic_researcher.create_topic(
                    child_name, parent_id=parent.topic_id
                )
                parent.subtopics.append(child.topic_id)
                results["topics_created"] += 1
                
                # Create keyword for child
                self.keyword_researcher.add_seed_keyword(
                    child_name, topic_id=child.topic_id, priority=80
                )
                results["keywords_created"] += 1
            
            self.db.add_topic(parent)
        
        return results
    
    def full_expansion(self, seed_keywords: List[str], 
                       seed_topics: List[str] = None,
                       seed_services: List[str] = None) -> Dict[str, Any]:
        """Perform full system expansion from seeds."""
        results = {
            "keywords": {},
            "topics": {},
            "services": {},
            "stats": {}
        }
        
        # Expand keywords
        if seed_keywords:
            results["keywords"] = self.seed_from_keywords(seed_keywords)
        
        # Expand topics
        if seed_topics:
            topic_dict = {t: [] for t in seed_topics}
            for topic in seed_topics:
                t = self.topic_researcher.create_topic(topic)
                subtopics = self.topic_researcher.expand_topic(t)
                topic_dict[topic] = subtopics
            results["topics"] = self.seed_from_topics(topic_dict)
        
        # Expand services
        if seed_services:
            results["services"] = self.seed_from_services(seed_services)
        
        # Get final stats
        results["stats"] = self.db.get_stats()
        
        return results
    
    def get_content_queue(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get all keywords ready for content generation."""
        keywords = self.db.list_keywords(status="pending", limit=limit)
        queue = []
        
        for kw in keywords:
            # Determine best content type based on intent
            content_type = self._determine_content_type(kw)
            
            queue.append({
                "keyword_id": kw.keyword_id,
                "keyword": kw.keyword,
                "content_type": content_type,
                "priority": kw.priority,
                "topic_id": kw.parent_topic_id,
                "service_id": kw.parent_service_id
            })
        
        return queue
    
    def _determine_content_type(self, keyword: Keyword) -> str:
        """Determine the best content type for a keyword."""
        kw_lower = keyword.keyword.lower()
        intent = keyword.intent
        
        # Check for specific patterns
        if "how to" in kw_lower or "guide" in kw_lower:
            return "how_to_guide"
        if "vs" in kw_lower or "comparison" in kw_lower:
            return "comparison"
        if "review" in kw_lower or "best" in kw_lower:
            return "product_review"
        if "faq" in kw_lower or "what is" in kw_lower:
            return "faq"
        
        # Use intent
        intent_mapping = {
            "transactional": "landing_page",
            "commercial_investigation": "comparison",
            "informational": "article",
            "navigational": "article"
        }
        
        return intent_mapping.get(intent, "article")
    
    def export_system_json(self, filepath: str) -> bool:
        """Export entire system to JSON."""
        return self.db.export_to_json(filepath)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get system statistics."""
        return self.db.get_stats()
