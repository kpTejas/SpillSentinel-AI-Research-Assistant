"""
SpillSentinel Backend Application
FastAPI REST API serving case bundles and metadata fixtures.
"""

import json
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from shared.schemas import (
    CaseBundle,
    CaseIndexItem,
    CandidateComparison,
    ForecastStage,
    ImpactAssessmentStage,
)

app = FastAPI(
    title="SpillSentinel API",
    description="Oil-Spill Vessel Attribution Investigation Platform API (SIH26143)",
    version="0.1.0",
)

# Enable CORS for local frontend development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path(__file__).resolve().parent / "data" / "cases"


@app.get("/api/health", summary="Service Health Check")
def health_check():
    return {
        "status": "ok",
        "service": "SpillSentinel API",
        "version": "0.1.0"
    }


@app.get("/api/cases", response_model=List[CaseIndexItem], summary="List Available Investigation Cases")
def list_cases():
    index_path = DATA_DIR / "index.json"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Case index file not found")
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read case index: {str(e)}")


@app.get("/api/cases/{case_id}", response_model=CaseBundle, summary="Get Full Case Bundle")
def get_case(case_id: str):
    # Sanitize case_id to prevent path traversal
    safe_case_id = Path(case_id).name
    case_path = DATA_DIR / f"{safe_case_id}.json"

    if not case_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Case with ID '{case_id}' not found"
        )

    try:
        with open(case_path, "r", encoding="utf-8") as f:
            case_data = json.load(f)
        # Validate against schema before returning
        validated = CaseBundle.model_validate(case_data)
        return validated
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to load or validate case bundle '{case_id}': {str(e)}"
        )


@app.post("/api/cases/{case_id}/run-detection", response_model=CaseBundle, summary="Run Classical CV SAR Oil-Spill Detection")
def run_case_detection(case_id: str):
    from modules.spill_detection.precompute import update_case_with_detection, CASE_SCENE_MAP
    safe_case_id = Path(case_id).name
    if safe_case_id not in CASE_SCENE_MAP:
        raise HTTPException(
            status_code=404,
            detail=f"No SAR scene mapping configured for case '{case_id}'. Available: {list(CASE_SCENE_MAP.keys())}"
        )
    try:
        base_data_dir = Path(__file__).resolve().parent / "data"
        updated_bundle = update_case_with_detection(safe_case_id, base_data_dir)
        _FORECAST_CACHE.pop(safe_case_id, None)
        _IMPACT_CACHE.pop(safe_case_id, None)
        return updated_bundle
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to execute SAR detection pipeline for '{case_id}': {str(e)}"
        )


@app.post("/api/cases/{case_id}/test-vessel/{vessel_id}", response_model=CandidateComparison, summary="Run Counterfactual Forward Drift Test for Candidate Vessel")
@app.get("/api/cases/{case_id}/test-vessel/{vessel_id}", response_model=CandidateComparison, summary="Get Counterfactual Forward Drift Test for Candidate Vessel")
def test_vessel_endpoint(case_id: str, vessel_id: str):
    from modules.counterfactual.test_vessel import test_candidate_vessel
    safe_case_id = Path(case_id).name
    safe_vessel_id = Path(vessel_id).name
    base_data_dir = Path(__file__).resolve().parent / "data"
    try:
        res = test_candidate_vessel(safe_case_id, safe_vessel_id, base_data_dir)
        return res
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to execute counterfactual test for '{safe_vessel_id}' in '{safe_case_id}': {str(e)}"
        )


# In-memory caches: case_id -> (input_hash, result)
_FORECAST_CACHE = {}
_IMPACT_CACHE = {}


def _get_forecast_for_case(case_id: str) -> ForecastStage:
    from modules.spill_detection.precompute import CASE_CONFIG_MAP
    from modules.forecasting.forecast import run_spill_forecast

    safe_case_id = Path(case_id).name
    case_path = DATA_DIR / f"{safe_case_id}.json"

    if not case_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Case with ID '{case_id}' not found"
        )

    base_data_dir = Path(__file__).resolve().parent / "data"
    env_config = CASE_CONFIG_MAP.get(safe_case_id, {})
    env_filename = env_config.get("environment", f"env_{safe_case_id}.json")
    env_path = base_data_dir / "environment" / env_filename

    if not env_path.is_file():
        raise HTTPException(
            status_code=400,
            detail=f"Environmental forcing data file '{env_filename}' not found for case '{case_id}'"
        )

    try:
        with open(case_path, "r", encoding="utf-8") as f:
            case_data = json.load(f)
        with open(env_path, "r", encoding="utf-8") as f:
            env_data = json.load(f)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to load case or environmental data: {str(e)}"
        )

    detection = case_data.get("detection", {})
    spill_polygon = detection.get("spill_polygon")
    sar_scene = detection.get("sar_scene", {})
    obs_time = sar_scene.get("acquisition_time")

    if not spill_polygon or not obs_time:
        raise HTTPException(
            status_code=400,
            detail=f"Case '{case_id}' detection stage is missing required 'spill_polygon' or 'acquisition_time'"
        )

    # Cache invalidation key: case_id + acquisition_time + str(len(coords))
    cache_key = f"{safe_case_id}_{obs_time}"
    if safe_case_id in _FORECAST_CACHE and _FORECAST_CACHE[safe_case_id][0] == cache_key:
        return _FORECAST_CACHE[safe_case_id][1]

    try:
        forecast_stage = run_spill_forecast(
            case_id=safe_case_id,
            spill_polygon=spill_polygon,
            observation_time_iso=obs_time,
            env_data=env_data,
            horizons_hours=[6, 12, 24, 48],
            n_particles=200,
            dt_minutes=15.0,
            diffusion_coeff=2.5,
            seed=42,
        )
        _FORECAST_CACHE[safe_case_id] = (cache_key, forecast_stage)
        return forecast_stage
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to execute spill forecast for '{case_id}': {str(e)}"
        )


@app.get("/api/cases/{case_id}/forecast", response_model=ForecastStage, summary="Get 48h Spill Spread Forecast Horizons")
def get_case_forecast_endpoint(case_id: str):
    return _get_forecast_for_case(case_id)


@app.get("/api/cases/{case_id}/impact", response_model=ImpactAssessmentStage, summary="Get Marine Protected Area Impact Assessment")
def get_case_impact_endpoint(case_id: str):
    from modules.impact.assess_impact import assess_mpa_impact

    safe_case_id = Path(case_id).name
    forecast_stage = _get_forecast_for_case(safe_case_id)
    base_data_dir = Path(__file__).resolve().parent / "data"

    cache_key = f"{safe_case_id}_{forecast_stage.observation_time}"
    if safe_case_id in _IMPACT_CACHE and _IMPACT_CACHE[safe_case_id][0] == cache_key:
        return _IMPACT_CACHE[safe_case_id][1]

    try:
        impact_stage = assess_mpa_impact(
            case_id=safe_case_id,
            forecast_stage=forecast_stage,
            base_data_dir=base_data_dir,
        )
        _IMPACT_CACHE[safe_case_id] = (cache_key, impact_stage)
        return impact_stage
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to execute MPA impact assessment for '{case_id}': {str(e)}"
        )



if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
