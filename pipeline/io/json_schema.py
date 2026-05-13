"""
Pydantic models for all pipeline JSON contracts.
Every step reads and writes using these models — never raw dicts.
"""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Step 2 — Extraction outputs
# ---------------------------------------------------------------------------

class RawLine(BaseModel):
    id: str
    x1: float
    y1: float
    x2: float
    y2: float
    stroke_width: float = 1.0


class RawLinesModel(BaseModel):
    source_type: Literal["vector", "raster"]
    lines: list[RawLine] = Field(default_factory=list)
    page_width_px: float
    page_height_px: float


class TextAnnotation(BaseModel):
    id: str
    text: str
    x: float
    y: float
    bbox: list[float] = Field(default_factory=list)  # [x0, y0, x1, y1]


class TextModel(BaseModel):
    annotations: list[TextAnnotation] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Step 1 — Classification output
# ---------------------------------------------------------------------------

class ClassificationModel(BaseModel):
    source_type: Literal["vector", "raster"]
    confidence: Literal["high", "medium", "low"] = "high"
    path_element_count: int = 0


# ---------------------------------------------------------------------------
# Step 3 — Semantic intermediate outputs
# ---------------------------------------------------------------------------

class WallCandidate(BaseModel):
    wall_id: str
    # pixel-space coordinates (pre-normalization)
    x1: float
    y1: float
    x2: float
    y2: float
    thickness_px: float


class WallsModel(BaseModel):
    walls: list[WallCandidate] = Field(default_factory=list)


class OpeningCandidate(BaseModel):
    opening_id: str
    type: Literal["door", "window", "unknown"]
    wall_id: str | None = None
    # pixel-space position (midpoint of opening)
    x: float
    y: float
    width_px: float
    orientation: Literal["left", "right", "up", "down", "unknown"] = "unknown"
    # for windows: sill/lintel are in pixel-space y coordinates
    sill_y: float | None = None
    lintel_y: float | None = None


class OpeningsModel(BaseModel):
    openings: list[OpeningCandidate] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Step 4 — Scale output
# ---------------------------------------------------------------------------

class ScaleModel(BaseModel):
    pixels_per_meter: float
    strategy: Literal["dimension_annotation", "wall_thickness", "door_width", "manual"]
    confidence: Literal["high", "medium", "low"] = "medium"


# ---------------------------------------------------------------------------
# Step 5 / canonical geometry.json — source of truth
# ---------------------------------------------------------------------------

class Wall(BaseModel):
    wall_id: str
    start: list[float]   # [x, y] in meters
    end: list[float]     # [x, y] in meters
    thickness: float     # meters


class Door(BaseModel):
    door_id: str
    wall_id: str | None = None
    position: list[float]   # [x, y] in meters (midpoint of opening)
    width: float             # meters
    orientation: Literal["left", "right", "up", "down", "unknown"] = "unknown"


class Window(BaseModel):
    window_id: str
    wall_id: str | None = None
    position: list[float]   # [x, y] in meters (midpoint of opening)
    width: float             # meters
    sill_height: float = 0.9    # meters from floor
    lintel_height: float = 2.1  # meters from floor


class Room(BaseModel):
    room_id: str
    polygon: list[list[float]]  # [[x, y], ...] in meters, closed ring
    area_sqm: float
    adjacent_rooms: list[str] = Field(default_factory=list)
    label: str | None = None     # from text annotation


class GeometryModel(BaseModel):
    units: Literal["meters"] = "meters"
    scale_factor: float   # meters per pixel (1 / pixels_per_meter)
    walls: list[Wall] = Field(default_factory=list)
    doors: list[Door] = Field(default_factory=list)
    windows: list[Window] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
