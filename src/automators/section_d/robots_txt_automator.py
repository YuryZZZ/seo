"""
Robots.txt Automator (D1)
Parses robots.txt files and extracts directives for SEO analysis.
Uses only free tools: urllib, re
"""

import re
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from urllib.parse import urlparse
import urllib.request
import urllib.error


@dataclass
class RobotsDirective:
    """Represents a single robots.txt directive."""
    user_agent: str
    directive_type: str  # allow, disallow, crawl_delay, sitemap
    value: str
    line_number: int


@dataclass
class RobotsAnalysisResult:
    """Result of robots.txt analysis."""
    url: str
    directives: List[RobotsDirective] = field(default_factory=list)
    sitemaps: List[str] = field(default_factory=list)
    allowed_paths: List[str] = field(default_factory=list)
    disallowed_paths: List[str] = field(default_factory=list)
    crawl_delays: Dict[str, int] = field(default_factory=dict)
    has_errors: bool = False
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)


class RobotsTxtAutomator:
    """
    D1: Robots.txt Parser and Analyzer
    
    Parses robots.txt files and extracts:
    - User-agent directives
    - Allow/Disallow rules
    - Sitemap references
    - Crawl-delay settings
    
    Free tools only: urllib, re
    """
    
    # Common bots to check for
    IMPORTANT_BOTS = [
        'Googlebot',
        'Googlebot-News',
        'Googlebot-Image',
        'Bingbot',
        'Slurp',
        'DuckDuckBot',
        'Baiduspider',
        'YandexBot',
        'facebookexternalhit',
        'Twitterbot',
        'LinkedInBot',
        'Applebot',
        '*'
    ]
    
    def __init__(self, timeout: int = 30):
        """Initialize the automator."""
        self.timeout = timeout
    
    def analyze(self, content: str, url: Optional[str] = None) -> RobotsAnalysisResult:
        """
        Analyze robots.txt content.
        
        Args:
            content: Raw robots.txt content
            url: Optional URL for context
            
        Returns:
            RobotsAnalysisResult with parsed directives and recommendations
        """
        result = RobotsAnalysisResult(url=url or 'unknown')
        
        if not content or not content.strip():
            result.has_errors = True
            result.errors.append('Empty robots.txt content')
            result.recommendations.append('Add a robots.txt file with at least basic directives')
            return result
        
        lines = content.split('\n')
        current_user_agent = '*'
        line_num = 0
        
        for line in lines:
            line_num += 1
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('#'):
                continue
            
            # Parse directive
            parsed = self._parse_line(line, line_num)
            if parsed:
                # Track user-agent changes
                if parsed.directive_type == 'user_agent':
                    current_user_agent = parsed.value
                else:
                    parsed.user_agent = current_user_agent
                    result.directives.append(parsed)
                    
                    # Categorize
                    self._categorize_directive(parsed, result)
        
        # Generate recommendations
        self._generate_recommendations(result)
        
        return result
    
    @staticmethod
    def _safe_urlparse(url: Any):
        if not isinstance(url, str):
            return None
        cleaned = url.strip()
        if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return None
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
            return parsed
        except ValueError:
            return None

    def fetch_and_analyze(self, base_url: str) -> RobotsAnalysisResult:
        """
        Fetch robots.txt from URL and analyze it.
        
        Args:
            base_url: Base URL to fetch robots.txt from
            
        Returns:
            RobotsAnalysisResult with analysis
        """
        parsed = self._safe_urlparse(base_url)
        if parsed is None or parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname:
            result = RobotsAnalysisResult(url=str(base_url or ''))
            result.has_errors = True
            result.errors.append(f'Invalid base URL: {base_url!r}')
            return result
        robots_url = f"{parsed.scheme.lower()}://{parsed.netloc}/robots.txt"
        
        try:
            req = urllib.request.Request(
                robots_url,
                headers={'User-Agent': 'SEO-Robots-Checker/1.0'}
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                content = response.read().decode('utf-8', errors='ignore')
                return self.analyze(content, robots_url)
        except urllib.error.HTTPError as e:
            result = RobotsAnalysisResult(url=robots_url)
            if e.code == 404:
                result.warnings.append('No robots.txt file found (404)')
                result.recommendations.append('Create a robots.txt file to control crawler access')
            else:
                result.has_errors = True
                result.errors.append(f'HTTP error {e.code}: {e.reason}')
            return result
        except urllib.error.URLError as e:
            result = RobotsAnalysisResult(url=robots_url)
            result.has_errors = True
            result.errors.append(f'URL error: {e.reason}')
            return result
        except Exception as e:
            result = RobotsAnalysisResult(url=robots_url)
            result.has_errors = True
            result.errors.append(f'Error fetching robots.txt: {str(e)}')
            return result
    
    def _parse_line(self, line: str, line_num: int) -> Optional[RobotsDirective]:
        """Parse a single robots.txt line."""
        # Match "key: value" pattern
        match = re.match(r'^([^:]+):\s*(.*)$', line, re.IGNORECASE)
        if not match:
            return None
        
        key = match.group(1).strip().lower()
        value = match.group(2).strip()
        
        directive_map = {
            'user-agent': 'user_agent',
            'useragent': 'user_agent',
            'allow': 'allow',
            'disallow': 'disallow',
            'sitemap': 'sitemap',
            'crawl-delay': 'crawl_delay',
            'crawldelay': 'crawl_delay',
            'request-rate': 'request_rate',
            'visit-time': 'visit_time',
            'host': 'host'
        }
        
        directive_type = directive_map.get(key)
        if directive_type:
            return RobotsDirective(
                user_agent='*',
                directive_type=directive_type,
                value=value,
                line_number=line_num
            )
        return None
    
    def _categorize_directive(self, directive: RobotsDirective, result: RobotsAnalysisResult):
        """Categorize directive into result lists."""
        if directive.directive_type == 'allow':
            result.allowed_paths.append(directive.value)
        elif directive.directive_type == 'disallow':
            result.disallowed_paths.append(directive.value)
        elif directive.directive_type == 'sitemap':
            result.sitemaps.append(directive.value)
        elif directive.directive_type == 'crawl_delay':
            try:
                delay = int(directive.value)
                result.crawl_delays[directive.user_agent] = delay
            except ValueError:
                result.warnings.append(f'Invalid crawl-delay value at line {directive.line_number}')
    
    def _generate_recommendations(self, result: RobotsAnalysisResult):
        """Generate SEO recommendations based on analysis."""
        # Check for sitemap reference
        if not result.sitemaps:
            result.recommendations.append('Add a Sitemap directive to help search engines discover your sitemap')
        
        # Check for overly broad disallow
        if '/' in result.disallowed_paths:
            result.warnings.append('Entire site is disallowed - this blocks all crawlers')
        
        # Check for missing important bot rules
        has_wildcard = any(d.user_agent == '*' for d in result.directives)
        if not has_wildcard and result.directives:
            result.recommendations.append('Add wildcard (*) User-agent rules as a fallback')
        
        # Check crawl delays
        if result.crawl_delays:
            for agent, delay in result.crawl_delays.items():
                if delay > 10:
                    result.warnings.append(f'Crawl delay of {delay}s for {agent} may significantly slow indexing')
    
    def is_allowed(self, path: str, user_agent: str, result: RobotsAnalysisResult) -> bool:
        """
        Check if a path is allowed for a specific user agent.
        
        Args:
            path: URL path to check
            user_agent: User agent string
            result: Analysis result to check against
            
        Returns:
            True if path is allowed, False if disallowed
        """
        # Normalize path
        if not path.startswith('/'):
            path = '/' + path
        
        # Check specific user agent first, then wildcard
        for agent in [user_agent, '*']:
            for directive in result.directives:
                if directive.user_agent != agent:
                    continue
                
                pattern = directive.value
                if not pattern:
                    continue
                
                # Simple pattern matching
                if self._path_matches(path, pattern):
                    if directive.directive_type == 'allow':
                        return True
                    elif directive.directive_type == 'disallow':
                        return False
        
        return True  # Default to allowed
    
    def _path_matches(self, path: str, pattern: str) -> bool:
        """Check if path matches robots.txt pattern."""
        # Convert robots.txt pattern to regex
        regex_pattern = pattern.replace('*', '.*').replace('?', '.')
        if not regex_pattern.endswith('$') and not regex_pattern.endswith('.*'):
            regex_pattern += '.*'
        regex_pattern = '^' + regex_pattern
        
        try:
            return bool(re.match(regex_pattern, path, re.IGNORECASE))
        except re.error:
            return path.startswith(pattern.rstrip('*'))
