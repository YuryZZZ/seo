"""Tests for AssetFingerprinter."""

import sys
import os
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from asset_fingerprint import AssetFingerprinter

class TestAssetFingerprinter:
    
    def test_fingerprint_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = os.path.join(temp_dir, "style.css")
            with open(file_path, "w") as f:
                f.write("body { color: red; }")
                
            fingerprinter = AssetFingerprinter(base_dir=temp_dir)
            
            fingerprint1 = fingerprinter.get_fingerprint("style.css")
            assert fingerprint1 is not None
            assert len(fingerprint1) == 32  # MD5 is 32 chars
            
            url = fingerprinter.get_fingerprinted_url("/static/style.css", "style.css")
            assert f"?v={fingerprint1[:8]}" in url
            
    def test_fingerprint_missing_file(self):
        fingerprinter = AssetFingerprinter(base_dir="/tmp")
        
        assert fingerprinter.get_fingerprint("missing.css") is None
        
        url = fingerprinter.get_fingerprinted_url("/static/missing.css", "missing.css")
        assert url == "/static/missing.css"
        
    def test_fingerprint_with_existing_query(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = os.path.join(temp_dir, "script.js")
            with open(file_path, "w") as f:
                f.write("console.log();")
                
            fingerprinter = AssetFingerprinter(base_dir=temp_dir)
            fingerprint = fingerprinter.get_fingerprint("script.js")
            
            url = fingerprinter.get_fingerprinted_url("/static/script.js?lang=en", "script.js")
            assert f"&v={fingerprint[:8]}" in url
