"""
Step 2 (raster path) — Extract geometry from a scanned/raster PDF or image.

Uses PyMuPDF to rasterize the page, then OpenCV HoughLinesP for line detection.
Optional OCR via pytesseract for text annotations.

Outputs:
  extracted/raw_lines.json
  extracted/text.json  (empty if pytesseract not installed)
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)

# HoughLinesP tuning defaults — expose in config.yaml for per-input tuning
_HOUGH_RHO = 1
_HOUGH_THETA = np.pi / 180
_HOUGH_THRESHOLD = 50
_HOUGH_MIN_LINE_LENGTH = 30
_HOUGH_MAX_LINE_GAP = 10


def extract_from_raster(
    input_path: str,
    output_dir: str,
    dpi: int = 300,
    hough_threshold: int = _HOUGH_THRESHOLD,
    min_line_length: int = _HOUGH_MIN_LINE_LENGTH,
    max_line_gap: int = _HOUGH_MAX_LINE_GAP,
) -> None:
    from pipeline.io.image_reader import preprocess_for_cv, denoise
    from pipeline.io.json_schema import RawLinesModel, RawLine, TextModel, TextAnnotation
    from pipeline.geometry.line_utils import snap_endpoints, merge_collinear_segments

    # ------------------------------------------------------------------
    # Load source — PDF or image
    # ------------------------------------------------------------------
    ext = Path(input_path).suffix.lower()

    if ext == ".pdf":
        from pipeline.io.pdf_reader import load_pdf, extract_page_image
        doc = load_pdf(input_path)
        img_rgb = extract_page_image(doc, page_index=0, dpi=dpi)
        # Convert RGB → BGR for OpenCV
        img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
        doc.close()
    else:
        img_bgr = cv2.imread(input_path)
        if img_bgr is None:
            raise FileNotFoundError(f"Cannot load image: {input_path}")

    page_h, page_w = img_bgr.shape[:2]
    log.info("Raster source: %dx%d px", page_w, page_h)

    # ------------------------------------------------------------------
    # Preprocess
    # ------------------------------------------------------------------
    binary = preprocess_for_cv(img_bgr)
    binary = denoise(binary)

    # ------------------------------------------------------------------
    # Line detection
    # ------------------------------------------------------------------
    segments = cv2.HoughLinesP(
        binary,
        rho=_HOUGH_RHO,
        theta=_HOUGH_THETA,
        threshold=hough_threshold,
        minLineLength=min_line_length,
        maxLineGap=max_line_gap,
    )

    raw_lines = []
    if segments is not None:
        for i, seg in enumerate(segments):
            x1, y1, x2, y2 = seg[0]
            raw_lines.append({
                "id": f"l{i}",
                "x1": float(x1),
                "y1": float(y1),
                "x2": float(x2),
                "y2": float(y2),
                "stroke_width": 1.0,
            })

    log.info("HoughLinesP detected %d segments", len(raw_lines))

    # Snap and merge collinear fragments
    raw_lines = snap_endpoints(raw_lines, snap_distance=5.0)
    raw_lines = merge_collinear_segments(raw_lines, tolerance=5.0)

    log.info("After snap+merge: %d line segments", len(raw_lines))

    lines_model = RawLinesModel(
        source_type="raster",
        lines=[RawLine(**l) for l in raw_lines],
        page_width_px=float(page_w),
        page_height_px=float(page_h),
    )

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    with open(out / "raw_lines.json", "w") as f:
        f.write(lines_model.model_dump_json(indent=2))

    # ------------------------------------------------------------------
    # Optional OCR via pytesseract
    # ------------------------------------------------------------------
    text_model = TextModel(annotations=[])
    try:
        import pytesseract
        from pytesseract import Output

        data = pytesseract.image_to_data(
            cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB),
            output_type=Output.DICT,
        )
        ann_id = 0
        for i, word in enumerate(data["text"]):
            word = word.strip()
            if not word:
                continue
            conf = int(data["conf"][i])
            if conf < 40:
                continue
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            text_model.annotations.append(
                TextAnnotation(
                    id=f"t{ann_id}",
                    text=word,
                    x=x + w / 2,
                    y=y + h / 2,
                    bbox=[float(x), float(y), float(x + w), float(y + h)],
                )
            )
            ann_id += 1
        log.info("OCR extracted %d text annotations", len(text_model.annotations))
    except ImportError:
        log.warning("pytesseract not installed — skipping OCR text extraction")

    with open(out / "text.json", "w") as f:
        f.write(text_model.model_dump_json(indent=2))
