"""Local before/after screen differences for the "it changed" visual proof."""
from __future__ import annotations

from collections import deque
from typing import Any

from PIL import Image, ImageChops


def diff_boxes(before: Image.Image, after: Image.Image, *, threshold: int = 24,
               downsample: int = 4, min_area: int = 5, limit: int = 5) -> list[dict[str, int]]:
    """Return a few bounding boxes (in the original view coordinates) that changed.

    The detector is deliberately simple and local: downsample, threshold absolute
    luminance difference, connected-component it, and merge near neighbours.
    """
    if before.size != after.size:
        return []
    width, height = before.size
    if width <= 0 or height <= 0:
        return []
    sw, sh = max(1, width // downsample), max(1, height // downsample)
    left = before.convert("L").resize((sw, sh), Image.Resampling.BILINEAR)
    right = after.convert("L").resize((sw, sh), Image.Resampling.BILINEAR)
    diff = ImageChops.difference(left, right)
    raw = diff.tobytes()
    marked = bytearray(1 if value >= threshold else 0 for value in raw)
    if not any(marked):
        return []
    # 8-neighbor connected components, breadth first; the downsampled grid is tiny.
    seen = bytearray(sw * sh)
    boxes: list[tuple[int, int, int, int, int]] = []
    for index in range(sw * sh):
        if not marked[index] or seen[index]:
            continue
        seen[index] = 1
        queue = deque([index])
        minx = maxx = index % sw
        miny = maxy = index // sw
        area = 0
        while queue:
            current = queue.popleft()
            area += 1
            cx, cy = current % sw, current // sw
            if cx < minx: minx = cx
            if cx > maxx: maxx = cx
            if cy < miny: miny = cy
            if cy > maxy: maxy = cy
            for oy in (-1, 0, 1):
                ny = cy + oy
                if ny < 0 or ny >= sh:
                    continue
                for ox in (-1, 0, 1):
                    nx = cx + ox
                    if nx < 0 or nx >= sw:
                        continue
                    nidx = ny * sw + nx
                    if marked[nidx] and not seen[nidx]:
                        seen[nidx] = 1
                        queue.append(nidx)
        if area >= min_area:
            boxes.append((minx, miny, maxx, maxy, area))
    if not boxes:
        return []

    # Merge boxes whose generous neighbourhood overlaps (e.g. one changed line
    # is several glyph components). This makes the highlight readable.
    pad = 6
    merged: list[tuple[int, int, int, int, int]] = []
    for x1, y1, x2, y2, area in sorted(boxes, key=lambda box: -box[4]):
        found = False
        for i, (mx1, my1, mx2, my2, marea) in enumerate(merged):
            if x1 - pad <= mx2 and x2 + pad >= mx1 and y1 - pad <= my2 and y2 + pad >= my1:
                merged[i] = (min(x1, mx1), min(y1, my1), max(x2, mx2), max(y2, my2), marea + area)
                found = True
                break
        if not found:
            merged.append((x1, y1, x2, y2, area))
    merged.sort(key=lambda box: -box[4])
    out: list[dict[str, int]] = []
    for x1, y1, x2, y2, _area in merged[:limit]:
        # Expand a bit and translate back from the reduced grid.
        bx1 = max(0, (x1 - 1) * downsample)
        by1 = max(0, (y1 - 1) * downsample)
        bx2 = min(width, (x2 + 2) * downsample)
        by2 = min(height, (y2 + 2) * downsample)
        out.append({"x": int(bx1), "y": int(by1), "w": int(bx2 - bx1), "h": int(by2 - by1)})
    return out
