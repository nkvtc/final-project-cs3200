"""Take high-resolution screenshots of the running app for the poster.

Start the app first (streamlit run app/app.py), then:
    python scripts/app_screenshots.py docs/poster/img
Writes app_*.png plus the cropped versions the poster uses (app_map_crop.png, app_detail_crop.png).
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
URL = "http://localhost:8501"

with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
    pg.goto(URL)
    pg.get_by_text("Where the money went").wait_for(timeout=120000)
    pg.wait_for_timeout(6000)
    pg.add_style_tag(content='header[data-testid="stHeader"]{display:none !important}')

    def to(text, offset=-20):
        pg.evaluate(f"""() => {{ const m = document.querySelector('[data-testid="stMain"]');
            const pick = sel => [...document.querySelectorAll(sel)].find(e => e.innerText && e.innerText.trim() === {text!r} && e.offsetParent);
            const el = pick('h1,h2,h3,h4') || pick('div,p');
            m.scrollBy(0, el.getBoundingClientRect().top + ({offset})); }}""")
        pg.wait_for_timeout(2500)

    # 1. overview: header, stats, extremes
    pg.screenshot(path=OUT / "app_overview.png")
    # 2. the disaster map
    to("Where the money went")
    pg.wait_for_timeout(4000)
    pg.screenshot(path=OUT / "app_map.png", clip={"x": 300, "y": 0, "width": 1200, "height": 720})
    # 3. one disaster in detail (search Katrina, pick the Louisiana row)
    to("All disasters")
    pg.get_by_placeholder("e.g. Ian, Katrina, TX, 4673").fill("Katrina")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(4000)
    to("Hurricane Katrina", -60)
    pg.wait_for_timeout(5000)
    pg.screenshot(path=OUT / "app_detail.png", clip={"x": 300, "y": 0, "width": 1200, "height": 800})
    # 4. query page with a result
    pg.get_by_role("tab", name="Query the database").click()
    pg.wait_for_timeout(2000)
    pg.get_by_role("button", name="Run query").click()
    pg.get_by_text("Download CSV").wait_for(timeout=60000)
    pg.wait_for_timeout(1500)
    to("Query the database", -10)
    pg.screenshot(path=OUT / "app_query.png", clip={"x": 300, "y": 0, "width": 1200, "height": 900})
    b.close()

from PIL import Image  # noqa: E402
Image.open(OUT / "app_map.png").crop((150, 140, 2250, 1270)).save(OUT / "app_map_crop.png")
Image.open(OUT / "app_detail.png").crop((140, 120, 2240, 1180)).save(OUT / "app_detail_crop.png")
for name in ("app_overview.png", "app_map.png", "app_detail.png", "app_query.png"):
    (OUT / name).unlink()
print("ok")
