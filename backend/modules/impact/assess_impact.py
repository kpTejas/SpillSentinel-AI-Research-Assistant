"""
SpillSentinel Marine Protected Area Impact Assessment Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Computes spatial overlap, geodesic intersection area, and temporal contact horizons
between model-estimated forecast spill footprints and Marine Protected Areas using Shapely and PyProj.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyproj
import shapely.geometry
from shapely.geometry.base import BaseGeometry

from modules.forecasting.forecast import compute_geodesic_area_km2
from shared.schemas import (
    ForecastStage,
    HorizonImpactMetric,
    ImpactAssessmentStage,
    MarineProtectedArea,
    MPAImpactAssessment,
)


def load_case_mpas(case_id: str, base_data_dir: Path) -> List[MarineProtectedArea]:
    """
    Loads Marine Protected Area boundaries for a case.
    Prioritizes authoritative files ('authoritative_mpas_{case_id}.json')
    if available; falls back to clearly labeled demonstration files
    ('demonstration_mpas_{case_id}.json').
    """
    mpa_dir = base_data_dir / "marine_protected_areas"
    if not mpa_dir.is_dir():
        raise FileNotFoundError(f"Marine Protected Areas directory not found: {mpa_dir}")

    # 1. Check for authoritative dataset
    authoritative_file = mpa_dir / f"authoritative_mpas_{case_id}.json"
    demo_file = mpa_dir / f"demonstration_mpas_{case_id}.json"

    target_file = authoritative_file if authoritative_file.is_file() else demo_file

    if not target_file.is_file():
        raise FileNotFoundError(
            f"No Marine Protected Area boundary dataset found for case '{case_id}' in {mpa_dir}."
        )

    with open(target_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    features = data.get("features", [])
    mpas: List[MarineProtectedArea] = []

    for feat in features:
        props = feat.get("properties", {})
        geom_dict = feat.get("geometry", {})
        geom = shapely.geometry.shape(geom_dict)
        if not geom.is_valid:
            geom = geom.buffer(0)

        area_km2 = compute_geodesic_area_km2(geom)

        mpas.append(
            MarineProtectedArea(
                id=props.get("id", f"MPA_{len(mpas) + 1}"),
                name=props.get("name", "Unnamed Protected Area"),
                designation=props.get("designation", "Marine Reserve"),
                data_status=props.get("data_status", "demonstration"),
                source=props.get("source", "Prototype boundary dataset"),
                retrieval_date=props.get("retrieval_date"),
                area_km2=round(area_km2, 2),
                boundary=feat,
            )
        )

    return mpas


def assess_mpa_impact(
    case_id: str,
    forecast_stage: ForecastStage,
    base_data_dir: Path,
    mpas: Optional[List[MarineProtectedArea]] = None,
) -> ImpactAssessmentStage:
    """
    Evaluates spatial intersection between forecast spill footprints and Marine Protected Areas
    across all simulated forecast horizons (+6h, +12h, +24h, +48h).
    Calculates exact geodesic intersection area in km2, overlap percentage of MPA,
    and earliest contact horizon.
    """
    if mpas is None:
        mpas = load_case_mpas(case_id, base_data_dir)

    assessments: List[MPAImpactAssessment] = []
    overall_earliest_contact: Optional[int] = None

    for mpa in mpas:
        mpa_geom = shapely.geometry.shape(mpa.boundary.get("geometry", {}))
        if not mpa_geom.is_valid:
            mpa_geom = mpa_geom.buffer(0)

        mpa_total_area = mpa.area_km2
        horizon_metrics: List[HorizonImpactMetric] = []
        earliest_horizon_for_mpa: Optional[int] = None
        max_inter_area = 0.0
        max_pct_overlap = 0.0

        for horizon in forecast_stage.horizons:
            cov_status = getattr(horizon, "coverage_status", "valid")
            fp_feat = horizon.predicted_footprint
            fp_area = horizon.estimated_area_km2

            if cov_status == "insufficient_environmental_coverage" or fp_feat is None or fp_area is None:
                # Footprint is scientifically unavailable due to boundary departure
                horizon_metrics.append(
                    HorizonImpactMetric(
                        horizon_hours=horizon.horizon_hours,
                        forecast_time=horizon.forecast_timestamp,
                        coverage_status="insufficient_environmental_coverage",
                        status_reason=horizon.status_reason or "Forecast footprint unavailable due to insufficient environmental coverage",
                        footprint_area_km2=None,
                        intersection_area_km2=0.0,
                        pct_mpa_overlapped=0.0,
                        pct_footprint_in_mpa=0.0,
                        overlap_detected=False,
                    )
                )
                continue

            fp_geom = shapely.geometry.shape(fp_feat.get("geometry", {}))
            if not fp_geom.is_valid:
                fp_geom = fp_geom.buffer(0)

            # Perform spatial intersection
            try:
                intersection = fp_geom.intersection(mpa_geom)
            except Exception:
                intersection = shapely.geometry.Polygon()

            # Handle geometry types (handle no-overlap, boundary touching, multi-polygons)
            inter_area_km2 = 0.0
            overlap_detected = False

            if intersection.is_empty:
                inter_area_km2 = 0.0
                overlap_detected = False
            elif intersection.geom_type in ["Polygon", "MultiPolygon"]:
                inter_area_km2 = compute_geodesic_area_km2(intersection)
                overlap_detected = inter_area_km2 > 0.001  # > 1000 m2 meaningful overlap
            elif intersection.geom_type == "GeometryCollection":
                # Extract only 2D polygonal areas (ignore boundary points or line contacts)
                polys = [g for g in intersection.geoms if g.geom_type in ["Polygon", "MultiPolygon"]]
                if polys:
                    inter_area_km2 = sum(compute_geodesic_area_km2(p) for p in polys)
                    overlap_detected = inter_area_km2 > 0.001
                else:
                    inter_area_km2 = 0.0
                    overlap_detected = False
            else:
                # Boundary touching only (Point or LineString) - zero areal overlap
                inter_area_km2 = 0.0
                overlap_detected = False

            # Calculate percentages
            pct_mpa = (inter_area_km2 / mpa_total_area * 100.0) if mpa_total_area > 0 else 0.0
            pct_fp = (inter_area_km2 / fp_area * 100.0) if fp_area and fp_area > 0 else 0.0

            if overlap_detected and earliest_horizon_for_mpa is None:
                earliest_horizon_for_mpa = horizon.horizon_hours

            if inter_area_km2 > max_inter_area:
                max_inter_area = inter_area_km2
                max_pct_overlap = pct_mpa

            horizon_metrics.append(
                HorizonImpactMetric(
                    horizon_hours=horizon.horizon_hours,
                    forecast_time=horizon.forecast_timestamp,
                    coverage_status=cov_status,
                    status_reason=horizon.status_reason,
                    footprint_area_km2=round(fp_area, 2),
                    intersection_area_km2=round(inter_area_km2, 2),
                    pct_mpa_overlapped=round(pct_mpa, 2),
                    pct_footprint_in_mpa=round(pct_fp, 2),
                    overlap_detected=overlap_detected,
                )
            )

        if earliest_horizon_for_mpa is not None:
            if overall_earliest_contact is None or earliest_horizon_for_mpa < overall_earliest_contact:
                overall_earliest_contact = earliest_horizon_for_mpa

        assessments.append(
            MPAImpactAssessment(
                mpa_id=mpa.id,
                mpa_name=mpa.name,
                mpa_designation=mpa.designation,
                data_status=mpa.data_status,
                mpa_total_area_km2=round(mpa_total_area, 2),
                earliest_overlap_horizon_hours=earliest_horizon_for_mpa,
                max_overlap_area_km2=round(max_inter_area, 2),
                max_pct_mpa_overlapped=round(max_pct_overlap, 2),
                horizon_metrics=horizon_metrics,
            )
        )

    any_overlap = any(a.max_overlap_area_km2 > 0 for a in assessments)

    return ImpactAssessmentStage(
        stage="impact",
        case_id=case_id,
        observation_time=forecast_stage.observation_time,
        mpas=mpas,
        impacts=assessments,
        any_overlap_detected=any_overlap,
        earliest_contact_hours=overall_earliest_contact,
        disclaimer=(
            "Calculated values represent spatial intersection between model-estimated "
            "spill footprints and Marine Protected Area boundaries. Geographic overlap "
            "indicates potential exposure risk and does not establish confirmed ecological damage."
        ),
    )
