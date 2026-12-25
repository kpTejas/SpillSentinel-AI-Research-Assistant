"""
Unified Pipeline Execution: Classical CV SAR Detection + Spill Characterization + Backward Drift
Updates backend/data/cases/case_1.json and case_2.json with:
1. Detection stage: real CV segmented polygon and statistical confidence
2. Characterization: geodesic UTM area, axes, elongation, orientation, and BAOAC volume ranges
3. Origin stage: Lagrangian backward drift probability heatmap and estimated release-time window
4. Provenance: updates detection and origin to 'simplified'
"""

import json
from pathlib import Path
from modules.spill_detection.detect import detect_spill
from modules.characterization.characterize import characterize_spill
from modules.drift_engine.backtrack import run_backward_drift
from modules.ais_engine.filter_candidates import filter_ais_candidates
from modules.scoring.score_candidates import score_candidates
from modules.counterfactual.forward_drift import run_forward_counterfactual
from modules.counterfactual.compatibility import evaluate_footprint_compatibility
from modules.fusion.fuse_evidence import fuse_candidate_evidence
from shared.schemas import CaseBundle


CASE_CONFIG_MAP = {
    "case_1": {
        "raster": "scene_malacca.png",
        "georef": "scene_malacca.georef.json",
        "environment": "env_malacca.json",
        "ais": "ais_case_1.json",
    },
    "case_2": {
        "raster": "scene_dover.png",
        "georef": "scene_dover.georef.json",
        "environment": "env_dover.json",
        "ais": "ais_case_2.json",
    },
}
CASE_SCENE_MAP = CASE_CONFIG_MAP


def update_case_with_detection(case_id: str, base_data_dir: Path) -> dict:
    if case_id not in CASE_CONFIG_MAP:
        raise ValueError(f"Unknown case_id: {case_id}")

    config = CASE_CONFIG_MAP[case_id]
    sar_dir = base_data_dir / "sar_scenes"
    env_dir = base_data_dir / "environment"
    cases_dir = base_data_dir / "cases"

    raster_path = sar_dir / config["raster"]
    georef_path = sar_dir / config["georef"]
    env_path = env_dir / config["environment"]
    case_file = cases_dir / f"{case_id}.json"

    if not case_file.is_file():
        raise FileNotFoundError(f"Case file not found: {case_file}")

    with open(case_file, "r", encoding="utf-8") as f:
        case_data = json.load(f)

    with open(env_path, "r", encoding="utf-8") as f:
        env_data = json.load(f)

    # 1. Detection Stage: Run classical CV SAR segmentation
    detection_result = detect_spill(raster_path, georef_path)

    # 2. Characterization Stage: Compute geodesic UTM geometry & BAOAC volume ranges
    contrast_value = detection_result.diagnostics.damping_contrast_ratio
    characterization = characterize_spill(detection_result.spill_polygon, contrast_value)

    # Enrich GeoJSON polygon properties with characterization metrics
    spill_poly = detection_result.spill_polygon
    if "properties" not in spill_poly:
        spill_poly["properties"] = {}
    spill_poly["properties"]["area_km2"] = characterization.area_km2
    spill_poly["properties"]["perimeter_km"] = characterization.perimeter_km
    spill_poly["properties"]["elongation_ratio"] = characterization.elongation_ratio
    spill_poly["properties"]["orientation_deg"] = characterization.orientation_deg
    spill_poly["properties"]["thickness_class"] = characterization.estimated_thickness_class
    spill_poly["properties"]["volume_range_m3"] = characterization.estimated_volume_range_m3.model_dump()

    case_data["detection"] = {
        "stage": "detection",
        "spill_polygon": spill_poly,
        "confidence": detection_result.confidence,
        "sar_scene": detection_result.sar_scene_ref,
        "characterization": characterization.model_dump(),
    }

    # 3. Origin Reconstruction Stage: Run Lagrangian backward drift simulation
    observation_time = detection_result.sar_scene_ref["acquisition_time"]
    drift_result = run_backward_drift(
        spill_polygon=spill_poly,
        env_data=env_data,
        observation_time=observation_time,
        n_particles=300,
        lookback_hours=18.0,
    )

    case_data["origin"] = {
        "stage": "origin",
        "heatmap": drift_result.origin_heatmap,
        "origin_heatmap": drift_result.origin_heatmap,
        "release_time_window": drift_result.release_time_window,
        "lookback_hours_simulated": drift_result.lookback_hours_simulated,
        "particles_simulated": drift_result.particles_simulated,
        "estimated_release_peak": drift_result.estimated_release_peak,
        "methodology": drift_result.methodology,
    }

    # 4. AIS Candidate Ingestion, Reachability Filtering & Multi-Factor Scoring
    ais_dir = base_data_dir / "ais"
    ais_file = ais_dir / config["ais"]
    with open(ais_file, "r", encoding="utf-8") as f:
        raw_ais = json.load(f)

    filter_res = filter_ais_candidates(
        ais_data=raw_ais,
        origin_heatmap=case_data["origin"]["origin_heatmap"],
        release_time_window=case_data["origin"]["release_time_window"]
    )
    scored_candidates = score_candidates(
        candidates=filter_res["passed"],
        origin_stage=case_data["origin"],
        detection_stage=case_data["detection"]
    )

    # 5. Counterfactual Forward Drift Simulation
    comparisons = {}
    obs_poly = case_data["detection"]["spill_polygon"]
    obs_char = case_data["detection"]["characterization"]
    peak_time = case_data["origin"].get("estimated_release_peak")
    if not peak_time:
        peak_time = case_data["origin"]["release_time_window"]["start"]

    for cand in scored_candidates:
        sim_res = run_forward_counterfactual(
            vessel_record=cand.model_dump(),
            env_data=env_data,
            observation_time=observation_time,
            release_peak_time=peak_time,
            n_particles=150,
            dt_minutes=15.0,
            seed=42
        )
        comp = evaluate_footprint_compatibility(
            sim_result=sim_res,
            observed_polygon_dict=obs_poly,
            observed_characterization=obs_char
        )
        comparisons[cand.id] = comp

    case_data["counterfactual"] = {
        "stage": "counterfactual",
        "status": "computed",
        "comparisons": [comp.model_dump() for comp in comparisons.values()],
        "methodology": "Forward Lagrangian particle drift from candidate AIS position at inferred release time to SAR observation timestamp",
        "parameters": {
            "particles": 150,
            "dt_minutes": 15.0,
            "diffusion_coeff": 2.5,
            "wind_drift_factor": 0.03
        }
    }

    # 6. Multi-Criteria Evidence Fusion & Explainability
    fused_candidates, fusion_stage = fuse_candidate_evidence(
        candidates=scored_candidates,
        comparisons=comparisons
    )

    case_data["candidates"] = {
        "stage": "candidates",
        "vessels": [v.model_dump() for v in fused_candidates],
        "search_radius_km": filter_res["criteria"]["reachability_radius_km"],
        "total_ingested": filter_res["total_ingested"],
        "total_filtered": filter_res["total_filtered"],
        "filtering_criteria": filter_res["criteria"]
    }

    case_data["fusion"] = fusion_stage.model_dump()

    # 7. Provenance Updates
    if "provenance" in case_data:
        case_data["provenance"]["detection"] = "simplified"
        case_data["provenance"]["origin"] = "simplified"
        case_data["provenance"]["candidates"] = "simplified"
        case_data["provenance"]["counterfactual"] = "simplified"
        case_data["provenance"]["fusion"] = "simplified"

    # 8. Pydantic validation
    validated = CaseBundle.model_validate(case_data)

    # 9. Save updated case bundle
    with open(case_file, "w", encoding="utf-8") as f:
        json.dump(validated.model_dump(), f, indent=2)

    return validated.model_dump()


def precompute_all():
    base_data_dir = Path(__file__).resolve().parent.parent.parent / "data"
    print("Running unified Pipeline: Detect + Characterize + Backtrack + Filter + Score + Counterfactual + Fusion...")
    for case_id in CASE_CONFIG_MAP:
        data = update_case_with_detection(case_id, base_data_dir)
        det = data["detection"]
        orig = data["origin"]
        cands = data["candidates"]
        fusion = data["fusion"]
        print(f"\nSuccessfully executed pipeline for {case_id}:")
        print(f"  Detection Confidence: {det['confidence']}")
        print(f"  Surface Area: {det['characterization']['area_km2']} km2")
        print(f"  Thickness Class: {det['characterization']['estimated_thickness_class']}")
        print(f"  Origin Heatmap Features: {len(orig['heatmap']['features'])}")
        print(f"  Estimated Release Window: {orig['release_time_window']['start']} to {orig['release_time_window']['end']}")
        print(f"  AIS Ingested: {cands['total_ingested']}, Filtered Candidates: {cands['total_filtered']}")
        print(f"  Primary Attribution: {fusion['primary_attribution']}")
        if cands["vessels"]:
            top = cands["vessels"][0]
            print(f"  Rank #1 Candidate: {top['name']} ({top['vessel_type']}) - Final Attribution Compatibility Score: {top['final_score']}")
            s = top["scores"]
            print(f"    Raw Scores: Spat={s['spatial_score']}, Temp={s['temporal_score']}, Traj={s['trajectory_score']}, Behav={s['behavioral_score']}, CF={s['counterfactual_score']}")
            print(f"    Weighted Contributions: {s['factor_contributions']}")
            print(f"    CF IoU: {top['counterfactual']['iou']}, Centroid Separation: {top['counterfactual']['centroid_distance_km']} km")
        print(f"  Provenance: {data['provenance']}")


if __name__ == "__main__":
    precompute_all()
