import urllib.parse
from typing import Dict, List, Any

class SyndicationBroadcaster:
    """
    Handles payload generation for cross-platform content syndication,
    ensuring proper SEO attributes (canonical links, UTM tags, backlinks).
    """

    def create_pinterest_payload(self, board_id: str, image_url: str, title: str, description: str, link: str, alt_text: str) -> Dict[str, Any]:
        """Creates payload for Pinterest API v5."""
        return {
            "board_id": board_id,
            "media_source": {
                "source_type": "image_url",
                "url": image_url
            },
            "title": title[:100],  # Pinterest title limit
            "description": description[:500],  # Pinterest description limit
            "link": link,
            "alt_text": alt_text[:500]
        }

    def create_youtube_captions_payload(self, video_id: str, language: str, name: str, is_draft: bool = False) -> Dict[str, Any]:
        """Creates payload for YouTube Captions API."""
        return {
            "snippet": {
                "videoId": video_id,
                "language": language,
                "name": name,
                "isDraft": is_draft
            }
        }

    def create_medium_payload(self, title: str, content: str, canonical_url: str, tags: List[str] = None, publish_status: str = "draft") -> Dict[str, Any]:
        """Creates payload for Medium API with canonical URL."""
        return {
            "title": title,
            "contentFormat": "html",
            "content": content,
            "canonicalUrl": canonical_url,
            "tags": tags[:5] if tags else [],  # Medium allows max 5 tags
            "publishStatus": publish_status
        }

    def create_linkedin_payload(self, author_urn: str, text: str, original_url: str, title: str, description: str) -> Dict[str, Any]:
        """Creates payload for LinkedIn UGC API with article/canonical linking."""
        return {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {
                        "text": text
                    },
                    "shareMediaCategory": "ARTICLE",
                    "media": [
                        {
                            "status": "READY",
                            "description": {
                                "text": description
                            },
                            "originalUrl": original_url,
                            "title": {
                                "text": title
                            }
                        }
                    ]
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            }
        }

    def create_x_thread_payload(self, text_blocks: List[str], link: str) -> List[Dict[str, str]]:
        """Creates payload for X (Twitter) API, breaking text into a thread of < 280 chars."""
        thread = []
        for i, block in enumerate(text_blocks):
            tweet = block.strip()
            
            # If it's the last block, try to append the link
            if i == len(text_blocks) - 1:
                link_text = f" Read more here: {link}"
                if len(tweet) + len(link_text) <= 280:
                    tweet += link_text
                    thread.append({"text": tweet})
                else:
                    if len(tweet) > 280:
                        tweet = tweet[:277] + "..."
                    thread.append({"text": tweet})
                    # Add the link as an extra tweet if it didn't fit
                    thread.append({"text": link_text.strip()})
            else:
                if len(tweet) > 280:
                    tweet = tweet[:277] + "..."
                thread.append({"text": tweet})
                
        return thread

    def generate_utm_templates(self, base_url: str, campaign_name: str) -> Dict[str, str]:
        """Generates UTM tracked URLs for different syndication platforms."""
        platforms = ["pinterest", "youtube", "medium", "linkedin", "x"]
        utms = {}
        
        for platform in platforms:
            params = {
                "utm_source": platform,
                "utm_medium": "syndication",
                "utm_campaign": campaign_name
            }
            query_string = urllib.parse.urlencode(params)
            
            # Handle URLs that already have query parameters
            separator = "&" if "?" in base_url else "?"
            utms[platform] = f"{base_url}{separator}{query_string}"
            
        return utms

    def create_backlink_urls(self, primary_url: str, platform_data: Dict[str, str]) -> List[Dict[str, str]]:
        """
        Creates a map of syndication URLs pointing back to the main post.
        platform_data format: {"medium": "https://medium.com/...", "linkedin": "..."}
        """
        backlinks = []
        for platform, source_url in platform_data.items():
            backlinks.append({
                "platform": platform,
                "source_url": source_url,
                "target_url": primary_url,
                "rel": "canonical" if platform in ["medium", "linkedin"] else "nofollow"
            })
        return backlinks

    def validate_all_payloads(self, payloads: Dict[str, Any]) -> Dict[str, Any]:
        """Validates that all required fields are present in the generated payloads."""
        errors = {}
        
        # Validate Pinterest
        if "pinterest" in payloads:
            p = payloads["pinterest"]
            if not p.get("board_id"):
                errors.setdefault("pinterest", []).append("Missing board_id")
            source = p.get("media_source", {})
            if source.get("source_type") != "image_url" or not source.get("url"):
                errors.setdefault("pinterest", []).append("Missing or invalid media_source url")
            if not p.get("title"):
                errors.setdefault("pinterest", []).append("Missing title")
            if not p.get("link"):
                errors.setdefault("pinterest", []).append("Missing link")
                
        # Validate YouTube Captions
        if "youtube" in payloads:
            y = payloads["youtube"]
            snippet = y.get("snippet", {})
            if not snippet.get("videoId"):
                errors.setdefault("youtube", []).append("Missing videoId")
            if not snippet.get("language"):
                errors.setdefault("youtube", []).append("Missing language")
            if not snippet.get("name"):
                errors.setdefault("youtube", []).append("Missing name")
                
        # Validate Medium
        if "medium" in payloads:
            m = payloads["medium"]
            if not m.get("canonicalUrl"):
                errors.setdefault("medium", []).append("Missing canonicalUrl")
            if not m.get("title"):
                errors.setdefault("medium", []).append("Missing title")
                
        # Validate LinkedIn
        if "linkedin" in payloads:
            l = payloads["linkedin"]
            if not l.get("author"):
                errors.setdefault("linkedin", []).append("Missing author URN")
            try:
                media = l["specificContent"]["com.linkedin.ugc.ShareContent"]["media"][0]
                if not media.get("originalUrl"):
                    errors.setdefault("linkedin", []).append("Missing originalUrl (rel=canonical equivalent)")
            except (KeyError, IndexError):
                errors.setdefault("linkedin", []).append("Malformed specificContent media structure")
                
        # Validate X/Twitter
        if "x" in payloads:
            x = payloads["x"]
            if not isinstance(x, list) or len(x) == 0:
                errors.setdefault("x", []).append("Thread must be a non-empty list")
            else:
                for idx, tweet in enumerate(x):
                    text = tweet.get("text", "")
                    if len(text) > 280:
                        errors.setdefault("x", []).append(f"Tweet {idx} exceeds 280 characters")
                        
        return {
            "is_valid": len(errors) == 0,
            "errors": errors
        }
