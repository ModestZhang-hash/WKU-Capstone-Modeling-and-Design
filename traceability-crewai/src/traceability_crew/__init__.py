"""Local CrewAI scaffold for the Traceability Framework project."""

from traceability_crew.config import LocalLLMSettings
from traceability_crew.crew import (
    create_crew,
    create_requirement_agent,
    create_smoke_task,
)

__all__ = [
    "LocalLLMSettings",
    "create_crew",
    "create_requirement_agent",
    "create_smoke_task",
]
