"""
Step 1 — PDF Classification.

Determines whether a PDF page contains vector geometry (CAD-generated, selectable lines)
or raster content (scanned image, pixel-based).

Output: extracted/classification.json
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

# Threshold: if page.get_drawings() returns at least this many path elements
# with line/curve segments, it's treated as vector.
_VECTOR_PATH_THRESHOLD = 20


def classify_pdf(input_path: str, output_path: str) -> dict:
    """
    Classify the first page of the PDF as 'vector' or 'raster'.

    Returns the classification dict and writes it to output_path.
    """
    from pipeline.io.pdf_reader import load_pdf, extract_svg_paths
    from pipeline.io.json_schema import ClassificationModel

    doc = load_pdf(input_path)
    drawings = extract_svg_paths(doc, page_index=0)

    # Count path elements that contain actual line/curve geometry
    line_element_count = 0
    for drawing in drawings:
        for item in drawing.get("items", []):
            # item[0] is the type: 'l' (line), 'c' (curve), 're' (rect), 'qu' (quad)
            if item[0] in ("l", "c", "re", "qu"):
                line_element_count += 1

    source_type: str
    confidence: str

    if line_element_count >= _VECTOR_PATH_THRESHOLD:
        source_type = "vector"
        confidence = "high" if line_element_count > 100 else "medium"
    else:
        source_type = "raster"
        # Low confidence when line_element_count is close to threshold
        confidence = "high" if line_element_count < 5 else "medium"

    log.info(
        "Classification: %s (path elements: %d, confidence: %s)",
        source_type,
        line_element_count,
        confidence,
    )

    result = ClassificationModel(
        source_type=source_type,
        confidence=confidence,
        path_element_count=line_element_count,
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(result.model_dump_json(indent=2))

    doc.close()
    return result.model_dump()
