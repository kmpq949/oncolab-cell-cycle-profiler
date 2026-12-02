# Architecture — OncoLab Studio: Cell Cycle & Apoptosis Profiler (v0.1.0)

## 1. Design Goals

OncoLab Studio — Cell Cycle & Apoptosis Profiler is designed as a **local-first, standalone scientific web application** that runs in a local browser without cloud accounts, external CDNs, or external telemetry, while remaining modular enough to integrate into a broader OncoLab Studio platform.

## 2. System Layers

```text
Browser UI (React 18 + TypeScript + Tailwind + Bundled Plotly.js WebGL + TanStack Virtual)
        │  HTTP JSON / Multipart (127.0.0.1 only, Origin-checked)
        ▼
FastAPI Backend (backend/api/main.py)
  ├── Projects & Runs (backend/projects/)          ──► SQLite (oncolab_studio.sqlite, WAL mode)
  ├── Background Jobs (backend/core/jobs.py)       ──► ThreadPoolExecutor + progress/cancel
  ├── Native Harmony & Generic Importers           ──► Raw Archive (read-only) + Parquet Cache
  ├── Interactive Marker Mapping & Templates       ──► Integrated DAPI DNA-content guardrails
  ├── Plate Map Designer & Validation (96/384)     ──► Standardized well IDs (A01–P24)
  ├── Non-Destructive Single-Cell QC               ──► Bitmask QC flags (preserves every row)
  ├── Reference-Well DNA Calibration               ──► KDE + 1/2/3-component GMM (G1 = 1.0)
  ├── 6-Method Thresholding & FlowJo Gating        ──► Full-dataset stats + WebGL subsampling
  ├── Biologically Constrained Classification      ──► Independent Phase + Apoptosis Parquet
  ├── Multi-Level Quantification                   ──► DuckDB SQL over Parquet (explicit denom)
  ├── Concentration-Response Pharmacology          ──► SciPy 3PL/4PL (well-replicate unit)
  └── Reporting & Export Engine                    ──► CSV, Parquet, 13-sheet Excel, Prism, HTML, JSON
```

## 3. Data Storage Invariants

1. **Immutable Source Files**: Imported files are copied into `<data_dir>/raw/<dataset_id>/` with SHA-256 verification and never modified or overwritten.
2. **Columnar Single-Cell Cache**: Raw and classified single-cell measurements are stored as Zstd-compressed Parquet (`<data_dir>/parquet/` and `<data_dir>/classified/`).
3. **Never Send Million-Cell Arrays to Browser**: Single-cell tables are paged server-side; bivariate scatterplots compute histograms, 2D densities, and gate statistics on 100% of eligible cells on disk/in-memory in Python while returning deterministic stratified WebGL subsamples (≤18,000 points) to the browser.
4. **Reproducible Versioning**: Every classification run creates an immutable versioned record in SQLite (`analysis_runs`) storing software version, QC config, DNA calibration, frozen thresholds, gate definitions, and warnings.

## 4. Security Boundaries

- Default bind strictly `127.0.0.1` (`ONCOLAB_HOST`).
- Rejects non-localhost HTTP `Origin` headers with HTTP 403.
- All filesystem path operations pass through `validate_safe_path`.
- Zero external runtime CDN dependencies (Plotly.js bundled locally).
- Zero external AI API calls or telemetry.
