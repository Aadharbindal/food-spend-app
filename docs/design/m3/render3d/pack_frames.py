"""Packs a turning object's rendered frames into the one file the app plays (app/assets/visuals).

    uv run --no-project --with opencv-python-headless --with numpy --with pillow \
        python pack_frames.py kadhai <folder of bowl_*.png> ../../../../app/assets/visuals
        python pack_frames.py tile <folder of atile_* and btile_*.png> ../../../../app/assets/visuals
        python pack_frames.py launch <folder of open_*.png> ../../../../app/assets/visuals

One frame is also written alone, as <name>-still.webp, for before the pack has loaded.
Only truly rendered frames are kept. Under each picture lies a small motion map: how far every
part of it moves until the next frame. The app slides the picture along that map between frames,
so the turn is smooth at any speed and never a blend of two pictures.

The file (little-endian), read by app/src/ui/visuals/framePack.ts:
    "FPK1", u32 frames, u16 width, u16 height, u16 mapTop, u16 mapWidth, u16 mapHeight, u16 zero,
    f32 reach (pixels of motion at full scale), u32 offsets[frames + 1], then the WebP frames.
The map is two grey panels side by side, right and down, 128 meaning no motion.
"""

import glob
import io
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from tile_motion import tile_motion

CELL = 8  # one motion map pixel per this many picture pixels
INK = np.array([11, 10, 10])  # the app background, BGR


def sharpen(image, amount, sigma):
    return cv2.addWeighted(image, 1 + amount, cv2.GaussianBlur(image, (0, 0), sigma), -amount, 0)


def kadhai_frames(folder):
    """The bowl: each frame denoised with its motion-aligned neighbours, as spin.py does."""
    files = sorted(glob.glob(f"{folder}/bowl_*.png"))
    count = len(files)
    raw = lru_cache(12)(lambda i: cv2.imread(files[i % count]))
    soft = lru_cache(12)(
        lambda i: cv2.bilateralFilter(cv2.GaussianBlur(raw(i % count), (5, 5), 0), 7, 30, 5)
    )
    grey = lambda i: cv2.cvtColor(soft(i % count), cv2.COLOR_BGR2GRAY)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    height, width = raw(0).shape[:2]
    gy, gx = np.mgrid[0:height, 0:width].astype(np.float32)
    # Outside this ellipse the app shows only its background, so nothing is stored there.
    radius = np.hypot((gx - width / 2) / (width / 2), (gy - height / 2) / (height / 2))
    shown = np.clip((1 - radius) / 0.02, 0, 1)[..., None]

    def frame(i):
        total, weight = raw(i).astype(np.float32), np.ones((height, width, 1), np.float32)
        base = soft(i).astype(np.float32)
        for d in (-2, -1, 1, 2):
            flow = dis.calc(grey(i), grey(i + d), None)
            move = lambda im: cv2.remap(
                im, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
            )
            off = np.abs(move(soft(i + d)).astype(np.float32) - base).max(2, keepdims=True)
            trust = np.exp(-((off / 18) ** 2))
            total += move(raw(i + d)) * trust
            weight += trust
        clean = (total / weight).clip(0, 255).astype(np.uint8)
        clean = sharpen(cv2.fastNlMeansDenoisingColored(clean, None, 3, 3, 3, 9), 0.35, 1.3)
        return (clean * shown + INK * (1 - shown)).astype(np.uint8)

    return [frame(i) for i in range(count)]


def tile_frames(folder):
    """The tile, 288 frames with transparency, cleaned as tiles.py does."""

    def frame(i):
        name = f"btile_{i:03d}.png" if i % 4 else f"atile_{i // 4:02d}.png"
        image = cv2.imread(f"{folder}/{name}", cv2.IMREAD_UNCHANGED)
        colour = cv2.fastNlMeansDenoisingColored(image[..., :3].copy(), None, 2, 3, 5, 11)
        return np.dstack([sharpen(colour, 0.25, 1.1), image[..., 3:]])

    return [frame(i) for i in range(288)]


def launch_frames(folder):
    """The opening film, with transparency (logo.html, `film`)."""

    def frame(file):
        image = cv2.imread(file, cv2.IMREAD_UNCHANGED)
        # The black around the object must not be smoothed into its edge.
        solid = cv2.erode((image[..., 3] > 250).astype(np.uint8), np.ones((3, 3), np.uint8))
        colour = cv2.inpaint(image[..., :3], 1 - solid, 3, cv2.INPAINT_TELEA)
        colour = cv2.fastNlMeansDenoisingColored(colour, None, 5, 5, 5, 13)
        return np.dstack([sharpen(colour, 0.3, 1.2), image[..., 3:]])

    with ThreadPoolExecutor() as threads:
        return list(threads.map(frame, sorted(glob.glob(f"{folder}/open_*.png"))))


def no_maps(frames):
    """No motion between frames: a film at the screen's own pace, with its blur in the frames."""
    height, width = frames[0].shape[:2]
    return [np.zeros((height // CELL, width // CELL, 2), np.float32)] * len(frames)


def flow_maps(frames):
    """By optical flow, for each frame, where to look in it (px) to see what lies one frame ahead."""
    count = len(frames)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    @lru_cache(4)
    def grey(i):
        image = frames[i]
        return cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (5, 5), 0)

    maps = []
    for i in range(count):
        here = grey(i)
        ahead = dis.calc(grey((i + 1) % count), here, None)
        behind = dis.calc(grey((i - 1) % count), here, None)
        flow = cv2.GaussianBlur((ahead - behind) / 2, (0, 0), CELL / 2)
        size = (here.shape[1] // CELL, here.shape[0] // CELL)
        maps.append(cv2.resize(flow, size, interpolation=cv2.INTER_AREA))
    return maps


def pack(frames, maps, quality):
    reach = max(1.0, float(np.ceil(max(np.abs(m).max() for m in maps))))
    height, width = frames[0].shape[:2]
    map_height, map_width = maps[0].shape[:2]
    map_top = -(-height // 16) * 16  # on a WebP block edge, so the two do not bleed together
    blobs = []
    for frame, motion in zip(frames, maps):
        channels = frame.shape[2]
        sheet = np.zeros((map_top + map_height, width, channels), np.uint8)
        sheet[:, :, :3] = INK
        sheet[:height] = frame
        panels = np.hstack([motion[..., 0], motion[..., 1]]) / reach * 127 + 128
        sheet[map_top:, : map_width * 2, :3] = panels.round().clip(1, 255)[..., None]
        if channels == 4:
            sheet[map_top:, :, 3] = 255
        order = [2, 1, 0, 3][:channels]
        blob = io.BytesIO()
        Image.fromarray(sheet[..., order]).save(blob, "WEBP", quality=quality, method=6)
        blobs.append(blob.getvalue())
    count = len(blobs)
    start = 4 + 4 + 12 + 4 + 4 * (count + 1)
    offsets = np.cumsum([start, *map(len, blobs)]).tolist()
    header = b"FPK1" + struct.pack(
        "<I6Hf", count, width, height, map_top, map_width, map_height, 0, reach
    )
    return header + struct.pack(f"<{count + 1}I", *offsets) + b"".join(blobs), blobs


def tile_maps(frames):
    """From the tile's known shape, for each frame, the same as `flow_maps` gives."""
    return [tile_motion(i, frames[0].shape[0], CELL) for i in range(len(frames))]


# How each object is read, how its motion is found, its WebP quality, and the frame that stands for it while still.
KINDS = {
    "kadhai": (kadhai_frames, flow_maps, 74, 0),
    "tile": (tile_frames, tile_maps, 78, 21),
    "launch": (launch_frames, no_maps, 80, 0),
}


def main():
    kind, source, target = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    read, move, quality, still = KINDS[kind]
    frames = read(source)
    data, blobs = pack(frames, move(frames), quality)
    (target / f"{kind}.frames").write_bytes(data)
    (target / f"{kind}-still.webp").write_bytes(blobs[still])
    print(kind, len(frames), "frames", round(len(data) / 1e6, 2), "MB")


main()
