"""
PDF reading utilities using PyMuPDF (fitz) and pdfplumber.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import numpy as np
import pdfplumber


def load_pdf(path: str) -> fitz.Document:
    return fitz.open(path)


def extract_page_image(doc: fitz.Document, page_index: int = 0, dpi: int = 300) -> np.ndarray:
    """Rasterize a PDF page to an RGB numpy array."""
    page = doc[page_index]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return img.copy()


def extract_svg_paths(doc: fitz.Document, page_index: int = 0) -> list[dict[str, Any]]:
    """
    Return all drawing elements from a page via page.get_drawings().
    Each element is a dict with keys like 'type', 'items', 'color', 'width', etc.
    """
    page = doc[page_index]
    return page.get_drawings()


def extract_text_annotations(pdf_path: str, page_index: int = 0) -> list[dict[str, Any]]:
    """
    Extract text with bounding boxes using pdfplumber, which is more accurate
    for text positioning than PyMuPDF.
    Returns a list of dicts: {text, x0, y0, x1, y1, x_center, y_center}.
    """
    annotations = []
    with pdfplumber.open(pdf_path) as pdf:
        if page_index >= len(pdf.pages):
            return []
        page = pdf.pages[page_index]
        for word in page.extract_words():
            annotations.append({
                "text": word["text"],
                "x0": word["x0"],
                "y0": word["top"],
                "x1": word["x1"],
                "y1": word["bottom"],
                "x_center": (word["x0"] + word["x1"]) / 2,
                "y_center": (word["top"] + word["bottom"]) / 2,
            })
    return annotations


def page_dimensions(doc: fitz.Document, page_index: int = 0) -> tuple[float, float]:
    """Return (width, height) of page in points (72 DPI)."""
    page = doc[page_index]
    return page.rect.width, page.rect.height
