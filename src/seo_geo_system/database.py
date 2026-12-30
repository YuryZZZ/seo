"""
SEO/GEO Complete System - Database Module

Complete SQLite database for unlimited keywords, topics, services, content.
"""

import json
import sqlite3
import os
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from datetime import datetime, timezone
import uuid


@dataclass
class Keyword:
    """Keyword data model."""
    keyword_id: str
    keyword: str
    search_volume: int = 0
    difficulty: float = 0.0
    cpc: float = 0.0
    intent: str = "informational"
    parent_topic_id: Optional[str] = None
    parent_service_id: Optional[str] = None
    serp_features: List[str] = field(default_factory=list)
    competitors: List[Dict] = field(default_factory=list)
    questions: List[str] = field(default_factory=list)
    related_keywords: List[str] = field(default_factory=list)
    content_status: str = "pending"
    content_id: Optional[str] = None
    priority: int = 0
    created_at: str = ""
    updated_at: str = ""


@dataclass
class Topic:
    """Topic data model."""
    topic_id: str
    topic_name: str
    description: str = ""
    parent_topic_id: Optional[str] = None
    subtopics: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    services: List[str] = field(default_factory=list)
    pillar_content_id: Optional[str] = None
    cluster_links: List[str] = field(default_factory=list)
    coverage_percentage: float = 0.0
    created_at: str = ""


@dataclass
class Service:
    """Service data model."""
    service_id: str
    service_name: str
    description: str = ""
    parent_service_id: Optional[str] = None
    subservices: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    landing_page_id: Optional[str] = None
    conversion_goals: List[str] = field(default_factory=list)
    created_at: str = ""


@dataclass
class ContentPiece:
    """Content piece data model."""
    content_id: str
    title: str
    content_type: str
    keyword_id: str = ""
    topic_id: Optional[str] = None
    service_id: Optional[str] = None
    status: str = "pending"
    word_count: int = 0
    meta_title: str = ""
    meta_description: str = ""
    final_markdown: str = ""
    json_ld_schema: str = ""
    quality_scores: Dict[str, float] = field(default_factory=dict)
    internal_links: List[str] = field(default_factory=list)
    external_links: List[str] = field(default_factory=list)
    published_url: str = ""
    created_at: str = ""
    published_at: str = ""


class SEOGEDatabase:
    """Complete SQLite database for SEO/GEO system."""
    
    def __init__(self, db_path: str = None):
        if db_path is None:
            base = os.path.dirname(__file__)
            db_path = os.path.join(base, "..", "..", "database", "seo_geo_system.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._create_tables()
    
    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c
    
    def _create_tables(self):
        c = self._conn()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS keywords (
                keyword_id TEXT PRIMARY KEY, keyword TEXT UNIQUE NOT NULL,
                search_volume INTEGER DEFAULT 0, difficulty REAL DEFAULT 0, cpc REAL DEFAULT 0,
                intent TEXT DEFAULT 'informational', parent_topic_id TEXT, parent_service_id TEXT,
                serp_features TEXT, competitors TEXT, questions TEXT, related_keywords TEXT,
                content_status TEXT DEFAULT 'pending', content_id TEXT, priority INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS topics (
                topic_id TEXT PRIMARY KEY, topic_name TEXT NOT NULL, description TEXT,
                parent_topic_id TEXT, subtopics TEXT, keywords TEXT, services TEXT,
                pillar_content_id TEXT, cluster_links TEXT, coverage_percentage REAL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS services (
                service_id TEXT PRIMARY KEY, service_name TEXT NOT NULL, description TEXT,
                parent_service_id TEXT, subservices TEXT, keywords TEXT, landing_page_id TEXT,
                conversion_goals TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS content (
                content_id TEXT PRIMARY KEY, title TEXT NOT NULL, content_type TEXT NOT NULL,
                keyword_id TEXT, topic_id TEXT, service_id TEXT, status TEXT DEFAULT 'pending',
                word_count INTEGER DEFAULT 0, meta_title TEXT, meta_description TEXT,
                final_markdown TEXT, json_ld_schema TEXT, quality_scores TEXT,
                internal_links TEXT, external_links TEXT, published_url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, published_at TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_kw_status ON keywords(content_status);
            CREATE INDEX IF NOT EXISTS idx_kw_topic ON keywords(parent_topic_id);
            CREATE INDEX IF NOT EXISTS idx_kw_service ON keywords(parent_service_id);
        """)
        c.commit()
        c.close()
    
    # =========================================================================
    # KEYWORD OPERATIONS
    # =========================================================================
    
    def add_keyword(self, kw: Keyword) -> bool:
        c = self._conn()
        try:
            c.execute("""INSERT OR REPLACE INTO keywords 
                (keyword_id,keyword,search_volume,difficulty,cpc,intent,parent_topic_id,
                 parent_service_id,serp_features,competitors,questions,related_keywords,
                 content_status,content_id,priority,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (kw.keyword_id,kw.keyword,kw.search_volume,kw.difficulty,kw.cpc,kw.intent,
                 kw.parent_topic_id,kw.parent_service_id,json.dumps(kw.serp_features),
                 json.dumps(kw.competitors),json.dumps(kw.questions),json.dumps(kw.related_keywords),
                 kw.content_status,kw.content_id,kw.priority,
                 kw.created_at or datetime.now(timezone.utc).isoformat(),
                 kw.updated_at or datetime.now(timezone.utc).isoformat()))
            c.commit()
            return True
        except Exception as e:
            print(f"Error adding keyword: {e}")
            return False
        finally:
            c.close()
    
    def get_keyword(self, keyword_id: str = None, keyword: str = None) -> Optional[Keyword]:
        c = self._conn()
        try:
            if keyword_id:
                r = c.execute("SELECT * FROM keywords WHERE keyword_id=?", (keyword_id,)).fetchone()
            elif keyword:
                r = c.execute("SELECT * FROM keywords WHERE keyword=?", (keyword,)).fetchone()
            else:
                return None
            if r:
                return Keyword(
                    keyword_id=r['keyword_id'], keyword=r['keyword'],
                    search_volume=r['search_volume'], difficulty=r['difficulty'], cpc=r['cpc'],
                    intent=r['intent'], parent_topic_id=r['parent_topic_id'],
                    parent_service_id=r['parent_service_id'],
                    serp_features=json.loads(r['serp_features'] or '[]'),
                    competitors=json.loads(r['competitors'] or '[]'),
                    questions=json.loads(r['questions'] or '[]'),
                    related_keywords=json.loads(r['related_keywords'] or '[]'),
                    content_status=r['content_status'], content_id=r['content_id'],
                    priority=r['priority'], created_at=r['created_at'], updated_at=r['updated_at'])
            return None
        finally:
            c.close()
    
    def list_keywords(self, status: str = None, topic_id: str = None, 
                      service_id: str = None, limit: int = 1000) -> List[Keyword]:
        c = self._conn()
        try:
            q, p = "SELECT * FROM keywords WHERE 1=1", []
            if status: q += " AND content_status=?"; p.append(status)
            if topic_id: q += " AND parent_topic_id=?"; p.append(topic_id)
            if service_id: q += " AND parent_service_id=?"; p.append(service_id)
            q += f" ORDER BY priority DESC, search_volume DESC LIMIT {limit}"
            rows = c.execute(q, p).fetchall()
            result = []
            for r in rows:
                result.append(Keyword(
                    keyword_id=r['keyword_id'], keyword=r['keyword'],
                    search_volume=r['search_volume'], difficulty=r['difficulty'], cpc=r['cpc'],
                    intent=r['intent'], parent_topic_id=r['parent_topic_id'],
                    parent_service_id=r['parent_service_id'],
                    serp_features=json.loads(r['serp_features'] or '[]'),
                    competitors=json.loads(r['competitors'] or '[]'),
                    questions=json.loads(r['questions'] or '[]'),
                    related_keywords=json.loads(r['related_keywords'] or '[]'),
                    content_status=r['content_status'], content_id=r['content_id'],
                    priority=r['priority'], created_at=r['created_at'], updated_at=r['updated_at']))
            return result
        finally:
            c.close()
    
    # =========================================================================
    # TOPIC OPERATIONS
    # =========================================================================
    
    def add_topic(self, t: Topic) -> bool:
        c = self._conn()
        try:
            c.execute("""INSERT OR REPLACE INTO topics 
                (topic_id,topic_name,description,parent_topic_id,subtopics,keywords,services,
                 pillar_content_id,cluster_links,coverage_percentage,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (t.topic_id,t.topic_name,t.description,t.parent_topic_id,
                 json.dumps(t.subtopics),json.dumps(t.keywords),json.dumps(t.services),
                 t.pillar_content_id,json.dumps(t.cluster_links),t.coverage_percentage,
                 t.created_at or datetime.now(timezone.utc).isoformat()))
            c.commit()
            return True
        finally:
            c.close()
    
    def list_topics(self, parent_id: str = None, limit: int = 1000) -> List[Topic]:
        c = self._conn()
        try:
            if parent_id:
                rows = c.execute("SELECT * FROM topics WHERE parent_topic_id=? ORDER BY topic_name LIMIT ?",
                               (parent_id, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM topics ORDER BY topic_name LIMIT ?", (limit,)).fetchall()
            return [Topic(
                topic_id=r['topic_id'], topic_name=r['topic_name'], description=r['description'],
                parent_topic_id=r['parent_topic_id'], subtopics=json.loads(r['subtopics'] or '[]'),
                keywords=json.loads(r['keywords'] or '[]'), services=json.loads(r['services'] or '[]'),
                pillar_content_id=r['pillar_content_id'], cluster_links=json.loads(r['cluster_links'] or '[]'),
                coverage_percentage=r['coverage_percentage'], created_at=r['created_at']) for r in rows]
        finally:
            c.close()
    
    # =========================================================================
    # SERVICE OPERATIONS
    # =========================================================================
    
    def add_service(self, s: Service) -> bool:
        c = self._conn()
        try:
            c.execute("""INSERT OR REPLACE INTO services 
                (service_id,service_name,description,parent_service_id,subservices,keywords,
                 landing_page_id,conversion_goals,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (s.service_id,s.service_name,s.description,s.parent_service_id,
                 json.dumps(s.subservices),json.dumps(s.keywords),s.landing_page_id,
                 json.dumps(s.conversion_goals),s.created_at or datetime.now(timezone.utc).isoformat()))
            c.commit()
            return True
        finally:
            c.close()
    
    def list_services(self, parent_id: str = None, limit: int = 1000) -> List[Service]:
        c = self._conn()
        try:
            if parent_id:
                rows = c.execute("SELECT * FROM services WHERE parent_service_id=? ORDER BY service_name LIMIT ?",
                               (parent_id, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM services ORDER BY service_name LIMIT ?", (limit,)).fetchall()
            return [Service(
                service_id=r['service_id'], service_name=r['service_name'], description=r['description'],
                parent_service_id=r['parent_service_id'], subservices=json.loads(r['subservices'] or '[]'),
                keywords=json.loads(r['keywords'] or '[]'), landing_page_id=r['landing_page_id'],
                conversion_goals=json.loads(r['conversion_goals'] or '[]'), created_at=r['created_at']) for r in rows]
        finally:
            c.close()
    
    # =========================================================================
    # CONTENT OPERATIONS
    # =========================================================================
    
    def add_content(self, ct: ContentPiece) -> bool:
        c = self._conn()
        try:
            c.execute("""INSERT OR REPLACE INTO content 
                (content_id,title,content_type,keyword_id,topic_id,service_id,status,word_count,
                 meta_title,meta_description,final_markdown,json_ld_schema,quality_scores,
                 internal_links,external_links,published_url,created_at,published_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (ct.content_id,ct.title,ct.content_type,ct.keyword_id,ct.topic_id,ct.service_id,
                 ct.status,ct.word_count,ct.meta_title,ct.meta_description,ct.final_markdown,
                 ct.json_ld_schema,json.dumps(ct.quality_scores),json.dumps(ct.internal_links),
                 json.dumps(ct.external_links),ct.published_url,
                 ct.created_at or datetime.now(timezone.utc).isoformat(),ct.published_at))
            c.commit()
            return True
        finally:
            c.close()
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        c = self._conn()
        try:
            return {
                'total_keywords': c.execute("SELECT COUNT(*) FROM keywords").fetchone()[0],
                'total_topics': c.execute("SELECT COUNT(*) FROM topics").fetchone()[0],
                'total_services': c.execute("SELECT COUNT(*) FROM services").fetchone()[0],
                'total_content': c.execute("SELECT COUNT(*) FROM content").fetchone()[0],
                'content_queue_pending': c.execute(
                    "SELECT COUNT(*) FROM keywords WHERE content_status='pending'").fetchone()[0],
            }
        finally:
            c.close()
    
    # =========================================================================
    # EXPORT/IMPORT
    # =========================================================================
    
    def export_to_json(self, filepath: str) -> bool:
        c = self._conn()
        try:
            data = {
                "export_date": datetime.now(timezone.utc).isoformat(),
                "keywords": [dict(r) for r in c.execute("SELECT * FROM keywords")],
                "topics": [dict(r) for r in c.execute("SELECT * FROM topics")],
                "services": [dict(r) for r in c.execute("SELECT * FROM services")],
                "content": [dict(r) for r in c.execute("SELECT * FROM content")],
            }
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False, default=str)
            return True
        except Exception as e:
            print(f"Export error: {e}")
            return False
        finally:
            c.close()
    
    def import_from_json(self, filepath: str) -> bool:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for kw in data.get('keywords', []):
                self.add_keyword(Keyword(
                    keyword_id=kw['keyword_id'], keyword=kw['keyword'],
                    search_volume=kw.get('search_volume', 0), difficulty=kw.get('difficulty', 0),
                    cpc=kw.get('cpc', 0), intent=kw.get('intent', 'informational'),
                    parent_topic_id=kw.get('parent_topic_id'), parent_service_id=kw.get('parent_service_id'),
                    serp_features=json.loads(kw.get('serp_features', '[]')) if isinstance(kw.get('serp_features'), str) else kw.get('serp_features', []),
                    competitors=json.loads(kw.get('competitors', '[]')) if isinstance(kw.get('competitors'), str) else kw.get('competitors', []),
                    questions=json.loads(kw.get('questions', '[]')) if isinstance(kw.get('questions'), str) else kw.get('questions', []),
                    related_keywords=json.loads(kw.get('related_keywords', '[]')) if isinstance(kw.get('related_keywords'), str) else kw.get('related_keywords', []),
                    content_status=kw.get('content_status', 'pending'), priority=kw.get('priority', 0)))
            return True
        except Exception as e:
            print(f"Import error: {e}")
            return False
