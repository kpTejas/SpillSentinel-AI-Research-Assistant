"""
Quantitative Evaluation Script for Synthetic SAR Spill-Segmentation Pipeline
SIH26143 — SpillSentinel Mini-Project Research Paper Evaluation Section

Evaluates the classical CV SAR segmentation algorithm (Lee filter + Otsu + Morphology)
against known synthetic ground-truth masks for:
  - Scene 1: Strait of Malacca (Singapore TSS - High contrast, 4-look speckle)
  - Scene 2: Dover Strait (English Channel TSS - Weathered sheen, 2-look speckle)

Metrics calculated:
  - Confusion Matrix: True Positives (TP), False Positives (FP), False Negatives (FN), True Negatives (TN)
  - Intersection-over-Union (IoU / Jaccard Index)
  - Dice Similarity Coefficient (F1 Score)
  - Pixel Precision
  - Pixel Recall (Sensitivity)
  - Relative Area Error percentage (|A_detected - A_gt| / A_gt * 100%)
  - Estimated physical area (km^2) error

Outputs:
  - backend/evaluation/segmentation_metrics.csv
  - backend/evaluation/segmentation_comparison.png
"""

import csv
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ["MPLCONFIGDIR"] = tempfile.gettempdir()

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

import cv2
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

from modules.spill_detection.detect import detect_spill, apply_lee_filter


def compute_binary_metrics(pred_mask: np.ndarray, gt_mask: np.ndarray) -> dict:
    """
    Computes standard segmentation overlap and classification metrics
    between a binary prediction mask and ground-truth mask.
    """
    pred_bool = (pred_mask > 0)
    gt_bool = (gt_mask > 0)

    tp = int(np.logical_and(pred_bool, gt_bool).sum())
    fp = int(np.logical_and(pred_bool, ~gt_bool).sum())
    fn = int(np.logical_and(~pred_bool, gt_bool).sum())
    tn = int(np.logical_and(~pred_bool, ~gt_bool).sum())

    total_pixels = pred_mask.size
    intersection = tp
    union = tp + fp + fn

    iou = float(intersection / union) if union > 0 else 0.0
    dice = float(2.0 * tp / (2.0 * tp + fp + fn)) if (2.0 * tp + fp + fn) > 0 else 0.0
    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    specificity = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0

    pred_area_px = tp + fp
    gt_area_px = tp + fn
    rel_area_error_pct = float(abs(pred_area_px - gt_area_px) / gt_area_px * 100.0) if gt_area_px > 0 else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "total_pixels": total_pixels,
        "iou": round(iou, 4),
        "dice": round(dice, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "specificity": round(specificity, 4),
        "pred_area_px": pred_area_px,
        "gt_area_px": gt_area_px,
        "area_diff_px": pred_area_px - gt_area_px,
        "rel_area_error_pct": round(rel_area_error_pct, 2),
    }


def extract_detected_masks(
    raster_path: Path,
    georef_path: Path,
    detection_res,
) -> tuple:
    """
    Extracts two representations of the detected oil spill:
    1. contour_mask: The dominant raster contour mask from CV segmentation (before polygon simplification).
    2. polygon_mask: Rasterized WGS-84 GeoJSON polygon as returned by the end-to-end detection pipeline.
    """
    img_gray = cv2.imread(str(raster_path), cv2.IMREAD_GRAYSCALE)
    h, w = img_gray.shape

    # Re-extract raw dominant contour mask using exact same steps as detect_spill
    filtered = apply_lee_filter(img_gray, window_size=7, num_looks=4.0)
    _, otsu = cv2.threshold(filtered, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    clean = cv2.morphologyEx(cv2.morphologyEx(otsu, cv2.MORPH_OPEN, k, iterations=1), cv2.MORPH_CLOSE, k, iterations=2)
    cnts, _ = cv2.findContours(clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    valid_cnts = [c for c in cnts if cv2.contourArea(c) >= 400]
    dom = max(valid_cnts, key=cv2.contourArea)

    contour_mask = np.zeros((h, w), dtype=np.uint8)
    cv2.drawContours(contour_mask, [dom], -1, 255, thickness=-1)

    # Rasterize GeoJSON polygon
    with open(georef_path, "r", encoding="utf-8") as f:
        georef = json.load(f)
    bbox = georef["bbox"]  # [min_lon, min_lat, max_lon, max_lat]
    coords = detection_res.spill_polygon["geometry"]["coordinates"][0]

    px_pts = []
    for lon, lat in coords:
        px = (lon - bbox[0]) / (bbox[2] - bbox[0]) * w
        py = (bbox[3] - lat) / (bbox[3] - bbox[1]) * h
        px_pts.append([int(round(px)), int(round(py))])

    polygon_mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(polygon_mask, [np.array(px_pts, dtype=np.int32)], 255)

    return contour_mask, polygon_mask


def generate_error_overlay(pred_mask: np.ndarray, gt_mask: np.ndarray) -> np.ndarray:
    """
    Creates an RGB error visualization:
      - Green  ([0, 200, 0]):   True Positive  (Correctly detected oil)
      - Red    ([220, 40, 40]): False Positive (Over-detected clutter)
      - Blue   ([40, 100, 240]): False Negative (Missed oil spill)
      - Dark Gray ([30, 30, 35]): True Negative (Clean ocean)
    """
    h, w = pred_mask.shape
    overlay = np.full((h, w, 3), 30, dtype=np.uint8)

    pred_bool = (pred_mask > 0)
    gt_bool = (gt_mask > 0)

    tp_mask = np.logical_and(pred_bool, gt_bool)
    fp_mask = np.logical_and(pred_bool, ~gt_bool)
    fn_mask = np.logical_and(~pred_bool, gt_bool)

    overlay[tp_mask] = [34, 180, 80]     # True Positive: Green
    overlay[fp_mask] = [230, 50, 50]     # False Positive: Red
    overlay[fn_mask] = [40, 120, 240]    # False Negative: Blue

    return overlay


def run_evaluation():
    base_sar_dir = backend_root / "data" / "sar_scenes"
    out_dir = backend_root / "evaluation"
    out_dir.mkdir(parents=True, exist_ok=True)

    scenes = [
        {
            "case_id": "case_1",
            "scene_name": "scene_malacca",
            "display_name": "Case 1: Strait of Malacca (Singapore TSS)",
            "raster_file": base_sar_dir / "scene_malacca.png",
            "georef_file": base_sar_dir / "scene_malacca.georef.json",
            "gt_mask_file": base_sar_dir / "scene_malacca_gt_mask.png",
            "noise_profile": "4 looks (L=4), High contrast (damping = 72%)",
        },
        {
            "case_id": "case_2",
            "scene_name": "scene_dover",
            "display_name": "Case 2: Dover Strait (English Channel TSS)",
            "raster_file": base_sar_dir / "scene_dover.png",
            "georef_file": base_sar_dir / "scene_dover.georef.json",
            "gt_mask_file": base_sar_dir / "scene_dover_gt_mask.png",
            "noise_profile": "2 looks (L=2), Weathered sheen (damping = 48%)",
        },
    ]

    all_metrics = []
    comparison_data = []

    print("================================================================================")
    print("SPILLSENTINEL SYNTHETIC SAR SEGMENTATION QUANTITATIVE EVALUATION")
    print("================================================================================\n")

    for sc in scenes:
        print(f"--- Evaluating: {sc['display_name']} ---")
        print(f"Noise Profile: {sc['noise_profile']}")

        # 1. Run official detection pipeline
        det_result = detect_spill(sc["raster_file"], sc["georef_file"])
        raw_sar = cv2.imread(str(sc["raster_file"]), cv2.IMREAD_GRAYSCALE)
        gt_mask = cv2.imread(str(sc["gt_mask_file"]), cv2.IMREAD_GRAYSCALE)

        # 2. Extract detected masks
        contour_mask, polygon_mask = extract_detected_masks(
            sc["raster_file"], sc["georef_file"], det_result
        )

        # 3. Compute metrics against ground-truth mask
        m_contour = compute_binary_metrics(contour_mask, gt_mask)
        m_polygon = compute_binary_metrics(polygon_mask, gt_mask)

        # Calculate estimated physical area error
        with open(sc["georef_file"], "r", encoding="utf-8") as f:
            georef = json.load(f)
        bbox = georef["bbox"]
        center_lat = (bbox[1] + bbox[3]) / 2.0
        lon_km = (bbox[2] - bbox[0]) * 111.0 * np.cos(np.radians(center_lat))
        lat_km = (bbox[3] - bbox[1]) * 111.0
        pixel_area_km2 = (lon_km * lat_km) / float(raw_sar.shape[0] * raw_sar.shape[1])
        gt_area_km2 = round(m_contour["gt_area_px"] * pixel_area_km2, 2)
        det_area_km2 = det_result.spill_polygon["properties"]["area_sqkm"]
        rel_km2_error_pct = round(abs(det_area_km2 - gt_area_km2) / gt_area_km2 * 100.0, 2)

        print(f"  Confidence Score:         {det_result.confidence:.3f}")
        print(f"  Contour Mask IoU:         {m_contour['iou']:.4f}")
        print(f"  Contour Mask Dice / F1:   {m_contour['dice']:.4f}")
        print(f"  Contour Mask Precision:   {m_contour['precision']:.4f}")
        print(f"  Contour Mask Recall:      {m_contour['recall']:.4f}")
        print(f"  Pixel Area Error:         {m_contour['pred_area_px']} px vs {m_contour['gt_area_px']} px (Error: {m_contour['rel_area_error_pct']}%)")
        print(f"  Physical Area (km^2):     Detected {det_area_km2} km^2 vs GT {gt_area_km2} km^2 (Error: {rel_km2_error_pct}%)")
        print(f"  Polygon-Rasterized IoU:   {m_polygon['iou']:.4f}")
        print(f"  Polygon-Rasterized Dice:  {m_polygon['dice']:.4f}\n")

        # Record for CSV
        row = {
            "case_id": sc["case_id"],
            "scene_name": sc["scene_name"],
            "region": sc["display_name"],
            "noise_profile": sc["noise_profile"],
            "confidence_score": det_result.confidence,
            "damping_contrast_ratio": det_result.diagnostics.damping_contrast_ratio,
            "boundary_mean_gradient": det_result.diagnostics.boundary_mean_gradient,
            "aspect_ratio": det_result.diagnostics.elongation_aspect_ratio,
            "iou_jaccard": m_contour["iou"],
            "dice_f1": m_contour["dice"],
            "precision": m_contour["precision"],
            "recall": m_contour["recall"],
            "specificity": m_contour["specificity"],
            "detected_area_px": m_contour["pred_area_px"],
            "gt_area_px": m_contour["gt_area_px"],
            "area_diff_px": m_contour["area_diff_px"],
            "rel_area_error_pct": m_contour["rel_area_error_pct"],
            "detected_area_km2": det_area_km2,
            "gt_area_km2": gt_area_km2,
            "rel_km2_error_pct": rel_km2_error_pct,
            "polygon_iou": m_polygon["iou"],
            "polygon_dice": m_polygon["dice"],
            "polygon_rel_area_error_pct": m_polygon["rel_area_error_pct"],
            "true_positives": m_contour["tp"],
            "false_positives": m_contour["fp"],
            "false_negatives": m_contour["fn"],
            "true_negatives": m_contour["tn"],
        }
        all_metrics.append(row)

        # Store images for visualization
        error_overlay = generate_error_overlay(contour_mask, gt_mask)
        comparison_data.append({
            "title": sc["display_name"],
            "noise": sc["noise_profile"],
            "raw_sar": raw_sar,
            "gt_mask": gt_mask,
            "pred_mask": contour_mask,
            "overlay": error_overlay,
            "metrics": m_contour,
            "det_res": det_result,
        })

    # 4. Save CSV
    csv_file = out_dir / "segmentation_metrics.csv"
    with open(csv_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_metrics[0].keys()))
        writer.writeheader()
        writer.writerows(all_metrics)
    print(f"Saved quantitative metrics table to: {csv_file}")

    # 5. Generate Visual Comparison Figure
    fig, axes = plt.subplots(nrows=2, ncols=4, figsize=(18, 9))
    fig.patch.set_facecolor("#161a23")

    titles = [
        "1. Synthetic SAR Intensity (Input)",
        "2. Ground-Truth Spill Mask",
        "3. Detected Segmentation Mask",
        "4. Spatial Error Overlap Map",
    ]

    for row_idx, item in enumerate(comparison_data):
        m = item["metrics"]
        sub_info = f"IoU: {m['iou']:.3f} | Dice: {m['dice']:.3f} | Prec: {m['precision']:.3f} | Rec: {m['recall']:.3f} | Area Err: {m['rel_area_error_pct']}%"

        # Col 0: Raw SAR
        ax0 = axes[row_idx, 0]
        ax0.imshow(item["raw_sar"], cmap="gray")
        ax0.set_title(f"{titles[0]}\n{item['title'].split(':')[0]}", color="white", fontsize=11, fontweight="bold")
        ax0.axis("off")

        # Col 1: Ground Truth Mask
        ax1 = axes[row_idx, 1]
        ax1.imshow(item["gt_mask"], cmap="gray")
        ax1.set_title(f"{titles[1]}\nArea: {m['gt_area_px']:,} px", color="white", fontsize=11, fontweight="bold")
        ax1.axis("off")

        # Col 2: Predicted Mask
        ax2 = axes[row_idx, 2]
        ax2.imshow(item["pred_mask"], cmap="gray")
        ax2.set_title(f"{titles[2]}\nArea: {m['pred_area_px']:,} px", color="white", fontsize=11, fontweight="bold")
        ax2.axis("off")

        # Col 3: Overlap Map
        ax3 = axes[row_idx, 3]
        ax3.imshow(item["overlay"])
        ax3.set_title(f"{titles[3]}\n{sub_info}", color="#00e5ff", fontsize=10, fontweight="bold")
        ax3.axis("off")

    # Add legend at bottom
    legend_patches = [
        mpatches.Patch(color=(34/255, 180/255, 80/255), label="True Positive (Detected Slick)"),
        mpatches.Patch(color=(230/255, 50/255, 50/255), label="False Positive (Speckle Clutter Over-detection)"),
        mpatches.Patch(color=(40/255, 120/255, 240/255), label="False Negative (Missed Slick Boundary)"),
    ]
    fig.legend(
        handles=legend_patches,
        loc="lower center",
        ncol=3,
        fontsize=11,
        facecolor="#212735",
        edgecolor="#3a4459",
        labelcolor="white",
        bbox_to_anchor=(0.5, 0.01),
    )

    plt.tight_layout(rect=[0, 0.06, 1, 0.98])
    png_file = out_dir / "segmentation_comparison.png"
    plt.savefig(str(png_file), dpi=150, facecolor=fig.get_facecolor())
    plt.close()
    print(f"Saved visual comparison figure to: {png_file}")

    print("\n================================================================================")
    print("EVALUATION COMPLETE")
    print("================================================================================")


if __name__ == "__main__":
    run_evaluation()
