"""Where each LED sits around the screen, seen from the front."""

STARTS = ("top-left", "top-right", "bottom-right", "bottom-left", "bottom-center")


CORNERS = ("tl", "tr", "br", "bl")


def _base(top, right, bottom, start):
    return {"top-left": 0, "top-right": top, "bottom-right": top + right,
            "bottom-center": top + right + bottom // 2, "bottom-left": top + right + bottom}[start]


def nudge(lay, corner, step):
    """Move one corner along the strip by a light, clockwise if step is 1. The other three stay put.

    Returns the changed layout, or the same one if a side would run out of lights.
    """
    grows, shrinks = {"tl": ("left", "top"), "tr": ("top", "right"), "br": ("right", "bottom"), "bl": ("bottom", "left")}[corner]
    new = {**lay, grows: lay[grows] + step, shrinks: lay[shrinks] - step}
    if min(new[grows], new[shrinks]) < 1 or max(new[grows], new[shrinks]) > 120:
        return lay
    total = sum(lay[k] for k in ("top", "right", "bottom", "left"))
    offset = _base(lay["top"], lay["right"], lay["bottom"], lay["start"]) + lay["shift"]
    if corner == "tl":              # sides are counted from the top left, so that origin moved
        offset -= step
    shift = (offset - _base(new["top"], new["right"], new["bottom"], new["start"])) % total
    return {**new, "shift": shift - total if shift > total // 2 else shift}


def corner_lights(leds):
    """The lights either side of each corner, as {corner: [index, ...]}."""
    ends = {"tl": (("left", min), ("top", min)), "tr": (("top", max), ("right", min)),
            "br": (("right", max), ("bottom", max)), "bl": (("bottom", min), ("left", max))}
    out = {}
    for corner, pair in ends.items():
        out[corner] = []
        for edge, pick in pair:
            side = [(p, i) for i, (e, p) in enumerate(leds) if e == edge]
            if side:
                out[corner].append(pick(side)[1])
    return out


def build(top, right, bottom, left, start="bottom-center", clockwise=True, shift=0):
    """Return [(edge, position 0..1)] in wiring order. Position runs left-to-right or top-to-bottom."""
    mid = lambda i, n: (i + 0.5) / n
    ring = [("top", mid(i, top)) for i in range(top)]
    ring += [("right", mid(i, right)) for i in range(right)]
    ring += [("bottom", 1 - mid(i, bottom)) for i in range(bottom)]
    ring += [("left", 1 - mid(i, left)) for i in range(left)]
    offset = (_base(top, right, bottom, start) + shift) % max(1, len(ring))
    ring = ring[offset:] + ring[:offset]
    return ring if clockwise else ring[::-1]


def points(leds):
    """(x, y) in 0..1 screen space for each LED."""
    out = []
    for edge, p in leds:
        out.append({"top": (p, 0.0), "bottom": (p, 1.0), "left": (0.0, p), "right": (1.0, p)}[edge])
    return out


def rects(leds, w, h, depth=0.18, inset=(0, 0), align=None):
    """Pixel rectangles (x0, y0, x1, y1) sampled for each LED.

    inset = black bars (x, y) to skip. align = how far in from the screen each strip corner sits,
    in thousandths: {"tl_x": 0, "tl_y": 0, ...}.
    """
    a = {f"{c}_{k}": (align or {}).get(f"{c}_{k}", 0) / 1000 for c in CORNERS for k in "xy"}
    lerp = lambda p, q, k: p + (q - p) * k
    ix, iy = inset
    iw, ih = w - 2 * ix, h - 2 * iy
    counts = {e: max(1, sum(1 for k, _ in leds if k == e)) for e in ("top", "bottom", "left", "right")}
    dx, dy = max(1, round(iw * depth)), max(1, round(ih * depth))
    out = []
    for edge, p in leds:
        half = 0.5 / counts[edge]
        # near, far: this side's two ends along the screen. deep: how far in the strip is at this light.
        near, far, deep = {
            "top": (a["tl_x"], 1 - a["tr_x"], lerp(a["tl_y"], a["tr_y"], p)),
            "bottom": (a["bl_x"], 1 - a["br_x"], lerp(a["bl_y"], a["br_y"], p)),
            "left": (a["tl_y"], 1 - a["bl_y"], lerp(a["tl_x"], a["bl_x"], p)),
            "right": (a["tr_y"], 1 - a["br_y"], lerp(a["tr_x"], a["br_x"], p)),
        }[edge]
        lo, hi = lerp(near, far, p - half), lerp(near, far, p + half)
        if edge in ("top", "bottom"):
            x0 = ix + int(lo * iw + 1e-6)
            x1 = max(x0 + 1, ix + round(hi * iw))
            d = round(deep * ih)
            y0, y1 = (iy + d, iy + d + dy) if edge == "top" else (iy + ih - dy - d, iy + ih - d)
        else:
            y0 = iy + int(lo * ih + 1e-6)
            y1 = max(y0 + 1, iy + round(hi * ih))
            d = round(deep * iw)
            x0, x1 = (ix + d, ix + d + dx) if edge == "left" else (ix + iw - dx - d, ix + iw - d)
        out.append((max(0, x0), max(0, y0), min(w, x1), min(h, y1)))
    return out
