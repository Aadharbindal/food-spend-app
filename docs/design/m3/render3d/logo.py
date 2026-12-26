"""Make the app's icon files from the two pictures that logo.html renders.

    python serve.py                      # in this folder, with an empty out/ beside it
    http://127.0.0.1:8791/logo.html      # then, in the console:
        await render({name:'logo-icon'}); await render({name:'logo-cutout', cutout:true, spp:1800})
        await render({name:'splash', cutout:true, time:0, shutter:0}); await film()
    python logo.py                       # needs Pillow; the film: pack_frames.py launch

The mark is a plate cut in half with one half moved, which makes an S.
"""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
OUT = HERE / "out"
ASSETS = HERE.parents[3] / "app" / "assets"
SIZE = 1024
# Android shows the middle 72 of an adaptive icon's 108 dp.
VISIBLE = 72 / 108
# The same shape as in logo.html, in shares of the plate's radius and of the picture.
HOLE = 0.30
HEIGHT = 0.73
LEAN_DEGREES = 20.6
# In one colour the cut is an open line, or the two halves would run together.
GAP = 0.05


def centred(mark: Image.Image, share: float) -> Image.Image:
    """The mark's picture, scaled to `share` of a transparent canvas."""
    side = round(SIZE * share)
    canvas = Image.new("RGBA", (SIZE, SIZE))
    canvas.paste(mark.resize((side, side), Image.LANCZOS), ((SIZE - side) // 2,) * 2)
    return canvas


def one_colour() -> Image.Image:
    """The flat mark in white, for Android's themed icons."""
    scale = 4  # drawn larger, then scaled down for smooth edges
    side = SIZE * scale
    radius = HEIGHT * side / (3 + HOLE)
    hole = HOLE * radius
    shift = (radius + hole) / 2
    gap = GAP * radius / 2
    shape = Image.new("L", (side, side))
    for direction in (-1, 1):  # the left half goes up, the right half goes down
        half = Image.new("L", (side, side))
        draw = ImageDraw.Draw(half)
        x, y = side / 2, side / 2 + direction * shift
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
        draw.ellipse((x - hole, y - hole, x + hole, y + hole), fill=0)
        if direction < 0:
            draw.rectangle((x - gap, 0, side, side), fill=0)
        else:
            draw.rectangle((0, 0, x + gap, side), fill=0)
        shape.paste(255, mask=half)
    shape = shape.rotate(-LEAN_DEGREES, Image.BICUBIC).resize((SIZE, SIZE), Image.LANCZOS)
    mark = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    mark.putalpha(shape)
    return mark


def main() -> None:
    icon = Image.open(OUT / "logo-icon.png").convert("RGB")
    cutout = Image.open(OUT / "logo-cutout.png").convert("RGBA")
    # The opening film's first frame, so that the film goes on from the splash screen.
    splash = Image.open(OUT / "splash.png").convert("RGBA")
    files = {
        "icon.png": icon,
        "splash-icon.png": splash,
        "android-icon-foreground.png": centred(cutout, VISIBLE),
        "android-icon-monochrome.png": centred(one_colour(), VISIBLE),
    }
    for name, picture in files.items():
        picture.save(ASSETS / name, optimize=True)


if __name__ == "__main__":
    main()
