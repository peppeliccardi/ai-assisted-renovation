"""
Pipeline orchestrator.

Usage:
    python run_pipeline.py input/floorplan.pdf [--force] [--scale METERS_PER_PIXEL]

Options:
    --force             Re-run all steps even if outputs already exist.
    --scale FLOAT       Skip scale inference; use this meters-per-pixel value directly.
    --config PATH       Path to config.yaml (default: config.yaml).
    --output-dir PATH   Base directory for outputs (default: current dir).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stderr),
        logging.FileHandler("pipeline.log", mode="a"),
    ],
)
log = logging.getLogger("pipeline")


# ---------------------------------------------------------------------------
# Config defaults
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "wall_height": 2.7,
    "slab_thickness": 0.2,
    "snap_tolerance": 0.01,  # meters
    "llm_enabled": False,
}


def load_config(path: str | None) -> dict:
    if path and os.path.exists(path):
        import yaml  # optional dependency; only load if config.yaml present
        with open(path) as f:
            user_cfg = yaml.safe_load(f) or {}
        return {**DEFAULT_CONFIG, **user_cfg}
    return DEFAULT_CONFIG.copy()


# ---------------------------------------------------------------------------
# Step helpers
# ---------------------------------------------------------------------------

def _done(path: str, force: bool) -> bool:
    """Return True if output already exists and --force is not set."""
    if force:
        return False
    exists = os.path.exists(path)
    if exists:
        log.info("Skipping — output exists: %s", path)
    return exists


# ---------------------------------------------------------------------------
# Pipeline entry point
# ---------------------------------------------------------------------------

def run(
    input_path: str,
    output_dir: str = ".",
    force: bool = False,
    manual_scale: float | None = None,
    config: dict | None = None,
) -> None:
    cfg = config or DEFAULT_CONFIG
    inp = Path(input_path)
    base = Path(output_dir)

    extracted = base / "extracted"
    semantic_dir = base / "semantic"
    exports = base / "exports"

    extracted.mkdir(exist_ok=True)
    semantic_dir.mkdir(exist_ok=True)
    exports.mkdir(exist_ok=True)

    classification_path = str(extracted / "classification.json")
    raw_lines_path = str(extracted / "raw_lines.json")
    text_path = str(extracted / "text.json")
    walls_path = str(semantic_dir / "walls.json")
    openings_path = str(semantic_dir / "openings.json")
    scale_path = str(extracted / "scale.json")
    geometry_path = str(extracted / "geometry.json")

    # ------------------------------------------------------------------
    # Step 1 — Classify
    # ------------------------------------------------------------------
    if not _done(classification_path, force):
        log.info("Step 1 — classifying PDF: %s", input_path)
        from pipeline.step1_classify import classify_pdf
        classify_pdf(str(inp), classification_path)

    # ------------------------------------------------------------------
    # Step 2 — Extract geometry
    # ------------------------------------------------------------------
    if not _done(raw_lines_path, force):
        from pipeline.io.json_schema import ClassificationModel
        import json
        with open(classification_path) as f:
            clf = ClassificationModel.model_validate(json.load(f))

        if clf.source_type == "vector":
            log.info("Step 2 — vector extraction")
            from pipeline.step2_extract_vector import extract_from_vector
            extract_from_vector(str(inp), str(extracted))
        else:
            log.info("Step 2 — raster extraction")
            from pipeline.step2_extract_raster import extract_from_raster
            extract_from_raster(str(inp), str(extracted))

    # ------------------------------------------------------------------
    # Step 3 — Semantic reconstruction
    # ------------------------------------------------------------------
    if not _done(walls_path, force):
        log.info("Step 3 — semantic reconstruction")
        from pipeline.step3_semantic import run_semantic
        run_semantic(raw_lines_path, text_path, str(semantic_dir), llm_enabled=cfg["llm_enabled"])

    # ------------------------------------------------------------------
    # Step 4 — Scale normalization
    # ------------------------------------------------------------------
    if not _done(scale_path, force):
        if manual_scale is not None:
            log.info("Step 4 — using manual scale: %.6f m/px", manual_scale)
            from pipeline.step4_scale import write_manual_scale
            write_manual_scale(manual_scale, scale_path)
        else:
            log.info("Step 4 — inferring scale")
            from pipeline.step4_scale import infer_scale
            infer_scale(text_path, walls_path, scale_path)

    # ------------------------------------------------------------------
    # Step 5 — Geometry normalization
    # ------------------------------------------------------------------
    if not _done(geometry_path, force):
        log.info("Step 5 — normalizing geometry")
        from pipeline.step5_normalize import normalize_geometry
        normalize_geometry(walls_path, openings_path, scale_path, geometry_path)

    # ------------------------------------------------------------------
    # Step 6 — Room reconstruction
    # ------------------------------------------------------------------
    log.info("Step 6 — room reconstruction")
    from pipeline.step6_rooms import reconstruct_rooms
    reconstruct_rooms(geometry_path, text_path)

    # ------------------------------------------------------------------
    # Step 7 — 3D reconstruction
    # ------------------------------------------------------------------
    glb_path = str(exports / "model.glb")
    if not _done(glb_path, force):
        log.info("Step 7 — 3D reconstruction")
        from pipeline.step7_reconstruct3d import extrude_walls
        extrude_walls(
            geometry_path,
            str(exports),
            wall_height=cfg["wall_height"],
            slab_thickness=cfg["slab_thickness"],
        )

    # ------------------------------------------------------------------
    # Step 8 — Export
    # ------------------------------------------------------------------
    svg_path = str(exports / "model.svg")
    if not _done(svg_path, force):
        log.info("Step 8 — exporting")
        from pipeline.step8_export import export_all
        export_all(geometry_path, glb_path, str(exports))

    log.info("Pipeline complete. Outputs in: %s", str(exports))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Floorplan reconstruction pipeline")
    parser.add_argument("input", help="Path to input PDF or image")
    parser.add_argument("--force", action="store_true", help="Re-run all steps")
    parser.add_argument("--scale", type=float, default=None, help="Manual meters-per-pixel override")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--output-dir", default=".", help="Base output directory")
    args = parser.parse_args()

    cfg = load_config(args.config)
    run(
        input_path=args.input,
        output_dir=args.output_dir,
        force=args.force,
        manual_scale=args.scale,
        config=cfg,
    )
