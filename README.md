# AI-Assisted Renovation — Floorplan Reconstruction Pipeline

Converts a PDF floorplan into a structured 3D representation of the current apartment state.

## Outputs

| File | Format | Description |
|------|--------|-------------|
| `extracted/geometry.json` | JSON | Canonical source of truth — walls, doors, windows, rooms in meters |
| `exports/model.glb` | GLB | 3D model (Three.js / Blender compatible) |
| `exports/model.obj` | OBJ | 3D model (universal) |
| `exports/model.svg` | SVG | 2D floorplan vector drawing |
| `exports/model.dxf` | DXF | 2D CAD file (AutoCAD, FreeCAD, etc.) |
| `exports/scene.json` | JSON | Three.js ObjectLoader scene descriptor |

**What this pipeline does NOT do:**
- Renovation optimization
- Layout redesign
- Furniture generation

---

## Architecture

```
PDF / Image
    │
    ▼
Step 1 — Classification       vector PDF → SVG path
                               raster PDF → computer vision
    │
    ▼
Step 2 — Geometry Extraction  lines, text, dimensions, openings
    │
    ▼
Step 3 — Semantic Reconstruction   walls (parallel line pairs)
                                   doors (wall gaps + swing arcs)
                                   windows (perimeter double-lines)
    │
    ▼
Step 4 — Scale Normalization   pixels → meters
    │
    ▼
Step 5 — Geometry Normalization   canonical geometry.json
    │
    ▼
Step 6 — Room Reconstruction   closed polygons, area, adjacency
    │
    ▼
Step 7 — 3D Reconstruction    wall extrusion, floor, ceiling
    │
    ▼
Step 8 — Export               SVG, DXF, GLB, OBJ, Three.js scene
```

### LLM / Geometry separation

The LLM never generates geometry directly.

```
LLM role:
  - classify ambiguous door/window candidates
  - infer room names from OCR-imperfect labels

Geometry engine role (deterministic code):
  - validate topology
  - maintain metric consistency
  - generate meshes
```

LLM calls are fully isolated in `pipeline/llm/llm_assist.py`. All functions default to `dry_run=True` — the pipeline runs completely without an API key.

---

## Installation

Requires Python 3.10+.

```bash
# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

**Optional dependencies:**
- `pytesseract` — OCR for raster PDF text extraction (requires Tesseract binary)
- `manifold3d` — boolean subtraction for door/window holes in 3D meshes (already in requirements.txt)

### Tesseract (for scanned PDFs with text)

```bash
# macOS
brew install tesseract

# Ubuntu/Debian
sudo apt install tesseract-ocr
```

---

## Usage

### Basic

```bash
python run_pipeline.py input/floorplan.pdf
```

### Options

```
python run_pipeline.py <input> [--force] [--scale FLOAT] [--config PATH] [--output-dir PATH]

  input            Path to PDF or image file (PNG, JPG also accepted)
  --force          Re-run all steps even if outputs already exist
  --scale FLOAT    Skip scale inference; provide meters-per-pixel directly
                   Example: --scale 0.01 means 1 pixel = 1 cm
  --config PATH    Path to config.yaml (default: config.yaml)
  --output-dir PATH  Base directory for all outputs (default: current dir)
```

### Examples

```bash
# Run on a vector PDF
python run_pipeline.py input/apartment.pdf

# Re-run everything from scratch
python run_pipeline.py input/apartment.pdf --force

# Manually specify scale (useful when dimension annotations are absent)
# 1 pixel = 0.5 cm → meters_per_pixel = 0.005
python run_pipeline.py input/apartment.pdf --scale 0.005

# Write outputs to a specific directory
python run_pipeline.py input/apartment.pdf --output-dir /tmp/myproject
```

### Restart from a specific step

The pipeline is restartable. Intermediate JSON files in `extracted/` and `semantic/` act as checkpoints. If a step's output file already exists, the step is skipped automatically.

To re-run from Step 3 onward (e.g., after tuning semantic parameters):

```bash
rm semantic/walls.json semantic/openings.json
python run_pipeline.py input/apartment.pdf
```

---

## Configuration

Create `config.yaml` in the project root to override defaults:

```yaml
# 3D reconstruction
wall_height: 2.7         # meters (default: 2.7)
slab_thickness: 0.2      # meters (default: 0.2)

# Geometry snapping
snap_tolerance: 0.01     # meters — endpoints within this distance are snapped (default: 0.01)

# LLM
llm_enabled: false       # set to true to enable door/window disambiguation and room naming
```

---

## Directory Structure

```
ai-assisted-renovation/
│
├── input/                    ← drop your PDF/image here
├── samples/                  ← example inputs for testing
│
├── extracted/                ← pipeline intermediate outputs
│   ├── classification.json   ← Step 1: "vector" or "raster"
│   ├── raw_lines.json        ← Step 2: all extracted line segments (pixel coords)
│   ├── text.json             ← Step 2: text annotations with positions
│   ├── scale.json            ← Step 4: pixels_per_meter + inference strategy
│   └── geometry.json         ← Step 5+6: canonical normalized geometry (meters)
│
├── semantic/                 ← step 3 intermediate outputs (pixel coords)
│   ├── walls.json
│   └── openings.json
│
├── exports/                  ← final deliverables
│   ├── model.glb
│   ├── model.obj
│   ├── model.svg
│   ├── model.dxf
│   └── scene.json
│
├── renders/                  ← future: rendered images
│
├── pipeline/
│   ├── io/
│   │   ├── json_schema.py    ← Pydantic models (all JSON contracts)
│   │   ├── pdf_reader.py     ← PyMuPDF + pdfplumber wrappers
│   │   └── image_reader.py   ← OpenCV preprocessing
│   ├── geometry/
│   │   ├── line_utils.py     ← parallelism, distance, merging, snapping
│   │   ├── polygon_utils.py  ← close_polygon, area, adjacency
│   │   └── graph_utils.py    ← networkx wall graph, polygonize
│   ├── llm/
│   │   └── llm_assist.py     ← ALL LLM calls (isolated, dry_run=True default)
│   ├── step1_classify.py
│   ├── step2_extract_vector.py
│   ├── step2_extract_raster.py
│   ├── step3_semantic.py
│   ├── step4_scale.py
│   ├── step5_normalize.py
│   ├── step6_rooms.py
│   ├── step7_reconstruct3d.py
│   └── step8_export.py
│
├── run_pipeline.py           ← orchestrator entry point
├── config.yaml               ← (optional) override defaults
├── requirements.txt
└── pyproject.toml
```

---

## geometry.json Schema

The canonical output of Step 5/6. All coordinates in meters.

```json
{
  "units": "meters",
  "scale_factor": 0.00423,
  "walls": [
    {
      "wall_id": "w0",
      "start": [0.0, 0.0],
      "end": [4.2, 0.0],
      "thickness": 0.3
    }
  ],
  "doors": [
    {
      "door_id": "o0",
      "wall_id": "w0",
      "position": [1.2, 0.0],
      "width": 0.8,
      "orientation": "unknown"
    }
  ],
  "windows": [
    {
      "window_id": "o1",
      "wall_id": "w0",
      "position": [3.1, 0.0],
      "width": 1.4,
      "sill_height": 0.9,
      "lintel_height": 2.1
    }
  ],
  "rooms": [
    {
      "room_id": "room_0",
      "polygon": [[0,0],[4.2,0],[4.2,3.8],[0,3.8]],
      "area_sqm": 15.96,
      "adjacent_rooms": ["room_1"],
      "label": "living room"
    }
  ]
}
```

---

## Tech Stack

| Layer | Library | Purpose |
|-------|---------|---------|
| PDF parsing | PyMuPDF (`fitz`) | Vector path extraction, page rasterization |
| PDF text | pdfplumber | Accurate text + bounding box extraction |
| Computer vision | OpenCV | HoughLinesP line detection (raster path) |
| Image processing | scikit-image, Pillow | Preprocessing, format support |
| Geometry | Shapely | Polygon operations, polygonize, point-in-polygon |
| Graph | networkx | Wall connectivity graph |
| Data validation | Pydantic v2 | All JSON schemas validated at every step boundary |
| DXF export | ezdxf | CAD file generation |
| 3D meshes | trimesh | Wall extrusion, GLB/OBJ export |
| Boolean 3D | manifold3d | Door/window hole cutting in wall meshes |
| LLM | Anthropic SDK | Optional semantic disambiguation |

---

## Scale Inference

Step 4 tries three strategies in order, using the first that succeeds:

1. **Dimension annotations** — parses numeric text near wall segments (e.g. `3.40`, `340cm`, `3400mm`). Most accurate.
2. **Wall thickness heuristic** — assumes interior walls ≈ 0.15m, exterior ≈ 0.30m. Matches median detected thickness.
3. **Default fallback** — assumes 100 px/m with low confidence. Triggers a warning in logs.

Use `--scale` to bypass inference entirely when the floorplan has no dimension annotations:

```bash
# Scale bar on floorplan reads: 1:100
# At 300 DPI: 1 meter = 118 pixels
# meters_per_pixel = 1/118 ≈ 0.00847
python run_pipeline.py input/floorplan.pdf --scale 0.00847
```

---

## Raster PDF Tuning

Scanned floorplans vary widely in quality. If line detection misses walls or produces noise, tune HoughLinesP parameters by modifying the constants at the top of `pipeline/step2_extract_raster.py`:

```python
_HOUGH_THRESHOLD = 50        # higher = fewer, stronger lines detected
_HOUGH_MIN_LINE_LENGTH = 30  # px — shorter segments ignored
_HOUGH_MAX_LINE_GAP = 10     # px — larger gaps bridged into one line
```

Or expose them via `config.yaml` (requires minor wiring in `run_pipeline.py`).

---

## LLM Integration

Disabled by default (`llm_enabled: false` in config).

When enabled, the LLM (Claude) assists with:
- **Opening disambiguation** — classifies ambiguous wall gaps as door or window
- **Room naming** — assigns semantic labels to rooms where OCR text is absent or garbled

Enable via config:

```yaml
llm_enabled: true
```

Requires `ANTHROPIC_API_KEY` environment variable:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python run_pipeline.py input/floorplan.pdf
```

The deterministic pipeline produces complete output without LLM. Enable it only to improve classification accuracy on ambiguous inputs.

---

## Future Extensions

These modules are planned to operate on top of `geometry.json`:

- Renovation optimizer
- Furniture placement
- Lighting simulation
- Cost estimation
- Ergonomic analysis

`geometry.json` is the stable interface. Future modules read it; they do not modify the reconstruction pipeline.

---

## Logs

Pipeline logs to both stderr and `pipeline.log` in the project root. Each run appends to the log file.

```bash
# Follow live
tail -f pipeline.log

# Check scale inference result
grep "Scale from" pipeline.log
```
