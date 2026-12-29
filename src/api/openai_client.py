import json
from .base_client import BaseAPIClient


class OpenAIClient(BaseAPIClient):
    def __init__(self, api_key: str):
        super().__init__(api_key, 'https://api.openai.com/v1')

    async def generate_text(
        self,
        prompt: str,
        model: str = 'gpt-4',
        max_tokens: int = 2000
    ) -> str:
        data = {
            'model': model,
            'messages': [{'role': 'user', 'content': prompt}],
            'max_tokens': max_tokens,
        }
        headers = {'Authorization': f'Bearer {self.api_key}'}
        result = await self._request('POST', 'chat/completions', json=data, headers=headers)
        return result['choices'][0]['message']['content']

    async def generate_json(
        self,
        prompt: str,
        schema: dict,
        model: str = 'gpt-4'
    ) -> dict:
        full_prompt = (
            f"{prompt}\n\nRespond with valid JSON matching this schema: "
            f"{json.dumps(schema)}"
        )
        text = await self.generate_text(full_prompt, model)
        return json.loads(text)
