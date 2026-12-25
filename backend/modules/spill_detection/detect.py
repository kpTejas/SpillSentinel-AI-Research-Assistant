"""
Classical CV SAR Oil-Spill Detection and Segmentation Pipeline
SpillSentinel (SIH26143)

Pipeline steps:
1. Multi-look SAR speckle reduction via edge-preserving Lee filter
2. Radiometric low-backscatter segmentation via Otsu / adaptive thresholding
3. Morphological filtering (opening/closing) to eliminate false-alarm speckles
4. Contour extraction and geometric minimum-area filtering
5. Real image-statistics confidence score computation:
   - Damping contrast ratio (slick vs. surrounding sea halo)
   - Boundary Marangoni gradient sharpness
   - Morphological elongation and shape plausibility
6. Geospatial projection from image pixel coordinates to WGS-84 (EPSG:4326) GeoJSON
"""

from dataclasses import dataclass, asdict
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import cv2
import numpy as np


@dataclass
class DetectionDiagnostics:
    slick_mean_intensity: float
    background_mean_intensity: float
    damping_contrast_ratio: float
    boundary_mean_gradient: float
    elongation_aspect_ratio: float
    area_pixels: int
    perimeter_pixels: float
    compactness_ratio: float
    score_contrast: float
    score_gradient: float
    score_shape: float
    overall_confidence: float


@dataclass
class DetectionResult:
    spill_polygon: Dict[str, Any]
    confidence: float
    diagnostics: DetectionDiagnostics
    sar_scene_ref: Dict[str, Any]


def apply_lee_filter(image: np.ndarray, window_size: int = 7, num_looks: float = 4.0) -> np.ndarray:
    """
    Applies the classical Lee filter for multiplicative SAR speckle reduction.
    Formula:
        x_hat = mean + W * (I - mean)
        W = max(0, 1 - (sigma_v^2 * mean^2) / var)
    where sigma_v^2 = 1.0 / num_looks for intensity data.
    """
    img_f = image.astype(np.float32)
    noise_var = 1.0 / max(num_looks, 1.0)

    # Compute local mean using box filter
    local_mean = cv2.boxFilter(img_f, -1, (window_size, window_size), normalize=True)
    
    # Compute local mean of squares
    local_sq_mean = cv2.boxFilter(img_f ** 2, -1, (window_size, window_size), normalize=True)
    
    # Compute local variance
    local_var = np.maximum(local_sq_mean - local_mean ** 2, 0.0)

    # Compute Lee weighting factor W
    mean_sq = local_mean ** 2
    denom = local_var + 1e-6
    weight = np.maximum(0.0, 1.0 - (noise_var * mean_sq) / denom)
    weight = np.clip(weight, 0.0, 1.0)

    # Filtered output
    filtered = local_mean + weight * (img_f - local_mean)
    return np.clip(filtered, 0, 255).astype(np.uint8)


def project_pixel_to_lonlat(
    x: float,
    y: float,
    bbox: List[float],
    width: int,
    height: int,
) -> Tuple[float, float]:
    """
    Maps pixel coordinate (x, y) to (lon, lat) using affine bounding box [min_lon, min_lat, max_lon, max_lat].
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    lon = min_lon + (x / float(width)) * (max_lon - min_lon)
    # In raster coords, y=0 is at the top (max_lat)
    lat = max_lat - (y / float(height)) * (max_lat - min_lat)
    return round(lon, 5), round(lat, 5)


def compute_slick_confidence(
    filtered_img: np.ndarray,
    slick_mask: np.ndarray,
    contour: np.ndarray,
) -> Tuple[float, DetectionDiagnostics]:
    """
    Computes a mathematically grounded confidence score from actual SAR image statistics:
    1. Contrast Ratio (S_contrast): Damping between surrounding sea halo and slick core.
    2. Boundary Gradient (S_gradient): Sobel sharpness at boundary (Marangoni effect).
    3. Shape Plausibility (S_shape): Elongation and aspect ratio characteristic of maritime slicks.
    """
    # 1. Dilate mask to obtain surrounding background sea halo
    kernel_halo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    dilated_mask = cv2.dilate(slick_mask, kernel_halo, iterations=1)
    background_halo_mask = cv2.subtract(dilated_mask, slick_mask)

    slick_pixels = filtered_img[slick_mask > 0]
    bg_pixels = filtered_img[background_halo_mask > 0]

    mu_slick = float(np.mean(slick_pixels)) if len(slick_pixels) > 0 else 0.0
    mu_bg = float(np.mean(bg_pixels)) if len(bg_pixels) > 0 else 128.0

    # Contrast ratio: (mu_bg - mu_slick) / mu_bg
    contrast_ratio = max(0.0, (mu_bg - mu_slick) / max(mu_bg, 1.0))
    # S_contrast: maps 0.15 - 0.75 to [0.0, 1.0]
    s_contrast = float(np.clip((contrast_ratio - 0.15) / 0.55, 0.0, 1.0))

    # 2. Boundary Gradient Magnitude via Sobel filters
    grad_x = cv2.Sobel(filtered_img, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(filtered_img, cv2.CV_32F, 0, 1, ksize=3)
    grad_mag = cv2.magnitude(grad_x, grad_y)

    # Boundary contour mask
    boundary_mask = np.zeros_like(slick_mask)
    cv2.drawContours(boundary_mask, [contour], -1, 255, thickness=2)
    boundary_gradients = grad_mag[boundary_mask > 0]
    mean_gradient = float(np.mean(boundary_gradients)) if len(boundary_gradients) > 0 else 0.0
    # S_gradient: maps 10 - 55 gradient magnitude to [0.0, 1.0]
    s_gradient = float(np.clip((mean_gradient - 10.0) / 45.0, 0.0, 1.0))

    # 3. Shape and Geometric Plausibility
    area_px = int(cv2.contourArea(contour))
    perimeter_px = float(cv2.arcLength(contour, closed=True))

    # Minimum area bounding box to calculate elongation aspect ratio
    rect = cv2.minAreaRect(contour)
    dim1, dim2 = rect[1]
    major_axis = max(dim1, dim2)
    minor_axis = max(min(dim1, dim2), 1.0)
    aspect_ratio = float(major_axis / minor_axis)

    # Compactness (inverse isoperimetric quotient: P^2 / (4 * pi * A))
    compactness = float((perimeter_px ** 2) / (4.0 * np.pi * max(area_px, 1.0)))

    # Maritime slicks are elongated (aspect ratio > 2.0, high compactness)
    s_shape = float(np.clip((aspect_ratio - 1.5) / 4.0, 0.0, 1.0))

    # Multi-factor weighted confidence formulation
    # Radiometric damping (50%) + Boundary sharpness (30%) + Morphology (20%)
    overall_conf = 0.50 * s_contrast + 0.30 * s_gradient + 0.20 * s_shape
    overall_conf = round(float(np.clip(overall_conf, 0.05, 0.98)), 3)

    diagnostics = DetectionDiagnostics(
        slick_mean_intensity=round(mu_slick, 2),
        background_mean_intensity=round(mu_bg, 2),
        damping_contrast_ratio=round(contrast_ratio, 3),
        boundary_mean_gradient=round(mean_gradient, 2),
        elongation_aspect_ratio=round(aspect_ratio, 2),
        area_pixels=area_px,
        perimeter_pixels=round(perimeter_px, 1),
        compactness_ratio=round(compactness, 2),
        score_contrast=round(s_contrast, 3),
        score_gradient=round(s_gradient, 3),
        score_shape=round(s_shape, 3),
        overall_confidence=overall_conf,
    )
    return overall_conf, diagnostics


def detect_spill(
    raster_path: Union[str, Path],
    georef: Union[str, Path, Dict[str, Any]],
    min_area_px: int = 400,
    approx_epsilon: float = 1.6,
) -> DetectionResult:
    """
    Main detection entry point:
    Executes the classical CV SAR segmentation pipeline against the input raster and georef sidecar.
    Returns a DetectionResult containing GeoJSON polygon, confidence, and diagnostic metrics.
    """
    raster_path = Path(raster_path)
    if not raster_path.is_file():
        raise FileNotFoundError(f"SAR raster not found at: {raster_path}")

    # Load georeference data
    if isinstance(georef, (str, Path)):
        georef_path = Path(georef)
        if not georef_path.is_file():
            raise FileNotFoundError(f"Georeference file not found at: {georef_path}")
        with open(georef_path, "r", encoding="utf-8") as f:
            georef_data = json.load(f)
    else:
        georef_data = georef

    # Load raster as grayscale
    img_gray = cv2.imread(str(raster_path), cv2.IMREAD_GRAYSCALE)
    if img_gray is None:
        raise ValueError(f"Failed to decode raster image: {raster_path}")

    h, w = img_gray.shape
    bbox = georef_data["bbox"]

    # 1. Multi-look Speckle Reduction via Lee Filter
    filtered_img = apply_lee_filter(img_gray, window_size=7, num_looks=4.0)

    # 2. Adaptive / Otsu Thresholding for low-backscatter extraction
    # Slicks appear darker than surrounding sea
    _, otsu_thresh = cv2.threshold(filtered_img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # 3. Morphological Filtering (Opening + Closing)
    kernel_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    clean_mask = cv2.morphologyEx(otsu_thresh, cv2.MORPH_OPEN, kernel_clean, iterations=1)
    clean_mask = cv2.morphologyEx(clean_mask, cv2.MORPH_CLOSE, kernel_clean, iterations=2)

    # 4. Contour Extraction
    contours, _ = cv2.findContours(clean_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    # Filter candidates by area
    valid_contours = [c for c in contours if cv2.contourArea(c) >= min_area_px]
    if not valid_contours:
        raise RuntimeError("No candidate oil spill contours detected meeting the minimum area threshold.")

    # Select dominant candidate contour (largest area)
    dominant_contour = max(valid_contours, key=cv2.contourArea)

    # Create binary mask for dominant contour
    slick_single_mask = np.zeros((h, w), dtype=np.uint8)
    cv2.drawContours(slick_single_mask, [dominant_contour], -1, 255, thickness=-1)

    # 5. Compute Statistical Confidence Score & Diagnostics
    confidence, diagnostics = compute_slick_confidence(filtered_img, slick_single_mask, dominant_contour)

    # 6. Simplify Contour for GeoJSON output
    simplified = cv2.approxPolyDP(dominant_contour, epsilon=approx_epsilon, closed=True)

    # Project pixel coordinates to (lon, lat)
    coords_ring: List[List[float]] = []
    for pt in simplified:
        px_x, px_y = pt[0]
        lon, lat = project_pixel_to_lonlat(px_x, px_y, bbox, w, h)
        coords_ring.append([lon, lat])

    # Ensure closed polygon ring (first == last coordinate)
    if coords_ring and coords_ring[0] != coords_ring[-1]:
        coords_ring.append(coords_ring[0])

    # Estimate surface area in square kilometers
    # 1 deg lat ~ 111 km, 1 deg lon ~ 111 km * cos(lat)
    center_lat = (bbox[1] + bbox[3]) / 2.0
    lon_km = (bbox[2] - bbox[0]) * 111.0 * np.cos(np.radians(center_lat))
    lat_km = (bbox[3] - bbox[1]) * 111.0
    pixel_area_km2 = (lon_km * lat_km) / float(w * h)
    estimated_area_sqkm = round(diagnostics.area_pixels * pixel_area_km2, 2)

    # Build GeoJSON Feature conforming strictly to DetectionStage schema
    polygon_feature = {
        "type": "Feature",
        "geometry": {
            "type": "Polygon",
            "coordinates": [coords_ring],
        },
        "properties": {
            "area_sqkm": estimated_area_sqkm,
            "estimated_volume_m3": round(estimated_area_sqkm * 25.0, 1),
            "slick_type": "mineral_oil_slick",
            "detected_at": georef_data.get("acquisition_time", ""),
            "pipeline": "classical_sar_segmentation_v1",
            "contrast_ratio": diagnostics.damping_contrast_ratio,
            "aspect_ratio": diagnostics.elongation_aspect_ratio,
            "boundary_gradient": diagnostics.boundary_mean_gradient,
            "area_pixels": diagnostics.area_pixels,
        },
    }

    sar_scene_ref = {
        "scene_id": georef_data.get("scene_id", "SAR_SCENE_UNKNOWN"),
        "satellite": georef_data.get("satellite", "Sentinel-1A"),
        "sensor_mode": georef_data.get("sensor_mode", "IW"),
        "polarisation": georef_data.get("polarisation", "VV+VH"),
        "acquisition_time": georef_data.get("acquisition_time", ""),
        "resolution_m": float(georef_data.get("resolution_m", 10.0)),
    }

    return DetectionResult(
        spill_polygon=polygon_feature,
        confidence=confidence,
        diagnostics=diagnostics,
        sar_scene_ref=sar_scene_ref,
    )


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent.parent / "data" / "sar_scenes"
    
    print("--- Testing Spill Detection on Malacca Scene ---")
    res1 = detect_spill(base_dir / "scene_malacca.png", base_dir / "scene_malacca.georef.json")
    print(f"Confidence: {res1.confidence}")
    print(f"Vertices: {len(res1.spill_polygon['geometry']['coordinates'][0])}")
    print(f"Diagnostics: {asdict(res1.diagnostics)}")

    print("\n--- Testing Spill Detection on Dover Scene ---")
    res2 = detect_spill(base_dir / "scene_dover.png", base_dir / "scene_dover.georef.json")
    print(f"Confidence: {res2.confidence}")
    print(f"Vertices: {len(res2.spill_polygon['geometry']['coordinates'][0])}")
    print(f"Diagnostics: {asdict(res2.diagnostics)}")
