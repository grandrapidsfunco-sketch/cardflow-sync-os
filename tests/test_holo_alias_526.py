#!/usr/bin/env python3
"""V0.5.26: Pokémon Holo request verifies a Holofoil feed candidate.

The pricing lookup already translated Holo -> Holofoil and found the
exact product, then research verification rejected it because the
finish alias table lacked holo -> holofoil. Reverse Holo must stay
a different physical finish.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import sync_os
from research.base import ResearchRequest, Candidate
from research.orchestrator import verify

assert sync_os.VERSION == "0.5.26 Alpha"

req = ResearchRequest(
    game="Pokemon", name="Lapras", set_name="XY",
    number="35/108", finish="Holo")
cand = Candidate(
    source="TCGCSV (authorized feed)", game="Pokemon", name="Lapras",
    set_name="XY", number="35/108", finish="Holofoil",
    permissions="test only")
assert verify(req, cand) == [], verify(req, cand)

reverse = Candidate(
    source="TCGCSV (authorized feed)", game="Pokemon", name="Lapras",
    set_name="XY", number="35/108", finish="Reverse Holofoil",
    permissions="test only")
assert verify(req, reverse), "Reverse Holo must not pass as Holo"

print("holo alias 526 PASS")
