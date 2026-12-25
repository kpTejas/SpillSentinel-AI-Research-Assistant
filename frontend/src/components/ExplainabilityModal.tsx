import React from 'react';
import type { AISVesselCandidate } from '../types/case';

interface ExplainModalProps {
  candidate: AISVesselCandidate | null;
  onClose: () => void;
  onTestVessel: (vesselId: string) => void;
}

export const ExplainabilityModal: React.FC<ExplainModalProps> = ({
  candidate,
  onClose,
  onTestVessel,
}) => {
  if (!candidate) return null;

  const s = candidate.scores;
  const contribs = s?.factor_contributions || {};
  const details = s?.details || {};
  const traj = details.trajectory_analysis || {};
  const cf = candidate.counterfactual;

  const spatScore = s ? (s.spatial_score * 100).toFixed(1) : '—';
  const tempScore = s ? (s.temporal_score * 100).toFixed(1) : '—';
  const trajScore = s ? (s.trajectory_score * 100).toFixed(1) : '—';
  const behavScore = s ? (s.behavioral_score * 100).toFixed(1) : '—';
  const cfScore = s?.counterfactual_score !== undefined ? (s.counterfactual_score * 100).toFixed(1) : '—';
  const finalScore = candidate.final_score !== undefined ? candidate.final_score.toFixed(4) : (candidate.score || 0).toFixed(4);
  const finalScorePct = (Number(finalScore) * 100).toFixed(1);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="explain-modal-content" onClick={(e) => e.stopPropagation()}>
        {/* Modal Header */}
        <div className="modal-header">
          <div className="modal-title-group">
            <span className="modal-rank-pill">Rank #{candidate.final_rank || candidate.rank || 1}</span>
            <h3 className="modal-title">{candidate.name}</h3>
            <span className="modal-subtitle">
              {candidate.vessel_type} &bull; {candidate.flag} &bull; MMSI: {candidate.mmsi}
              {candidate.imo && ` &bull; IMO: ${candidate.imo}`}
            </span>
          </div>
          <button className="modal-close-btn" onClick={onClose} title="Close">
            &times;
          </button>
        </div>

        {/* Modal Body */}
        <div className="modal-body">
          {/* Top Score Banner */}
          <div className="modal-score-banner">
            <div className="score-badge-box">
              <span className="score-badge-label">Attribution Compatibility Score</span>
              <div className="score-badge-num">
                {finalScorePct} <span className="score-scale">/ 100</span>
              </div>
              <span className="score-raw">Normalized value: {finalScore}</span>
            </div>
            <div className="score-banner-desc">
              <p>
                Synthesized from <strong>5 independent investigative factors</strong> combining kinematic
                reachability, temporal correlation, trajectory orientation, operational anomalies, and forward
                Lagrangian counterfactual dispersion.
              </p>
            </div>
          </div>

          {/* Factor Breakdown Bars */}
          <div className="factor-breakdown-section">
            <h4 className="section-subtitle">Factor Score & Contribution Breakdown</h4>
            <div className="factor-bars-list">
              {/* Factor 1: Spatial */}
              <div className="factor-row">
                <div className="factor-info">
                  <span className="factor-name">Spatial Proximity (Weight: 24.5%)</span>
                  <span className="factor-val">{spatScore}% (+{contribs.spatial !== undefined ? contribs.spatial.toFixed(4) : '—'} pts)</span>
                </div>
                <div className="factor-bar-track">
                  <div className="factor-bar-fill" style={{ width: `${spatScore}%`, backgroundColor: '#38bdf8' }} />
                </div>
                <span className="factor-evidence-note">
                  Closest approach {details.min_distance_km !== undefined ? details.min_distance_km : '—'} km from origin probability peak
                </span>
              </div>

              {/* Factor 2: Temporal */}
              <div className="factor-row">
                <div className="factor-info">
                  <span className="factor-name">Temporal Alignment (Weight: 21.0%)</span>
                  <span className="factor-val">{tempScore}% (+{contribs.temporal !== undefined ? contribs.temporal.toFixed(4) : '—'} pts)</span>
                </div>
                <div className="factor-bar-track">
                  <div className="factor-bar-fill" style={{ width: `${tempScore}%`, backgroundColor: '#38bdf8' }} />
                </div>
                <span className="factor-evidence-note">
                  Offset of {details.time_delta_to_peak_hours !== undefined ? details.time_delta_to_peak_hours : '—'}h from backtracked release peak
                </span>
              </div>

              {/* Factor 3: Trajectory */}
              <div className="factor-row">
                <div className="factor-info">
                  <span className="factor-name">Trajectory Consistency (Weight: 14.0%)</span>
                  <span className="factor-val">{trajScore}% (+{contribs.trajectory !== undefined ? contribs.trajectory.toFixed(4) : '—'} pts)</span>
                </div>
                <div className="factor-bar-track">
                  <div className="factor-bar-fill" style={{ width: `${trajScore}%`, backgroundColor: '#38bdf8' }} />
                </div>
                <span className="factor-evidence-note">
                  Heading diff {traj.cog_diff_deg !== undefined ? `${traj.cog_diff_deg}°` : '—'} vs slick axis at {candidate.speed_knots} kts SOG
                </span>
              </div>

              {/* Factor 4: Behavioral */}
              <div className="factor-row">
                <div className="factor-info">
                  <span className="factor-name">Behavioral / Contextual (Weight: 10.5%)</span>
                  <span className="factor-val">{behavScore}% (+{contribs.behavioral !== undefined ? contribs.behavioral.toFixed(4) : '—'} pts)</span>
                </div>
                <div className="factor-bar-track">
                  <div className="factor-bar-fill" style={{ width: `${behavScore}%`, backgroundColor: '#f59e0b' }} />
                </div>
                <span className="factor-evidence-note">
                  {s?.anomaly_flags && s.anomaly_flags.length > 0
                    ? s.anomaly_flags.join('; ')
                    : 'Standard maritime navigation patterns observed'}
                </span>
              </div>

              {/* Factor 5: Counterfactual */}
              <div className="factor-row">
                <div className="factor-info">
                  <span className="factor-name">Counterfactual Compatibility (Weight: 30.0%)</span>
                  <span className="factor-val">{cfScore}% (+{contribs.counterfactual !== undefined ? contribs.counterfactual.toFixed(4) : '—'} pts)</span>
                </div>
                <div className="factor-bar-track">
                  <div className="factor-bar-fill" style={{ width: `${cfScore}%`, backgroundColor: '#06b6d4' }} />
                </div>
                <span className="factor-evidence-note">
                  Forward drift IoU {cf?.iou !== undefined ? (cf.iou * 100).toFixed(1) + '%' : '—'}, centroid separation {cf?.centroid_distance_km !== undefined ? cf.centroid_distance_km.toFixed(2) + ' km' : '—'}
                </span>
              </div>
            </div>
          </div>

          {/* Narrative Assessment */}
          <div className="investigative-synthesis-section">
            <h4 className="section-subtitle">Investigative Assessment</h4>
            <div className="synthesis-card">
              <pre className="synthesis-text">{candidate.explanation || 'Detailed synthesis generated from backend evidence.'}</pre>
            </div>
          </div>

          {/* Prototype Disclaimer */}
          <div className="modal-disclaimer">
            <strong>Investigative Disclaimer:</strong> Attribution Compatibility Scores and interpretation thresholds
            are relative prototype ranking metrics for decision support and triage. They do not constitute legal proof
            or judicial determination of vessel liability.
          </div>
        </div>

        {/* Modal Footer */}
        <div className="modal-footer">
          <button
            className="action-btn-test-cf"
            onClick={() => {
              onTestVessel(candidate.id);
              onClose();
            }}
          >
            🧪 Run / View Counterfactual on Map
          </button>
          <button className="action-btn-close" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
