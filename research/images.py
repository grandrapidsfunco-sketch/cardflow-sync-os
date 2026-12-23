"""Image references: every catalog record attempts an original image URL
from a permitted source, kept separate from the product-page URL.

Rules (Dustin, 2026-12-22):
- Attempt an image URL for every catalog record; missing = flagged, never
  filled with a wrong-card image.
- The image must verify against the exact card: name, set, collector
  number, language, and artwork identity where the source provides it.
- A verified image reference is reused, not re-searched.
- Broken links are checked and recovered by re-researching permitted
  sources; the old broken URL is never silently kept as verified.
- Download / store / display the image itself only where rights permit.
  Default is reference-only: we save the URL + rights status, not the file.
- References are returned to CardFlow as their own fields, separate from
  the product-page URL.
"""
import time, urllib.request, urllib.error
from urllib.parse import urlparse
from .base import norm

IMAGE_FIELDS = ("original_image_url", "image_source", "image_rights",
                "image_verified", "image_verification", "image_language",
                "image_artwork_id", "image_last_checked", "image_status")


def empty_image_ref(status="missing", note="No permitted source supplied an image URL yet."):
    return {"original_image_url": "", "image_source": "",
            "image_rights": "reference only - do not download/store/display "
                            "unless rights permit",
            "image_verified": False, "image_verification": note,
            "image_language": "", "image_artwork_id": "",
            "image_last_checked": 0, "image_status": status,
            "image_attempted_at": time.time()}


def verify_image(request, cand):
    """Check a candidate's image claim against the exact requested card.
    Returns (ok, reasons). Identity comes from the candidate's own verified
    fields; artwork/language must agree when either side states them."""
    reasons = []
    url = (getattr(cand, "image_url", "") or "").strip()
    if not url:
        return False, ["no image URL supplied"]
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        reasons.append("image URL is not a valid http(s) URL")
    if cand.source_url and norm(url) == norm(cand.source_url):
        reasons.append("image URL is the product-page URL, not an image")
    if norm(cand.name) != norm(request.name):
        reasons.append("image card name does not match request")
    wanted={norm(x) for x in (request.set_code,getattr(request,"set_name","")) if norm(x)}
    have={norm(x) for x in (cand.set_code,getattr(cand,"set_name","")) if norm(x)}
    if wanted and have and not (wanted & have):
        reasons.append("image set does not match request")
    if request.number and norm(cand.number) != norm(request.number):
        reasons.append("image collector number does not match request")
    req_lang = norm(getattr(request, "language", ""))
    cand_lang = norm(getattr(cand, "language", ""))
    if req_lang and cand_lang and req_lang != cand_lang:
        reasons.append("image language does not match request")
    req_art = norm(getattr(request, "artwork_id", ""))
    cand_art = norm(getattr(cand, "artwork_id", ""))
    if req_art and cand_art and req_art != cand_art:
        reasons.append("image artwork does not match request")
    return (not reasons), reasons


def image_ref_from_candidate(request, cand):
    ok, reasons = verify_image(request, cand)
    if not ok:
        ref = empty_image_ref(status="rejected",
                              note="Image rejected: " + "; ".join(reasons) + ".")
        ref["image_source"] = cand.source
        return ref
    return {"original_image_url": cand.image_url.strip(),
            "image_source": cand.source,
            "image_rights": cand.image_rights or
                "reference only - do not download/store/display unless rights permit",
            "image_verified": True,
            "image_verification": "Exact card/set/number"
                + ("/language" if getattr(cand, "language", "") else "")
                + ("/artwork" if getattr(cand, "artwork_id", "") else "")
                + " verified against source record.",
            "image_language": getattr(cand, "language", "") or "",
            "image_artwork_id": getattr(cand, "artwork_id", "") or "",
            "image_last_checked": time.time(), "image_status": "verified",
            "image_attempted_at": time.time()}


def pick_image_ref(request, exact_candidates):
    """Attempt an image for every record: first verified image among the
    exact-printing candidates, in confidence order. None verified = flagged
    missing/rejected, never a wrong image."""
    rejected = []
    for cand in exact_candidates:
        if not (getattr(cand, "image_url", "") or "").strip():
            continue
        ref = image_ref_from_candidate(request, cand)
        if ref["image_verified"]:
            return ref
        rejected.append(ref["image_verification"])
    if rejected:
        return empty_image_ref(status="rejected", note=" ".join(rejected))
    return empty_image_ref()


def check_image_link(url, opener=None, timeout=10):
    """Broken-link check without downloading/storing the image: HEAD first,
    tiny ranged GET only if HEAD is refused. Returns (ok, status_note)."""
    if not url:
        return False, "no image URL"
    open_fn = opener or urllib.request.urlopen
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method)
        req.add_header("User-Agent",
                       "CardFlowSyncOS/0.5.22 (Grand Rapids Fun Co.; image link check)")
        if method == "GET":
            req.add_header("Range", "bytes=0-0")
        try:
            with open_fn(req, timeout=timeout) as r:
                code = getattr(r, "status", 200) or 200
                ctype = ""
                try:
                    ctype = r.headers.get_content_type()
                except Exception:
                    pass
                if code >= 400:
                    return False, f"HTTP {code}"
                if ctype and not ctype.startswith("image/"):
                    return False, f"not an image (content-type {ctype})"
                return True, f"HTTP {code}"
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 501):
                continue  # some CDNs refuse HEAD; try ranged GET
            return False, f"HTTP {e.code}"
        except Exception as e:
            return False, f"unreachable: {e}"
    return False, "link check refused"
