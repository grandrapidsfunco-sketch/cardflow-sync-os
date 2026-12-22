"""CardFlow Sync OS research engine: interchangeable source modules,
orchestrated verification. See research/base.py for the plugin contract."""
from .base import (ResearchRequest, Candidate, SourceModule,
                   SourceBlocked, SourceNotEnabled)
from .orchestrator import ResearchEngine, verify
from .registry import default_modules, default_engine

__all__ = ["ResearchRequest", "Candidate", "SourceModule", "SourceBlocked",
           "SourceNotEnabled", "ResearchEngine", "verify",
           "default_modules", "default_engine"]
