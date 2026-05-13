"""
Step 5 — Geometry Normalization.

Converts all pixel-space coordinates to meters using the computed scale factor.
Snaps coordinates to 1cm grid to prevent floating-point drift.
Validates topology (wall endpoint connectivity).

Produces the canonical extracted/geometry.json — the single source of truth.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

log = logging.getLogger(__name__)

_SNAP_RESOLUTION_M = 0.01  # 1cm grid


def normalize_geometry(
    walls_path: str,
    openings_path: str,
    scale_path: str,
    output_path: str,
    snap_tolerance: float = 0.05,
) -> None:
    from pipeline.io.json_schema import (
        WallsModel, OpeningsModel, ScaleModel, GeometryModel,
        Wall, Door, Window,
    )

    with open(walls_path) as f:
        walls_data = WallsModel.model_validate(json.load(f))
    with open(openings_path) as f:
        openings_data = OpeningsModel.model_validate(json.load(f))
    with open(scale_path) as f:
        scale_data = ScaleModel.model_validate(json.load(f))

    px_per_m = scale_data.pixels_per_meter
    scale_factor = 1.0 / px_per_m  # meters per pixel

    def to_m(px: float) -> float:
        return _snap(px * scale_factor)

    def _snap(v: float) -> float:
        return round(v / _SNAP_RESOLUTION_M) * _SNAP_RESOLUTION_M

    # ------------------------------------------------------------------
    # Convert walls
    # ------------------------------------------------------------------
    walls = []
    for i, w in enumerate(walls_data.walls):
        wall = Wall(
            wall_id=w.wall_id,
            start=[to_m(w.x1), to_m(w.y1)],
            end=[to_m(w.x2), to_m(w.y2)],
            thickness=_snap(w.thickness_px * scale_factor),
        )
        walls.append(wall)

    log.info("Normalized %d walls to meters", len(walls))

    # ------------------------------------------------------------------
    # Convert openings
    # ------------------------------------------------------------------
    doors = []
    windows = []
    door_id = 0
    window_id = 0

    for opening in openings_data.openings:
        if opening.type == "door":
            doors.append(Door(
                door_id=opening.opening_id,
                wall_id=opening.wall_id,
                position=[to_m(opening.x), to_m(opening.y)],
                width=_snap(opening.width_px * scale_factor),
                orientation=opening.orientation,
            ))
            door_id += 1
        elif opening.type == "window":
            windows.append(Window(
                window_id=opening.opening_id,
                wall_id=opening.wall_id,
                position=[to_m(opening.x), to_m(opening.y)],
                width=_snap(opening.width_px * scale_factor),
            ))
            window_id += 1
        # unknown openings are dropped at this stage

    log.info("Normalized %d doors and %d windows", len(doors), len(windows))

    # ------------------------------------------------------------------
    # Topology validation — warn on disconnected endpoints
    # ------------------------------------------------------------------
    _validate_topology(walls, snap_tolerance)

    # ------------------------------------------------------------------
    # Write geometry.json (rooms populated in step 6)
    # ------------------------------------------------------------------
    geometry = GeometryModel(
        scale_factor=scale_factor,
        walls=walls,
        doors=doors,
        windows=windows,
        rooms=[],
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(geometry.model_dump_json(indent=2))

    log.info("geometry.json written: %d walls, %d doors, %d windows", len(walls), len(doors), len(windows))


def _validate_topology(walls: list, snap_tolerance: float) -> None:
    """
    Warn if any wall endpoint is not within snap_tolerance of another wall endpoint.
    (Isolated endpoints usually indicate missed line merges or scale errors.)
    """
    endpoints = []
    for wall in walls:
        endpoints.append((wall.start[0], wall.start[1], wall.wall_id, "start"))
        endpoints.append((wall.end[0], wall.end[1], wall.wall_id, "end"))

    isolated = []
    for i, (x1, y1, wid, pos) in enumerate(endpoints):
        connected = False
        for j, (x2, y2, _, _) in enumerate(endpoints):
            if i == j:
                continue
            if math.hypot(x1 - x2, y1 - y2) <= snap_tolerance:
                connected = True
                break
        if not connected:
            isolated.append((wid, pos, x1, y1))

    if isolated:
        log.warning(
            "%d isolated wall endpoints (may be exterior wall termini — verify scale): %s",
            len(isolated),
            [(w, p) for w, p, _, _ in isolated[:5]],
        )
