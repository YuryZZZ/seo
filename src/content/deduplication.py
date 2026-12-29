"""Content Deduplication for SEO/GEO Framework.
Provides hash-based deduplication and near-duplicate detection using MinHash and SimHash.
"""

import hashlib
import re
from typing import List, Tuple, Optional, Set, Dict
from dataclasses import dataclass

try:
    from datasketch import MinHash, MinHashLSH
    DATASKETCH_AVAILABLE = True
except ImportError:
    DATASKETCH_AVAILABLE = False
    MinHash = None
    MinHashLSH = None


@dataclass
class DuplicateResult:
    """Result of duplicate detection."""
    index_a: int
    index_b: int
    similarity: float
    hash_a: str
    hash_b: str


class ContentDeduplicator:
    """Hash-based content deduplication with MinHash LSH support."""
    
    def __init__(self, threshold: float = 0.8, num_perm: int = 128, shingle_size: int = 5):
        """Initialize deduplicator.
        
        Args:
            threshold: Similarity threshold for duplicates (0.0-1.0)
            num_perm: Number of permutations for MinHash
            shingle_size: Size of shingles for text segmentation
        """
        self.threshold = threshold
        self.num_perm = num_perm
        self.shingle_size = shingle_size
    
    def compute_hash(self, text: str) -> str:
        """Compute SHA-256 hash of normalized text.
        
        Args:
            text: Input text to hash
            
        Returns:
            Hexadecimal hash string
        """
        normalized = self._normalize_text(text)
        return hashlib.sha256(normalized.encode('utf-8')).hexdigest()
    
    def compute_simhash(self, text: str) -> int:
        """Compute simhash fingerprint for text.
        
        Args:
            text: Input text
            
        Returns:
            64-bit simhash fingerprint
        """
        normalized = self._normalize_text(text)
        tokens = self._tokenize(normalized)
        shingles = self._shingle(tokens, self.shingle_size)
        
        # Build feature vector
        v = [0] * 64
        for shingle in shingles:
            h = hashlib.sha256(shingle.encode('utf-8')).digest()
            # Use first 8 bytes as 64-bit hash
            hash_val = int.from_bytes(h[:8], byteorder='little', signed=True)
            for i in range(64):
                bit = (hash_val >> i) & 1
                if bit:
                    v[i] += 1
                else:
                    v[i] -= 1
        
        # Convert to fingerprint
        fingerprint = 0
        for i in range(64):
            if v[i] > 0:
                fingerprint |= (1 << i)
        return fingerprint
    
    def hamming_distance(self, hash1: int, hash2: int) -> int:
        """Calculate Hamming distance between two simhash values.
        
        Args:
            hash1: First simhash fingerprint
            hash2: Second simhash fingerprint
            
        Returns:
            Number of differing bits
        """
        x = hash1 ^ hash2
        distance = 0
        while x:
            distance += 1
            x &= x - 1
        return distance
    
    def simhash_similarity(self, hash1: int, hash2: int) -> float:
        """Calculate similarity from two simhash values.
        
        Args:
            hash1: First simhash fingerprint
            hash2: Second simhash fingerprint
            
        Returns:
            Similarity score (0.0-1.0)
        """
        distance = self.hamming_distance(hash1, hash2)
        return 1.0 - (distance / 64.0)
    
    def find_duplicates(self, contents: List[str]) -> List[Tuple[int, int, float]]:
        """Find duplicate content pairs using exact hashing.
        
        Args:
            contents: List of text contents to analyze
            
        Returns:
            List of tuples (index_a, index_b, similarity) for duplicates
        """
        if not contents:
            return []
        
        results: List[Tuple[int, int, float]] = []
        hash_map: Dict[str, int] = {}
        
        for i, content in enumerate(contents):
            content_hash = self.compute_hash(content)
            
            if content_hash in hash_map:
                # Exact duplicate found
                results.append((hash_map[content_hash], i, 1.0))
            else:
                hash_map[content_hash] = i
        
        return results
    
    def find_near_duplicates(self, contents: List[str]) -> List[DuplicateResult]:
        """Find near-duplicate content using MinHash LSH.
        
        Args:
            contents: List of text contents to analyze
            
        Returns:
            List of DuplicateResult objects for near-duplicates
        """
        if not DATASKETCH_AVAILABLE:
            raise ImportError("datasketch is required for near-duplicate detection. Install with: pip install datasketch")
        
        if not contents:
            return []
        
        results: List[DuplicateResult] = []
        
        # Build LSH index
        lsh = MinHashLSH(threshold=self.threshold, num_perm=self.num_perm)
        minhashes: Dict[int, MinHash] = {}
        
        for i, content in enumerate(contents):
            normalized = self._normalize_text(content)
            tokens = self._tokenize(normalized)
            shingles = self._shingle(tokens, self.shingle_size)
            
            m = MinHash(num_perm=self.num_perm)
            for s in shingles:
                m.update(s.encode('utf-8'))
            
            minhashes[i] = m
            lsh.insert(i, m)
        
        # Query for near-duplicates
        for i, m in minhashes.items():
            similar = lsh.query(m)
            for j in similar:
                if j > i:  # Avoid duplicates and self-matches
                    similarity = m.jaccard(minhashes[j])
                    if similarity >= self.threshold:
                        hash_i = self.compute_hash(contents[i])
                        hash_j = self.compute_hash(contents[j])
                        results.append(DuplicateResult(
                            index_a=i,
                            index_b=j,
                            similarity=similarity,
                            hash_a=hash_i,
                            hash_b=hash_j
                        ))
        
        return results
    
    def find_simhash_duplicates(self, contents: List[str], max_distance: int = 3) -> List[Tuple[int, int, float]]:
        """Find duplicates using simhash.
        
        Args:
            contents: List of text contents to analyze
            max_distance: Maximum Hamming distance to consider as duplicate
            
        Returns:
            List of tuples (index_a, index_b, similarity) for near-duplicates
        """
        if not contents:
            return []
        
        simhashes = [self.compute_simhash(c) for c in contents]
        results: List[Tuple[int, int, float]] = []
        
        for i in range(len(simhashes)):
            for j in range(i + 1, len(simhashes)):
                distance = self.hamming_distance(simhashes[i], simhashes[j])
                if distance <= max_distance:
                    similarity = 1.0 - (distance / 64.0)
                    results.append((i, j, similarity))
        
        return results
    
    def merge_canonical(self, canonical: str, duplicates: List[str]) -> str:
        """Merge duplicate content, keeping the canonical version.
        
        Args:
            canonical: The canonical/master content
            duplicates: List of duplicate contents
            
        Returns:
            The canonical content (or enriched version)
        """
        if not duplicates:
            return canonical
        
        # In a real implementation, this might:
        # 1. Extract unique information from duplicates
        # 2. Merge metadata
        # 3. Create a summary
        
        # For now, return canonical as-is (metadata merge would happen outside)
        return canonical
    
    def deduplicate(self, contents: List[str]) -> Tuple[List[str], List[List[int]]]:
        """Remove duplicates from content list, returning unique items and duplicate groups.
        
        Args:
            contents: List of text contents
            
        Returns:
            Tuple of (unique_contents, duplicate_groups) where duplicate_groups
            lists indices of duplicates for each unique item
        """
        if not contents:
            return [], []
        
        groups: Dict[str, List[int]] = {}
        
        for i, content in enumerate(contents):
            content_hash = self.compute_hash(content)
            if content_hash in groups:
                groups[content_hash].append(i)
            else:
                groups[content_hash] = [i]
        
        # Build result
        unique_contents: List[str] = []
        duplicate_groups: List[List[int]] = []
        
        for content_hash, indices in groups.items():
            # First occurrence is the unique/canonical version
            unique_contents.append(contents[indices[0]])
            if len(indices) > 1:
                duplicate_groups.append(indices)
        
        return unique_contents, duplicate_groups
    
    def _normalize_text(self, text: str) -> str:
        """Normalize text for hashing.
        
        Args:
            text: Raw text
            
        Returns:
            Normalized text
        """
        # Lowercase, strip whitespace, normalize whitespace
        text = text.lower().strip()
        # Replace multiple whitespace with single space
        text = re.sub(r'\s+', ' ', text)
        # Remove URLs (optional - could be configurable)
        text = re.sub(r'https?://\S+', '', text)
        return text
    
    def _tokenize(self, text: str) -> List[str]:
        """Tokenize text into words.
        
        Args:
            text: Normalized text
            
        Returns:
            List of tokens
        """
        # Simple word tokenization
        return re.findall(r'\b\w+\b', text)
    
    def _shingle(self, tokens: List[str], k: int) -> Set[str]:
        """Create k-shingles from tokens.
        
        Args:
            tokens: List of tokens
            k: Shingle size
            
        Returns:
            Set of shingles (as strings)
        """
        if len(tokens) < k:
            return {' '.join(tokens)} if tokens else set()
        
        shingles = set()
        for i in range(len(tokens) - k + 1):
            shingle = ' '.join(tokens[i:i + k])
            shingles.add(shingle)
        return shingles
