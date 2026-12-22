"""Default source registry. TCGCSV feed is PRIMARY for identity+price
(Dustin 2026-12-22, same as current CardFlow); Scryfall and every other
source are gap-fill only, added here after their terms check
is recorded in SOURCE-REGISTRY.md. Order = priority."""
from .orchestrator import ResearchEngine
from .sources.scryfall import ScryfallModule
from .sources.stubs import (TcgcsvModule, TcgdexModule, YgoprodeckModule,
                            OnePieceModule, LorcanaModule, DigimonModule, WeissSchwarzModule,
                            FleshAndBloodModule, StarWarsUnlimitedModule,
                            DragonBallModule, WebSearchModule)


def default_modules(db_path, opener=None):
    return [TcgcsvModule(db_path, opener=opener),  # primary identity+price
            ScryfallModule(db_path, opener=opener),  # Magic gap-fill
            TcgdexModule(), YgoprodeckModule(),
            OnePieceModule(), LorcanaModule(), DigimonModule(),
            WeissSchwarzModule(), FleshAndBloodModule(),
            StarWarsUnlimitedModule(), DragonBallModule(), WebSearchModule()]


def default_engine(db_path, opener=None):
    return ResearchEngine(default_modules(db_path, opener=opener), db_path)
