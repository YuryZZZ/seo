"""
SEO Text Vectorizer for keyword clustering.
Provides TF-IDF vectorization with preprocessing.
"""
import re
from typing import List, Optional
import numpy as np


class SEOTextVectorizer:
    def __init__(self, max_features: int = 1000, ngram_range: tuple = (1, 2)):
        """
        Initialize SEO Text Vectorizer.
        
        Args:
            max_features: Maximum number of features for TF-IDF
            ngram_range: Range of n-grams to consider (min, max)
        """
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.max_features = max_features
        self.ngram_range = ngram_range
        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            ngram_range=ngram_range,
            stop_words='english',
            min_df=2  # Ignore terms that appear in less than 2 documents
        )
        self.is_fitted = False
    
    def preprocess(self, text: str) -> str:
        """
        Preprocess text by lowercasing and removing special characters.
        
        Args:
            text: Input text
            
        Returns:
            Cleaned text
        """
        if not text or not isinstance(text, str):
            return ""
        
        # Lowercase
        text = text.lower()
        
        # Remove special characters except spaces and alphanumeric
        text = re.sub(r'[^a-z0-9\s]', ' ', text)
        
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        return text
    
    def fit(self, texts: List[str]) -> 'SEOTextVectorizer':
        """
        Fit the vectorizer on a list of texts.
        
        Args:
            texts: List of text strings
            
        Returns:
            Self for method chaining
        """
        # Preprocess all texts
        processed_texts = [self.preprocess(text) for text in texts]
        
        # Fit the vectorizer
        self.vectorizer.fit(processed_texts)
        self.is_fitted = True
        
        return self
    
    def transform(self, texts: List[str]) -> np.ndarray:
        """
        Transform texts to TF-IDF vectors.
        
        Args:
            texts: List of text strings
            
        Returns:
            TF-IDF matrix (n_samples, n_features)
            
        Raises:
            ValueError: If vectorizer is not fitted
        """
        if not self.is_fitted:
            raise ValueError("Vectorizer must be fitted before transformation")
        
        # Preprocess all texts
        processed_texts = [self.preprocess(text) for text in texts]
        
        # Transform to TF-IDF
        return self.vectorizer.transform(processed_texts).toarray()
    
    def fit_transform(self, texts: List[str]) -> np.ndarray:
        """
        Fit the vectorizer and transform texts.
        
        Args:
            texts: List of text strings
            
        Returns:
            TF-IDF matrix (n_samples, n_features)
        """
        return self.fit(texts).transform(texts)
    
    def get_feature_names(self) -> List[str]:
        """
        Get feature names (terms) from the vectorizer.
        
        Returns:
            List of feature names
            
        Raises:
            ValueError: If vectorizer is not fitted
        """
        if not self.is_fitted:
            raise ValueError("Vectorizer must be fitted before getting feature names")
        
        return self.vectorizer.get_feature_names_out().tolist()
