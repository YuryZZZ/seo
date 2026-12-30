"""
Technical SEO Analyzer Module
Provides comprehensive technical SEO analysis capabilities.
"""
import requests
from bs4 import BeautifulSoup
import json
from urllib.parse import urlparse, urljoin
import time
import re
from typing import Dict, Any, List

class TechnicalSEOAnalyzer:
    """
    Analyzes technical SEO aspects of a given web page.
    """
    def __init__(self, user_agent: str = "TechnicalSEOAnalyzer/1.0"):
        self.user_agent = user_agent
        self.headers = {"User-Agent": self.user_agent}

    def crawl_page(self, url: str) -> Dict[str, Any]:
        """Fetches the HTML content of a given URL."""
        try:
            start_time = time.time()
            response = requests.get(url, headers=self.headers, timeout=10)
            load_time = time.time() - start_time
            
            return {
                "url": url,
                "status_code": response.status_code,
                "html": response.text,
                "load_time": load_time,
                "headers": dict(response.headers),
                "history": response.history
            }
        except requests.exceptions.RequestException as e:
            return {"error": str(e), "url": url}

    def analyze_title_tag(self, html: str) -> Dict[str, Any]:
        """Analyzes the <title> tag for existence, length, and issues."""
        soup = BeautifulSoup(html, 'html.parser')
        title_tag = soup.find('title')
        
        if not title_tag or not title_tag.string:
            return {"exists": False, "content": None, "length": 0, "issues": ["Missing or empty <title> tag"]}
            
        title = title_tag.string.strip()
        length = len(title)
        issues = []
        
        if length < 30:
            issues.append("Title is too short (< 30 characters)")
        elif length > 60:
            issues.append("Title is too long (> 60 characters)")
            
        return {
            "exists": True,
            "content": title,
            "length": length,
            "issues": issues,
            "is_optimal": len(issues) == 0
        }

    def analyze_meta_description(self, html: str) -> Dict[str, Any]:
        """Analyzes the meta description tag for existence, length, and issues."""
        soup = BeautifulSoup(html, 'html.parser')
        meta_desc = soup.find('meta', attrs={'name': re.compile(r'^description$', re.I)})
        
        if not meta_desc or not meta_desc.get('content'):
            return {"exists": False, "content": None, "length": 0, "issues": ["Missing meta description"]}
            
        description = meta_desc.get('content').strip()
        length = len(description)
        issues = []
        
        if length < 50:
            issues.append("Meta description is too short (< 50 characters)")
        elif length > 160:
            issues.append("Meta description is too long (> 160 characters)")
            
        return {
            "exists": True,
            "content": description,
            "length": length,
            "issues": issues,
            "is_optimal": len(issues) == 0
        }

    def analyze_heading_structure(self, html: str) -> Dict[str, Any]:
        """Analyzes H1-H6 tags for proper structure and hierarchy."""
        soup = BeautifulSoup(html, 'html.parser')
        headings = {
            "h1": [h.get_text(strip=True) for h in soup.find_all('h1')],
            "h2": [h.get_text(strip=True) for h in soup.find_all('h2')],
            "h3": [h.get_text(strip=True) for h in soup.find_all('h3')],
            "h4": [h.get_text(strip=True) for h in soup.find_all('h4')],
            "h5": [h.get_text(strip=True) for h in soup.find_all('h5')],
            "h6": [h.get_text(strip=True) for h in soup.find_all('h6')]
        }
        
        issues = []
        if len(headings["h1"]) == 0:
            issues.append("Missing H1 heading")
        elif len(headings["h1"]) > 1:
            issues.append(f"Multiple H1 headings found ({len(headings['h1'])}). Ideally there should be only one.")
            
        return {
            "counts": {k: len(v) for k, v in headings.items()},
            "h1_content": headings["h1"],
            "issues": issues
        }

    def analyze_images(self, html: str) -> Dict[str, Any]:
        """Analyzes images for alt text and optimization signals."""
        soup = BeautifulSoup(html, 'html.parser')
        images = soup.find_all('img')
        
        total_images = len(images)
        missing_alt = []
        
        for img in images:
            alt = img.get('alt')
            if alt is None or str(alt).strip() == "":
                src = img.get('src') or img.get('data-src') or "unknown"
                missing_alt.append(src)
                
        issues = []
        if missing_alt:
            issues.append(f"{len(missing_alt)} out of {total_images} images are missing alt attributes")
            
        return {
            "total_images": total_images,
            "missing_alt_count": len(missing_alt),
            "missing_alt_urls": missing_alt,
            "issues": issues
        }

    @staticmethod
    def _safe_urlparse(value: Any):
        """Parse URL safely, rejecting non-strings, control chars, malformed IPv6, and bad ports."""
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return None
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
            return parsed
        except ValueError:
            return None

    def analyze_links(self, html: str, base_url: str = None) -> Dict[str, Any]:
        """Analyzes internal and external links."""
        soup = BeautifulSoup(html, 'html.parser')
        links = soup.find_all('a', href=True)
        
        internal = []
        external = []
        empty_anchor = []
        
        parsed_base = self._safe_urlparse(base_url) if base_url else None
        base_domain = parsed_base.netloc if parsed_base else ""
        
        for a in links:
            href = a.get('href')
            anchor_text = a.get_text(strip=True)
            
            if not anchor_text and not a.find('img'):
                empty_anchor.append(href)
                
            parsed_href = self._safe_urlparse(href)
            if parsed_href is None:
                continue
            
            # Simple heuristic for internal vs external
            if not parsed_href.netloc or parsed_href.netloc == base_domain:
                internal.append(href)
            elif isinstance(href, str) and href.strip().startswith('http'):
                external.append(href)
                
        return {
            "total_links": len(links),
            "internal_count": len(internal),
            "external_count": len(external),
            "empty_anchor_count": len(empty_anchor),
            "empty_anchor_urls": empty_anchor,
            "issues": [f"{len(empty_anchor)} links have empty anchor text"] if empty_anchor else []
        }

    def analyze_schema(self, html: str) -> Dict[str, Any]:
        """Analyzes JSON-LD structured data."""
        soup = BeautifulSoup(html, 'html.parser')
        scripts = soup.find_all('script', type='application/ld+json')
        
        schemas = []
        issues = []
        
        for script in scripts:
            try:
                data = json.loads(script.string if script.string else "")
                schemas.append(data)
            except json.JSONDecodeError:
                issues.append("Invalid JSON-LD syntax found")
                
        types_found = []
        for schema in schemas:
            if isinstance(schema, dict) and '@type' in schema:
                types_found.append(schema['@type'])
            elif isinstance(schema, list):
                for item in schema:
                    if isinstance(item, dict) and '@type' in item:
                        types_found.append(item['@type'])
                        
        return {
            "exists": len(schemas) > 0,
            "count": len(schemas),
            "types_found": types_found,
            "issues": issues
        }

    def analyze_canonical(self, html: str) -> Dict[str, Any]:
        """Analyzes canonical tags."""
        soup = BeautifulSoup(html, 'html.parser')
        canonicals = soup.find_all('link', rel='canonical')
        
        if not canonicals:
            return {"exists": False, "url": None, "issues": ["Missing canonical tag"]}
            
        if len(canonicals) > 1:
            return {"exists": True, "url": canonicals[0].get('href'), "issues": ["Multiple canonical tags found"]}
            
        return {
            "exists": True,
            "url": canonicals[0].get('href'),
            "issues": []
        }

    def analyze_robots_directives(self, html: str) -> Dict[str, Any]:
        """Analyzes meta robots directives."""
        soup = BeautifulSoup(html, 'html.parser')
        robots = soup.find_all('meta', attrs={'name': re.compile(r'^robots$', re.I)})
        
        directives = []
        for tag in robots:
            content = tag.get('content')
            if content:
                directives.extend([d.strip().lower() for d in content.split(',')])
                
        directives = list(set(directives))
        
        return {
            "exists": len(robots) > 0,
            "directives": directives,
            "is_indexable": "noindex" not in directives,
            "is_followable": "nofollow" not in directives
        }

    def analyze_page_speed(self, url: str) -> Dict[str, Any]:
        """Mock analyzer for page speed (Core Web Vitals)."""
        return {
            "status": "mocked",
            "message": "To get real Core Web Vitals, integrate with Google PageSpeed Insights API.",
            "metrics": {
                "lcp": None,
                "fid": None,
                "cls": None
            }
        }

    def analyze_mobile_friendly(self, url: str) -> Dict[str, Any]:
        """Mock analyzer for mobile friendliness."""
        return {
            "status": "mocked",
            "message": "Use Google's Mobile-Friendly Test API for accurate results.",
            "viewport_configured": True # Needs real check in HTML
        }

    def analyze_https(self, url: str) -> Dict[str, Any]:
        """Analyzes if the URL uses HTTPS."""
        parsed = self._safe_urlparse(url)
        is_https = bool(parsed and parsed.scheme == 'https')
        
        issues = []
        if not is_https:
            issues.append("URL does not use HTTPS, which is a ranking signal.")
            
        return {
            "is_https": is_https,
            "issues": issues
        }

    def analyze_xml_sitemap(self, url: str) -> Dict[str, Any]:
        """Checks for common sitemap locations."""
        parsed = self._safe_urlparse(url)
        if not parsed or not parsed.scheme or not parsed.netloc:
            return {"found": False, "urls": []}
        base = f"{parsed.scheme}://{parsed.netloc}"
        
        common_paths = ['/sitemap.xml', '/sitemap_index.xml']
        found = []
        
        try:
            for path in common_paths:
                sitemap_url = base + path
                resp = requests.head(sitemap_url, headers=self.headers, timeout=5)
                if resp.status_code == 200:
                    found.append(sitemap_url)
        except:
            pass
            
        return {
            "found": len(found) > 0,
            "urls": found
        }

    def analyze_robots_txt(self, url: str) -> Dict[str, Any]:
        """Analyzes robots.txt existence and extracts sitemaps."""
        parsed = self._safe_urlparse(url)
        if not parsed or not parsed.scheme or not parsed.netloc:
            return {"exists": False, "error": "Invalid URL"}
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        
        try:
            resp = requests.get(robots_url, headers=self.headers, timeout=5)
            exists = resp.status_code == 200
            content = resp.text if exists else None
            
            sitemaps = []
            if exists and content:
                for line in content.split('\n'):
                    if line.lower().startswith('sitemap:'):
                        sitemaps.append(line.split(':', 1)[1].strip())
                        
            return {
                "exists": exists,
                "url": robots_url,
                "sitemaps_declared": sitemaps,
                "status_code": resp.status_code
            }
        except:
            return {"exists": False, "error": "Could not fetch robots.txt"}

    def analyze_hreflang(self, html: str) -> Dict[str, Any]:
        """Analyzes hreflang tags for internationalization."""
        soup = BeautifulSoup(html, 'html.parser')
        hreflangs = soup.find_all('link', rel='alternate', hreflang=True)
        
        langs = []
        for tag in hreflangs:
            langs.append({
                "lang": tag.get('hreflang'),
                "url": tag.get('href')
            })
            
        return {
            "exists": len(langs) > 0,
            "count": len(langs),
            "mappings": langs
        }

    def analyze_404s(self, url: str) -> Dict[str, Any]:
        """Simulates checking for broken links."""
        return {
            "status": "mocked",
            "message": "Checking all links requires crawling the site. Use a dedicated crawler."
        }

    def analyze_redirects(self, url: str) -> Dict[str, Any]:
        """Analyzes redirect chains."""
        try:
            resp = requests.get(url, headers=self.headers, timeout=10)
            chain = []
            
            if resp.history:
                for r in resp.history:
                    chain.append({
                        "url": r.url,
                        "status_code": r.status_code
                    })
                    
            chain.append({
                "url": resp.url,
                "status_code": resp.status_code
            })
            
            issues = []
            if len(resp.history) > 1:
                issues.append(f"Redirect chain found ({len(resp.history)} redirects)")
                
            return {
                "has_redirects": len(resp.history) > 0,
                "chain": chain,
                "issues": issues
            }
        except Exception as e:
            return {"error": str(e)}

    def get_technical_seo_report(self, url: str) -> Dict[str, Any]:
        """Generates a comprehensive technical SEO report."""
        report = {
            "url": url,
            "timestamp": time.time(),
            "status": "success",
            "data": {}
        }
        
        # Crawl the page
        crawl_result = self.crawl_page(url)
        
        if "error" in crawl_result:
            report["status"] = "error"
            report["error"] = crawl_result["error"]
            return report
            
        html = crawl_result.get("html", "")
        
        # Populate report data
        report["data"]["basic_info"] = {
            "status_code": crawl_result.get("status_code"),
            "load_time": crawl_result.get("load_time")
        }
        
        report["data"]["https"] = self.analyze_https(url)
        report["data"]["title"] = self.analyze_title_tag(html)
        report["data"]["meta_description"] = self.analyze_meta_description(html)
        report["data"]["headings"] = self.analyze_heading_structure(html)
        report["data"]["images"] = self.analyze_images(html)
        report["data"]["links"] = self.analyze_links(html, url)
        report["data"]["schema"] = self.analyze_schema(html)
        report["data"]["canonical"] = self.analyze_canonical(html)
        report["data"]["robots_directives"] = self.analyze_robots_directives(html)
        report["data"]["hreflang"] = self.analyze_hreflang(html)
        report["data"]["redirects"] = self.analyze_redirects(url)
        report["data"]["robots_txt"] = self.analyze_robots_txt(url)
        report["data"]["xml_sitemap"] = self.analyze_xml_sitemap(url)
        report["data"]["page_speed"] = self.analyze_page_speed(url)
        report["data"]["mobile_friendly"] = self.analyze_mobile_friendly(url)
        report["data"]["404s"] = self.analyze_404s(url)
        
        return report
