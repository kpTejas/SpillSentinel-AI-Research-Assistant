"""
Synthetic SAR Scene Generator for SpillSentinel (SIH26143)
Simulates C-band Sentinel-1 Synthetic Aperture Radar (SAR) backscatter intensity
with realistic sea-clutter speckle and Marangoni capillary wave damping.
"""

import json
from pathlib import Path
import cv2
import numpy as np


def generate_scene(
    width: int,
    height: int,
    slick_points: list,
    slick_thickness_range: tuple,
    bg_mean: float,
    contrast_factor: float,
    speckle_looks: int,
    noise_seed: int = 42,
) -> np.ndarray:
    """
    Generates a realistic SAR backscatter intensity image.
    - Sea clutter background modeled via Gamma-distributed multi-look speckle.
    - Oil slick modeled via capillary wave damping (reduced radar backscatter).
    """
    np.random.seed(noise_seed)

    # 1. Base clean sea surface intensity (average normalized radar cross section sigma0)
    base_sea = np.full((height, width), bg_mean, dtype=np.float32)

    # 2. Draw organic, tortuous oil spill geometry using spline/polygon and Gaussian diffusion
    slick_mask = np.zeros((height, width), dtype=np.float32)
    
    # Draw primary elongated spill spine with varying thickness
    for i in range(len(slick_points) - 1):
        pt1 = slick_points[i]
        pt2 = slick_points[i + 1]
        t = int(np.random.uniform(slick_thickness_range[0], slick_thickness_range[1]))
        cv2.line(slick_mask, pt1, pt2, 1.0, thickness=t, lineType=cv2.LINE_AA)

    # Add organic blob variations along the spine
    for pt in slick_points:
        radius = int(np.random.uniform(slick_thickness_range[0] * 0.7, slick_thickness_range[1] * 1.1))
        cv2.circle(slick_mask, pt, radius, 1.0, -1)

    # Smooth the slick mask to simulate Marangoni edge gradients and diffusion
    slick_mask = cv2.GaussianBlur(slick_mask, (21, 21), sigmaX=7.0, sigmaY=7.0)
    slick_mask = np.clip(slick_mask, 0.0, 1.0)

    # 3. Apply wave damping: oil dampens capillary and short gravity waves -> lower backscatter
    # Damped intensity = base_sea * (1 - (1 - contrast_factor) * slick_mask)
    expected_intensity = base_sea * (1.0 - (1.0 - contrast_factor) * slick_mask)

    # 4. Simulate Multi-Look SAR Speckle Noise
    # Radar intensity follows a Gamma distribution with shape parameter = L (number of looks)
    # Mean = 1.0, scale = 1.0 / L
    speckle = np.random.gamma(shape=speckle_looks, scale=1.0 / speckle_looks, size=(height, width)).astype(np.float32)

    # Speckle is multiplicative in SAR
    speckled_sar = expected_intensity * speckle

    # Scale to 8-bit unsigned integer (0-255) for standard raster distribution
    raster_8u = np.clip(speckled_sar, 0, 255).astype(np.uint8)

    # 5. Extract ground-truth binary mask at Marangoni damping half-maximum (FWHM >= 0.50)
    gt_mask_8u = (slick_mask >= 0.50).astype(np.uint8) * 255

    return raster_8u, gt_mask_8u


def main():
    sar_dir = Path(__file__).resolve().parent

    # Scene 1: Strait of Malacca (Clear signal, high contrast, Singapore shipping lane)
    # Georef: Lon [103.77, 103.89], Lat [1.17, 1.26]
    w1, h1 = 600, 500
    # Slick spine points in pixel coords (elongated east-northeast trajectory)
    pts_malacca = [
        (140, 290),
        (200, 260),
        (260, 235),
        (330, 215),
        (400, 210),
        (460, 230),
    ]
    raster_malacca, gt_malacca = generate_scene(
        width=w1,
        height=h1,
        slick_points=pts_malacca,
        slick_thickness_range=(24, 38),
        bg_mean=145.0,
        contrast_factor=0.28,  # Strong 72% backscatter damping
        speckle_looks=4,
        noise_seed=101,
    )
    cv2.imwrite(str(sar_dir / "scene_malacca.png"), raster_malacca)
    cv2.imwrite(str(sar_dir / "scene_malacca_gt_mask.png"), gt_malacca)

    georef_malacca = {
        "scene_id": "S1A_IW_GRDH_1SDV_20240412T224510_053401_0678AB_D83F",
        "case_id": "case_1",
        "region_name": "Strait of Malacca (Singapore TSS)",
        "raster_file": "scene_malacca.png",
        "gt_mask_file": "scene_malacca_gt_mask.png",
        "raster_width": w1,
        "raster_height": h1,
        "crs": "EPSG:4326",
        # [min_lon, min_lat, max_lon, max_lat]
        "bbox": [103.7700, 1.1700, 103.8900, 1.2600],
        "satellite": "Sentinel-1A",
        "sensor_mode": "IW",
        "polarisation": "VV+VH",
        "resolution_m": 10.0,
        "acquisition_time": "2024-04-12T22:45:10Z",
    }
    with open(sar_dir / "scene_malacca.georef.json", "w", encoding="utf-8") as f:
        json.dump(georef_malacca, f, indent=2)

    # Scene 2: Dover Strait (English Channel - Noisier sea clutter, wind-sheared slick)
    # Georef: Lon [1.34, 1.48], Lat [51.02, 51.13]
    w2, h2 = 600, 500
    # Southbound corridor slick spine
    pts_dover = [
        (130, 310),
        (190, 265),
        (270, 215),
        (350, 175),
        (430, 150),
        (480, 135),
    ]
    raster_dover, gt_dover = generate_scene(
        width=w2,
        height=h2,
        slick_points=pts_dover,
        slick_thickness_range=(16, 26),
        bg_mean=130.0,
        contrast_factor=0.52,  # Moderate 48% damping, weathered sheen
        speckle_looks=2,       # Higher speckle noise (fewer looks)
        noise_seed=202,
    )
    cv2.imwrite(str(sar_dir / "scene_dover.png"), raster_dover)
    cv2.imwrite(str(sar_dir / "scene_dover_gt_mask.png"), gt_dover)

    georef_dover = {
        "scene_id": "S1B_IW_GRDH_1SDV_20240508T061422_042890_0512CF_B14E",
        "case_id": "case_2",
        "region_name": "Dover Strait (English Channel TSS)",
        "raster_file": "scene_dover.png",
        "gt_mask_file": "scene_dover_gt_mask.png",
        "raster_width": w2,
        "raster_height": h2,
        "crs": "EPSG:4326",
        # [min_lon, min_lat, max_lon, max_lat]
        "bbox": [1.3400, 51.0200, 1.4800, 51.1300],
        "satellite": "Sentinel-1B",
        "sensor_mode": "IW",
        "polarisation": "VV",
        "resolution_m": 10.0,
        "acquisition_time": "2024-05-08T06:14:22Z",
    }
    with open(sar_dir / "scene_dover.georef.json", "w", encoding="utf-8") as f:
        json.dump(georef_dover, f, indent=2)

    # Master metadata tagging scenes as synthetic SAR simulations
    metadata = {
        "description": "Synthetic calibrated Sentinel-1 C-band SAR scenes for SpillSentinel oil-spill detection pipeline.",
        "simulation_method": "Gamma-distributed multi-look speckle simulation with capillary wave damping model.",
        "ground_truth_definition": "Binary ground-truth mask evaluated at Marangoni capillary wave damping half-maximum (FWHM >= 0.50).",
        "scenes": [
            {
                "scene_file": "scene_malacca.png",
                "gt_mask_file": "scene_malacca_gt_mask.png",
                "georef_file": "scene_malacca.georef.json",
                "target_case": "case_1",
                "type": "synthetic_calibrated",
                "signal_quality": "high_contrast",
                "speckle_looks": 4,
            },
            {
                "scene_file": "scene_dover.png",
                "gt_mask_file": "scene_dover_gt_mask.png",
                "georef_file": "scene_dover.georef.json",
                "target_case": "case_2",
                "type": "synthetic_calibrated",
                "signal_quality": "moderate_contrast_turbulent",
                "speckle_looks": 2,
            },
        ],
    }
    with open(sar_dir / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("Successfully generated SAR rasters and georeferencing sidecars.")


if __name__ == "__main__":
    main()
