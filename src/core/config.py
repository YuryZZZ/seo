"""
Configuration module for SEO/GEO Framework
"""

import os
from typing import Dict, Any
from dataclasses import dataclass
import yaml
import json

@dataclass
class APIConfig:
    """API configuration"""
    google_api_key: str = ""
    google_cse_id: str = ""
    brave_api_key: str = ""
    tavily_api_key: str = ""
    perplexity_api_key: str = ""
    glm_api_key: str = ""
    openai_api_key: str = ""
    
@dataclass
class AnalysisConfig:
    """Analysis configuration"""
    max_pages_to_analyze: int = 100
    request_timeout: int = 30
    retry_attempts: int = 3
    concurrent_requests: int = 5
    cache_results: bool = True
    cache_ttl: int = 3600  # 1 hour
    
@dataclass
class OutputConfig:
    """Output configuration"""
    output_dir: str = "./output"
    export_formats: list = None
    include_raw_data: bool = False
    generate_reports: bool = True
    
    def __post_init__(self):
        if self.export_formats is None:
            self.export_formats = ['json', 'csv']

class SEOGEOConfig:
    """Main configuration class for SEO/GEO Framework"""
    
    def __init__(self, config_file: str = None):
        self.api = APIConfig()
        self.analysis = AnalysisConfig()
        self.output = OutputConfig()
        
        # Load from environment variables
        self._load_from_env()
        
        # Load from config file if provided
        if config_file and os.path.exists(config_file):
            self._load_from_file(config_file)
    
    def _load_from_env(self):
        """Load configuration from environment variables"""
        env_mapping = {
            'GOOGLE_API_KEY': 'google_api_key',
            'GOOGLE_CSE_ID': 'google_cse_id',
            'BRAVE_SEARCH_API_KEY': 'brave_api_key',
            'TAVILY_API_KEY': 'tavily_api_key',
            'PERPLEXITY_API_KEY': 'perplexity_api_key',
            'GLM_API_KEY': 'glm_api_key',
            'OPENAI_API_KEY': 'openai_api_key'
        }
        
        for env_var, attr_name in env_mapping.items():
            value = os.getenv(env_var)
            if value:
                setattr(self.api, attr_name, value)
    
    def _load_from_file(self, config_file: str):
        """Load configuration from YAML or JSON file"""
        try:
            with open(config_file, 'r') as f:
                if config_file.endswith('.yaml') or config_file.endswith('.yml'):
                    config_data = yaml.safe_load(f)
                elif config_file.endswith('.json'):
                    config_data = json.load(f)
                else:
                    raise ValueError(f"Unsupported config file format: {config_file}")
                
                # Update configuration from file
                self._update_from_dict(config_data)
                
        except Exception as e:
            print(f"Error loading config file {config_file}: {e}")
    
    def _update_from_dict(self, config_dict: Dict[str, Any]):
        """Update configuration from dictionary"""
        # Update API config
        if 'api' in config_dict:
            for key, value in config_dict['api'].items():
                if hasattr(self.api, key):
                    setattr(self.api, key, value)
        
        # Update analysis config
        if 'analysis' in config_dict:
            for key, value in config_dict['analysis'].items():
                if hasattr(self.analysis, key):
                    setattr(self.analysis, key, value)
        
        # Update output config
        if 'output' in config_dict:
            for key, value in config_dict['output'].items():
                if hasattr(self.output, key):
                    setattr(self.output, key, value)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary"""
        return {
            'api': self.api.__dict__,
            'analysis': self.analysis.__dict__,
            'output': self.output.__dict__
        }
    
    def save(self, filepath: str):
        """Save configuration to file"""
        config_dict = self.to_dict()
        
        if filepath.endswith('.yaml') or filepath.endswith('.yml'):
            with open(filepath, 'w') as f:
                yaml.dump(config_dict, f, default_flow_style=False)
        elif filepath.endswith('.json'):
            with open(filepath, 'w') as f:
                json.dump(config_dict, f, indent=2)
        else:
            raise ValueError(f"Unsupported file format: {filepath}")
