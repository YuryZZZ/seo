"""
Local Business Automator (L2)
Generates LocalBusiness schema.org JSON-LD for local SEO.
"""
import json
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional


@dataclass
class SchemaResult:
    """Result container for schema generation."""
    schema_type: str
    json_ld: Dict[str, Any]
    validity: bool
    metadata: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


class LocalBusinessAutomator:
    """
    Automator for generating LocalBusiness schema.org JSON-LD.
    
    Supports fields: name, address, telephone, geo, openingHours,
    image, priceRange, aggregateRating, areaServed.
    """
    
    SCHEMA_CONTEXT = "https://schema.org"
    SCHEMA_TYPE = "LocalBusiness"
    
    REQUIRED_FIELDS = ["name", "address"]
    OPTIONAL_FIELDS = [
        "telephone", "geo", "openingHours", "image", "url",
        "priceRange", "aggregateRating", "areaServed", "email",
        "description", "sameAs"
    ]
    
    def __init__(self):
        self.errors: List[str] = []
    
    def generate_schema(self, data: Dict[str, Any]) -> SchemaResult:
        """
        Generate LocalBusiness JSON-LD schema from input data.
        
        Args:
            data: Dictionary containing business information
                - name: Business name (required)
                - address: Dict with streetAddress, addressLocality,
                          addressRegion, postalCode, addressCountry
                - telephone: Phone number
                - geo: Dict with latitude and longitude
                - openingHours: List of opening hours specifications
                - image: URL to business image
                - url: Business website URL
                - priceRange: Price range (e.g., "$$", "$$$")
                - aggregateRating: Dict with ratingValue, reviewCount
        
        Returns:
            SchemaResult with generated JSON-LD and validity status
        """
        self.errors = []
        
        # Validate required fields
        if not self._validate_required(data):
            return SchemaResult(
                schema_type=self.SCHEMA_TYPE,
                json_ld={},
                validity=False,
                errors=self.errors
            )
        
        # Build schema
        schema = {
            "@context": self.SCHEMA_CONTEXT,
            "@type": self.SCHEMA_TYPE
        }
        
        # Add name
        schema["name"] = data.get("name")
        
        # Add address
        schema["address"] = self._build_address(data.get("address", {}))
        
        # Add optional fields
        if data.get("telephone"):
            schema["telephone"] = data["telephone"]
        
        if data.get("geo"):
            schema["geo"] = self._build_geo(data["geo"])
        
        if data.get("openingHours"):
            schema["openingHoursSpecification"] = self._build_opening_hours(
                data["openingHours"]
            )
        
        if data.get("image"):
            schema["image"] = data["image"]
        
        if data.get("url"):
            schema["url"] = data["url"]
        
        if data.get("priceRange"):
            schema["priceRange"] = data["priceRange"]
        
        if data.get("email"):
            schema["email"] = data["email"]
        
        if data.get("description"):
            schema["description"] = data["description"]
        
        if data.get("sameAs"):
            schema["sameAs"] = data["sameAs"] if isinstance(data["sameAs"], list) else [data["sameAs"]]
        
        if data.get("aggregateRating"):
            schema["aggregateRating"] = self._build_rating(data["aggregateRating"])
        
        if data.get("areaServed"):
            schema["areaServed"] = data["areaServed"]
        
        return SchemaResult(
            schema_type=self.SCHEMA_TYPE,
            json_ld=schema,
            validity=True,
            metadata={"fields_included": list(schema.keys())}
        )
    
    def _validate_required(self, data: Dict[str, Any]) -> bool:
        """Validate required fields are present."""
        for field_name in self.REQUIRED_FIELDS:
            if not data.get(field_name):
                self.errors.append(f"Missing required field: {field_name}")
        
        return len(self.errors) == 0
    
    def _build_address(self, address_data: Dict[str, Any]) -> Dict[str, Any]:
        """Build PostalAddress schema object."""
        address = {
            "@type": "PostalAddress"
        }
        
        if address_data.get("streetAddress"):
            address["streetAddress"] = address_data["streetAddress"]
        if address_data.get("addressLocality"):
            address["addressLocality"] = address_data["addressLocality"]
        if address_data.get("addressRegion"):
            address["addressRegion"] = address_data["addressRegion"]
        if address_data.get("postalCode"):
            address["postalCode"] = address_data["postalCode"]
        if address_data.get("addressCountry"):
            address["addressCountry"] = address_data["addressCountry"]
        
        return address
    
    def _build_geo(self, geo_data: Dict[str, Any]) -> Dict[str, Any]:
        """Build GeoCoordinates schema object."""
        return {
            "@type": "GeoCoordinates",
            "latitude": geo_data.get("latitude"),
            "longitude": geo_data.get("longitude")
        }
    
    def _build_opening_hours(
        self, hours_data: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Build OpeningHoursSpecification schema objects."""
        specifications = []
        
        for spec in hours_data:
            hours_spec = {"@type": "OpeningHoursSpecification"}
            
            if spec.get("dayOfWeek"):
                hours_spec["dayOfWeek"] = spec["dayOfWeek"]
            if spec.get("opens"):
                hours_spec["opens"] = spec["opens"]
            if spec.get("closes"):
                hours_spec["closes"] = spec["closes"]
            
            specifications.append(hours_spec)
        
        return specifications
    
    def _build_rating(self, rating_data: Dict[str, Any]) -> Dict[str, Any]:
        """Build AggregateRating schema object."""
        return {
            "@type": "AggregateRating",
            "ratingValue": rating_data.get("ratingValue"),
            "reviewCount": rating_data.get("reviewCount"),
            "bestRating": rating_data.get("bestRating", 5),
            "worstRating": rating_data.get("worstRating", 1)
        }
    
    def to_json_ld(self, result: SchemaResult) -> str:
        """Convert SchemaResult to JSON-LD string."""
        return json.dumps(result.json_ld, indent=2, ensure_ascii=False)
    
    def to_script_tag(self, result: SchemaResult) -> str:
        """Wrap JSON-LD in HTML script tag."""
        json_ld = self.to_json_ld(result)
        return f'<script type="application/ld+json">\n{json_ld}\n</script>'
