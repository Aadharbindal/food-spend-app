"""Packs account.src.html (the fuller Account) into account.html (gitignored), with the style of preview.src.html.

    python account.py
"""

import json
import re

from build import ASSETS, DISHES, HERE, WEIGHTS, font, uri

PICTURES = {
    "homeoff": "tab-home-off", "orders": "tab-orders-off", "insights": "tab-insights-off", "ball": "plus-ball",
    "plus": "plus", "orb": "orb", "logo": "logo", "gear": "gear", "plate": "budget", "plateon": "budget-on",
}

style = re.search(r"(?s)<style>(.*?)</style>", (HERE / "preview.src.html").read_text(encoding="utf-8"))[1]
style = style.replace("@@FONTS@@", "\n".join(font(n, w) for n, w in WEIGHTS.items()))
images = {k: uri((ASSETS / "visuals" / f"{v}.webp").read_bytes(), "image/webp") for k, v in PICTURES.items()}
images |= {d: uri((ASSETS / "dishes" / f"{d}.webp").read_bytes(), "image/webp") for d in DISHES}
page = (HERE / "account.src.html").read_text(encoding="utf-8")
page = page.replace("@@STYLE@@", style).replace("@@IMG@@", json.dumps(images))
(HERE / "account.html").write_text(page, encoding="utf-8")
print(f"{len(page) // 1024} KB")
