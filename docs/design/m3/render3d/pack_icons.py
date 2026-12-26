"""Packs the menu's 3D icons into app/assets/visuals.

Usage: python pack_icons.py <folder with gear2.png home2.png receipt2.png bars2.png plus2.png orb.png
plus-ball.png>
The icons come out of icons.html (render at w 512, spp 1100, cutout), the balls out of orb.html
(orb.png) and orb.html#plain (plus-ball.png), 400 px pictures with a transparent background. Each
menu icon also gets a quiet copy, for a tab that is not open. icons.html#plates renders the plates of
the chart on Home, plate.png and plate-picked.png; they are packed when the folder has them.
"""

import sys
from pathlib import Path

from PIL import Image, ImageEnhance

TARGET = Path(__file__).parents[4] / "app" / "assets" / "visuals"
TAB_PX = 144
SETTINGS_PX = 256
PLATE_PX = 192
PLATE_LIGHT = 0.68
MARGIN = 8
SOLID = 20


def cropped(path: Path, size: int) -> Image.Image:
    """The icon without the empty space around it, centred in a square."""
    picture = Image.open(path).convert("RGBA")
    box = picture.getchannel("A").point(lambda alpha: 255 * (alpha > SOLID)).getbbox()
    if box is None:
        raise ValueError(f"{path} is empty")
    icon = picture.crop(box)
    side = max(icon.size) + MARGIN
    square = Image.new("RGBA", (side, side))
    square.paste(icon, ((side - icon.width) // 2, (side - icon.height) // 2))
    return square.resize((size, size), Image.Resampling.LANCZOS)


def plate(path: Path) -> Image.Image:
    """A plate cut out to its edges: the app stacks it by its own size."""
    picture = Image.open(path).convert("RGBA")
    cut = picture.crop(picture.getchannel("A").point(lambda alpha: 255 * (alpha > SOLID)).getbbox())
    height = round(PLATE_PX * cut.height / cut.width)
    return cut.resize((PLATE_PX, height), Image.Resampling.LANCZOS)


def pack_plates(folder: Path) -> None:
    """The plates of a month that is not picked are darker, not see-through: they lie on each other."""
    resting = plate(folder / "plate.png")
    dark = ImageEnhance.Brightness(resting.convert("RGB")).enhance(PLATE_LIGHT).convert("RGBA")
    dark.putalpha(resting.getchannel("A"))
    save(dark, "plate")
    save(plate(folder / "plate-picked.png"), "plate-picked")


def quiet(icon: Image.Image) -> Image.Image:
    alpha = icon.getchannel("A")
    grey = ImageEnhance.Color(icon.convert("RGB")).enhance(0.12)
    dimmed = ImageEnhance.Brightness(grey).enhance(0.72).convert("RGBA")
    dimmed.putalpha(alpha)
    return dimmed


def save(icon: Image.Image, name: str) -> None:
    icon.save(TARGET / f"{name}.webp", quality=92, method=6)


def main(folder: Path) -> None:
    if (folder / "plate.png").exists():
        pack_plates(folder)
    if not (folder / "home2.png").exists():
        return
    for source, name in (("home2", "tab-home"), ("receipt2", "tab-orders"), ("bars2", "tab-insights")):
        icon = cropped(folder / f"{source}.png", TAB_PX)
        save(icon, name)
        save(quiet(icon), f"{name}-off")
    save(cropped(folder / "plus2.png", TAB_PX), "plus")
    save(cropped(folder / "gear2.png", SETTINGS_PX), "gear")
    orb = Image.open(folder / "orb.png").convert("RGBA")
    save(orb, "orb")
    save(quiet(orb), "orb-off")
    save(Image.open(folder / "plus-ball.png").convert("RGBA"), "plus-ball")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
