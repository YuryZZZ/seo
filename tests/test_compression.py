"""Tests for CompressionMiddleware."""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from compression import CompressionMiddleware

class TestCompressionMiddleware:
    
    def test_compress_small_content(self):
        middleware = CompressionMiddleware(minimum_size=100)
        content = b"Small payload"
        headers = {"Content-Type": "text/plain"}
        
        result_content, result_headers = middleware.process_response(content, headers)
        
        # Shouldn't compress because length < 100
        assert result_content == content
        assert "Content-Encoding" not in result_headers
        
    def test_compress_large_content(self):
        middleware = CompressionMiddleware(minimum_size=10)
        content = b"This is a large payload that exceeds minimum size"
        headers = {"Content-Type": "text/plain"}
        
        result_content, result_headers = middleware.process_response(content, headers)
        
        # Should apply compression placeholder
        assert result_content == content  # In placeholder, content isn't changed
        assert result_headers["Content-Encoding"] == "gzip"
        assert result_headers["Vary"] == "Accept-Encoding"
        
    def test_already_compressed(self):
        middleware = CompressionMiddleware(minimum_size=10)
        content = b"This is a large payload that exceeds minimum size"
        headers = {"Content-Type": "text/plain", "Content-Encoding": "br"}
        
        result_content, result_headers = middleware.process_response(content, headers)
        
        # Shouldn't alter existing encoding
        assert result_headers["Content-Encoding"] == "br"
        assert "Vary" not in result_headers
