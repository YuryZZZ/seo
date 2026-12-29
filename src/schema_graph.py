"""Schema Graph Builder for interconnected JSON-LD structures with @graph support."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set
from uuid import uuid4
import json


@dataclass
class SchemaNode:
    """Represents a single node in the schema graph."""
    node_id: str
    schema_type: str
    properties: Dict[str, Any]
    relationships: Dict[str, str] = field(default_factory=dict)
    referenced_by: Set[str] = field(default_factory=set)
    
    def to_dict(self, include_context: bool = False) -> Dict[str, Any]:
        """Convert node to dictionary representation."""
        result = {
            "@type": self.schema_type,
            "@id": self.node_id
        }
        # Add properties (excluding internal fields)
        for key, value in self.properties.items():
            if value is not None:
                result[key] = value
        # Add relationships as @id references
        for prop_name, target_id in self.relationships.items():
            result[prop_name] = {"@id": target_id}
        return result


@dataclass
class SchemaGraph:
    """Container for a graph of interconnected schema nodes."""
    context: str = "https://schema.org"
    nodes: Dict[str, SchemaNode] = field(default_factory=dict)
    root_node_id: Optional[str] = None
    
    def add_node(self, node: SchemaNode) -> str:
        """Add a node to the graph and return its ID."""
        if not node.node_id:
            node.node_id = f"#{node.schema_type.lower()}_{uuid4().hex[:8]}"
        self.nodes[node.node_id] = node
        if self.root_node_id is None:
            self.root_node_id = node.node_id
        return node.node_id
    
    def add_relationship(self, from_id: str, property_name: str, to_id: str) -> None:
        """Create a relationship between two nodes."""
        if from_id not in self.nodes:
            raise ValueError(f"Source node {from_id} not found in graph")
        if to_id not in self.nodes:
            raise ValueError(f"Target node {to_id} not found in graph")
        
        self.nodes[from_id].relationships[property_name] = to_id
        self.nodes[to_id].referenced_by.add(from_id)
    
    def get_node(self, node_id: str) -> Optional[SchemaNode]:
        """Retrieve a node by ID."""
        return self.nodes.get(node_id)
    
    def get_root_node(self) -> Optional[SchemaNode]:
        """Get the root node of the graph."""
        if self.root_node_id:
            return self.nodes.get(self.root_node_id)
        return None
    
    def to_json_ld(self, use_graph: bool = True) -> str:
        """Export the graph as JSON-LD string."""
        if use_graph and len(self.nodes) > 1:
            # Use @graph for multiple entities
            graph_data = {
                "@context": self.context,
                "@graph": [node.to_dict() for node in self.nodes.values()]
            }
        elif len(self.nodes) == 1:
            # Single node - output directly
            node = list(self.nodes.values())[0]
            graph_data = node.to_dict()
            graph_data["@context"] = self.context
        else:
            # Empty graph
            graph_data = {"@context": self.context, "@graph": []}
        
        return json.dumps(graph_data, indent=2, ensure_ascii=False)
    
    def to_dict(self) -> Dict[str, Any]:
        """Export the graph as dictionary."""
        if len(self.nodes) > 1:
            return {
                "@context": self.context,
                "@graph": [node.to_dict() for node in self.nodes.values()]
            }
        elif len(self.nodes) == 1:
            node = list(self.nodes.values())[0]
            result = node.to_dict()
            result["@context"] = self.context
            return result
        return {"@context": self.context, "@graph": []}


class SchemaGraphBuilder:
    """Builder for creating interconnected schema graphs."""
    
    def __init__(self, registry: Optional[Any] = None):
        self.registry = registry
        self.graph = SchemaGraph()
    
    def _create_node(self, schema_type: str, properties: Dict[str, Any], 
                     node_id: Optional[str] = None) -> SchemaNode:
        """Helper to create a schema node."""
        if not node_id:
            node_id = f"#{schema_type.lower()}_{uuid4().hex[:8]}"
        return SchemaNode(
            node_id=node_id,
            schema_type=schema_type,
            properties=properties
        )
    
    def add_article_with_author_publisher(self, article_data: dict, 
                                          author_data: dict, 
                                          publisher_data: dict) -> SchemaGraph:
        """Build an Article schema with Author and Publisher relationships."""
        # Create publisher node
        publisher_node = self._create_node(
            "Organization", 
            {
                "name": publisher_data.get("name"),
                "url": publisher_data.get("url"),
                "logo": publisher_data.get("logo")
            },
            publisher_data.get("@id", "#publisher")
        )
        self.graph.add_node(publisher_node)
        
        # Create author node
        author_node = self._create_node(
            author_data.get("@type", "Person"),
            {
                "name": author_data.get("name"),
                "url": author_data.get("url"),
                "image": author_data.get("image"),
                "sameAs": author_data.get("sameAs")
            },
            author_data.get("@id", "#author")
        )
        self.graph.add_node(author_node)
        
        # Create article node
        article_node = self._create_node(
            article_data.get("@type", "Article"),
            {
                "headline": article_data.get("headline"),
                "description": article_data.get("description"),
                "image": article_data.get("image"),
                "datePublished": article_data.get("datePublished"),
                "dateModified": article_data.get("dateModified"),
                "mainEntityOfPage": article_data.get("mainEntityOfPage"),
                "wordCount": article_data.get("wordCount"),
                "articleBody": article_data.get("articleBody")
            },
            article_data.get("@id", "#article")
        )
        self.graph.add_node(article_node)
        
        # Set as root
        self.graph.root_node_id = article_node.node_id
        
        # Add relationships
        self.graph.add_relationship(article_node.node_id, "author", author_node.node_id)
        self.graph.add_relationship(article_node.node_id, "publisher", publisher_node.node_id)
        
        return self.graph
    
    def add_product_with_offers_reviews(self, product_data: dict, 
                                        offers_data: dict, 
                                        reviews: List[dict]) -> SchemaGraph:
        """Build a Product schema with Offers and Reviews."""
        # Create product node
        product_node = self._create_node(
            "Product",
            {
                "name": product_data.get("name"),
                "description": product_data.get("description"),
                "image": product_data.get("image"),
                "brand": product_data.get("brand"),
                "sku": product_data.get("sku"),
                "gtin": product_data.get("gtin"),
                "mpn": product_data.get("mpn")
            },
            product_data.get("@id", "#product")
        )
        self.graph.add_node(product_node)
        self.graph.root_node_id = product_node.node_id
        
        # Create offers node
        offers_node = self._create_node(
            "Offer",
            {
                "price": offers_data.get("price"),
                "priceCurrency": offers_data.get("priceCurrency", "USD"),
                "availability": offers_data.get("availability"),
                "url": offers_data.get("url"),
                "priceValidUntil": offers_data.get("priceValidUntil"),
                "seller": offers_data.get("seller")
            },
            offers_data.get("@id", "#offers")
        )
        self.graph.add_node(offers_node)
        self.graph.add_relationship(product_node.node_id, "offers", offers_node.node_id)
        
        # Create review nodes
        review_ids = []
        for i, review_data in enumerate(reviews):
            review_node = self._create_node(
                "Review",
                {
                    "reviewBody": review_data.get("reviewBody"),
                    "datePublished": review_data.get("datePublished"),
                    "name": review_data.get("name", f"Review {i+1}")
                },
                review_data.get("@id", f"#review_{i+1}")
            )
            
            # Add author if provided
            if review_data.get("author"):
                author_node = self._create_node(
                    "Person",
                    {"name": review_data.get("author")},
                    f"#review_author_{i+1}"
                )
                self.graph.add_node(author_node)
                review_node.properties["author"] = {"@id": author_node.node_id}
            
            # Add rating if provided
            if review_data.get("ratingValue"):
                rating_node = self._create_node(
                    "Rating",
                    {
                        "ratingValue": review_data.get("ratingValue"),
                        "bestRating": review_data.get("bestRating", 5),
                        "worstRating": review_data.get("worstRating", 1)
                    },
                    f"#rating_{i+1}"
                )
                self.graph.add_node(rating_node)
                review_node.properties["reviewRating"] = {"@id": rating_node.node_id}
            
            self.graph.add_node(review_node)
            review_ids.append(review_node.node_id)
        
        # Aggregate rating if multiple reviews
        if reviews and any(r.get("ratingValue") for r in reviews):
            ratings = [r.get("ratingValue") for r in reviews if r.get("ratingValue")]
            if ratings:
                avg_rating = sum(ratings) / len(ratings)
                agg_rating_node = self._create_node(
                    "AggregateRating",
                    {
                        "ratingValue": round(avg_rating, 1),
                        "reviewCount": len(ratings),
                        "bestRating": 5,
                        "worstRating": 1
                    },
                    "#aggregateRating"
                )
                self.graph.add_node(agg_rating_node)
                self.graph.add_relationship(
                    product_node.node_id, 
                    "aggregateRating", 
                    agg_rating_node.node_id
                )
        
        return self.graph
    
    def add_faq_with_questions(self, questions: List[dict]) -> SchemaGraph:
        """Build an FAQPage schema with Question/Answer pairs."""
        faq_node = self._create_node(
            "FAQPage",
            {},
            "#faqpage"
        )
        self.graph.add_node(faq_node)
        self.graph.root_node_id = faq_node.node_id
        
        item_list = []
        
        for i, qa in enumerate(questions):
            # Create Question node
            question_node = self._create_node(
                "Question",
                {"name": qa.get("question")},
                f"#question_{i+1}"
            )
            self.graph.add_node(question_node)
            
            # Create Answer node
            answer_node = self._create_node(
                "Answer",
                {"text": qa.get("answer")},
                f"#answer_{i+1}"
            )
            self.graph.add_node(answer_node)
            
            # Link answer to question
            self.graph.add_relationship(question_node.node_id, "acceptedAnswer", answer_node.node_id)
            
            # Add to main entity list
            item_list.append({"@id": question_node.node_id})
        
        # Set mainEntity as list of question references
        faq_node.properties["mainEntity"] = item_list
        
        return self.graph
    
    def auto_detect_and_build(self, content: dict, hints: List[str] = None) -> SchemaGraph:
        """Auto-detect content type and build appropriate schema graph."""
        hints = hints or []
        detected_types = []
        
        # Detection heuristics
        if "headline" in content or "articleBody" in content:
            detected_types.append("Article")
        if "questions" in content or "faq" in str(hints).lower():
            detected_types.append("FAQPage")
        if "price" in content or "product" in str(hints).lower():
            detected_types.append("Product")
        if "recipe" in str(hints).lower() or "ingredients" in content:
            detected_types.append("Recipe")
        if "ratingValue" in content or "review" in str(hints).lower():
            detected_types.append("Review")
        
        # Default to WebPage if nothing detected
        if not detected_types:
            detected_types.append("WebPage")
        
        # Build based on detected type
        primary_type = detected_types[0]
        
        if primary_type == "Article" and "author" in content:
            author_data = content.get("author", {})
            if isinstance(author_data, str):
                author_data = {"name": author_data}
            
            publisher_data = content.get("publisher", {})
            if isinstance(publisher_data, str):
                publisher_data = {"name": publisher_data}
            
            return self.add_article_with_author_publisher(
                content, author_data, publisher_data
            )
        
        elif primary_type == "FAQPage" and "questions" in content:
            return self.add_faq_with_questions(content["questions"])
        
        elif primary_type == "Product":
            product_data = content.get("product", content)
            offers_data = content.get("offers", {})
            reviews = content.get("reviews", [])
            
            return self.add_product_with_offers_reviews(
                product_data, offers_data, reviews
            )
        
        else:
            # Generic WebPage
            page_node = self._create_node(
                primary_type,
                {
                    "name": content.get("name", content.get("headline")),
                    "description": content.get("description"),
                    "url": content.get("url")
                },
                "#webpage"
            )
            self.graph.add_node(page_node)
            return self.graph
    
    def reset(self) -> None:
        """Reset the builder with a fresh graph."""
        self.graph = SchemaGraph()
