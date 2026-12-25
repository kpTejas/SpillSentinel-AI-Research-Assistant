import React from 'react';
import type { CaseBundle, AISVesselCandidate } from '../types/case';

interface TimelinePanelProps {
  bundle: CaseBundle;
  selectedVessel: AISVesselCandidate | null;
  onSelectVessel: (vessel: AISVesselCandidate) => void;
}

export const TimelinePanel: React.FC<TimelinePanelProps> = ({
  bundle,
  selectedVessel,
  onSelectVessel,
}) => {
  const { detection, origin, candidates, provenance } = bundle;
  const acquisitionTime = detection?.sar_scene?.acquisition_time;
  const releaseWindow = origin?.release_time_window;
  const vessels = candidates?.vessels || [];

  // Helper to format ISO strings
  const formatTime = (iso?: string) => {
    if (!iso) return 'N/A';
    try {
      const d = new Date(iso);
      return d.toUTCString().replace('GMT', 'UTC');
    } catch {
      return iso;
    }
  };

  return (
    <div className="timeline-panel">
      <div className="panel-header">
        <h3>Chronological Investigation Timeline</h3>
        <span className="badge badge-info">Multi-Sensor Fusion</span>
      </div>

      <p className="timeline-subtitle">
        Chronology reconstructed from Sentinel-1 SAR acquisition backwards through Lagrangian drift to AIS vessel telemetry.
      </p>

      {/* Provenance Tags Grid */}
      <div className="provenance-grid">
        <div className="prov-item">
          <span className="prov-label">SAR Detection:</span>
          <span className="badge badge-provenance">{provenance?.detection || 'sample'} (Classical CV)</span>
        </div>
        <div className="prov-item">
          <span className="prov-label">Drift Engine:</span>
          <span className="badge badge-provenance">{provenance?.origin || 'simplified'} (Lagrangian Backtrack)</span>
        </div>
        <div className="prov-item">
          <span className="prov-label">AIS Telemetry:</span>
          <span className="badge badge-provenance">{provenance?.candidates || 'simulated'} (Spatial-Temporal Window)</span>
        </div>
        <div className="prov-item">
          <span className="prov-label">Counterfactual:</span>
          <span className="badge badge-provenance">{provenance?.counterfactual || 'computed'} (Forward Diffusion)</span>
        </div>
      </div>

      {/* Vertical Timeline Tree */}
      <div className="timeline-events">
        {/* Event 1: Inferred Release Window Start */}
        {releaseWindow?.start && (
          <div className="timeline-node">
            <div className="node-marker start-marker"></div>
            <div className="node-content">
              <div className="node-header">
                <span className="node-tag tag-origin">Release Window Opens</span>
                <span className="node-time">{formatTime(releaseWindow.start)}</span>
              </div>
              <p className="node-desc">
                Earliest estimated discharge window boundary determined by reverse Lagrangian drift simulation
                ({origin?.lookback_hours_simulated || 12}h lookback, {origin?.particles_simulated || 300} particles).
              </p>
            </div>
          </div>
        )}

        {/* Event 2: Inferred Peak Release */}
        {origin?.estimated_release_peak && (
          <div className="timeline-node">
            <div className="node-marker peak-marker"></div>
            <div className="node-content">
              <div className="node-header">
                <span className="node-tag tag-peak">Inferred Discharge Peak</span>
                <span className="node-time">{formatTime(origin.estimated_release_peak)}</span>
              </div>
              <p className="node-desc">
                Maximum probability density window for oil release based on environmental forcing (currents + windage).
              </p>
            </div>
          </div>
        )}

        {/* Candidate Vessels Intersections in chronological window */}
        <div className="timeline-group-header">
          <span>AIS Candidate Vessel Passages</span>
        </div>

        {vessels.map((v) => {
          const isSelected = selectedVessel?.id === v.id;
          const isRank1 = (v.final_rank ?? v.rank) === 1;
          const cf = v.counterfactual;
          const approachTime = cf?.release_time;

          return (
            <div
              key={v.id}
              className={`timeline-node candidate-node ${isSelected ? 'selected' : ''} ${isRank1 ? 'rank-1' : ''}`}
              onClick={() => onSelectVessel(v)}
            >
              <div className={`node-marker ${isRank1 ? 'rank1-marker' : 'vessel-marker'}`}></div>
              <div className="node-content">
                <div className="node-header">
                  <div className="vessel-title-row">
                    <span className="node-vessel-name">{v.name}</span>
                    <span className="node-vessel-type">{v.vessel_type} ({v.flag})</span>
                    {isRank1 && <span className="badge badge-rank1">Rank #1 Target</span>}
                  </div>
                  <span className="node-time">{formatTime(approachTime)}</span>
                </div>
                <div className="vessel-metrics-summary">
                  <span>Dist to Origin: <strong>{v.closest_distance_km?.toFixed(1) ?? 'N/A'} km</strong></span>
                  <span>SOG: <strong>{v.speed_knots?.toFixed(1) ?? 'N/A'} kn</strong></span>
                  <span>
                    Compatibility: <strong>
                      {v.final_score != null
                        ? `${(v.final_score * 100).toFixed(1)}/100`
                        : v.score != null
                        ? `${(v.score * 100).toFixed(1)}/100`
                        : 'N/A'}
                    </strong>
                  </span>
                </div>
              </div>
            </div>
          );
        })}

        {/* Event 4: Release Window Closes */}
        {releaseWindow?.end && (
          <div className="timeline-node">
            <div className="node-marker end-marker"></div>
            <div className="node-content">
              <div className="node-header">
                <span className="node-tag tag-origin">Release Window Closes</span>
                <span className="node-time">{formatTime(releaseWindow.end)}</span>
              </div>
              <p className="node-desc">
                Latest plausible discharge window boundary. Vessels transiting after this point could not have generated the observed slick.
              </p>
            </div>
          </div>
        )}

        {/* Event 5: SAR Satellite Observation */}
        {acquisitionTime && (
          <div className="timeline-node">
            <div className="node-marker obs-marker"></div>
            <div className="node-content">
              <div className="node-header">
                <span className="node-tag tag-detection">SAR Satellite Acquisition</span>
                <span className="node-time">{formatTime(acquisitionTime)}</span>
              </div>
              <p className="node-desc">
                <strong>{detection?.sar_scene?.satellite || 'Sentinel-1'}</strong> ({detection?.sar_scene?.sensor_mode || 'IW'})
                detected oil slick of {detection?.characterization?.area_km2?.toFixed(2) ?? 'N/A'} km²
                (confidence: {((detection?.confidence || 0) * 100).toFixed(1)}%).
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
