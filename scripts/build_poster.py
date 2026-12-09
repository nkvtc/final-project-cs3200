"""Build the print-ready poster PDFs from docs/poster/poster.html.

    python scripts/insights.py       # (re)make the charts the poster uses
    python scripts/build_poster.py   # -> docs/poster/*.pdf

Needs Microsoft Edge (or Chrome) and: pip install playwright
Outputs:
  Poster_48x36.pdf          full size, for the print shop (48 x 36 in)
  Poster_proof_11x17.pdf    same poster shrunk onto one 11 x 17 sheet, to proofread (needs pypdf)
  Poster_panels_letter.pdf  the header and each of the 3 panels on its own letter page (handouts / backup)
"""
import io
import sys
from pathlib import Path

from PIL import Image

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs" / "poster"


def build_html():
    html = (DIR / "poster.html").read_text(encoding="utf-8")
    svg = (DIR / "er_diagram.svg").read_text(encoding="utf-8")
    out = DIR / "_build.html"
    out.write_text(html.replace("%%ER_SVG%%", svg), encoding="utf-8")
    return out


def launch(p):
    try:
        return p.chromium.launch(channel="msedge")
    except Exception:
        return p.chromium.launch(channel="chrome")


def main():
    page_file = build_html()
    with sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page(viewport={"width": 48 * 96, "height": 36 * 96})
        page.goto(page_file.as_uri())
        page.wait_for_load_state("networkidle")

        overflow = page.evaluate("""() => [...document.querySelectorAll('.panel, .body')]
            .filter(e => e.scrollHeight > e.clientHeight + 2).map(e => e.className)""")
        if overflow:
            print("WARNING: text overflows in:", overflow)

        page.pdf(path=str(DIR / "Poster_48x36.pdf"), width="48in", height="36in", print_background=True,
                 prefer_css_page_size=True)
        page.screenshot(path=str(DIR / "poster_preview.png"), scale="css", full_page=True)

        browser.close()

        # one letter page per part (header + 3 panels), from sharp 300-dpi-ish screenshots
        browser = launch(p)
        page = browser.new_page(viewport={"width": 48 * 96, "height": 36 * 96}, device_scale_factor=2)
        page.goto(page_file.as_uri())
        page.wait_for_load_state("networkidle")
        sheets = []
        for sel in [".header", ".panel.left", ".panel.center", ".panel.right"]:
            png = page.locator(sel).screenshot()
            img = Image.open(io.BytesIO(png)).convert("RGB")
            landscape = img.width > img.height
            W, H = (11 * 300, 8.5 * 300) if landscape else (8.5 * 300, 11 * 300)
            margin = 0.3 * 300
            k = min((W - 2 * margin) / img.width, (H - 2 * margin) / img.height)
            img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
            sheet = Image.new("RGB", (int(W), int(H)), "white")
            sheet.paste(img, ((sheet.width - img.width) // 2, (sheet.height - img.height) // 2))
            sheets.append(sheet)
        sheets[0].save(DIR / "Poster_panels_letter.pdf", save_all=True, append_images=sheets[1:], resolution=300)
        browser.close()

    page_file.unlink(missing_ok=True)

    # proof: the vector poster scaled onto one 11 x 17 sheet (landscape), centered
    from pypdf import PdfReader, PdfWriter, Transformation
    src = PdfReader(str(DIR / "Poster_48x36.pdf")).pages[0]
    k = min(17 * 72 / float(src.mediabox.width), 11 * 72 / float(src.mediabox.height))
    dx = (17 * 72 - float(src.mediabox.width) * k) / 2
    dy = (11 * 72 - float(src.mediabox.height) * k) / 2
    out = PdfWriter()
    sheet = out.add_blank_page(width=17 * 72, height=11 * 72)
    sheet.merge_transformed_page(src, Transformation().scale(k).translate(dx, dy))
    out.write(str(DIR / "Poster_proof_11x17.pdf"))
    print("Wrote", ", ".join(p.name for p in sorted(DIR.glob("Poster_*.pdf"))))


if __name__ == "__main__":
    sys.exit(main())
