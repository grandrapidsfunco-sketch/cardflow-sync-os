"""V0.5.19: downloadable complete activity log.

Dashboard Activity screen shows latest 20; the download must contain
EVERY saved line oldest-first (existing logs preserved), plus any
plain .log files next to the app. Button + endpoint wired in PAGE/H.
"""
import os, sys, tempfile
os.environ["SYNC_OS_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync_os as s

assert s.VERSION == "0.5.20 Alpha"
# More lines than the screen shows, incl. the kind Dustin saw.
for i in range(30):
    s.log("info", f"Working: {i}/30 cards checked")
s.log("error", "Poll failed: HTTP 503")
text = s.activity_log_text()
assert "complete activity log" in text and "Saved activity lines: 31" in text, text[:400]
assert "Working: 0/30 cards checked" in text          # oldest kept
assert "Poll failed: HTTP 503" in text
assert text.index("Working: 0/30") < text.index("Working: 29/30") \
    < text.index("Poll failed")                        # oldest first
# A plain .log file next to the app is included verbatim, not dropped.
probe = os.path.join(s.BASE, "test_activity_probe.log")
try:
    open(probe, "w").write("restart probe line\n")
    assert "restart probe line" in s.activity_log_text()
finally:
    os.remove(probe)
# Button + endpoint present; screen still latest-20 only.
assert "Download complete activity log" in s.PAGE
assert '/api/log/download' in s.PAGE
# Top: original CardFlow logo image + Sync OS text.
assert 'alt="CardFlow"' in s.PAGE and "data:image/webp;base64," in s.PAGE
assert ">Sync OS</h1>" in s.PAGE and "__LOGO__" not in s.PAGE
# Activity card sits directly below Catalog data, above Games/Recent jobs.
assert s.PAGE.index("Catalog data (from CardFlow)") < s.PAGE.index("<h3>Activity</h3>") \
    < s.PAGE.index("Games we cover") < s.PAGE.index("Recent jobs")
assert "LIMIT 20" in open(os.path.join(s.BASE, "sync_os.py")).read()
print("test_activity_log ALL PASS")
