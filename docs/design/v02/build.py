"""Packs preview.src.html, the fonts and the pictures into one page: preview.html (gitignored).

    python build.py renders

The three pictures come out of ../m3/render3d/icons.html#v2,5,2 (the app needs them twice as large; served by serve.py). The frames of the "You're in" tile are
those of the approved sample, ../m3/all-screens-sample.html (gitignored too; its path may be a second argument).
"""

import base64
import io
import json
import re
import sys
from pathlib import Path

from fontTools import subset
from PIL import Image

HERE = Path(__file__).parent
ASSETS = HERE.parents[2] / "app" / "assets"
EVERY = 4  # of the 288 frames
PICTURES = {
    "envelope": "envelope", "logo": "logo", "letter": "logo-letter", 
    "home": "tab-home", "orders": "tab-orders-off", "insights": "tab-insights-off", "ball": "plus-ball",
    "plus": "plus", "orb": "orb", "orboff": "orb-off", "plate": "plate", "plateon": "plate-picked",
}
DISHES = ["biryani", "butter_chicken", "pizza", "dosa", "coffee_cold", "momos"]


def uri(data: bytes, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"


def rendered(path: Path, width: int, *, square: bool) -> str:
    picture = Image.open(path).convert("RGBA")
    box = picture.getchannel("A").point(lambda a: 255 * (a > 20)).getbbox()
    picture = picture.crop(box)
    if square:
        side = max(picture.size)
        whole = Image.new("RGBA", (side, side))
        whole.paste(picture, ((side - picture.width) // 2, (side - picture.height) // 2))
        picture = whole
    height = round(width * picture.height / picture.width)
    out = io.BytesIO()
    picture.resize((width, height), Image.Resampling.LANCZOS).save(out, "WEBP", quality=92)
    return uri(out.getvalue(), "image/webp")


def font(name: str, weight: int) -> str:
    options = subset.Options(layout_features=["*"])
    face = subset.load_font(ASSETS / "fonts" / f"Geist-{name}.ttf", options)
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=[*range(32, 127), 0x20B9, 0x2019, 0xB7, 0x2013])
    cutter.subset(face)
    out = io.BytesIO()
    face.save(out)
    return f"@font-face{{font-family:Geist;font-weight:{weight};src:url({uri(out.getvalue(), 'font/ttf')})}}"


def main(renders: Path, sample: Path) -> None:
    old = sample.read_text(encoding="utf-8")
    frames = json.loads(re.search(r'\["data:image/webp;base64,[^\]]{100000,}\]', old)[0])[::EVERY]
    water = re.search(r'(?s)id="wf">(.*?)</script>', old)[1]
    # Two neighbouring frames on the graphics card, blended there: nothing is copied while it plays.
    water = water.replace("uniform sampler2D tex;", "uniform sampler2D tex,nextTex;uniform float part;")
    water = water.replace("return texture2D(tex,u)*al;", "return mix(texture2D(tex,u),texture2D(nextTex,u),part)*al;")
    if "nextTex,u" not in water:
        raise ValueError("the sample's water shader has changed")
    images = {k: uri((ASSETS / "visuals" / f"{v}.webp").read_bytes(), "image/webp") for k, v in PICTURES.items()}
    images |= {d: uri((ASSETS / "dishes" / f"{d}.webp").read_bytes(), "image/webp") for d in DISHES}
    # Under the still lies its motion map (../m3/render3d/pack_frames.py): only the picture is shown.
    still = Image.open(ASSETS / "visuals" / "kadhai-still.webp").convert("RGBA")
    out = io.BytesIO()
    still.crop((0, 0, still.width, still.width * 5 // 6)).save(out, "WEBP", quality=92)
    images["kadhai"] = uri(out.getvalue(), "image/webp")
    images["table"] = rendered(renders / "table.png", 1008, square=False)
    images["budget"] = rendered(renders / "budget.png", 948, square=True)
    images["budgeton"] = rendered(renders / "budget-on.png", 948, square=True)
    weights = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700, "ExtraBold": 800}
    page = (HERE / "preview.src.html").read_text(encoding="utf-8")
    for mark, value in {
        "@@FONTS@@": "\n".join(font(n, w) for n, w in weights.items()),
        "@@WF@@": water,
        "@@IMG@@": json.dumps(images),
        "@@TILES@@": json.dumps(frames),
    }.items():
        page = page.replace(mark, value)
    (HERE / "preview.html").write_text(page, encoding="utf-8")
    print(f"{len(page) // 1024} KB, {len(frames)} frames")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else HERE.parent / "m3" / "all-screens-sample.html")
