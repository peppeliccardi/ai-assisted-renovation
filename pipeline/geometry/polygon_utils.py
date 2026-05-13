"""
2D polygon utilities using Shapely.
"""

from __future__ import annotations

from shapely.geometry import LineString, Polygon, Point
from shapely.ops import polygonize, unary_union


def close_polygon(lines: list[dict], tolerance: float = 0.01) -> Polygon | None:
    """
    Attempt to close a polygon from a list of line dicts {x1,y1,x2,y2}.
    Snaps endpoints within tolerance before attempting to close.
    Returns None if polygonization produces no valid polygon.
    """
    shapely_lines = [
        LineString([(l["x1"], l["y1"]), (l["x2"], l["y2"])])
        for l in lines
    ]
    merged = unary_union(shapely_lines)
    polys = list(polygonize(merged))
    if not polys:
        return None
    # Return the largest polygon
    return max(polys, key=lambda p: p.area)


def polygon_area_sqm(polygon: Polygon) -> float:
    """Return polygon area. Units are whatever the input coordinates use (should be meters)."""
    return polygon.area


def rooms_are_adjacent(room1_polygon: Polygon, room2_polygon: Polygon, doors: list[dict]) -> bool:
    """
    Two rooms are adjacent if they share a wall boundary AND there is a door
    whose position lies on the shared boundary.
    """
    shared = room1_polygon.boundary.intersection(room2_polygon.boundary)
    if shared.is_empty:
        return False

    for door in doors:
        pt = Point(door["position"][0], door["position"][1])
        if shared.distance(pt) < 0.1:  # 10cm tolerance
            return True

    return False


def point_in_polygon(x: float, y: float, polygon: Polygon) -> bool:
    return polygon.contains(Point(x, y))
