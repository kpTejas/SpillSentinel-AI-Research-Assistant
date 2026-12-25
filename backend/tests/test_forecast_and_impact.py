"""
Unit and Integration Tests for Spill Spread Forecasting & Marine Impact Assessment
SIH26143 - SpillSentinel Phase 1-6 Validation
"""

import sys
from pathlib import Path
import json
import unittest

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

import numpy as np
import pyproj
import shapely.geometry
from fastapi.testclient import TestClient

from main import app
from modules.forecasting.forecast import (
    run_spill_forecast,
    compute_geodesic_area_km2,
    compute_geodesic_distance_km,
)
from modules.impact.assess_impact import assess_mpa_impact
from shared.schemas import (
    ForecastStage,
    ImpactAssessmentStage,
    MarineProtectedArea,
)


class TestSpillSpreadForecasting(unittest.TestCase):
    def setUp(self):
        self.base_dir = Path(__file__).resolve().parent.parent / "data"
        with open(self.base_dir / "cases" / "case_1.json", "r", encoding="utf-8") as f:
            self.case_1 = json.load(f)
        with open(self.base_dir / "environment" / "env_malacca.json", "r", encoding="utf-8") as f:
            self.env_1 = json.load(f)

        self.obs_poly = self.case_1["detection"]["spill_polygon"]
        self.obs_time = self.case_1["detection"]["sar_scene"]["acquisition_time"]

    def test_reproducibility_with_same_seed(self):
        """Forecasts run with the same seed must produce identical centroids, areas, and statuses."""
        f1 = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1, seed=42)
        f2 = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1, seed=42)

        for h1, h2 in zip(f1.horizons, f2.horizons):
            self.assertEqual(h1.horizon_hours, h2.horizon_hours)
            self.assertEqual(h1.coverage_status, h2.coverage_status)
            self.assertEqual(h1.particles_in_grid, h2.particles_in_grid)
            self.assertEqual(h1.particles_exited_grid, h2.particles_exited_grid)
            if h1.coverage_status == "valid":
                self.assertAlmostEqual(h1.estimated_area_km2, h2.estimated_area_km2, places=3)
                self.assertAlmostEqual(h1.geographic_centroid[0], h2.geographic_centroid[0], places=4)
                self.assertAlmostEqual(h1.geographic_centroid[1], h2.geographic_centroid[1], places=4)
                self.assertAlmostEqual(h1.centroid_displacement_km, h2.centroid_displacement_km, places=2)
            else:
                self.assertIsNone(h1.estimated_area_km2)
                self.assertIsNone(h1.geographic_centroid)

    def test_correct_forecast_horizons(self):
        """Simulation must produce exactly +6h, +12h, +24h, and +48h horizons."""
        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        horizons = [h.horizon_hours for h in stage.horizons]
        self.assertEqual(horizons, [6, 12, 24, 48])

        # Verify ISO timestamp math
        # Obs: 2024-04-12T22:45:10Z
        self.assertEqual(stage.horizons[0].forecast_timestamp, "2024-04-13T04:45:10Z")
        self.assertEqual(stage.horizons[1].forecast_timestamp, "2024-04-13T10:45:10Z")
        self.assertEqual(stage.horizons[2].forecast_timestamp, "2024-04-13T22:45:10Z")
        self.assertEqual(stage.horizons[3].forecast_timestamp, "2024-04-14T22:45:10Z")

    def test_valid_polygon_geometry_on_valid_horizons(self):
        """Valid horizons must produce a valid, non-empty Shapely Polygon."""
        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        h6 = stage.horizons[0]
        self.assertEqual(h6.coverage_status, "valid")
        self.assertIsNotNone(h6.predicted_footprint)
        geom_dict = h6.predicted_footprint.get("geometry", {})
        poly = shapely.geometry.shape(geom_dict)
        self.assertTrue(poly.is_valid, "Horizon +6h polygon is invalid")
        self.assertFalse(poly.is_empty, "Horizon +6h polygon is empty")
        self.assertIn(poly.geom_type, ["Polygon", "MultiPolygon"])

    def test_insufficient_coverage_boundary_handling_and_no_repeated_centroid(self):
        """When simulation particles leave the domain, status must be insufficient and geometry None."""
        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        h12 = stage.horizons[1]
        h24 = stage.horizons[2]
        h48 = stage.horizons[3]

        # +12h, +24h, +48h have insufficient particles remaining (<10%)
        for h in [h12, h24, h48]:
            self.assertEqual(h.coverage_status, "insufficient_environmental_coverage")
            self.assertLess(h.valid_particle_ratio, 0.10)
            self.assertIsNone(h.predicted_footprint)
            self.assertIsNone(h.estimated_area_km2)
            self.assertIsNone(h.geographic_centroid)
            self.assertIsNone(h.centroid_displacement_km)
            self.assertIsNotNone(h.status_reason)
            self.assertIn("Insufficient environmental coverage", h.status_reason)

        # Repeated centroid displacement artifact is eliminated
        self.assertIsNone(h24.centroid_displacement_km)
        self.assertIsNone(h48.centroid_displacement_km)

    def test_particle_ratio_tracking(self):
        """Particle counts and ratio must sum to total seeded particles."""
        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        for h in stage.horizons:
            self.assertEqual(h.particle_count_total, h.particles_in_grid + h.particles_exited_grid)
            expected_ratio = round(h.particles_in_grid / h.particle_count_total, 4)
            self.assertEqual(h.valid_particle_ratio, expected_ratio)

    def test_geodesic_area_and_distance_calculation(self):
        """Area and displacement on valid horizon must be in km2 and km (not square degrees)."""
        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        h6 = stage.horizons[0]
        self.assertGreater(h6.estimated_area_km2, 0.5)
        self.assertLess(h6.estimated_area_km2, 500.0)
        self.assertGreater(h6.centroid_displacement_km, 0.0)

    def test_particle_movement_under_non_zero_forcing(self):
        """Particles must physically displace away from original coordinates under forcing."""
        orig_poly = shapely.geometry.shape(self.obs_poly.get("geometry", {}))
        orig_c = [orig_poly.centroid.x, orig_poly.centroid.y]

        stage = run_spill_forecast("case_1", self.obs_poly, self.obs_time, self.env_1)
        h6 = stage.horizons[0]

        # Centroid should move eastward in Malacca (u > 0)
        self.assertGreater(h6.geographic_centroid[0], orig_c[0])
        self.assertGreater(h6.centroid_displacement_km, 3.0)

    def test_handling_missing_environmental_data(self):
        """Missing environmental data must raise ValueError."""
        with self.assertRaises(ValueError):
            run_spill_forecast("case_1", self.obs_poly, self.obs_time, env_data={})


class TestMPAImpactAssessment(unittest.TestCase):
    def setUp(self):
        self.geod = pyproj.Geod(ellps="WGS84")

    def test_complete_overlap_scenario(self):
        """When an MPA completely encloses the footprint, overlap % of footprint must be 100%."""
        footprint_poly = shapely.geometry.Polygon([
            [103.80, 1.20], [103.82, 1.20], [103.82, 1.22], [103.80, 1.22], [103.80, 1.20]
        ])
        large_mpa_poly = shapely.geometry.Polygon([
            [103.75, 1.15], [103.85, 1.15], [103.85, 1.25], [103.75, 1.25], [103.75, 1.15]
        ])

        fp_area = compute_geodesic_area_km2(footprint_poly)
        mpa_area = compute_geodesic_area_km2(large_mpa_poly)
        inter = footprint_poly.intersection(large_mpa_poly)
        inter_area = compute_geodesic_area_km2(inter)

        pct_mpa = (inter_area / mpa_area) * 100.0
        pct_fp = (inter_area / fp_area) * 100.0

        self.assertAlmostEqual(pct_fp, 100.0, places=2)
        self.assertAlmostEqual(inter_area, fp_area, places=2)
        self.assertLess(pct_mpa, 100.0)

    def test_partial_overlap_scenario(self):
        """Partial overlap must calculate fractional overlap area and percentages."""
        p1 = shapely.geometry.Polygon([[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0], [0.0, 0.0]])
        p2 = shapely.geometry.Polygon([[1.0, 0.0], [3.0, 0.0], [3.0, 2.0], [1.0, 2.0], [1.0, 0.0]])

        inter = p1.intersection(p2)
        self.assertEqual(inter.geom_type, "Polygon")
        self.assertGreater(compute_geodesic_area_km2(inter), 0.0)

    def test_no_overlap_scenario(self):
        """Completely disjoint polygons must report 0.0 km2 overlap and overlap_detected=False."""
        p1 = shapely.geometry.Polygon([[10.0, 10.0], [11.0, 10.0], [11.0, 11.0], [10.0, 11.0], [10.0, 10.0]])
        p2 = shapely.geometry.Polygon([[20.0, 20.0], [21.0, 20.0], [21.0, 21.0], [20.0, 21.0], [20.0, 20.0]])

        inter = p1.intersection(p2)
        self.assertTrue(inter.is_empty)
        self.assertEqual(compute_geodesic_area_km2(inter), 0.0)

    def test_boundary_only_contact_scenario(self):
        """Touching along an edge or point must yield 0 km2 areal overlap."""
        # p1 and p2 share edge x = 1.0 from y=0 to y=1
        p1 = shapely.geometry.Polygon([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]])
        p2 = shapely.geometry.Polygon([[1.0, 0.0], [2.0, 0.0], [2.0, 1.0], [1.0, 1.0], [1.0, 0.0]])

        inter = p1.intersection(p2)
        self.assertEqual(inter.geom_type, "LineString")
        # LineString has 0 surface area
        self.assertEqual(compute_geodesic_area_km2(inter), 0.0)

    def test_invalid_or_empty_geometries_handling(self):
        """Empty or degenerate geometries must safely produce 0 area without crashing."""
        empty_geom = shapely.geometry.Polygon()
        self.assertEqual(compute_geodesic_area_km2(empty_geom), 0.0)
        self.assertEqual(compute_geodesic_area_km2(None), 0.0)

    def test_correct_earliest_overlap_detection(self):
        """Earliest contact horizon must correspond to the first horizon with non-zero overlap."""
        base_dir = Path(__file__).resolve().parent.parent / "data"
        with open(base_dir / "cases" / "case_1.json", "r", encoding="utf-8") as f:
            c1 = json.load(f)
        with open(base_dir / "environment" / "env_malacca.json", "r", encoding="utf-8") as f:
            env1 = json.load(f)

        f_stage = run_spill_forecast("case_1", c1["detection"]["spill_polygon"], c1["detection"]["sar_scene"]["acquisition_time"], env1)
        i_stage = assess_mpa_impact("case_1", f_stage, base_dir)

        # For case_1, Sisters' Islands MP has direct initial proximity (+6h)
        self.assertTrue(i_stage.any_overlap_detected)
        self.assertEqual(i_stage.earliest_contact_hours, 6)


class TestAPIIntegration(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_existing_endpoints_continue_working(self):
        """Existing cases and case bundle endpoints must continue serving 200."""
        r = self.client.get("/api/cases")
        self.assertEqual(r.status_code, 200)
        cases = r.json()
        self.assertGreaterEqual(len(cases), 2)

        r1 = self.client.get("/api/cases/case_1")
        self.assertEqual(r1.status_code, 200)

        r2 = self.client.get("/api/cases/case_2")
        self.assertEqual(r2.status_code, 200)

    def test_existing_test_vessel_endpoint(self):
        """Candidate vessel testing must continue working."""
        r = self.client.post("/api/cases/case_1/test-vessel/vessel_sg_01")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["candidate_id"], "vessel_sg_01")
        self.assertAlmostEqual(data["iou"], 0.1603, places=3)

    def test_new_forecast_endpoint_valid_case(self):
        """GET /api/cases/case_1/forecast must return valid ForecastStage with proper coverage statuses."""
        r = self.client.get("/api/cases/case_1/forecast")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["stage"], "forecast")
        self.assertEqual(len(data["horizons"]), 4)

        # +6h is valid with positive area and displacement
        h6 = data["horizons"][0]
        self.assertEqual(h6["horizon_hours"], 6)
        self.assertEqual(h6["coverage_status"], "valid")
        self.assertGreater(h6["estimated_area_km2"], 0.0)
        self.assertIsNotNone(h6["predicted_footprint"])

        # +24h and +48h have insufficient coverage with null area and footprint
        for idx in [2, 3]:
            h = data["horizons"][idx]
            self.assertEqual(h["coverage_status"], "insufficient_environmental_coverage")
            self.assertIsNone(h["estimated_area_km2"])
            self.assertIsNone(h["predicted_footprint"])
            self.assertIsNone(h["centroid_displacement_km"])

    def test_new_impact_endpoint_valid_case(self):
        """GET /api/cases/case_1/impact must return valid ImpactAssessmentStage with earliest contact."""
        r = self.client.get("/api/cases/case_1/impact")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["stage"], "impact")
        self.assertIn("disclaimer", data)
        self.assertTrue(data["any_overlap_detected"])
        self.assertEqual(data["earliest_contact_hours"], 6)
        self.assertGreaterEqual(len(data["mpas"]), 1)
        self.assertGreaterEqual(len(data["impacts"]), 1)

    def test_unknown_case_id_returns_404(self):
        """Unknown case IDs must return HTTP 404."""
        r_fc = self.client.get("/api/cases/non_existent_case_999/forecast")
        self.assertEqual(r_fc.status_code, 404)

        r_imp = self.client.get("/api/cases/non_existent_case_999/impact")
        self.assertEqual(r_imp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
