"""
Step 7 — 3D Reconstruction.

Extrudes walls, floors, and ceilings from normalized geometry.json into 3D meshes.
Uses trimesh. Boolean subtraction for door/window openings requires manifold3d.

Outputs:
  exports/model.glb
  exports/model.obj
"""

from __future__ import annotations

import logging
import math
from pathlib import Path

import numpy as np
import trimesh
import trimesh.creation
import trimesh.transformations as tf

log = logging.getLogger(__name__)

# Check for manifold3d (needed for boolean subtraction)
_MANIFOLD_AVAILABLE = False
try:
    import manifold3d  # noqa: F401
    _MANIFOLD_AVAILABLE = True
    log.info("manifold3d available — door/window openings will be cut")
except ImportError:
    log.warning("manifold3d not installed — walls will be solid (no door/window holes)")


def extrude_walls(
    geometry_path: str,
    output_dir: str,
    wall_height: float = 2.7,
    slab_thickness: float = 0.2,
) -> None:
    import json
    from pipeline.io.json_schema import GeometryModel

    with open(geometry_path) as f:
        geometry = GeometryModel.model_validate(json.load(f))

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    scene = trimesh.Scene()
    wall_meshes = []

    # ------------------------------------------------------------------
    # Wall meshes
    # ------------------------------------------------------------------
    for wall in geometry.walls:
        mesh = _extrude_wall(wall, wall_height)
        if mesh is None:
            continue

        if _MANIFOLD_AVAILABLE:
            mesh = _cut_openings(mesh, wall, geometry.doors, geometry.windows, wall_height)

        scene.add_geometry(mesh, node_name=f"wall_{wall.wall_id}")
        wall_meshes.append(mesh)

    log.info("Created %d wall meshes", len(wall_meshes))

    # ------------------------------------------------------------------
    # Floor and ceiling from room polygons
    # ------------------------------------------------------------------
    if geometry.rooms:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union

        room_polys = [Polygon(r.polygon) for r in geometry.rooms]
        floor_poly = unary_union(room_polys)

        floor_mesh = _extrude_flat_polygon(floor_poly, z=-slab_thickness, height=slab_thickness)
        if floor_mesh:
            scene.add_geometry(floor_mesh, node_name="floor")

        ceiling_mesh = _extrude_flat_polygon(floor_poly, z=wall_height, height=slab_thickness)
        if ceiling_mesh:
            scene.add_geometry(ceiling_mesh, node_name="ceiling")

        log.info("Floor and ceiling meshes created")

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    glb_path = out / "model.glb"
    obj_path = out / "model.obj"

    glb_data = scene.export(file_type="glb")
    with open(glb_path, "wb") as f:
        f.write(glb_data)
    log.info("GLB exported: %s (%d bytes)", glb_path, len(glb_data))

    # OBJ export: merge all geometries
    if wall_meshes:
        combined = trimesh.util.concatenate(wall_meshes)
        combined.export(str(obj_path))
        log.info("OBJ exported: %s", obj_path)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extrude_wall(wall, wall_height: float) -> trimesh.Trimesh | None:
    """
    Extrude a wall segment into a box mesh.
    The wall lies along the X axis in local space; we rotate it into world space.
    """
    x1, y1 = wall.start
    x2, y2 = wall.end
    length = math.hypot(x2 - x1, y2 - y1)
    thickness = wall.thickness if wall.thickness > 0 else 0.2

    if length < 0.01:
        return None

    # Create box: length along X, thickness along Y, height along Z
    box = trimesh.creation.box(extents=[length, thickness, wall_height])

    # Rotate and translate into world position
    angle = math.atan2(y2 - y1, x2 - x1)
    midpoint_x = (x1 + x2) / 2
    midpoint_y = (y1 + y2) / 2

    rot = tf.rotation_matrix(angle, [0, 0, 1])
    trans = tf.translation_matrix([midpoint_x, midpoint_y, wall_height / 2])
    matrix = trans @ rot

    box.apply_transform(matrix)
    return box


def _cut_openings(
    wall_mesh: trimesh.Trimesh,
    wall,
    doors: list,
    windows: list,
    wall_height: float,
) -> trimesh.Trimesh:
    """
    Cut door and window holes from a wall mesh using boolean difference.
    Falls back to original mesh if boolean fails.
    """
    opening_meshes = []

    door_height = wall_height - 0.1  # door almost full height
    x1, y1 = wall.start
    x2, y2 = wall.end
    wall_angle = math.atan2(y2 - y1, x2 - x1)

    for door in doors:
        if door.wall_id != wall.wall_id:
            continue
        cutter = _opening_box(
            door.position, door.width, door_height, 0.0,
            wall.thickness + 0.1, wall_angle,
        )
        if cutter:
            opening_meshes.append(cutter)

    for window in windows:
        if window.wall_id != wall.wall_id:
            continue
        win_height = window.lintel_height - window.sill_height
        cutter = _opening_box(
            window.position, window.width, win_height, window.sill_height,
            wall.thickness + 0.1, wall_angle,
        )
        if cutter:
            opening_meshes.append(cutter)

    if not opening_meshes:
        return wall_mesh

    try:
        result = wall_mesh
        for cutter in opening_meshes:
            result = trimesh.boolean.difference([result, cutter], engine="manifold")
        return result
    except Exception as exc:
        log.warning("Boolean subtraction failed (%s) — keeping solid wall", exc)
        return wall_mesh


def _opening_box(
    position: list[float],
    width: float,
    height: float,
    z_offset: float,
    depth: float,
    wall_angle: float,
) -> trimesh.Trimesh | None:
    """Create a box cutter for a door or window opening."""
    if width <= 0 or height <= 0:
        return None

    box = trimesh.creation.box(extents=[width, depth, height])

    rot = tf.rotation_matrix(wall_angle, [0, 0, 1])
    trans = tf.translation_matrix([position[0], position[1], z_offset + height / 2])
    box.apply_transform(trans @ rot)
    return box


def _extrude_flat_polygon(
    shapely_poly,
    z: float,
    height: float,
) -> trimesh.Trimesh | None:
    """Extrude a Shapely polygon into a flat slab mesh."""
    try:
        from trimesh.creation import extrude_polygon
        slab = extrude_polygon(shapely_poly, height)
        slab.apply_translation([0, 0, z])
        return slab
    except Exception as exc:
        log.warning("Floor/ceiling extrusion failed (%s)", exc)
        return None
