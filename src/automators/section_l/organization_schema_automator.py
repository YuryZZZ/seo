"""
Organization Schema Automator (L3)
Generates Organization schema.org JSON-LD for brand/entity SEO.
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


class OrganizationSchemaAutomator:
    """
    Automator for generating Organization schema.org JSON-LD.
    
    Supports fields: name, url, logo, contactPoint, sameAs,
    foundingDate, founders, numberOfEmployees, address.
    """
    
    SCHEMA_CONTEXT = "https://schema.org"
    SCHEMA_TYPE = "Organization"
    
    REQUIRED_FIELDS = ["name"]
    OPTIONAL_FIELDS = [
        "url", "logo", "contactPoint", "sameAs", "foundingDate",
        "founders", "numberOfEmployees", "address", "description",
        "email", "telephone", "slogan", "brand"
    ]
    
    def __init__(self):
        self.errors: List[str] = []
    
    def generate_schema(self, data: Dict[str, Any]) -> SchemaResult:
        """
        Generate Organization JSON-LD schema from input data.
        
        Args:
            data: Dictionary containing organization information
                - name: Organization name (required)
                - url: Organization website URL
                - logo: URL to organization logo
                - contactPoint: List of contact points
                - sameAs: List of social media/profile URLs
                - foundingDate: Date founded (ISO 8601)
                - founders: List of founder names or Person objects
                - numberOfEmployees: Employee count or range
                - address: Physical address dict
        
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
        
        # Add optional fields
        if data.get("url"):
            schema["url"] = data["url"]
        
        if data.get("logo"):
            schema["logo"] = data["logo"]
        
        if data.get("contactPoint"):
            schema["contactPoint"] = self._build_contact_points(
                data["contactPoint"]
            )
        
        if data.get("sameAs"):
            same_as = data["sameAs"]
            schema["sameAs"] = same_as if isinstance(same_as, list) else [same_as]
        
        if data.get("foundingDate"):
            schema["foundingDate"] = data["foundingDate"]
        
        if data.get("founders"):
            schema["founders"] = self._build_founders(data["founders"])
        
        if data.get("numberOfEmployees"):
            schema["numberOfEmployees"] = self._build_employees(
                data["numberOfEmployees"]
            )
        
        if data.get("address"):
            schema["address"] = self._build_address(data["address"])
        
        if data.get("description"):
            schema["description"] = data["description"]
        
        if data.get("email"):
            schema["email"] = data["email"]
        
        if data.get("telephone"):
            schema["telephone"] = data["telephone"]
        
        if data.get("slogan"):
            schema["slogan"] = data["slogan"]
        
        if data.get("brand"):
            schema["brand"] = data["brand"]
        
        if data.get("duns"):
            schema["duns"] = data["duns"]
        
        if data.get("leiCode"):
            schema["leiCode"] = data["leiCode"]
        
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
    
    def _build_contact_points(
        self, contacts: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Build ContactPoint schema objects."""
        contact_points = []
        
        for contact in contacts:
            cp = {"@type": "ContactPoint"}
            
            if contact.get("telephone"):
                cp["telephone"] = contact["telephone"]
            if contact.get("contactType"):
                cp["contactType"] = contact["contactType"]
            if contact.get("email"):
                cp["email"] = contact["email"]
            if contact.get("availableLanguage"):
                cp["availableLanguage"] = contact["availableLanguage"]
            if contact.get("areaServed"):
                cp["areaServed"] = contact["areaServed"]
            if contact.get("hoursAvailable"):
                cp["hoursAvailable"] = contact["hoursAvailable"]
            
            contact_points.append(cp)
        
        return contact_points
    
    def _build_founders(
        self, founders: List[Any]
    ) -> List[Dict[str, Any]]:
        """Build Person schema objects for founders."""
        founder_list = []
        
        for founder in founders:
            if isinstance(founder, str):
                founder_list.append({
                    "@type": "Person",
                    "name": founder
                })
            elif isinstance(founder, dict):
                person = {"@type": "Person"}
                if founder.get("name"):
                    person["name"] = founder["name"]
                if founder.get("url"):
                    person["url"] = founder["url"]
                if founder.get("jobTitle"):
                    person["jobTitle"] = founder["jobTitle"]
                founder_list.append(person)
        
        return founder_list
    
    def _build_employees(self, employee_data: Any) -> Dict[str, Any]:
        """Build QuantitativeValue for employee count."""
        if isinstance(employee_data, dict):
            return {
                "@type": "QuantitativeValue",
                "value": employee_data.get("value"),
                "minValue": employee_data.get("minValue"),
                "maxValue": employee_data.get("maxValue")
            }
        else:
            return {
                "@type": "QuantitativeValue",
                "value": employee_data
            }
    
    def _build_address(self, address_data: Dict[str, Any]) -> Dict[str, Any]:
        """Build PostalAddress schema object."""
        address = {"@type": "PostalAddress"}
        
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
    
    def to_json_ld(self, result: SchemaResult) -> str:
        """Convert SchemaResult to JSON-LD string."""
        return json.dumps(result.json_ld, indent=2, ensure_ascii=False)
    
    def to_script_tag(self, result: SchemaResult) -> str:
        """Wrap JSON-LD in HTML script tag."""
        json_ld = self.to_json_ld(result)
        return f'<script type="application/ld+json">\n{json_ld}\n</script>'
