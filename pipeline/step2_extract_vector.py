"""
Step 2 (vector path) — Extract geometry from a vector PDF.

Uses PyMuPDF page.get_drawings() for line/path data and pdfplumber for text.

Outputs:
  extracted/raw_lines.json
  extracted/text.json
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def extract_from_vector(pdf_path: str, output_dir: str) -> None:
    import fitz
    from pipeline.io.pdf_reader import load_pdf, extract_svg_paths, extract_text_annotations, page_dimensions
    from pipeline.io.json_schema import RawLinesModel, RawLine, TextModel, TextAnnotation
    from pipeline.geometry.line_utils import snap_endpoints, merge_collinear_segments

    doc = load_pdf(pdf_path)
    page_w, page_h = page_dimensions(doc, 0)
    drawings = extract_svg_paths(doc, 0)

    raw_lines: list[dict] = []
    line_id = 0

    for drawing in drawings:
        stroke_width = drawing.get("width") or 1.0
        items = drawing.get("items", [])

        # Track current point for relative moves
        current_x, current_y = 0.0, 0.0

        for item in items:
            kind = item[0]

            if kind == "l":
                # Straight line: item = ('l', p1, p2) where p are fitz.Point
                p1, p2 = item[1], item[2]
                raw_lines.append({
                    "id": f"l{line_id}",
                    "x1": float(p1.x),
                    "y1": float(p1.y),
                    "x2": float(p2.x),
                    "y2": float(p2.y),
                    "stroke_width": float(stroke_width),
                })
                line_id += 1

            elif kind == "re":
                # Rectangle: item = ('re', rect, line_width)
                rect = item[1]
                x0, y0, x1, y1 = rect.x0, rect.y0, rect.x1, rect.y1
                # Emit as 4 lines
                for seg in [
                    (x0, y0, x1, y0),
                    (x1, y0, x1, y1),
                    (x1, y1, x0, y1),
                    (x0, y1, x0, y0),
                ]:
                    raw_lines.append({
                        "id": f"l{line_id}",
                        "x1": seg[0], "y1": seg[1],
                        "x2": seg[2], "y2": seg[3],
                        "stroke_width": float(stroke_width),
                    })
                    line_id += 1

            # Skip curves ('c') and quads ('qu') for now — not walls

    log.info("Extracted %d raw line segments from vector PDF", len(raw_lines))

    # Snap and merge collinear fragments
    raw_lines = snap_endpoints(raw_lines, snap_distance=2.0)
    raw_lines = merge_collinear_segments(raw_lines, tolerance=2.0)

    log.info("After snap+merge: %d line segments", len(raw_lines))

    # Build Pydantic model
    lines_model = RawLinesModel(
        source_type="vector",
        lines=[RawLine(**l) for l in raw_lines],
        page_width_px=page_w,
        page_height_px=page_h,
    )

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    with open(out / "raw_lines.json", "w") as f:
        f.write(lines_model.model_dump_json(indent=2))

    # Text extraction
    annotations_raw = extract_text_annotations(pdf_path, 0)
    text_model = TextModel(
        annotations=[
            TextAnnotation(
                id=f"t{i}",
                text=a["text"],
                x=a["x_center"],
                y=a["y_center"],
                bbox=[a["x0"], a["y0"], a["x1"], a["y1"]],
            )
            for i, a in enumerate(annotations_raw)
        ]
    )

    with open(out / "text.json", "w") as f:
        f.write(text_model.model_dump_json(indent=2))

    log.info("Extracted %d text annotations", len(text_model.annotations))
    doc.close()
