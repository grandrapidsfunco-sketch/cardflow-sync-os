"""Default source registry. Add a source = add a module here after its
terms check is recorded in SOURCE-REGISTRY.md. Order = priority."""
from .orchestrator import ResearchEngine
from .sources.scryfall import ScryfallModule
from .sources.stubs import (TcgcsvModule, TcgdexModule, YgoprodeckModule,
                            WebSearchModule)


def default_modules(db_path, opener=None):
    return [ScryfallModule(db_path, opener=opener),
            TcgcsvModule(), TcgdexModule(), YgoprodeckModule(),
            WebSearchModule()]


def default_engine(db_path, opener=None):
    return ResearchEngine(default_modules(db_path, opener=opener), db_path)
