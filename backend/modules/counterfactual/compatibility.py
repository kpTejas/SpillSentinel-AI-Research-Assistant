"""
SpillSentinel Footprint Compatibility Scoring Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Compares observed SAR spill footprint against predicted counterfactual spill footprint:
1. IoU / Spatial overlap (w = 0.40)
2. Centroid separation distance (w = 0.35)
3. Mean spatial error (w = 0.15)
4. Area similarity ratio (w = 0.10)
"""

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import shapely.geometry
from modules.scoring.score_candidates import haversine_km
from modules.counterfactual.forward_drift import CounterfactualSimulationResult
from shared.schemas import CandidateComparison


WEIGHT_OVERLAP: float = 0.40
WEIGHT_CENTROID: float = 0.35
WEIGHT_SPATIAL_ERROR: float = 0.15
WEIGHT_AREA: float = 0.10

SIGMA_CENTROID_KM: float = 2.5
SIGMA_ERROR_KM: float = 3.0


def extract_polygon_geometry(poly_dict: Dict[str, Any]) -> shapely.geometry.Polygon:
    """Extracts a valid Shapely polygon from a GeoJSON Feature or Polygon."""
    if poly_dict.get("type") == "Feature":
        geom_data = poly_dict["geometry"]
    else:
        geom_data = poly_dict

    poly = shapely.geometry.shape(geom_data)
    if not poly.is_valid:
        poly = poly.buffer(0)
    return poly


def evaluate_footprint_compatibility(
    sim_result: CounterfactualSimulationResult,
    observed_polygon_dict: Dict[str, Any],
    observed_characterization: Dict[str, Any]
) -> CandidateComparison:
    """
    Computes quantitative spatial overlap and physical consistency metrics
    between the observed spill and the forward counterfactual simulation.
    """
    pred_poly = extract_polygon_geometry(sim_result.predicted_polygon)
    obs_poly = extract_polygon_geometry(observed_polygon_dict)

    # 1. IoU (Intersection over Union)
    if pred_poly.intersects(obs_poly):
        inter_area = pred_poly.intersection(obs_poly).area
        union_area = pred_poly.union(obs_poly).area
        iou = float(inter_area / max(union_area, 1e-9))
    else:
        iou = 0.0
    s_overlap = max(0.0, min(1.0, iou))

    # 2. Centroid Separation Distance
    obs_centroid = observed_characterization.get("centroid")
    if not obs_centroid:
        obs_centroid = [float(obs_poly.centroid.x), float(obs_poly.centroid.y)]
    pred_centroid = sim_result.predicted_centroid

    centroid_dist_km = haversine_km(
        pred_centroid[0], pred_centroid[1],
        obs_centroid[0], obs_centroid[1]
    )
    s_centroid = math.exp(- (centroid_dist_km ** 2) / (2.0 * (SIGMA_CENTROID_KM ** 2)))
    s_centroid = max(0.0, min(1.0, s_centroid))

    # 3. Spatial Error (average distance of forward particles to observed centroid)
    particles = sim_result.particles
    m_per_lat = 110540.0
    particle_dists_km = []
    cos_lat = math.cos(math.radians(obs_centroid[1]))
    for i in range(len(particles)):
        d = haversine_km(particles[i, 0], particles[i, 1], obs_centroid[0], obs_centroid[1])
        particle_dists_km.append(d)

    spatial_error_km = float(np.mean(particle_dists_km)) if particle_dists_km else centroid_dist_km
    s_error = math.exp(- spatial_error_km / SIGMA_ERROR_KM)
    s_error = max(0.0, min(1.0, s_error))

    # 4. Area Similarity Ratio
    obs_area_km2 = float(observed_characterization.get("area_km2", 1.0))
    pred_area_km2 = sim_result.predicted_area_km2
    area_ratio = min(obs_area_km2, pred_area_km2) / max(obs_area_km2, pred_area_km2, 1e-4)
    s_area = max(0.0, min(1.0, area_ratio))

    # Weighted Composite Counterfactual Score
    cf_score = (
        WEIGHT_OVERLAP * s_overlap +
        WEIGHT_CENTROID * s_centroid +
        WEIGHT_SPATIAL_ERROR * s_error +
        WEIGHT_AREA * s_area
    )
    cf_score = round(max(0.0, min(1.0, cf_score)), 4)

    notes = (
        f"Counterfactual simulation forward {sim_result.forward_hours}h from "
        f"{sim_result.release_time}. IoU: {iou:.3f}, centroid separation: {centroid_dist_km:.2f} km, "
        f"spatial error: {spatial_error_km:.2f} km, area ratio: {s_area:.3f}."
    )

    return CandidateComparison(
        candidate_id=sim_result.vessel_id,
        vessel_name=sim_result.vessel_name,
        release_time=sim_result.release_time,
        release_position=sim_result.release_position,
        predicted_polygon=sim_result.predicted_polygon,
        observed_polygon=observed_polygon_dict,
        predicted_centroid=[round(pred_centroid[0], 5), round(pred_centroid[1], 5)],
        predicted_area_km2=round(pred_area_km2, 3),
        centroid_distance_km=round(centroid_dist_km, 3),
        spatial_error_km=round(spatial_error_km, 3),
        area_similarity=round(s_area, 3),
        compatibility_score=cf_score,
        iou=round(iou, 4),
        provenance="simplified",
        notes=notes
    )
