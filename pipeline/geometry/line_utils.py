"""
2D line geometry utilities.

All functions operate on line dicts with keys {x1, y1, x2, y2}.
"""

from __future__ import annotations

import math
from typing import TypedDict


class Line(TypedDict):
    x1: float
    y1: float
    x2: float
    y2: float


def _line_angle_deg(line: Line) -> float:
    """Angle of line in degrees, normalized to [0, 180)."""
    dx = line["x2"] - line["x1"]
    dy = line["y2"] - line["y1"]
    angle = math.degrees(math.atan2(dy, dx)) % 180
    return angle


def _line_length(line: Line) -> float:
    dx = line["x2"] - line["x1"]
    dy = line["y2"] - line["y1"]
    return math.hypot(dx, dy)


def _line_midpoint(line: Line) -> tuple[float, float]:
    return ((line["x1"] + line["x2"]) / 2, (line["y1"] + line["y2"]) / 2)


def lines_are_parallel(l1: Line, l2: Line, angle_tolerance: float = 3.0) -> bool:
    """
    Return True if l1 and l2 are parallel within angle_tolerance degrees.
    Handles wrap-around near 0°/180°.
    """
    a1 = _line_angle_deg(l1)
    a2 = _line_angle_deg(l2)
    diff = abs(a1 - a2) % 180
    return diff <= angle_tolerance or diff >= (180 - angle_tolerance)


def line_distance(l1: Line, l2: Line) -> float:
    """
    Perpendicular distance between two parallel lines.
    Uses the midpoint of l2 and computes its distance to the infinite line through l1.
    """
    x1, y1, x2, y2 = l1["x1"], l1["y1"], l1["x2"], l1["y2"]
    mx, my = _line_midpoint(l2)

    # Distance from point (mx, my) to line through (x1,y1)-(x2,y2)
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return math.hypot(mx - x1, my - y1)
    return abs(dy * mx - dx * my + x2 * y1 - y2 * x1) / length


def lines_overlap_projection(l1: Line, l2: Line, tolerance: float = 0.0) -> bool:
    """
    Check if two parallel lines have overlapping projections onto their shared axis.
    Used to confirm two parallel lines are wall candidates (not just coincidentally parallel).
    """
    angle = _line_angle_deg(l1)
    # Project onto the dominant axis
    if 45 <= angle < 135:
        # More vertical — project onto Y
        min1, max1 = sorted([l1["y1"], l1["y2"]])
        min2, max2 = sorted([l2["y1"], l2["y2"]])
    else:
        # More horizontal — project onto X
        min1, max1 = sorted([l1["x1"], l1["x2"]])
        min2, max2 = sorted([l2["x1"], l2["x2"]])

    return max1 + tolerance >= min2 and max2 + tolerance >= min1


def snap_endpoints(lines: list[dict], snap_distance: float = 5.0) -> list[dict]:
    """
    Snap near-coincident endpoints together.
    Any two endpoints within snap_distance of each other are merged to their midpoint.
    Modifies a copy of the lines list.
    """
    import copy
    lines = copy.deepcopy(lines)

    endpoints: list[tuple[int, str]] = []  # (line_index, 'start'|'end')
    coords: list[list[float]] = []

    for i, line in enumerate(lines):
        endpoints.append((i, "start"))
        coords.append([line["x1"], line["y1"]])
        endpoints.append((i, "end"))
        coords.append([line["x2"], line["y2"]])

    n = len(coords)
    merged = list(range(n))  # union-find parent

    def find(x: int) -> int:
        while merged[x] != x:
            merged[x] = merged[merged[x]]
            x = merged[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            dx = coords[i][0] - coords[j][0]
            dy = coords[i][1] - coords[j][1]
            if math.hypot(dx, dy) <= snap_distance:
                pi, pj = find(i), find(j)
                if pi != pj:
                    # Merge to midpoint
                    mx = (coords[i][0] + coords[j][0]) / 2
                    my = (coords[i][1] + coords[j][1]) / 2
                    merged[pj] = pi
                    coords[pi] = [mx, my]

    # Apply snapped coordinates back
    for idx, (line_idx, endpoint) in enumerate(endpoints):
        root = find(idx)
        cx, cy = coords[root]
        if endpoint == "start":
            lines[line_idx]["x1"] = cx
            lines[line_idx]["y1"] = cy
        else:
            lines[line_idx]["x2"] = cx
            lines[line_idx]["y2"] = cy

    return lines


def merge_collinear_segments(lines: list[dict], tolerance: float = 2.0) -> list[dict]:
    """
    Merge collinear, overlapping/touching line segments into single longer segments.
    Lines are considered collinear if they are parallel and within `tolerance` distance.
    """
    if not lines:
        return []

    # Group by angle bucket (5-degree bins)
    buckets: dict[int, list[int]] = {}
    for i, line in enumerate(lines):
        angle = _line_angle_deg(line)
        bucket = int(angle / 5) * 5
        buckets.setdefault(bucket, []).append(i)

    used = [False] * len(lines)
    result = []

    for bucket_indices in buckets.values():
        for i in bucket_indices:
            if used[i]:
                continue
            cluster = [lines[i]]
            used[i] = True

            for j in bucket_indices:
                if used[j] or i == j:
                    continue
                candidate = lines[j]
                if (
                    lines_are_parallel(lines[i], candidate, angle_tolerance=2.0)
                    and line_distance(lines[i], candidate) <= tolerance
                    and lines_overlap_projection(lines[i], candidate, tolerance=tolerance)
                ):
                    cluster.append(candidate)
                    used[j] = True

            if len(cluster) == 1:
                result.append(cluster[0])
            else:
                result.append(_merge_cluster(cluster))

    return result


def _merge_cluster(cluster: list[dict]) -> dict:
    """Merge a cluster of collinear lines into one spanning line."""
    # Project all endpoints onto the dominant axis and find min/max
    angle = _line_angle_deg(cluster[0])

    if 45 <= angle < 135:
        # Vertical-ish: use y as primary axis
        all_points = [(l["x1"], l["y1"]) for l in cluster] + [(l["x2"], l["y2"]) for l in cluster]
        min_pt = min(all_points, key=lambda p: p[1])
        max_pt = max(all_points, key=lambda p: p[1])
    else:
        # Horizontal-ish: use x as primary axis
        all_points = [(l["x1"], l["y1"]) for l in cluster] + [(l["x2"], l["y2"]) for l in cluster]
        min_pt = min(all_points, key=lambda p: p[0])
        max_pt = max(all_points, key=lambda p: p[0])

    base = cluster[0]
    return {
        **base,
        "x1": min_pt[0],
        "y1": min_pt[1],
        "x2": max_pt[0],
        "y2": max_pt[1],
    }
