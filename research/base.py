"""Research source plugin interface.

Sync OS is a general research/catalog discovery engine, not a scraper for
any one site. Every information source is an interchangeable module that
declares what it covers and what use is permitted, and returns candidates
for the orchestrator to verify. A module must never bypass CAPTCHA,
authentication, access restrictions, or rate limits; when a source blocks
or is not permitted, it reports that and the job is flagged for manual
review instead.
"""
import re
from dataclasses import dataclass, field, asdict


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


@dataclass
class ResearchRequest:
    game: str
    name: str
    set_code: str = ""
    set_name: str = ""
    number: str = ""
    finish: str = ""
    condition: str = ""
    language: str = ""
    artwork_id: str = ""
    group_id: str = ""

    @classmethod
    def from_payload(cls, p):
        return cls(game=str(p.get("game", "")).strip(),
                   name=str(p.get("name", "")).strip(),
                   set_code=str(p.get("set_code") or "").strip(),
                   set_name=str(p.get("set_name") or p.get("set") or "").strip(),
                   number=str(p.get("number", "")).strip(),
                   finish=str(p.get("finish", "")).strip(),
                   condition=str(p.get("condition", "")).strip(),
                   language=str(p.get("language", "")).strip(),
                   artwork_id=str(p.get("artwork_id", "")).strip(),
                   group_id=str(p.get("group_id") or "").strip())

    def cache_key(self):
        return "|".join(norm(x) for x in
                        (self.game, self.set_code or self.set_name,
                         self.number, self.finish or "nonfoil", self.name))


@dataclass
class Candidate:
    """One source's claim about a card. Orchestrator verifies before saving."""
    source: str
    game: str
    name: str
    set_code: str = ""
    set_name: str = ""
    number: str = ""
    finish: str = ""
    rarity: str = ""
    image_url: str = ""          # original image URL, separate from source_url
    image_rights: str = ""
    language: str = ""
    artwork_id: str = ""
    group_id: str = ""
    source_url: str = ""         # product-page URL
    permissions: str = ""        # permitted-use note for this data
    confidence: float = 0.0
    priority: int = 100  # module priority; lower = primary source wins
    collected_at: float = 0.0
    extra: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


class SourceBlocked(Exception):
    """Source refused/rate-limited/requires manual access. Never bypass."""


class SourceNotEnabled(Exception):
    """Module exists but terms check / configuration not done yet."""


class SourceModule:
    """Plugin contract. Subclasses set the class attributes and lookup()."""
    name = "unnamed"
    games = ()                   # lowercase game names, e.g. ("magic",)
    permitted_use = ""           # plain-words permitted-use notes
    status = "terms-check-required"  # enabled | terms-check-required | disabled
    priority = 100               # lower = tried earlier

    def supports(self, request):
        g = norm(request.game)
        return any(norm(x) == g or (g in ("magic", "magicthegathering", "mtg")
                                    and norm(x) == "magic") for x in self.games)

    def lookup(self, request):
        """Return list[Candidate]. [] = searched, not found.
        Raise SourceBlocked / SourceNotEnabled when not permitted/available."""
        raise NotImplementedError

    def describe(self):
        return {"name": self.name, "games": list(self.games),
                "permitted_use": self.permitted_use, "status": self.status,
                "priority": self.priority}
