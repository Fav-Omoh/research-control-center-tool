#!/usr/bin/env python3
"""List Crystallography Open Database entries for a formula, with how often each source paper
is cited (from Crossref), so "credible, well-cited" is a number rather than a guess.

    python3 hub/cod_search.py "Ba O3 Ti" [--sg "P m -3 m"]

Formula elements are space-separated in alphabetical order, as COD expects ("O3 Sr Ti").
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cod  # noqa: E402  (the main COD site, or its mirror when it's down)


def get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "research-control-center/0.1"})
    return json.load(urllib.request.urlopen(request, timeout=30))


def citations(doi):
    try:
        work = get_json("https://api.crossref.org/works/" + urllib.parse.quote(doi))["message"]
        return work.get("is-referenced-by-count")
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("formula")
    parser.add_argument("--sg", help='space group as COD writes it, e.g. "P m -3 m"')
    args = parser.parse_args()
    try:
        data, site = cod.fetch("result?format=json&formula=" + urllib.parse.quote(args.formula), timeout=30)
    except Exception as exc:
        sys.exit("COD search: neither the main site nor its mirror answered ({})".format(exc))
    rows = json.loads(data)
    if cod.mirror_note(site):
        print(cod.mirror_note(site))
    if args.sg:
        rows = [r for r in rows if (r.get("sg") or "").replace(" ", "") == args.sg.replace(" ", "")]
    cache = {}
    out = []
    for r in rows:
        doi = r.get("doi")
        if doi and doi not in cache:
            cache[doi] = citations(doi)
        out.append((cache.get(doi) if doi else None, r))
    out.sort(key=lambda item: -(item[0] or -1))
    print("{:>6}  {:9} {:10} {:>8} {:>8} {:>6}  {}".format(
        "cites", "COD", "space grp", "a (Å)", "c (Å)", "T (K)", "source"))
    for cites, r in out:
        print("{:>6}  {:9} {:10} {:>8} {:>8} {:>6}  {}; {} {} ({}) doi {}".format(
            "?" if cites is None else cites, r.get("file"), (r.get("sg") or "").replace(" ", ""),
            r.get("a") or "", r.get("c") or "", r.get("celltemp") or "?",
            (r.get("authors") or "")[:40], r.get("journal") or "", r.get("volume") or "",
            r.get("year") or "", r.get("doi") or "none"))


if __name__ == "__main__":
    main()
