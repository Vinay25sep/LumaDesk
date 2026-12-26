"""Light patterns. Every function returns an (n, 3) array of display colours in 0..1."""
import numpy as np


def rgb(hex_):
    return np.array([int(hex_[i:i + 2], 16) for i in (1, 3, 5)], float) / 255


def mix(a, b, k):
    k = np.asarray(k, float)[..., None]
    return a * (1 - k) + b * k


def hsv(h, s=1.0, v=1.0):
    h = np.asarray(h, float)[..., None]
    k = np.abs((h + np.array([1.0, 2 / 3, 1 / 3])) % 1 * 6 - 3) - 1
    return v * (1 + s * (np.clip(k, 0, 1) - 1))


def noise(x, t):
    """Smooth pseudo-noise in 0..1 that joins up around the ring (x is 0..1)."""
    a = 2 * np.pi * x
    v = (np.sin(a + t) + np.sin(2 * a - 1.31 * t + 1.7) + np.sin(3 * a + 0.73 * t + 4.1)
         + np.sin(5 * a - 0.57 * t + 2.2)) / 4
    return np.clip(0.5 + 0.75 * v, 0, 1)


def effect(id_, t, x, xy, a, b):
    """t: time already scaled by speed. x: position round the ring. xy: position on screen."""
    n = len(x)
    A, B = rgb(a), rgb(b)
    if id_ == "aurora":
        return mix(A, B, noise(x, t * 0.8)) * (0.25 + 0.75 * noise(x + 0.37, -t * 0.6))[:, None]
    if id_ == "ocean":
        swell = 0.5 + 0.5 * np.sin(2 * np.pi * (2 * x - 0.12 * t) + 1.5 * np.sin(0.3 * t))
        return mix(A, B, swell) * (0.45 + 0.55 * noise(x, t * 0.5))[:, None]
    if id_ == "ember":
        heat = noise(x * 3 % 1, t * 2.3) * 0.6 + noise(x * 7 % 1, -t * 3.1) * 0.4
        return mix(A, B, heat) * (0.3 + 0.7 * heat)[:, None] * (0.45 + 0.55 * xy[:, 1])[:, None]
    if id_ == "sunset":
        drift = 0.12 * np.sin(0.25 * t)
        return mix(A, B, np.clip(xy[:, 1] + drift + 0.1 * (noise(x, t * 0.3) - 0.5), 0, 1))
    if id_ == "rainbow":
        return hsv((x - 0.06 * t) % 1, 0.95)
    if id_ == "breathe":
        k = 0.5 - 0.5 * np.cos(0.7 * t)
        return np.tile(mix(A, B, 0.5 - 0.5 * np.cos(0.35 * t)) * (0.12 + 0.88 * k), (n, 1))
    if id_ == "comet":
        head = 0.12 * t
        tail = np.maximum(np.exp(-((head - x) % 1) * 9), np.exp(-((head + 0.5 - x) % 1) * 9))
        lead = ((head - x) % 1) < ((head + 0.5 - x) % 1)
        return np.where(lead[:, None], A, B) * tail[:, None]
    if id_ == "starlight":
        seed = np.sin(np.arange(n) * 127.1) * 43758.5453
        phase = seed - np.floor(seed)
        tw = np.clip(np.sin(2 * np.pi * (phase + t * (0.05 + 0.09 * phase))), 0, 1) ** 6
        return A * 0.16 + (B - A * 0.16) * tw[:, None]
    raise ValueError(id_)


def music(id_, bands, bass, waves, xy, a, b):
    """bands: 0..1 levels low to high. waves: recent bass levels, newest first."""
    A, B = rgb(a), rgb(b)
    side = np.abs(xy[:, 0] - 0.5) * 2            # 0 centre, 1 edge
    height = 1 - xy[:, 1]                        # 0 bottom, 1 top
    level = float(np.mean(bands))
    if id_ == "spectrum":
        v = np.interp(xy[:, 0], np.linspace(0, 1, len(bands)), bands)
        return mix(A, B, xy[:, 0]) * (0.06 + 0.94 * v)[:, None]
    # Distance from the bottom centre, travelling out along the bottom, up the sides, in along the top.
    path = np.where(xy[:, 1] >= 1, side * 0.25, np.where(xy[:, 1] <= 0, 1 - side * 0.25, 0.25 + 0.5 * height))
    if id_ == "ripple":
        v = np.interp(path, np.linspace(0, 1, len(waves)), waves)
        return mix(A, B, path) * (0.05 + 0.95 * v)[:, None]
    if id_ == "pulse":
        return np.tile(mix(A, B, np.clip(level * 1.4, 0, 1)) * (0.08 + 0.92 * bass), (len(xy), 1))
    if id_ == "meter":
        fill = np.clip((min(1, level * 1.6) - path) * 14, 0, 1)
        return mix(A, B, path) * (0.05 + 0.95 * fill)[:, None]
    raise ValueError(id_)
