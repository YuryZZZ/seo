"""HTTP Connection Pool with connection reuse and lifecycle management."""
import asyncio
import aiohttp
from typing import Optional, Dict, Any


class ConnectionPool:
    """Manages a shared aiohttp ClientSession with connection pooling."""
    
    def __init__(self, max_connections: int = 100, keepalive_timeout: int = 30):
        """
        Initialize connection pool.
        
        Args:
            max_connections: Maximum total connections in pool
            keepalive_timeout: Seconds to keep idle connections alive
        """
        self._max_connections = max_connections
        self._keepalive_timeout = keepalive_timeout
        self._session: Optional[aiohttp.ClientSession] = None
        self._lock = asyncio.Lock()
    
    async def get_session(self) -> aiohttp.ClientSession:
        """
        Return shared session with connection reuse.
        
        Creates session lazily on first access.
        Thread-safe via lock.
        """
        if self._session is None or self._session.closed:
            async with self._lock:
                if self._session is None or self._session.closed:
                    connector = aiohttp.TCPConnector(
                        limit=self._max_connections,
                        limit_per_host=20,
                        keepalive_timeout=self._keepalive_timeout,
                        enable_cleanup_closed=True
                    )
                    timeout = aiohttp.ClientTimeout(
                        total=120,
                        connect=30,
                        sock_read=60
                    )
                    self._session = aiohttp.ClientSession(
                        connector=connector,
                        timeout=timeout,
                        headers={"User-Agent": "SEO-Geo-Framework/1.0"}
                    )
        return self._session
    
    async def close(self) -> None:
        """Cleanup all connections and close session."""
        async with self._lock:
            if self._session is not None and not self._session.closed:
                await self._session.close()
                self._session = None
    
    async def request(
        self,
        method: str,
        url: str,
        **kwargs: Dict[str, Any]
    ) -> aiohttp.ClientResponse:
        """
        Make HTTP request using pooled connection.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            url: Target URL
            **kwargs: Additional arguments for aiohttp request
            
        Returns:
            ClientResponse object
            
        Raises:
            aiohttp.ClientError: On connection/request failure
        """
        session = await self.get_session()
        return await session.request(method, url, **kwargs)
    
    async def get(self, url: str, **kwargs: Dict[str, Any]) -> aiohttp.ClientResponse:
        """Convenience method for GET requests."""
        return await self.request("GET", url, **kwargs)
    
    async def post(self, url: str, **kwargs: Dict[str, Any]) -> aiohttp.ClientResponse:
        """Convenience method for POST requests."""
        return await self.request("POST", url, **kwargs)
    
    async def __aenter__(self) -> "ConnectionPool":
        """Context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - cleanup connections."""
        await self.close()
        return None
