#!/usr/bin/env python3
"""The Crystallography Open Database, from its main site or, when that doesn't answer, its mirror at the University
of Granada (same data and URLs; added 2026-12-03, when the main site was down all evening). Used by
hub/cod_search.py, hub/cif_tool.py and hub/deck.py.

    fetch("1559964.cif")                    -> (bytes, site it came from)
    fetch("result?format=json&formula=...")
"""
import urllib.request

SITES = ["https://www.crystallography.net/cod", "https://qiserver.ugr.es/cod"]
HEADERS = {"User-Agent": "research-control-center/0.1"}


def fetch(path, timeout=20):
    """The first site that answers. Raises the last site's error when none does."""
    error = None
    for site in SITES:
        try:
            req = urllib.request.Request("{}/{}".format(site, path), headers=HEADERS)
            wait = min(timeout, 15) if site == SITES[0] and len(SITES) > 1 else timeout   # don't wait long to fall back
            return urllib.request.urlopen(req, timeout=wait).read(), site
        except Exception as exc:                          # a timeout, refused connection or HTTP error: next site
            error = exc
    raise error


def mirror_note(site):
    """A line for the output when the mirror answered instead of the main site."""
    return "" if site == SITES[0] else "(COD's main site didn't answer; this came from its mirror, {})".format(site)
