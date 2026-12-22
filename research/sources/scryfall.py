"""Scryfall module (Magic) — GAP-FILL only (TCGCSV feed
is primary for identity+price, Dustin 2026-12-22). Wraps catalog.py, whose
fetch/cache rules follow SOURCE-REGISTRY.md (100ms gap, identifying
User-Agent, stop on 429, image URL references only)."""
import time
from ..base import SourceModule, Candidate, SourceBlocked


class ScryfallModule(SourceModule):
    name = "Scryfall API"
    games = ("magic",)
    permitted_use = ("Official-style public API. Exact-printing lookup only, "
                     "100ms+ between calls, cache verified data, stop on 429. "
                     "Images: URL reference only, never downloaded/redistributed. "
                     "No repackaging/proxying Scryfall data. Terms checked 2026-12-22.")
    status = "enabled"
    priority = 20  # after TCGCSV primary (10): gap-fill

    def __init__(self, db_path, opener=None):
        self.db_path = db_path
        self.opener = opener

    def lookup(self, request):
        import catalog
        payload = {"name": request.name, "set_code": request.set_code,
                   "set": request.set_name, "number": request.number,
                   "finish": request.finish or "nonfoil"}
        try:
            r = catalog.lookup_magic(payload, self.db_path, opener=self.opener)
        except RuntimeError as e:  # e.g. 429: report, never retry through it
            raise SourceBlocked(str(e))
        if not r.get("found"):
            if r.get("conflict"):
                raise SourceBlocked(r.get("note", "Scryfall conflict flagged."))
            return []
        return [Candidate(
            source=self.name, game="Magic", name=r["name"],
            set_code=r.get("set_code", ""), set_name=r.get("set", ""),
            number=str(r.get("number", "")), finish=r.get("finish", ""),
            rarity=r.get("rarity", ""), image_url=r.get("image_url", ""),
            image_rights=r.get("image_rights", ""), language=r.get("language", ""),
            artwork_id=r.get("artwork_id", ""), source_url=r.get("source_url", ""),
            permissions=self.permitted_use, confidence=r.get("confidence", 1.0),
            priority=self.priority,
            collected_at=r.get("collected_at") or time.time(),
            extra={"catalog_cached": bool(r.get("cached"))})]
