"""
SpillSentinel Data Contracts (Pydantic v2 schemas)
SIH26143 - Oil-spill vessel attribution investigation platform
"""

from __future__ import annotations
from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field

ProvenanceLevel = Literal["real", "sample", "simplified", "simulated"]


class CaseProvenance(BaseModel):
    """
    Provenance metadata stating whether data in each field group / stage is:
    - 'real': verified historical / sensor data
    - 'sample': real-world structure sampled or clipped for testing
    - 'simplified': reduced complexity representation
    - 'simulated': synthetically generated scenario
    """
    detection: ProvenanceLevel = "sample"
    origin: ProvenanceLevel = "simulated"
    candidates: ProvenanceLevel = "sample"
    counterfactual: ProvenanceLevel = "simplified"
    fusion: ProvenanceLevel = "simplified"


# --- GeoJSON Basic Definitions ---

class GeoJSONGeometry(BaseModel):
    type: str
    coordinates: Any


class GeoJSONFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONGeometry
    properties: Optional[Dict[str, Any]] = Field(default_factory=dict)


class GeoJSONFeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: List[GeoJSONFeature]


# --- Stage 1: Detection ---

class SARSceneReference(BaseModel):
    scene_id: str
    satellite: str = "Sentinel-1A"
    sensor_mode: str = "IW"
    polarisation: Optional[str] = "VV+VH"
    acquisition_time: str
    resolution_m: Optional[float] = 10.0


ThicknessClass = Literal["sheen", "thin_film", "moderate", "thick"]


class VolumeRangeM3(BaseModel):
    min: float = Field(description="Lower bound estimated volume in cubic meters")
    max: float = Field(description="Upper bound estimated volume in cubic meters")
    unit: str = "m3"
    basis: str = "Bonn Agreement Oil Appearance Code ranges (BAOAC)"


class SpillCharacterization(BaseModel):
    area_km2: float = Field(description="Geodesic surface area in square kilometers via equal-area UTM projection")
    perimeter_km: float = Field(description="Geodesic perimeter in kilometers")
    centroid: List[float] = Field(description="[longitude, latitude] geographic centroid")
    major_axis_length_km: float = Field(description="Length of major axis from minimum rotated bounding box in kilometers")
    minor_axis_length_km: float = Field(description="Length of minor axis from minimum rotated bounding box in kilometers")
    elongation_ratio: float = Field(description="Ratio of major axis to minor axis length")
    orientation_deg: float = Field(description="Compass bearing in degrees [0, 180) of the major axis")
    estimated_thickness_class: ThicknessClass = Field(description="Oil thickness category derived from SAR backscatter damping")
    estimated_volume_range_m3: VolumeRangeM3 = Field(description="Estimated discharge volume range in cubic meters")


class DetectionStage(BaseModel):
    stage: Literal["detection"] = "detection"
    spill_polygon: Union[GeoJSONFeature, GeoJSONGeometry, Dict[str, Any]]
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence value [0.0 - 1.0]")
    sar_scene: SARSceneReference
    characterization: Optional[SpillCharacterization] = None


# --- Stage 2: Origin ---

class TimeWindow(BaseModel):
    start: str
    end: str
    confidence_note: Optional[str] = Field(
        default=None,
        description="Temporal confidence assessment for the estimated release window",
    )


class OriginStage(BaseModel):
    stage: Literal["origin"] = "origin"
    heatmap: Union[GeoJSONFeatureCollection, Dict[str, Any]]
    origin_heatmap: Optional[Union[GeoJSONFeatureCollection, Dict[str, Any]]] = None
    release_time_window: TimeWindow
    lookback_hours_simulated: Optional[float] = Field(
        default=18.0,
        description="Total duration backtracked in hours",
    )
    particles_simulated: Optional[int] = Field(
        default=300,
        description="Number of Lagrangian particles used in Monte Carlo simulation",
    )
    estimated_release_peak: Optional[str] = Field(
        default=None,
        description="Timestamp corresponding to the highest spatial concentration of backtracked particles",
    )
    methodology: Optional[str] = None


# --- Stage 3: Candidates ---

class CandidateScores(BaseModel):
    spatial_score: float = Field(ge=0.0, le=1.0, description="Spatial proximity to origin probability peak")
    temporal_score: float = Field(ge=0.0, le=1.0, description="Temporal alignment with release time peak")
    trajectory_score: float = Field(ge=0.0, le=1.0, description="Trajectory alignment with spill orientation/movement")
    behavioral_score: float = Field(ge=0.0, le=1.0, description="Behavioral anomaly score (dark gaps, maneuvers)")
    overall_score: float = Field(ge=0.0, le=1.0, description="Weighted composite attribution score")
    counterfactual_score: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Counterfactual forward drift compatibility score")
    factor_contributions: Optional[Dict[str, float]] = Field(default_factory=dict, description="Weighted point contribution per factor")
    weights: Dict[str, float] = Field(default_factory=dict, description="Factor weights used in computation")
    anomaly_flags: List[str] = Field(default_factory=list, description="List of detected behavioral anomalies")
    details: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Diagnostic details and raw metrics")


# --- Stage 4: Counterfactual ---

class CandidateComparison(BaseModel):
    candidate_id: str
    vessel_name: Optional[str] = None
    release_time: Optional[str] = None
    release_position: Optional[List[float]] = None
    predicted_polygon: Optional[Union[GeoJSONFeature, GeoJSONGeometry, Dict[str, Any]]] = None
    observed_polygon: Optional[Union[GeoJSONFeature, GeoJSONGeometry, Dict[str, Any]]] = None
    predicted_centroid: Optional[List[float]] = None
    predicted_area_km2: Optional[float] = None
    centroid_distance_km: Optional[float] = None
    spatial_error_km: Optional[float] = None
    area_similarity: Optional[float] = None
    compatibility_score: Optional[float] = None
    iou: Optional[float] = None
    provenance: Optional[str] = "simplified"
    notes: Optional[str] = None


class AISVesselCandidate(BaseModel):
    id: str
    name: str
    mmsi: str
    imo: Optional[str] = None
    vessel_type: str
    flag: str
    track: Union[GeoJSONFeature, GeoJSONGeometry, Dict[str, Any]]
    score: Optional[float] = Field(default=None, description="Attribution / proximity preliminary score")
    rank: Optional[int] = Field(default=None, description="Preliminary rank among candidates")
    closest_distance_km: Optional[float] = None
    speed_knots: Optional[float] = None
    scores: Optional[CandidateScores] = None
    counterfactual: Optional[CandidateComparison] = None
    final_score: Optional[float] = None
    final_rank: Optional[int] = None
    explanation: Optional[str] = None


class CandidatesStage(BaseModel):
    stage: Literal["candidates"] = "candidates"
    vessels: List[AISVesselCandidate]
    search_radius_km: Optional[float] = None
    total_ingested: Optional[int] = Field(default=None, description="Total AIS tracks inspected")
    total_filtered: Optional[int] = Field(default=None, description="Candidate vessels passing reachability filter")
    filtering_criteria: Optional[Dict[str, Any]] = Field(default=None, description="Spatio-temporal filtering thresholds")


class CounterfactualStage(BaseModel):
    stage: Literal["counterfactual"] = "counterfactual"
    status: str = "computed"
    comparisons: Optional[List[CandidateComparison]] = Field(default_factory=list)
    methodology: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = None


# --- Stage 5: Fusion ---

class FactorEvidence(BaseModel):
    factor_name: str
    weight: float
    score: float
    contribution: Optional[float] = None
    reasoning: Optional[str] = None


class RankedAttribution(BaseModel):
    candidate_id: str
    vessel_name: str
    vessel_type: Optional[str] = None
    overall_confidence: float = Field(description="Legacy field preserved for compatibility; alias for attribution_compatibility_score")
    attribution_compatibility_score: Optional[float] = Field(default=None, description="Normalized Attribution Compatibility Score [0.0 - 1.0]")
    rank: int
    evidence: Optional[List[FactorEvidence]] = Field(default_factory=list)
    counterfactual_summary: Optional[Dict[str, Any]] = None
    explanation: Optional[str] = None


class FusionStage(BaseModel):
    stage: Literal["fusion"] = "fusion"
    status: str = "computed"
    ranked_attributions: Optional[List[RankedAttribution]] = Field(default_factory=list)
    weights: Optional[Dict[str, float]] = None
    primary_attribution: Optional[str] = None
    investigation_summary: Optional[str] = None


# --- Top-Level Case Bundle ---

class CaseBundle(BaseModel):
    case_id: str
    name: str
    description: str
    created_at: str
    provenance: CaseProvenance
    detection: DetectionStage
    origin: OriginStage
    candidates: CandidatesStage
    counterfactual: CounterfactualStage = Field(default_factory=lambda: CounterfactualStage(stage="counterfactual", comparisons=[]))
    fusion: FusionStage = Field(default_factory=lambda: FusionStage(stage="fusion", ranked_attributions=[]))
    forecast: Optional[ForecastStage] = None
    impact: Optional[ImpactAssessmentStage] = None


# --- Case Picker Summary ---

class CaseIndexItem(BaseModel):
    id: str
    name: str
    description: str
    region: Optional[str] = None
    incident_date: Optional[str] = None


# --- Phase 1: Spill Spread Forecasting Schemas ---

class ForecastProvenance(BaseModel):
    model_name: str = "Lagrangian Particle Dispersion Forecast"
    forcing_source: str = "Gridded ocean surface currents and 3% windage"
    time_step_minutes: float = 15.0
    turbulent_diffusion_dh_m2_s: float = 2.5
    particle_count: int = 200
    random_seed: int = 42
    advection_method: str = "Forward Euler integration"
    area_calculation_method: str = "PyProj WGS84 geodesic polygon area"
    distance_calculation_method: str = "PyProj WGS84 geodesic inverse distance"
    provenance_level: ProvenanceLevel = "simplified"


class ForecastHorizonResult(BaseModel):
    horizon_hours: int = Field(description="Forecast horizon in hours (+6, +12, +24, +48)")
    forecast_timestamp: str = Field(description="ISO-8601 target forecast timestamp")
    coverage_status: Literal["valid", "partially_degraded", "insufficient_environmental_coverage"] = Field(
        default="valid",
        description="Scientific status of forecast: valid (>=50% particles in-domain), partially_degraded (10-50%), or insufficient_environmental_coverage (<10%)"
    )
    valid_particle_ratio: float = Field(default=1.0, description="Fraction of total simulation particles remaining inside the calibrated domain [0.0 - 1.0]")
    status_reason: Optional[str] = Field(default=None, description="Detailed scientific explanation of coverage status or domain limitation")
    predicted_footprint: Optional[Dict[str, Any]] = Field(default=None, description="GeoJSON Feature with Polygon geometry; None if coverage is insufficient")
    estimated_area_km2: Optional[float] = Field(default=None, description="Geodesic surface area in km2 on WGS84 ellipsoid; None if coverage is insufficient")
    geographic_centroid: Optional[List[float]] = Field(default=None, description="[longitude, latitude] of predicted footprint centroid; None if coverage is insufficient")
    centroid_displacement_km: Optional[float] = Field(default=None, description="Geodesic displacement from original observed centroid in km; None if coverage is insufficient")
    particle_count_total: int = Field(description="Total simulation particles seeded")
    particles_in_grid: int = Field(description="Count of particles remaining within the environmental domain")
    particles_exited_grid: int = Field(description="Count of particles that have exited the environmental domain")
    grid_boundary_warning: Optional[str] = Field(default=None, description="Explicit warning if particles left the grid domain")


class ForecastStage(BaseModel):
    stage: Literal["forecast"] = "forecast"
    case_id: str
    observation_time: str
    horizons: List[ForecastHorizonResult]
    provenance: ForecastProvenance


# --- Phase 2: Marine Protected Area Impact Assessment Schemas ---

class MarineProtectedArea(BaseModel):
    id: str
    name: str
    designation: str
    data_status: Literal["authoritative", "demonstration"] = "demonstration"
    source: str
    retrieval_date: Optional[str] = None
    area_km2: float
    boundary: Dict[str, Any] = Field(description="GeoJSON Feature with Polygon or MultiPolygon geometry")


class HorizonImpactMetric(BaseModel):
    horizon_hours: int
    forecast_time: str
    coverage_status: Literal["valid", "partially_degraded", "insufficient_environmental_coverage"] = Field(
        default="valid",
        description="Forecast validity at this horizon"
    )
    status_reason: Optional[str] = None
    footprint_area_km2: Optional[float] = None
    intersection_area_km2: Optional[float] = Field(default=0.0, description="Intersection area in km2; 0.0 or None if no overlap or forecast unavailable")
    pct_mpa_overlapped: Optional[float] = Field(default=0.0, description="Percentage of MPA total area overlapped by the forecast footprint")
    pct_footprint_in_mpa: Optional[float] = Field(default=0.0, description="Percentage of the forecast footprint falling within the MPA")
    overlap_detected: bool


class MPAImpactAssessment(BaseModel):
    mpa_id: str
    mpa_name: str
    mpa_designation: str
    data_status: Literal["authoritative", "demonstration"] = "demonstration"
    mpa_total_area_km2: float
    earliest_overlap_horizon_hours: Optional[int] = Field(default=None, description="Earliest horizon (+6h, +12h, etc.) with non-zero overlap")
    max_overlap_area_km2: float
    max_pct_mpa_overlapped: float
    horizon_metrics: List[HorizonImpactMetric]


class ImpactAssessmentStage(BaseModel):
    stage: Literal["impact"] = "impact"
    case_id: str
    observation_time: str
    mpas: List[MarineProtectedArea]
    impacts: List[MPAImpactAssessment]
    any_overlap_detected: bool
    earliest_contact_hours: Optional[int] = None
    disclaimer: str = (
        "Calculated values represent spatial intersection between model-estimated "
        "spill footprints and Marine Protected Area boundaries. Geographic overlap "
        "indicates exposure risk and does not establish confirmed ecological damage."
    )

