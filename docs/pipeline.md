# Floorplan Reconstruction Pipeline

## Goal

Convert a PDF floorplan into a structured 3D representation of the CURRENT apartment state.

Target outputs:

- normalized geometry JSON
- DXF/SVG
- 3D model (GLB)
- browser-renderable scene

This pipeline does NOT perform:
- renovation optimization
- layout redesign
- furniture generation

---

# Pipeline Overview

```text
PDF
→ geometry extraction
→ semantic reconstruction
→ normalized geometry
→ 3D extrusion
→ export
```

---

# Input

## Accepted formats

- PDF (vector preferred)
- scanned PDF
- PNG/JPG floorplans

---

# Step 1 — PDF Classification

Determine whether the PDF is:

## Vector PDF

Characteristics:
- selectable lines/text
- CAD-generated
- scalable without artifacts

Preferred workflow:
PDF → SVG → semantic parsing

## Raster PDF

Characteristics:
- scanned image
- pixel-based
- blurry when zoomed

Workflow:
PDF → image preprocessing → CV extraction

---

# Step 2 — Geometry Extraction

## Target entities

Extract:

- wall candidate lines
- room boundaries
- text labels
- dimensions
- openings

---

# Step 3 — Semantic Reconstruction

Convert raw lines into semantic architectural entities.

## Wall Detection

Heuristics:

- parallel line pairs
- constant thickness
- long collinear segments

Output:

```json
{
  "wall_id": "w1",
  "start": [0,0],
  "end": [4.2,0],
  "thickness": 0.3
}
```

---

## Door Detection

Detect:
- wall interruptions
- swing arcs
- standard door widths

Output:

```json
{
  "door_id": "d1",
  "position": [1.2,0],
  "width": 0.8,
  "orientation": "left"
}
```

---

## Window Detection

Detect:
- perimeter openings
- thin double-line segments

Output:

```json
{
  "window_id": "win1",
  "position": [3.1,0],
  "width": 1.4
}
```

---

# Step 4 — Scale Normalization

Infer real-world scale from:

- dimension annotations
- known wall thickness
- scale labels

Target unit system:

```yaml
units: meters
```

---

# Step 5 — Geometry Normalization

Create canonical geometry representation.

## geometry.json

```json
{
  "walls": [],
  "doors": [],
  "windows": [],
  "rooms": []
}
```

This becomes the SINGLE source of truth.

All downstream exports derive from this file.

---

# Step 6 — Room Reconstruction

Infer rooms from closed polygons.

For each room compute:

- polygon
- area
- adjacency
- openings

Example:

```json
{
  "room_id": "living_room",
  "polygon": [],
  "area_sqm": 23.4
}
```

---

# Step 7 — 3D Reconstruction

Extrude walls from normalized geometry.

Default assumptions:

```yaml
wall_height_m: 2.7
slab_thickness_m: 0.2
```

Generate:
- wall meshes
- floor meshes
- ceiling meshes

---

# Step 8 — Export Targets

## 2D

- SVG
- DXF

## 3D

- GLB
- OBJ
- Three.js scene

---

# Suggested Tech Stack

## PDF Parsing

- PyMuPDF
- pdfplumber

## CV Processing

- OpenCV
- scikit-image

## Geometry

- shapely
- networkx

## DXF

- ezdxf

## 3D

- trimesh
- Blender API
- Three.js

---

# Directory Structure

```text
project/

├── input/
│   ├── floorplan.pdf
│   └── scans/
│
├── extracted/
│   ├── raw_lines.json
│   ├── text.json
│   └── geometry.json
│
├── semantic/
│   ├── walls.json
│   ├── rooms.json
│   └── openings.json
│
├── exports/
│   ├── model.dxf
│   ├── model.svg
│   ├── model.glb
│   └── scene.json
│
└── renders/
```

---

# Reconstruction Principles

## IMPORTANT

The LLM should NEVER directly generate geometry.

Correct architecture:

```text
LLM
→ semantic reasoning

Geometry engine
→ deterministic reconstruction
```

The LLM may:
- classify entities
- resolve ambiguities
- infer room semantics

The geometry engine must:
- validate topology
- maintain metric consistency
- generate meshes

---

# Future Extensions

Possible future modules:

- renovation optimizer
- furniture placement
- lighting simulation
- cost estimation
- ergonomic analysis

These should operate on top of geometry.json.
