/**
 * SpillSentinel TypeScript Data Contracts
 * Mirroring backend/shared/schemas.py for SIH26143
 */

export type ProvenanceLevel = 'real' | 'sample' | 'simplified' | 'simulated';

export interface CaseProvenance {
  detection: ProvenanceLevel;
  origin: ProvenanceLevel;
  candidates: ProvenanceLevel;
  counterfactual: ProvenanceLevel;
  fusion: ProvenanceLevel;
}

export interface GeoJSONGeometry {
  type: string;
  coordinates: any;
}

export interface GeoJSONFeature<G = GeoJSONGeometry, P = Record<string, any>> {
  type: 'Feature';
  geometry: G;
  properties?: P;
}

export interface GeoJSONFeatureCollection<G = GeoJSONGeometry, P = Record<string, any>> {
  type: 'FeatureCollection';
  features: GeoJSONFeature<G, P>[];
}

// Stage 1: Detection
export interface SARSceneReference {
  scene_id: string;
  satellite: string;
  sensor_mode: string;
  polarisation?: string;
  acquisition_time: string;
  resolution_m?: number;
}

export type ThicknessClass = 'sheen' | 'thin_film' | 'moderate' | 'thick';

export interface VolumeRangeM3 {
  min: number;
  max: number;
  unit: string;
  basis: string;
}

export interface SpillCharacterization {
  area_km2: number;
  perimeter_km: number;
  centroid: [number, number];
  major_axis_length_km: number;
  minor_axis_length_km: number;
  elongation_ratio: number;
  orientation_deg: number;
  estimated_thickness_class: ThicknessClass;
  estimated_volume_range_m3: VolumeRangeM3;
}

export interface DetectionStage {
  stage: 'detection';
  spill_polygon: GeoJSONFeature | GeoJSONGeometry | any;
  confidence: number;
  sar_scene: SARSceneReference;
  characterization?: SpillCharacterization;
}

// Stage 2: Origin
export interface TimeWindow {
  start: string;
  end: string;
  confidence_note?: string;
}

export interface OriginStage {
  stage: 'origin';
  heatmap: GeoJSONFeatureCollection | any;
  origin_heatmap?: GeoJSONFeatureCollection | any;
  release_time_window: TimeWindow;
  lookback_hours_simulated?: number;
  particles_simulated?: number;
  estimated_release_peak?: string;
  methodology?: string;
}

// Stage 3: Candidates
export interface CandidateScores {
  spatial_score: number;
  temporal_score: number;
  trajectory_score: number;
  behavioral_score: number;
  overall_score: number;
  counterfactual_score?: number;
  factor_contributions?: Record<string, number>;
  weights: Record<string, number>;
  anomaly_flags: string[];
  details?: Record<string, any>;
}

export interface CandidateComparison {
  candidate_id: string;
  vessel_name?: string;
  release_time?: string;
  release_position?: [number, number];
  predicted_polygon?: GeoJSONFeature | GeoJSONGeometry | any;
  observed_polygon?: GeoJSONFeature | GeoJSONGeometry | any;
  predicted_centroid?: [number, number];
  predicted_area_km2?: number;
  centroid_distance_km?: number;
  spatial_error_km?: number;
  area_similarity?: number;
  compatibility_score?: number;
  iou?: number;
  provenance?: string;
  notes?: string;
}

export interface AISVesselCandidate {
  id: string;
  name: string;
  mmsi: string;
  imo?: string;
  vessel_type: string;
  flag: string;
  track: GeoJSONFeature | GeoJSONGeometry | any;
  score?: number;
  rank?: number;
  closest_distance_km?: number;
  speed_knots?: number;
  scores?: CandidateScores;
  counterfactual?: CandidateComparison;
  final_score?: number;
  final_rank?: number;
  explanation?: string;
}

export interface CandidatesStage {
  stage: 'candidates';
  vessels: AISVesselCandidate[];
  search_radius_km?: number;
  total_ingested?: number;
  total_filtered?: number;
  filtering_criteria?: Record<string, any>;
}

// Stage 4: Counterfactual
export interface CounterfactualStage {
  stage: 'counterfactual';
  status: string;
  comparisons?: CandidateComparison[];
  methodology?: string;
  parameters?: Record<string, any>;
}

// Stage 5: Fusion
export interface FactorEvidence {
  factor_name: string;
  weight: number;
  score: number;
  contribution?: number;
  reasoning?: string;
}

export interface RankedAttribution {
  candidate_id: string;
  vessel_name: string;
  vessel_type?: string;
  overall_confidence: number;
  attribution_compatibility_score?: number;
  rank: number;
  evidence?: FactorEvidence[];
  counterfactual_summary?: Record<string, any>;
  explanation?: string;
}

export interface FusionStage {
  stage: 'fusion';
  status: string;
  ranked_attributions?: RankedAttribution[];
  weights?: Record<string, number>;
  primary_attribution?: string;
  investigation_summary?: string;
}

// Top-Level Case Bundle
export interface CaseBundle {
  case_id: string;
  name: string;
  description: string;
  created_at: string;
  provenance: CaseProvenance;
  detection: DetectionStage;
  origin: OriginStage;
  candidates: CandidatesStage;
  counterfactual: CounterfactualStage;
  fusion: FusionStage;
  forecast?: ForecastStage;
  impact?: ImpactAssessmentStage;
}

// Case Picker Index Item
export interface CaseIndexItem {
  id: string;
  name: string;
  description: string;
  region?: string;
  incident_date?: string;
}

// Phase 1: Spill Spread Forecasting
export interface ForecastProvenance {
  model_name: string;
  forcing_source: string;
  time_step_minutes: number;
  turbulent_diffusion_dh_m2_s: number;
  particle_count: number;
  random_seed: number;
  advection_method: string;
  area_calculation_method: string;
  distance_calculation_method: string;
  provenance_level: ProvenanceLevel;
}

export type ForecastCoverageStatus = 'valid' | 'partially_degraded' | 'insufficient_environmental_coverage';

export interface ForecastHorizonResult {
  horizon_hours: number;
  forecast_timestamp: string;
  coverage_status?: ForecastCoverageStatus;
  valid_particle_ratio?: number;
  status_reason?: string;
  predicted_footprint?: GeoJSONFeature | any | null;
  estimated_area_km2?: number | null;
  geographic_centroid?: [number, number] | null;
  centroid_displacement_km?: number | null;
  particle_count_total: number;
  particles_in_grid: number;
  particles_exited_grid: number;
  grid_boundary_warning?: string;
}

export interface ForecastStage {
  stage: 'forecast';
  case_id: string;
  observation_time: string;
  horizons: ForecastHorizonResult[];
  provenance: ForecastProvenance;
}

// Phase 2: Marine Protected Area Impact Assessment
export type MPADataStatus = 'authoritative' | 'demonstration';

export interface MarineProtectedArea {
  id: string;
  name: string;
  designation: string;
  data_status: MPADataStatus;
  source: string;
  retrieval_date?: string;
  area_km2: number;
  boundary: GeoJSONFeature | any;
}

export interface HorizonImpactMetric {
  horizon_hours: number;
  forecast_time: string;
  coverage_status?: ForecastCoverageStatus;
  status_reason?: string;
  footprint_area_km2?: number | null;
  intersection_area_km2?: number | null;
  pct_mpa_overlapped?: number | null;
  pct_footprint_in_mpa?: number | null;
  overlap_detected: boolean;
}

export interface MPAImpactAssessment {
  mpa_id: string;
  mpa_name: string;
  mpa_designation: string;
  data_status: MPADataStatus;
  mpa_total_area_km2: number;
  earliest_overlap_horizon_hours?: number;
  max_overlap_area_km2: number;
  max_pct_mpa_overlapped: number;
  horizon_metrics: HorizonImpactMetric[];
}

export interface ImpactAssessmentStage {
  stage: 'impact';
  case_id: string;
  observation_time: string;
  mpas: MarineProtectedArea[];
  impacts: MPAImpactAssessment[];
  any_overlap_detected: boolean;
  earliest_contact_hours?: number;
  disclaimer: string;
}

