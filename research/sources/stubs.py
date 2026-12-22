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


class TcgcsvModule(_Stub):
    """TCGplayer-related data only via the existing authorized TCGCSV feed
    (daily catalog/price files CardFlow already uses for beta). Never scrape
    TCGplayer itself. Pricing rules stay CardFlow's (Phase 4)."""
    name = "TCGCSV (authorized feed)"
    games = ("pokemon", "magic", "yu-gi-oh", "one piece")
    permitted_use = ("Existing authorized feed files only; no TCGplayer scraping, "
                     "no bypassing access controls. Feed terms/retention to be "
                     "re-confirmed and recorded before enabling.")
    status = "terms-check-required"
    priority = 20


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
