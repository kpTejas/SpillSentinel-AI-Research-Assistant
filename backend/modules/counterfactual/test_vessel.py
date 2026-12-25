"""
SpillSentinel Reusable Vessel Counterfactual Testing Service
SIH26143 - Oil-spill vessel attribution investigation platform

Provides on-demand testing for ANY surviving candidate vessel:
- Propagates forward counterfactual drift
- Calculates IoU, centroid separation, spatial error, area similarity, and compatibility score
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional

from modules.counterfactual.forward_drift import run_forward_counterfactual
from modules.counterfactual.compatibility import evaluate_footprint_compatibility
from shared.schemas import CandidateComparison


CASE_ENV_MAP = {
    "case_1": "env_malacca.json",
    "case_2": "env_dover.json"
}


def test_candidate_vessel(
    case_id: str,
    vessel_id: str,
    base_data_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """
    Executes a counterfactual forward drift test for ANY candidate vessel in the case.
    """
    if base_data_dir is None:
        base_data_dir = Path(__file__).resolve().parent.parent.parent / "data"

    cases_dir = base_data_dir / "cases"
    env_dir = base_data_dir / "environment"

    case_file = cases_dir / f"{case_id}.json"
    if not case_file.is_file():
        raise FileNotFoundError(f"Case bundle '{case_id}' not found at {case_file}")

    with open(case_file, "r", encoding="utf-8") as f:
        case_data = json.load(f)

    # Locate vessel
    vessels = case_data.get("candidates", {}).get("vessels", [])
    vessel_record = None
    for v in vessels:
        if v.get("id") == vessel_id:
            vessel_record = v
            break

    if vessel_record is None:
        # Also inspect raw AIS file in case an un-filtered vessel is requested
        ais_map = {"case_1": "ais_case_1.json", "case_2": "ais_case_2.json"}
        if case_id in ais_map:
            raw_ais_file = base_data_dir / "ais" / ais_map[case_id]
            if raw_ais_file.is_file():
                with open(raw_ais_file, "r", encoding="utf-8") as f_ais:
                    raw_vessels = json.load(f_ais)
                for rv in raw_vessels:
                    if rv.get("id") == vessel_id:
                        vessel_record = rv
                        break

    if vessel_record is None:
        raise ValueError(
            f"Vessel with ID '{vessel_id}' not found in case '{case_id}'. "
            f"Available candidates: {[v.get('id') for v in vessels]}"
        )

    env_filename = CASE_ENV_MAP.get(case_id, "env_malacca.json")
    env_file = env_dir / env_filename
    if not env_file.is_file():
        raise FileNotFoundError(f"Environment file '{env_filename}' not found at {env_file}")

    with open(env_file, "r", encoding="utf-8") as f:
        env_data = json.load(f)

    obs_poly = case_data["detection"]["spill_polygon"]
    obs_char = case_data["detection"].get("characterization", {})
    obs_time = case_data["detection"]["sar_scene"]["acquisition_time"]
    peak_time = case_data["origin"].get("estimated_release_peak")
    if not peak_time:
        peak_time = case_data["origin"]["release_time_window"]["start"]

    # Run forward simulation
    sim_result = run_forward_counterfactual(
        vessel_record=vessel_record,
        env_data=env_data,
        observation_time=obs_time,
        release_peak_time=peak_time,
        n_particles=150,
        dt_minutes=15.0,
        seed=42
    )

    # Evaluate compatibility
    comparison: CandidateComparison = evaluate_footprint_compatibility(
        sim_result=sim_result,
        observed_polygon_dict=obs_poly,
        observed_characterization=obs_char
    )

    return comparison.model_dump()
