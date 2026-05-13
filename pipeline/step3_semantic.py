"""
Step 3 — Semantic Reconstruction.

Converts raw line segments into semantic architectural entities:
  - Walls (parallel line pairs with consistent thickness)
  - Doors (wall gaps + swing arcs)
  - Windows (thin double-line segments on perimeter walls)

Outputs:
  semantic/walls.json
  semantic/openings.json
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

log = logging.getLogger(__name__)

# Wall thickness range in pixels (at 300 DPI, ~1cm = 3.5px)
# These defaults work for a typical 1:100 scale floorplan at 300 DPI.
_MIN_WALL_THICKNESS_PX = 8.0   # ~2.3cm at 300 DPI, 1:100
_MAX_WALL_THICKNESS_PX = 120.0  # ~34cm — covers thick exterior walls

# Door width range in pixels (0.7m–1.2m at 300 DPI, 1:100 scale)
_MIN_DOOR_WIDTH_PX = 25.0
_MAX_DOOR_WIDTH_PX = 130.0

# Window: thin double-line, spacing tighter than wall minimum
_MAX_WINDOW_SPACING_PX = 20.0

# Minimum wall length to avoid noise
_MIN_WALL_LENGTH_PX = 40.0


def run_semantic(
    raw_lines_path: str,
    text_path: str,
    output_dir: str,
    llm_enabled: bool = False,
) -> None:
    from pipeline.io.json_schema import (
        RawLinesModel, WallsModel, WallCandidate,
        OpeningsModel, OpeningCandidate,
    )
    from pipeline.geometry.line_utils import lines_are_parallel, line_distance, lines_overlap_projection

    with open(raw_lines_path) as f:
        lines_data = RawLinesModel.model_validate(json.load(f))

    lines = [l.model_dump() for l in lines_data.lines]

    # ------------------------------------------------------------------
    # Wall detection
    # ------------------------------------------------------------------
    walls = _detect_walls(lines)
    log.info("Detected %d walls", len(walls))

    # ------------------------------------------------------------------
    # Opening detection (doors + windows)
    # ------------------------------------------------------------------
    openings = _detect_openings(lines, walls)
    log.info("Detected %d openings (%d doors, %d windows, %d unknown)",
             len(openings),
             sum(1 for o in openings if o["type"] == "door"),
             sum(1 for o in openings if o["type"] == "window"),
             sum(1 for o in openings if o["type"] == "unknown"))

    # ------------------------------------------------------------------
    # Optional LLM disambiguation of unknown openings
    # ------------------------------------------------------------------
    if llm_enabled:
        from pipeline.llm.llm_assist import disambiguate_openings
        openings = disambiguate_openings(openings, dry_run=False)

    # ------------------------------------------------------------------
    # Write outputs
    # ------------------------------------------------------------------
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    walls_model = WallsModel(walls=[WallCandidate(**w) for w in walls])
    with open(out / "walls.json", "w") as f:
        f.write(walls_model.model_dump_json(indent=2))

    openings_model = OpeningsModel(openings=[OpeningCandidate(**o) for o in openings])
    with open(out / "openings.json", "w") as f:
        f.write(openings_model.model_dump_json(indent=2))


def _detect_walls(lines: list[dict]) -> list[dict]:
    """
    Find wall candidates by identifying parallel line pairs with consistent thickness.

    Algorithm:
    1. Bucket lines by angle (5° bins)
    2. Within each bucket, find pairs that are parallel and have spacing in wall range
    3. Each qualifying pair → one wall candidate (midline between the two)
    """
    from pipeline.geometry.line_utils import (
        lines_are_parallel, line_distance, lines_overlap_projection, _line_angle_deg, _line_length
    )

    # Filter very short lines (noise)
    lines = [l for l in lines if _line_length(l) >= _MIN_WALL_LENGTH_PX]

    # Bucket by 5° angle
    buckets: dict[int, list[int]] = {}
    for i, line in enumerate(lines):
        angle = _line_angle_deg(line)
        bucket = int(angle / 5) * 5
        buckets.setdefault(bucket, []).append(i)

    used = set()
    walls = []
    wall_id = 0

    for bucket_indices in buckets.values():
        for i in bucket_indices:
            if i in used:
                continue
            li = lines[i]

            best_partner = None
            best_dist = float("inf")

            for j in bucket_indices:
                if j <= i or j in used:
                    continue
                lj = lines[j]

                if not lines_are_parallel(li, lj, angle_tolerance=5.0):
                    continue

                dist = line_distance(li, lj)
                if not (_MIN_WALL_THICKNESS_PX <= dist <= _MAX_WALL_THICKNESS_PX):
                    continue

                if not lines_overlap_projection(li, lj, tolerance=_MIN_WALL_LENGTH_PX * 0.2):
                    continue

                if dist < best_dist:
                    best_dist = dist
                    best_partner = j

            if best_partner is not None:
                lj = lines[best_partner]
                # Midline between the two parallel lines
                mx1 = (li["x1"] + lj["x1"]) / 2
                my1 = (li["y1"] + lj["y1"]) / 2
                mx2 = (li["x2"] + lj["x2"]) / 2
                my2 = (li["y2"] + lj["y2"]) / 2

                walls.append({
                    "wall_id": f"w{wall_id}",
                    "x1": mx1, "y1": my1,
                    "x2": mx2, "y2": my2,
                    "thickness_px": best_dist,
                })
                wall_id += 1
                used.add(i)
                used.add(best_partner)

    return walls


def _detect_openings(lines: list[dict], walls: list[dict]) -> list[dict]:
    """
    Detect doors and windows by looking for gaps in wall line sequences
    and thin double-line segments.
    """
    from pipeline.geometry.line_utils import (
        lines_are_parallel, line_distance, _line_angle_deg, _line_length
    )
    import math

    openings = []
    opening_id = 0

    # Build a set of wall angles for reference
    wall_angles = {w["wall_id"]: _line_angle_deg(w) for w in walls}

    # Collect all lines grouped by approximate angle
    angle_buckets: dict[int, list[int]] = {}
    for i, line in enumerate(lines):
        angle = _line_angle_deg(line)
        bucket = int(angle / 5) * 5
        angle_buckets.setdefault(bucket, []).append(i)

    # For each wall, look for collinear lines that have a gap between them
    # A gap = two short collinear segments with a break — potential door/window
    for wall in walls:
        wall_angle = _line_angle_deg(wall)
        bucket = int(wall_angle / 5) * 5

        # Gather lines roughly collinear with this wall
        collinear = []
        for i in angle_buckets.get(bucket, []):
            lc = lines[i]
            if (
                lines_are_parallel(wall, lc, angle_tolerance=5.0)
                and line_distance(wall, lc) <= wall["thickness_px"] / 2 + 5
            ):
                collinear.append(lc)

        if len(collinear) < 2:
            continue

        # Sort by position along wall axis
        is_vertical = 45 <= wall_angle < 135
        if is_vertical:
            collinear.sort(key=lambda l: min(l["y1"], l["y2"]))
        else:
            collinear.sort(key=lambda l: min(l["x1"], l["x2"]))

        # Find gaps between consecutive segments
        for k in range(len(collinear) - 1):
            seg_a = collinear[k]
            seg_b = collinear[k + 1]

            if is_vertical:
                gap_start = max(seg_a["y1"], seg_a["y2"])
                gap_end = min(seg_b["y1"], seg_b["y2"])
                gap_mid_x = (seg_a["x1"] + seg_a["x2"] + seg_b["x1"] + seg_b["x2"]) / 4
                gap_mid_y = (gap_start + gap_end) / 2
            else:
                gap_start = max(seg_a["x1"], seg_a["x2"])
                gap_end = min(seg_b["x1"], seg_b["x2"])
                gap_mid_x = (gap_start + gap_end) / 2
                gap_mid_y = (seg_a["y1"] + seg_a["y2"] + seg_b["y1"] + seg_b["y2"]) / 4

            gap_width = gap_end - gap_start
            if gap_width <= 0:
                continue

            if _MIN_DOOR_WIDTH_PX <= gap_width <= _MAX_DOOR_WIDTH_PX:
                opening_type = "door"
            elif gap_width < _MIN_DOOR_WIDTH_PX and gap_width > 5:
                opening_type = "window"
            else:
                opening_type = "unknown"

            openings.append({
                "opening_id": f"o{opening_id}",
                "type": opening_type,
                "wall_id": wall["wall_id"],
                "x": gap_mid_x,
                "y": gap_mid_y,
                "width_px": gap_width,
                "orientation": "unknown",
                "sill_y": None,
                "lintel_y": None,
            })
            opening_id += 1

    return openings
