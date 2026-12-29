"""Test script for SEO/GEO Framework components"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.serp_analyzer import SERPAnalyzer
from src.backlink_analyzer import BacklinkAnalyzer
from src.media_studio import MediaStudio
from src.ia_architect import IAArchitect

def test_module_imports():
    """Test that all main modules can be imported"""
    print("Testing module imports...")
    
    modules = {
        "SERPAnalyzer": SERPAnalyzer,
        "BacklinkAnalyzer": BacklinkAnalyzer,
        "MediaStudio": MediaStudio,
        "IAArchitect": IAArchitect
    }
    
    for name, module in modules.items():
        print(f"? {name} imported successfully")
    
    print("\nAll modules imported successfully!")
    return True

if __name__ == "__main__":
    test_module_imports()
