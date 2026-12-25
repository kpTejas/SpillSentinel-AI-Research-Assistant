import React from 'react';
import type { CaseBundle } from '../types/case';

interface StepperProps {
  bundle: CaseBundle | null;
  activeStep: number;
  isInvestigating: boolean;
}

interface StepDef {
  id: number;
  label: string;
  sublabel: string;
  isCompleted: boolean;
}

export const InvestigationStepper: React.FC<StepperProps> = ({
  bundle,
  activeStep,
  isInvestigating,
}) => {
  if (!bundle) return null;

  const detConfidence = (bundle.detection.confidence * 100).toFixed(0);
  const areaKm2 = bundle.detection.characterization?.area_km2 || '—';
  const originCells =
    bundle.origin.origin_heatmap?.features?.length ||
    bundle.origin.heatmap?.features?.length ||
    0;
  const filteredCount = bundle.candidates.total_filtered || bundle.candidates.vessels.length;
  const topSuspect = bundle.candidates.vessels[0]?.name || 'Attribution computed';

  const steps: StepDef[] = [
    {
      id: 1,
      label: 'Spill Detection',
      sublabel: `Confidence ${detConfidence}%`,
      isCompleted: activeStep >= 1,
    },
    {
      id: 2,
      label: 'Characterization',
      sublabel: `${areaKm2} km² area`,
      isCompleted: activeStep >= 2,
    },
    {
      id: 3,
      label: 'Origin Backtrack',
      sublabel: `${originCells} origin cells`,
      isCompleted: activeStep >= 3,
    },
    {
      id: 4,
      label: 'AIS Correlation',
      sublabel: `${filteredCount} candidates gated`,
      isCompleted: activeStep >= 4,
    },
    {
      id: 5,
      label: 'Counterfactual Test',
      sublabel: 'Forward drift validated',
      isCompleted: activeStep >= 5,
    },
    {
      id: 6,
      label: 'Evidence Fusion',
      sublabel: topSuspect,
      isCompleted: activeStep >= 6,
    },
  ];

  return (
    <div className="investigation-stepper-card">
      <div className="stepper-header">
        <span className="stepper-title">
          {isInvestigating ? '⚡ Executing Pipeline...' : 'Pipeline Stage Progress'}
        </span>
        <span className="stepper-status-badge">
          {activeStep >= 6 ? '✓ Investigation Complete' : `Stage ${activeStep} of 6`}
        </span>
      </div>
      <div className="stepper-track">
        {steps.map((s, idx) => (
          <div
            key={s.id}
            className={`stepper-step ${s.isCompleted ? 'completed' : ''} ${
              activeStep === s.id && isInvestigating ? 'active' : ''
            }`}
          >
            <div className="step-circle">
              {s.isCompleted ? '✓' : s.id}
            </div>
            <div className="step-labels">
              <span className="step-main-label">{s.label}</span>
              <span className="step-sub-label">{s.sublabel}</span>
            </div>
            {idx < steps.length - 1 && <div className="step-connector" />}
          </div>
        ))}
      </div>
    </div>
  );
};
