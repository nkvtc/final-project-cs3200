"""puts the app's insights tab on one page so we could print it

start the app first, then:
    python scripts/insights_print.py   # makes docs/poster/Insights_print.pdf

needs edge or chrome, and playwright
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
        # make the window really tall so the whole tab fits, and 3x so it prints sharp
        pg = b.new_page(viewport={"width": 1500, "height": 4200}, device_scale_factor=3)
        pg.goto(url)
        pg.get_by_text("Where the money went").wait_for(timeout=120000)
        pg.get_by_role("tab", name="Insights").click()
        pg.get_by_text("7. Renters vs. homeowners").wait_for(timeout=240000)
        pg.wait_for_timeout(8000)   # wait for the charts to load
        top = pg.get_by_text("1. Hail and wind storms").first.bounding_box()
        bot = pg.get_by_text("7. Renters vs. homeowners").first.bounding_box()
        main = pg.locator("[data-testid='stMainBlockContainer']").bounding_box()
        png = pg.screenshot(clip={"x": main["x"] + 40, "y": top["y"] - 25,
                                  "width": main["width"] - 80, "height": bot["y"] - top["y"]})
        b.close()
    return Image.open(io.BytesIO(png)).convert("RGB")


def main():
    img = capture()
    W, H, margin = 2550, 3300, 120          # letter size at 300 dpi
    k = min((W - 2 * margin) / img.width, (H - 2 * margin) / img.height)
    img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    page = Image.new("RGB", (W, H), "white")
    page.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
    page.save(OUT, resolution=300)
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
