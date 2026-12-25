import React from 'react';
import type { ForecastStage, ImpactAssessmentStage, ForecastHorizonResult } from '../types/case';

interface ForecastImpactPanelProps {
  forecast: ForecastStage | null;
  impact: ImpactAssessmentStage | null;
  selectedHorizon: number;
  onSelectHorizon: (horizon: number) => void;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

export const ForecastImpactPanel: React.FC<ForecastImpactPanelProps> = ({
  forecast,
  impact,
  selectedHorizon,
  onSelectHorizon,
  loading,
  error,
  onRefresh,
}) => {
  if (loading) {
    return (
      <div className="forecast-panel-loading">
        <div className="loading-spinner"></div>
        <p>Calculating 48-hour forward Lagrangian spread & MPA impact...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="forecast-panel-error">
        <div className="alert-error-banner">
          <strong>Forecast Error:</strong> {error}
        </div>
        <button className="btn-retry" onClick={onRefresh}>
          ↻ Retry Forecast
        </button>
      </div>
    );
  }

  if (!forecast || !forecast.horizons || forecast.horizons.length === 0) {
    return (
      <div className="forecast-panel-empty">
        <p>No forecast data calculated for this case.</p>
        <button className="btn-retry" onClick={onRefresh}>
          ⚡ Calculate Spill Spread Forecast
        </button>
      </div>
    );
  }

  const currentHorizonResult: ForecastHorizonResult | undefined = forecast.horizons.find(
    (h) => h.horizon_hours === selectedHorizon
  ) || forecast.horizons[0];

  const formatUtcTime = (isoString?: string) => {
    if (!isoString) return 'N/A';
    try {
      const d = new Date(isoString);
      return d.toUTCString().replace('GMT', 'UTC');
    } catch {
      return isoString;
    }
  };

  const isInsufficientCoverage =
    currentHorizonResult?.coverage_status === 'insufficient_environmental_coverage' ||
    currentHorizonResult?.estimated_area_km2 == null;

  const isPartiallyDegraded =
    currentHorizonResult?.coverage_status === 'partially_degraded';

  // Compile MPA rows for the selected horizon
  const mpaRows = (impact?.impacts || []).map((imp) => {
    const metric = imp.horizon_metrics?.find((m) => m.horizon_hours === selectedHorizon);
    const metricCoverage = metric?.coverage_status ?? currentHorizonResult?.coverage_status ?? 'valid';
    const isMetricUnavailable = metricCoverage === 'insufficient_environmental_coverage';

    return {
      id: imp.mpa_id,
      name: imp.mpa_name,
      designation: imp.mpa_designation,
      dataStatus: imp.data_status,
      totalAreaKm2: imp.mpa_total_area_km2,
      isUnavailable: isMetricUnavailable,
      overlapAreaKm2: metric?.intersection_area_km2 ?? 0,
      pctMpaOverlapped: metric?.pct_mpa_overlapped ?? 0,
      pctFootprintInMpa: metric?.pct_footprint_in_mpa ?? 0,
      overlapDetected: isMetricUnavailable ? false : (metric?.overlap_detected ?? false),
      earliestContactAcrossSimulation: imp.earliest_overlap_horizon_hours,
      statusReason: metric?.status_reason,
    };
  });

  const activeOverlapRowsAtHorizon = mpaRows.filter((r) => r.overlapDetected);
  const anyOverlapAtHorizon = activeOverlapRowsAtHorizon.length > 0;
  const totalOverlapAreaAtHorizon = activeOverlapRowsAtHorizon.reduce((sum, r) => sum + r.overlapAreaKm2, 0);

  return (
    <div className="forecast-impact-panel">
      {/* Header */}
      <div className="panel-header">
        <div>
          <h3 className="panel-title">Spill Spread Forecast & Marine Impact</h3>
          <span className="panel-subtitle">Forward Lagrangian Dispersion (0 to +48 Hours)</span>
        </div>
        <span className="badge badge-warning">Forward Forecast</span>
      </div>

      {/* Horizon Selector Scrubber */}
      <div className="horizon-selector-container">
        <span className="horizon-selector-label">Select Forecast Horizon:</span>
        <div className="horizon-pills-row">
          {[6, 12, 24, 48].map((h) => {
            const hRes = forecast.horizons.find((res) => res.horizon_hours === h);
            const status = hRes?.coverage_status ?? 'valid';
            const isInsufficient = status === 'insufficient_environmental_coverage';
            const isDegraded = status === 'partially_degraded';

            return (
              <button
                key={h}
                className={`horizon-pill-btn ${selectedHorizon === h ? 'active' : ''} ${
                  isInsufficient ? 'pill-insufficient' : isDegraded ? 'pill-degraded' : ''
                }`}
                onClick={() => onSelectHorizon(h)}
                title={
                  isInsufficient
                    ? `+${h}h: Insufficient Environmental Coverage (${hRes?.particles_in_grid ?? 0}/${hRes?.particle_count_total ?? 200} in-domain)`
                    : isDegraded
                    ? `+${h}h: Partially Degraded Coverage (${hRes?.particles_in_grid ?? 0}/${hRes?.particle_count_total ?? 200} in-domain)`
                    : `+${h}h: Calibrated Coverage`
                }
              >
                +{h} Hours
                {isInsufficient && <span className="pill-dot pill-dot-warning" />}
                {isDegraded && <span className="pill-dot pill-dot-amber" />}
              </button>
            );
          })}
        </div>
      </div>

      {/* Active Horizon Metrics Card */}
      {currentHorizonResult && (
        <div className={`forecast-metrics-card ${isInsufficientCoverage ? 'card-insufficient' : isPartiallyDegraded ? 'card-degraded' : ''}`}>
          <div className="metric-header-row">
            <span className="horizon-tag">+{currentHorizonResult.horizon_hours}H Horizon Projection</span>
            <span className="timestamp-tag">{formatUtcTime(currentHorizonResult.forecast_timestamp)}</span>
            {isInsufficientCoverage ? (
              <span className="badge-coverage badge-coverage-danger">Insufficient Coverage</span>
            ) : isPartiallyDegraded ? (
              <span className="badge-coverage badge-coverage-warning">Partially Degraded</span>
            ) : (
              <span className="badge-coverage badge-coverage-success">Calibrated Coverage</span>
            )}
          </div>

          {isInsufficientCoverage ? (
            <div className="insufficient-coverage-callout">
              <div className="callout-title">
                <span className="warning-icon">⚠</span>
                <strong>Simulation Particles Exited Calibrated Environmental Domain</strong>
              </div>
              <p className="callout-desc">
                {currentHorizonResult.status_reason ||
                  `Only ${currentHorizonResult.particles_in_grid} of ${currentHorizonResult.particle_count_total} simulation particles (${((currentHorizonResult.valid_particle_ratio ?? 0) * 100).toFixed(1)}%) remain within the hydrodynamic forcing grid. Reliable footprint geometry, surface area, and centroid displacement cannot be calculated.`}
              </p>
              <div className="metrics-four-grid mt-2">
                <div className="metric-box">
                  <span className="metric-box-lbl">Forecast Footprint</span>
                  <span className="metric-box-val text-slate">Unavailable</span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Estimated Area</span>
                  <span className="metric-box-val text-slate">Withheld</span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Particles In-Domain</span>
                  <span className="metric-box-val highlight-danger">
                    {currentHorizonResult.particles_in_grid} / {currentHorizonResult.particle_count_total} ({((currentHorizonResult.valid_particle_ratio ?? 0) * 100).toFixed(1)}%)
                  </span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Domain Boundary</span>
                  <span className="metric-box-val mono-small text-slate">Limit Exceeded</span>
                </div>
              </div>
            </div>
          ) : (
            <>
              <div className="metrics-four-grid">
                <div className="metric-box">
                  <span className="metric-box-lbl">Forecast Area</span>
                  <span className="metric-box-val highlight-amber">
                    {currentHorizonResult.estimated_area_km2 != null
                      ? `${currentHorizonResult.estimated_area_km2.toFixed(2)} km²`
                      : 'Unavailable'}
                  </span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Centroid Displacement</span>
                  <span className="metric-box-val">
                    {currentHorizonResult.centroid_displacement_km != null
                      ? `${currentHorizonResult.centroid_displacement_km.toFixed(2)} km`
                      : 'Unavailable'}
                  </span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Particles In-Domain</span>
                  <span className="metric-box-val">
                    {currentHorizonResult.particles_in_grid} / {currentHorizonResult.particle_count_total} (
                    {((currentHorizonResult.valid_particle_ratio ?? 1.0) * 100).toFixed(1)}%)
                  </span>
                </div>
                <div className="metric-box">
                  <span className="metric-box-lbl">Centroid [Lon, Lat]</span>
                  <span className="metric-box-val mono-small">
                    {currentHorizonResult.geographic_centroid
                      ? `${currentHorizonResult.geographic_centroid[0]}, ${currentHorizonResult.geographic_centroid[1]}`
                      : 'N/A'}
                  </span>
                </div>
              </div>

              {/* Explicit Boundary Limitation Warning */}
              {currentHorizonResult.grid_boundary_warning && (
                <div className="boundary-warning-banner">
                  <span className="warning-icon">⚠</span>
                  <div className="warning-content">
                    <strong>Environmental Domain Limitation:</strong> {currentHorizonResult.grid_boundary_warning}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* Marine Protected Area Impact Table */}
      <div className="impact-section">
        <div className="impact-header-row">
          <h4 className="section-title">Protected Area Overlap Assessment</h4>
          <span className="badge-demo-status" title="Boundaries are illustrative demonstration polygons">
            Demonstration Polygons
          </span>
        </div>

        {/* 1. Global Earliest Projected Contact Across All Horizons */}
        <div className="impact-summary-container">
          <div className="impact-summary-card">
            <span className="summary-lbl">EARLIEST CONTACT ACROSS ENTIRE SIMULATION</span>
            {impact?.earliest_contact_hours !== null && impact?.earliest_contact_hours !== undefined ? (
              <div className="summary-val highlight-coral">
                ⚡ First Projected Overlap Contact: <strong>+{impact.earliest_contact_hours} Hours</strong>
              </div>
            ) : (
              <div className="summary-val text-emerald">
                ✓ No spatial overlap projected with any protected area across valid horizons.
              </div>
            )}
          </div>

          {/* 2. Horizon-Specific Status */}
          <div className="impact-summary-card">
            <span className="summary-lbl">STATUS AT SELECTED HORIZON (+{selectedHorizon}H)</span>
            {isInsufficientCoverage ? (
              <div className="summary-val text-slate">
                ⚠ Forecast unavailable at +{selectedHorizon}h due to boundary departure. Overlap cannot be evaluated.
              </div>
            ) : anyOverlapAtHorizon ? (
              <div className="summary-val highlight-coral">
                🚨 Active Overlap: <strong>{totalOverlapAreaAtHorizon.toFixed(2)} km²</strong> across {activeOverlapRowsAtHorizon.length} area(s).
              </div>
            ) : (
              <div className="summary-val text-emerald">
                ✓ No spatial overlap detected with protected areas at +{selectedHorizon}h.
              </div>
            )}
          </div>
        </div>

        {/* Impact Table */}
        <div className="impact-table-wrapper">
          <table className="impact-table">
            <thead>
              <tr>
                <th>Protected Area</th>
                <th>Status</th>
                <th>MPA Area</th>
                <th>Overlap at +{selectedHorizon}h</th>
                <th>% MPA Overlap</th>
                <th>Earliest Contact (Simulation)</th>
              </tr>
            </thead>
            <tbody>
              {mpaRows.map((row) => (
                <tr
                  key={row.id}
                  className={
                    row.isUnavailable
                      ? 'row-unavailable'
                      : row.overlapDetected
                      ? 'row-overlap-active'
                      : 'row-overlap-none'
                  }
                >
                  <td>
                    <div className="mpa-name-cell">
                      <span className="mpa-name-bold">{row.name}</span>
                      <span className="mpa-designation-sub">{row.designation}</span>
                    </div>
                  </td>
                  <td>
                    <span className="badge-status-tag">{row.dataStatus}</span>
                  </td>
                  <td>{row.totalAreaKm2.toFixed(1)} km²</td>
                  <td>
                    {row.isUnavailable ? (
                      <span className="badge-metric-unavailable" title="Simulation particles exited domain">
                        Unavailable (Exited Domain)
                      </span>
                    ) : (
                      <strong className={row.overlapAreaKm2 > 0 ? 'text-coral' : 'text-slate'}>
                        {row.overlapAreaKm2.toFixed(2)} km²
                      </strong>
                    )}
                  </td>
                  <td>
                    {row.isUnavailable ? (
                      <span className="text-slate">N/A</span>
                    ) : (
                      <span className={row.pctMpaOverlapped > 0 ? 'text-coral' : 'text-slate'}>
                        {row.pctMpaOverlapped.toFixed(1)}%
                      </span>
                    )}
                  </td>
                  <td>
                    {row.earliestContactAcrossSimulation != null ? (
                      <span className="badge-earliest-horizon">+{row.earliestContactAcrossSimulation}h</span>
                    ) : (
                      <span className="text-slate">None</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {!isInsufficientCoverage && !anyOverlapAtHorizon && (
          <div className="no-overlap-horizon-note">
            ✓ No spatial overlap between the forecast spill footprint and protected areas at +{selectedHorizon}h.
          </div>
        )}
      </div>

      {/* Model Specifications & Scientific Lineage */}
      <div className="forecast-provenance-box">
        <div className="prov-title">Scientific Methodology & Validity Threshold Rationale</div>
        <div className="prov-details">
          <div><span>Forcing Source:</span> {forecast.provenance.forcing_source}</div>
          <div><span>Drift Physics:</span> Euler advection + 3% windage + stochastic turbulent diffusion (Dh = {forecast.provenance.turbulent_diffusion_dh_m2_s} m²/s)</div>
          <div><span>Particle Sampling:</span> {forecast.provenance.particle_count} particles seeded inside observed SAR polygon (Seed {forecast.provenance.random_seed})</div>
          <div><span>Validity Criteria:</span> Valid (≥50% in-domain), Degraded (10–50% in-domain), Insufficient Coverage (&lt;10% in-domain; geometry & area withheld)</div>
        </div>
        <div className="disclaimer-callout">
          <strong>Official Methodology Disclaimer:</strong> {impact?.disclaimer ||
            'Calculated values represent geometric spatial intersection between model-estimated footprints and MPA polygons. Geographic overlap indicates potential exposure risk and does not constitute confirmed physical or biological damage.'}
        </div>
      </div>
    </div>
  );
};
