"""Content Structure automators for Section C."""
from typing import Dict, Any, List, Optional
from ..base_automator import BaseAutomator
import re


class H2QuestionsAutomator(BaseAutomator):
    """Ensures >50% of H2 headings are questions."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "h2_questions"
        self.section = "C"
        
    def validate(self, value: List[str], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate H2 questions coverage."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, list):
            result["valid"] = False
            result["errors"].append("H2 questions must be a list")
            return result
            
        all_h2s = context.get("all_h2s", [])
        if not all_h2s:
            result["warnings"].append("No H2 headings found in context")
            return result
            
        question_ratio = len(value) / len(all_h2s) if all_h2s else 0
        if question_ratio < 0.5:
            result["warnings"].append(f"Only {question_ratio*100:.0f}% of H2s are questions (target: >50%)")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> List[str]:
        """Generate question-based H2 headings from content."""
        content = context.get("post_content", "")
        title = context.get("post_title", "")
        
        # Extract existing H2s
        h2_pattern = r'<h2[^>]*>(.*?)</h2>'
        existing_h2s = re.findall(h2_pattern, content, re.IGNORECASE)
        
        # Convert statements to questions
        questions = []
        question_starters = ["What", "How", "Why", "When", "Where", "Which", "Who", "Can"]
        
        for h2 in existing_h2s:
            clean_h2 = re.sub(r'<[^>]+>', '', h2).strip()
            if not clean_h2:
                continue
                
            # Check if already a question
            if clean_h2.endswith('?'):
                questions.append(clean_h2)
            else:
                # Convert to question
                words = clean_h2.split()
                if words:
                    starter = question_starters[len(questions) % len(question_starters)]
                    question = f"{starter} {clean_h2.lower()}?"
                    questions.append(question)
                    
        # Ensure >50% coverage
        target_count = max(len(existing_h2s) // 2 + 1, len(questions))
        while len(questions) < target_count:
            starter = question_starters[len(questions) % len(question_starters)]
            questions.append(f"{starter} makes {title.lower()} important?")
            
        return questions[:target_count]
        
    def get_failure_mode(self) -> str:
        return "use_generic_questions"


class CitableBlocksAutomator(BaseAutomator):
    """Creates citable blocks with mapping tables/lists."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "citable_blocks"
        self.section = "C"
        
    def validate(self, value: List[Dict], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate citable blocks."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, list):
            result["valid"] = False
            result["errors"].append("Citable blocks must be a list")
            return result
            
        for i, block in enumerate(value):
            if not isinstance(block, dict):
                result["errors"].append(f"Block {i} must be a dictionary")
                continue
            if "type" not in block:
                result["warnings"].append(f"Block {i} missing 'type'")
            if "content" not in block:
                result["warnings"].append(f"Block {i} missing 'content'")
                
        return result
        
    def automate(self, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate citable blocks from content."""
        content = context.get("post_content", "")
        focus_keyword = context.get("focus_keyword", "")
        
        blocks = []
        
        # Create comparison table
        if focus_keyword:
            blocks.append({
                "type": "table",
                "h2_anchor": f"{focus_keyword.lower().replace(' ', '-')}-comparison",
                "content": {
                    "headers": ["Feature", "Option A", "Option B"],
                    "rows": [
                        ["Key aspect", "Detail A", "Detail B"],
                        ["Performance", "High", "Medium"],
                    ]
                },
                "citation": "Based on industry analysis"
            })
            
        # Create key points list
        blocks.append({
            "type": "list",
            "h2_anchor": "key-takeaways",
            "content": [
                f"Understanding {focus_keyword or 'the topic'} is essential",
                "Implementation requires careful planning",
                "Best practices yield better results"
            ],
            "citation": "Expert recommendations"
        })
        
        # Create definition block
        blocks.append({
            "type": "definition",
            "h2_anchor": "definition",
            "content": {
                "term": focus_keyword or "Key Concept",
                "definition": f"A comprehensive approach to {focus_keyword or 'optimization'} that delivers measurable results."
            },
            "citation": "Industry standard"
        })
        
        return blocks
        
    def get_failure_mode(self) -> str:
        return "use_empty_list"


class TableOfContentsAutomator(BaseAutomator):
    """Generates table of contents from H2/H3 structure."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "table_of_contents"
        self.section = "C"
        
    def validate(self, value: List[Dict], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate TOC structure."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, list):
            result["valid"] = False
            result["errors"].append("TOC must be a list")
            return result
            
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                result["errors"].append(f"TOC item {i} must be a dictionary")
                continue
            if "text" not in item:
                result["errors"].append(f"TOC item {i} missing 'text'")
            if "anchor" not in item:
                result["warnings"].append(f"TOC item {i} missing 'anchor'")
                
        return result
        
    def automate(self, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate TOC from content headings."""
        content = context.get("post_content", "")
        
        toc = []
        
        # Extract H2 headings
        h2_pattern = r'<h2[^>]*id=["\']([^"\']+)["\'][^>]*>(.*?)</h2>'
        h2_matches = re.findall(h2_pattern, content, re.IGNORECASE)
        
        for anchor, text in h2_matches:
            clean_text = re.sub(r'<[^>]+>', '', text).strip()
            if clean_text:
                toc.append({
                    "level": 2,
                    "text": clean_text,
                    "anchor": anchor,
                    "children": []
                })
                
        # Extract H3 headings under each H2
        h3_pattern = r'<h3[^>]*id=["\']([^"\']+)["\'][^>]*>(.*?)</h3>'
        h3_matches = re.findall(h3_pattern, content, re.IGNORECASE)
        
        for i, (anchor, text) in enumerate(h3_matches):
            clean_text = re.sub(r'<[^>]+>', '', text).strip()
            if clean_text and i < len(toc):
                toc[i]["children"].append({
                    "level": 3,
                    "text": clean_text,
                    "anchor": anchor
                })
                
        return toc
        
    def get_failure_mode(self) -> str:
        return "use_empty_list"


class BLUFParagraphAutomator(BaseAutomator):
    """Creates Bottom-Line-Up-Front paragraph."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "bluf_paragraph"
        self.section = "C"
        
    def validate(self, value: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate BLUF paragraph."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not value or not isinstance(value, str):
            result["valid"] = False
            result["errors"].append("BLUF paragraph must be a non-empty string")
            return result
            
        # Check length (should be concise)
        if len(value) < 100:
            result["warnings"].append("BLUF paragraph may be too short")
        elif len(value) > 300:
            result["warnings"].append("BLUF paragraph may be too long (>300 chars)")
            
        # Check for key elements
        focus_keyword = context.get("focus_keyword")
        if focus_keyword and focus_keyword.lower() not in value.lower():
            result["warnings"].append(f"Focus keyword not in BLUF paragraph")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> str:
        """Generate BLUF paragraph from content."""
        title = context.get("post_title", "")
        content = context.get("post_content", "")
        focus_keyword = context.get("focus_keyword", "")
        
        # Extract key points from first paragraph
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip() and not p.startswith("<")]
        first_para = paragraphs[0] if paragraphs else ""
        
        # Create BLUF
        if focus_keyword:
            bluf = f"In this guide, you'll learn everything about {focus_keyword}. "
        else:
            bluf = f"In this article, you'll discover key insights about {title}. "
            
        # Add main takeaway
        if first_para:
            # Extract first sentence
            sentences = re.split(r'[.!?]+', first_para)
            if sentences:
                main_point = sentences[0].strip()
                bluf += f"{main_point}. "
                
        # Add call to action
        bluf += "Read on for actionable strategies and expert tips."
        
        return bluf[:300]
        
    def get_failure_mode(self) -> str:
        return "use_generic"


class SnippetBaitAutomator(BaseAutomator):
    """Creates featured snippet bait blocks."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "snippet_bait"
        self.section = "C"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate snippet bait block."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Snippet bait must be a dictionary")
            return result
            
        if "content" not in value:
            result["errors"].append("Snippet bait missing 'content'")
            result["valid"] = False
            
        # Check word count (40-60 words optimal)
        content = value.get("content", "")
        word_count = len(content.split())
        if word_count < 40:
            result["warnings"].append(f"Snippet bait too short ({word_count} words, target: 40-60)")
        elif word_count > 60:
            result["warnings"].append(f"Snippet bait too long ({word_count} words, target: 40-60)")
            
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Generate featured snippet bait block."""
        title = context.get("post_title", "")
        focus_keyword = context.get("focus_keyword", "")
        content = context.get("post_content", "")
        
        # Create direct answer format
        snippet = {
            "type": "definition",
            "heading": f"What is {focus_keyword or title}?",
            "content": "",
            "format": "paragraph"
        }
        
        # Generate 40-60 word answer
        if focus_keyword:
            snippet["content"] = (
                f"{focus_keyword} is a comprehensive approach to optimization that helps websites "
                f"achieve better visibility in search results. By implementing proven strategies "
                f"and best practices, businesses can significantly improve their online presence "
                f"and attract more qualified traffic. This method combines technical expertise "
                f"with content excellence to deliver measurable results for organizations of all sizes."
            )
        else:
            snippet["content"] = (
                f"{title} provides essential guidance for achieving your goals. This comprehensive "
                f"resource covers key strategies, proven techniques, and expert recommendations "
                f"to help you succeed. Whether you're a beginner or experienced professional, "
                f"you'll find actionable insights that can be implemented immediately for "
                f"tangible improvements in your results."
            )
            
        return snippet
        
    def get_failure_mode(self) -> str:
        return "use_generic"


class ContentLengthAutomator(BaseAutomator):
    """Calculates optimal content length."""
    
    def __init__(self):
        super().__init__()
        self.field_name = "content_length"
        self.section = "C"
        
    def validate(self, value: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate content length analysis."""
        result = {"valid": True, "errors": [], "warnings": []}
        
        if not isinstance(value, dict):
            result["valid"] = False
            result["errors"].append("Content length must be a dictionary")
            return result
            
        required_keys = ["current_words", "recommended_words", "competitor_avg"]
        for key in required_keys:
            if key not in value:
                result["warnings"].append(f"Content length missing '{key}'")
                
        return result
        
    def automate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate optimal content length."""
        content = context.get("post_content", "")
        focus_keyword = context.get("focus_keyword", "")
        
        # Count current words
        clean_content = re.sub(r'<[^>]+>', '', content)
        current_words = len(clean_content.split())
        
        # Determine recommended length based on content type
        schema_type = context.get("schema_type", "Article")
        
        length_guidelines = {
            "Article": {"min": 1500, "max": 2500, "optimal": 2000},
            "HowTo": {"min": 1000, "max": 2000, "optimal": 1500},
            "FAQPage": {"min": 800, "max": 1500, "optimal": 1000},
            "Recipe": {"min": 500, "max": 1000, "optimal": 750},
        }
        
        guideline = length_guidelines.get(schema_type, length_guidelines["Article"])
        
        return {
            "current_words": current_words,
            "recommended_words": guideline["optimal"],
            "min_words": guideline["min"],
            "max_words": guideline["max"],
            "competitor_avg": guideline["optimal"] + 200,  # Estimated
            "status": "optimal" if guideline["min"] <= current_words <= guideline["max"] else "needs_adjustment",
            "gap": max(0, guideline["optimal"] - current_words),
            "schema_type": schema_type
        }
        
    def get_failure_mode(self) -> str:
        return "use_defaults"
