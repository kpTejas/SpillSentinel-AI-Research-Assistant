"""
SpillSentinel Counterfactual Forward Drift Simulation Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Simulates forward Lagrangian particle advection driven by surface currents,
windage (3%), and turbulent diffusion from a candidate's actual AIS position
to the SAR observation timestamp.
"""

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import shapely.geometry
from modules.drift_engine.backtrack import EnvironmentGridInterpolator, parse_iso_timestamp


@dataclass
class CounterfactualSimulationResult:
    vessel_id: str
    vessel_name: str
    release_position: List[float]
    release_time: str
    observation_time: str
    forward_hours: float
    predicted_centroid: List[float]
    predicted_area_km2: float
    predicted_polygon: Dict[str, Any]
    particles: np.ndarray
    provenance: str = "simplified"


def extract_vessel_pings(vessel_record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extracts or reconstructs a normalized list of timestamped pings."""
    if "pings" in vessel_record and vessel_record["pings"]:
        return vessel_record["pings"]

    # Reconstruct from GeoJSON track
    track = vessel_record.get("track", {})
    geom = track.get("geometry", {})
    props = track.get("properties", {})
    coords = geom.get("coordinates", [])
    timestamps = props.get("timestamps", [])
    sogs = props.get("sog", [10.0] * len(coords))
    cogs = props.get("cog", [0.0] * len(coords))

    pings = []
    for i in range(min(len(coords), len(timestamps))):
        pings.append({
            "timestamp": timestamps[i],
            "lon": coords[i][0],
            "lat": coords[i][1],
            "sog": sogs[i] if i < len(sogs) else 10.0,
            "cog": cogs[i] if i < len(cogs) else 0.0,
        })
    return pings


def find_candidate_release_point(
    pings: List[Dict[str, Any]],
    release_peak_time: str
) -> Dict[str, Any]:
    """
    Identifies the vessel's actual AIS position and timestamp closest
    in time to the inferred release-time window peak.
    """
    target_dt = parse_iso_timestamp(release_peak_time)
    best_ping = pings[0]
    min_diff_sec = float("inf")

    for p in pings:
        p_dt = parse_iso_timestamp(p["timestamp"])
        diff_sec = abs((p_dt - target_dt).total_seconds())
        if diff_sec < min_diff_sec:
            min_diff_sec = diff_sec
            best_ping = p

    return best_ping


def run_forward_counterfactual(
    vessel_record: Dict[str, Any],
    env_data: Dict[str, Any],
    observation_time: str,
    release_peak_time: str,
    n_particles: int = 150,
    dt_minutes: float = 15.0,
    diffusion_coeff: float = 2.5,
    seed: int = 42,
) -> CounterfactualSimulationResult:
    """
    Simulates forward Lagrangian drift from the candidate's actual AIS location
    near the release window to the observation time.
    """
    np.random.seed(seed)
    pings = extract_vessel_pings(vessel_record)
    if not pings:
        raise ValueError(f"No AIS pings available for vessel {vessel_record.get('id')}")

    release_ping = find_candidate_release_point(pings, release_peak_time)
    rel_lon = float(release_ping["lon"])
    rel_lat = float(release_ping["lat"])
    rel_time_str = release_ping["timestamp"]

    t_rel = parse_iso_timestamp(rel_time_str)
    t_obs = parse_iso_timestamp(observation_time)
    fwd_seconds = (t_obs - t_rel).total_seconds()

    vessel_id = vessel_record.get("id", "unknown")
    vessel_name = vessel_record.get("name", "Unknown Vessel")

    interpolator = EnvironmentGridInterpolator(env_data)

    if fwd_seconds <= 0:
        # Edge case: ping occurred at or after observation time
        particles = np.array([[rel_lon, rel_lat] for _ in range(n_particles)], dtype=np.float64)
        pred_centroid = [rel_lon, rel_lat]
        pt = shapely.geometry.Point(rel_lon, rel_lat)
        poly = pt.buffer(0.001)
        pred_area_km2 = 0.01
    else:
        # Seed particles around release position
        # Heading orientation dispersion (50m - 100m initial swath)
        cog = float(release_ping.get("cog", 0.0))
        rad_cog = math.radians(cog)
        particles = []
        for _ in range(n_particles):
            # Minor random spread along and across ship track
            along = np.random.normal(0.0, 0.0008)
            across = np.random.normal(0.0, 0.0004)
            dlon = (along * math.sin(rad_cog) + across * math.cos(rad_cog))
            dlat = (along * math.cos(rad_cog) - across * math.sin(rad_cog))
            particles.append([rel_lon + dlon, rel_lat + dlat])
        particles = np.array(particles, dtype=np.float64)

        dt_sec = dt_minutes * 60.0
        total_steps = max(1, int(fwd_seconds / dt_sec))
        step_dt = fwd_seconds / total_steps  # exact step size to match t_obs precisely

        m_per_lat = 110540.0

        for step in range(total_steps):
            for i in range(n_particles):
                lon, lat = particles[i, 0], particles[i, 1]
                m_per_lon = 111320.0 * math.cos(math.radians(lat))

                u_drift, v_drift = interpolator.get_drift_velocity(lon, lat)

                # Forward advection displacement
                dx_adv = u_drift * step_dt
                dy_adv = v_drift * step_dt

                # Stochastic random walk diffusion
                dx_diff = float(np.random.normal(0.0, math.sqrt(2.0 * diffusion_coeff * step_dt)))
                dy_diff = float(np.random.normal(0.0, math.sqrt(2.0 * diffusion_coeff * step_dt)))

                particles[i, 0] += (dx_adv + dx_diff) / max(m_per_lon, 1e-4)
                particles[i, 1] += (dy_adv + dy_diff) / m_per_lat

        pred_centroid = [float(np.mean(particles[:, 0])), float(np.mean(particles[:, 1]))]

        # Construct smooth footprint polygon: convex hull + small buffer (approx 200m)
        mp = shapely.geometry.MultiPoint(particles)
        hull = mp.convex_hull
        buffer_deg = 0.0025  # ~250m buffer
        poly = hull.buffer(buffer_deg)
        if not poly.is_valid:
            poly = poly.buffer(0)

        # Geodesic area calculation
        cos_lat = math.cos(math.radians(pred_centroid[1]))
        pred_area_km2 = float(poly.area * (111.32 * cos_lat) * 110.54)

    # Convert polygon to GeoJSON Feature
    if poly.geom_type == "Polygon":
        coords = [list(poly.exterior.coords)]
    elif poly.geom_type == "MultiPolygon":
        coords = [list(poly.geoms[0].exterior.coords)]
    else:
        coords = [[[pred_centroid[0] - 0.005, pred_centroid[1] - 0.005],
                   [pred_centroid[0] + 0.005, pred_centroid[1] - 0.005],
                   [pred_centroid[0] + 0.005, pred_centroid[1] + 0.005],
                   [pred_centroid[0] - 0.005, pred_centroid[1] + 0.005],
                   [pred_centroid[0] - 0.005, pred_centroid[1] - 0.005]]]

    poly_feature = {
        "type": "Feature",
        "geometry": {
            "type": "Polygon",
            "coordinates": coords
        },
        "properties": {
            "vessel_id": vessel_id,
            "vessel_name": vessel_name,
            "release_time": rel_time_str,
            "observation_time": observation_time,
            "forward_hours": round(fwd_seconds / 3600.0, 2),
            "predicted_area_km2": round(pred_area_km2, 3),
            "predicted_centroid": [round(pred_centroid[0], 5), round(pred_centroid[1], 5)],
            "provenance": "simplified"
        }
    }

    return CounterfactualSimulationResult(
        vessel_id=vessel_id,
        vessel_name=vessel_name,
        release_position=[round(rel_lon, 5), round(rel_lat, 5)],
        release_time=rel_time_str,
        observation_time=observation_time,
        forward_hours=round(fwd_seconds / 3600.0, 2),
        predicted_centroid=[round(pred_centroid[0], 5), round(pred_centroid[1], 5)],
        predicted_area_km2=round(pred_area_km2, 3),
        predicted_polygon=poly_feature,
        particles=particles,
        provenance="simplified"
    )
