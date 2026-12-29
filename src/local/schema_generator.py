"""Local Business Schema Generator for SEO/GEO Framework.
Generates structured data markup for local businesses following Schema.org standards.
"""
from typing import Dict, List, Any, Optional


class LocalSchemaGenerator:
    """Generator for local business structured data schemas."""
    
    def __init__(self) -> None:
        """Initialize the schema generator."""
        self.base_schema = {
            "@context": "https://schema.org",
            "@type": "LocalBusiness"
        }
    
    def generate_local_business(self, business_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a LocalBusiness schema from business data.
        
        Args:
            business_data: Dictionary containing business information including:
                - name: Business name
                - address: Full address dict or string
                - telephone: Phone number
                - url: Website URL
                - email: Optional email address
                - image: Optional business image URL
                - description: Optional business description
                - priceRange: Optional price range indicator
                
        Returns:
            Complete LocalBusiness schema dictionary
        """
        schema = self.base_schema.copy()
        
        # Required fields
        if "name" in business_data:
            schema["name"] = business_data["name"]
        
        if "address" in business_data:
            schema["address"] = self._format_address(business_data["address"])
        
        if "telephone" in business_data:
            schema["telephone"] = business_data["telephone"]
        
        # Optional fields
        if "url" in business_data:
            schema["url"] = business_data["url"]
        
        if "email" in business_data:
            schema["email"] = business_data["email"]
        
        if "image" in business_data:
            schema["image"] = business_data["image"]
        
        if "description" in business_data:
            schema["description"] = business_data["description"]
        
        if "priceRange" in business_data:
            schema["priceRange"] = business_data["priceRange"]
        
        return schema
    
    def _format_address(self, address: Any) -> Dict[str, Any]:
        """Format address data into PostalAddress schema.
        
        Args:
            address: Address string or dictionary
            
        Returns:
            PostalAddress schema dictionary
        """
        if isinstance(address, dict):
            return {
                "@type": "PostalAddress",
                "streetAddress": address.get("street", ""),
                "addressLocality": address.get("city", ""),
                "addressRegion": address.get("state", ""),
                "postalCode": address.get("postal_code", ""),
                "addressCountry": address.get("country", "US")
            }
        return {
            "@type": "PostalAddress",
            "streetAddress": str(address)
        }
    
    def add_aggregate_rating(self, schema: Dict[str, Any], rating: float, count: int) -> Dict[str, Any]:
        """Add aggregate rating to a schema.
        
        Args:
            schema: Existing schema dictionary
            rating: Average rating value (1-5)
            count: Number of reviews
            
        Returns:
            Updated schema with aggregate rating
        """
        schema["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": rating,
            "reviewCount": count
        }
        return schema
    
    def add_opening_hours(self, schema: Dict[str, Any], hours: List[Dict[str, str]]) -> Dict[str, Any]:
        """Add opening hours specification to a schema.
        
        Args:
            schema: Existing schema dictionary
            hours: List of hour specifications with keys:
                - dayOfWeek: e.g., "Monday", "Tuesday"
                - opens: Time in HH:MM format
                - closes: Time in HH:MM format
                
        Returns:
            Updated schema with opening hours
        """
        opening_specs = []
        for hour in hours:
            spec = {
                "@type": "OpeningHoursSpecification",
                "dayOfWeek": hour.get("dayOfWeek", ""),
                "opens": hour.get("opens", ""),
                "closes": hour.get("closes", "")
            }
            opening_specs.append(spec)
        
        schema["openingHoursSpecification"] = opening_specs
        return schema
    
    def add_geo_coordinates(self, schema: Dict[str, Any], lat: float, lng: float) -> Dict[str, Any]:
        """Add geographic coordinates to a schema.
        
        Args:
            schema: Existing schema dictionary
            lat: Latitude coordinate
            lng: Longitude coordinate
            
        Returns:
            Updated schema with geo coordinates
        """
        schema["geo"] = {
            "@type": "GeoCoordinates",
            "latitude": lat,
            "longitude": lng
        }
        return schema
