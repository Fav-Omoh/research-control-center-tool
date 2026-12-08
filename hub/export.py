#!/usr/bin/env python3
"""A slide deck as a PDF or a PowerPoint file, saved to ~/Downloads (nothing is opened).

    python3 hub/export.py <deck-id> pdf|pptx      (the hub must be running: the PDF prints its page)

PDF: hub/tools/webpdf (Apple's WebKit, built from app/webpdf.swift) prints ui/deck-print.html, one 16:9 page
per slide, exactly as the viewer shows them. (Not Chrome: started from the app, its updater trips macOS's
app-protection warning.)
PowerPoint: hub/export_pptx.py builds editable slides in the same look (under Anaconda's Python, which has
python-pptx). Both get the deck's current glossary and references first.
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
import deck as decks  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBPDF = os.path.join(HERE, "hub", "tools", "webpdf")
# A Python with python-pptx and Pillow for the PowerPoint export: RCC_PPTX_PYTHON, else a conda install's, else this one.
PPTX_PYTHON = next((p for p in [os.environ.get("RCC_PPTX_PYTHON") or ""] + [os.path.expanduser("~/{}/bin/python".format(d))
                    for d in ("anaconda3", "miniconda3", "miniforge3")] if p and os.path.exists(p)), sys.executable)
AUDIENCE = {"me": "for you", "group": "for advisor or group"}


def filename(deck, ext):
    first = deck["slides"][0]
    name = "{} {} ({}).{}".format(first["title"], first["range"], AUDIENCE.get(deck["audience"], deck["audience"]), ext)
    return re.sub(r'[/:\\\\"*?<>|]+', "-", name)


def export(deck_id, fmt, port=8765):
    deck = board.load(os.path.join(decks.DECKS, deck_id + ".json"), None)
    if not deck or fmt not in ("pdf", "pptx"):
        raise ValueError("No such deck, or an unknown format.")
    decks.finish(deck)                                   # the current glossary and numbered references
    decks.save(deck)
    out = os.path.join(os.path.expanduser("~/Downloads"), filename(deck, fmt))
    part = os.path.join(tempfile.mkdtemp(prefix="rcc-export-"), os.path.basename(out))
    if fmt == "pdf":
        if not os.access(WEBPDF, os.X_OK):
            raise ValueError("PDF export needs hub/tools/webpdf: run app/build.sh.")
        subprocess.run([WEBPDF, "http://127.0.0.1:{}/ui/deck-print.html?id={}".format(port, deck_id), part],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    else:
        r = subprocess.run([PPTX_PYTHON, os.path.join(HERE, "hub", "export_pptx.py"), deck_id, part],
                           capture_output=True, text=True, timeout=240)
        if r.returncode:
            raise ValueError("PowerPoint export failed: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    if not os.path.isfile(part) or os.path.getsize(part) < 2000:
        raise ValueError("The {} came out empty; try again.".format("PDF" if fmt == "pdf" else "PowerPoint file"))
    os.replace(part, out)
    return out


if __name__ == "__main__":
    try:
        print(export(sys.argv[1], sys.argv[2]))
    except (ValueError, IndexError) as exc:
        sys.exit(str(exc) or __doc__)
