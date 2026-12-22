"""Planned source modules. Each stays disabled until its terms/access are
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
    """Phase 4: enabled for PRICING via pricing.py (authorized daily feed,
    terms in SOURCE-REGISTRY.md). Catalog identity still comes from other
    modules; this module returns no catalog candidates. Never scrape
    TCGplayer itself."""
    name = "TCGCSV (authorized feed)"
    games = ("pokemon", "magic", "yu-gi-oh", "one piece")
    permitted_use = ("Authorized daily feed files only; sync once/24h, "
                     "check last-updated.txt, custom User-Agent, 100ms gap, "
                     "store locally, backend only. Permission implicit per "
                     "TCGCSV FAQ. No TCGplayer scraping. Terms checked 2026-12-22.")
    status = "enabled"
    priority = 20

    def lookup(self, request):
        return []  # pricing only (pricing.lookup_price); no catalog claim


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
