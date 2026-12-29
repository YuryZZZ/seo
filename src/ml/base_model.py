"""
Base model class for ML models in SEO/GEO Framework.
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Any
import logging

import numpy as np

try:
    import joblib
except ImportError:
    joblib = None

logger = logging.getLogger(__name__)


class BaseMLModel(ABC):
    """
    Abstract base class for all ML models in the framework.
    
    Provides common interface for training, prediction, and model persistence.
    """
    
    def __init__(self, model: Optional[Any] = None):
        """Initialize the base model.
        
        Args:
            model: Optional pre-configured model instance
        """
        self.model = model
        self._is_fitted = False
        self._feature_names: list = []
    
    @abstractmethod
    def fit(self, X: np.ndarray, y: np.ndarray) -> 'BaseMLModel':
        """
        Fit the model to training data.
        
        Args:
            X: Feature matrix of shape (n_samples, n_features)
            y: Target values of shape (n_samples,)
            
        Returns:
            self: The fitted model instance
        """
        pass
    
    @abstractmethod
    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Make predictions using the fitted model.
        
        Args:
            X: Feature matrix of shape (n_samples, n_features)
            
        Returns:
            np.ndarray: Predicted values
        """
        pass
    
    @property
    def is_fitted(self) -> bool:
        """Check if the model has been fitted."""
        return self._is_fitted
    
    @property
    def feature_names(self) -> list:
        """Get the feature names used during training."""
        return self._feature_names.copy()
    
    @feature_names.setter
    def feature_names(self, names: list):
        """Set the feature names."""
        self._feature_names = list(names) if names else []
    
    def save(self, path: str) -> None:
        """
        Save the trained model to disk.
        
        Args:
            path: File path to save the model
        """
        if joblib is None:
            raise ImportError("joblib is required for model persistence. Install with: pip install joblib")
        
        if not self._is_fitted:
            raise ValueError("Cannot save an unfitted model")
        
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        model_data = {
            'model': self.model,
            'feature_names': self._feature_names,
            'is_fitted': self._is_fitted
        }
        joblib.dump(model_data, path)
        logger.info(f"Model saved to {path}")
    
    def load(self, path: str) -> 'BaseMLModel':
        """
        Load a trained model from disk.
        
        Args:
            path: File path to load the model from
            
        Returns:
            self: The loaded model instance
        """
        if joblib is None:
            raise ImportError("joblib is required for model persistence. Install with: pip install joblib")
        
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Model file not found: {path}")
        
        model_data = joblib.load(path)
        self.model = model_data['model']
        self._feature_names = model_data.get('feature_names', [])
        self._is_fitted = model_data.get('is_fitted', True)
        logger.info(f"Model loaded from {path}")
        return self
    
    def validate_input(self, X: np.ndarray) -> np.ndarray:
        """
        Validate and prepare input data for prediction.
        
        Args:
            X: Input feature array
            
        Returns:
            np.ndarray: Validated 2D array
        """
        X = np.asarray(X, dtype=np.float64)
        
        if X.ndim == 1:
            X = X.reshape(1, -1)
        
        if X.ndim != 2:
            raise ValueError(f"Expected 2D array, got {X.ndim}D")
        
        if self._is_fitted and hasattr(self.model, 'n_features_in_'):
            if X.shape[1] != self.model.n_features_in_:
                raise ValueError(
                    f"Expected {self.model.n_features_in_} features, got {X.shape[1]}"
                )
        
        return X
    
    def __repr__(self) -> str:
        status = "fitted" if self._is_fitted else "not fitted"
        return f"{self.__class__.__name__}({status=})"
