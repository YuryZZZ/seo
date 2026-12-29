"""Google News Sitemap Generator for SEO/GEO Framework.

Generates Google News compatible sitemaps with proper markup validation.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
from xml.dom import minidom


@dataclass
class NewsArticle:
    """Represents a news article for sitemap generation."""
    url: str
    title: str
    publication_date: datetime
    keywords: List[str] = field(default_factory=list)
    genres: List[str] = field(default_factory=list)
    description: Optional[str] = None
    image_url: Optional[str] = None


class NewsSitemapGenerator:
    """Generates Google News compatible XML sitemaps."""
    
    # Valid Google News genres
    VALID_GENRES = {
        "PressRelease", "Satire", "Blog", "OpEd", "Opinion",
        "UserGenerated", "Interview", "Photo", "Video"
    }
    
    # XML namespaces
    NAMESPACES = {
        "news": "http://www.google.com/schemas/sitemap-news/0.9",
        "xhtml": "http://www.w3.org/1999/xhtml"
    }
    
    def __init__(self) -> None:
        """Initialize the sitemap generator."""
        self.articles: List[NewsArticle] = []
    
    def add_article(self, article: NewsArticle) -> None:
        """Add a news article to the sitemap.
        
        Args:
            article: NewsArticle to add
        """
        self.articles.append(article)
    
    def generate_sitemap(self) -> str:
        """Generate Google News compatible XML sitemap.
        
        Returns:
            XML string formatted according to Google News sitemap specifications
        """
        urlset = ET.Element("urlset")
        urlset.set("xmlns", "http://www.sitemaps.org/schemas/sitemap/0.9")
        urlset.set("xmlns:news", self.NAMESPACES["news"])
        urlset.set("xmlns:image", "http://www.google.com/schemas/sitemap-image/1.1")
        
        for article in self.articles:
            url_elem = ET.SubElement(urlset, "url")
            
            # Loc element (article URL)
            loc = ET.SubElement(url_elem, "loc")
            loc.text = article.url
            
            # News namespace elements
            news_ns = "{" + self.NAMESPACES["news"] + "}"
            
            # Publication element
            publication = ET.SubElement(url_elem, f"{news_ns}publication")
            name = ET.SubElement(publication, f"{news_ns}name")
            name.text = "News Publication"
            language = ET.SubElement(publication, f"{news_ns}language")
            language.text = "en"
            
            # Publication date
            pub_date = ET.SubElement(url_elem, f"{news_ns}publication_date")
            pub_date.text = self._format_date(article.publication_date)
            
            # Title
            title_elem = ET.SubElement(url_elem, f"{news_ns}title")
            title_elem.text = article.title
            
            # Genres (optional)
            if article.genres:
                valid_genres = [g for g in article.genres if g in self.VALID_GENRES]
                if valid_genres:
                    genres_elem = ET.SubElement(url_elem, f"{news_ns}genres")
                    genres_elem.text = ", ".join(valid_genres)
            
            # Keywords (optional)
            if article.keywords:
                keywords_elem = ET.SubElement(url_elem, f"{news_ns}keywords")
                keywords_elem.text = ", ".join(article.keywords[:10])  # Max 10 keywords
            
            # Image (optional)
            if article.image_url:
                image_ns = "{http://www.google.com/schemas/sitemap-image/1.1}"
                image_elem = ET.SubElement(url_elem, f"{image_ns}image")
                image_loc = ET.SubElement(image_elem, f"{image_ns}loc")
                image_loc.text = article.image_url
        
        # Convert to string with pretty printing
        rough_string = ET.tostring(urlset, encoding="unicode")
        reparsed = minidom.parseString(rough_string)
        pretty_xml = reparsed.toprettyxml(indent="  ")
        
        # Remove empty lines
        lines = [line for line in pretty_xml.split("\n") if line.strip()]
        return "\n".join(lines)
    
    def validate_news_markup(self, xml: str) -> List[str]:
        """Validate Google News sitemap markup.
        
        Args:
            xml: XML string to validate
            
        Returns:
            List of validation errors (empty if valid)
        """
        errors = []
        
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as e:
            errors.append(f"XML Parse Error: {e}")
            return errors
        
        # Check root element
        if root.tag != "urlset":
            errors.append("Root element must be 'urlset'")
        
        # Check namespace
        ns_attr = root.get("xmlns:news")
        if not ns_attr or "sitemap-news" not in ns_attr:
            errors.append("Missing or invalid news namespace")
        
        # Validate each URL entry
        news_ns = "{http://www.google.com/schemas/sitemap-news/0.9}"
        for i, url in enumerate(root.findall("url")):
            # Check required news elements
            publication = url.find(f"{news_ns}publication")
            if publication is None:
                errors.append(f"URL {i+1}: Missing publication element")
            else:
                if publication.find(f"{news_ns}name") is None:
                    errors.append(f"URL {i+1}: Missing publication name")
                if publication.find(f"{news_ns}language") is None:
                    errors.append(f"URL {i+1}: Missing publication language")
            
            if url.find(f"{news_ns}publication_date") is None:
                errors.append(f"URL {i+1}: Missing publication_date")
            
            if url.find(f"{news_ns}title") is None:
                errors.append(f"URL {i+1}: Missing title")
            else:
                title_text = url.find(f"{news_ns}title").text
                if title_text and len(title_text) > 110:
                    errors.append(f"URL {i+1}: Title exceeds 110 characters")
        
        return errors
    
    def _format_date(self, dt: datetime) -> str:
        """Format datetime to Google News specification (ISO 8601).
        
        Args:
            dt: datetime to format
            
        Returns:
            ISO 8601 formatted date string
        """
        return dt.strftime("%Y-%m-%dT%H:%M:%S%z")
    
    def save_sitemap(self, filepath: str) -> None:
        """Save sitemap to file.
        
        Args:
            filepath: Path to save the XML file
        """
        xml_content = self.generate_sitemap()
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(xml_content)
