"""
Image loading and preprocessing utilities for raster pipeline path.
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def load_image(path: str) -> np.ndarray:
    """Load image as BGR numpy array (OpenCV convention)."""
    img = cv2.imread(path)
    if img is None:
        raise FileNotFoundError(f"Cannot load image: {path}")
    return img


def load_image_rgb(path: str) -> np.ndarray:
    """Load image as RGB numpy array."""
    img = Image.open(path).convert("RGB")
    return np.array(img)


def preprocess_for_cv(img: np.ndarray) -> np.ndarray:
    """
    Prepare a BGR image for line detection:
    1. Grayscale
    2. Gaussian blur to reduce noise
    3. Otsu threshold to produce binary image

    Returns a binary image (0 or 255).
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return binary


def denoise(img: np.ndarray) -> np.ndarray:
    """Apply morphological opening to remove small noise blobs."""
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    return cv2.morphologyEx(img, cv2.MORPH_OPEN, kernel, iterations=1)
