"""
SpillSentinel Multi-Factor Candidate Scoring Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Computes 4 independent normalized attribution factors [0.0, 1.0]:
1. Spatial proximity to origin probability peak (w = 0.35)
2. Temporal alignment with estimated release peak (w = 0.30)
3. Trajectory consistency with spill orientation & underway speed (w = 0.20)
4. Behavioral anomalies: AIS dark gaps, speed drops, vessel risk (w = 0.15)
"""

import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from shared.schemas import CandidateScores, AISVesselCandidate


# Attribution Factor Weights (Sum = 1.00)
WEIGHT_SPATIAL: float = 0.35
WEIGHT_TEMPORAL: float = 0.30
WEIGHT_TRAJECTORY: float = 0.20
WEIGHT_BEHAVIORAL: float = 0.15

# Kernel Parameters
SIGMA_SPATIAL_KM: float = 2.5
SIGMA_TEMPORAL_HOURS: float = 1.5

# Behavioral Thresholds
AIS_GAP_THRESHOLD_MINUTES: float = 45.0
SPEED_DROP_THRESHOLD_KTS: float = 3.0
COURSE_CHANGE_THRESHOLD_DEG: float = 25.0

HIGH_RISK_VESSEL_TYPES = {
    "crude oil tanker", "oil tanker", "product tanker",
    "chemical tanker", "bunker tanker", "oil products tanker"
}


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in kilometers."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (math.sin(delta_phi / 2.0) ** 2 +
         math.cos(phi1) * math.cos(phi2) * (math.sin(delta_lambda / 2.0) ** 2))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def parse_iso_utc(ts_str: str) -> datetime:
    """Parse ISO 8601 UTC timestamp."""
    return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))


def find_origin_peak_coordinates(origin_heatmap: Dict[str, Any]) -> Tuple[float, float]:
    """Identify coordinate with maximum probability weight in origin heatmap."""
    features = origin_heatmap.get("features", [])
    if not features:
        return (0.0, 0.0)

    best_coord = features[0]["geometry"]["coordinates"]
    best_weight = -1.0

    for feat in features:
        w = feat.get("properties", {}).get("weight", 0.0)
        if w > best_weight:
            best_weight = w
            best_coord = feat["geometry"]["coordinates"]

    return (best_coord[0], best_coord[1])


def compute_spatial_score(min_distance_km: float) -> float:
    """Gaussian decay kernel over distance to origin peak."""
    score = math.exp(- (min_distance_km ** 2) / (2.0 * (SIGMA_SPATIAL_KM ** 2)))
    return max(0.0, min(1.0, score))


def compute_temporal_score(time_delta_hours: float) -> float:
    """Gaussian decay kernel over time delta from release peak."""
    score = math.exp(- (time_delta_hours ** 2) / (2.0 * (SIGMA_TEMPORAL_HOURS ** 2)))
    return max(0.0, min(1.0, score))


def compute_trajectory_score(
    vessel_cog: Optional[float],
    vessel_sog: Optional[float],
    spill_orientation_deg: float
) -> Tuple[float, Dict[str, Any]]:
    """
    Evaluate alignment between vessel heading and spill major axis,
    and operational consistency of vessel speed for underway discharge.
    """
    details = {}
    if vessel_cog is None:
        align_score = 0.5
        details["cog_diff_deg"] = None
    else:
        # Axial orientation difference [0, 90] degrees
        v_axis = vessel_cog % 180.0
        s_axis = spill_orientation_deg % 180.0
        delta_deg = abs(v_axis - s_axis)
        delta_deg = min(delta_deg, 180.0 - delta_deg)
        details["cog_diff_deg"] = round(delta_deg, 1)
        align_score = math.cos(math.radians(delta_deg)) ** 2

    # Speed consistency: MARPOL underway discharge window 7-16 kts
    sog = vessel_sog if vessel_sog is not None else 10.0
    details["sog_knots"] = sog
    if 7.0 <= sog <= 16.0:
        speed_score = 1.0
    elif (4.0 <= sog < 7.0) or (16.0 < sog <= 20.0):
        speed_score = 0.65
    elif (1.0 <= sog < 4.0) or (20.0 < sog <= 24.0):
        speed_score = 0.35
    else:
        # Stationary or extreme speed
        speed_score = 0.10

    trajectory_score = 0.70 * align_score + 0.30 * speed_score
    details["align_component"] = round(align_score, 3)
    details["speed_component"] = round(speed_score, 3)
    return max(0.0, min(1.0, trajectory_score)), details


def compute_behavioral_score(
    vessel: Dict[str, Any],
    pings: List[Dict[str, Any]],
    closest_idx: int
) -> Tuple[float, List[str], Dict[str, Any]]:
    """
    Detect behavioral anomalies:
    1. AIS dark period / gap > 45 minutes
    2. Sudden speed drop or course alteration
    3. Cargo risk (tanker vs general)
    """
    score = 0.10  # baseline
    flags: List[str] = []
    details: Dict[str, Any] = {}

    # Check AIS transmission gaps between consecutive pings
    max_gap_minutes = 0.0
    gap_detected = False
    for i in range(len(pings) - 1):
        t1 = parse_iso_utc(pings[i]["timestamp"])
        t2 = parse_iso_utc(pings[i + 1]["timestamp"])
        gap_min = (t2 - t1).total_seconds() / 60.0
        if gap_min > max_gap_minutes:
            max_gap_minutes = gap_min
        if gap_min >= AIS_GAP_THRESHOLD_MINUTES:
            gap_detected = True

    details["max_ping_gap_minutes"] = round(max_gap_minutes, 1)
    if gap_detected:
        flags.append(f"AIS dark period detected ({round(max_gap_minutes)} min gap in broadcast)")
        score += 0.45

    # Check for maneuver or speed alteration near closest approach
    maneuver_detected = False
    for i in range(len(pings) - 1):
        sog_diff = abs(pings[i].get("sog", 0) - pings[i + 1].get("sog", 0))
        cog_diff = abs(pings[i].get("cog", 0) - pings[i + 1].get("cog", 0))
        cog_diff = min(cog_diff, 360.0 - cog_diff)
        if sog_diff >= SPEED_DROP_THRESHOLD_KTS or cog_diff >= COURSE_CHANGE_THRESHOLD_DEG:
            maneuver_detected = True
            details["max_sog_drop_kts"] = round(sog_diff, 1)
            details["max_cog_change_deg"] = round(cog_diff, 1)
            break

    if maneuver_detected:
        flags.append("Abrupt speed drop / course maneuver observed near discharge sector")
        score += 0.25

    # Check vessel type risk
    vtype = str(vessel.get("vessel_type", "")).lower()
    if any(rt in vtype for rt in HIGH_RISK_VESSEL_TYPES):
        flags.append(f"High-risk cargo category: {vessel.get('vessel_type')}")
        score += 0.20
    else:
        score += 0.05

    behavioral_score = max(0.0, min(1.0, score))
    return behavioral_score, flags, details


def score_candidates(
    candidates: List[Dict[str, Any]],
    origin_stage: Dict[str, Any],
    detection_stage: Dict[str, Any]
) -> List[AISVesselCandidate]:
    """
    Score and rank candidate vessels based on 4 independent factors.
    Returns a sorted list of AISVesselCandidate objects.
    """
    origin_heatmap = origin_stage.get("origin_heatmap") or origin_stage.get("heatmap", {})
    peak_lon, peak_lat = find_origin_peak_coordinates(origin_heatmap)

    # Determine peak release timestamp
    peak_str = origin_stage.get("estimated_release_peak")
    if not peak_str:
        rw = origin_stage.get("release_time_window", {})
        t_start = parse_iso_utc(rw.get("start", "2024-01-01T00:00:00Z"))
        t_end = parse_iso_utc(rw.get("end", "2024-01-01T00:00:00Z"))
        t_peak = t_start + (t_end - t_start) / 2
    else:
        t_peak = parse_iso_utc(peak_str)

    spill_char = detection_stage.get("characterization", {})
    spill_orientation_deg = spill_char.get("orientation_deg", 0.0)

    scored_vessels: List[AISVesselCandidate] = []

    for vessel in candidates:
        vessel_id = vessel["id"]
        pings = vessel.get("pings", [])
        if not pings:
            continue

        # Find closest approach ping to origin peak
        min_dist_km = float("inf")
        closest_ping = pings[0]
        closest_idx = 0

        for idx, p in enumerate(pings):
            d = haversine_km(p["lon"], p["lat"], peak_lon, peak_lat)
            if d < min_dist_km:
                min_dist_km = d
                closest_ping = p
                closest_idx = idx

        closest_time = parse_iso_utc(closest_ping["timestamp"])
        time_delta_hours = abs((closest_time - t_peak).total_seconds()) / 3600.0

        # 1. Spatial Score
        s_spatial = compute_spatial_score(min_dist_km)

        # 2. Temporal Score
        s_temporal = compute_temporal_score(time_delta_hours)

        # 3. Trajectory Score
        s_traj, traj_details = compute_trajectory_score(
            closest_ping.get("cog"),
            closest_ping.get("sog"),
            spill_orientation_deg
        )

        # 4. Behavioral Score
        s_behav, anomaly_flags, behav_details = compute_behavioral_score(
            vessel, pings, closest_idx
        )

        # Weighted Composite Score
        overall = (
            WEIGHT_SPATIAL * s_spatial +
            WEIGHT_TEMPORAL * s_temporal +
            WEIGHT_TRAJECTORY * s_traj +
            WEIGHT_BEHAVIORAL * s_behav
        )
        overall = max(0.0, min(1.0, overall))

        scores_obj = CandidateScores(
            spatial_score=round(s_spatial, 4),
            temporal_score=round(s_temporal, 4),
            trajectory_score=round(s_traj, 4),
            behavioral_score=round(s_behav, 4),
            overall_score=round(overall, 4),
            weights={
                "spatial": WEIGHT_SPATIAL,
                "temporal": WEIGHT_TEMPORAL,
                "trajectory": WEIGHT_TRAJECTORY,
                "behavioral": WEIGHT_BEHAVIORAL
            },
            anomaly_flags=anomaly_flags,
            details={
                "min_distance_km": round(min_dist_km, 3),
                "closest_approach_time": closest_ping["timestamp"],
                "time_delta_to_peak_hours": round(time_delta_hours, 2),
                "trajectory_analysis": traj_details,
                "behavioral_analysis": behav_details,
                "origin_peak_coordinates": [round(peak_lon, 5), round(peak_lat, 5)]
            }
        )

        # Build GeoJSON Feature for track
        coords = [[p["lon"], p["lat"]] for p in pings]
        timestamps = [p["timestamp"] for p in pings]
        sogs = [p.get("sog", 0.0) for p in pings]
        cogs = [p.get("cog", 0.0) for p in pings]

        track_feature = {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": coords
            },
            "properties": {
                "timestamps": timestamps,
                "sog": sogs,
                "cog": cogs
            }
        }

        candidate_obj = AISVesselCandidate(
            id=vessel_id,
            name=vessel.get("name", "UNKNOWN"),
            mmsi=str(vessel.get("mmsi", "")),
            imo=str(vessel.get("imo", "")) if vessel.get("imo") else None,
            vessel_type=vessel.get("vessel_type", "Unknown"),
            flag=vessel.get("flag", "Unknown"),
            track=track_feature,
            score=round(overall, 2),
            rank=0,  # will be assigned after sorting
            closest_distance_km=round(min_dist_km, 2),
            speed_knots=round(closest_ping.get("sog", 0.0), 1),
            scores=scores_obj
        )
        scored_vessels.append(candidate_obj)

    # Sort descending by composite score
    scored_vessels.sort(key=lambda v: v.scores.overall_score if v.scores else 0.0, reverse=True)

    # Assign sequential ranks 1, 2, ...
    for rank_idx, v in enumerate(scored_vessels, start=1):
        v.rank = rank_idx

    return scored_vessels
