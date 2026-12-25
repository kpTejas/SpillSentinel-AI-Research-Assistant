# SpillSentinel

Oil-spill vessel attribution and investigative workspace built with a React + TypeScript + Vite + Leaflet frontend, a Python + FastAPI backend, and shared CaseBundle contracts.

> **Technical Disclosure:** Current spill detection uses classical image processing (not deep learning). SAR, AIS, and environmental datasets are synthetic/simulated, and marine protected area (MPA) polygons are illustrative demonstration geometries.

## Repository Structure

- `backend/` - FastAPI app (`main.py`), classical/heuristic pipeline modules, synthetic/demonstration data (`data/`), evaluation outputs (`evaluation/segmentation_metrics.csv`, `evaluation/segmentation_comparison.png`), and tests.
- `frontend/` - React 19, TypeScript, Vite 8, `react-leaflet` / Leaflet UI (`src/App.tsx`, `src/components/`, `src/types/case.ts`).
- `shared/` - Canonical `case_bundle_schema.json` and schema notes (`README.md`).

## Local Setup

### Frontend
1. `cd frontend`
2. `npm install`
3. `npm run lint`
4. `npm run build`
5. `npm run dev`

Vite runs on `http://localhost:5173` and proxies `/api` to `[http://127.0.0.1:8000](http://127.0.0.1:8000)`.

### Backend
Run FastAPI on `[http://127.0.0.1:8000](http://127.0.0.1:8000)` from `backend/` using your teammate's Python environment (do not commit `backend/.venv/`).

## Documentation

- [Frontend Documentation](./docs/FRONTEND.md)
- [Shared Schema Reference](./shared/README.md)
