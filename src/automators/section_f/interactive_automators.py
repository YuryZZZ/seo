"""
Interactive Media Automators (Section F)
F21-F24: Interactive content URL validation, type detection, engagement tracking, and testimonials.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List
from datetime import datetime

from ..base_automator import BaseAutomator, AutomatorResult


@dataclass
class InteractiveURLAutomator(BaseAutomator):
    """Validates interactive content URLs (F21)."""
    field_id: str = "F21"
    description: str = "Validates interactive content URLs"
    automation_level: str = "automated"
    requires_api: bool = False
    
    def run(self, url: str, content_type: Optional[str] = None) -> AutomatorResult:
        """Validate embed URLs for calculators, quizzes, tools."""
        errors = []
        warnings = []
        security_notes = []
        embed_code = ""
        
        if not url:
            errors.append("URL is required")
            return AutomatorResult(success=False, errors=errors)
        
        # Check HTTPS
        is_https = url.startswith("https://")
        if not is_https:
            if url.startswith("http://"):
                warnings.append("URL uses HTTP instead of HTTPS")
                security_notes.append("Upgrade to HTTPS for secure embedding")
            else:
                errors.append("Invalid URL format")
                return AutomatorResult(success=False, errors=errors)
        
        # Check iframe compatibility indicators
        iframe_compatible = True
        
        # Known platforms with embed restrictions
        blocked_domains = ["facebook.com", "instagram.com", "twitter.com", "x.com"]
        domain = re.sub(r'^https?://([^/]+).*', r'\1', url.lower())
        
        for blocked in blocked_domains:
            if blocked in domain:
                iframe_compatible = False
                warnings.append(f"{blocked} content may have embedding restrictions")
                security_notes.append("Check platform's embed policy and CSP headers")
        
        # Generate embed code
        if iframe_compatible:
            embed_code = f'''<iframe src="{url}" width="100%" height="600" frameborder="0" allowfullscreen loading="lazy" sandbox="allow-scripts allow-same-origin"></iframe>'''
            security_notes.append("Sandbox attribute limits script execution")
            security_notes.append("loading=lazy improves page performance")
        else:
            embed_code = f'''<a href="{url}" target="_blank" rel="noopener noreferrer">View Interactive Content</a>'''
            security_notes.append("Link-based fallback due to embed restrictions")
        
        # Validate content type if provided
        valid_types = ["calculator", "quiz", "poll", "game", "tool", "map", "timeline", "configurator", "survey"]
        if content_type and content_type.lower() not in valid_types:
            warnings.append(f"Unrecognized content type: {content_type}")
        
        return AutomatorResult(
            success=len(errors) == 0,
            data={
                "is_valid": len(errors) == 0,
                "embed_code": embed_code,
                "security_notes": security_notes,
                "supports_https": is_https,
                "iframe_compatible": iframe_compatible
            },
            errors=errors,
            warnings=warnings
        )


@dataclass
class InteractiveTypeAutomator(BaseAutomator):
    """Detects and categorizes interactive content type (F22)."""
    field_id: str = "F22"
    description: str = "Detects and categorizes interactive content type"
    automation_level: str = "automated"
    requires_api: bool = False
    
    # Content type patterns for detection
    TYPE_PATTERNS: Dict[str, List[str]] = field(default_factory=lambda: {
        "calculator": ["calculate", "calculator", "compute", "estimate", "mortgage", "loan", "roi"],
        "quiz": ["quiz", "test", "assessment", "personality", "trivia", "knowledge check"],
        "poll": ["poll", "vote", "survey", "opinion", "feedback", "rating"],
        "game": ["game", "play", "interactive demo", "simulation", "puzzle"],
        "tool": ["tool", "generator", "builder", "creator", "planner", "checker", "analyzer"],
        "map": ["map", "locator", "finder", "directions", "geographic", "store locator"],
        "timeline": ["timeline", "history", "chronology", "journey", "progression"],
        "configurator": ["configurator", "customize", "build your own", "product config", "visualizer"]
    })
    
    SCHEMA_MAPPING: Dict[str, str] = field(default_factory=lambda: {
        "calculator": "SoftwareApplication",
        "quiz": "Quiz",
        "poll": "Survey",
        "game": "VideoGame",
        "tool": "SoftwareApplication",
        "map": "Map",
        "timeline": "EventSeries",
        "configurator": "SoftwareApplication",
        "survey": "Survey"
    })
    
    def run(self, url: str, content_preview: Optional[str] = None) -> AutomatorResult:
        """Detect content type and suggest schema.org type."""
        detected_types = []
        scores = {}
        
        # Analyze URL
        url_lower = url.lower()
        
        # Analyze content preview if provided
        preview_text = (content_preview or "").lower()
        combined_text = f"{url_lower} {preview_text}"
        
        # Score each content type
        for content_type, patterns in self.TYPE_PATTERNS.items():
            score = 0
            for pattern in patterns:
                if pattern in combined_text:
                    score += 1
            
            # Boost score for URL path matches
            path_match = re.search(r'/([^/]+)/?$', url_lower)
            if path_match:
                path_segment = path_match.group(1).replace('-', ' ').replace('_', ' ')
                for pattern in patterns:
                    if pattern in path_segment:
                        score += 2
            
            if score > 0:
                scores[content_type] = score
                detected_types.append((content_type, score))
        
        # Sort by score descending
        detected_types.sort(key=lambda x: x[1], reverse=True)
        
        # Determine primary type
        primary_type = detected_types[0][0] if detected_types else "tool"
        confidence = "high" if detected_types and detected_types[0][1] >= 3 else \
                     "medium" if detected_types and detected_types[0][1] >= 1 else "low"
        
        # Map to schema.org type
        schema_type = self.SCHEMA_MAPPING.get(primary_type, "SoftwareApplication")
        
        # Calculate engagement potential
        engagement_scores = {
            "game": "very_high",
            "quiz": "very_high",
            "configurator": "high",
            "calculator": "high",
            "tool": "medium",
            "poll": "medium",
            "survey": "medium",
            "map": "medium",
            "timeline": "low"
        }
        engagement_potential = engagement_scores.get(primary_type, "medium")
        
        # Suggest alternatives if confidence is low
        alternatives = [t[0] for t in detected_types[1:3]] if len(detected_types) > 1 else []
        
        return AutomatorResult(
            success=True,
            data={
                "content_type": primary_type,
                "schema_type": schema_type,
                "engagement_potential": engagement_potential,
                "detection_confidence": confidence,
                "score_breakdown": scores,
                "alternatives": alternatives
            }
        )


@dataclass
class EngagementMetricsAutomator(BaseAutomator):
    """Tracks and analyzes engagement metrics for interactive content (F23)."""
    field_id: str = "F23"
    description: str = "Tracks and analyzes engagement metrics for interactive content"
    automation_level: str = "semi_automated"
    requires_api: bool = False
    
    def run(self, content_id: str, metrics_data: Optional[Dict[str, Any]] = None) -> AutomatorResult:
        """Analyze completion rate, time spent, interactions, shares."""
        metrics = metrics_data or {}
        recommendations = []
        
        # Extract metrics with defaults
        completion_rate = metrics.get("completion_rate", 0)
        time_spent_seconds = metrics.get("time_spent_seconds", 0)
        interactions = metrics.get("interactions", 0)
        shares = metrics.get("shares", 0)
        starts = metrics.get("starts", 0)
        completions = metrics.get("completions", 0)
        
        # Calculate derived metrics
        if starts > 0:
            calculated_completion = (completions / starts) * 100
        else:
            calculated_completion = completion_rate
        
        # Calculate engagement score (0-100)
        score_components = []
        
        # Completion rate contribution (max 40 points)
        completion_score = min(calculated_completion * 0.4, 40)
        score_components.append(("completion", completion_score))
        
        # Time spent contribution (max 30 points)
        # Ideal: 2-5 minutes (120-300 seconds)
        if 120 <= time_spent_seconds <= 300:
            time_score = 30
        elif time_spent_seconds > 300:
            time_score = 25  # Diminishing returns for very long times
        elif time_spent_seconds > 60:
            time_score = (time_spent_seconds / 120) * 30
        else:
            time_score = min(time_spent_seconds / 60 * 15, 15)
        score_components.append(("time_spent", time_score))
        
        # Interaction depth contribution (max 20 points)
        interaction_score = min(interactions * 2, 20)
        score_components.append(("interactions", interaction_score))
        
        # Virality contribution (max 10 points)
        virality_score = min(shares * 5, 10)
        score_components.append(("virality", virality_score))
        
        engagement_score = int(sum(s[1] for s in score_components))
        
        # Generate recommendations
        if calculated_completion < 30:
            recommendations.append("Completion rate is low - simplify user flow or reduce steps")
        elif calculated_completion < 60:
            recommendations.append("Consider adding progress indicators to improve completion")
        
        if time_spent_seconds < 60:
            recommendations.append("Content may be too simple - add depth or complexity")
        elif time_spent_seconds > 600:
            recommendations.append("Long engagement time - consider breaking into multiple interactions")
        
        if interactions < 3:
            recommendations.append("Add more interactive elements to increase engagement depth")
        
        if shares == 0 and calculated_completion > 50:
            recommendations.append("High completion but no shares - add share prompts at completion")
        
        # Categorize performance
        if engagement_score >= 80:
            performance = "excellent"
        elif engagement_score >= 60:
            performance = "good"
        elif engagement_score >= 40:
            performance = "average"
        else:
            performance = "needs_improvement"
        
        metrics_summary = {
            "completion_rate_percent": round(calculated_completion, 1),
            "time_spent_minutes": round(time_spent_seconds / 60, 1),
            "total_interactions": interactions,
            "total_shares": shares,
            "starts": starts,
            "completions": completions,
            "score_components": {k: round(v, 1) for k, v in score_components}
        }
        
        return AutomatorResult(
            success=True,
            data={
                "engagement_score": engagement_score,
                "performance_rating": performance,
                "metrics_summary": metrics_summary,
                "recommendations": recommendations
            }
        )


@dataclass
class TestimonialsAutomator(BaseAutomator):
    """Formats and optimizes testimonials for rich snippets (F24)."""
    field_id: str = "F24"
    description: str = "Formats and optimizes testimonials for rich snippets"
    automation_level: str = "semi_automated"
    requires_api: bool = False
    
    def run(self, testimonial_data: Dict[str, Any]) -> AutomatorResult:
        """Format testimonials with author, role, company, date and generate schema markup."""
        # Extract testimonial fields
        quote = testimonial_data.get("quote", "").strip()
        author = testimonial_data.get("author", "").strip()
        role = testimonial_data.get("role", "").strip()
        company = testimonial_data.get("company", "").strip()
        date_str = testimonial_data.get("date", "")
        rating = testimonial_data.get("rating")
        avatar_url = testimonial_data.get("avatar_url", "")
        
        errors = []
        warnings = []
        
        if not quote:
            errors.append("Quote is required")
        if not author:
            errors.append("Author name is required")
        
        if len(errors) > 0:
            return AutomatorResult(success=False, errors=errors)
        
        # Validate rating
        if rating is not None:
            try:
                rating_val = float(rating)
                if not (1 <= rating_val <= 5):
                    warnings.append("Rating should be between 1 and 5")
                    rating = max(1, min(5, rating_val))
            except (TypeError, ValueError):
                warnings.append("Invalid rating value - using default")
                rating = None
        
        # Format testimonial text
        formatted_parts = [f'"{quote}"']
        attribution_parts = [f"— {author}"]
        
        if role:
            attribution_parts.append(f", {role}")
        if company:
            if role:
                attribution_parts.append(f" at {company}")
            else:
                attribution_parts.append(f", {company}")
        
        formatted_testimonial = "".join(formatted_parts) + "\n" + "".join(attribution_parts)
        
        # Calculate word count
        word_count = len(quote.split())
        
        if word_count < 10:
            warnings.append("Testimonial is very short - consider a longer quote")
        elif word_count > 100:
            warnings.append("Testimonial is quite long - consider trimming for impact")
        
        # Generate schema.org Review markup
        schema_markup = {
            "@context": "https://schema.org",
            "@type": "Review",
            "reviewBody": quote,
            "author": {
                "@type": "Person",
                "name": author
            }
        }
        
        if role:
            schema_markup["author"]["jobTitle"] = role
        if company:
            schema_markup["author"]["worksFor"] = {
                "@type": "Organization",
                "name": company
            }
        
        # Parse and format date
        if date_str:
            try:
                # Try common date formats
                for fmt in ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%B %d, %Y"]:
                    try:
                        parsed_date = datetime.strptime(date_str, fmt)
                        schema_markup["datePublished"] = parsed_date.strftime("%Y-%m-%d")
                        break
                    except ValueError:
                        continue
            except Exception:
                pass
        
        if rating is not None:
            schema_markup["reviewRating"] = {
                "@type": "Rating",
                "ratingValue": str(rating),
                "bestRating": "5",
                "worstRating": "1"
            }
        
        if avatar_url:
            schema_markup["author"]["image"] = avatar_url
        
        return AutomatorResult(
            success=True,
            data={
                "formatted_testimonial": formatted_testimonial,
                "schema_markup": schema_markup,
                "word_count": word_count,
                "has_rating": rating is not None,
                "attribution_complete": bool(author and (role or company))
            },
            warnings=warnings
        )
