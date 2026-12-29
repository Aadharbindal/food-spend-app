"""Packs hometop.src.html (the top of Home: the light of the day and a printed slip) into hometop.html (gitignored), with the style
of preview.src.html. The rest of the screen is a capture of the app with made-up orders.

    python hometop.py <capture.png>
"""

import io
import json
import re
import sys

from build import ASSETS, HERE, WEIGHTS, font, uri
from PIL import Image, ImageDraw, ImageFilter

# Where the plate is on the capture (1080 pixels wide): its middle and how far it reaches.
PLATE, REACH, BELOW = (540, 771), 468, 1262


def webp(image: Image.Image) -> str:
    out = io.BytesIO()
    image.save(out, "WEBP", quality=88)
    return uri(out.getvalue(), "image/webp")


capture = Image.open(sys.argv[1]).convert("RGB")
x, y = PLATE
plate = capture.crop((x - REACH, y - REACH, x + REACH, y + REACH)).convert("RGBA")
mask = Image.new("L", plate.size)
ImageDraw.Draw(mask).ellipse((3, 3, REACH * 2 - 4, REACH * 2 - 4), fill=255)
plate.putalpha(mask.filter(ImageFilter.GaussianBlur(1.2)))
images = {"dish": webp(plate), "rest": webp(capture.crop((0, BELOW, 1080, 2020)))}
for name in ("orb",):
    images[name] = uri((ASSETS / "visuals" / f"{name}.webp").read_bytes(), "image/webp")

style = re.search(r"(?s)<style>(.*?)</style>", (HERE / "preview.src.html").read_text(encoding="utf-8"))[1]
style = style.replace("@@FONTS@@", "\n".join(font(n, w) for n, w in WEIGHTS.items()))
page = (HERE / "hometop.src.html").read_text(encoding="utf-8")
page = page.replace("@@STYLE@@", style).replace("@@IMG@@", json.dumps(images))
(HERE / "hometop.html").write_text(page, encoding="utf-8")
print(f"{len(page) // 1024} KB")
