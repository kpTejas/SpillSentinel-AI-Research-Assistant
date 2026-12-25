import React from 'react';
import type { CandidateComparison } from '../types/case';

interface ComparisonCardProps {
  comparison: CandidateComparison | null;
  observedAreaKm2: number;
  onClose: () => void;
  onWhyThisVessel: (vesselId: string) => void;
}

export const VesselComparisonCard: React.FC<ComparisonCardProps> = ({
  comparison,
  observedAreaKm2,
  onClose,
  onWhyThisVessel,
}) => {
  if (!comparison) return null;

  const iouPct = ((comparison.iou || 0) * 100).toFixed(1);
  const centDist = comparison.centroid_distance_km !== undefined ? comparison.centroid_distance_km.toFixed(2) : '—';
  const spatialErr = comparison.spatial_error_km !== undefined ? comparison.spatial_error_km.toFixed(2) : '—';
  const predArea = comparison.predicted_area_km2 !== undefined ? comparison.predicted_area_km2.toFixed(2) : '—';
  const cfScore = comparison.compatibility_score !== undefined ? comparison.compatibility_score.toFixed(4) : '—';
  const isConvergence = (comparison.iou || 0) > 0.05;

  return (
    <div className="vessel-comparison-floating-card">
      <div className="comp-card-header">
        <div className="comp-card-title-group">
          <span className="comp-badge">Counterfactual Test Result</span>
          <h4 className="comp-vessel-name">{comparison.vessel_name || comparison.candidate_id}</h4>
        </div>
        <button className="comp-close-btn" onClick={onClose} title="Close Comparison">
          &times;
        </button>
      </div>

      <div className="comp-summary-banner">
        <div className={`convergence-tag ${isConvergence ? 'tag-conv' : 'tag-div'}`}>
          {isConvergence ? '✓ Strong Footprint Convergence' : '⚠ Spatial Footprint Divergence'}
        </div>
        <div className="comp-score-highlight">
          <span className="comp-score-label">Compatibility:</span>
          <span className="comp-score-val">{cfScore}</span>
        </div>
      </div>

      <div className="comp-metrics-grid">
        <div className="comp-metric-box">
          <span className="metric-lbl">Spatial Overlap (IoU)</span>
          <span className={`metric-val ${Number(iouPct) > 0 ? 'text-cyan' : 'text-slate'}`}>
            {iouPct}%
          </span>
        </div>
        <div className="comp-metric-box">
          <span className="metric-lbl">Centroid Separation</span>
          <span className="metric-val">{centDist} km</span>
        </div>
        <div className="comp-metric-box">
          <span className="metric-lbl">Mean Spatial Error</span>
          <span className="metric-val">{spatialErr} km</span>
        </div>
        <div className="comp-metric-box">
          <span className="metric-lbl">Footprint Area</span>
          <span className="metric-val">
            {predArea} <small>vs {observedAreaKm2.toFixed(1)} km² obs</small>
          </span>
        </div>
      </div>

      <div className="comp-card-footer">
        <div className="comp-card-legend-note">
          <span className="legend-sample obs-sample"></span> Observed Slick
          <span className="legend-sample pred-sample" style={{ marginLeft: '10px' }}></span> Counterfactual Footprint
        </div>
        <button
          className="why-btn-link"
          onClick={() => onWhyThisVessel(comparison.candidate_id)}
        >
          View Full Breakdown &rarr;
        </button>
      </div>
    </div>
  );
};
