"""
Step 8 — Export Targets.

Produces from geometry.json:
  exports/model.svg   — 2D floorplan SVG
  exports/model.dxf   — 2D CAD file
  exports/scene.json  — Three.js ObjectLoader scene

GLB and OBJ are produced in step7_reconstruct3d.py.
"""

from __future__ import annotations

import json
import logging
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import ezdxf
from ezdxf import units

log = logging.getLogger(__name__)


def export_all(geometry_path: str, glb_path: str, output_dir: str) -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    export_svg(geometry_path, str(out / "model.svg"))
    export_dxf(geometry_path, str(out / "model.dxf"))
    export_threejs(geometry_path, glb_path, str(out / "scene.json"))


# ---------------------------------------------------------------------------
# SVG export
# ---------------------------------------------------------------------------

def export_svg(geometry_path: str, output_path: str) -> None:
    from pipeline.io.json_schema import GeometryModel

    with open(geometry_path) as f:
        geometry = GeometryModel.model_validate(json.load(f))

    if not geometry.walls:
        log.warning("No walls in geometry — SVG will be empty")

    # Compute bounding box
    all_x = [c for w in geometry.walls for c in [w.start[0], w.end[0]]]
    all_y = [c for w in geometry.walls for c in [w.start[1], w.end[1]]]

    if not all_x:
        all_x = [0, 10]
        all_y = [0, 10]

    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    padding = 0.5  # meters

    # SVG scale: 100 px per meter
    SVG_SCALE = 100

    def mx(x: float) -> float:
        return (x - min_x + padding) * SVG_SCALE

    def my(y: float) -> float:
        # Flip Y (SVG origin top-left)
        return (max_y - y + padding) * SVG_SCALE

    width_px = (max_x - min_x + 2 * padding) * SVG_SCALE
    height_px = (max_y - min_y + 2 * padding) * SVG_SCALE

    svg = ET.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": f"{width_px:.0f}",
        "height": f"{height_px:.0f}",
        "viewBox": f"0 0 {width_px:.0f} {height_px:.0f}",
    })

    # Background
    ET.SubElement(svg, "rect", {
        "width": "100%", "height": "100%", "fill": "white",
    })

    # Room fills
    for room in geometry.rooms:
        points = " ".join(f"{mx(p[0]):.1f},{my(p[1]):.1f}" for p in room.polygon)
        label = room.label or room.room_id
        poly_elem = ET.SubElement(svg, "polygon", {
            "points": points,
            "fill": "#f0ece4",
            "stroke": "#c8b89a",
            "stroke-width": "0.5",
            "opacity": "0.7",
        })
        # Room label at centroid
        cx = sum(p[0] for p in room.polygon) / len(room.polygon)
        cy = sum(p[1] for p in room.polygon) / len(room.polygon)
        text_elem = ET.SubElement(svg, "text", {
            "x": f"{mx(cx):.1f}",
            "y": f"{my(cy):.1f}",
            "text-anchor": "middle",
            "dominant-baseline": "middle",
            "font-size": "12",
            "fill": "#555",
            "font-family": "sans-serif",
        })
        text_elem.text = label

    # Walls
    for wall in geometry.walls:
        thickness_px = max(wall.thickness * SVG_SCALE, 2)
        ET.SubElement(svg, "line", {
            "x1": f"{mx(wall.start[0]):.1f}",
            "y1": f"{my(wall.start[1]):.1f}",
            "x2": f"{mx(wall.end[0]):.1f}",
            "y2": f"{my(wall.end[1]):.1f}",
            "stroke": "#333",
            "stroke-width": f"{thickness_px:.1f}",
            "stroke-linecap": "square",
        })

    # Doors (arc)
    for door in geometry.doors:
        cx, cy = mx(door.position[0]), my(door.position[1])
        r = door.width * SVG_SCALE
        ET.SubElement(svg, "path", {
            "d": f"M {cx:.1f} {cy:.1f} A {r:.1f} {r:.1f} 0 0 1 {cx + r:.1f} {cy:.1f}",
            "fill": "none",
            "stroke": "#4a90d9",
            "stroke-width": "1.5",
            "stroke-dasharray": "4,2",
        })

    # Windows
    for window in geometry.windows:
        cx, cy = mx(window.position[0]), my(window.position[1])
        hw = window.width * SVG_SCALE / 2
        ET.SubElement(svg, "line", {
            "x1": f"{cx - hw:.1f}", "y1": f"{cy:.1f}",
            "x2": f"{cx + hw:.1f}", "y2": f"{cy:.1f}",
            "stroke": "#5ba0e0",
            "stroke-width": "3",
        })

    tree = ET.ElementTree(svg)
    ET.indent(tree, space="  ")
    tree.write(output_path, encoding="unicode", xml_declaration=True)
    log.info("SVG exported: %s", output_path)


# ---------------------------------------------------------------------------
# DXF export
# ---------------------------------------------------------------------------

def export_dxf(geometry_path: str, output_path: str) -> None:
    from pipeline.io.json_schema import GeometryModel

    with open(geometry_path) as f:
        geometry = GeometryModel.model_validate(json.load(f))

    doc = ezdxf.new(dxfversion="R2010")
    doc.units = units.M  # meters

    msp = doc.modelspace()

    # Layers
    doc.layers.add("WALLS", color=7)      # white/black
    doc.layers.add("DOORS", color=5)      # blue
    doc.layers.add("WINDOWS", color=4)    # cyan
    doc.layers.add("ROOMS", color=3)      # green
    doc.layers.add("LABELS", color=2)     # yellow

    # Walls
    for wall in geometry.walls:
        msp.add_line(
            start=(wall.start[0], wall.start[1]),
            end=(wall.end[0], wall.end[1]),
            dxfattribs={"layer": "WALLS", "lineweight": int(wall.thickness * 100)},
        )

    # Doors
    for door in geometry.doors:
        x, y = door.position
        r = door.width
        msp.add_arc(
            center=(x, y),
            radius=r,
            start_angle=0,
            end_angle=90,
            dxfattribs={"layer": "DOORS"},
        )
        msp.add_line(
            start=(x, y),
            end=(x + r, y),
            dxfattribs={"layer": "DOORS"},
        )
        msp.add_line(
            start=(x, y),
            end=(x, y + r),
            dxfattribs={"layer": "DOORS"},
        )

    # Windows
    for window in geometry.windows:
        x, y = window.position
        hw = window.width / 2
        msp.add_line(
            start=(x - hw, y),
            end=(x + hw, y),
            dxfattribs={"layer": "WINDOWS"},
        )

    # Rooms as LWPOLYLINE
    for room in geometry.rooms:
        if len(room.polygon) < 3:
            continue
        pts = [(p[0], p[1]) for p in room.polygon]
        msp.add_lwpolyline(
            pts,
            format="xy",
            close=True,
            dxfattribs={"layer": "ROOMS"},
        )
        # Label at centroid
        cx = sum(p[0] for p in room.polygon) / len(room.polygon)
        cy = sum(p[1] for p in room.polygon) / len(room.polygon)
        label = room.label or room.room_id
        msp.add_text(
            label,
            dxfattribs={
                "layer": "LABELS",
                "height": 0.2,
                "insert": (cx, cy),
            },
        )

    doc.saveas(output_path)
    log.info("DXF exported: %s", output_path)


# ---------------------------------------------------------------------------
# Three.js scene JSON export
# ---------------------------------------------------------------------------

def export_threejs(geometry_path: str, glb_path: str, output_path: str) -> None:
    """
    Export a Three.js ObjectLoader-compatible scene.json.
    References the GLB as the geometry source.
    """
    from pipeline.io.json_schema import GeometryModel

    with open(geometry_path) as f:
        geometry = GeometryModel.model_validate(json.load(f))

    # Compute scene bounds for camera placement
    all_x = [c for w in geometry.walls for c in [w.start[0], w.end[0]]]
    all_y = [c for w in geometry.walls for c in [w.start[1], w.end[1]]]

    center_x = (min(all_x) + max(all_x)) / 2 if all_x else 0
    center_y = (min(all_y) + max(all_y)) / 2 if all_y else 0
    span = max(max(all_x) - min(all_x), max(all_y) - min(all_y)) if all_x else 10
    camera_distance = span * 1.5

    scene = {
        "metadata": {
            "version": 4.6,
            "type": "Object",
            "generator": "ai-assisted-renovation pipeline",
        },
        "geometries": [],
        "materials": [
            {
                "uuid": "mat-walls",
                "type": "MeshLambertMaterial",
                "color": 0xCCBBAA,
                "side": 2,
            },
            {
                "uuid": "mat-floor",
                "type": "MeshLambertMaterial",
                "color": 0xE8DDD0,
                "side": 2,
            },
        ],
        "object": {
            "uuid": "scene-root",
            "type": "Scene",
            "name": "FloorplanScene",
            "children": [
                {
                    "uuid": "ambient-light",
                    "type": "AmbientLight",
                    "color": 0xFFFFFF,
                    "intensity": 0.6,
                },
                {
                    "uuid": "directional-light",
                    "type": "DirectionalLight",
                    "color": 0xFFFFFF,
                    "intensity": 0.8,
                    "position": {"x": 10, "y": 20, "z": 10},
                },
                {
                    "uuid": "glb-model",
                    "type": "GLTFReference",
                    "url": str(Path(glb_path).name),
                    "position": {"x": 0, "y": 0, "z": 0},
                },
            ],
        },
        "camera": {
            "type": "PerspectiveCamera",
            "fov": 45,
            "near": 0.1,
            "far": 1000,
            "position": {
                "x": center_x,
                "y": camera_distance,
                "z": center_y + camera_distance * 0.5,
            },
            "target": {"x": center_x, "y": 0, "z": center_y},
        },
        "floorplan_metadata": {
            "units": geometry.units,
            "wall_count": len(geometry.walls),
            "door_count": len(geometry.doors),
            "window_count": len(geometry.windows),
            "room_count": len(geometry.rooms),
            "rooms": [
                {
                    "id": r.room_id,
                    "label": r.label,
                    "area_sqm": r.area_sqm,
                    "adjacent_rooms": r.adjacent_rooms,
                }
                for r in geometry.rooms
            ],
        },
    }

    with open(output_path, "w") as f:
        json.dump(scene, f, indent=2)

    log.info("Three.js scene.json exported: %s", output_path)
