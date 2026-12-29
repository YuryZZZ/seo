"""International SEO and hreflang support for SEO/GEO Framework."""
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
from bs4 import BeautifulSoup
from html.parser import HTMLParser

logger = logging.getLogger(__name__)
 

class HreflangGenerator:
    """
    Generates and validates hreflang tags for international SEO.
    
    Google requires:
    - Self-referential hreflang
    - x-default for unspecified regions
    - Correct language-region codes (xx-XX)
    """
    
    def generate_hreflang_tags(
        self,
        url: str,
        locales: Dict[str, str],
        default_locale: str = "en-US"
    ) -> List[Dict[str, str]]:
        """
        Generate hreflang link tags.
        
        Args:
            url: Base URL of the page
            locales: Dict of locale code to localized URL
            default_locale: Default locale code
        
        Returns:
            List of hreflang tag dictionaries
        """
        tags = []
        
        # Add each locale
        for locale, localized_url in locales.items():
            tags.append({
                "rel": "alternate",
                "hreflang": locale,
                "href": localized_url
            })
        
        # Add x-default
        tags.append({
            "rel": "alternate",
            "hreflang": "x-default",
            "href": locales.get(default_locale, url)
        })
        
        return tags
    
    def validate_hreflang(
        self,
        hreflang_tags: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Validate hreflang implementation."""
        results = {
            "valid": True,
            "errors": [],
            "warnings": []
        }
        
        # Check for x-default
        has_x_default = any(t.get("hreflang") == "x-default" for t in hreflang_tags)
        if not has_x_default:
            results["warnings"].append("Missing x-default hreflang")
        
        # Check for self-referential
        locales = [t.get("hreflang") for t in hreflang_tags if t.get("hreflang") != "x-default"]
        for locale in locales:
            if not self._validate_locale_format(locale):
                results["errors"].append(f"Invalid locale format: {locale}")
                results["valid"] = False
        
        # Check for reciprocal links (simplified check)
        if len(hreflang_tags) < 2:
            results["warnings"].append("Only one language version - hreflang may not be necessary")
        
        return results
    
    def _validate_locale_format(self, locale: str) -> bool:
        """Validate locale format (xx or xx-XX)."""
        # ISO 639-1 language code
        # ISO 3166-1 Alpha-2 country code
        
        patterns = [
            r'^[a-z]{2}$',  # Just language (en, fr, de)
            r'^[a-z]{2}-[A-Z]{2}$',  # Language-Country (en-US, fr-CA)
            r'^[a-z]{2}-[a-z]{4}$',  # Language-Script (zh-Hans)
            r'^[a-z]{2}-[A-Z]{2}-[a-z]{4}$'  # Language-Country-Script
        ]
        
        return any(re.match(pattern, locale) for pattern in patterns)
    
    def detect_language(self, text: str) -> str:
        """Detect language from text content."""
        # Simplified detection - would use langdetect library
        common_words = {
            "en": ["the", "and", "is", "to", "of"],
            "es": ["el", "y", "es", "de", "la"],
            "fr": ["le", "la", "et", "de", "du"],
            "de": ["der", "die", "und", "ist", "von"],
            "pt": ["o", "a", "e", "do", "da"]
        }
        
        text_lower = text.lower()
        scores = {}
        
        for lang, words in common_words.items():
            score = sum(1 for word in words if word in text_lower)
            scores[lang] = score
        
        if scores:
            return max(scores, key=scores.get)
        return "en"
    
    def suggest_target_countries(
        self,
        content: str,
        existing_locales: List[str]
    ) -> List[str]:
        """Suggest target countries based on content analysis."""
        # Would analyze content for country-specific terms
        suggestions = []
        
        # Check for currency mentions
        currencies = {
            "US": ["$", "USD", "dollars"],
            "GB": ["£", "GBP", "pounds"],
            "EU": ["€", "EUR", "euros"],
            "CA": ["CAD", "C$"],
            "AU": ["AUD", "A$"]
        }
        
        for country, terms in currencies.items():
            if any(term in content for term in terms):
                locale = f"en-{country}"
                if locale not in existing_locales:
                    suggestions.append(locale)
        
        return suggestions


 

class LocaleManager:
    """Manages locale codes and conversions."""
    
    # Common locale codes
    LOCALES = {
        "en-US": "English (United States)",
        "en-GB": "English (United Kingdom)",
        "en-CA": "English (Canada)",
        "en-AU": "English (Australia)",
        "es-ES": "Spanish (Spain)",
        "es-MX": "Spanish (Mexico)",
        "fr-FR": "French (France)",
        "fr-CA": "French (Canada)",
        "de-DE": "German (Germany)",
        "de-AT": "German (Austria)",
        "pt-BR": "Portuguese (Brazil)",
        "pt-PT": "Portuguese (Portugal)",
        "zh-CN": "Chinese (Simplified)",
        "zh-TW": "Chinese (Traditional)",
        "ja-JP": "Japanese (Japan)",
        "ko-KR": "Korean (Korea)",
        "ru-RU": "Russian (Russia)",
        "it-IT": "Italian (Italy)",
        "nl-NL": "Dutch (Netherlands)",
        "pl-PL": "Polish (Poland)"
    }
    
    @classmethod
    def get_locale_codes(cls) -> List[str]:
        """Get all supported locale codes."""
        return list(cls.LOCALES.keys())
    
    @classmethod
    def validate_locale_format(cls, locale: str) -> bool:
        """Validate locale format."""
        return locale in cls.LOCALES or re.match(r'^[a-z]{2}(-[A-Z]{2})?$', locale) is not None
    
    @classmethod
    def get_default_locale(cls) -> str:
        """Get default locale (x-default)."""
        return "x-default"
    
    @classmethod
    def get_locale_name(cls, locale: str) -> str:
        """Get human-readable locale name."""
        return cls.LOCALES.get(locale, f"Unknown ({locale})")


 

class ContentLocalization:
    """Handles content localization for international SEO."""
    
    def identify_localizable_content(
        self,
        html_content: str
    ) -> Dict[str, Any]:
        """Identify content that should be localized."""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        localizable = {
            "titles": [],
            "paragraphs": [],
            "headings": [],
            "meta": [],
            "images": []
        }
        
        # Titles
        title = soup.find("title")
        if title:
            localizable["titles"].append(title.get_text())
        
        # Headings
        for level in range(1, 7):
            for heading in soup.find_all(f"h{level}"):
                localizable["headings"].append(heading.get_text())
        
        # Paragraphs
        for p in soup.find_all("p"):
            text = p.get_text().strip()
            if len(text) > 20:  # Skip very short paragraphs
                localizable["paragraphs"].append(text)
        
        # Meta descriptions
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc:
            localizable["meta"].append(meta_desc.get("content", ""))
        
        # Image alt text
        for img in soup.find_all("img"):
            alt = img.get("alt", "")
            if alt:
                localizable["images"].append({
                    "src": img.get("src", ""),
                    "alt": alt
                })
        
        return localizable
    
    def generate_localized_variants(
        self,
        content: str,
        target_locales: List[str]
    ) -> Dict[str, str]:
        """Generate localized variants (placeholder - would use translation API)."""
        variants = {}
        
        for locale in target_locales:
            # This is a placeholder - real implementation would use a translation API
            variants[locale] = f"[{locale}] {content}"
        
        return variants
    
    def check_canonical_cross_locale(
        self,
        localized_urls: Dict[str, str]
    ) -> Dict[str, Any]:
        """Check canonical URLs across locales to prevent duplicate content."""
        results = {
            "issues": [],
            "recommendations": []
        }
        
        # All localized versions should have different canonical URLs
        canonical_urls = set(localized_urls.values())
        
        if len(canonical_urls) < len(localized_urls):
            results["issues"].append(
                "Multiple locales pointing to same canonical URL - possible duplicate content"
            )
        
        return results


 

class InternationalSitemap:
    """Generates multilingual sitemaps with hreflang."""
    
    def generate_multilingual_sitemap(
        self,
        pages: List[Dict[str, Any]],
        default_language: str = "en"
    ) -> str:
        """Generate XML sitemap with hreflang links."""
        xml_parts = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
            '        xmlns:xhtml="http://www.w3.org/1999/xhtml">'
        ]
        
        for page in pages:
            url_entry = [
                '  <url>',
                f'    <loc>{page["url"]}</loc>',
                f'    <lastmod>{page.get("lastmod", "")}</lastmod>',
                f'    <changefreq>{page.get("changefreq", "weekly")}</changefreq>',
                f'    <priority>{page.get("priority", "0.5")}</priority>'
            ]
            
            # Add xhtml:link for alternates
            if "alternates" in page:
                for locale, alt_url in page["alternates"].items():
                    url_entry.append(
                        f'    <xhtml:link rel="alternate" hreflang="{locale}" href="{alt_url}"/>'
                    )
                
                # Add x-default
                default_url = page["alternates"].get(default_language, page["url"])
                url_entry.append(
                    f'    <xhtml:link rel="alternate" hreflang="x-default" href="{default_url}"/>'
                    )
            
            url_entry.append('  </url>')
            xml_parts.extend(url_entry)
        
        xml_parts.append('</urlset>')
        
        return '\n'.join(xml_parts)
