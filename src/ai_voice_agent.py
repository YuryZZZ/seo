import logging
import json
import re
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

logger = logging.getLogger(__name__)


class CallIntent(Enum):
    BOOKING = "booking"
    INQUIRY = "inquiry"
    COMPLAINT = "complaint"
    PRICING = "pricing"
    SUPPORT = "support"
    UNKNOWN = "unknown"


@dataclass
class ConversationTurn:
    role: str  # 'user' or 'assistant'
    content: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    intent: Optional[str] = None


@dataclass
class LeadInfo:
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    service_needed: Optional[str] = None
    preferred_time: Optional[str] = None
    location: Optional[str] = None
    confidence: float = 0.0


@dataclass
class CallSession:
    session_id: str
    business_name: str
    start_time: str
    conversation: List[ConversationTurn] = field(default_factory=list)
    lead_info: Optional[LeadInfo] = None
    intent: CallIntent = CallIntent.UNKNOWN
    escalated: bool = False
    end_time: Optional[str] = None


class AIVoiceAgent:
    def __init__(self, config: Dict[str, Any]):
        self.business_name = config.get('business_name', 'Business')
        self.services = config.get('services', [])
        self.faqs = config.get('faqs', {})
        self.hours = config.get('hours', '9 AM - 5 PM')
        self.api_keys = config.get('api_keys', {})
        
        # Conversation state
        self.current_session: Optional[CallSession] = None
        self.max_response_sentences = config.get('max_response_sentences', 2)
        
        # System prompt
        self.system_prompt = self._build_system_prompt()
    
    def _build_system_prompt(self) -> str:
        """Build the system prompt for the AI agent."""
        return f"""You are a professional phone receptionist for {self.business_name}.

RULES:
1. Keep responses under {self.max_response_sentences} short sentences.
2. Never guarantee exact pricing - always say "pricing varies" or "we can provide a quote".
3. Always ask for the customer's specific needs.
4. Be friendly but professional.
5. If unsure, offer to connect to a human agent.

BUSINESS INFO:
- Name: {self.business_name}
- Services: {', '.join(self.services[:5]) if self.services else 'various services'}
- Hours: {self.hours}

COMMON FAQs:
{self._format_faqs()}

RESPONSE FORMAT: Speak naturally as if on a phone call. Do not use markdown or formatting."""
    
    def _format_faqs(self) -> str:
        """Format FAQs for system prompt."""
        if not self.faqs:
            return "No specific FAQs configured."
        return '\n'.join([f"Q: {q}\nA: {a}" for q, a in list(self.faqs.items())[:5]])
    
    def configure_business_context(self, business_name: str, services: List[str], faqs: Dict[str, str]) -> None:
        """Update business context."""
        self.business_name = business_name
        self.services = services
        self.faqs = faqs
        self.system_prompt = self._build_system_prompt()
    
    def start_session(self, session_id: str = None) -> CallSession:
        """Start a new call session."""
        import uuid
        self.current_session = CallSession(
            session_id=session_id or str(uuid.uuid4()),
            business_name=self.business_name,
            start_time=datetime.now(timezone.utc).isoformat()
        )
        return self.current_session
    
    def end_session(self) -> CallSession:
        """End current call session."""
        if self.current_session:
            self.current_session.end_time = datetime.now(timezone.utc).isoformat()
        return self.current_session
    
    def process_incoming_audio(self, audio_stream: bytes) -> str:
        """Transcribe audio using STT (placeholder for actual implementation)."""
        # In production, this would use OpenAI Whisper, Google STT, etc.
        # For framework, return placeholder indicating STT would process
        logger.info(f"Processing audio stream of {len(audio_stream)} bytes")
        return "[STT transcription would appear here]"
    
    def detect_intent(self, transcript: str) -> CallIntent:
        """Detect the intent of the user's message."""
        transcript_lower = transcript.lower()
        
        if any(word in transcript_lower for word in ['book', 'schedule', 'appointment', 'reserve']):
            return CallIntent.BOOKING
        elif any(word in transcript_lower for word in ['price', 'cost', 'how much', 'rate', 'fee']):
            return CallIntent.PRICING
        elif any(word in transcript_lower for word in ['complaint', 'problem', 'issue', 'unhappy', 'terrible']):
            return CallIntent.COMPLAINT
        elif any(word in transcript_lower for word in ['help', 'support', 'assist', 'trouble']):
            return CallIntent.SUPPORT
        elif any(word in transcript_lower for word in ['information', 'question', 'wondering', 'know']):
            return CallIntent.INQUIRY
        
        return CallIntent.UNKNOWN
    
    def collect_lead_info(self, transcript: str) -> LeadInfo:
        """Extract lead information from transcript."""
        lead = LeadInfo()
        
        # Extract name
        name_patterns = [
            r"my name is ([A-Za-z]+)",
            r"i'm ([A-Za-z]+)",
            r"this is ([A-Za-z]+)"
        ]
        for pattern in name_patterns:
            match = re.search(pattern, transcript, re.IGNORECASE)
            if match:
                lead.name = match.group(1).capitalize()
                break
        
        # Extract phone
        phone_match = re.search(r'\b(\d{3}[-.]?\d{3}[-.]?\d{4})\b', transcript)
        if phone_match:
            lead.phone = phone_match.group(1)
        
        # Extract email
        email_match = re.search(r'\b([\w.-]+@[\w.-]+\.\w+)\b', transcript)
        if email_match:
            lead.email = email_match.group(1)
        
        # Extract service
        for service in self.services:
            if service.lower() in transcript.lower():
                lead.service_needed = service
                break
        
        # Calculate confidence
        fields_filled = sum(1 for f in [lead.name, lead.phone, lead.email, lead.service_needed] if f)
        lead.confidence = fields_filled / 4.0
        
        return lead
    
    def generate_response(self, transcript: str, conversation_history: List[ConversationTurn] = None) -> str:
        """Generate AI response to user input."""
        intent = self.detect_intent(transcript)
        lead = self.collect_lead_info(transcript)
        
        # Update session
        if self.current_session:
            self.current_session.conversation.append(
                ConversationTurn(role='user', content=transcript, intent=intent.value)
            )
            if self.current_session.lead_info is None or lead.confidence > self.current_session.lead_info.confidence:
                self.current_session.lead_info = lead
            self.current_session.intent = intent
        
        # Generate response based on intent
        response = self._generate_intent_response(intent, transcript, lead)
        
        # Record response
        if self.current_session:
            self.current_session.conversation.append(
                ConversationTurn(role='assistant', content=response)
            )
        
        return response
    
    def _generate_intent_response(self, intent: CallIntent, transcript: str, lead: LeadInfo) -> str:
        """Generate response based on detected intent."""
        if intent == CallIntent.BOOKING:
            return f"I'd be happy to help you schedule an appointment. What service are you interested in, and do you have a preferred date and time?"
        
        elif intent == CallIntent.PRICING:
            return f"Our pricing varies based on the specific service and scope. I can have someone provide you with a detailed quote. What is the best number to reach you?"
        
        elif intent == CallIntent.COMPLAINT:
            return f"I am sorry to hear you're having an issue. Let me connect you with a specialist who can help resolve this right away."
        
        elif intent == CallIntent.SUPPORT:
            return f"I am here to help. Can you describe the issue you're experiencing so I can direct you to the right resource?"
        
        elif intent == CallIntent.INQUIRY:
            if lead.service_needed:
                return f"Great question about our {lead.service_needed} services. Let me connect you with a team member who can provide more details."
            return f"Thanks for calling {self.business_name}. How can I assist you today?"
        
        else:
            return f"Thanks for calling {self.business_name}. How can I help you today?"
    
    def synthesize_speech(self, text: str) -> bytes:
        """Convert text to speech (placeholder for actual implementation)."""
        # In production, this would use OpenAI TTS, ElevenLabs, Google TTS, etc.
        logger.info(f"Synthesizing speech for: {text[:50]}...")
        return b"[TTS audio bytes would appear here]"
    
    def handle_call_loop(self, audio_input: Callable[[], bytes], audio_output: Callable[[bytes], None]) -> None:
        """Main call loop: listen -> think -> speak."""
        while True:
            try:
                # Listen
                audio = audio_input()
                if not audio:
                    break
                
                # Transcribe
                transcript = self.process_incoming_audio(audio)
                
                # Check for end signals
                if any(word in transcript.lower() for word in ['goodbye', 'bye', 'hang up', 'end call']):
                    response = f"Thank you for calling {self.business_name}. Have a great day!"
                    audio_output(self.synthesize_speech(response))
                    break
                
                # Generate response
                response = self.generate_response(transcript)
                
                # Speak
                audio_output(self.synthesize_speech(response))
                
            except Exception as e:
                logger.error(f"Error in call loop: {e}")
                break
    
    def escalate_to_human(self, reason: str) -> Dict[str, Any]:
        """Escalate call to human agent."""
        if self.current_session:
            self.current_session.escalated = True
        
        return {
            "action": "transfer",
            "reason": reason,
            "session_id": self.current_session.session_id if self.current_session else None,
            "lead_info": self.current_session.lead_info.__dict__ if self.current_session and self.current_session.lead_info else None,
            "conversation_summary": self._summarize_conversation()
        }
    
    def _summarize_conversation(self) -> str:
        """Summarize the conversation so far."""
        if not self.current_session or not self.current_session.conversation:
            return "No conversation yet."
        
        turns = self.current_session.conversation
        summary = []
        for turn in turns[-6:]:  # Last 6 turns
            summary.append(f"{turn.role}: {turn.content[:100]}")
        return " | ".join(summary)
    
    def log_conversation(self) -> Dict[str, Any]:
        """Log conversation for analytics."""
        if not self.current_session:
            return {"error": "No active session"}
        
        return {
            "session_id": self.current_session.session_id,
            "business_name": self.current_session.business_name,
            "start_time": self.current_session.start_time,
            "end_time": self.current_session.end_time,
            "intent": self.current_session.intent.value,
            "turn_count": len(self.current_session.conversation),
            "escalated": self.current_session.escalated,
            "lead_captured": self.current_session.lead_info is not None,
            "lead_confidence": self.current_session.lead_info.confidence if self.current_session.lead_info else 0
        }
    
    def generate_voicemail_greeting(self) -> str:
        """Generate after-hours voicemail greeting."""
        return f"""Thank you for calling {self.business_name}. We're currently unavailable, but your call is important to us.

Our business hours are {self.hours}.

Please leave your name, phone number, and a brief message, and we'll get back to you as soon as possible.

If this is an emergency, please text us and we'll respond promptly.

Thank you!"""
