"""
Synthetic Environmental Forcing Generator
SpillSentinel (SIH26143)

Generates gridded ocean surface currents (u, v in m/s) and wind fields (u, v in m/s)
with realistic spatial shear and coastal gradients for backward drift simulations.
"""

import json
from pathlib import Path
import numpy as np


def generate_grid(
    min_lon: float,
    max_lon: float,
    min_lat: float,
    max_lat: float,
    nx: int,
    ny: int,
    u_curr_base: float,
    v_curr_base: float,
    u_wind_base: float,
    v_wind_base: float,
    shear_intensity: float = 0.12,
    seed: int = 42,
) -> dict:
    """
    Creates a gridded vector field with mild hydrodynamic spatial gradients.
    """
    np.random.seed(seed)
    lons = np.linspace(min_lon, max_lon, nx)
    lats = np.linspace(min_lat, max_lat, ny)

    grid_points = []
    lon_center = (min_lon + max_lon) / 2.0
    lat_center = (min_lat + max_lat) / 2.0

    for j, lat in enumerate(lats):
        for i, lon in enumerate(lons):
            # Spatial variation: bathymetric channel velocity profile
            norm_x = (lon - lon_center) / (max_lon - min_lon)
            norm_y = (lat - lat_center) / (max_lat - min_lat)

            channel_factor = 1.0 + shear_intensity * np.cos(np.pi * norm_y)
            shear_factor = 1.0 + 0.08 * np.sin(2.0 * np.pi * norm_x)

            u_curr = round(float(u_curr_base * channel_factor * shear_factor), 3)
            v_curr = round(float(v_curr_base * channel_factor), 3)

            u_wind = round(float(u_wind_base + 0.3 * np.sin(np.pi * norm_x)), 2)
            v_wind = round(float(v_wind_base + 0.2 * np.cos(np.pi * norm_y)), 2)

            grid_points.append({
                "lon": round(float(lon), 5),
                "lat": round(float(lat), 5),
                "u_current": u_curr,
                "v_current": v_curr,
                "u_wind": u_wind,
                "v_wind": v_wind,
            })

    return {
        "grid_meta": {
            "min_lon": min_lon,
            "max_lon": max_lon,
            "min_lat": min_lat,
            "max_lat": max_lat,
            "nx": nx,
            "ny": ny,
        },
        "wind_drift_factor": 0.03,  # Standard 3% windage rule (IMO / NOAA)
        "data_type": "simulated_climatological",
        "points": grid_points,
    }


def main():
    env_dir = Path(__file__).resolve().parent

    # 1. Strait of Malacca Environment (Case 1)
    # East-Southeastward steady flow through Singapore Strait
    # Net drift ~0.35 m/s (~1.25 km/h) -> 6h lookback brings particles ~7.5km upstream to lon ~103.76
    malacca_grid = generate_grid(
        min_lon=103.65,
        max_lon=103.95,
        min_lat=1.10,
        max_lat=1.30,
        nx=16,
        ny=16,
        u_curr_base=0.28,  # +0.28 m/s Eastward
        v_curr_base=-0.02, # -0.02 m/s Southward
        u_wind_base=2.2,   # +2.2 m/s Eastward wind
        v_wind_base=1.4,   # +1.4 m/s Northward wind
        shear_intensity=0.15,
        seed=101,
    )
    malacca_grid["case_id"] = "case_1"
    malacca_grid["region_name"] = "Strait of Malacca / Singapore Strait"
    with open(env_dir / "env_malacca.json", "w", encoding="utf-8") as f:
        json.dump(malacca_grid, f, indent=2)

    # 2. Dover Strait Environment (Case 2)
    # Tidal residual Northeastward drift into North Sea
    # Net drift ~0.24 m/s (~0.86 km/h) -> 5.5h lookback brings particles ~4.7km upstream to lon ~1.37, lat ~51.05
    dover_grid = generate_grid(
        min_lon=1.25,
        max_lon=1.55,
        min_lat=50.95,
        max_lat=51.25,
        nx=16,
        ny=16,
        u_curr_base=0.16,  # +0.16 m/s Eastward tidal residual
        v_curr_base=0.14,  # +0.14 m/s Northward tidal residual
        u_wind_base=2.4,   # +2.4 m/s Eastward wind
        v_wind_base=1.8,   # +1.8 m/s Northward wind
        shear_intensity=0.18,
        seed=202,
    )
    dover_grid["case_id"] = "case_2"
    dover_grid["region_name"] = "Dover Strait / English Channel"
    with open(env_dir / "env_dover.json", "w", encoding="utf-8") as f:
        json.dump(dover_grid, f, indent=2)

    # Metadata sidecar
    metadata = {
        "description": "Synthetic gridded oceanographic forcing fields for SpillSentinel Phase 4 drift engine.",
        "wind_drift_factor": 0.03,
        "methodology": "Climatological tidal residual and wind streamline simulation with channel bathymetric shear.",
        "provenance": "simulated",
        "tuning_constants": {
            "wind_drift_factor": 0.03,
            "turbulent_diffusion_dh_m2_s": 2.5,
            "integration_timestep_minutes": 15.0,
            "particle_count": 300,
        },
        "files": [
            {
                "file": "env_malacca.json",
                "case_id": "case_1",
                "dominant_drift": "East-Southeast (~0.35 m/s)",
                "grid_size": "16x16",
            },
            {
                "file": "env_dover.json",
                "case_id": "case_2",
                "dominant_drift": "North-Northeast (~0.24 m/s)",
                "grid_size": "16x16",
            },
        ],
    }
    with open(env_dir / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("Successfully regenerated calibrated environmental forcing fields.")


if __name__ == "__main__":
    main()
