"""Planned gap-fill modules (TCGCSV is primary). Each stays
disabled until its terms/access are
checked and recorded in SOURCE-REGISTRY.md. A stub never fetches anything;
the orchestrator skips it and flags the job for manual review instead.
"""
from ..base import SourceModule, SourceNotEnabled


class _Stub(SourceModule):
    def lookup(self, request):
        raise SourceNotEnabled(
            f"{self.name} is not enabled yet ({self.status}). "
            "Terms check required before any use.")


class TcgcsvModule(SourceModule):
    """PRIMARY source for identity + price (Dustin 2026-12-22, same as
    current CardFlow): exact product identity from the authorized TCGCSV
    daily feed via pricing.lookup_identity, price via pricing.lookup_price.
    Scryfall/TCGdex/YGOPRODeck/etc. are gap-fill only, enabled
    only after terms checks. Never scrape TCGplayer itself.
    Lorcana/Digimon/Weiss Schwarz/Flesh and Blood/Star Wars Unlimited/
    Dragon Ball are in scope (top ten) but have no TCGCSV category wired
    until the category + terms are verified in SOURCE-REGISTRY.md; until
    then identity/price for them flags manual review, nothing invented."""
    name = "TCGCSV (authorized feed)"
    games = ("pokemon", "magic", "yu-gi-oh", "one piece", "lorcana",
             "digimon", "weiss schwarz", "flesh and blood",
             "star wars unlimited", "dragon ball")
    permitted_use = ("PRIMARY identity+price. Authorized daily feed files "
                     "only; sync once/24h, check last-updated.txt, custom "
                     "User-Agent, 100ms gap, store locally, backend only. "
                     "Permission implicit per TCGCSV FAQ. No TCGplayer "
                     "scraping. Terms checked 2026-12-22.")
    status = "enabled"
    priority = 10  # primary; gap-fill sources come after

    def __init__(self, db_path=None, opener=None):
        self.db_path = db_path
        self.opener = opener

    def lookup(self, request):
        if not self.db_path:
            return []
        import pricing, time
        from ..base import Candidate
        payload = {"game": request.game, "name": request.name,
                   "set_code": request.set_code, "set": request.set_name,
                   "number": request.number, "finish": request.finish,
                   "condition": request.condition}
        r = pricing.lookup_identity(payload, self.db_path, opener=self.opener)
        if not r.get("found"):
            return []  # gap: gap-fill sources / manual review take it from here
        return [Candidate(
            source=self.name, game=request.game, name=r["name"],
            set_code=r.get("set_code", ""), set_name=r.get("set", ""),
            number=str(r.get("number", "")), finish=r.get("finish", ""),
            rarity=r.get("rarity", ""), image_url=r.get("image_url", ""),
            image_rights=r.get("image_rights", ""), language="",
            source_url=r.get("source_url", ""),
            permissions=self.permitted_use, confidence=r.get("confidence", 1.0),
            priority=self.priority,
            collected_at=r.get("collected_at") or time.time(),
            extra={"product_id": r.get("product_id"),
                   "feed_updated": r.get("feed_updated"),
                   "primary": True})]


class TcgdexModule(_Stub):
    name = "TCGdex"
    games = ("pokemon",)
    permitted_use = ("Public Pokémon TCG API/dataset candidate. Access, rate "
                     "limits, retention, and image rights must be checked and "
                     "recorded before enabling.")
    status = "terms-check-required"
    priority = 30


class YgoprodeckModule(_Stub):
    name = "YGOPRODeck"
    games = ("yu-gi-oh",)
    permitted_use = ("Public Yu-Gi-Oh API candidate. Access, rate limits, "
                     "retention, and image rights must be checked and recorded "
                     "before enabling. Exact printed card number identifies reprint.")
    status = "terms-check-required"
    priority = 30


class WebSearchModule(_Stub):
    """Supported web-search tools only (an approved search API/tool), never
    direct scraping of sites that forbid it, never CAPTCHA/auth bypass.
    Disabled until a supported tool is configured with its own key/terms."""
    name = "Web search (supported tools)"
    games = ("pokemon", "magic", "yu-gi-oh", "one piece")
    permitted_use = ("Discovery via supported search tools only; results are "
                     "leads to verify against permitted sources, not bulk "
                     "extraction. No CAPTCHA/auth/rate-limit bypass. "
                     "Disabled until configured.")
    status = "disabled"
    priority = 90


class OnePieceModule(_Stub):
    """One Piece catalog: no source chosen/enabled yet. Pricing is real via
    TCGCSV; catalog identity waits for a permitted source + terms check."""
    name = "One Piece catalog (source TBD)"
    games = ("one piece",)
    permitted_use = ("No catalog source enabled yet. A permitted source's "
                     "access, rate limits, retention, and image rights must "
                     "be checked and recorded in SOURCE-REGISTRY.md before "
                     "enabling. TCGCSV pricing is separate and enabled.")
    status = "terms-check-required"
    priority = 30


class LorcanaModule(_Stub):
    """Lorcana (top-ten scope, 2026-12-22): catalog AND pricing sources both
    wait for terms checks. Nothing fetches until recorded in the registry."""
    name = "Lorcana catalog (source TBD)"
    games = ("lorcana",)
    permitted_use = ("No Lorcana source enabled yet. Catalog source and "
                     "pricing source/category terms must be checked and "
                     "recorded in SOURCE-REGISTRY.md before enabling.")
    status = "terms-check-required"
    priority = 30


def _gap_stub(game_label, game_key, note=""):
    """Gap-fill stub for a top-ten game. TCGCSV is primary;
    this fetches nothing until a permitted source + terms check are
    recorded in SOURCE-REGISTRY.md."""
    return type(game_label.replace(" ", "") + "Module", (_Stub,), {
        "name": f"{game_label} catalog gap-fill (source TBD)",
        "games": (game_key,),
        "permitted_use": ("No gap-fill source enabled yet. TCGCSV feed is "
                          "primary for identity+price once its category for "
                          "this game is verified; any other source needs "
                          "access/rate-limit/retention/image-rights terms "
                          "checked and recorded before enabling. " + note),
        "status": "terms-check-required",
        "priority": 30,
    })


DigimonModule = _gap_stub("Digimon", "digimon")
WeissSchwarzModule = _gap_stub("Weiss Schwarz", "weiss schwarz")
FleshAndBloodModule = _gap_stub("Flesh and Blood", "flesh and blood")
StarWarsUnlimitedModule = _gap_stub("Star Wars Unlimited", "star wars unlimited")
DragonBallModule = _gap_stub(
    "Dragon Ball", "dragon ball",
    "Verify which Dragon Ball game/category (e.g. Super Card Game vs "
    "Fusion World) before wiring - do not guess.")
