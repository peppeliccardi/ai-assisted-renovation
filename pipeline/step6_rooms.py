"""
Step 6 — Room Reconstruction.

Infers rooms from closed polygons formed by wall segments.
For each room computes:
  - polygon (list of [x, y] vertices in meters)
  - area in square meters
  - adjacency to other rooms (via shared wall + door)
  - label (from text annotations via point-in-polygon, optionally LLM)

Updates extracted/geometry.json in place (adds rooms array).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from shapely.geometry import Point

log = logging.getLogger(__name__)

_MIN_ROOM_AREA_SQM = 0.5  # filter wall slivers


def reconstruct_rooms(
    geometry_path: str,
    text_path: str,
    llm_enabled: bool = False,
) -> None:
    from pipeline.io.json_schema import GeometryModel, TextModel, Room
    from pipeline.geometry.graph_utils import find_room_polygons
    from pipeline.geometry.polygon_utils import rooms_are_adjacent, point_in_polygon

    with open(geometry_path) as f:
        geometry = GeometryModel.model_validate(json.load(f))
    with open(text_path) as f:
        text_data = TextModel.model_validate(json.load(f))

    walls_dicts = [w.model_dump() for w in geometry.walls]
    doors_dicts = [d.model_dump() for d in geometry.doors]

    # ------------------------------------------------------------------
    # Find closed polygons from wall network
    # ------------------------------------------------------------------
    polygons = find_room_polygons(walls_dicts)
    log.info("polygonize found %d candidate polygons", len(polygons))

    # Filter small slivers
    room_polygons = [p for p in polygons if p.area >= _MIN_ROOM_AREA_SQM]
    log.info("%d rooms after filtering (area >= %.1f sqm)", len(room_polygons), _MIN_ROOM_AREA_SQM)

    # ------------------------------------------------------------------
    # Build room objects
    # ------------------------------------------------------------------
    rooms_raw = []
    for i, poly in enumerate(room_polygons):
        # Get exterior ring coordinates (exclude closing duplicate)
        coords = list(poly.exterior.coords)[:-1]
        polygon_list = [[round(x, 4), round(y, 4)] for x, y in coords]

        rooms_raw.append({
            "room_id": f"room_{i}",
            "polygon": polygon_list,
            "area_sqm": round(poly.area, 4),
            "adjacent_rooms": [],
            "label": None,
            "_shapely": poly,  # temporary — removed before writing
        })

    # ------------------------------------------------------------------
    # Adjacency detection
    # ------------------------------------------------------------------
    for i, r1 in enumerate(rooms_raw):
        for j, r2 in enumerate(rooms_raw):
            if j <= i:
                continue
            if rooms_are_adjacent(r1["_shapely"], r2["_shapely"], doors_dicts):
                r1["adjacent_rooms"].append(r2["room_id"])
                r2["adjacent_rooms"].append(r1["room_id"])

    # ------------------------------------------------------------------
    # Label assignment — text annotation point-in-polygon
    # ------------------------------------------------------------------
    annotations = text_data.annotations
    for room in rooms_raw:
        poly = room["_shapely"]
        label_tokens = []
        for ann in annotations:
            pt = Point(ann.x, ann.y)
            if poly.contains(pt):
                label_tokens.append(ann.text)
        if label_tokens:
            room["label"] = " ".join(label_tokens)

    # Optional LLM label inference for unlabeled rooms
    if llm_enabled:
        from pipeline.llm.llm_assist import infer_room_names
        clean = [{k: v for k, v in r.items() if k != "_shapely"} for r in rooms_raw]
        clean = infer_room_names(
            clean,
            [a.model_dump() for a in annotations],
            dry_run=False,
        )
        for i, room in enumerate(rooms_raw):
            room["label"] = clean[i].get("label")

    # ------------------------------------------------------------------
    # Remove temporary Shapely objects and write back to geometry.json
    # ------------------------------------------------------------------
    room_models = []
    for room in rooms_raw:
        room_models.append(Room(
            room_id=room["room_id"],
            polygon=room["polygon"],
            area_sqm=room["area_sqm"],
            adjacent_rooms=room["adjacent_rooms"],
            label=room.get("label"),
        ))

    geometry.rooms = room_models

    with open(geometry_path, "w") as f:
        f.write(geometry.model_dump_json(indent=2))

    log.info(
        "Room reconstruction complete: %d rooms, adjacency pairs: %d",
        len(room_models),
        sum(len(r.adjacent_rooms) for r in room_models) // 2,
    )
