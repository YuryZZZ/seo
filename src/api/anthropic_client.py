import json
from .base_client import BaseAPIClient


class AnthropicClient(BaseAPIClient):
    def __init__(self, api_key: str):
        super().__init__(api_key, 'https://api.anthropic.com/v1')

    async def generate_text(
        self,
        prompt: str,
        model: str = 'claude-3-sonnet-20240229',
        max_tokens: int = 2000
    ) -> str:
        data = {
            'model': model,
            'max_tokens': max_tokens,
            'messages': [{'role': 'user', 'content': prompt}],
        }
        headers = {
            'x-api-key': self.api_key,
            'anthropic-version': '2023-06-01',
        }
        result = await self._request('POST', 'messages', json=data, headers=headers)
        return result['content'][0]['text']

    async def generate_json(
        self,
        prompt: str,
        schema: dict,
        model: str = 'claude-3-sonnet-20240229'
    ) -> dict:
        full_prompt = (
            f"{prompt}\n\nRespond with valid JSON: {json.dumps(schema)}"
        )
        text = await self.generate_text(full_prompt, model)
        return json.loads(text)
