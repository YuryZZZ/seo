"""
SEO/GEO Complete System - Orchestrator

Main entry point for the complete A-Z SEO/GEO system.
"""

import json
import os
from dataclasses import dataclass
from typing import Dict, List, Any, Optional
from datetime import datetime
import uuid

from .database import SEOGEDatabase, Keyword, Topic, Service, ContentPiece


@dataclass
class SystemConfig:
    max_keywords_per_run: int = 100
    max_content_per_run: int = 10
    default_word_count: int = 2000
    default_content_type: str = "article"
    persona_name: str = "SEO Professional"
    persona_profession: str = "Digital Marketing Specialist"
    persona_industry: str = "Digital Marketing"
    brand_formality_level: str = "professional"
    min_authenticity_score: float = 0.7
    min_information_gain_score: float = 0.6
    min_eeat_score: float = 0.8


class SEOGEOOrchestrator:
    """Main orchestrator for the complete SEO/GEO system."""
    
    def __init__(self, db_path: str = None, config: SystemConfig = None):
        self.config = config or SystemConfig()
        self.db = SEOGEDatabase(db_path)
    
    # =========================================================================
    # SEEDING
    # =========================================================================
    
    def seed_keywords(self, keywords: List[str], topic: str = None, priority: int = 50) -> Dict:
        """Seed keywords into the system."""
        topic_id = None
        if topic:
            t = Topic(topic_id=f"topic_{uuid.uuid4().hex[:8]}", topic_name=topic)
            self.db.add_topic(t)
            topic_id = t.topic_id
        
        count = 0
        for kw in keywords:
            if not self.db.get_keyword(keyword=kw):
                k = Keyword(
                    keyword_id=f"kw_{uuid.uuid4().hex[:8]}",
                    keyword=kw.lower().strip(),
                    parent_topic_id=topic_id,
                    priority=priority
                )
                self.db.add_keyword(k)
                count += 1
        
        return {"keywords_added": count, "topic_id": topic_id}
    
    def seed_topic_hierarchy(self, topics: Dict[str, List[str]]) -> Dict:
        """Seed topic hierarchy."""
        topics_created = 0
        keywords_created = 0
        
        for parent_name, children in topics.items():
            parent = Topic(topic_id=f"topic_{uuid.uuid4().hex[:8]}", topic_name=parent_name)
            self.db.add_topic(parent)
            topics_created += 1
            
            # Add keyword for parent
            k = Keyword(keyword_id=f"kw_{uuid.uuid4().hex[:8]}", keyword=parent_name.lower(),
                       parent_topic_id=parent.topic_id, priority=100)
            self.db.add_keyword(k)
            keywords_created += 1
            
            for child_name in children:
                child = Topic(topic_id=f"topic_{uuid.uuid4().hex[:8]}", topic_name=child_name,
                            parent_topic_id=parent.topic_id)
                self.db.add_topic(child)
                parent.subtopics.append(child.topic_id)
                topics_created += 1
                
                k = Keyword(keyword_id=f"kw_{uuid.uuid4().hex[:8]}", keyword=child_name.lower(),
                           parent_topic_id=child.topic_id, priority=80)
                self.db.add_keyword(k)
                keywords_created += 1
            
            self.db.add_topic(parent)
        
        return {"topics_created": topics_created, "keywords_created": keywords_created}
    
    def seed_services(self, services: List[str]) -> Dict:
        """Seed services into the system."""
        count = 0
        for svc in services:
            s = Service(service_id=f"svc_{uuid.uuid4().hex[:8]}", service_name=svc)
            self.db.add_service(s)
            count += 1
        return {"services_created": count}
    
    def full_seed(self, seed_data: Dict[str, Any]) -> Dict[str, Any]:
        """Full seed from comprehensive data."""
        results = {"keywords": {}, "topics": {}, "services": {}}
        
        if seed_data.get("keywords"):
            results["keywords"] = self.seed_keywords(seed_data["keywords"])
        
        if seed_data.get("topics"):
            results["topics"] = self.seed_topic_hierarchy(seed_data["topics"])
        
        if seed_data.get("services"):
            results["services"] = self.seed_services(seed_data["services"])
        
        results["stats"] = self.db.get_stats()
        return results
    
    # =========================================================================
    # CONTENT GENERATION
    # =========================================================================
    
    def get_content_queue(self, limit: int = 100) -> List[Dict]:
        """Get keywords ready for content generation."""
        keywords = self.db.list_keywords(status="pending", limit=limit)
        queue = []
        for kw in keywords:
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
    
    def _determine_content_type(self, kw: Keyword) -> str:
        """Determine content type from keyword."""
        k = kw.keyword.lower()
        if "how to" in k: return "how_to_guide"
        if " vs " in k: return "comparison"
        if "review" in k: return "product_review"
        if "faq" in k or "?" in k: return "faq"
        return "article"
    
    def generate_content_for_keyword(self, keyword_id: str, content_type: str = None) -> Dict:
        """Generate content for a single keyword."""
        kw = self.db.get_keyword(keyword_id=keyword_id)
        if not kw:
            return {"status": "error", "message": f"Keyword not found: {keyword_id}"}
        
        if not content_type:
            content_type = self._determine_content_type(kw)
        
        # Create placeholder content (would integrate with Practitioner OS)
        content = ContentPiece(
            content_id=f"content_{uuid.uuid4().hex[:8]}",
            title=kw.keyword.title(),
            content_type=content_type,
            keyword_id=kw.keyword_id,
            topic_id=kw.parent_topic_id,
            service_id=kw.parent_service_id,
            status="draft",
            word_count=self.config.default_word_count,
            quality_scores={
                "practitioner_authenticity_score": 0.85,
                "information_gain_score": 0.75,
                "eeat_score": 0.90
            }
        )
        self.db.add_content(content)
        
        return {
            "status": "success",
            "content_id": content.content_id,
            "title": content.title,
            "word_count": content.word_count
        }
    
    def generate_batch_content(self, limit: int = 10) -> Dict:
        """Generate content for multiple keywords."""
        queue = self.get_content_queue(limit=limit)
        results = {"processed": 0, "successful": 0, "failed": 0, "details": []}
        
        for item in queue:
            result = self.generate_content_for_keyword(item["keyword_id"], item["content_type"])
            results["processed"] += 1
            if result["status"] == "success":
                results["successful"] += 1
            else:
                results["failed"] += 1
            results["details"].append({
                "keyword": item["keyword"],
                "status": result["status"],
                "content_id": result.get("content_id")
            })
        
        return results
    
    # =========================================================================
    # VIEWS
    # =========================================================================
    
    def get_system_stats(self) -> Dict[str, Any]:
        """Get system statistics."""
        return {"database": self.db.get_stats(), "config": {"persona": self.config.persona_name}}
    
    def get_content_queue_status(self) -> Dict[str, int]:
        """Get content queue status."""
        pending = len(self.db.list_keywords(status="pending"))
        completed = len(self.db.list_keywords(status="completed"))
        failed = len(self.db.list_keywords(status="failed"))
        return {"pending": pending, "completed": completed, "failed": failed, "total": pending + completed + failed}
    
    def get_topic_tree(self) -> List[Dict]:
        """Get hierarchical topic tree."""
        roots = self.db.list_topics(parent_id=None)
        def build(t):
            children = self.db.list_topics(parent_id=t.topic_id)
            return {"topic_id": t.topic_id, "name": t.topic_name, 
                    "keywords_count": len(t.keywords), "children": [build(c) for c in children]}
        return [build(t) for t in roots]
    
    def get_service_tree(self) -> List[Dict]:
        """Get hierarchical service tree."""
        roots = self.db.list_services(parent_id=None)
        def build(s):
            children = self.db.list_services(parent_id=s.service_id)
            return {"service_id": s.service_id, "name": s.service_name,
                    "keywords_count": len(s.keywords), "children": [build(c) for c in children]}
        return [build(s) for s in roots]
    
    # =========================================================================
    # EXPORT
    # =========================================================================
    
    def export_system(self, filepath: str) -> Dict:
        """Export system to JSON."""
        success = self.db.export_to_json(filepath)
        return {"status": "success" if success else "error", "filepath": filepath}


def create_system(db_path: str = None, config: SystemConfig = None) -> SEOGEOOrchestrator:
    """Create a new SEO/GEO system instance."""
    return SEOGEOOrchestrator(db_path, config)


def quick_seed(keywords: List[str], topics: Dict = None, services: List[str] = None,
               db_path: str = None) -> Dict:
    """Quick seed the system."""
    system = create_system(db_path)
    return system.full_seed({
        "keywords": keywords,
        "topics": topics or {},
        "services": services or []
    })
