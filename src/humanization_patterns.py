"""
Humanization Patterns for AI Detection Avoidance.

Provides linguistic patterns and variations to make AI-generated content
appear more human-like through strategic imperfections and natural variations.
"""

import random
import re
from typing import List, Tuple


class HumanizationPatterns:
    """
    Collection of humanization patterns for text naturalization.
    """
    
    # Varied sentence starters to avoid repetitive patterns
    SENTENCE_STARTERS: List[str] = [
        "Interestingly,",
        "What's more,",
        "Here's the thing:",
        "Believe it or not,",
        "To be honest,",
        "That said,",
        "Look,",
        "The thing is,",
        "At the end of the day,",
        "Let's face it:",
        "Now,",
        "So,",
        "Well,",
        "You know,",
        "Honestly,",
        "Frankly,",
        "Sure,",
        "Anyway,",
        "Plus,",
        "On top of that,",
    ]
    
    # Colloquialisms and filler words for natural rhythm
    COLLOQUIALISMS: List[str] = [
        "basically",
        "actually",
        "honestly",
        "literally",
        "kind of",
        "sort of",
        "pretty much",
        "more or less",
        "at the end of the day",
        "if you will",
        "if I'm being honest",
        "not gonna lie",
        "you know what I mean",
        "I mean",
        "right",
        "like",
    ]
    
    # Fragments for strategic imperfection
    FRAGMENTS: List[str] = [
        "And that's saying something.",
        "No joke.",
        "Seriously.",
        "Think about it.",
        "Makes sense, right?",
        "Crazy, I know.",
        "Wild stuff.",
        "For real.",
        "Trust me on this.",
        "You get the idea.",
    ]
    
    # Transition words for varied flow
    TRANSITIONS: List[str] = [
        "But here's the kicker:",
        "And yet,",
        "However,",
        "That being said,",
        "On the flip side,",
        "Meanwhile,",
        "Still,",
        "Nevertheless,",
        "Then again,",
        "On the other hand,",
    ]
    
    def vary_sentence_structure(self, sentences: List[str]) -> List[str]:
        """
        Vary sentence structure by occasionally adding starters or 
        rearranging for natural flow.
        
        Args:
            sentences: List of sentence strings
            
        Returns:
            Modified list with varied structures
        """
        if not sentences:
            return sentences
            
        varied = []
        prev_had_starter = False
        
        for i, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # 15% chance to add sentence starter (avoid consecutive)
            if (random.random() < 0.15 and not prev_had_starter and 
                not any(sentence.startswith(starter) for starter in self.SENTENCE_STARTERS)):
                starter = random.choice(self.SENTENCE_STARTERS)
                sentence = f"{starter} {sentence[0].lower()}{sentence[1:]}"
                prev_had_starter = True
            else:
                prev_had_starter = False
            
            # 10% chance to inject colloquialism
            if random.random() < 0.10 and "," in sentence:
                colloq = random.choice(self.COLLOQUIALISMS)
                parts = sentence.rsplit(",", 1)
                if len(parts) == 2 and len(parts[1].split()) > 3:
                    sentence = f"{parts[0]}, {colloq},{parts[1]}"
            
            varied.append(sentence)
        
        return varied
    
    def add_natural_imperfections(self, text: str) -> str:
        """
        Add natural imperfections like comma splices, fragments,
        and conversational elements.
        
        Args:
            text: Input text
            
        Returns:
            Text with strategic imperfections
        """
        sentences = self._split_sentences(text)
        if len(sentences) < 3:
            return text
        
        result = []
        i = 0
        while i < len(sentences):
            sentence = sentences[i].strip()
            if not sentence:
                i += 1
                continue
            
            # 5% chance: Create comma splice (join two sentences with comma)
            if random.random() < 0.05 and i < len(sentences) - 1:
                next_sent = sentences[i + 1].strip()
                if next_sent and len(sentence) < 100 and len(next_sent) < 100:
                    # Lowercase the next sentence start
                    next_sent = next_sent[0].lower() + next_sent[1:] if next_sent else ""
                    sentence = f"{sentence}, {next_sent}"
                    i += 2
                    result.append(sentence)
                    continue
            
            # 8% chance: Add fragment after sentence
            if random.random() < 0.08:
                fragment = random.choice(self.FRAGMENTS)
                result.append(sentence)
                result.append(fragment)
                i += 1
                continue
            
            # 5% chance: Start with conjunction (And, But, So)
            if (random.random() < 0.05 and i > 0 and 
                not sentence.startswith(("And", "But", "So", "Or"))):
                conjunction = random.choice(["And", "But", "So"])
                sentence = f"{conjunction} {sentence[0].lower()}{sentence[1:]}"
            
            result.append(sentence)
            i += 1
        
        return " ".join(result)
    
    def inject_conversational_elements(self, text: str) -> str:
        """
        Add rhetorical questions and parenthetical asides.
        
        Args:
            text: Input text
            
        Returns:
            Text with conversational elements
        """
        sentences = self._split_sentences(text)
        if len(sentences) < 2:
            return text
        
        result = []
        for i, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # 10% chance to add parenthetical aside
            if random.random() < 0.10 and "," in sentence and len(sentence) > 40:
                words = sentence.split()
                if len(words) > 10:
                    insert_point = len(words) // 2
                    aside = random.choice([
                        "(and that's important)",
                        "(seriously)",
                        "(no really)",
                        "(I'm not kidding)",
                        "(think about it)",
                    ])
                    words.insert(insert_point, aside)
                    sentence = " ".join(words)
            
            result.append(sentence)
        
        return " ".join(result)
    
    def _split_sentences(self, text: str) -> List[str]:
        """
        Split text into sentences, handling common abbreviations.
        
        Args:
            text: Input text
            
        Returns:
            List of sentences
        """
        # Simple sentence splitting - handle Mr., Mrs., Dr., etc.
        text = re.sub(r'(?<=\b(?:Mr|Mrs|Dr|Ms|Prof|Sr|Jr|vs|e\.g|i\.e|etc))\.', '___PERIOD___', text)
        sentences = re.split(r'(?<=[.!?])\s+', text)
        sentences = [s.replace('___PERIOD___', '.') for s in sentences]
        return [s.strip() for s in sentences if s.strip()]
