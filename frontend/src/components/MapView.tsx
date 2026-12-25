import React, { useEffect, useMemo } from 'react';
import { MapContainer, TileLayer, useMap } from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type {
  DetectionStage,
  OriginStage,
  CandidatesStage,
  AISVesselCandidate,
  CandidateComparison,
  ForecastStage,
  ImpactAssessmentStage,
} from '../types/case';

export interface LayerVisibility {
  observed: boolean;
  heatmap: boolean;
  ais: boolean;
  counterfactual: boolean;
  forecast: boolean;
  mpas: boolean;
}

interface MapViewProps {
  detection: DetectionStage | null;
  origin: OriginStage | null;
  candidates: CandidatesStage | null;
  selectedVessel: AISVesselCandidate | null;
  activeComparison: CandidateComparison | null;
  onSelectVessel: (vessel: AISVesselCandidate) => void;
  caseId: string | null;
  layers: LayerVisibility;
  onToggleLayer: (layerKey: keyof LayerVisibility) => void;
  forecast?: ForecastStage | null;
  impact?: ImpactAssessmentStage | null;
  selectedHorizon?: number;
}

// 1. Observed Spill Polygon + Centroid Marker
function SpillPolygonLayer({
  spillPolygon,
  sarScene,
  confidence,
  characterization,
  show,
  caseId,
}: {
  spillPolygon: any;
  sarScene: any;
  confidence: number;
  characterization?: any;
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !spillPolygon || !spillPolygon.geometry) return;

    const group = L.featureGroup();

    // Polygon
    const polyLayer = L.geoJSON(spillPolygon, {
      style: {
        color: '#ef4444',
        weight: 2.5,
        opacity: 0.95,
        fillColor: '#b91c1c',
        fillOpacity: 0.5,
      },
      onEachFeature: (_feature, l) => {
        l.bindPopup(`
          <div class="map-popup-card">
            <div class="popup-title text-danger">Observed Oil Slick (SAR)</div>
            <div class="popup-row"><span>Area:</span> <strong>${characterization?.area_km2?.toFixed(2) ?? 'N/A'} km²</strong></div>
            <div class="popup-row"><span>Confidence:</span> <strong>${(confidence * 100).toFixed(1)}%</strong></div>
            <div class="popup-row"><span>Major Axis:</span> <strong>${characterization?.major_axis_length_km?.toFixed(2) ?? 'N/A'} km</strong></div>
            <div class="popup-row"><span>Orientation:</span> <strong>${characterization?.orientation_deg?.toFixed(0) ?? 'N/A'}°</strong></div>
            <div class="popup-row"><span>Sensor:</span> <strong>${sarScene?.satellite || 'Sentinel-1'} (${sarScene?.sensor_mode || 'IW'})</strong></div>
            <div class="popup-row"><span>Acquired:</span> <strong>${sarScene?.acquisition_time || 'N/A'}</strong></div>
          </div>
        `);
      },
    });
    group.addLayer(polyLayer);

    // Centroid marker if available
    if (characterization?.centroid && Array.isArray(characterization.centroid)) {
      const [lon, lat] = characterization.centroid;
      const centroidMarker = L.circleMarker([lat, lon], {
        radius: 6,
        fillColor: '#ef4444',
        color: '#ffffff',
        weight: 2,
        fillOpacity: 0.9,
      });
      centroidMarker.bindTooltip('Observed Centroid', { permanent: false, direction: 'top' });
      group.addLayer(centroidMarker);
    }

    group.addTo(map);

    return () => {
      if (map && map.hasLayer(group)) {
        map.removeLayer(group);
      }
    };
  }, [map, spillPolygon, sarScene, confidence, characterization, show, caseId]);

  return null;
}

// 2. Probabilistic Origin Heatmap
function OriginHeatmapLayer({
  heatmapData,
  show,
  caseId,
}: {
  heatmapData: any;
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !heatmapData || !heatmapData.features || heatmapData.features.length === 0) {
      return;
    }

    const layer = L.geoJSON(heatmapData, {
      pointToLayer: (feature, latlng) => {
        const w = feature.properties?.weight ?? 0.5;
        const fillColor = w > 0.75 ? '#dc2626' : w > 0.45 ? '#ea580c' : '#facc15';
        const radius = 4 + w * 8;
        return L.circleMarker(latlng, {
          radius: radius,
          fillColor: fillColor,
          color: '#ffffff',
          weight: 0.8,
          opacity: 0.85,
          fillOpacity: 0.25 + w * 0.55,
        });
      },
      onEachFeature: (feature, l) => {
        const w = ((feature.properties?.weight ?? 0) * 100).toFixed(1);
        const peak = feature.properties?.lookback_peak_hours;
        l.bindPopup(`
          <div class="map-popup-card">
            <div class="popup-title text-warning">Probabilistic Origin Cell</div>
            <div class="popup-row"><span>Probability Density:</span> <strong>${w}%</strong></div>
            ${peak ? `<div class="popup-row"><span>Drift Lookback:</span> <strong>~${peak}h prior</strong></div>` : ''}
            <div class="popup-sub">Reverse Lagrangian particle dispersion</div>
          </div>
        `);
      },
    });

    layer.addTo(map);

    return () => {
      if (map && map.hasLayer(layer)) {
        map.removeLayer(layer);
      }
    };
  }, [map, heatmapData, show, caseId]);

  return null;
}

// 3. AIS Candidate Tracks & Positions
function AISTracksLayer({
  vessels,
  selectedVessel,
  onSelectVessel,
  show,
  caseId,
}: {
  vessels: AISVesselCandidate[];
  selectedVessel: AISVesselCandidate | null;
  onSelectVessel: (vessel: AISVesselCandidate) => void;
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !vessels || vessels.length === 0) return;

    const group = L.featureGroup();
    const trackColors = ['#38bdf8', '#818cf8', '#a78bfa', '#34d399', '#fbbf24', '#f472b6', '#94a3b8', '#60a5fa'];

    vessels.forEach((vessel, idx) => {
      const isSelected = selectedVessel?.id === vessel.id;
      const isRank1 = (vessel.final_rank ?? vessel.rank) === 1;
      const baseColor = isRank1 ? '#f59e0b' : trackColors[idx % trackColors.length];
      const strokeColor = isSelected ? '#ffffff' : baseColor;
      const weight = isSelected ? 4 : isRank1 ? 3 : 2;
      const opacity = isSelected ? 1.0 : isRank1 ? 0.9 : 0.65;

      if (vessel.track && vessel.track.geometry) {
        const trackLayer = L.geoJSON(vessel.track, {
          style: {
            color: strokeColor,
            weight: weight,
            opacity: opacity,
            dashArray: isSelected ? undefined : '5, 5',
          },
        });

        trackLayer.on('click', () => {
          onSelectVessel(vessel);
        });

        group.addLayer(trackLayer);
      }

      const relPos = vessel.counterfactual?.release_position;
      if (relPos && Array.isArray(relPos) && relPos.length === 2) {
        const [lon, lat] = relPos;
        const marker = L.circleMarker([lat, lon], {
          radius: isSelected ? 8 : isRank1 ? 7 : 5,
          fillColor: baseColor,
          color: isSelected ? '#ffffff' : '#0f172a',
          weight: isSelected ? 3 : 2,
          fillOpacity: 0.95,
        });

        marker.bindPopup(`
          <div class="map-popup-card">
            <div class="popup-title text-info">${vessel.name}</div>
            <div class="popup-row"><span>MMSI:</span> <strong>${vessel.mmsi}</strong></div>
            <div class="popup-row"><span>Type / Flag:</span> <strong>${vessel.vessel_type} (${vessel.flag})</strong></div>
            <div class="popup-row"><span>SOG:</span> <strong>${vessel.speed_knots?.toFixed(1) ?? 'N/A'} kn</strong></div>
            <div class="popup-row"><span>Dist to Origin:</span> <strong>${vessel.closest_distance_km?.toFixed(2) ?? 'N/A'} km</strong></div>
            <div class="popup-row"><span>Compatibility:</span> <strong>${
              vessel.final_score != null ? `${(vessel.final_score * 100).toFixed(1)}/100` : 'N/A'
            }</strong></div>
            <div class="popup-sub">Rank #${vessel.final_rank ?? vessel.rank ?? 'N/A'} candidate</div>
          </div>
        `);

        marker.on('click', () => {
          onSelectVessel(vessel);
        });

        group.addLayer(marker);
      }
    });

    group.addTo(map);

    return () => {
      if (map && map.hasLayer(group)) {
        map.removeLayer(group);
      }
    };
  }, [map, vessels, selectedVessel, onSelectVessel, show, caseId]);

  return null;
}

// 4. Counterfactual Predicted Spill Footprint
function CounterfactualFootprintLayer({
  comparison,
  observedCentroid,
  show,
  caseId,
}: {
  comparison: CandidateComparison | null;
  observedCentroid?: [number, number];
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !comparison || !comparison.predicted_polygon) return;

    const group = L.featureGroup();

    const cfLayer = L.geoJSON(comparison.predicted_polygon, {
      style: {
        color: '#06b6d4',
        weight: 2.5,
        dashArray: '6, 4',
        opacity: 0.95,
        fillColor: '#0891b2',
        fillOpacity: 0.45,
      },
      onEachFeature: (_feature, l) => {
        l.bindPopup(`
          <div class="map-popup-card">
            <div class="popup-title text-cyan">Counterfactual Predicted Footprint</div>
            <div class="popup-row"><span>Candidate:</span> <strong>${comparison.vessel_name || comparison.candidate_id}</strong></div>
            <div class="popup-row"><span>Predicted Area:</span> <strong>${comparison.predicted_area_km2?.toFixed(2) ?? 'N/A'} km²</strong></div>
            <div class="popup-row"><span>Spatial Error:</span> <strong>${comparison.spatial_error_km?.toFixed(2) ?? 'N/A'} km</strong></div>
            <div class="popup-row"><span>IoU Overlap:</span> <strong>${comparison.iou ? (comparison.iou * 100).toFixed(1) + '%' : '0.0%'}</strong></div>
            <div class="popup-row"><span>Footprint Compatibility:</span> <strong>${
              comparison.compatibility_score != null ? `${(comparison.compatibility_score * 100).toFixed(1)}/100` : 'N/A'
            }</strong></div>
            <div class="popup-sub">Forward drift with 3% windage + current advection + turbulent diffusion</div>
          </div>
        `);
      },
    });
    group.addLayer(cfLayer);

    if (
      comparison.predicted_centroid &&
      observedCentroid &&
      Array.isArray(comparison.predicted_centroid) &&
      Array.isArray(observedCentroid)
    ) {
      const [predLon, predLat] = comparison.predicted_centroid;
      const [obsLon, obsLat] = observedCentroid;

      const line = L.polyline(
        [
          [predLat, predLon],
          [obsLat, obsLon],
        ],
        {
          color: '#38bdf8',
          weight: 1.5,
          dashArray: '3, 6',
          opacity: 0.85,
        }
      );
      line.bindTooltip(`Spatial Error: ${comparison.spatial_error_km?.toFixed(2) ?? 'N/A'} km`, {
        sticky: true,
      });
      group.addLayer(line);

      const predMarker = L.circleMarker([predLat, predLon], {
        radius: 5,
        fillColor: '#06b6d4',
        color: '#ffffff',
        weight: 1.5,
        fillOpacity: 0.9,
      });
      predMarker.bindTooltip('Predicted Centroid', { direction: 'bottom' });
      group.addLayer(predMarker);
    }

    group.addTo(map);

    return () => {
      if (map && map.hasLayer(group)) {
        map.removeLayer(group);
      }
    };
  }, [map, comparison, observedCentroid, show, caseId]);

  return null;
}

// 5. Phase 1: Forward Spill Spread Forecast Layer (+6h, +12h, +24h, +48h)
function ForecastFootprintLayer({
  forecast,
  selectedHorizon = 6,
  observedCentroid,
  show,
  caseId,
}: {
  forecast?: ForecastStage | null;
  selectedHorizon?: number;
  observedCentroid?: [number, number];
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !forecast || !forecast.horizons) return;

    const horizonResult = forecast.horizons.find((h) => h.horizon_hours === selectedHorizon);
    if (
      !horizonResult ||
      !horizonResult.predicted_footprint ||
      horizonResult.coverage_status === 'insufficient_environmental_coverage'
    ) {
      return;
    }

    const group = L.featureGroup();

    // Render Amber/Orange forward forecast polygon
    const fcLayer = L.geoJSON(horizonResult.predicted_footprint, {
      style: {
        color: '#f59e0b',
        weight: 2.5,
        dashArray: '6, 4',
        opacity: 0.95,
        fillColor: '#d97706',
        fillOpacity: 0.4,
      },
      onEachFeature: (_feature, l) => {
        l.bindPopup(`
          <div class="map-popup-card">
            <div class="popup-title text-amber">Spill Spread Forecast (+${horizonResult.horizon_hours}h)</div>
            <div class="popup-row"><span>Forecast Time:</span> <strong>${horizonResult.forecast_timestamp}</strong></div>
            <div class="popup-row"><span>Estimated Area:</span> <strong>${horizonResult.estimated_area_km2 != null ? `${horizonResult.estimated_area_km2.toFixed(2)} km²` : 'Unavailable'}</strong></div>
            <div class="popup-row"><span>Centroid Shift:</span> <strong>${horizonResult.centroid_displacement_km != null ? `${horizonResult.centroid_displacement_km.toFixed(2)} km` : 'Unavailable'}</strong></div>
            <div class="popup-row"><span>Particles In-Domain:</span> <strong>${horizonResult.particles_in_grid} / ${horizonResult.particle_count_total} (${((horizonResult.valid_particle_ratio ?? 1.0) * 100).toFixed(1)}%)</strong></div>
            ${horizonResult.grid_boundary_warning ? `<div class="popup-sub text-warning">${horizonResult.grid_boundary_warning}</div>` : ''}
            <div class="popup-sub">Lagrangian forward simulation with currents + 3% windage + diffusion</div>
          </div>
        `);
      },
    });
    group.addLayer(fcLayer);

    // Vector displacement line from observed centroid to forecast centroid
    if (
      horizonResult.geographic_centroid &&
      observedCentroid &&
      Array.isArray(horizonResult.geographic_centroid) &&
      Array.isArray(observedCentroid) &&
      horizonResult.centroid_displacement_km != null
    ) {
      const [fcLon, fcLat] = horizonResult.geographic_centroid;
      const [obsLon, obsLat] = observedCentroid;

      const line = L.polyline(
        [
          [obsLat, obsLon],
          [fcLat, fcLon],
        ],
        {
          color: '#f59e0b',
          weight: 1.8,
          dashArray: '4, 4',
          opacity: 0.85,
        }
      );
      line.bindTooltip(`Displacement: ${horizonResult.centroid_displacement_km.toFixed(2)} km (+${horizonResult.horizon_hours}h)`, {
        sticky: true,
      });
      group.addLayer(line);

      const fcMarker = L.circleMarker([fcLat, fcLon], {
        radius: 5,
        fillColor: '#f59e0b',
        color: '#ffffff',
        weight: 1.5,
        fillOpacity: 0.95,
      });
      fcMarker.bindTooltip(`Forecast Centroid (+${horizonResult.horizon_hours}h)`, { direction: 'bottom' });
      group.addLayer(fcMarker);
    }

    group.addTo(map);

    return () => {
      if (map && map.hasLayer(group)) {
        map.removeLayer(group);
      }
    };
  }, [map, forecast, selectedHorizon, observedCentroid, show, caseId]);

  return null;
}

// 6. Phase 2: Marine Protected Area (MPA) Boundaries Layer
function MPALayer({
  impact,
  selectedHorizon = 6,
  show,
  caseId,
}: {
  impact?: ImpactAssessmentStage | null;
  selectedHorizon?: number;
  show: boolean;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!map || !show || !impact || !impact.mpas || impact.mpas.length === 0) return;

    const group = L.featureGroup();

    impact.mpas.forEach((mpa) => {
      const mpaAssessment = impact.impacts.find((imp) => imp.mpa_id === mpa.id);
      const metric = mpaAssessment?.horizon_metrics.find((m) => m.horizon_hours === selectedHorizon);
      const isUnavailable = metric?.coverage_status === 'insufficient_environmental_coverage';
      const isOverlapped = isUnavailable ? false : (metric?.overlap_detected ?? false);
      const overlapKm2 = metric?.intersection_area_km2 ?? 0;
      const pctMpa = metric?.pct_mpa_overlapped ?? 0;

      const strokeColor = isOverlapped ? '#f43f5e' : '#10b981';
      const fillColor = isOverlapped ? '#e11d48' : '#059669';
      const fillOpacity = isOverlapped ? 0.35 : 0.15;
      const weight = isOverlapped ? 2.5 : 1.8;

      if (mpa.boundary && mpa.boundary.geometry) {
        const polyLayer = L.geoJSON(mpa.boundary, {
          style: {
            color: strokeColor,
            weight: weight,
            opacity: 0.95,
            fillColor: fillColor,
            fillOpacity: fillOpacity,
            dashArray: isOverlapped ? undefined : '4, 4',
          },
          onEachFeature: (_feature, l) => {
            l.bindPopup(`
              <div class="map-popup-card">
                <div class="popup-title" style="color: ${strokeColor};">${mpa.name}</div>
                <div class="popup-row"><span>Designation:</span> <strong>${mpa.designation}</strong></div>
                <div class="popup-row"><span>Status:</span> <span class="badge-status-tag">${mpa.data_status}</span></div>
                <div class="popup-row"><span>Total Area:</span> <strong>${mpa.area_km2.toFixed(1)} km²</strong></div>
                <div class="popup-row"><span>Overlap (+${selectedHorizon}h):</span> <strong style="color: ${strokeColor};">${
                  isUnavailable ? 'Unavailable (Exited Domain)' : `${overlapKm2.toFixed(2)} km² (${pctMpa.toFixed(1)}%)`
                }</strong></div>
                <div class="popup-row"><span>Earliest Contact:</span> <strong>${mpaAssessment?.earliest_overlap_horizon_hours ? `+${mpaAssessment.earliest_overlap_horizon_hours}h` : 'None within 48h'}</strong></div>
                <div class="popup-sub">${mpa.source}</div>
              </div>
            `);
          },
        });
        group.addLayer(polyLayer);
      }
    });

    group.addTo(map);

    return () => {
      if (map && map.hasLayer(group)) {
        map.removeLayer(group);
      }
    };
  }, [map, impact, selectedHorizon, show, caseId]);

  return null;
}

// Keep Leaflet map sized cleanly when the sidebar expands or collapses
function MapResizeHandler() {
  const map = useMap();

  useEffect(() => {
    const container = map.getContainer();
    if (!container || typeof ResizeObserver === 'undefined') return;

    const observer = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
    };
  }, [map]);

  return null;
}

// 7. Automatic Viewport Bounds Updater
function MapBoundsUpdater({
  spillData,
  originData,
  comparisonData,
  forecastData,
  caseId,
}: {
  spillData: any;
  originData: any;
  comparisonData: any;
  forecastData: any;
  caseId: string | null;
}) {
  const map = useMap();

  useEffect(() => {
    if (!spillData || !map) return;
    try {
      const spillLayer = L.geoJSON(spillData);
      const bounds = spillLayer.getBounds();

      if (originData && originData.features && originData.features.length > 0) {
        const originLayer = L.geoJSON(originData);
        const originBounds = originLayer.getBounds();
        if (originBounds.isValid()) {
          bounds.extend(originBounds);
        }
      }

      if (comparisonData && comparisonData.predicted_polygon) {
        const cfLayer = L.geoJSON(comparisonData.predicted_polygon);
        const cfBounds = cfLayer.getBounds();
        if (cfBounds.isValid()) {
          bounds.extend(cfBounds);
        }
      }

      if (forecastData && forecastData.predicted_footprint) {
        const fcLayer = L.geoJSON(forecastData.predicted_footprint);
        const fcBounds = fcLayer.getBounds();
        if (fcBounds.isValid()) {
          bounds.extend(fcBounds);
        }
      }

      if (bounds.isValid()) {
        map.fitBounds(bounds, { padding: [60, 60], maxZoom: 13 });
      }
    } catch (err) {
      console.error('Failed to calculate bounds:', err);
    }
  }, [spillData, originData, comparisonData, forecastData, map, caseId]);

  return null;
}

export const MapView: React.FC<MapViewProps> = ({
  detection,
  origin,
  candidates,
  selectedVessel,
  activeComparison,
  onSelectVessel,
  caseId,
  layers,
  onToggleLayer,
  forecast,
  impact,
  selectedHorizon = 6,
}) => {
  const defaultCenter: [number, number] = [1.22, 103.83];
  const defaultZoom = 11;

  const heatmapData = useMemo(() => {
    return origin ? origin.origin_heatmap || origin.heatmap : null;
  }, [origin]);

  const activeForecastHorizon = useMemo(() => {
    return forecast?.horizons?.find((h) => h.horizon_hours === selectedHorizon) || null;
  }, [forecast, selectedHorizon]);

  const vessels = candidates?.vessels || [];

  return (
    <div className="map-container-wrapper">
      {/* Floating Layer Controls */}
      <div className="map-layer-controls">
        <div className="layer-control-title">Map Layers</div>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.observed}
            onChange={() => onToggleLayer('observed')}
          />
          <span className="layer-indicator ind-observed"></span>
          Observed Spill (SAR)
        </label>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.heatmap}
            onChange={() => onToggleLayer('heatmap')}
          />
          <span className="layer-indicator ind-heatmap"></span>
          Origin Heatmap (Drift)
        </label>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.ais}
            onChange={() => onToggleLayer('ais')}
          />
          <span className="layer-indicator ind-ais"></span>
          AIS Candidate Tracks
        </label>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.counterfactual}
            onChange={() => onToggleLayer('counterfactual')}
          />
          <span className="layer-indicator ind-counterfactual"></span>
          Candidate Footprint (CF)
        </label>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.forecast}
            onChange={() => onToggleLayer('forecast')}
          />
          <span className="layer-indicator ind-forecast"></span>
          Spread Forecast (+{selectedHorizon}h)
        </label>
        <label className="layer-toggle-item">
          <input
            type="checkbox"
            checked={layers.mpas}
            onChange={() => onToggleLayer('mpas')}
          />
          <span className="layer-indicator ind-mpas"></span>
          Marine Protected Areas
        </label>
      </div>

      {/* Floating Map Legend */}
      <div className="map-legend">
        <div className="legend-title">Maritime GIS Legend</div>
        <div className="legend-item">
          <span className="legend-color-box box-observed"></span>
          <span>Observed SAR Slick</span>
        </div>
        <div className="legend-item">
          <span className="legend-color-box box-heatmap"></span>
          <span>Origin Probability Heatmap</span>
        </div>
        <div className="legend-item">
          <span className="legend-color-box box-ais"></span>
          <span>AIS Vessel Trajectory</span>
        </div>
        <div className="legend-item">
          <span className="legend-color-box box-counterfactual"></span>
          <span>Counterfactual Simulation</span>
        </div>
        <div className="legend-item">
          <span className="legend-color-box box-forecast"></span>
          <span>Spread Forecast (+{selectedHorizon}h)</span>
        </div>
        <div className="legend-item">
          <span className="legend-color-box box-mpas"></span>
          <span>Marine Protected Areas (Demo)</span>
        </div>
      </div>

      <MapContainer
        center={defaultCenter}
        zoom={defaultZoom}
        scrollWheelZoom={true}
        className="leaflet-map"
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
          url="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
          maxZoom={19}
        />

        {/* 1. Observed SAR Spill Polygon */}
        {detection && detection.spill_polygon && (
          <SpillPolygonLayer
            spillPolygon={detection.spill_polygon}
            sarScene={detection.sar_scene}
            confidence={detection.confidence}
            characterization={detection.characterization}
            show={layers.observed}
            caseId={caseId}
          />
        )}

        {/* 2. Probabilistic Origin Heatmap */}
        <OriginHeatmapLayer
          heatmapData={heatmapData}
          show={layers.heatmap}
          caseId={caseId}
        />

        {/* 3. AIS Candidate Tracks */}
        <AISTracksLayer
          vessels={vessels}
          selectedVessel={selectedVessel}
          onSelectVessel={onSelectVessel}
          show={layers.ais}
          caseId={caseId}
        />

        {/* 4. Counterfactual Predicted Footprint */}
        <CounterfactualFootprintLayer
          comparison={activeComparison || selectedVessel?.counterfactual || null}
          observedCentroid={detection?.characterization?.centroid}
          show={layers.counterfactual}
          caseId={caseId}
        />

        {/* 5. Forward Spill Spread Forecast Layer (+6, +12, +24, +48h) */}
        <ForecastFootprintLayer
          forecast={forecast}
          selectedHorizon={selectedHorizon}
          observedCentroid={detection?.characterization?.centroid}
          show={layers.forecast}
          caseId={caseId}
        />

        {/* 6. Marine Protected Areas Layer */}
        <MPALayer
          impact={impact}
          selectedHorizon={selectedHorizon}
          show={layers.mpas}
          caseId={caseId}
        />

        {/* Keep map synced with sidebar expand/collapse */}
        <MapResizeHandler />

        {/* 7. Automatic Viewport Bounds Updater */}
        {detection && (
          <MapBoundsUpdater
            spillData={detection.spill_polygon}
            originData={layers.heatmap ? heatmapData : null}
            comparisonData={layers.counterfactual ? (activeComparison || selectedVessel?.counterfactual) : null}
            forecastData={layers.forecast ? activeForecastHorizon : null}
            caseId={caseId}
          />
        )}
      </MapContainer>
    </div>
  );
};
