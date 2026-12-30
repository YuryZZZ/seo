import urllib.parse
import concurrent.futures
import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Any, Optional


def _safe_urlparse(value: Any) -> Optional[urllib.parse.ParseResult]:
    """Parse URL safely, rejecting non-strings, control chars, malformed IPv6, and invalid ports."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None
    try:
        parsed = urllib.parse.urlparse(cleaned)
        _ = parsed.port
        return parsed
    except ValueError:
        return None


class LinkAnalyzer:
    """
    Comprehensive SEO Link Analysis module.
    Handles extraction, validation, and health checks for both internal and external links.
    """

    def __init__(self, base_url: str = ""):
        self.base_url = base_url

    def _is_internal(self, url: str, base_url: str) -> bool:
        """Helper to determine if a URL is internal based on the base_url."""
        if not isinstance(url, str) or not isinstance(base_url, str):
            return False
        cleaned_url = url.strip()
        if not cleaned_url or cleaned_url.startswith(('javascript:', 'mailto:', 'tel:', '#')):
            return False

        parsed_base = _safe_urlparse(base_url)
        parsed_url = _safe_urlparse(cleaned_url)
        if parsed_base is None or parsed_url is None:
            return False

        # If it's a relative URL, it's internal
        if not parsed_url.netloc:
            return True

        # If the domain matches, it's internal
        return parsed_url.netloc == parsed_base.netloc

    def extract_internal_links(self, html: str, base_url: str = None) -> List[Dict[str, Any]]:
        """Finds all internal links in the provided HTML."""
        target_base = base_url or self.base_url
        if not target_base:
            raise ValueError("base_url must be provided either in __init__ or as an argument")

        parsed_base = _safe_urlparse(target_base)
        if parsed_base is None:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        links = []
        
        for a_tag in soup.find_all('a', href=True):
            raw_href = a_tag['href']
            if not isinstance(raw_href, str):
                continue
            href = raw_href.strip()
            if self._is_internal(href, target_base):
                try:
                    full_url = urllib.parse.urljoin(target_base, href)
                except ValueError:
                    continue

                # Skip pure anchor links to the same page
                parsed_full = _safe_urlparse(full_url)
                if parsed_full is None:
                    continue
                if parsed_full.path == parsed_base.path and href.startswith('#'):
                    continue
                    
                links.append({
                    'url': full_url,
                    'anchor': a_tag.get_text(strip=True),
                    'rel': a_tag.get('rel', [])
                })
        return links

    def extract_external_links(self, html: str, base_url: str = None) -> List[Dict[str, Any]]:
        """Finds all outbound/external links in the provided HTML."""
        target_base = base_url or self.base_url
        soup = BeautifulSoup(html, 'html.parser')
        links = []
        
        for a_tag in soup.find_all('a', href=True):
            raw_href = a_tag['href']
            if not isinstance(raw_href, str):
                continue
            href = raw_href.strip()
            
            if not href or href.startswith(('javascript:', 'mailto:', 'tel:', '#')):
                continue
            if _safe_urlparse(href) is None:
                continue
                
            if not target_base or not self._is_internal(href, target_base):
                links.append({
                    'url': href,
                    'anchor': a_tag.get_text(strip=True),
                    'rel': a_tag.get('rel', [])
                })
        return links

    def check_link_health(self, urls: List[str]) -> Dict[str, int]:
        """Performs HTTP status checks for a list of URLs concurrently."""
        health_results = {}
        
        def check_url(url):
            try:
                # Use HEAD first for speed, fallback to GET if Method Not Allowed
                response = requests.head(url, allow_redirects=True, timeout=5)
                if response.status_code == 405:
                    response = requests.get(url, stream=True, timeout=5)
                    response.close()
                return url, response.status_code
            except requests.RequestException:
                return url, 0  # 0 indicates connection error, timeout, or invalid URL

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            # Deduplicate URLs
            unique_urls = set(urls)
            futures = {executor.submit(check_url, url): url for url in unique_urls}
            for future in concurrent.futures.as_completed(futures):
                url, status = future.result()
                health_results[url] = status
                
        return health_results

    def analyze_anchor_text(self, links: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyzes anchor text distribution from a list of link dicts."""
        anchor_counts = {}
        empty_anchors = 0
        
        for link in links:
            anchor = link.get('anchor', '').strip().lower()
            if not anchor:
                empty_anchors += 1
            else:
                anchor_counts[anchor] = anchor_counts.get(anchor, 0) + 1
                
        # Sort by frequency descending
        sorted_anchors = dict(sorted(anchor_counts.items(), key=lambda item: item[1], reverse=True))
        
        return {
            'distribution': sorted_anchors,
            'empty_anchor_count': empty_anchors,
            'total_analyzed': len(links)
        }

    def find_broken_links(self, links: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Identifies 404s or unreachable links."""
        urls = [link['url'] for link in links]
        health_status = self.check_link_health(urls)
        
        broken_links = []
        # We need to map back to the original link definitions
        for link in links:
            url = link['url']
            status = health_status.get(url, 0)
            if status >= 400 or status == 0:
                broken_link_info = link.copy()
                broken_link_info['status_code'] = status
                broken_link_info['error'] = 'Unreachable/Timeout' if status == 0 else f'HTTP {status}'
                broken_links.append(broken_link_info)
                
        return broken_links

    def calculate_link_density(self, content: str) -> Dict[str, Any]:
        """Calculates links per word and percentage of text linked."""
        soup = BeautifulSoup(content, 'html.parser')
        text_content = soup.get_text(separator=' ', strip=True)
        words = text_content.split()
        word_count = len(words)
        
        links = soup.find_all('a', href=True)
        link_count = len(links)
        
        link_text_length = sum(len(a.get_text(strip=True).split()) for a in links)
        
        density_percent = (link_text_length / word_count * 100) if word_count > 0 else 0
        links_per_1000 = (link_count / word_count * 1000) if word_count > 0 else 0
        
        return {
            'word_count': word_count,
            'link_count': link_count,
            'linked_words_count': link_text_length,
            'density_percentage': round(density_percent, 2),
            'links_per_1000_words': round(links_per_1000, 2)
        }

    def suggest_internal_links(self, content: str, site_pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Suggests internal linking opportunities based on keywords.
        site_pages format: [{'url': '/about', 'keywords': ['about us', 'company']}]
        """
        soup = BeautifulSoup(content, 'html.parser')
        text = soup.get_text(separator=' ', strip=True).lower()
        
        existing_links = [a['href'] for a in soup.find_all('a', href=True)]
        suggestions = []
        
        for page in site_pages:
            url = page.get('url')
            # Check if url or relative url is already linked
            if url in existing_links or any(url in ex_url for ex_url in existing_links):
                continue
                
            keywords = page.get('keywords', [])
            for keyword in keywords:
                if keyword.lower() in text:
                    suggestions.append({
                        'suggested_url': url,
                        'matched_keyword': keyword,
                        'context': 'Keyword found in content text'
                    })
                    break  # Only suggest the page once even if multiple keywords match
                    
        return suggestions

    def validate_nofollow(self, links: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Checks for rel attributes and counts followed vs nofollowed links."""
        followed = []
        nofollowed = []
        
        for link in links:
            rels = link.get('rel', [])
            if isinstance(rels, str):
                rels = [rels]
                
            if 'nofollow' in rels:
                nofollowed.append(link)
            else:
                followed.append(link)
                
        return {
            'total_links': len(links),
            'followed_count': len(followed),
            'nofollowed_count': len(nofollowed),
            'nofollow_ratio': round(len(nofollowed) / len(links) * 100, 2) if links else 0,
            'followed_links': followed,
            'nofollowed_links': nofollowed
        }

    def get_link_report(self, content: str, site_pages: List[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generates a comprehensive link report for a given HTML content."""
        if not self.base_url:
            raise ValueError("base_url must be provided in __init__ to generate a full report.")
            
        internal_links = self.extract_internal_links(content, self.base_url)
        external_links = self.extract_external_links(content, self.base_url)
        all_links = internal_links + external_links
        
        broken_links = self.find_broken_links(all_links)
        
        report = {
            'summary': {
                'total_links': len(all_links),
                'internal_links_count': len(internal_links),
                'external_links_count': len(external_links),
                'broken_links_count': len(broken_links)
            },
            'internal_links': internal_links,
            'external_links': external_links,
            'broken_links': broken_links,
            'anchor_analysis': self.analyze_anchor_text(all_links),
            'density_analysis': self.calculate_link_density(content),
            'nofollow_analysis': self.validate_nofollow(all_links)
        }
        
        if site_pages:
            report['internal_linking_suggestions'] = self.suggest_internal_links(content, site_pages)
            
        return report
