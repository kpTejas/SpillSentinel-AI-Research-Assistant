# SpillSentinel Schema Reference

This directory contains the central data contracts and schema definitions for the **SpillSentinel** oil-spill vessel attribution system (SIH26143).

## Architecture Overview

The system operates around a pre-computed **Case Bundle** artifact (`CaseBundle`) that captures the multi-stage investigative workflow:

```
[SAR Imagery] -> [Detection Stage] -> [Origin Reconstruction Stage] -> [AIS Candidate Matching] -> [Counterfactual Drift Simulation] -> [Multi-Factor Fusion]
```

## Schema Structure

The canonical schema is defined in [case_bundle_schema.json](./case_bundle_schema.json) and mirrored in:
- **Backend**: `backend/shared/schemas.py` (Pydantic v2 models)
- **Frontend**: `frontend/src/types/case.ts` (TypeScript interfaces)

### 1. Case Bundle (`CaseBundle`)
- `case_id` (string): Unique identifier for the incident case (e.g., `case_1`).
- `name` (string): Human-readable incident name.
- `description` (string): Summary of the spill detection and location.
- `created_at` (ISO 8601 string): Bundle creation timestamp.
- `provenance` (`CaseProvenance`): Metadata per stage indicating reliability level:
  - `"real"`: Verified operational/sensor data
  - `"sample"`: Real-world geometry/tracks sampled or clipped for testing
  - `"simplified"`: Downsampled or reduced complexity representation
  - `"simulated"`: Synthetically modeled drift or anomaly scenario

### 2. Stages
- **`detection`** (`DetectionStage`):
  - `stage`: `"detection"`
  - `spill_polygon`: GeoJSON Feature or Polygon geometry representing the segmented oil slick.
  - `confidence`: Detection confidence metric `[0.0, 1.0]`.
  - `sar_scene`: SAR Scene metadata (e.g. Sentinel-1 scene ID, sensor mode, acquisition time).
- **`origin`** (`OriginStage`):
  - `stage`: `"origin"`
  - `heatmap`: GeoJSON FeatureCollection containing weighted grid cells/points for backward-drift probability.
  - `release_time_window`: Estimated temporal window (`start`, `end`) during which oil was discharged.
- **`candidates`** (`CandidatesStage`):
  - `stage`: `"candidates"`
  - `vessels`: List of candidate vessels intersecting the spatio-temporal corridor, including MMSI, IMO, vessel type, flag, GeoJSON track LineString, preliminary score, and rank.
- **`counterfactual`** (`CounterfactualStage`):
  - `stage`: `"counterfactual"`
  - `status`: Execution status (`placeholder` until Phase 7).
  - `comparisons`: List of simulated forward-drift candidate comparisons against the observed polygon.
- **`fusion`** (`FusionStage`):
  - `stage`: `"fusion"`
  - `status`: Execution status (`placeholder` until Phase 8).
  - `ranked_attributions`: Multi-factor weighted attribution ranking with per-factor evidence breakdowns.
