# SpillSentinel Frontend Documentation

## Stack & Tooling
- React 19, TypeScript 6, Vite 8 (`port: 5173`), Leaflet / `react-leaflet` 5, `oxlint`.
- `/api` requests are proxied to `http://127.0.0.1:8000` in `frontend/vite.config.ts`.

## Source Structure
- `src/App.tsx`: Case loading, stage switching, detection trigger, and candidate vessel testing.
- `src/types/case.ts`: TypeScript types aligned with `shared/case_bundle_schema.json`.
- `src/components/CasePicker.tsx`: Case selection controls.
- `src/components/MapView.tsx`: Leaflet map rendering spill polygons, tracks, and layers.
- `src/components/InvestigationStepper.tsx`: Multi-stage investigation navigation.
- `src/components/TimelinePanel.tsx`: Temporal release/event inspection.
- `src/components/CandidatePanel.tsx`: Candidate vessel list and ranking.
- `src/components/VesselComparisonCard.tsx`: Selected vessel comparison details.
- `src/components/ForecastImpactPanel.tsx`: Drift forecast and impact views.
- `src/components/ExplainabilityModal.tsx`: Evidence/scoring breakdown modal.

## API Endpoints Consumed
- `GET /api/cases`
- `GET /api/cases/:caseId`
- `GET /api/cases/:caseId/forecast`
- `GET /api/cases/:caseId/impact`
- `POST /api/cases/:selectedCaseId/run-detection`
- `POST /api/cases/:selectedCaseId/test-vessel/:vesselId`

## Known Status & Caveats
- `npm run build` passed; `npm run lint` reported 0 errors and 1 warning (`react(set-state-in-effect)` in `src/App.tsx` lines 114-115).
- Spill detection uses classical image processing (not deep learning); SAR, AIS, and environmental datasets are synthetic/simulated; MPA polygons are illustrative.
