"""Regression 2026-12-22: catalog jobs put full set NAME in set_code;
TCGCSV must match by name or group_id, verify/image must accept it."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pricing
from research.base import ResearchRequest, Candidate
from research.orchestrator import verify
from research.images import verify_image

groups = [{"groupId": 17666, "name": "30th Anniversary Edition",
           "abbreviation": "30A"}]
assert pricing._match_group(groups, "30th Anniversary Edition", "") == groups
assert pricing._match_group(groups, "30A", "") == groups
assert pricing._match_group(groups, "", "", 17666) == groups
assert pricing._match_group(groups, "Wrong Set", "") == []

req = ResearchRequest(game="Magic", name="Time Walk",
                      set_code="30th Anniversary Edition", number="83",
                      finish="Normal")
cand = Candidate(source="TCGCSV (authorized feed)", game="Magic",
                 name="Time Walk", set_code="30A",
                 set_name="30th Anniversary Edition", number="83",
                 finish="Normal", image_url="https://example.com/x.jpg")
assert verify(req, cand) == [], verify(req, cand)
ok, reasons = verify_image(req, cand)
assert ok, reasons
print("ALL PASS pollfix")
