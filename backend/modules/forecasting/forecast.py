"""
SpillSentinel Spill Spread Forecasting Engine
SIH26143 - Oil-spill vessel attribution investigation platform

Simulates forward Lagrangian particle advection and turbulent diffusion
originating from the observed SAR oil-spill polygon at observation time t_obs
to forecast spread at +6, +12, +24, and +48 hours.
"""

from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pyproj
import shapely.geometry

from modules.drift_engine.backtrack import (
    EnvironmentGridInterpolator,
    parse_iso_timestamp,
    seed_particles_in_polygon,
)
from shared.schemas import (
    ForecastHorizonResult,
    ForecastProvenance,
    ForecastStage,
)

# Initialize WGS84 Geod for geodesic area and distance calculations
WGS84_GEOD = pyproj.Geod(ellps="WGS84")


def compute_geodesic_area_km2(geom: shapely.geometry.base.BaseGeometry) -> float:
    """
    Calculates the geodesic surface area of a geometry in square kilometers
    on the WGS84 ellipsoid using PyProj. Avoids planar square-degree errors.
    """
    if geom is None or geom.is_empty:
        return 0.0
    try:
        area_m2, _ = WGS84_GEOD.geometry_area_perimeter(geom)
        return float(abs(area_m2) / 1e6)
    except Exception:
        # Fallback projection for atypical geometry types
        return 0.0


def compute_geodesic_distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """
    Calculates geodesic distance in kilometers between two geographic coordinates
    on the WGS84 ellipsoid.
    """
    try:
        _, _, dist_m = WGS84_GEOD.inv(lon1, lat1, lon2, lat2)
        return float(abs(dist_m) / 1000.0)
    except Exception:
        # Fallback Haversine if coordinates degenerate
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = (math.sin(dlat / 2.0) ** 2 +
             math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2.0) ** 2)
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return float(6371.0 * c)


def extract_polygon_geometry(spill_polygon: Dict[str, Any]) -> shapely.geometry.Polygon:
    """Extracts a valid Shapely Polygon from a GeoJSON Feature, Polygon, or Geometry dict."""
    if spill_polygon.get("type") == "Feature":
        geom_dict = spill_polygon.get("geometry", {})
    else:
        geom_dict = spill_polygon

    poly = shapely.geometry.shape(geom_dict)
    if not poly.is_valid:
        poly = poly.buffer(0)
    return poly


def run_spill_forecast(
    case_id: str,
    spill_polygon: Dict[str, Any],
    observation_time_iso: str,
    env_data: Dict[str, Any],
    horizons_hours: Optional[List[int]] = None,
    n_particles: int = 200,
    dt_minutes: float = 15.0,
    diffusion_coeff: float = 2.5,
    seed: int = 42,
) -> ForecastStage:
    """
    Executes forward Lagrangian spill spread forecasting:
    1. Seeds particles inside the observed SAR spill polygon at t_obs.
    2. Advects particles forward with positive time steps using environmental currents
       and 3% surface windage with stochastic turbulent diffusion (Dh = 2.5 m2/s).
    3. Explicitly detects and tracks particles leaving the calibrated environmental domain.
    4. Computes footprint geometry, geodesic area, centroid, and displacement for each horizon.
    """
    if horizons_hours is None:
        horizons_hours = [6, 12, 24, 48]

    # Validate observation time
    obs_dt = parse_iso_timestamp(observation_time_iso)
    if obs_dt.tzinfo is None:
        obs_dt = obs_dt.replace(tzinfo=timezone.utc)

    # Validate input polygon
    initial_poly = extract_polygon_geometry(spill_polygon)
    if initial_poly.is_empty:
        raise ValueError(f"Observed spill polygon for case '{case_id}' is empty or invalid.")

    orig_cx = float(initial_poly.centroid.x)
    orig_cy = float(initial_poly.centroid.y)

    # Validate environmental grid
    if "grid_meta" not in env_data or "points" not in env_data:
        raise ValueError("Environmental data missing required 'grid_meta' or 'points' structure.")

    grid_meta = env_data["grid_meta"]
    min_lon = float(grid_meta["min_lon"])
    max_lon = float(grid_meta["max_lon"])
    min_lat = float(grid_meta["min_lat"])
    max_lat = float(grid_meta["max_lat"])

    interpolator = EnvironmentGridInterpolator(env_data)

    # 1. Seed particles inside observed spill polygon reproducibly
    np.random.seed(seed)
    particles = seed_particles_in_polygon(spill_polygon, n_particles=n_particles, seed=seed)

    dt_sec = dt_minutes * 60.0
    max_horizon = max(horizons_hours)
    total_steps = int((max_horizon * 3600.0) / dt_sec)

    target_steps = {}
    for h in horizons_hours:
        step_idx = int(round((h * 3600.0) / dt_sec))
        target_steps[step_idx] = h

    current_particles = particles.copy()
    exited_grid = np.zeros(n_particles, dtype=bool)

    horizon_results: List[ForecastHorizonResult] = []

    for step in range(1, total_steps + 1):
        # Forward integration: positive advection and diffusion
        for i in range(n_particles):
            if exited_grid[i]:
                # Particle has left the calibrated environmental domain; do not invent velocity
                continue

            lon, lat = current_particles[i]

            # Explicit domain check
            if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat):
                exited_grid[i] = True
                continue

            u_drift, v_drift = interpolator.get_drift_velocity(lon, lat)

            # Positive forward advection displacement
            dx_adv = u_drift * dt_sec
            dy_adv = v_drift * dt_sec

            # Stochastic turbulent random walk
            dx_diff = float(np.random.normal(0.0, math.sqrt(2.0 * diffusion_coeff * dt_sec)))
            dy_diff = float(np.random.normal(0.0, math.sqrt(2.0 * diffusion_coeff * dt_sec)))

            m_per_lon = 111320.0 * math.cos(math.radians(lat))
            m_per_lat = 110540.0

            dlon = (dx_adv + dx_diff) / max(m_per_lon, 1e-4)
            dlat = (dy_adv + dy_diff) / m_per_lat

            new_lon = lon + dlon
            new_lat = lat + dlat

            # Re-check domain boundary after movement
            if min_lon <= new_lon <= max_lon and min_lat <= new_lat <= max_lat:
                current_particles[i, 0] = new_lon
                current_particles[i, 1] = new_lat
            else:
                # Particle has stepped across the calibrated domain boundary
                exited_grid[i] = True

        if step in target_steps:
            h = target_steps[step]
            forecast_time = obs_dt + timedelta(hours=h)
            forecast_time_iso = forecast_time.strftime("%Y-%m-%dT%H:%M:%SZ")

            active_mask = ~exited_grid
            active_count = int(np.sum(active_mask))
            exited_count = int(np.sum(exited_grid))
            valid_ratio = round(float(active_count / n_particles), 4)

            # Scientific Validity Threshold Rationale:
            # 1. 'valid' (>= 0.50): Majority of particle ensemble is retained in-domain;
            #    hydrodynamic forcing governs the core distribution reliably.
            # 2. 'partially_degraded' (0.10 <= ratio < 0.50 and active_count >= 3):
            #    Between 10% and 50% retained; significant edge loss occurred, but remaining
            #    in-domain particles provide directional guidance. Footprint envelope is boundary-truncated.
            # 3. 'insufficient_environmental_coverage' (ratio < 0.10 or active_count < 3):
            #    Fewer than 10% or <3 particles (cannot form a 2D planar polygon).
            #    The Lagrangian ensemble has lost statistical representation. Generating a footprint
            #    or reporting surface area/displacement is scientifically invalid. Footprint is set to None.
            if valid_ratio >= 0.50:
                coverage_status = "valid"
                status_reason = (
                    f"Sufficient environmental coverage: {active_count}/{n_particles} "
                    f"({valid_ratio * 100.0:.1f}%) simulation particles remain inside the calibrated domain."
                )
                boundary_warning = (
                    f"{exited_count} of {n_particles} particles ({exited_count / n_particles * 100.0:.1f}%) "
                    f"exited the boundary." if exited_count > 0 else None
                )
            elif valid_ratio >= 0.10 and active_count >= 3:
                coverage_status = "partially_degraded"
                status_reason = (
                    f"Partially degraded environmental coverage: {active_count}/{n_particles} "
                    f"({valid_ratio * 100.0:.1f}%) particles remain inside the domain "
                    f"(lon: [{min_lon:.2f}, {max_lon:.2f}], lat: [{min_lat:.2f}, {max_lat:.2f}]). "
                    f"Boundary truncation affects footprint envelope."
                )
                boundary_warning = (
                    f"{exited_count} of {n_particles} simulation particles ({exited_count / n_particles * 100.0:.1f}%) "
                    f"exited the calibrated environmental domain. Footprint reflects in-domain remnant."
                )
            else:
                coverage_status = "insufficient_environmental_coverage"
                status_reason = (
                    f"Insufficient environmental coverage: Only {active_count}/{n_particles} "
                    f"({valid_ratio * 100.0:.1f}%) particles remain inside the calibrated domain "
                    f"(lon: [{min_lon:.2f}, {max_lon:.2f}], lat: [{min_lat:.2f}, {max_lat:.2f}]). "
                    f"Simulation particles have drifted beyond available hydrodynamic grid coverage. "
                    f"Reliable forecast footprint, area, and centroid displacement cannot be calculated."
                )
                boundary_warning = status_reason

            if coverage_status == "insufficient_environmental_coverage":
                feature = None
                area_km2 = None
                c_coords = None
                displacement_km = None
            else:
                active_particles = current_particles[active_mask]
                mp = shapely.geometry.MultiPoint(active_particles)
                hull = mp.convex_hull
                buffer_deg = 0.0025 + (0.00008 * h)
                footprint_poly = hull.buffer(buffer_deg)
                if not footprint_poly.is_valid:
                    footprint_poly = footprint_poly.buffer(0)

                area_km2 = round(compute_geodesic_area_km2(footprint_poly), 2)
                c_lon = round(float(footprint_poly.centroid.x), 5)
                c_lat = round(float(footprint_poly.centroid.y), 5)
                c_coords = [c_lon, c_lat]
                displacement_km = round(compute_geodesic_distance_km(orig_cx, orig_cy, c_lon, c_lat), 2)

                if footprint_poly.geom_type == "Polygon":
                    coords = [list(footprint_poly.exterior.coords)]
                elif footprint_poly.geom_type == "MultiPolygon":
                    coords = [list(footprint_poly.geoms[0].exterior.coords)]
                else:
                    coords = [[[c_lon - 0.005, c_lat - 0.005],
                               [c_lon + 0.005, c_lat - 0.005],
                               [c_lon + 0.005, c_lat + 0.005],
                               [c_lon - 0.005, c_lat + 0.005],
                               [c_lon - 0.005, c_lat - 0.005]]]

                feature = {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": coords,
                    },
                    "properties": {
                        "case_id": case_id,
                        "horizon_hours": h,
                        "forecast_timestamp": forecast_time_iso,
                        "coverage_status": coverage_status,
                        "valid_particle_ratio": valid_ratio,
                        "estimated_area_km2": area_km2,
                        "geographic_centroid": c_coords,
                        "centroid_displacement_km": displacement_km,
                        "particles_in_grid": active_count,
                        "particles_exited_grid": exited_count,
                        "particle_count_total": n_particles,
                    },
                }

            horizon_results.append(
                ForecastHorizonResult(
                    horizon_hours=h,
                    forecast_timestamp=forecast_time_iso,
                    coverage_status=coverage_status,
                    valid_particle_ratio=valid_ratio,
                    status_reason=status_reason,
                    predicted_footprint=feature,
                    estimated_area_km2=area_km2,
                    geographic_centroid=c_coords,
                    centroid_displacement_km=displacement_km,
                    particle_count_total=n_particles,
                    particles_in_grid=active_count,
                    particles_exited_grid=exited_count,
                    grid_boundary_warning=boundary_warning,
                )
            )

    provenance = ForecastProvenance(
        model_name="Lagrangian Forward Advection & Turbulent Dispersion",
        forcing_source=env_data.get("region_name", "Gridded Hydrodynamic & Wind Field"),
        time_step_minutes=dt_minutes,
        turbulent_diffusion_dh_m2_s=diffusion_coeff,
        particle_count=n_particles,
        random_seed=seed,
        advection_method="Forward Euler numerical integration with stochastic random walk",
        area_calculation_method="PyProj WGS84 geodesic geometry area",
        distance_calculation_method="PyProj WGS84 geodesic inverse distance",
        provenance_level="simplified",
    )

    return ForecastStage(
        stage="forecast",
        case_id=case_id,
        observation_time=observation_time_iso,
        horizons=horizon_results,
        provenance=provenance,
    )
