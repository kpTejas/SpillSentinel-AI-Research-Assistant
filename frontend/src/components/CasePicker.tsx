import React from 'react';
import type { CaseIndexItem } from '../types/case';

interface CasePickerProps {
  cases: CaseIndexItem[];
  selectedCaseId: string | null;
  onSelectCase: (caseId: string) => void;
  loading: boolean;
  compact?: boolean;
}

export const CasePicker: React.FC<CasePickerProps> = ({
  cases,
  selectedCaseId,
  onSelectCase,
  loading,
  compact = true,
}) => {
  if (compact) {
    return (
      <div className="case-picker-inline">
        <label className="case-picker-label" htmlFor="case-select">
          Incident:
        </label>
        <select
          id="case-select"
          className="case-select-dropdown"
          value={selectedCaseId || ''}
          onChange={(e) => onSelectCase(e.target.value)}
          disabled={loading}
        >
          {loading && <option value="">Loading cases...</option>}
          {cases.map((c) => (
            <option key={c.id} value={c.id}>
              {c.id.toUpperCase()}: {c.name} ({c.region || 'Maritime'})
            </option>
          ))}
        </select>
      </div>
    );
  }

  return (
    <div className="case-picker">
      <div className="picker-header">
        <h3>Available Incidents</h3>
        <span className="picker-sub">Select a case bundle to inspect</span>
      </div>

      {loading && <div className="loading-indicator">Loading cases from backend...</div>}

      <div className="case-cards">
        {cases.map((c) => {
          const isSelected = c.id === selectedCaseId;
          return (
            <div
              key={c.id}
              className={`case-card ${isSelected ? 'selected' : ''}`}
              onClick={() => onSelectCase(c.id)}
            >
              <div className="case-card-header">
                <span className="case-badge">{c.id}</span>
                {c.region && <span className="case-region">{c.region}</span>}
              </div>
              <h4 className="case-title">{c.name}</h4>
              <p className="case-desc">{c.description}</p>
              {c.incident_date && (
                <div className="case-meta">
                  <span className="meta-label">Incident Date:</span> {c.incident_date}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
