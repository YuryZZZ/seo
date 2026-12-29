"""
Section L: Multi-Part Content Splitting Automators
Implements L1-L15 fields for splitting long content into interconnected parts.
Based on 2025 pagination SEO best practices.
"""
from typing import Any, Dict, List, Optional
from ..base_automator import (
    BaseFieldAutomator, FieldSpec, FieldType, AutomationLevel, ValidationResult
)
import re
import logging
import json

logger = logging.getLogger(__name__)

# Optimal part length (words)
MIN_PART_WORDS = 1500
MAX_PART_WORDS = 2500
SPLIT_THRESHOLD = 3000  # Words above which splitting is required


class PartCountAutomator(BaseFieldAutomator):
    """
    L1: Part Count - Total number of parts in series.
    
    Rule: Split if content > 3000 words, parts should be 1500-2500 words each.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L1",
            name="Part Count",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.AUTO,
            required=True,
            min_value=1
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        word_count = len(content.split())
        
        if word_count <= SPLIT_THRESHOLD:
            return ValidationResult(True, 1, warnings=["Content short enough for single page"])
        
        # Calculate optimal part count
        part_count = word_count / ((MIN_PART_WORDS + MAX_PART_WORDS) / 2)
        part_count = max(2, round(part_count))
        
        return ValidationResult(True, part_count)


class CurrentPartNumberAutomator(BaseFieldAutomator):
    """
    L2: Current Part Number - This page's position in series (1, 2, 3...).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L2",
            name="Current Part Number",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.SEMI,  # Set by CMS/routing
            required=True,
            min_value=1
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        # Default to part 1
        part_num = input_data.get('current_part', 1)
        
        total_parts = input_data.get('L1', 1)
        if part_num > total_parts:
            return ValidationResult(False, None, f"Part {part_num} exceeds total {total_parts}")
        
        return ValidationResult(True, part_num)


class PartTitleAutomator(BaseFieldAutomator):
    """
    L3: Part Title - Title for this specific part.
    Format: "{Main Title}: Part {N} - {Part Topic}"
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L3",
            name="Part Title",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.SEMI,
            required=True,
            max_length=70
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        main_title = input_data.get('A7', '')  # SEO Title
        part_num = input_data.get('L2', 1)
        total_parts = input_data.get('L1', 1)
        
        if total_parts == 1:
            return ValidationResult(True, main_title)
        
        # Extract part-specific topic from content
        content = input_data.get('post_content', '')
        
        # Find H2 headings to derive part topic
        h2_matches = re.findall(r'^## (.+)$', content, re.MULTILINE)
        
        part_topic = ""
        if h2_matches:
            # Use first H2 as part topic indicator
            part_topic = f" - {h2_matches[0][:30]}"
        
        part_title = f"{main_title}: Part {part_num}{part_topic}"
        
        # Ensure within 70 chars
        if len(part_title) > 70:
            part_title = part_title[:67] + "..."
        
        return ValidationResult(True, part_title)


class PartSlugAutomator(BaseFieldAutomator):
    """
    L4: Part Slug - URL slug for this part.
    Format: "/main-slug/" (part 1) or "/main-slug/part-2/" (part 2+)
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L4",
            name="Part Slug",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        main_slug = input_data.get('A9', '')  # Main URL Slug
        part_num = input_data.get('L2', 1)
        total_parts = input_data.get('L1', 1)
        
        if not main_slug:
            return ValidationResult(False, None, "Missing main URL slug (A9)")
        
        if total_parts == 1 or part_num == 1:
            return ValidationResult(True, f"/{main_slug}/")
        
        return ValidationResult(True, f"/{main_slug}/part-{part_num}/")


class PartSummaryAutomator(BaseFieldAutomator):
    """
    L5: Part Summary - 40-60 word summary of this part.
    Critical for voice search and featured snippets.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L5",
            name="Part Summary",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        focus_kw = input_data.get('A2', '')
        
        if not content:
            return ValidationResult(False, None, "Missing content")
        
        # Extract first paragraph
        paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
        
        if not paragraphs:
            return ValidationResult(False, None, "No paragraphs found")
        
        # Use first paragraph as base
        summary = paragraphs[0]
        words = summary.split()
        
        # Adjust to 40-60 words
        if len(words) < 40:
            # Add from second paragraph if available
            if len(paragraphs) > 1:
                additional = paragraphs[1].split()
                needed = 40 - len(words)
                words.extend(additional[:needed])
        elif len(words) > 60:
            # Trim to 60 words
            words = words[:57] + ['...']
        
        summary = ' '.join(words[:60])
        
        return ValidationResult(True, summary)


class SeriesTitleAutomator(BaseFieldAutomator):
    """
    L6: Series Title - Overall series title (hub page title).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L6",
            name="Series Title",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.SEMI,
            required=True,
            max_length=60
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        seo_title = input_data.get('A7', '')
        
        # Remove "Part X" from title for series title
        series_title = re.sub(r':\s*Part\s+\d+.*$', '', seo_title)
        
        return ValidationResult(True, series_title.strip())


class SeriesDescriptionAutomator(BaseFieldAutomator):
    """
    L7: Series Description - Series overview (200-300 words).
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L7",
            name="Series Description",
            field_type=FieldType.TEXT,
            automation_level=AutomationLevel.SEMI,
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        total_parts = input_data.get('L1', 1)
        focus_kw = input_data.get('A2', '')
        
        if total_parts == 1:
            return ValidationResult(True, "")
        
        # Generate series overview
        description = f"This comprehensive {total_parts}-part series covers {focus_kw}. "
        
        # Extract all H2 headings for overview
        h2_headings = re.findall(r'^## (.+)$', content, re.MULTILINE)
        
        if h2_headings:
            description += "Topics include: "
            description += ", ".join(h2_headings[:5])
            if len(h2_headings) > 5:
                description += f", and {len(h2_headings) - 5} more topics."
            else:
                description += "."
        
        return ValidationResult(True, description)


class PreviousPartURLAutomator(BaseFieldAutomator):
    """
    L8: Previous Part URL - Link to previous part.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L8",
            name="Previous Part URL",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        base_url = input_data.get('site_url', '')
        main_slug = input_data.get('A9', '')
        current_part = input_data.get('L2', 1)
        
        if current_part <= 1:
            return ValidationResult(True, "")
        
        prev_part = current_part - 1
        
        if prev_part == 1:
            url = f"{base_url}/{main_slug}/"
        else:
            url = f"{base_url}/{main_slug}/part-{prev_part}/"
        
        return ValidationResult(True, url)


class NextPartURLAutomator(BaseFieldAutomator):
    """
    L9: Next Part URL - Link to next part.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L9",
            name="Next Part URL",
            field_type=FieldType.STRING,
            automation_level=AutomationLevel.AUTO,
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        base_url = input_data.get('site_url', '')
        main_slug = input_data.get('A9', '')
        current_part = input_data.get('L2', 1)
        total_parts = input_data.get('L1', 1)
        
        if current_part >= total_parts:
            return ValidationResult(True, "")
        
        next_part = current_part + 1
        url = f"{base_url}/{main_slug}/part-{next_part}/"
        
        return ValidationResult(True, url)


class PartNavigationSchemaAutomator(BaseFieldAutomator):
    """
    L10: Part Navigation Schema - ItemList schema for series.
    
    Based on 2025 best practice: Self-canonicalize each page.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L10",
            name="Part Navigation Schema",
            field_type=FieldType.OBJECT,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        base_url = input_data.get('site_url', '')
        main_slug = input_data.get('A9', '')
        series_title = input_data.get('L6', '')
        total_parts = input_data.get('L1', 1)
        
        if total_parts == 1:
            # Single page - no series schema needed
            return ValidationResult(True, {})
        
        # Build ItemList schema
        schema = {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": series_title,
            "numberOfItems": total_parts,
            "itemListElement": []
        }
        
        for i in range(1, total_parts + 1):
            if i == 1:
                url = f"{base_url}/{main_slug}/"
            else:
                url = f"{base_url}/{main_slug}/part-{i}/"
            
            schema["itemListElement"].append({
                "@type": "ListItem",
                "position": i,
                "url": url
            })
        
        return ValidationResult(True, schema)


class PartWordCountAutomator(BaseFieldAutomator):
    """
    L11: Part Word Count - Words in this part.
    Target: 1500-2500 words per part.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L11",
            name="Part Word Count",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        word_count = len(content.split())
        warnings = []
        
        if word_count < MIN_PART_WORDS:
            warnings.append(f"Part too short: {word_count} words (minimum: {MIN_PART_WORDS})")
        elif word_count > MAX_PART_WORDS:
            warnings.append(f"Part too long: {word_count} words (maximum: {MAX_PART_WORDS})")
        
        return ValidationResult(True, word_count, warnings=warnings)


class PartReadingTimeAutomator(BaseFieldAutomator):
    """
    L12: Part Reading Time - Estimated reading time in minutes.
    Formula: 200-250 words per minute.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L12",
            name="Part Reading Time",
            field_type=FieldType.INTEGER,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        word_count = input_data.get('L11', 0)
        
        if word_count == 0:
            content = input_data.get('post_content', '')
            word_count = len(content.split())
        
        # Average reading speed: 225 words per minute
        reading_time = max(1, round(word_count / 225))
        
        return ValidationResult(True, reading_time)


class PartFeaturedImageAutomator(BaseFieldAutomator):
    """
    L13: Part Featured Image - Image specific to this part.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L13",
            name="Part Featured Image",
            field_type=FieldType.URL,
            automation_level=AutomationLevel.SEMI,
            required=False
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        # Check for part-specific image
        part_num = input_data.get('L2', 1)
        main_image = input_data.get('B5', '')
        
        # In production, this would check for part-specific image
        # For now, use main image for part 1, placeholder for others
        
        if part_num == 1:
            return ValidationResult(True, main_image)
        
        # Placeholder - would be set by media generation
        return ValidationResult(
            True, 
            f"PENDING_MEDIA_GENERATION:part-{part_num}",
            warnings=["Part-specific image needs to be generated"]
        )


class PartKeyTakeawaysAutomator(BaseFieldAutomator):
    """
    L14: Part Key Takeaways - 3-5 bullet points for this part.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L14",
            name="Part Key Takeaways",
            field_type=FieldType.ARRAY,
            automation_level=AutomationLevel.AUTO,
            required=True
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        content = input_data.get('post_content', '')
        
        takeaways = []
        
        # Extract key sentences (those with important markers)
        important_markers = [
            r'key (point|takeaway|insight):',
            r'important(ly)?:',
            r'remember:',
            r'note:',
            r'tip:',
            r'crucial:',
        ]
        
        for marker in important_markers:
            matches = re.findall(f'{marker}([^.]+\\.)', content, re.IGNORECASE)
            takeaways.extend(matches[:1])  # One per marker type
        
        # If not enough, extract from H2 headings
        if len(takeaways) < 3:
            h2_matches = re.findall(r'^## ([^#\n]+)$', content, re.MULTILINE)
            for h2 in h2_matches:
                if len(takeaways) >= 5:
                    break
                # Convert heading to takeaway format
                takeaway = h2.strip()
                if takeaway and takeaway not in takeaways:
                    takeaways.append(takeaway)
        
        # Ensure 3-5 takeaways
        if len(takeaways) < 3:
            takeaways.append("Review the full content for comprehensive understanding")
        
        return ValidationResult(True, takeaways[:5])


class SeriesCanonicalStrategyAutomator(BaseFieldAutomator):
    """
    L15: Series Canonical Strategy - How to handle canonicals.
    
    2025 Best Practice: Self-canonicalize each page.
    """
    
    def __init__(self):
        spec = FieldSpec(
            field_id="L15",
            name="Series Canonical Strategy",
            field_type=FieldType.ENUM,
            automation_level=AutomationLevel.AUTO,
            required=True,
            options=["self", "first-page", "series-hub"]
        )
        super().__init__(spec, logger)
        
    def automate(self, input_data: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ValidationResult:
        # 2025 Google best practice: Self-canonicalize each page
        # This indicates each page is unique and valuable
        
        return ValidationResult(True, "self", warnings=["Using self-canonicalization (Google 2025 best practice)"])
