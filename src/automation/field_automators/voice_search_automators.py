"""
Voice Search Automators (Section E - E1-E4)
Automators for voice search optimization field generation.
Optimizes content for voice assistants and conversational queries.
"""

from abc import abstractmethod
from typing import Dict, List, Optional, Any
import re
from .base_automator import BaseAutomator


class VoiceQueryAutomator(BaseAutomator):
    """
    E1: Voice Query Variations Automator
    Generates conversational query variations for voice search optimization.
    Extracts natural language question patterns and creates voice-friendly variants.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "VoiceQueryAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Generate voice query variations from content and focus keyword.
        
        Args:
            row_data: Dictionary containing post_content, focus_keyword, post_title
            
        Returns:
            Dictionary with voice_query_variations and conversational_keywords
        """
        content = row_data.get('post_content', '')
        keyword = row_data.get('focus_keyword', '')
        title = row_data.get('post_title', '')
        
        # Extract question patterns from content
        question_pattern = r'(?:who|what|when|where|why|how|which|can|do|is|are|does|will|should|could|may|might)\s+[\w\s\?\-\.]+'
        questions = re.findall(question_pattern, content, re.IGNORECASE)
        
        # Clean and deduplicate questions
        questions = list(set([q.strip().lower().rstrip('.') for q in questions if len(q.strip()) > 5]))
        
        # Generate conversational variants based on keyword
        variants = []
        if keyword:
            keyword_lower = keyword.lower()
            variants = [
                f'how do i {keyword_lower}',
                f'what is {keyword_lower}',
                f'where can i find {keyword_lower}',
                f'why is {keyword_lower} important',
                f'when should i use {keyword_lower}',
                f'can you explain {keyword_lower}',
                f'tell me about {keyword_lower}',
                f'what are the benefits of {keyword_lower}',
            ]
        
        # Add title-based questions if available
        if title:
            variants.append(f'what is {title.lower()}')
            variants.append(f'how does {title.lower()} work')
        
        # Combine and deduplicate
        all_variants = list(set(variants + questions))
        
        return {
            'voice_query_variations': all_variants[:10],  # Limit to top 10
            'conversational_keywords': questions[:5]  # Limit to top 5 questions
        }


class VoiceAnswerAutomator(BaseAutomator):
    """
    E2: Voice Answer Snippet Automator
    Creates concise 40-50 word answer snippets optimized for voice assistant responses.
    Extracts direct answers suitable for voice delivery.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "VoiceAnswerAutomator"
        self.config = config or {}
        self.min_words = 40
        self.max_words = 50
        self.max_chars = 300
    
    def automate(self, row_data: dict) -> dict:
        """
        Generate voice-optimized answer snippet from content.
        
        Args:
            row_data: Dictionary containing post_content, target_question, post_excerpt
            
        Returns:
            Dictionary with voice_answer_snippet and answer_confidence_score
        """
        content = row_data.get('post_content', '')
        question = row_data.get('target_question', '')
        excerpt = row_data.get('post_excerpt', '')
        
        # Priority: excerpt first (usually concise), then content
        source_text = excerpt if excerpt and len(excerpt) < self.max_chars else content
        
        # Split into sentences
        sentences = re.split(r'(?<=[.!?])\s+', source_text)
        
        # Build answer within word count limits
        answer_parts = []
        word_count = 0
        
        for sentence in sentences:
            sentence_words = len(sentence.split())
            if word_count + sentence_words <= self.max_words:
                answer_parts.append(sentence)
                word_count += sentence_words
                if word_count >= self.min_words:
                    break
            else:
                # Try to fit a truncated sentence
                remaining_words = self.max_words - word_count
                if remaining_words >= 5:
                    words = sentence.split()[:remaining_words]
                    truncated = ' '.join(words)
                    if not truncated.endswith('.'):
                        truncated += '...'
                    answer_parts.append(truncated)
                break
        
        answer = ' '.join(answer_parts).strip()
        
        # Truncate to max characters if needed
        if len(answer) > self.max_chars:
            answer = answer[:self.max_chars].rsplit(' ', 1)[0] + '...'
        
        # Calculate confidence score based on answer quality
        confidence = 0.0
        if answer:
            word_len = len(answer.split())
            if self.min_words <= word_len <= self.max_words:
                confidence = 1.0
            elif word_len >= 20:
                confidence = 0.7
            elif word_len >= 10:
                confidence = 0.4
            else:
                confidence = 0.1
        
        return {
            'voice_answer_snippet': answer,
            'answer_confidence_score': confidence
        }


class VoiceIntentAutomator(BaseAutomator):
    """
    E3: Voice Intent Classification Automator
    Classifies voice query intent (informational, navigational, transactional).
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "VoiceIntentAutomator"
        self.config = config or {}
        
        self.intent_patterns = {
            'informational': [
                r'\b(?:what|who|when|where|why|how|explain|tell me about)\b',
                r'\b(?:definition|meaning|difference between)\b',
                r'\b(?:learn|understand|know)\b'
            ],
            'navigational': [
                r'\b(?:go to|open|visit|find|show me|take me to)\b',
                r'\b(?:website|page|site|app)\b'
            ],
            'transactional': [
                r'\b(?:buy|purchase|order|book|schedule|reserve)\b',
                r'\b(?:price|cost|discount|deal|offer)\b',
                r'\b(?:sign up|register|subscribe|join)\b'
            ]
        }
    
    def automate(self, row_data: dict) -> dict:
        """
        Classify voice query intent.
        
        Args:
            row_data: Dictionary containing voice_query_variations or focus_keyword
            
        Returns:
            Dictionary with voice_intent and intent_confidence
        """
        queries = row_data.get('voice_query_variations', [])
        keyword = row_data.get('focus_keyword', '')
        
        # Combine all text for analysis
        text = ' '.join(queries).lower() if queries else keyword.lower()
        
        scores = {}
        for intent, patterns in self.intent_patterns.items():
            score = sum(len(re.findall(p, text, re.I)) for p in patterns)
            scores[intent] = score
        
        # Determine primary intent
        if max(scores.values()) == 0:
            primary_intent = 'informational'  # Default for voice
            confidence = 0.5
        else:
            primary_intent = max(scores, key=scores.get)
            total = sum(scores.values())
            confidence = scores[primary_intent] / total if total > 0 else 0.5
        
        return {
            'voice_intent': primary_intent,
            'intent_confidence': round(confidence, 2),
            'intent_scores': scores
        }


class VoicePAAAutomator(BaseAutomator):
    """
    E4: Voice PAA (People Also Ask) Automator
    Extracts and generates PAA-style questions for voice optimization.
    """
    
    def __init__(self, config: dict = None):
        super().__init__()
        self.name = "VoicePAAAutomator"
        self.config = config or {}
    
    def automate(self, row_data: dict) -> dict:
        """
        Generate PAA-style questions from content.
        
        Args:
            row_data: Dictionary containing post_content, focus_keyword, h2_headings
            
        Returns:
            Dictionary with voice_paa_questions and paa_coverage_score
        """
        content = row_data.get('post_content', '')
        keyword = row_data.get('focus_keyword', '')
        headings = row_data.get('h2_headings', [])
        
        # Extract questions from content
        question_pattern = r'([A-Z][^.!?]*\?)'
        content_questions = re.findall(question_pattern, content)
        
        # Generate PAA-style questions based on keyword
        paa_questions = []
        if keyword:
            paa_questions = [
                f'What is {keyword}?',
                f'How does {keyword} work?',
                f'Why is {keyword} important?',
                f'What are the benefits of {keyword}?',
                f'When should you use {keyword}?'
            ]
        
        # Convert headings to questions
        for heading in headings[:3]:
            heading_clean = heading.strip().lower().rstrip(':')
            if not heading_clean.endswith('?'):
                paa_questions.append(f'What about {heading_clean}?')
        
        # Combine with content questions
        all_questions = paa_questions + content_questions
        
        # Deduplicate and limit
        unique_questions = list(dict.fromkeys(all_questions))[:8]
        
        # Calculate coverage score
        coverage = min(1.0, len(unique_questions) / 5) if unique_questions else 0.0
        
        return {
            'voice_paa_questions': unique_questions,
            'paa_coverage_score': round(coverage, 2)
        }
