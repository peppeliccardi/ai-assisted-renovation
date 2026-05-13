"""
Step 4 — Scale Normalization.

Infers the pixels-per-meter scale factor using three strategies in priority order:
  1. Dimension annotations from text.json (e.g. "3.40" near a 340px line → 100 px/m)
  2. Known wall thickness (0.2m interior, 0.3m exterior)
  3. Known door width (0.8m standard)

Outputs:
  extracted/scale.json
"""

from __future__ import annotations

import json
import logging
import math
import re
from pathlib import Path

log = logging.getLogger(__name__)

# Standard architectural constants (meters)
_INTERIOR_WALL_THICKNESS_M = 0.15
_EXTERIOR_WALL_THICKNESS_M = 0.30
_STANDARD_DOOR_WIDTH_M = 0.80

# Regex to parse dimension strings: "3.40", "340cm", "3400mm", "3400", "3,40"
_DIM_PATTERN = re.compile(
    r"^(?P<value>[\d]+[.,][\d]+|[\d]{3,4})\s*(?P<unit>cm|mm|m)?$",
    re.IGNORECASE,
)


def infer_scale(text_path: str, walls_path: str, output_path: str) -> float:
    """
    Try each strategy in order. Write scale.json and return pixels_per_meter.
    """
    from pipeline.io.json_schema import TextModel, WallsModel, ScaleModel

    with open(text_path) as f:
        text_data = TextModel.model_validate(json.load(f))
    with open(walls_path) as f:
        walls_data = WallsModel.model_validate(json.load(f))

    # Strategy 1 — dimension annotations
    result = _strategy_dimension_annotation(text_data, walls_data)
    if result:
        px_per_m, confidence = result
        strategy = "dimension_annotation"
        log.info("Scale from dimension annotation: %.2f px/m (confidence: %s)", px_per_m, confidence)
    else:
        # Strategy 2 — wall thickness
        result2 = _strategy_wall_thickness(walls_data)
        if result2:
            px_per_m, confidence = result2
            strategy = "wall_thickness"
            log.info("Scale from wall thickness: %.2f px/m (confidence: %s)", px_per_m, confidence)
        else:
            # Strategy 3 — door width
            result3 = _strategy_door_width(walls_data)
            if result3:
                px_per_m, confidence = result3
                strategy = "door_width"
                log.info("Scale from door width: %.2f px/m (confidence: %s)", px_per_m, confidence)
            else:
                # Last resort: assume 100 DPI equivalent (rough default)
                px_per_m = 100.0
                confidence = "low"
                strategy = "wall_thickness"
                log.warning("All scale strategies failed — using default 100 px/m")

    scale = ScaleModel(
        pixels_per_meter=px_per_m,
        strategy=strategy,
        confidence=confidence,
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(scale.model_dump_json(indent=2))

    return px_per_m


def write_manual_scale(meters_per_pixel: float, output_path: str) -> None:
    """Write a manually specified scale (meters per pixel) to scale.json."""
    from pipeline.io.json_schema import ScaleModel

    # meters_per_pixel → pixels_per_meter
    px_per_m = 1.0 / meters_per_pixel if meters_per_pixel > 0 else 100.0
    scale = ScaleModel(
        pixels_per_meter=px_per_m,
        strategy="manual",
        confidence="high",
    )
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(scale.model_dump_json(indent=2))


# ---------------------------------------------------------------------------
# Strategy implementations
# ---------------------------------------------------------------------------

def _parse_dimension_text(text: str) -> float | None:
    """
    Parse a dimension string to meters.
    Examples: "3.40" → 3.40m, "340" → 3.40m (assume cm if 3-4 digit integer),
    "340cm" → 3.40m, "3400mm" → 3.40m, "3,40" → 3.40m
    """
    text = text.strip().replace(",", ".")
    m = _DIM_PATTERN.match(text)
    if not m:
        return None

    value = float(m.group("value"))
    unit = (m.group("unit") or "").lower()

    if unit == "mm":
        return value / 1000.0
    elif unit == "cm":
        return value / 100.0
    elif unit == "m":
        return value
    else:
        # No unit — heuristic
        if value >= 100:
            return value / 100.0   # assume centimeters (e.g. "340" → 3.40m)
        else:
            return value            # assume meters (e.g. "3.40" → 3.40m)


def _line_length_px(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def _strategy_dimension_annotation(text_data, walls_data) -> tuple[float, str] | None:
    """
    Find dimension annotations close to wall segments and compute scale.
    Returns (pixels_per_meter, confidence) or None.
    """
    if not text_data.annotations or not walls_data.walls:
        return None

    estimates = []

    for ann in text_data.annotations:
        real_m = _parse_dimension_text(ann.text)
        if real_m is None or real_m <= 0:
            continue

        # Find nearest wall segment
        nearest_wall_len_px = None
        min_dist = float("inf")

        for wall in walls_data.walls:
            # Distance from annotation to wall midpoint
            wmx = (wall.x1 + wall.x2) / 2
            wmy = (wall.y1 + wall.y2) / 2
            dist = math.hypot(ann.x - wmx, ann.y - wmy)

            wall_len = _line_length_px(wall.x1, wall.y1, wall.x2, wall.y2)

            if dist < min_dist:
                min_dist = dist
                nearest_wall_len_px = wall_len

        if nearest_wall_len_px and nearest_wall_len_px > 0 and min_dist < 200:
            px_per_m = nearest_wall_len_px / real_m
            if 10 < px_per_m < 10000:  # sanity check
                estimates.append(px_per_m)

    if not estimates:
        return None

    # Median of estimates for robustness
    estimates.sort()
    median = estimates[len(estimates) // 2]
    confidence = "high" if len(estimates) >= 3 else "medium"
    return median, confidence


def _strategy_wall_thickness(walls_data) -> tuple[float, str] | None:
    """
    Infer scale from wall thickness heuristic.
    Interior walls ~0.15m, exterior ~0.30m.
    Use the median wall thickness and match to the standard values.
    """
    if not walls_data.walls:
        return None

    thicknesses = sorted(w.thickness_px for w in walls_data.walls)
    if not thicknesses:
        return None

    median_thickness = thicknesses[len(thicknesses) // 2]
    if median_thickness <= 0:
        return None

    # Decide which standard to use based on rough clustering
    # If median > 2× minimum, assume exterior wall, else interior
    if len(thicknesses) > 1:
        min_thickness = thicknesses[0]
        ratio = median_thickness / max(min_thickness, 1)
        standard_m = _EXTERIOR_WALL_THICKNESS_M if ratio > 1.5 else _INTERIOR_WALL_THICKNESS_M
    else:
        standard_m = _INTERIOR_WALL_THICKNESS_M

    px_per_m = median_thickness / standard_m
    return px_per_m, "medium"


def _strategy_door_width(walls_data) -> tuple[float, str] | None:
    """
    Not directly applicable here since openings aren't passed — placeholder.
    Could be wired through openings_path if needed.
    """
    return None
