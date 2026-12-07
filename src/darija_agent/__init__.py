"""darija-agent: a tool-calling AI agent for Algerian Darija."""

from darija_agent.agent.loop import Agent, AgentResult
from darija_agent.lang import detect_script, normalize, transliterate

__all__ = ["Agent", "AgentResult", "detect_script", "normalize", "transliterate"]
__version__ = "0.1.0"
