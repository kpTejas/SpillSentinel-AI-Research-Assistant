import React, { useEffect, useState, useCallback } from 'react';
import type {
  CaseIndexItem,
  CaseBundle,
  AISVesselCandidate,
  CandidateComparison,
  ForecastStage,
  ImpactAssessmentStage,
} from './types/case';
import { CasePicker } from './components/CasePicker';
import { MapView, type LayerVisibility } from './components/MapView';
import { InvestigationStepper } from './components/InvestigationStepper';
import { CandidatePanel } from './components/CandidatePanel';
import { TimelinePanel } from './components/TimelinePanel';
import { ForecastImpactPanel } from './components/ForecastImpactPanel';
import { VesselComparisonCard } from './components/VesselComparisonCard';
import { ExplainabilityModal } from './components/ExplainabilityModal';
import './App.css';

const API_BASE = '/api';

export const App: React.FC = () => {
  // Case & Data State
  const [cases, setCases] = useState<CaseIndexItem[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [bundle, setBundle] = useState<CaseBundle | null>(null);

  // Loading & Execution State
  const [loadingCases, setLoadingCases] = useState<boolean>(true);
  const [loadingBundle, setLoadingBundle] = useState<boolean>(false);
  const [isInvestigating, setIsInvestigating] = useState<boolean>(false);
  const [activeStep, setActiveStep] = useState<number>(6);

  // Investigation & Candidate State
  const [selectedVessel, setSelectedVessel] = useState<AISVesselCandidate | null>(null);
  const [activeComparison, setActiveComparison] = useState<CandidateComparison | null>(null);
  const [testingVesselId, setTestingVesselId] = useState<string | null>(null);
  const [modalCandidate, setModalCandidate] = useState<AISVesselCandidate | null>(null);

  // Phase 1 & 2: Forecast & MPA Impact State
  const [forecast, setForecast] = useState<ForecastStage | null>(null);
  const [impact, setImpact] = useState<ImpactAssessmentStage | null>(null);
  const [selectedHorizon, setSelectedHorizon] = useState<number>(6);
  const [loadingForecast, setLoadingForecast] = useState<boolean>(false);
  const [forecastError, setForecastError] = useState<string | null>(null);

  // UI Tabs & Layer State
  const [sidebarTab, setSidebarTab] = useState<'candidates' | 'timeline' | 'characterization' | 'forecast_impact'>('candidates');
  const [sidebarExpanded, setSidebarExpanded] = useState<boolean>(false);
  const [layers, setLayers] = useState<LayerVisibility>({
    observed: true,
    heatmap: true,
    ais: true,
    counterfactual: true,
    forecast: true,
    mpas: true,
  });

  // Notifications & Errors
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Fetch Forecast and MPA Impact data
  const fetchForecastAndImpact = useCallback((caseId: string) => {
    if (!caseId) return;
    setLoadingForecast(true);
    setForecastError(null);

    Promise.all([
      fetch(`${API_BASE}/cases/${caseId}/forecast`).then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch forecast`);
        return res.json();
      }),
      fetch(`${API_BASE}/cases/${caseId}/impact`).then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch MPA impact`);
        return res.json();
      }),
    ])
      .then(([forecastData, impactData]: [ForecastStage, ImpactAssessmentStage]) => {
        setForecast(forecastData);
        setImpact(impactData);
      })
      .catch((err) => {
        console.error('Error fetching forecast/impact:', err);
        setForecastError(err.message);
      })
      .finally(() => setLoadingForecast(false));
  }, []);

  // 1. Fetch available cases on mount
  useEffect(() => {
    fetch(`${API_BASE}/cases`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch cases`);
        return res.json();
      })
      .then((data: CaseIndexItem[]) => {
        setCases(data);
        if (data.length > 0) {
          setSelectedCaseId(data[0].id);
        }
      })
      .catch((err) => {
        console.error('Error fetching cases:', err);
        setError(`Failed to connect to backend: ${err.message}. Ensure backend is running on http://127.0.0.1:8000`);
      })
      .finally(() => setLoadingCases(false));
  }, []);

  // 2. Fetch full case bundle & forecast when selectedCaseId changes
  useEffect(() => {
    if (!selectedCaseId) return;

    setBundle(null);
    setSelectedVessel(null);
    setActiveComparison(null);
    setTestingVesselId(null);
    setModalCandidate(null);
    setForecast(null);
    setImpact(null);
    setLoadingBundle(true);
    setNotice(null);
    setError(null);

    fetch(`${API_BASE}/cases/${selectedCaseId}`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch case bundle`);
        return res.json();
      })
      .then((data: CaseBundle) => {
        setBundle(data);
        setActiveStep(6);

        if (data.candidates?.vessels && data.candidates.vessels.length > 0) {
          const topVessel = data.candidates.vessels[0];
          setSelectedVessel(topVessel);
          if (topVessel.counterfactual) {
            setActiveComparison(topVessel.counterfactual);
          }
        }
      })
      .catch((err) => {
        console.error('Error fetching bundle:', err);
        setError(`Failed to load case bundle: ${err.message}`);
      })
      .finally(() => setLoadingBundle(false));

    // Fetch forward forecast and MPA impact concurrently
    fetchForecastAndImpact(selectedCaseId);
  }, [selectedCaseId, fetchForecastAndImpact]);

  // 3. Primary CTA: "INVESTIGATE SPILL" One-Click Workflow
  const handleInvestigateSpill = async () => {
    if (!selectedCaseId) return;

    setIsInvestigating(true);
    setNotice('Initiating automated multi-sensor investigation pipeline...');
    setError(null);

    try {
      setActiveStep(1);
      await new Promise((r) => setTimeout(r, 400));
      setActiveStep(2);
      await new Promise((r) => setTimeout(r, 400));
      setActiveStep(3);

      const res = await fetch(`${API_BASE}/cases/${selectedCaseId}/run-detection`, {
        method: 'POST',
      });

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || `HTTP ${res.status}`);
      }

      const updated: CaseBundle = await res.json();

      setActiveStep(4);
      await new Promise((r) => setTimeout(r, 400));
      setActiveStep(5);
      await new Promise((r) => setTimeout(r, 400));
      setActiveStep(6);

      setBundle(updated);

      if (updated.candidates?.vessels && updated.candidates.vessels.length > 0) {
        const topVessel = updated.candidates.vessels[0];
        setSelectedVessel(topVessel);
        if (topVessel.counterfactual) {
          setActiveComparison(topVessel.counterfactual);
        }
      }

      // Refresh forecast and impact following detection run
      fetchForecastAndImpact(selectedCaseId);

      setNotice(
        `✓ Investigation complete: Rank #1 suspect identified as ${
          updated.candidates.vessels[0]?.name || 'N/A'
        } with ${
          updated.candidates.vessels[0]?.final_score
            ? (updated.candidates.vessels[0].final_score * 100).toFixed(1)
            : '0'
        }/100 Attribution Compatibility Score.`
      );
      setTimeout(() => setNotice(null), 6000);
    } catch (err: any) {
      console.error('Investigation failed:', err);
      setError(`Investigation pipeline failed: ${err.message}`);
    } finally {
      setIsInvestigating(false);
    }
  };

  // 4. Test candidate vessel (Counterfactual forward simulation)
  const handleTestVessel = async (vesselId: string) => {
    if (!selectedCaseId) return;

    setTestingVesselId(vesselId);
    setNotice(`Running forward Lagrangian counterfactual drift for vessel ${vesselId}...`);

    try {
      const res = await fetch(`${API_BASE}/cases/${selectedCaseId}/test-vessel/${vesselId}`, {
        method: 'POST',
      });

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || `HTTP ${res.status}`);
      }

      const comp: CandidateComparison = await res.json();
      setActiveComparison(comp);

      if (bundle?.candidates?.vessels) {
        const targetVessel = bundle.candidates.vessels.find((v) => v.id === vesselId);
        if (targetVessel) {
          setSelectedVessel({ ...targetVessel, counterfactual: comp });
        }
      }

      setLayers((prev) => ({ ...prev, counterfactual: true }));

      setNotice(
        `✓ Counterfactual test complete for ${comp.vessel_name || vesselId}: IoU ${(
          (comp.iou || 0) * 100
        ).toFixed(1)}%, spatial separation ${comp.centroid_distance_km?.toFixed(2)} km.`
      );
      setTimeout(() => setNotice(null), 5000);
    } catch (err: any) {
      console.error('Counterfactual simulation failed:', err);
      setError(`Failed to test vessel: ${err.message}`);
    } finally {
      setTestingVesselId(null);
    }
  };

  // 5. Select Vessel Handler
  const handleSelectVessel = useCallback(
    (vesselOrId: AISVesselCandidate | string) => {
      if (!bundle?.candidates?.vessels) return;

      const vesselId = typeof vesselOrId === 'string' ? vesselOrId : vesselOrId.id;
      const vessel = bundle.candidates.vessels.find((v) => v.id === vesselId);
      if (vessel) {
        setSelectedVessel(vessel);
        if (vessel.counterfactual) {
          setActiveComparison(vessel.counterfactual);
        }
      }
    },
    [bundle]
  );

  // 6. Open Explainability Modal
  const handleOpenExplainability = (vesselOrId: AISVesselCandidate | string) => {
    if (!bundle?.candidates?.vessels) return;

    let cand: AISVesselCandidate | undefined;
    if (typeof vesselOrId === 'string') {
      cand = bundle.candidates.vessels.find((v) => v.id === vesselOrId);
    } else {
      cand = vesselOrId;
    }

    if (cand) {
      setModalCandidate(cand);
    }
  };

  // 7. Toggle Map Layers
  const handleToggleLayer = (layerKey: keyof LayerVisibility) => {
    setLayers((prev) => ({
      ...prev,
      [layerKey]: !prev[layerKey],
    }));
  };

  const topVessel = bundle?.candidates?.vessels?.[0];
  const char = bundle?.detection?.characterization;
  const sar = bundle?.detection?.sar_scene;

  return (
    <div className="app-layout">
      {/* Top Main Navigation & Command Header */}
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-icon">🛡️</div>
          <div>
            <h1 className="brand-title">SpillSentinel</h1>
            <span className="brand-subtitle">
              Maritime Oil-Spill Attribution & Spread Forecasting &bull; SIH26143
            </span>
          </div>
        </div>

        {/* Case Selector and Actions */}
        <div className="header-controls">
          <CasePicker
            cases={cases}
            selectedCaseId={selectedCaseId}
            onSelectCase={(id) => setSelectedCaseId(id)}
            loading={loadingCases}
          />

          <button
            className={`investigate-cta-btn ${isInvestigating ? 'loading' : ''}`}
            onClick={handleInvestigateSpill}
            disabled={isInvestigating || loadingBundle || !selectedCaseId}
            title="Execute end-to-end investigation pipeline"
          >
            {isInvestigating ? '⏳ Investigating Spill...' : '⚡ INVESTIGATE SPILL'}
          </button>

          <div className="header-status">
            <span className="status-badge live">● System Ready</span>
          </div>
        </div>
      </header>

      {/* Investigation Pipeline Stepper */}
      <InvestigationStepper
        bundle={bundle}
        activeStep={activeStep}
        isInvestigating={isInvestigating}
      />

      {/* Notifications & Error Alerts */}
      {error && <div className="system-alert alert-error">{error}</div>}
      {notice && <div className="system-alert alert-notice">{notice}</div>}

      {/* Primary Attribution Summary Banner */}
      {topVessel && (
        <div className="top-attribution-banner">
          <div className="attribution-left">
            <span className="attribution-rank-tag">RANK #1 ATTRIBUTION TARGET</span>
            <h2 className="attribution-vessel-name">{topVessel.name}</h2>
            <div className="attribution-vessel-meta">
              <span>Type: <strong>{topVessel.vessel_type}</strong></span>
              <span>Flag: <strong>{topVessel.flag}</strong></span>
              <span>MMSI: <strong>{topVessel.mmsi}</strong></span>
              <span>SOG: <strong>{topVessel.speed_knots} kn</strong></span>
            </div>
            <p className="attribution-summary-text">
              Highest attribution compatibility based on combined hydrodynamic drift, AIS telemetry,
              and forward counterfactual footprint matching.
            </p>
          </div>

          <div className="attribution-score-card">
            <span className="score-header-label">Attribution Compatibility Score</span>
            <div className="score-main-display">
              <span className="score-val-big">
                {topVessel.final_score !== undefined
                  ? (topVessel.final_score * 100).toFixed(1)
                  : ((topVessel.score || 0) * 100).toFixed(1)}
              </span>
              <span className="score-denom-big">/ 100</span>
            </div>
            <div className="score-quick-metrics">
              <span>Dist: <strong>{topVessel.closest_distance_km?.toFixed(1) ?? 'N/A'} km</strong></span>
              <span>IoU: <strong>{topVessel.counterfactual?.iou ? (topVessel.counterfactual.iou * 100).toFixed(1) + '%' : 'N/A'}</strong></span>
            </div>
          </div>

          <div className="attribution-actions">
            <button
              className="banner-btn btn-test-top"
              onClick={() => handleTestVessel(topVessel.id)}
              disabled={testingVesselId === topVessel.id}
            >
              {testingVesselId === topVessel.id ? '⏳ Simulating...' : '🧪 Test Counterfactual'}
            </button>
            <button
              className="banner-btn btn-why-top"
              onClick={() => handleOpenExplainability(topVessel)}
            >
              🔍 Why This Vessel?
            </button>
          </div>
        </div>
      )}

      {/* Main Workspace: Left Sidebar + Center GIS Map */}
      <div className="app-body">
        {/* Left Sidebar */}
        <aside className={`sidebar ${sidebarExpanded ? 'expanded' : ''}`}>
          {/* Navigation Tabs */}
          <div className="sidebar-tab-nav">
            <button
              className={`sidebar-tab-btn ${sidebarTab === 'candidates' ? 'active' : ''}`}
              onClick={() => setSidebarTab('candidates')}
            >
              Candidates ({bundle?.candidates?.vessels?.length || 0})
            </button>
            <button
              className={`sidebar-tab-btn ${sidebarTab === 'forecast_impact' ? 'active' : ''}`}
              onClick={() => setSidebarTab('forecast_impact')}
            >
              Forecast & Impact
            </button>
            <button
              className={`sidebar-tab-btn ${sidebarTab === 'timeline' ? 'active' : ''}`}
              onClick={() => setSidebarTab('timeline')}
            >
              Timeline
            </button>
            <button
              className={`sidebar-tab-btn ${sidebarTab === 'characterization' ? 'active' : ''}`}
              onClick={() => setSidebarTab('characterization')}
            >
              Slick Analysis
            </button>
            <button
              type="button"
              className={`sidebar-expand-btn ${sidebarExpanded ? 'expanded' : ''}`}
              onClick={() => setSidebarExpanded((prev) => !prev)}
              title={sidebarExpanded ? 'Collapse side panel' : 'Expand side panel'}
              aria-label={sidebarExpanded ? 'Collapse side panel' : 'Expand side panel'}
              aria-expanded={sidebarExpanded}
            >
              {sidebarExpanded ? '«' : '»'}
            </button>
          </div>

          {/* TAB 1: Candidates & Attribution */}
          {sidebarTab === 'candidates' && bundle && (
            <CandidatePanel
              candidates={bundle.candidates.vessels}
              selectedVesselId={selectedVessel?.id || null}
              testingVesselId={testingVesselId}
              onSelectVessel={(id) => handleSelectVessel(id)}
              onTestVessel={(id) => handleTestVessel(id)}
              onWhyThisVessel={(cand) => handleOpenExplainability(cand)}
            />
          )}

          {/* TAB 2: Phase 1 & 2 Forecast & Marine Protected Area Impact */}
          {sidebarTab === 'forecast_impact' && (
            <ForecastImpactPanel
              forecast={forecast}
              impact={impact}
              selectedHorizon={selectedHorizon}
              onSelectHorizon={setSelectedHorizon}
              loading={loadingForecast}
              error={forecastError}
              onRefresh={() => selectedCaseId && fetchForecastAndImpact(selectedCaseId)}
            />
          )}

          {/* TAB 3: Investigation Timeline & Provenance */}
          {sidebarTab === 'timeline' && bundle && (
            <TimelinePanel
              bundle={bundle}
              selectedVessel={selectedVessel}
              onSelectVessel={(v) => handleSelectVessel(v)}
            />
          )}

          {/* TAB 4: Spill Characterization & SAR Metadata */}
          {sidebarTab === 'characterization' && bundle && (
            <div className="characterization-panel">
              <div className="panel-header">
                <h3>Observed Slick Characterization</h3>
                <span className="badge badge-danger">SAR Geometry</span>
              </div>

              <div className="char-metric-group">
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Surface Area</span>
                  <span className="char-metric-val highlight">{char?.area_km2?.toFixed(2) ?? 'N/A'} km²</span>
                </div>
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Perimeter</span>
                  <span className="char-metric-val">{char?.perimeter_km?.toFixed(2) ?? 'N/A'} km</span>
                </div>
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Major Axis Length</span>
                  <span className="char-metric-val">{char?.major_axis_length_km?.toFixed(2) ?? 'N/A'} km</span>
                </div>
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Minor Axis Length</span>
                  <span className="char-metric-val">{char?.minor_axis_length_km?.toFixed(2) ?? 'N/A'} km</span>
                </div>
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Elongation Ratio</span>
                  <span className="char-metric-val">{char?.elongation_ratio?.toFixed(2) ?? 'N/A'}x</span>
                </div>
                <div className="char-metric-box">
                  <span className="char-metric-lbl">Orientation Angle</span>
                  <span className="char-metric-val">{char?.orientation_deg?.toFixed(0) ?? 'N/A'}°</span>
                </div>
              </div>

              <div className="char-detail-section">
                <h4 className="section-title">Estimated Thickness & Volume</h4>
                <div className="char-volume-card">
                  <div className="volume-row">
                    <span>Thickness Classification:</span>
                    <span className={`thickness-badge thickness-${char?.estimated_thickness_class || 'moderate'}`}>
                      {(char?.estimated_thickness_class || 'MODERATE').toUpperCase()}
                    </span>
                  </div>
                  <div className="volume-row">
                    <span>Estimated Volume Range:</span>
                    <strong>
                      {char?.estimated_volume_range_m3?.min ?? 0} – {char?.estimated_volume_range_m3?.max ?? 0} m³
                    </strong>
                  </div>
                  <p className="volume-note">
                    Empirical Bonn Agreement heuristic based on SAR slick backscatter suppression and surface geometry.
                  </p>
                </div>
              </div>

              <div className="char-detail-section">
                <h4 className="section-title">SAR Acquisition Parameters</h4>
                <div className="sar-info-card">
                  <div className="info-line"><span>Satellite:</span> <strong>{sar?.satellite}</strong></div>
                  <div className="info-line"><span>Sensor Mode:</span> <strong>{sar?.sensor_mode}</strong></div>
                  <div className="info-line"><span>Acquisition Time:</span> <strong>{sar?.acquisition_time}</strong></div>
                  <div className="info-line"><span>Scene ID:</span> <span className="mono">{sar?.scene_id}</span></div>
                  <div className="info-line"><span>Resolution:</span> <strong>{sar?.resolution_m}m</strong></div>
                  <div className="info-line">
                    <span>Detection Confidence:</span>{' '}
                    <strong className="text-success">{((bundle.detection.confidence || 0) * 100).toFixed(1)}%</strong>
                  </div>
                </div>
              </div>
            </div>
          )}
        </aside>

        {/* Right Area: Interactive GIS Leaflet Map & Floating Cards */}
        <main className="map-view-section">
          {loadingBundle && (
            <div className="map-overlay-loading">
              <div className="loading-spinner"></div>
              <span>Loading maritime case intelligence...</span>
            </div>
          )}

          {/* Floating Vessel Comparison Card */}
          {activeComparison && (
            <VesselComparisonCard
              comparison={activeComparison}
              observedAreaKm2={char?.area_km2 || 0}
              onClose={() => setActiveComparison(null)}
              onWhyThisVessel={(id) => handleOpenExplainability(id)}
            />
          )}

          {/* Map Component */}
          <MapView
            detection={bundle ? bundle.detection : null}
            origin={bundle ? bundle.origin : null}
            candidates={bundle ? bundle.candidates : null}
            selectedVessel={selectedVessel}
            activeComparison={activeComparison}
            onSelectVessel={(v) => handleSelectVessel(v)}
            caseId={selectedCaseId}
            layers={layers}
            onToggleLayer={handleToggleLayer}
            forecast={forecast}
            impact={impact}
            selectedHorizon={selectedHorizon}
          />
        </main>
      </div>

      {/* Explainability / Evidence Fusion Modal */}
      {modalCandidate && (
        <ExplainabilityModal
          candidate={modalCandidate}
          onClose={() => setModalCandidate(null)}
          onTestVessel={(id) => handleTestVessel(id)}
        />
      )}
    </div>
  );
};

export default App;
