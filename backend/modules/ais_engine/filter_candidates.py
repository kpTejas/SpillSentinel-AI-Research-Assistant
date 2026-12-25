"""
SpillSentinel AIS Candidate Filtering Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Filters raw AIS vessel tracks using a spatio-temporal reachability gate:
1. Temporal Window: Release-time window [T_start - buffer, T_end + buffer] (buffer = 1.0 hr).
2. Spatial Gate: Must pass within R_gate (10.0 km) of an origin cell with probability weight >= 0.15.
"""

import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


REACHABILITY_RADIUS_KM: float = 10.0
TEMPORAL_BUFFER_HOURS: float = 1.0
MIN_HEATMAP_WEIGHT: float = 0.15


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


def filter_ais_candidates(
    ais_data: List[Dict[str, Any]],
    origin_heatmap: Dict[str, Any],
    release_time_window: Dict[str, Any],
    reachability_radius_km: float = REACHABILITY_RADIUS_KM,
    temporal_buffer_hours: float = TEMPORAL_BUFFER_HOURS,
    min_heatmap_weight: float = MIN_HEATMAP_WEIGHT
) -> Dict[str, Any]:
    """
    Filter AIS vessel tracks against origin heatmap and release-time window.

    Returns:
        Dict containing:
            - 'passed': list of candidate dicts passing the reachability gate
            - 'rejected': list of rejected candidate dicts with rationale
            - 'criteria': dict of parameter thresholds used
            - 'total_ingested': total vessels analyzed
            - 'total_filtered': vessels passing reachability
    """
    t_start = parse_iso_utc(release_time_window["start"]) - timedelta(hours=temporal_buffer_hours)
    t_end = parse_iso_utc(release_time_window["end"]) + timedelta(hours=temporal_buffer_hours)

    # Extract high-probability origin points (weight >= min_heatmap_weight)
    origin_points: List[Tuple[float, float, float]] = []
    features = origin_heatmap.get("features", [])
    for feat in features:
        props = feat.get("properties", {})
        weight = props.get("weight", 0.0)
        if weight >= min_heatmap_weight:
            coords = feat["geometry"]["coordinates"]
            origin_points.append((coords[0], coords[1], weight))

    if not origin_points and features:
        # Fallback to top 10 features if no point exceeded min_heatmap_weight
        sorted_feats = sorted(features, key=lambda f: f.get("properties", {}).get("weight", 0.0), reverse=True)
        for feat in sorted_feats[:10]:
            coords = feat["geometry"]["coordinates"]
            origin_points.append((coords[0], coords[1], feat.get("properties", {}).get("weight", 0.1)))

    passed_candidates: List[Dict[str, Any]] = []
    rejected_candidates: List[Dict[str, Any]] = []

    for vessel in ais_data:
        vessel_id = vessel["id"]
        pings = vessel.get("pings", [])

        # Step 1: Check if any pings fall within buffered release time window
        window_pings = []
        for p in pings:
            p_time = parse_iso_utc(p["timestamp"])
            if t_start <= p_time <= t_end:
                window_pings.append((p_time, p))

        if not window_pings:
            # Check if all pings are strictly before or strictly after
            all_times = [parse_iso_utc(p["timestamp"]) for p in pings]
            if all_times and all(t < t_start for t in all_times):
                reason = f"Temporal mismatch: all pings prior to window start ({t_start.isoformat()})"
            elif all_times and all(t > t_end for t in all_times):
                reason = f"Temporal mismatch: all pings after window end ({t_end.isoformat()})"
            else:
                reason = "Temporal mismatch: no pings recorded within buffered release window"

            rejected_candidates.append({
                "id": vessel_id,
                "name": vessel.get("name"),
                "rejection_reason": reason
            })
            continue

        # Step 2: Check spatial proximity across pings in the window
        min_dist = float("inf")
        closest_ping = None
        closest_origin_pt = None

        for p_time, p in window_pings:
            p_lon, p_lat = p["lon"], p["lat"]
            for o_lon, o_lat, o_weight in origin_points:
                d = haversine_km(p_lon, p_lat, o_lon, o_lat)
                if d < min_dist:
                    min_dist = d
                    closest_ping = p
                    closest_origin_pt = (o_lon, o_lat, o_weight)

        if min_dist <= reachability_radius_km:
            candidate_record = dict(vessel)
            candidate_record["reachability"] = {
                "min_distance_km": round(min_dist, 3),
                "closest_ping": closest_ping,
                "closest_origin_cell": closest_origin_pt,
                "window_pings_count": len(window_pings)
            }
            passed_candidates.append(candidate_record)
        else:
            rejected_candidates.append({
                "id": vessel_id,
                "name": vessel.get("name"),
                "rejection_reason": (
                    f"Spatial reachability exceeded: minimum distance {min_dist:.2f} km "
                    f"> {reachability_radius_km:.1f} km gate"
                ),
                "min_distance_km": round(min_dist, 3)
            })

    return {
        "passed": passed_candidates,
        "rejected": rejected_candidates,
        "criteria": {
            "reachability_radius_km": reachability_radius_km,
            "temporal_buffer_hours": temporal_buffer_hours,
            "min_heatmap_weight": min_heatmap_weight,
            "window_start_utc": t_start.isoformat(),
            "window_end_utc": t_end.isoformat()
        },
        "total_ingested": len(ais_data),
        "total_filtered": len(passed_candidates)
    }
