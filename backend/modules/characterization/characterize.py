"""
Spill Characterization Module
SpillSentinel (SIH26143)

Computes precise geodesic geometric metrics and domain-standard physical descriptors
from the detection stage's real-world GeoJSON polygon:
1. Geodesic area (km²) and perimeter (km) via local UTM projection
2. Geographic centroid [lon, lat]
3. Major and minor axis lengths (km) and elongation ratio via Minimum Rotated Bounding Box
4. Compass orientation bearing (0° to 180° clockwise from True North)
5. Estimated thickness category and volume ranges based on Bonn Agreement Appearance Codes (BAOAC)
   and SAR backscatter damping contrast.
"""

from typing import Any, Dict, List, Tuple, Union
import numpy as np
import pyproj
import shapely.geometry
import shapely.ops

from shared.schemas import SpillCharacterization, VolumeRangeM3, ThicknessClass


# Bonn Agreement Oil Appearance Code (BAOAC) thickness & volume density factors (m3/km2)
THICKNESS_LOOKUP = {
    "thick": {
        "min_factor": 100.0,  # 100 m3/km2 (~100 um thickness)
        "max_factor": 500.0,  # 500 m3/km2 (~500 um thickness)
        "description": "Continuous true oil color (Bonn Agreement Code 5)",
    },
    "moderate": {
        "min_factor": 25.0,   # 25 m3/km2 (~25 um thickness)
        "max_factor": 120.0,  # 120 m3/km2 (~120 um thickness)
        "description": "Discontinuous true oil color / metallic (Bonn Agreement Code 4)",
    },
    "thin_film": {
        "min_factor": 4.0,    # 4 m3/km2 (~4 um thickness)
        "max_factor": 20.0,   # 20 m3/km2 (~20 um thickness)
        "description": "Rainbow to metallic sheen (Bonn Agreement Code 2-3)",
    },
    "sheen": {
        "min_factor": 0.1,    # 0.1 m3/km2 (~0.1 um thickness)
        "max_factor": 2.0,    # 2.0 m3/km2 (~2 um thickness)
        "description": "Silvery / grey sheen (Bonn Agreement Code 1)",
    },
}


def get_local_utm_epsg(lon: float, lat: float) -> int:
    """
    Determines the appropriate EPSG code for the local UTM projection zone.
    """
    zone = int((lon + 180.0) // 6.0) + 1
    if lat >= 0:
        return 32600 + zone
    else:
        return 32700 + zone


def extract_polygon_coords(polygon_geojson: Union[Dict[str, Any], Any]) -> List[List[float]]:
    """
    Extracts the exterior ring coordinates [[lon, lat], ...] from a GeoJSON Feature,
    Geometry, or dict.
    """
    if isinstance(polygon_geojson, dict):
        if polygon_geojson.get("type") == "Feature":
            geometry = polygon_geojson.get("geometry", {})
        else:
            geometry = polygon_geojson

        geom_type = geometry.get("type")
        if geom_type == "Polygon":
            return geometry.get("coordinates", [[]])[0]
        elif geom_type == "MultiPolygon":
            return geometry.get("coordinates", [[[]]])[0][0]
    
    raise ValueError(f"Unable to extract Polygon exterior coordinates from: {type(polygon_geojson)}")


def classify_thickness(contrast_value: float) -> Tuple[ThicknessClass, VolumeRangeM3, float]:
    """
    Derives estimated thickness category and volume range using the SAR backscatter
    damping contrast ratio and the standard Bonn Agreement Oil Appearance Codes.
    """
    if contrast_value >= 0.50:
        t_class: ThicknessClass = "thick"
    elif contrast_value >= 0.30:
        t_class = "moderate"
    elif contrast_value >= 0.15:
        t_class = "thin_film"
    else:
        t_class = "sheen"

    return t_class


def characterize_spill(
    polygon_geojson: Union[Dict[str, Any], Any],
    contrast_value: float = 0.5,
) -> SpillCharacterization:
    """
    Main characterization function:
    Computes precise metric geometry via local UTM equal-area projection
    and estimates physical thickness and volume ranges.
    """
    coords = extract_polygon_coords(polygon_geojson)
    if len(coords) < 3:
        raise ValueError("Polygon must contain at least 3 vertices.")

    # 1. Create Shapely Polygon in WGS-84 coordinates (lon, lat)
    poly_wgs84 = shapely.geometry.Polygon(coords)
    if not poly_wgs84.is_valid:
        poly_wgs84 = poly_wgs84.buffer(0)

    # 2. Compute Centroid
    centroid_lon = float(poly_wgs84.centroid.x)
    centroid_lat = float(poly_wgs84.centroid.y)

    # 3. Project to Local Equal-Area / Equidistant UTM Projection (in meters)
    epsg_code = get_local_utm_epsg(centroid_lon, centroid_lat)
    transformer = pyproj.Transformer.from_crs("EPSG:4326", f"EPSG:{epsg_code}", always_xy=True)
    poly_utm = shapely.ops.transform(transformer.transform, poly_wgs84)

    # 4. Precise Geodesic Surface Area & Perimeter
    area_m2 = float(poly_utm.area)
    area_km2 = round(area_m2 / 1_000_000.0, 3)

    perimeter_m = float(poly_utm.length)
    perimeter_km = round(perimeter_m / 1000.0, 3)

    # 5. Minimum Rotated Bounding Box for Major & Minor Axes
    mbr = poly_utm.minimum_rotated_rectangle
    mbr_coords = list(mbr.exterior.coords)[:-1]

    if len(mbr_coords) == 4:
        p0 = np.array(mbr_coords[0])
        p1 = np.array(mbr_coords[1])
        p2 = np.array(mbr_coords[2])

        edge1 = p1 - p0
        edge2 = p2 - p1
        len1 = float(np.linalg.norm(edge1))
        len2 = float(np.linalg.norm(edge2))

        if len1 >= len2:
            major_len_m = len1
            minor_len_m = len2
            major_vec = edge1
        else:
            major_len_m = len2
            minor_len_m = len1
            major_vec = edge2

        # Compass bearing in degrees (0° to 180° clockwise from True North)
        # In UTM projection: major_vec[0] = dx (East), major_vec[1] = dy (North)
        bearing = float(np.degrees(np.arctan2(major_vec[0], major_vec[1])) % 180.0)
    else:
        # Fallback if degenerate rectangle
        major_len_m = perimeter_m / 4.0
        minor_len_m = max(area_m2 / max(major_len_m, 1.0), 1.0)
        bearing = 0.0

    major_axis_km = round(major_len_m / 1000.0, 3)
    minor_axis_km = round(minor_len_m / 1000.0, 3)
    elongation = round(major_len_m / max(minor_len_m, 1.0), 2)
    orientation_deg = round(bearing, 1)

    # 6. Physical Thickness Class and Honest Volume Range Estimation
    thickness_class = classify_thickness(contrast_value)
    factors = THICKNESS_LOOKUP[thickness_class]
    vol_min = round(area_km2 * factors["min_factor"], 1)
    vol_max = round(area_km2 * factors["max_factor"], 1)

    vol_range = VolumeRangeM3(
        min=vol_min,
        max=vol_max,
        unit="m3",
        basis=f"{factors['description']} ({factors['min_factor']}-{factors['max_factor']} m3/km2)",
    )

    return SpillCharacterization(
        area_km2=area_km2,
        perimeter_km=perimeter_km,
        centroid=[round(centroid_lon, 5), round(centroid_lat, 5)],
        major_axis_length_km=major_axis_km,
        minor_axis_length_km=minor_axis_km,
        elongation_ratio=elongation,
        orientation_deg=orientation_deg,
        estimated_thickness_class=thickness_class,
        estimated_volume_range_m3=vol_range,
    )


if __name__ == "__main__":
    import json
    from pathlib import Path

    base_cases_dir = Path(__file__).resolve().parent.parent.parent / "data" / "cases"
    
    print("--- Testing Spill Characterization on Case 1 (Malacca) ---")
    with open(base_cases_dir / "case_1.json", "r", encoding="utf-8") as f:
        c1 = json.load(f)
    res1 = characterize_spill(
        c1["detection"]["spill_polygon"],
        c1["detection"]["spill_polygon"]["properties"].get("contrast_ratio", 0.592),
    )
    print(json.dumps(res1.model_dump(), indent=2))

    print("\n--- Testing Spill Characterization on Case 2 (Dover) ---")
    with open(base_cases_dir / "case_2.json", "r", encoding="utf-8") as f:
        c2 = json.load(f)
    res2 = characterize_spill(
        c2["detection"]["spill_polygon"],
        c2["detection"]["spill_polygon"]["properties"].get("contrast_ratio", 0.336),
    )
    print(json.dumps(res2.model_dump(), indent=2))
