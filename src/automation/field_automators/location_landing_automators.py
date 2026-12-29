"""
Location Landing Automators (Section G)
G1-G11 automators for local SEO and location-based landing pages.
Each automator follows BaseAutomator interface and implements automate() method.
"""

from typing import Dict, List, Optional, Any
import re
import logging
from .base_automator import BaseAutomator

logger = logging.getLogger(__name__)


class LocationPageAutomator(BaseAutomator):
    """
    G1: Location Page Automator
    
    Generates location-specific landing page content including
    page titles, headings, and meta information for local SEO.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Generate location page content.
        
        Args:
            data: Dictionary containing:
                - service: Service name (e.g., "Plumbing")
                - city: City name (e.g., "Austin")
                - state: State name or code (e.g., "TX" or "Texas")
                - business_name: Optional business name
                - phone: Optional phone number
                
        Returns:
            Dictionary with location page fields
        """
        service = data.get('service', '')
        city = data.get('city', '')
        state = data.get('state', '')
        business_name = data.get('business_name', '')
        phone = data.get('phone', '')
        
        results = {}
        
        # G1.1: Page Title
        results['page_title'] = f'{service} in {city}, {state}'
        
        # G1.2: H1 Heading
        results['h1_heading'] = f'{service} Services in {city}'
        
        # G1.3: Meta Description
        if business_name:
            results['meta_description'] = (
                f"Professional {service.lower()} services in {city}, {state} "
                f"from {business_name}. Licensed, insured, and ready to help. "
                f"Call {phone} for a free estimate." if phone else
                f"Professional {service.lower()} services in {city}, {state} "
                f"from {business_name}. Get a free estimate today."
            )
        else:
            results['meta_description'] = (
                f"Top-rated {service.lower()} services in {city}, {state}. "
                f"Get fast, reliable service from local professionals."
            )
        
        # G1.4: URL Slug
        service_slug = re.sub(r'[^a-z0-9]+', '-', service.lower()).strip('-')
        city_slug = re.sub(r'[^a-z0-9]+', '-', city.lower()).strip('-')
        state_slug = re.sub(r'[^a-z0-9]+', '-', state.lower()).strip('-')
        results['url_slug'] = f'{service_slug}-{city_slug}-{state_slug}'
        
        # G1.5: Schema-ready address
        results['location_schema_city'] = city
        results['location_schema_state'] = state
        
        return results


class MultiLocationAutomator(BaseAutomator):
    """
    G2: Multi-Location Automator
    
    Manages multiple business locations for enterprise local SEO,
    generating location lists, maps data, and regional targeting.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
    
    def automate(self, data: dict) -> dict:
        """
        Process multi-location data.
        
        Args:
            data: Dictionary containing:
                - locations: List of location dictionaries
                - primary_location: Index of primary/default location
                - region: Optional regional grouping
                
        Returns:
            Dictionary with multi-location fields
        """
        locations = data.get('locations', [])
        primary_location = data.get('primary_location', 0)
        region = data.get('region', '')
        
        results = {}
        
        # G2.1: Location count
        results['location_count'] = len(locations)
        
        # G2.2: Has multiple locations flag
        results['has_multiple_locations'] = len(locations) > 1
        
        # G2.3: Primary location data
        if locations and 0 <= primary_location < len(locations):
            primary = locations[primary_location]
            results['primary_city'] = primary.get('city', '')
            results['primary_state'] = primary.get('state', '')
            results['primary_phone'] = primary.get('phone', '')
        
        # G2.4: Location list for schema
        results['location_list_json'] = [
            {
                'city': loc.get('city', ''),
                'state': loc.get('state', ''),
                'phone': loc.get('phone', ''),
                'address': loc.get('address', '')
            }
            for loc in locations
        ]
        
        # G2.5: Cities list for content
        results['cities_served'] = [loc.get('city', '') for loc in locations if loc.get('city')]
        
        # G2.6: States covered
        states = set(loc.get('state', '') for loc in locations if loc.get('state'))
        results['states_covered'] = list(states)
        
        # G2.7: Regional label
        if region:
            results['regional_label'] = region
        elif len(results['states_covered']) == 1:
            results['regional_label'] = f"{results['states_covered'][0]} Region"
        else:
            results['regional_label'] = 'Multi-Region'
        
        return results


class ServiceAreaAutomator(BaseAutomator):
    """
    G3: Service Area Automator
    
    Defines and documents service areas for local SEO, including
    radius-based targeting and neighboring community coverage.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.config = config or {}
        self.default_radius_km = self.config.get('default_radius_km', 25)
    
    def automate(self, data: dict) -> dict:
        """
        Generate service area information.
        
        Args:
            data: Dictionary containing:
                - city: Primary city
                - state: State name or code
                - radius_km: Service radius in kilometers (default: 25)
                - nearby_cities: List of nearby cities served
                - zip_codes: List of ZIP codes in service area
                
        Returns:
            Dictionary with service area fields
        """
        city = data.get('city', '')
        state = data.get('state', '')
        radius_km = data.get('radius_km', self.default_radius_km)
        nearby_cities = data.get('nearby_cities', [])
        zip_codes = data.get('zip_codes', [])
        
        results = {}
        
        # G3.1: Service area description
        results['service_area'] = f'{city} and surrounding areas'
        
        # G3.2: Radius in kilometers
        results['radius_km'] = radius_km
        
        # G3.3: Radius in miles
        results['radius_miles'] = round(radius_km * 0.621371, 1)
        
        # G3.4: Full service area description
        if nearby_cities:
            cities_str = ', '.join(nearby_cities[:5])
            if len(nearby_cities) > 5:
                cities_str += f' and {len(nearby_cities) - 5} more'
            results['service_area_description'] = (
                f"Serving {city}, {state} and surrounding communities "
                f"including {cities_str} within a {results['radius_miles']} mile radius."
            )
        else:
            results['service_area_description'] = (
                f"Serving {city}, {state} and surrounding areas "
                f"within a {results['radius_miles']} mile radius."
            )
        
        # G3.5: ZIP codes list
        results['zip_codes_served'] = zip_codes
        
        # G3.6: Service area schema
        results['service_area_schema'] = {
            '@type': 'GeoCircle',
            'geoMidpoint': {
                '@type': 'GeoCoordinates',
                'addressLocality': city,
                'addressRegion': state
            },
            'geoRadius': f'{radius_km * 1000}m'
        }
        
        # G3.7: Nearby cities for content
        results['nearby_cities'] = nearby_cities
        
        # G3.8: Areas served text
        all_areas = [city] + nearby_cities
        results['areas_served_text'] = ' | '.join(all_areas[:10])
        
        return results
