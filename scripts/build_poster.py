"""Build the poster print pages (letter size, cut out and glue onto a tri-fold board).

    python scripts/poster_maps.py    # (re)make the two full-page maps (needs the database)
    python scripts/build_poster.py   # -> docs/poster/Poster_print_pages.pdf and Conclusions_print.pdf

Needs Microsoft Edge (or Chrome) and: pip install playwright
Edit the text in docs/poster/print_pages.html and conclusions_print.html.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs" / "poster"


OVERFLOW_JS = """() => [...document.querySelectorAll('.page')].map((pg, i) => {
      const r = pg.getBoundingClientRect();
      const bad = [...pg.querySelectorAll('.cut:not(.figure)')].some(c => c.getBoundingClientRect().bottom > r.bottom - 25
                                                          || c.scrollHeight > c.clientHeight + 2);
      return bad ? i + 1 : null; }).filter(Boolean)"""

JOBS = [("print_pages.html", "Poster_print_pages.pdf"), ("conclusions_print.html", "Conclusions_print.pdf")]


def main():
    svg = (DIR / "er_diagram_print.svg").read_text(encoding="utf-8")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge")
        except Exception:
            browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        for src, out in JOBS:
            page_file = DIR / "_build.html"
            page_file.write_text((DIR / src).read_text(encoding="utf-8").replace("%%ER_SVG%%", svg), encoding="utf-8")
            page.goto(page_file.as_uri())
            page.wait_for_load_state("networkidle")
            page.emulate_media(media="print")
            overflow = page.evaluate(OVERFLOW_JS)
            if overflow:
                print(f"WARNING: {src}: content runs off page(s):", overflow)
            page.pdf(path=str(DIR / out), prefer_css_page_size=True, print_background=True)
            page_file.unlink(missing_ok=True)
            print("Wrote", DIR / out)
        browser.close()


if __name__ == "__main__":
    sys.exit(main())
