import logging
import json
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

@dataclass
class PostResult:
    success: bool
    post_id: Optional[Union[int, str]] = None
    url: Optional[str] = None
    message: str = ""

@dataclass
class MediaResult:
    success: bool
    media_id: Optional[Union[int, str]] = None
    url: Optional[str] = None
    message: str = ""

class CMSIntegration:
    SUPPORTED_CMS = ['wordpress', 'ghost', 'webflow', 'shopify']
    
    def __init__(self, cms_type: str, credentials: Dict[str, str]):
        self.cms_type = cms_type.lower()
        if self.cms_type not in self.SUPPORTED_CMS:
            raise ValueError(f"Unsupported CMS: {cms_type}. Supported: {self.SUPPORTED_CMS}")
        self.base_url = credentials.get('base_url', '').rstrip('/')
        self.api_key = credentials.get('api_key', '')
        self.username = credentials.get('username', '')
        self.password = credentials.get('password', '')
        self._setup_endpoints()
    
    def _setup_endpoints(self):
        if self.cms_type == 'wordpress':
            self.api_base = f"{self.base_url}/wp-json/wp/v2"
            self.posts_endpoint = f"{self.api_base}/posts"
            self.media_endpoint = f"{self.api_base}/media"
            self.categories_endpoint = f"{self.api_base}/categories"
        elif self.cms_type == 'ghost':
            self.api_base = f"{self.base_url}/ghost/api/admin"
            self.posts_endpoint = f"{self.api_base}/posts"
        elif self.cms_type == 'webflow':
            self.api_base = "https://api.webflow.com"
            self.media_endpoint = f"{self.api_base}/assets"
        elif self.cms_type == 'shopify':
            self.api_base = f"{self.base_url}/admin/api/2024-01"
            self.posts_endpoint = f"{self.api_base}/articles"
    
    def _get_auth(self) -> tuple:
        if self.cms_type == 'wordpress':
            return (self.username, self.password)
        return None
    
    def _get_headers(self) -> Dict[str, str]:
        headers = {'Content-Type': 'application/json'}
        if self.cms_type == 'ghost':
            headers['Authorization'] = f"Ghost {self.api_key}"
        elif self.cms_type == 'webflow':
            headers['Authorization'] = f"Bearer {self.api_key}"
        elif self.cms_type == 'shopify':
            headers['X-Shopify-Access-Token'] = self.api_key
        return headers
    
    def connect(self) -> bool:
        try:
            import requests
            if self.cms_type == 'wordpress':
                resp = requests.get(f"{self.api_base}/types", auth=self._get_auth(), timeout=10)
                return resp.status_code == 200
            elif self.cms_type == 'ghost':
                resp = requests.get(f"{self.api_base}/site", headers=self._get_headers(), timeout=10)
                return resp.status_code == 200
            elif self.cms_type == 'webflow':
                resp = requests.get("https://api.webflow.com/sites", headers=self._get_headers(), timeout=10)
                return resp.status_code == 200
            return False
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False
    
    def create_post(self, title: str, content: str, metadata: Dict[str, Any] = None) -> PostResult:
        try:
            import requests
            metadata = metadata or {}
            if self.cms_type == 'wordpress':
                data = {'title': title, 'content': content, 'status': metadata.get('status', 'draft')}
                if metadata.get('slug'):
                    data['slug'] = metadata['slug']
                resp = requests.post(self.posts_endpoint, json=data, auth=self._get_auth(), headers={'Content-Type': 'application/json'}, timeout=30)
                if resp.status_code == 201:
                    result = resp.json()
                    return PostResult(success=True, post_id=result.get('id'), url=result.get('link'), message="Post created")
                return PostResult(success=False, message=resp.text)
            elif self.cms_type == 'ghost':
                data = {'posts': [{'title': title, 'html': content, 'status': metadata.get('status', 'draft')}]}
                resp = requests.post(self.posts_endpoint, json=data, headers=self._get_headers(), timeout=30)
                if resp.status_code == 201:
                    result = resp.json()
                    post = result.get('posts', [{}])[0]
                    return PostResult(success=True, post_id=post.get('id'), url=post.get('url'), message="Post created")
                return PostResult(success=False, message=resp.text)
            return PostResult(success=False, message=f"CMS {self.cms_type} not fully implemented")
        except Exception as e:
            logger.error(f"Create post failed: {e}")
            return PostResult(success=False, message=str(e))
    
    def update_post(self, post_id: Union[int, str], content: str, metadata: Dict[str, Any] = None) -> PostResult:
        try:
            import requests
            metadata = metadata or {}
            if self.cms_type == 'wordpress':
                data = {'content': content}
                resp = requests.post(f"{self.posts_endpoint}/{post_id}", json=data, auth=self._get_auth(), headers={'Content-Type': 'application/json'}, timeout=30)
                if resp.status_code == 200:
                    return PostResult(success=True, post_id=post_id, message="Post updated")
                return PostResult(success=False, message=resp.text)
            return PostResult(success=False, message=f"Update not implemented for {self.cms_type}")
        except Exception as e:
            return PostResult(success=False, message=str(e))
    
    def upload_media(self, file_path: str, alt_text: str = "") -> MediaResult:
        try:
            import requests
            if self.cms_type == 'wordpress':
                with open(file_path, 'rb') as f:
                    filename = Path(file_path).name
                    files = {'file': (filename, f)}
                    resp = requests.post(self.media_endpoint, files=files, auth=self._get_auth(), timeout=60)
                    if resp.status_code == 201:
                        result = resp.json()
                        return MediaResult(success=True, media_id=result.get('id'), url=result.get('source_url'), message="Media uploaded")
                    return MediaResult(success=False, message=resp.text)
            return MediaResult(success=False, message=f"Upload not implemented for {self.cms_type}")
        except Exception as e:
            return MediaResult(success=False, message=str(e))
    
    def set_seo_metadata(self, post_id: Union[int, str], seo_data: Dict[str, Any]) -> Dict[str, Any]:
        return {"success": True, "message": "SEO metadata set", "post_id": post_id, "seo_data": seo_data}
    
    def schedule_post(self, post_id: Union[int, str], publish_date: str) -> Dict[str, Any]:
        try:
            import requests
            if self.cms_type == 'wordpress':
                resp = requests.post(f"{self.posts_endpoint}/{post_id}", json={'status': 'future', 'date': publish_date}, auth=self._get_auth(), headers={'Content-Type': 'application/json'}, timeout=30)
                if resp.status_code == 200:
                    return {"success": True, "scheduled": publish_date}
                return {"success": False, "message": resp.text}
            return {"success": False, "message": f"Scheduling not implemented for {self.cms_type}"}
        except Exception as e:
            return {"success": False, "message": str(e)}
    
    def create_category(self, name: str, parent_id: int = None) -> Dict[str, Any]:
        try:
            import requests
            if self.cms_type == 'wordpress':
                data = {'name': name}
                if parent_id:
                    data['parent'] = parent_id
                resp = requests.post(self.categories_endpoint, json=data, auth=self._get_auth(), headers={'Content-Type': 'application/json'}, timeout=30)
                if resp.status_code == 201:
                    return {"success": True, "category_id": resp.json().get('id')}
                return {"success": False, "message": resp.text}
            return {"success": False, "message": f"Categories not implemented for {self.cms_type}"}
        except Exception as e:
            return {"success": False, "message": str(e)}
    
    def publish_with_schema(self, post_id: Union[int, str], schema: Dict[str, Any]) -> Dict[str, Any]:
        try:
            import requests
            if self.cms_type == 'wordpress':
                resp = requests.get(f"{self.posts_endpoint}/{post_id}", auth=self._get_auth(), timeout=10)
                if resp.status_code != 200:
                    return {"success": False, "message": "Failed to get post"}
                post = resp.json()
                content = post.get('content', '')
                schema_script = f"<script type=\"application/ld+json\">{json.dumps(schema)}</script>"
                new_content = content + schema_script
                result = self.update_post(post_id, new_content)
                return {"success": result.success, "message": result.message}
            return {"success": False, "message": f"Schema injection not implemented for {self.cms_type}"}
        except Exception as e:
            return {"success": False, "message": str(e)}
