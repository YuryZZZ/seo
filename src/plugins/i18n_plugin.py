"""Internationalization (I18n) Plugin Interface for SEO/GEO Framework.
Provides abstract base class for creating custom i18n/translation plugins.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class TranslationResult:
    """Result of a translation operation.
    
    Attributes:
        original_text: The original text that was translated
        translated_text: The translated text
        source_lang: Source language code
        target_lang: Target language code
        confidence: Translation confidence score (0-1)
        metadata: Additional metadata about the translation
    """
    original_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "original_text": self.original_text,
            "translated_text": self.translated_text,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "confidence": self.confidence,
            "metadata": self.metadata
        }


@dataclass
class LanguageInfo:
    """Information about a supported language.
    
    Attributes:
        code: ISO language code (e.g., 'en', 'es', 'fr')
        name: Human-readable language name
        native_name: Name in the language itself
        rtl: Whether the language is right-to-left
    """
    code: str
    name: str
    native_name: str
    rtl: bool = False


class I18nPlugin(ABC):
    """Abstract base class for internationalization plugins.
    
    I18n plugins enable translation and language detection
    capabilities for SEO content optimization.
    """
    
    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """Translate text from source to target language.
        
        Args:
            text: The text to translate
            source_lang: Source language code (ISO format)
            target_lang: Target language code (ISO format)
            
        Returns:
            Translated text string
        """
        pass
    
    @abstractmethod
    def get_supported_languages(self) -> List[str]:
        """Get list of supported language codes.
        
        Returns:
            List of ISO language codes supported by this plugin
        """
        pass
    
    @abstractmethod
    def detect_language(self, text: str) -> str:
        """Detect the language of the given text.
        
        Args:
            text: The text to analyze
            
        Returns:
            Detected ISO language code
        """
        pass
    
    def batch_translate(self, texts: List[str], source_lang: str, target_lang: str) -> List[str]:
        """Translate multiple texts in batch.
        
        Default implementation translates each text individually.
        Override for optimized batch processing.
        
        Args:
            texts: List of texts to translate
            source_lang: Source language code
            target_lang: Target language code
            
        Returns:
            List of translated texts in same order
        """
        return [self.translate(t, source_lang, target_lang) for t in texts]
    
    def translate_with_confidence(self, text: str, source_lang: str, target_lang: str) -> TranslationResult:
        """Translate text with confidence score.
        
        Override this method to provide confidence scores.
        
        Args:
            text: The text to translate
            source_lang: Source language code
            target_lang: Target language code
            
        Returns:
            TranslationResult with confidence score
        """
        translated = self.translate(text, source_lang, target_lang)
        return TranslationResult(
            original_text=text,
            translated_text=translated,
            source_lang=source_lang,
            target_lang=target_lang
        )
    
    def get_language_info(self, lang_code: str) -> Optional[LanguageInfo]:
        """Get detailed information about a language.
        
        Override to provide language metadata.
        
        Args:
            lang_code: ISO language code
            
        Returns:
            LanguageInfo if available, None otherwise
        """
        common_languages = {
            "en": LanguageInfo("en", "English", "English", False),
            "es": LanguageInfo("es", "Spanish", "Español", False),
            "fr": LanguageInfo("fr", "French", "Français", False),
            "de": LanguageInfo("de", "German", "Deutsch", False),
            "zh": LanguageInfo("zh", "Chinese", "中文", False),
            "ja": LanguageInfo("ja", "Japanese", "日本語", False),
            "ar": LanguageInfo("ar", "Arabic", "العربية", True),
            "ru": LanguageInfo("ru", "Russian", "Русский", False),
            "pt": LanguageInfo("pt", "Portuguese", "Português", False),
            "it": LanguageInfo("it", "Italian", "Italiano", False),
        }
        return common_languages.get(lang_code)
    
    def is_language_supported(self, lang_code: str) -> bool:
        """Check if a language is supported.
        
        Args:
            lang_code: ISO language code to check
            
        Returns:
            True if the language is supported
        """
        return lang_code in self.get_supported_languages()
    
    def get_name(self) -> str:
        """Get the plugin name.
        
        Returns:
            The name of this i18n plugin
        """
        return self.__class__.__name__
    
    def get_version(self) -> str:
        """Get the plugin version.
        
        Returns:
            Version string
        """
        return "1.0.0"
    
    def initialize(self, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize the plugin with configuration.
        
        Args:
            config: Optional configuration dictionary
        """
        pass
    
    def cleanup(self) -> None:
        """Clean up plugin resources."""
        pass
