"""Author Persona management for E-E-A-T signal enhancement."""
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import random


@dataclass
class AuthorPersona:
    """Represents an author persona with credentials and expertise for E-E-A-T signals."""
    
    name: str
    credentials: List[str] = field(default_factory=list)
    expertise_areas: List[str] = field(default_factory=list)
    years_experience: int = 0
    bio_template: Optional[str] = None
    organization: Optional[str] = None
    profile_url: Optional[str] = None
    social_profiles: Dict[str, str] = field(default_factory=dict)
    publications: List[str] = field(default_factory=list)
    awards: List[str] = field(default_factory=list)
    
    def __post_init__(self):
        """Initialize derived attributes."""
        self._experience_statements = [
            f"With over {self.years_experience} years of experience",
            f"Drawing from {self.years_experience}+ years in the field",
            f"Based on my {self.years_experience} years of hands-on experience",
        ]
        
    def generate_bio(self, topic: str) -> str:
        """Generate an author bio relevant to the topic.
        
        Args:
            topic: The topic to tailor the bio to.
            
        Returns:
            A bio string incorporating credentials and expertise.
        """
        credentials_str = ", ".join(self.credentials) if self.credentials else ""
        expertise_str = ", ".join(self.expertise_areas[:3]) if self.expertise_areas else topic
        
        bio_parts = []
        
        if credentials_str:
            bio_parts.append(f"{self.name} holds {credentials_str}.")
        
        if self.years_experience > 0:
            exp_stmt = random.choice(self._experience_statements)
            bio_parts.append(f"{exp_stmt} in {expertise_str}, {self.name} brings practical insights to {topic}.")
        
        if self.organization:
            bio_parts.append(f"They are currently affiliated with {self.organization}.")
            
        if self.publications:
            recent_pub = self.publications[0]
            bio_parts.append(f"Their work has been published in {recent_pub}.")
            
        if self.awards:
            bio_parts.append(f"Recognized for excellence with {self.awards[0]}.")
        
        return " ".join(bio_parts) if bio_parts else f"{self.name} is an expert in {topic}."
    
    def get_authority_statement(self, topic: str) -> str:
        """Generate an authority statement for the given topic.
        
        Args:
            topic: The topic to establish authority on.
            
        Returns:
            An authority statement string.
        """
        templates = [
            f"As a specialist in {topic} with {', '.join(self.credentials[:2])}, I can confirm",
            f"My expertise in {topic}, backed by {self.years_experience} years of practice, tells me",
            f"Having researched {topic} extensively throughout my career, I find that",
            f"Based on my professional experience in {topic},",
        ]
        
        if self.credentials:
            templates.extend([
                f"With {self.credentials[0]} specializing in {topic},",
                f"As someone with {', '.join(self.credentials)}, I approach {topic} by",
            ])
            
        return random.choice(templates)
    
    def get_first_person_experience(self, topic: str) -> str:
        """Generate a first-person experience statement.
        
        Args:
            topic: The topic to share experience about.
            
        Returns:
            A first-person experience statement.
        """
        templates = [
            f"In my {self.years_experience} years working with {topic}, I've observed that",
            f"Through hands-on work with {topic}, I've learned that",
            f"My direct experience with {topic} has shown me that",
            f"I've spent countless hours researching and implementing {topic} strategies, and here's what works:",
            f"After analyzing hundreds of {topic} cases, I can confidently say",
        ]
        
        return random.choice(templates)
    
    def to_schema_dict(self) -> Dict[str, Any]:
        """Convert author persona to Schema.org Person dictionary.
        
        Returns:
            Dictionary representing Schema.org Person type.
        """
        schema = {
            "@type": "Person",
            "name": self.name,
        }
        
        if self.credentials:
            schema["award"] = self.credentials
            
        if self.organization:
            schema["worksFor"] = {
                "@type": "Organization",
                "name": self.organization
            }
            
        if self.profile_url:
            schema["url"] = self.profile_url
            
        if self.social_profiles:
            schema["sameAs"] = list(self.social_profiles.values())
            
        if self.expertise_areas:
            schema["knowsAbout"] = self.expertise_areas
            
        if self.publications:
            schema["publishingPrinciples"] = self.publications[0]
            
        return schema
    
    def get_expertise_score(self, topic: str) -> float:
        """Calculate expertise score for a given topic.
        
        Args:
            topic: The topic to score expertise on.
            
        Returns:
            Expertise score from 0-100.
        """
        base_score = 30  # Base expertise
        
        # Add points for years of experience (max 30 points)
        base_score += min(30, self.years_experience)
        
        # Add points for credentials (max 20 points)
        base_score += min(20, len(self.credentials) * 5)
        
        # Add points for relevant expertise areas (max 20 points)
        topic_lower = topic.lower()
        relevant_areas = [a for a in self.expertise_areas if topic_lower in a.lower() or a.lower() in topic_lower]
        base_score += min(20, len(relevant_areas) * 10)
        
        return min(100, base_score)
