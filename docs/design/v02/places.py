"""Packs places.src.html (cities and discounts) into places.html (gitignored), with the style of preview.src.html.

    python places.py
"""

import json
import re

from build import ASSETS, DISHES, HERE, font, uri

PICTURES = {
    "homeoff": "tab-home-off", "orders": "tab-orders-off", "orderson": "tab-orders",
    "insights": "tab-insights-off", "insightson": "tab-insights", "ball": "plus-ball", "plus": "plus",
    "orboff": "orb-off",
}
WEIGHTS = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700, "ExtraBold": 800}

style = re.search(r"(?s)<style>(.*?)</style>", (HERE / "preview.src.html").read_text(encoding="utf-8"))[1]
style = style.replace("@@FONTS@@", "\n".join(font(n, w) for n, w in WEIGHTS.items()))
images = {k: uri((ASSETS / "visuals" / f"{v}.webp").read_bytes(), "image/webp") for k, v in PICTURES.items()}
images |= {d: uri((ASSETS / "dishes" / f"{d}.webp").read_bytes(), "image/webp") for d in DISHES}
page = (HERE / "places.src.html").read_text(encoding="utf-8")
page = page.replace("@@STYLE@@", style).replace("@@IMG@@", json.dumps(images))
(HERE / "places.html").write_text(page, encoding="utf-8")
print(f"{len(page) // 1024} KB")
