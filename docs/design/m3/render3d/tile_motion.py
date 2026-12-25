"""How the tile itself moves in its rendered frames, from the shape and camera in tracer.html.

Optical flow, which serves the kadhai, sees light gliding over the tile's glossy face and takes it
for movement: it would bend the tick and the rim. So the tile's motion is worked out instead, and
the light stays as it was rendered in the nearest frame, as in the approved sample.
"""

import cv2
import numpy as np

FRAMES = 288
ELEVATION, DISTANCE, ZOOM = 0.12, 5.6, 3.1  # the camera: README.md and tracer.html, scene 1
CENTRE = np.array([0, 0.78, 0])


def smax(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.maximum(a, b) + h * h * k * 0.25


def segment(x, y, a, b):
    qx, qy, cx, cy = x - a[0], y - a[1], b[0] - a[0], b[1] - a[1]
    along = np.clip((qx * cx + qy * cy) / (cx * cx + cy * cy), 0, 1)
    return np.hypot(qx - cx * along, qy - cy * along)


def distance(p, turn):
    """`mapTile` of tracer.html: how far points are from the tile's surface."""
    x, y, z = p[..., 0], p[..., 1] - CENTRE[1], p[..., 2]
    c, s = np.cos(turn), np.sin(turn)
    x, z = c * x + s * z, c * z - s * x
    c, s = np.cos(0.1), np.sin(0.1)
    x, y = c * x + s * y, c * y - s * x
    k = 0.62
    square = ((np.abs(x) / k) ** 4.6 + (np.abs(y) / k) ** 4.6) ** (1 / 4.6) * k - k
    wx, wy = square + 0.085, np.abs(z) - 0.17 + 0.085
    body = np.minimum(np.maximum(wx, wy), 0) + np.hypot(np.maximum(wx, 0), np.maximum(wy, 0)) - 0.085
    tick = np.minimum(
        segment(x, y, (-0.26, -0.01), (-0.075, -0.20)), segment(x, y, (-0.075, -0.20), (0.28, 0.20))
    )
    cut = smax(tick - 0.052, 0.115 - z, 0.02)
    return smax(body, -cut, 0.022) * 0.8


EYE = CENTRE + DISTANCE * np.array([0, np.sin(ELEVATION), np.cos(ELEVATION)])
FORWARD = (CENTRE - EYE) / DISTANCE
RIGHT = np.array([1.0, 0, 0])
UP = np.cross(RIGHT, FORWARD)


def project(p, size):
    """World points to pixels, y down."""
    v = p - EYE
    scale = ZOOM * size / (v @ FORWARD)
    return np.stack([size / 2 + (v @ RIGHT) * scale, size / 2 - (v @ UP) * scale], -1)


def tile_motion(index, size, cell):
    """The motion map of frame `index`: where to look in it to see one frame ahead (px)."""
    fine = cell // 2
    centres = (np.arange(size // fine) + 0.5) * fine
    px, py = np.meshgrid(centres, centres)
    ray = (
        FORWARD * ZOOM
        + ((px - size / 2) / size)[..., None] * RIGHT
        + ((size / 2 - py) / size)[..., None] * UP
    )
    ray /= np.linalg.norm(ray, axis=-1, keepdims=True)
    turn, step = 2 * np.pi * index / FRAMES, 2 * np.pi / FRAMES

    travelled = np.full(px.shape, DISTANCE - 1.2)
    for _ in range(90):
        gap = distance(EYE + ray * travelled[..., None], turn)
        travelled += np.where(travelled < DISTANCE + 1.2, gap, 0)
    p = EYE + ray * travelled[..., None]
    solid = np.abs(gap) < 0.004

    c, s = np.cos(step), np.sin(step)
    before = np.stack([c * p[..., 0] + s * p[..., 2], p[..., 1], c * p[..., 2] - s * p[..., 0]], -1)
    motion = (project(before, size) - project(p, size)).astype(np.float32)
    # Round the tile, the nearest bit of it: its outline has to move with it.
    _, nearest = cv2.distanceTransformWithLabels(
        (~solid).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    at = np.zeros((nearest.max() + 1, 2), np.float32)
    at[nearest[solid]] = motion[solid]
    motion = cv2.GaussianBlur(at[nearest], (0, 0), 1)
    return cv2.resize(motion, (size // cell, size // cell), interpolation=cv2.INTER_AREA)
