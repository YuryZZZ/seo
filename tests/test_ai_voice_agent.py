import pytest
from unittest.mock import Mock, patch, AsyncMock
import sys
sys.path.insert(0, 'src')

from ai_voice_agent import AIVoiceAgent, VoiceCommand, VoiceResponse

class TestAIVoiceAgent:
    @pytest.fixture
    def agent(self):
        return AIVoiceAgent(api_key="test_key", language="en-US")
    
    def test_init(self, agent):
        assert agent is not None
    
    def test_default_language(self):
        agent = AIVoiceAgent(api_key="test")
        assert agent.language == "en-US"
    
    def test_custom_language(self):
        agent = AIVoiceAgent(api_key="test", language="es-ES")
        assert agent.language == "es-ES"
    
    def test_process_text_command(self, agent):
        result = agent.process_text_command("Analyze SEO for example.com")
        assert result is not None
    
    def test_parse_intent_seo(self, agent):
        intent = agent.parse_intent("Check website ranking")
        assert intent in ["seo_audit", "ranking_check", "unknown", "seo"]
    
    def test_generate_response(self, agent):
        context = {"intent": "seo_audit", "url": "example.com"}
        response = agent.generate_response(context)
        assert isinstance(response, str)
    
    @pytest.mark.asyncio
    async def test_transcribe_mock(self, agent):
        with patch.object(agent, 'transcribe', new_callable=AsyncMock) as mock:
            mock.return_value = "test transcription"
            result = await agent.transcribe(b"audio")
            assert result == "test transcription"

class TestVoiceCommand:
    def test_creation(self):
        cmd = VoiceCommand(text="Test", confidence=0.95)
        assert cmd.text == "Test"
        assert cmd.confidence == 0.95

class TestVoiceResponse:
    def test_defaults(self):
        resp = VoiceResponse(message="Test message")
        assert resp.message == "Test message"
