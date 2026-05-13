"""
Graph utilities for wall topology and room polygon extraction.
"""

from __future__ import annotations

import networkx as nx
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union


def build_wall_graph(walls: list[dict]) -> nx.Graph:
    """
    Build an undirected planar graph from wall segments.
    Nodes are wall endpoint tuples (x, y).
    Edges are wall segments.
    """
    G = nx.Graph()
    for wall in walls:
        start = (wall["start"][0], wall["start"][1])
        end = (wall["end"][0], wall["end"][1])
        G.add_edge(start, end, wall_id=wall["wall_id"], thickness=wall.get("thickness", 0.2))
    return G


def find_room_polygons(walls: list[dict]) -> list:
    """
    Use Shapely polygonize to find closed room polygons from wall segments.
    Returns a list of shapely Polygon objects.
    """
    lines = [
        LineString([(w["start"][0], w["start"][1]), (w["end"][0], w["end"][1])])
        for w in walls
    ]
    merged = unary_union(lines)
    polys = list(polygonize(merged))
    return polys
