import logging
import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import json

logger = logging.getLogger(__name__)

@dataclass
class LocalEntity:
    name: str
    entity_type: str  # service, category, location
    source: str  # directory, website, gap
    priority: int  # 1-5, 1=highest
    has_page: bool = False

@dataclass
class LocationPage:
    slug: str
    title: str
    meta_description: str
    h1: str
    content_sections: List[Dict[str, str]]
    schema_markup: Dict[str, Any]
    faqs: List[Dict[str, str]]
    internal_links: List[str]

class LocalSEOGenerator:
    def __init__(self, business_data: Dict[str, Any], target_locations: List[str]):
        self.business_name = business_data.get('name', 'Business')
        self.business_type = business_data.get('type', 'service')
        self.services = business_data.get('services', [])
        self.target_locations = target_locations
        self.directory_entities: List[LocalEntity] = []
        self.website_entities: List[LocalEntity] = []
        self.gap_entities: List[LocalEntity] = []
        self.generated_pages: List[LocationPage] = []
    
    def audit_local_entities(self, directory_data: Dict = None) -> Dict[str, Any]:
        """Extract entities from directory listings."""
        # If directory_data provided, use it; otherwise return mock structure
        if directory_data:
            categories = directory_data.get('categories', [])
            services = directory_data.get('services', [])
        else:
            # Default entity extraction based on business type
            categories = [f"{self.business_type} company", f"{self.business_type} service"]
            services = self.services if self.services else [f"{self.business_type} service {i}" for i in range(1, 11)]
        
        self.directory_entities = [
            LocalEntity(name=cat, entity_type='category', source='directory', priority=1)
            for cat in categories
        ] + [
            LocalEntity(name=svc, entity_type='service', source='directory', priority=2)
            for svc in services
        ]
        
        return {
            "total_entities": len(self.directory_entities),
            "categories": len([e for e in self.directory_entities if e.entity_type == 'category']),
            "services": len([e for e in self.directory_entities if e.entity_type == 'service'])
        }
    
    def analyze_entity_gaps(self, website_pages: List[str] = None) -> List[LocalEntity]:
        """Compare directory entities with website to find gaps."""
        website_set = set(website_pages or [])
        self.gap_entities = []
        
        for entity in self.directory_entities:
            # Check if entity has corresponding page
            entity_slug = entity.name.lower().replace(' ', '-')
            has_page = any(entity_slug in page.lower() for page in website_set)
            entity.has_page = has_page
            
            if not has_page:
                self.gap_entities.append(entity)
        
        return self.gap_entities
    
    def generate_hyper_local_prompt(self, location: str, business_type: str) -> str:
        """Generate location-specific prompt with demographic details."""
        return f"""Write hyper-local content for a {business_type} business in {location}.

Include:
1. Local landmarks and neighborhoods
2. Climate considerations (seasonal needs)
3. Local regulations or zoning
4. Demographic-specific language
5. Community references
6. Local competitors differentiation
7. Regional pricing context

Tone: Professional but community-focused.
Location: {location}
Business Type: {business_type}"""
    
    def create_location_pages(self, locations: List[str], services: List[str], max_pages: int = 30) -> List[LocationPage]:
        """Generate location+service pages (Core 30 strategy)."""
        pages = []
        page_count = 0
        
        for location in locations:
            for service in services:
                if page_count >= max_pages:
                    break
                
                slug = f"/{location.lower().replace(' ', '-')}/{service.lower().replace(' ', '-')}"
                title = f"{service.title()} in {location} | {self.business_name}"
                meta = f"Best {service} services in {location}. Professional {self.business_type} with local expertise. Call for a free quote."
                
                page = LocationPage(
                    slug=slug,
                    title=title,
                    meta_description=meta[:160],
                    h1=f"{service.title()} Services in {location}",
                    content_sections=[
                        {"heading": f"Why Choose Our {service} in {location}", "content": f"Local {service} experts serving {location}..."},
                        {"heading": f"Our {service} Process", "content": f"Step-by-step {service} process..."},
                        {"heading": f"{location} Service Area", "content": f"We serve all of {location} and surrounding areas..."}
                    ],
                    schema_markup=self.generate_local_schema(location, service),
                    faqs=self._generate_service_faqs(service, location),
                    internal_links=[]
                )
                pages.append(page)
                page_count += 1
            
            if page_count >= max_pages:
                break
        
        self.generated_pages = pages
        return pages
    
    def generate_local_schema(self, location: str, service: str = None) -> Dict[str, Any]:
        """Generate LocalBusiness JSON-LD schema."""
        return {
            "@context": "https://schema.org",
            "@type": "LocalBusiness",
            "name": self.business_name,
            "description": f"{service or self.business_type} services in {location}",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": location,
                "addressRegion": "State",
                "addressCountry": "US"
            },
            "areaServed": location,
            "serviceType": service or self.business_type,
            "priceRange": "$$"
        }
    
    def optimize_google_business_profile(self, data: Dict) -> Dict[str, Any]:
        """Generate GMB optimization suggestions."""
        return {
            "name": self.business_name,
            "category": self.business_type,
            "services_to_add": [e.name for e in self.gap_entities[:10]],
            "posts_topics": [f"{svc} in {loc}" for loc in self.target_locations[:3] for svc in self.services[:3]],
            "q_a_suggestions": [
                {"q": f"Do you offer {svc}?", "a": f"Yes, we provide professional {svc} in {self.target_locations[0] if self.target_locations else 'our area'}."}
                for svc in self.services[:5]
            ]
        }
    
    def generate_local_keywords(self, location: str, service: str) -> List[str]:
        """Generate location-service keyword combinations."""
        base_keywords = [
            f"{service} {location}",
            f"{service} near {location}",
            f"{service} in {location}",
            f"best {service} {location}",
            f"{location} {service}",
            f"affordable {service} {location}",
            f"{service} company {location}"
        ]
        return base_keywords
    
    def _generate_service_faqs(self, service: str, location: str) -> List[Dict[str, str]]:
        """Generate service-specific FAQs."""
        return [
            {"q": f"How much does {service} cost in {location}?", "a": f"{service} pricing in {location} varies based on scope. Contact us for a free quote."},
            {"q": f"Do you serve all of {location}?", "a": f"Yes, we provide {service} throughout {location} and surrounding areas."},
            {"q": f"How quickly can you start {service}?", "a": f"We typically begin {service} projects within 24-48 hours in {location}."}
        ]
    
    def generate_full_local_strategy(self) -> Dict[str, Any]:
        """Generate complete local SEO strategy output."""
        return {
            "business_name": self.business_name,
            "target_locations": self.target_locations,
            "directory_entities": len(self.directory_entities),
            "gap_entities": len(self.gap_entities),
            "pages_to_create": len(self.generated_pages),
            "pages": [
                {
                    "slug": p.slug,
                    "title": p.title,
                    "meta_description": p.meta_description,
                    "schema_type": p.schema_markup.get("@type"),
                    "faq_count": len(p.faqs)
                }
                for p in self.generated_pages
            ],
            "gmb_suggestions": self.optimize_google_business_profile({}),
            "keyword_matrix": {
                loc: self.generate_local_keywords(loc, self.services[0] if self.services else "service")
                for loc in self.target_locations
            }
        }
