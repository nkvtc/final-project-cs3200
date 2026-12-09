"""Print-out of the app's Insights tab (findings 1-6 with their charts) on one letter page.

Start the app first (streamlit run app/app.py), then:
    python scripts/insights_print.py   # -> docs/poster/Insights_print.pdf

Needs Microsoft Edge (or Chrome) and playwright.
"""
import io
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "poster" / "Insights_print.pdf"


def capture(url="http://localhost:8501"):
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="msedge")
        except Exception:
            b = p.chromium.launch(channel="chrome")
        # tall viewport so the whole tab fits without scrolling; 3x for print sharpness
        pg = b.new_page(viewport={"width": 1500, "height": 4200}, device_scale_factor=3)
        pg.goto(url)
        pg.get_by_text("Where the money went").wait_for(timeout=120000)
        pg.get_by_role("tab", name="Insights").click()
        pg.get_by_text("7. Renters vs. homeowners").wait_for(timeout=240000)
        pg.wait_for_timeout(8000)   # let the charts and map finish drawing
        top = pg.get_by_text("1. Hail and wind storms").first.bounding_box()
        bot = pg.get_by_text("7. Renters vs. homeowners").first.bounding_box()
        main = pg.locator("[data-testid='stMainBlockContainer']").bounding_box()
        png = pg.screenshot(clip={"x": main["x"] + 40, "y": top["y"] - 25,
                                  "width": main["width"] - 80, "height": bot["y"] - top["y"]})
        b.close()
    return Image.open(io.BytesIO(png)).convert("RGB")


def main():
    img = capture()
    W, H, margin = 2550, 3300, 120          # letter at 300 dpi, 0.4 in margins
    k = min((W - 2 * margin) / img.width, (H - 2 * margin) / img.height)
    img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    page = Image.new("RGB", (W, H), "white")
    page.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
    page.save(OUT, resolution=300)
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
