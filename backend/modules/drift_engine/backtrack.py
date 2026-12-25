"""
Probabilistic Backward Drift Engine
SpillSentinel (SIH26143)

Simulates Lagrangian particle-backtracking driven by gridded ocean currents
and 3% surface windage with stochastic turbulent diffusion.
Infers:
1. Origin probability heatmap (GeoJSON FeatureCollection with normalized weights)
2. Release-time window (start and end timestamps) based on particle cloud concentration
"""

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import shapely.geometry


@dataclass
class DriftResult:
    origin_heatmap: Dict[str, Any]
    release_time_window: Dict[str, Any]
    lookback_hours_simulated: float
    particles_simulated: int
    estimated_release_peak: str
    heatmap_centroid: List[float]
    methodology: str


class EnvironmentGridInterpolator:
    """
    Bilinear interpolator for 2D gridded surface currents and wind fields.
    """

    def __init__(self, env_data: dict):
        meta = env_data["grid_meta"]
        self.min_lon = meta["min_lon"]
        self.max_lon = meta["max_lon"]
        self.min_lat = meta["min_lat"]
        self.max_lat = meta["max_lat"]
        self.nx = meta["nx"]
        self.ny = meta["ny"]
        self.wind_drift_factor = env_data.get("wind_drift_factor", 0.03)

        # Build structured 2D arrays
        self.u_curr = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.v_curr = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.u_wind = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.v_wind = np.zeros((self.ny, self.nx), dtype=np.float32)

        for pt in env_data["points"]:
            # Find grid indices
            ix = int(round((pt["lon"] - self.min_lon) / (self.max_lon - self.min_lon) * (self.nx - 1)))
            iy = int(round((pt["lat"] - self.min_lat) / (self.max_lat - self.min_lat) * (self.ny - 1)))
            ix = min(max(ix, 0), self.nx - 1)
            iy = min(max(iy, 0), self.ny - 1)

            self.u_curr[iy, ix] = pt["u_current"]
            self.v_curr[iy, ix] = pt["v_current"]
            self.u_wind[iy, ix] = pt["u_wind"]
            self.v_wind[iy, ix] = pt["v_wind"]

    def get_drift_velocity(self, lon: float, lat: float) -> Tuple[float, float]:
        """
        Bilinearly interpolates total drift velocity (current + 0.03 * wind) in m/s at (lon, lat).
        """
        # Normalized coordinates [0, nx-1] and [0, ny-1]
        norm_x = (lon - self.min_lon) / max(self.max_lon - self.min_lon, 1e-6) * (self.nx - 1)
        norm_y = (lat - self.min_lat) / max(self.max_lat - self.min_lat, 1e-6) * (self.ny - 1)

        norm_x = np.clip(norm_x, 0.0, self.nx - 1.0001)
        norm_y = np.clip(norm_y, 0.0, self.ny - 1.0001)

        x0 = int(np.floor(norm_x))
        x1 = min(x0 + 1, self.nx - 1)
        y0 = int(np.floor(norm_y))
        y1 = min(y0 + 1, self.ny - 1)

        wx = norm_x - x0
        wy = norm_y - y0

        def interp(arr):
            top = (1.0 - wx) * arr[y0, x0] + wx * arr[y0, x1]
            bot = (1.0 - wx) * arr[y1, x0] + wx * arr[y1, x1]
            return float((1.0 - wy) * top + wy * bot)

        uc = interp(self.u_curr)
        vc = interp(self.v_curr)
        uw = interp(self.u_wind)
        vw = interp(self.v_wind)

        # Total drift velocity = current + wind_drift_factor * wind
        u_drift = uc + self.wind_drift_factor * uw
        v_drift = vc + self.wind_drift_factor * vw
        return u_drift, v_drift


def seed_particles_in_polygon(
    polygon_geojson: dict,
    n_particles: int = 300,
    seed: int = 42,
) -> np.ndarray:
    """
    Seeds N particles distributed within the observed spill polygon,
    weighted toward the central spine and centroid.
    """
    np.random.seed(seed)
    
    # Extract coords
    if polygon_geojson.get("type") == "Feature":
        coords = polygon_geojson["geometry"]["coordinates"][0]
    elif polygon_geojson.get("type") == "Polygon":
        coords = polygon_geojson["coordinates"][0]
    else:
        raise ValueError("Invalid GeoJSON polygon structure.")

    poly = shapely.geometry.Polygon(coords)
    if not poly.is_valid:
        poly = poly.buffer(0)

    minx, miny, maxx, maxy = poly.bounds
    cx, cy = float(poly.centroid.x), float(poly.centroid.y)
    dx = max(maxx - minx, 1e-4)
    dy = max(maxy - miny, 1e-4)

    particles = []
    attempts = 0
    max_attempts = n_particles * 50

    while len(particles) < n_particles and attempts < max_attempts:
        attempts += 1
        # Blend Gaussian near centroid (70%) with uniform in bbox (30%)
        if np.random.rand() < 0.70:
            rx = float(np.random.normal(cx, dx * 0.28))
            ry = float(np.random.normal(cy, dy * 0.28))
        else:
            rx = float(np.random.uniform(minx, maxx))
            ry = float(np.random.uniform(miny, maxy))

        pt = shapely.geometry.Point(rx, ry)
        if poly.contains(pt):
            particles.append([rx, ry])

    # Fallback if rejection sampling was too strict
    while len(particles) < n_particles:
        particles.append([cx + np.random.uniform(-dx * 0.1, dx * 0.1), cy + np.random.uniform(-dy * 0.1, dy * 0.1)])

    return np.array(particles, dtype=np.float64)


def parse_iso_timestamp(ts_str: str) -> datetime:
    """Safely parses ISO timestamp strings."""
    # Remove trailing Z for fromisoformat compatibility in python 3.10
    clean_ts = ts_str.replace("Z", "+00:00")
    return datetime.fromisoformat(clean_ts)


def run_backward_drift(
    spill_polygon: dict,
    env_data: dict,
    observation_time: str,
    n_particles: int = 300,
    lookback_hours: float = 18.0,
    dt_minutes: float = 15.0,
    diffusion_coeff: float = 2.5,
    seed: int = 42,
) -> DriftResult:
    """
    Executes the probabilistic backward drift simulation:
    - Integrates particles backward through the current+wind field with negative dt
    - Applies stochastic random-walk diffusion (Dh = 2.5 m2/s)
    - Computes spatial concentration to estimate release-time window
    - Emits a gridded GeoJSON probability heatmap
    """
    np.random.seed(seed)
    interpolator = EnvironmentGridInterpolator(env_data)

    # 1. Seed particles inside observed spill polygon
    particles = seed_particles_in_polygon(spill_polygon, n_particles=n_particles, seed=seed)
    
    dt_sec = dt_minutes * 60.0
    total_steps = int((lookback_hours * 3600.0) / dt_sec)
    
    # Store particle states at hourly lookback intervals
    hourly_steps = int(3600.0 / dt_sec)
    hourly_snapshots: Dict[float, np.ndarray] = {0.0: particles.copy()}

    # Metres per degree approximations
    m_per_lat = 110540.0

    current_particles = particles.copy()

    for step in range(1, total_steps + 1):
        elapsed_hours = (step * dt_sec) / 3600.0

        for i in range(len(current_particles)):
            lon, lat = current_particles[i]
            m_per_lon = 111320.0 * np.cos(np.radians(lat))

            u_drift, v_drift = interpolator.get_drift_velocity(lon, lat)

            # Backward integration: negative displacement
            dx_advect = -u_drift * dt_sec
            dy_advect = -v_drift * dt_sec

            # Stochastic turbulent random walk: delta = xi * sqrt(2 * Dh * dt)
            dx_diff = float(np.random.normal(0.0, np.sqrt(2.0 * diffusion_coeff * dt_sec)))
            dy_diff = float(np.random.normal(0.0, np.sqrt(2.0 * diffusion_coeff * dt_sec)))

            dlon = (dx_advect + dx_diff) / max(m_per_lon, 1e-4)
            dlat = (dy_advect + dy_diff) / m_per_lat

            current_particles[i, 0] += dlon
            current_particles[i, 1] += dlat

        if step % hourly_steps == 0 or step == total_steps:
            hourly_snapshots[round(elapsed_hours, 1)] = current_particles.copy()

    # 2. Release-Time Window Estimation
    # In forward drift, an instantaneous discharge disperses over time.
    # Backtracking converges particles toward the discharge zone until diffusion/divergence
    # starts re-dispersing them beyond the release point.
    # We find the lookback time range where the particle cloud is tightly clustered in space.
    dispersion_records = []
    for h, pts in hourly_snapshots.items():
        if h < 2.0:
            continue
        center = np.mean(pts, axis=0)
        # Spatial radius variance in meters
        var_lon_m = np.var(pts[:, 0]) * (111320.0 * np.cos(np.radians(center[1]))) ** 2
        var_lat_m = np.var(pts[:, 1]) * (110540.0) ** 2
        radius_std_m = np.sqrt(var_lon_m + var_lat_m)
        dispersion_records.append((h, radius_std_m))

    # Identify concentration peak lookback (minimum spatial radius)
    # Default to 6.0 hours if uniform
    if dispersion_records:
        best_h, _ = min(dispersion_records, key=lambda x: x[1])
    else:
        best_h = 6.0

    # Define release-time window as [best_h - 2.0 h, best_h + 2.0 h]
    obs_dt = parse_iso_timestamp(observation_time)
    window_start_dt = obs_dt - timedelta(hours=best_h + 2.0)
    window_end_dt = obs_dt - timedelta(hours=max(best_h - 2.0, 1.0))
    window_peak_dt = obs_dt - timedelta(hours=best_h)

    def to_iso(dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    release_time_window = {
        "start": to_iso(window_start_dt),
        "end": to_iso(window_end_dt),
        "confidence_note": (
            f"Estimated release occurred {best_h:.1f} hours prior to SAR acquisition "
            f"(bounded between {best_h+2.0:.1f}h and {max(best_h-2.0, 1.0):.1f}h lookback) "
            f"based on Lagrangian backward cloud minimum spatial variance."
        ),
    }

    # 3. Probability Heatmap Construction
    # Pool particles from the candidate release time window [best_h - 1.5h, best_h + 1.5h]
    window_pts_list = []
    for h, pts in hourly_snapshots.items():
        if abs(h - best_h) <= 2.5:
            window_pts_list.append(pts)

    if window_pts_list:
        combined_pts = np.vstack(window_pts_list)
    else:
        combined_pts = current_particles

    # 2D histogram / Kernel density grid
    grid_size = 22
    min_x, max_x = np.min(combined_pts[:, 0]), np.max(combined_pts[:, 0])
    min_y, max_y = np.min(combined_pts[:, 1]), np.max(combined_pts[:, 1])

    # Pad grid slightly
    pad_x = (max_x - min_x) * 0.12
    pad_y = (max_y - min_y) * 0.12
    x_bins = np.linspace(min_x - pad_x, max_x + pad_x, grid_size)
    y_bins = np.linspace(min_y - pad_y, max_y + pad_y, grid_size)

    hist, x_edges, y_edges = np.histogram2d(combined_pts[:, 0], combined_pts[:, 1], bins=[x_bins, y_bins])
    
    # Smooth histogram with small Gaussian kernel
    from scipy.ndimage import gaussian_filter
    smoothed_hist = gaussian_filter(hist, sigma=1.0)
    max_val = np.max(smoothed_hist)
    if max_val > 0:
        norm_density = smoothed_hist / max_val
    else:
        norm_density = smoothed_hist

    # Convert to GeoJSON FeatureCollection of weighted points
    features = []
    weighted_lons = []
    weighted_lats = []
    weights_sum = 0.0

    for i in range(grid_size - 1):
        for j in range(grid_size - 1):
            w = float(norm_density[i, j])
            # Only include non-negligible probability cells (>= 5%)
            if w >= 0.06:
                cell_lon = round(float((x_edges[i] + x_edges[i + 1]) / 2.0), 5)
                cell_lat = round(float((y_edges[j] + y_edges[j + 1]) / 2.0), 5)

                weighted_lons.append(cell_lon * w)
                weighted_lats.append(cell_lat * w)
                weights_sum += w

                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [cell_lon, cell_lat],
                    },
                    "properties": {
                        "weight": round(w, 3),
                        "probability_pct": round(w * 100.0, 1),
                        "lookback_peak_hours": round(best_h, 1),
                    },
                })

    if weights_sum > 0:
        centroid = [round(sum(weighted_lons) / weights_sum, 5), round(sum(weighted_lats) / weights_sum, 5)]
    else:
        centroid = [round(float(np.mean(combined_pts[:, 0])), 5), round(float(np.mean(combined_pts[:, 1])), 5)]

    origin_heatmap = {
        "type": "FeatureCollection",
        "features": features,
    }

    methodology = (
        f"Lagrangian particle-backtracking ({n_particles} particles, {dt_minutes}m timestep, "
        f"Dh={diffusion_coeff} m2/s turbulent diffusion) over gridded surface currents and 3% windage. "
        f"Origin release window inferred via minimum cloud dispersion."
    )

    return DriftResult(
        origin_heatmap=origin_heatmap,
        release_time_window=release_time_window,
        lookback_hours_simulated=lookback_hours,
        particles_simulated=n_particles,
        estimated_release_peak=to_iso(window_peak_dt),
        heatmap_centroid=centroid,
        methodology=methodology,
    )


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent.parent / "data"
    
    print("--- Testing Backward Drift on Case 1 (Malacca) ---")
    with open(base_dir / "cases" / "case_1.json", "r", encoding="utf-8") as f:
        c1 = json.load(f)
    with open(base_dir / "environment" / "env_malacca.json", "r", encoding="utf-8") as f:
        env1 = json.load(f)

    res1 = run_backward_drift(
        spill_polygon=c1["detection"]["spill_polygon"],
        env_data=env1,
        observation_time=c1["detection"]["sar_scene"]["acquisition_time"],
        n_particles=300,
        lookback_hours=18.0,
    )
    print(f"Malacca Heatmap Features: {len(res1.origin_heatmap['features'])}")
    print(f"Heatmap Centroid: {res1.heatmap_centroid}")
    print(f"Release Window: {res1.release_time_window['start']} to {res1.release_time_window['end']}")
    print(f"Estimated Peak: {res1.estimated_release_peak}")

    print("\n--- Testing Backward Drift on Case 2 (Dover) ---")
    with open(base_dir / "cases" / "case_2.json", "r", encoding="utf-8") as f:
        c2 = json.load(f)
    with open(base_dir / "environment" / "env_dover.json", "r", encoding="utf-8") as f:
        env2 = json.load(f)

    res2 = run_backward_drift(
        spill_polygon=c2["detection"]["spill_polygon"],
        env_data=env2,
        observation_time=c2["detection"]["sar_scene"]["acquisition_time"],
        n_particles=300,
        lookback_hours=18.0,
    )
    print(f"Dover Heatmap Features: {len(res2.origin_heatmap['features'])}")
    print(f"Heatmap Centroid: {res2.heatmap_centroid}")
    print(f"Release Window: {res2.release_time_window['start']} to {res2.release_time_window['end']}")
    print(f"Estimated Peak: {res2.estimated_release_peak}")
