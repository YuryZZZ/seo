"""Internal Link Optimizer for SEO/GEO Framework.
Provides link structure analysis and optimization suggestions.
"""
from typing import List, Dict, Optional, Set, Tuple
from dataclasses import dataclass, field
import re
from collections import defaultdict
import logging

logger = logging.getLogger(__name__)

# Optional networkx import
try:
    import networkx as nx
    NETWORKX_AVAILABLE = True
except ImportError:
    NETWORKX_AVAILABLE = False
    logger.debug("networkx not available, using fallback graph implementation")


@dataclass
class LinkSuggestion:
    """Represents a suggested internal link improvement."""
    source_page: str
    target_page: str
    suggested_anchor: str
    relevance_score: float
    reason: str = ""
    
    def __post_init__(self):
        if not 0 <= self.relevance_score <= 1:
            raise ValueError("relevance_score must be between 0 and 1")


@dataclass
class PageNode:
    """Represents a page in the link graph."""
    url: str
    title: str = ""
    content: str = ""
    outbound_links: List[str] = field(default_factory=list)
    inbound_links: List[str] = field(default_factory=list)
    authority_score: float = 0.0


class InternalLinkOptimizer:
    """Optimizes internal link structure for SEO."""
    
    def __init__(self, damping_factor: float = 0.85, max_iterations: int = 100):
        self.damping_factor = damping_factor
        self.max_iterations = max_iterations
        self._graph: Optional[Dict] = None
        self._pages: Dict[str, PageNode] = {}
        
    def analyze_structure(self, pages: List[Dict]) -> Dict:
        """Analyze internal link structure and return link graph.
        
        Args:
            pages: List of page dicts with 'url', 'title', 'content', 'links'
            
        Returns:
            Dictionary containing graph structure and metrics
        """
        if not pages:
            return {"nodes": [], "edges": [], "metrics": {}}
            
        # Build page nodes
        self._pages = {}
        for page in pages:
            node = PageNode(
                url=page.get("url", ""),
                title=page.get("title", ""),
                content=page.get("content", ""),
                outbound_links=page.get("links", [])
            )
            self._pages[node.url] = node
            
        # Build inbound links
        for url, node in self._pages.items():
            for target in node.outbound_links:
                if target in self._pages:
                    self._pages[target].inbound_links.append(url)
                    
        # Calculate metrics
        metrics = self._calculate_graph_metrics()
        
        self._graph = {
            "nodes": list(self._pages.keys()),
            "edges": self._get_all_edges(),
            "metrics": metrics
        }
        
        return self._graph
        
    def _get_all_edges(self) -> List[Tuple[str, str]]:
        """Get all edges in the graph."""
        edges = []
        for url, node in self._pages.items():
            for target in node.outbound_links:
                edges.append((url, target))
        return edges
        
    def _calculate_graph_metrics(self) -> Dict:
        """Calculate graph structure metrics."""
        if not self._pages:
            return {}
            
        total_pages = len(self._pages)
        total_links = sum(len(n.outbound_links) for n in self._pages.values())
        
        # Calculate average links per page
        avg_links = total_links / total_pages if total_pages > 0 else 0
        
        # Find isolated pages (no inbound or outbound)
        isolated = [
            url for url, node in self._pages.items()
            if not node.inbound_links and not node.outbound_links
        ]
        
        # Calculate link distribution
        link_counts = [len(n.outbound_links) for n in self._pages.values()]
        max_links = max(link_counts) if link_counts else 0
        min_links = min(link_counts) if link_counts else 0
        
        return {
            "total_pages": total_pages,
            "total_links": total_links,
            "avg_links_per_page": round(avg_links, 2),
            "isolated_pages": len(isolated),
            "max_outbound_links": max_links,
            "min_outbound_links": min_links
        }
        
    def suggest_improvements(self, pages: List[Dict]) -> List[LinkSuggestion]:
        """Suggest internal link improvements.
        
        Args:
            pages: List of page dicts
            
        Returns:
            List of LinkSuggestion objects
        """
        if not self._graph:
            self.analyze_structure(pages)
            
        suggestions = []
        
        # Find orphan pages and suggest links to them
        orphans = self.find_orphan_pages(pages)
        for orphan in orphans:
            # Find best pages to link from
            sources = self._find_best_link_sources(orphan, pages)
            for source in sources[:3]:  # Top 3 suggestions
                anchor = self._generate_anchor_text(orphan, source)
                suggestion = LinkSuggestion(
                    source_page=source,
                    target_page=orphan,
                    suggested_anchor=anchor,
                    relevance_score=self._calculate_relevance(source, orphan),
                    reason="Orphan page needs inbound links"
                )
                suggestions.append(suggestion)
                
        # Find pages with low authority and suggest more links
        for url, node in self._pages.items():
            if node.authority_score < 0.3 and len(node.inbound_links) < 3:
                sources = self._find_best_link_sources(url, pages, exclude=set(node.inbound_links))
                for source in sources[:2]:
                    anchor = self._generate_anchor_text(url, source)
                    suggestion = LinkSuggestion(
                        source_page=source,
                        target_page=url,
                        suggested_anchor=anchor,
                        relevance_score=self._calculate_relevance(source, url),
                        reason="Low authority page needs more inbound links"
                    )
                    suggestions.append(suggestion)
                    
        # Sort by relevance score
        suggestions.sort(key=lambda x: x.relevance_score, reverse=True)
        return suggestions
        
    def _find_best_link_sources(self, target: str, pages: List[Dict], exclude: Optional[Set] = None) -> List[str]:
        """Find best pages to link from to target."""
        exclude = exclude or set()
        candidates = []
        
        target_content = self._pages.get(target, PageNode(url=target)).content.lower()
        target_keywords = set(re.findall(r'\b\w{4,}\b', target_content))
        
        for url, node in self._pages.items():
            if url == target or url in exclude:
                continue
                
            # Score based on relevance and authority
            content = node.content.lower()
            content_keywords = set(re.findall(r'\b\w{4,}\b', content))
            overlap = len(target_keywords & content_keywords)
            relevance = overlap / max(len(target_keywords), 1)
            
            score = relevance * 0.6 + node.authority_score * 0.4
            candidates.append((url, score))
            
        candidates.sort(key=lambda x: x[1], reverse=True)
        return [url for url, _ in candidates[:5]]
        
    def _generate_anchor_text(self, target: str, source: str) -> str:
        """Generate appropriate anchor text for a link."""
        target_node = self._pages.get(target)
        if target_node and target_node.title:
            # Use title, but keep it concise
            title = target_node.title
            if len(title) > 50:
                title = title[:47] + "..."
            return title
            
        # Fallback to URL path
        match = re.search(r'/([^/]+)/?$', target)
        if match:
            path = match.group(1).replace('-', ' ').replace('_', ' ')
            return path.title()
            
        return "Read more"
        
    def _calculate_relevance(self, source: str, target: str) -> float:
        """Calculate relevance score between two pages."""
        source_node = self._pages.get(source)
        target_node = self._pages.get(target)
        
        if not source_node or not target_node:
            return 0.0
            
        source_keywords = set(re.findall(r'\b\w{4,}\b', source_node.content.lower()))
        target_keywords = set(re.findall(r'\b\w{4,}\b', target_node.content.lower()))
        
        if not source_keywords or not target_keywords:
            return 0.0
            
        overlap = len(source_keywords & target_keywords)
        return overlap / max(len(source_keywords), len(target_keywords), 1)
        
    def calculate_page_authority(self, page: Dict, graph: Optional[Dict] = None) -> float:
        """Calculate page authority using simplified PageRank algorithm.
        
        Args:
            page: Page dict with 'url' key
            graph: Optional pre-computed graph structure
            
        Returns:
            Authority score between 0 and 1
        """
        url = page.get("url", "")
        
        if graph is None:
            graph = self._graph
            
        if graph is None:
            return 0.0
            
        if NETWORKX_AVAILABLE and "edges" in graph:
            # Use networkx for proper PageRank
            G = nx.DiGraph()
            G.add_nodes_from(graph.get("nodes", []))
            G.add_edges_from(graph.get("edges", []))
            
            if url not in G:
                return 0.0
                
            try:
                pr = nx.pagerank(G, alpha=self.damping_factor, max_iter=self.max_iterations)
                return pr.get(url, 0.0)
            except Exception as e:
                logger.warning(f"NetworkX PageRank failed: {e}")
                
        # Fallback: simple authority calculation
        if url in self._pages:
            node = self._pages[url]
            inbound_count = len(node.inbound_links)
            # Simple formula: normalize by expected max
            return min(inbound_count / 10.0, 1.0)
            
        return 0.0
        
    def find_orphan_pages(self, pages: List[Dict]) -> List[str]:
        """Find pages with no inbound internal links.
        
        Args:
            pages: List of page dicts
            
        Returns:
            List of URLs that are orphan pages
        """
        if not self._graph:
            self.analyze_structure(pages)
            
        orphans = []
        for url, node in self._pages.items():
            if not node.inbound_links:
                orphans.append(url)
                
        return orphans
        
    def detect_link_loops(self) -> List[List[str]]:
        """Detect circular link patterns.
        
        Returns:
            List of circular paths found
        """
        if not self._pages:
            return []
            
        loops = []
        visited = set()
        
        def dfs(node: str, path: List[str]):
            if node in path:
                # Found loop
                loop_start = path.index(node)
                loop = path[loop_start:] + [node]
                loops.append(loop)
                return
                
            if node in visited or node not in self._pages:
                return
                
            visited.add(node)
            path = path + [node]
            
            for target in self._pages[node].outbound_links:
                if target in self._pages:
                    dfs(target, path)
                    
        for url in self._pages:
            visited.clear()
            dfs(url, [])
            
        # Remove duplicates
        unique_loops = []
        seen = set()
        for loop in loops:
            loop_key = tuple(sorted(loop))
            if loop_key not in seen:
                seen.add(loop_key)
                unique_loops.append(loop)
                
        return unique_loops
