"""Voice Search Optimization for SEO/GEO Framework."""
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class VoiceIntent(str, Enum):
    """Voice search intent types."""
    NAVIGATIONAL = "navigational"
    INFORMATIONAL = "informational"
    TRANSACTIONAL = "transactional"
    INVESTIGATIONAL = "investigational"


class QuestionType(str, Enum):
    """Question types for voice queries."""
    WHO = "who"
    WHAT = "what"
    WHERE = "where"
    WHEN = "when"
    WHY = "why"
    HOW = "how"
    WHICH = "which"
    CAN = "can"
    IS = "is"
    DOES = "does"


@dataclass
class VoiceAnswer:
    """Optimized voice answer."""
    question: str
    answer: str
    word_count: int
    readability_score: float
    conversational_score: float
    featured_snippet_potential: float


class VoiceSearchOptimizer:
    """
    Optimizes content for voice search.
    
    Voice search characteristics:
    - Average answer: 29 words
    - 40-50 words optimal
    - Conversational tone
    - Direct answers
    - Question-based queries
    """
    
    # Voice search patterns
    QUESTION_PATTERNS = [
        r'(?i)^who\s+',
        r'(?i)^what\s+',
        r'(?i)^where\s+',
        r'(?i)^when\s+',
        r'(?i)^why\s+',
        r'(?i)^how\s+',
        r'(?i)^which\s+',
        r'(?i)^can\s+\w+\s+',
        r'(?i)^is\s+\w+\s+',
        r'(?i)^does\s+\w+\s+',
        r'(?i)^are\s+\w+\s+',
        r'(?i)^do\s+\w+\s+',
    ]
    
    OPTIMAL_ANSWER_WORDS = (40, 50)
    
    def optimize_for_voice(self, content: str) -> Dict[str, Any]:
        """
        Optimize content for voice search.
        
        Args:
            content: Text content to optimize
            
        Returns:
            Optimization results and suggestions
        """
        questions = self.extract_questions(content)
        answers = []
        
        for q in questions[:5]:  # Top 5 questions
            answer = self.generate_voice_answer(q, content)
            answers.append(answer)
        
        tone_score = self.check_conversational_tone(content)
        
        return {
            "questions_found": len(questions),
            "questions": questions[:10],
            "optimized_answers": [a.answer for a in answers],
            "conversational_score": tone_score,
            "recommendations": self._get_recommendations(tone_score, questions)
        }
    
    def extract_questions(self, content: str) -> List[str]:
        """
        Extract natural language questions from content.
        
        Args:
            content: Text content
            
        Returns:
            List of questions found
        """
        questions = []
        
        # Find sentences ending with ?
        sentences = re.split(r'[.!?]+', content)
        for sentence in sentences:
            if sentence.strip().endswith('?'):
                questions.append(sentence.strip())
        
        # Find question patterns in headings
        heading_patterns = [
            r'<h[1-6][^>]*>([^<]+)</h[1-6]>',
            r'^#+\s*(.+)$'
        ]
        
        for pattern in heading_patterns:
            matches = re.findall(pattern, content, re.MULTILINE)
            for match in matches:
                for qp in self.QUESTION_PATTERNS:
                    if re.match(qp, match.strip()):
                        questions.append(match.strip())
                        break
        
        # Generate suggested questions from content
        suggested = self._suggest_questions(content)
        
        return list(set(questions + suggested))
    
    def _suggest_questions(self, content: str) -> List[str]:
        """Generate suggested questions from content."""
        suggested = []
        
        # Extract key topics
        words = content.lower().split()
        word_freq = {}
        for word in words:
            if len(word) > 4:
                word_freq[word] = word_freq.get(word, 0) + 1
        
        top_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:5]
        
        question_starters = {
            "what": "What is {topic}?",
            "how": "How does {topic} work?",
            "why": "Why is {topic} important?",
            "when": "When should I use {topic}?",
            "where": "Where can I find {topic}?"
        }
        
        for word, _ in top_words:
            for starter, template in question_starters.items():
                suggested.append(template.format(topic=word))
        
        return suggested[:10]
    
    def generate_voice_answer(
        self,
        question: str,
        context: str = ""
    ) -> VoiceAnswer:
        """
        Generate a voice-optimized answer.
        
        Target: 29 words average, 40-50 words optimal.
        """
        # Extract relevant content for answer
        if context:
            # Find relevant sentences
            sentences = re.split(r'[.!?]+', context)
            relevant = []
            
            question_words = set(question.lower().split())
            for sentence in sentences:
                sentence_words = set(sentence.lower().split())
                overlap = len(question_words & sentence_words)
                if overlap > 0:
                    relevant.append((overlap, sentence.strip()))
            
            relevant.sort(reverse=True)
            base_answer = relevant[0][1] if relevant else ""
        else:
            base_answer = "This is a placeholder answer."
        
        # Optimize to 40-50 words
        answer = self._optimize_answer_length(base_answer)
        word_count = len(answer.split())
        
        return VoiceAnswer(
            question=question,
            answer=answer,
            word_count=word_count,
            readability_score=self._calculate_readability(answer),
            conversational_score=self._calculate_conversational(answer),
            featured_snippet_potential=self._calculate_snippet_potential(answer)
        )
    
    def _optimize_answer_length(self, answer: str) -> str:
        """Optimize answer to 40-50 words."""
        words = answer.split()
        
        if len(words) < self.OPTIMAL_ANSWER_WORDS[0]:
            # Too short - expand
            while len(words) < self.OPTIMAL_ANSWER_WORDS[0]:
                words.append("This provides additional context and details.")
                if len(words) >= self.OPTIMAL_ANSWER_WORDS[0]:
                    break
        elif len(words) > self.OPTIMAL_ANSWER_WORDS[1]:
            # Too long - truncate
            words = words[:self.OPTIMAL_ANSWER_WORDS[1]]
            words[-1] = words[-1].rstrip('.,!?') + '.'
        
        return ' '.join(words)
    
    def check_conversational_tone(self, content: str) -> float:
        """
        Check if content has conversational tone.
        
        Returns score 0-100.
        """
        score = 50.0  # Base score
        
        # Check for personal pronouns
        pronouns = ['you', 'your', 'we', 'our', 'I', 'my']
        pronoun_count = sum(1 for p in pronouns if p in content.lower())
        score += min(pronoun_count * 2, 20)
        
        # Check for contractions
        contractions = ["n't", "'re", "'s", "'ve", "'ll", "'d"]
        contraction_count = sum(content.count(c) for c in contractions)
        score += min(contraction_count * 3, 15)
        
        # Check for questions
        question_count = content.count('?')
        score += min(question_count * 2, 10)
        
        # Check for conversational phrases
        phrases = [
            "let's", "here's", "that's", "you'll", "you can",
            "think about", "imagine", "picture this", "the thing is"
        ]
        phrase_count = sum(1 for p in phrases if p in content.lower())
        score += min(phrase_count * 3, 10)
        
        # Penalize formal language
        formal = ["furthermore", "moreover", "additionally", "consequently"]
        formal_count = sum(1 for f in formal if f in content.lower())
        score -= formal_count * 5
        
        return max(0, min(100, score))
    
    def _calculate_readability(self, text: str) -> float:
        """Calculate readability score (Flesch-Kincaid inspired)."""
        words = text.split()
        if not words:
            return 0
        
        # Simple syllable count approximation
        syllables = sum(self._count_syllables(w) for w in words)
        sentences = len(re.split(r'[.!?]+', text))
        
        if sentences == 0:
            sentences = 1
        
        # Flesch Reading Ease approximation
        score = 206.835 - 1.015 * (len(words) / sentences) - 84.6 * (syllables / len(words))
        
        return max(0, min(100, score))
    
    def _count_syllables(self, word: str) -> int:
        """Count syllables in a word (approximation)."""
        word = word.lower()
        vowels = "aeiouy"
        count = 0
        
        if word[0] in vowels:
            count += 1
        
        for i in range(1, len(word)):
            if word[i] in vowels and word[i-1] not in vowels:
                count += 1
        
        if word.endswith('e'):
            count -= 1
        
        return max(1, count)
    
    def _calculate_conversational(self, text: str) -> float:
        """Calculate conversational score."""
        return self.check_conversational_tone(text)
    
    def _calculate_snippet_potential(self, text: str) -> float:
        """Calculate featured snippet potential."""
        score = 50.0
        
        # Check length (40-60 words ideal)
        words = len(text.split())
        if 40 <= words <= 60:
            score += 20
        elif 30 <= words <= 70:
            score += 10
        
        # Check for definition pattern
        if re.search(r'^(is|are|was|were|means|refers to)', text.lower()):
            score += 15
        
        # Check for structured format
        if ':' in text or '-' in text:
            score += 10
        
        return min(100, score)
    
    def _get_recommendations(
        self,
        tone_score: float,
        questions: List[str]
    ) -> List[str]:
        """Get optimization recommendations."""
        recs = []
        
        if tone_score < 60:
            recs.append("Increase conversational tone - use more pronouns and contractions")
        
        if len(questions) < 3:
            recs.append("Add more question-based headings (Who, What, How, etc.)")
        
        if tone_score < 50:
            recs.append("Avoid formal language like 'furthermore', 'moreover'")
        
        recs.append("Ensure answers are 40-50 words for voice search")
        recs.append("Use direct, concise answers for featured snippets")
        
        return recs


class VoiceQueryPatterns:
    """Analyzes voice query patterns."""
    
    INTENT_KEYWORDS = {
        VoiceIntent.NAVIGATIONAL: ["go to", "open", "visit", "find", "show me"],
        VoiceIntent.INFORMATIONAL: ["what", "how", "why", "when", "who", "where", "tell me"],
        VoiceIntent.TRANSACTIONAL: ["buy", "order", "book", "schedule", "purchase"],
        VoiceIntent.INVESTIGATIONAL: ["compare", "difference", "best", "review", "vs"]
    }
    
    QUESTION_TYPE_PATTERNS = {
        QuestionType.WHO: r'(?i)^who\s+',
        QuestionType.WHAT: r'(?i)^what\s+',
        QuestionType.WHERE: r'(?i)^where\s+',
        QuestionType.WHEN: r'(?i)^when\s+',
        QuestionType.WHY: r'(?i)^why\s+',
        QuestionType.HOW: r'(?i)^how\s+',
        QuestionType.WHICH: r'(?i)^which\s+',
        QuestionType.CAN: r'(?i)^can\s+',
        QuestionType.IS: r'(?i)^is\s+',
        QuestionType.DOES: r'(?i)^does\s+'
    }
    
    @classmethod
    def detect_intent(cls, query: str) -> VoiceIntent:
        """Detect voice search intent."""
        query_lower = query.lower()
        
        for intent, keywords in cls.INTENT_KEYWORDS.items():
            for keyword in keywords:
                if keyword in query_lower:
                    return intent
        
        return VoiceIntent.INFORMATIONAL
    
    @classmethod
    def match_question_type(cls, query: str) -> Optional[QuestionType]:
        """Match question type."""
        for qtype, pattern in cls.QUESTION_TYPE_PATTERNS.items():
            if re.match(pattern, query.strip()):
                return qtype
        return None
    
    @classmethod
    def suggest_answer_format(cls, question_type: QuestionType) -> Dict[str, Any]:
        """Suggest optimal answer format for question type."""
        formats = {
            QuestionType.WHO: {
                "format": "[Name] is [role/description]. [Additional context].",
                "example": "John Smith is a software engineer at Google. He has 10 years of experience."
            },
            QuestionType.WHAT: {
                "format": "[Term] is [definition]. [Key details].",
                "example": "SEO is the practice of optimizing websites for search engines. It helps improve visibility."
            },
            QuestionType.WHERE: {
                "format": "[Subject] is located at [location]. [Directions/context].",
                "example": "The store is located at 123 Main Street. It's next to the post office."
            },
            QuestionType.WHEN: {
                "format": "[Event] happens [time/date]. [Additional context].",
                "example": "The event starts at 7 PM on Friday. Doors open at 6:30 PM."
            },
            QuestionType.WHY: {
                "format": "[Subject] because [reason]. [Supporting details].",
                "example": "This is important because it improves user experience. It also helps with SEO."
            },
            QuestionType.HOW: {
                "format": "To [action], [step 1]. Then [step 2]. [Additional steps].",
                "example": "To get started, create an account. Then verify your email address."
            },
            QuestionType.WHICH: {
                "format": "The best [option] depends on [criteria]. [Comparison].",
                "example": "The best choice depends on your budget. Option A is cheaper, Option B is faster."
            },
            QuestionType.CAN: {
                "format": "Yes/No, [explanation]. [Details].",
                "example": "Yes, you can do this. Simply follow the steps outlined above."
            },
            QuestionType.IS: {
                "format": "Yes/No, [subject] is [description]. [Details].",
                "example": "Yes, this is possible. The feature was added in version 2.0."
            },
            QuestionType.DOES: {
                "format": "Yes/No, [subject] does [action]. [Details].",
                "example": "Yes, it does support this feature. You can enable it in settings."
            }
        }
        
        return formats.get(question_type, {
            "format": "[Direct answer]. [Supporting details].",
            "example": "Here's the answer to your question. Let me explain further."
        })


class VoiceSEOScorer:
    """Scores content for voice search optimization."""
    
    @staticmethod
    def score_voice_readability(text: str) -> float:
        """Score text for voice readability (0-100)."""
        if not text:
            return 0
        
        score = 50.0
        
        # Word count (40-50 optimal)
        words = len(text.split())
        if 40 <= words <= 50:
            score += 20
        elif 30 <= words <= 60:
            score += 10
        
        # Sentence length (shorter is better for voice)
        sentences = re.split(r'[.!?]+', text)
        avg_sentence_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
        if avg_sentence_len < 15:
            score += 15
        elif avg_sentence_len < 20:
            score += 10
        
        # Conversational elements
        if re.search(r'\b(you|your|we|our)\b', text.lower()):
            score += 10
        
        # Direct answer format
        if text.strip()[0].isupper() and text.strip()[-1] in '.!?':
            score += 5
        
        return min(100, score)
    
    @staticmethod
    def check_answer_length(text: str) -> Dict[str, Any]:
        """Check if answer length is optimal for voice."""
        words = len(text.split())
        
        return {
            "word_count": words,
            "optimal": 40 <= words <= 50,
            "status": "optimal" if 40 <= words <= 50 else "too_short" if words < 40 else "too_long",
            "recommendation": f"Current: {words} words. Target: 40-50 words."
        }
    
    @staticmethod
    def measure_conversational_score(text: str) -> float:
        """Measure conversational quality (0-100)."""
        return VoiceSearchOptimizer().check_conversational_tone(text)
    
    @staticmethod
    def check_featured_snippet_potential(content: str) -> Dict[str, Any]:
        """Check potential for featured snippet."""
        score = 50.0
        reasons = []
        
        # Check for definition format
        if re.search(r'^(is|are|was|were|means|refers to)', content.lower()):
            score += 20
            reasons.append("Has definition format")
        
        # Check for list format
        if re.search(r'^\s*[-•*]\s', content, re.MULTILINE):
            score += 15
            reasons.append("Has list format")
        
        # Check for table indicators
        if '|' in content or re.search(r'\d+\s*%', content):
            score += 10
            reasons.append("Has data/table format")
        
        # Check length
        words = len(content.split())
        if 40 <= words <= 60:
            score += 15
            reasons.append("Optimal length (40-60 words)")
        
        return {
            "score": min(100, score),
            "potential": "high" if score >= 70 else "medium" if score >= 50 else "low",
            "reasons": reasons
        }
