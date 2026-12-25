import React from 'react';
import type { AISVesselCandidate } from '../types/case';

interface CandidatePanelProps {
  candidates: AISVesselCandidate[];
  selectedVesselId: string | null;
  testingVesselId: string | null;
  onSelectVessel: (vesselId: string) => void;
  onTestVessel: (vesselId: string) => void;
  onWhyThisVessel: (candidate: AISVesselCandidate) => void;
}

export const CandidatePanel: React.FC<CandidatePanelProps> = ({
  candidates,
  selectedVesselId,
  testingVesselId,
  onSelectVessel,
  onTestVessel,
  onWhyThisVessel,
}) => {
  if (!candidates || candidates.length === 0) {
    return (
      <div className="empty-candidates-notice">
        No candidate vessels passed the spatio-temporal reachability gate.
      </div>
    );
  }

  return (
    <div className="candidate-panel-container">
      <div className="panel-header-row">
        <h4 className="panel-title">Attribution Candidate Ranking</h4>
        <span className="candidate-count-tag">{candidates.length} Viable Vessels</span>
      </div>

      <div className="candidate-cards-list">
        {candidates.map((cand) => {
          const rank = cand.final_rank || cand.rank || 1;
          const isSelected = cand.id === selectedVesselId;
          const isTesting = cand.id === testingVesselId;
          const s = cand.scores;
          const finalScore = cand.final_score !== undefined ? cand.final_score : cand.score || 0;
          const scoreDisplay = (finalScore * 100).toFixed(1);

          // Category badge styling
          const isHigh = finalScore >= 0.70;
          const isMed = finalScore >= 0.55 && finalScore < 0.70;
          const scoreClass = isHigh ? 'score-high' : isMed ? 'score-med' : 'score-low';

          return (
            <div
              key={cand.id}
              className={`candidate-card ${isSelected ? 'selected' : ''} ${rank === 1 ? 'top-rank' : ''}`}
              onClick={() => onSelectVessel(cand.id)}
            >
              {/* Card Header */}
              <div className="cand-header">
                <div className="cand-title-group">
                  <span className={`cand-rank-badge rank-${rank}`}>#{rank}</span>
                  <div>
                    <h5 className="cand-name">{cand.name}</h5>
                    <span className="cand-meta">
                      {cand.vessel_type} &bull; {cand.flag} &bull; {cand.speed_knots} kts
                    </span>
                  </div>
                </div>
                <div className={`cand-score-pill ${scoreClass}`}>
                  <span className="score-number">{scoreDisplay}</span>
                  <span className="score-denom">/ 100</span>
                </div>
              </div>

              {/* Factor breakdown chips */}
              {s && (
                <div className="cand-factor-chips">
                  <span className="factor-chip" title="Spatial Proximity to Origin Peak">
                    Spat: {(s.spatial_score * 100).toFixed(0)}%
                  </span>
                  <span className="factor-chip" title="Temporal Alignment with Release Window">
                    Temp: {(s.temporal_score * 100).toFixed(0)}%
                  </span>
                  <span className="factor-chip" title="Trajectory Alignment & Operational Speed">
                    Traj: {(s.trajectory_score * 100).toFixed(0)}%
                  </span>
                  <span className="factor-chip" title="Behavioral & Navigational Anomalies">
                    Behav: {(s.behavioral_score * 100).toFixed(0)}%
                  </span>
                  {s.counterfactual_score !== undefined && (
                    <span className="factor-chip chip-cf" title="Forward Counterfactual Footprint Match">
                      CF: {(s.counterfactual_score * 100).toFixed(0)}%
                    </span>
                  )}
                </div>
              )}

              {/* Action Buttons Row */}
              <div className="cand-actions-row">
                <button
                  className={`cand-btn btn-test-vessel ${isTesting ? 'loading' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onTestVessel(cand.id);
                  }}
                  disabled={isTesting}
                  title="Run forward counterfactual simulation and compare footprints"
                >
                  {isTesting ? '⏳ Simulating...' : '🧪 Test This Vessel'}
                </button>
                <button
                  className="cand-btn btn-why-vessel"
                  onClick={(e) => {
                    e.stopPropagation();
                    onWhyThisVessel(cand);
                  }}
                  title="View detailed factor breakdown and evidence synthesis"
                >
                  🔍 Why This Vessel?
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
