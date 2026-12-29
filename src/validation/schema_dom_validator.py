"""Schema DOM validation - ensures JSON-LD matches visible content."""
import re
import json
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from bs4 import BeautifulSoup


@dataclass
class Discrepancy:
    """Represents a discrepancy between schema and DOM."""
    schema_property: str
    schema_value: Any
    dom_element: Optional[str]
    dom_value: Optional[str]
    issue: str
    severity: str  # "error", "warning", "info"


@dataclass
class MatchResult:
    """Result of matching a schema property to DOM element."""
    schema_property: str
    matched: bool
    dom_selector: Optional[str]
    confidence: float  # 0.0 to 1.0


class SchemaDOMValidator:
    """
    Validates that JSON-LD structured data matches visible DOM content.
    
    Google requires schema to reflect what users actually see on the page.
    This validator ensures 1:1 correspondence between schema properties and DOM elements.
    """
    
    def __init__(self):
        self.discrepancies: List[Discrepancy] = []
        self.matches: List[MatchResult] = []
        
    def validate_schema_against_dom(
        self, 
        schema: Dict[str, Any], 
        html_content: str
    ) -> Dict[str, Any]:
        """
        Validate that schema properties have corresponding visible DOM elements.
        
        Args:
            schema: Parsed JSON-LD schema dictionary
            html_content: Raw HTML content of the page
            
        Returns:
            ValidationResult with valid, errors, warnings, and discrepancies
        """
        self.discrepancies = []
        self.matches = []
        
        result = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "discrepancies": [],
            "coverage_score": 0.0
        }
        
        soup = BeautifulSoup(html_content, 'html.parser')
        schema_type = schema.get("@type", "Unknown")
        
        # Validate based on schema type
        validators = {
            "Article": self._validate_article,
            "HowTo": self._validate_howto,
            "FAQPage": self._validate_faqpage,
            "Recipe": self._validate_recipe,
            "Product": self._validate_product,
            "Person": self._validate_person,
            "Organization": self._validate_organization,
            "VideoObject": self._validate_video,
        }
        
        validator = validators.get(schema_type, self._validate_generic)
        validator(schema, soup)
        
        # Calculate coverage score
        if self.matches:
            result["coverage_score"] = sum(m.confidence for m in self.matches) / len(self.matches)
        
        # Categorize discrepancies
        for disc in self.discrepancies:
            if disc.severity == "error":
                result["errors"].append(f"{disc.schema_property}: {disc.issue}")
                result["valid"] = False
            elif disc.severity == "warning":
                result["warnings"].append(f"{disc.schema_property}: {disc.issue}")
                
        result["discrepancies"] = [
            {
                "property": d.schema_property,
                "issue": d.issue,
                "severity": d.severity
            }
            for d in self.discrepancies
        ]
        
        return result
    
    def check_jsonld_matches_visible(
        self, 
        jsonld: str, 
        dom: str
    ) -> List[MatchResult]:
        """
        Check that JSON-LD content matches visible DOM content.
        
        Args:
            jsonld: Raw JSON-LD string
            dom: Raw HTML DOM string
            
        Returns:
            List of MatchResult for each schema property
        """
        try:
            schema = json.loads(jsonld)
        except json.JSONDecodeError:
            self.matches.append(MatchResult(
                schema_property="JSON-LD",
                matched=False,
                dom_selector=None,
                confidence=0.0
            ))
            return self.matches
            
        soup = BeautifulSoup(dom, 'html.parser')
        self._extract_and_match_properties(schema, soup)
        
        return self.matches
    
    def find_schema_dom_discrepancies(
        self, 
        schema: Dict[str, Any], 
        dom: str
    ) -> List[Discrepancy]:
        """
        Find all discrepancies between schema and DOM.
        
        Args:
            schema: Parsed JSON-LD schema
            dom: Raw HTML content
            
        Returns:
            List of Discrepancy objects
        """
        soup = BeautifulSoup(dom, 'html.parser')
        self._extract_and_match_properties(schema, soup)
        return self.discrepancies
    
    def _extract_and_match_properties(
        self, 
        schema: Dict[str, Any], 
        soup: BeautifulSoup,
        prefix: str = ""
    ):
        """Recursively extract and match schema properties to DOM."""
        for key, value in schema.items():
            if key.startswith("@"):
                continue
                
            prop_name = f"{prefix}{key}" if prefix else key
            
            if isinstance(value, dict):
                self._extract_and_match_properties(value, soup, f"{prop_name}.")
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        self._extract_and_match_properties(item, soup, f"{prop_name}[{i}].")
                    else:
                        self._match_scalar_property(prop_name, item, soup)
            else:
                self._match_scalar_property(prop_name, value, soup)
    
    def _match_scalar_property(
        self, 
        prop_name: str, 
        value: Any, 
        soup: BeautifulSoup
    ):
        """Match a scalar property value to DOM content."""
        value_str = str(value).lower().strip()
        found = False
        confidence = 0.0
        selector = None
        
        # Try various selectors
        selectors_to_try = [
            f"[itemprop='{prop_name}']",
            f"[property='schema:{prop_name}']",
            f"*:contains('{value_str[:50]}')",
            f"h1, h2, h3" if prop_name in ["name", "headline", "title"] else None,
        ]
        
        for sel in selectors_to_try:
            if not sel:
                continue
            try:
                elements = soup.select(sel)
                for elem in elements:
                    elem_text = elem.get_text().lower().strip()
                    if value_str in elem_text or elem_text in value_str:
                        found = True
                        confidence = 0.9 if value_str == elem_text else 0.7
                        selector = sel
                        break
                if found:
                    break
            except:
                continue
        
        # Also try searching in all text
        if not found:
            all_text = soup.get_text().lower()
            if value_str in all_text:
                found = True
                confidence = 0.5
                selector = "body"
        
        self.matches.append(MatchResult(
            schema_property=prop_name,
            matched=found,
            dom_selector=selector,
            confidence=confidence
        ))
        
        if not found and len(value_str) > 3:
            self.discrepancies.append(Discrepancy(
                schema_property=prop_name,
                schema_value=value,
                dom_element=None,
                dom_value=None,
                issue=f"Schema property '{prop_name}' value not found in visible DOM",
                severity="warning"
            ))
    
    def _validate_article(self, schema: Dict, soup: BeautifulSoup):
        """Validate Article schema."""
        required = ["headline", "author", "datePublished", "image"]
        self._check_required_properties(schema, soup, required)
        
        # Check headline matches H1
        headline = schema.get("headline", "")
        h1 = soup.find("h1")
        if h1 and headline.lower() not in h1.get_text().lower():
            self.discrepancies.append(Discrepancy(
                schema_property="headline",
                schema_value=headline,
                dom_element="h1",
                dom_value=h1.get_text() if h1 else None,
                issue="Schema headline doesn't match H1 element",
                severity="error"
            ))
    
    def _validate_howto(self, schema: Dict, soup: BeautifulSoup):
        """Validate HowTo schema."""
        required = ["name", "step"]
        self._check_required_properties(schema, soup, required)
        
        steps = schema.get("step", [])
        if isinstance(steps, list):
            for i, step in enumerate(steps):
                step_text = step.get("text", "") if isinstance(step, dict) else str(step)
                if step_text and step_text.lower() not in soup.get_text().lower():
                    self.discrepancies.append(Discrepancy(
                        schema_property=f"step[{i}].text",
                        schema_value=step_text[:100],
                        dom_element=None,
                        dom_value=None,
                        issue=f"Step {i+1} text not found in visible content",
                        severity="error"
                    ))
    
    def _validate_faqpage(self, schema: Dict, soup: BeautifulSoup):
        """Validate FAQPage schema."""
        main_entity = schema.get("mainEntity", [])
        if not main_entity:
            self.discrepancies.append(Discrepancy(
                schema_property="mainEntity",
                schema_value=None,
                dom_element=None,
                dom_value=None,
                issue="FAQPage requires mainEntity with questions",
                severity="error"
            ))
            return
            
        for i, item in enumerate(main_entity):
            question = item.get("name", "")
            answer = item.get("acceptedAnswer", {}).get("text", "")
            
            # Check question exists in DOM
            if question and question.lower() not in soup.get_text().lower():
                self.discrepancies.append(Discrepancy(
                    schema_property=f"mainEntity[{i}].name",
                    schema_value=question,
                    dom_element=None,
                    dom_value=None,
                    issue=f"FAQ question '{question[:50]}...' not found in DOM",
                    severity="warning"
                ))
    
    def _validate_recipe(self, schema: Dict, soup: BeautifulSoup):
        """Validate Recipe schema."""
        required = ["name", "recipeIngredient", "recipeInstructions"]
        self._check_required_properties(schema, soup, required)
    
    def _validate_product(self, schema: Dict, soup: BeautifulSoup):
        """Validate Product schema."""
        required = ["name", "offers"]
        self._check_required_properties(schema, soup, required)
    
    def _validate_person(self, schema: Dict, soup: BeautifulSoup):
        """Validate Person schema."""
        required = ["name"]
        self._check_required_properties(schema, soup, required)
    
    def _validate_organization(self, schema: Dict, soup: BeautifulSoup):
        """Validate Organization schema."""
        required = ["name"]
        self._check_required_properties(schema, soup, required)
    
    def _validate_video(self, schema: Dict, soup: BeautifulSoup):
        """Validate VideoObject schema."""
        required = ["name", "thumbnailUrl"]
        self._check_required_properties(schema, soup, required)
    
    def _validate_generic(self, schema: Dict, soup: BeautifulSoup):
        """Generic validation for unknown schema types."""
        self._extract_and_match_properties(schema, soup)
    
    def _check_required_properties(
        self, 
        schema: Dict, 
        soup: BeautifulSoup, 
        required: List[str]
    ):
        """Check that required properties exist and match DOM."""
        for prop in required:
            if prop not in schema:
                self.discrepancies.append(Discrepancy(
                    schema_property=prop,
                    schema_value=None,
                    dom_element=None,
                    dom_value=None,
                    issue=f"Required property '{prop}' missing from schema",
                    severity="error"
                ))
            else:
                self._match_scalar_property(prop, schema[prop], soup)
