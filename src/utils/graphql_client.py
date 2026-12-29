"""
GraphQL Client with automatic pagination handling for Relay-style connections.
"""

from typing import Optional, Dict, List, Any, Tuple
import json
import time
import re


class GraphQLError(Exception):
    """Exception raised for GraphQL query errors."""
    
    def __init__(self, errors: List[Dict], query: Optional[str] = None):
        self.errors = errors
        self.query = query
        super().__init__(f"GraphQL Error: {errors}")


class GraphQLClient:
    """
    Async GraphQL client with automatic pagination and introspection caching.
    
    Supports Relay-style connections with edges/nodes/pageInfo structure.
    """
    
    def __init__(self, endpoint: str, http_client: Optional[Any] = None, **kwargs):
        """
        Initialize GraphQL client.
        
        Args:
            endpoint: GraphQL endpoint URL
            http_client: Optional HTTP client (aiohttp.ClientSession)
            **kwargs: Additional options (timeout, headers, etc.)
        """
        self._endpoint = endpoint
        self._http_client = http_client
        self._introspection_cache: Optional[Dict] = None
        self._introspection_timestamp: float = 0
        self._introspection_ttl: int = kwargs.get('introspection_ttl', 3600)  # 1 hour default
        self._headers: Dict[str, str] = kwargs.get('headers', {
            'Content-Type': 'application/json'
        })
        self._timeout: int = kwargs.get('timeout', 30)
        self._default_page_size: int = kwargs.get('default_page_size', 100)
    
    async def _get_http_client(self):
        """Lazy initialization of HTTP client."""
        if self._http_client is None:
            try:
                import aiohttp
                self._http_client = aiohttp.ClientSession()
            except ImportError:
                raise RuntimeError("aiohttp is required. Install with: pip install aiohttp>=3.8.0")
        return self._http_client
    
    async def _execute(self, payload: Dict) -> Dict:
        """Execute HTTP request to GraphQL endpoint."""
        import aiohttp
        
        session = await self._get_http_client()
        timeout = aiohttp.ClientTimeout(total=self._timeout)
        
        async with session.post(
            self._endpoint,
            json=payload,
            headers=self._headers,
            timeout=timeout
        ) as response:
            response.raise_for_status()
            return await response.json()
    
    async def query(self, query_string: str, variables: Optional[Dict] = None, operation_name: Optional[str] = None) -> Dict:
        """
        Execute GraphQL query.
        
        Args:
            query_string: GraphQL query string
            variables: Optional query variables
            operation_name: Optional operation name for multi-operation queries
            
        Returns:
            Dict containing the response data
            
        Raises:
            GraphQLError: If GraphQL returns errors
        """
        self._validate_query(query_string)
        
        payload = {
            'query': query_string,
            'variables': variables or {},
        }
        if operation_name:
            payload['operationName'] = operation_name
        
        result = await self._execute(payload)
        
        if 'errors' in result and result['errors']:
            raise GraphQLError(result['errors'], query_string)
        
        return result.get('data', {})
    
    async def mutate(self, mutation_string: str, variables: Optional[Dict] = None) -> Dict:
        """
        Execute GraphQL mutation.
        
        Args:
            mutation_string: GraphQL mutation string
            variables: Optional mutation variables
            
        Returns:
            Dict containing the response data
            
        Raises:
            GraphQLError: If GraphQL returns errors
        """
        # Mutations use the same execution path as queries
        return await self.query(mutation_string, variables)
    
    async def fetch_all(self, connection_query: str, variables: Dict, page_size: int = 100) -> List[Dict]:
        """
        Automatic pagination for Relay-style connections.
        
        Fetches all pages of a connection query using Relay pagination model
        (edges -> node, pageInfo -> hasNextPage, endCursor).
        
        Args:
            connection_query: GraphQL query string with connection field
            variables: Query variables (should include 'first', 'after' for pagination)
            page_size: Number of items per page
            
        Returns:
            List of node objects from all pages
            
        Raises:
            GraphQLError: If GraphQL returns errors
        """
        all_nodes = []
        current_variables = {
            **variables,
            'first': page_size,
            'after': None
        }
        
        # Extract connection field name from query (simplified extraction)
        connection_field = self._extract_connection_field(connection_query)
        
        while True:
            result = await self.query(connection_query, current_variables)
            
            if not result:
                break
            
            # Navigate to connection field in response
            connection_data = self._get_nested_field(result, connection_field)
            if not connection_data:
                break
            
            edges, page_info = self._parse_pagination_response(connection_data)
            
            # Extract nodes from edges
            for edge in edges:
                if 'node' in edge:
                    all_nodes.append(edge['node'])
            
            # Check for more pages
            if not page_info.get('hasNextPage', False):
                break
            
            current_variables['after'] = page_info.get('endCursor')
            
            if not current_variables['after']:
                break
        
        return all_nodes
    
    def _extract_connection_field(self, query: str) -> str:
        """Extract the connection field name from query."""
        # Simple regex to find field with (first: $first, after: $after)
        pattern = r'(\w+)\s*\(\s*first:\s*\$first'
        match = re.search(pattern, query)
        if match:
            return match.group(1)
        
        # Fallback: return first field name
        lines = query.strip().split('\n')
        for line in lines:
            line = line.strip()
            if line and not line.startswith('{') and not line.startswith('}') and not line.startswith('query'):
                field = line.split('(')[0].split('{')[0].strip()
                if field:
                    return field
        return ''
    
    def _get_nested_field(self, data: Dict, field_path: str) -> Optional[Dict]:
        """Get nested field from data using dot notation."""
        if not field_path:
            return data
        
        parts = field_path.split('.')
        current = data
        
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None
        
        return current if isinstance(current, dict) else None
    
    def _validate_query(self, query: str) -> bool:
        """
        Basic GraphQL syntax validation.
        
        Checks for balanced braces, valid query structure, etc.
        
        Args:
            query: GraphQL query string
            
        Returns:
            True if query appears valid
            
        Raises:
            ValueError: If query has obvious syntax errors
        """
        if not query or not query.strip():
            raise ValueError("Query cannot be empty")
        
        # Check for balanced braces
        brace_count = 0
        in_string = False
        string_char = None
        
        for char in query:
            if char in ('"', "'"):
                if not in_string:
                    in_string = True
                    string_char = char
                elif char == string_char:
                    in_string = False
                    string_char = None
            elif not in_string:
                if char == '{':
                    brace_count += 1
                elif char == '}':
                    brace_count -= 1
                    if brace_count < 0:
                        raise ValueError("Unbalanced braces: too many closing braces")
        
        if brace_count != 0:
            raise ValueError(f"Unbalanced braces: {brace_count} unclosed")
        
        # Check for query/mutation/subscription keyword
        query_lower = query.strip().lower()
        if not any(query_lower.startswith(kw) for kw in ['query', 'mutation', 'subscription', '{']):
            raise ValueError("Query must start with 'query', 'mutation', 'subscription', or '{'")
        
        return True
    
    async def introspect(self) -> Dict:
        """
        Get schema introspection.
        
        Returns cached result if available and not expired.
        
        Returns:
            Introspection query result
            
        Raises:
            GraphQLError: If introspection query fails
        """
        # Check cache
        if self._introspection_cache and (time.time() - self._introspection_timestamp) < self._introspection_ttl:
            return self._introspection_cache
        
        introspection_query = '''
        query IntrospectionQuery {
            __schema {
                queryType { name }
                mutationType { name }
                subscriptionType { name }
                types {
                    name
                    kind
                    description
                    fields {
                        name
                        description
                        type {
                            name
                            kind
                            ofType {
                                name
                                kind
                            }
                        }
                    }
                }
            }
        }
        '''
        
        result = await self.query(introspection_query)
        
        # Cache result
        self._introspection_cache = result
        self._introspection_timestamp = time.time()
        
        return result
    
    def _parse_pagination_response(self, response: Dict) -> Tuple[List[Dict], Dict]:
        """
        Extract edges and page_info from Relay connection response.
        
        Args:
            response: Connection field response containing 'edges' and 'pageInfo'
            
        Returns:
            Tuple of (edges list, page_info dict)
        """
        edges = response.get('edges', [])
        page_info = response.get('pageInfo', {})
        
        return edges, page_info
    
    async def close(self):
        """Close HTTP client session."""
        if self._http_client:
            await self._http_client.close()
            self._http_client = None
    
    async def __aenter__(self):
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()
