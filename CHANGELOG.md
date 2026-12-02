# Changelog

## [0.3.1] — 2026-12-01 (Hardening — Native Multi-Page PDF Report, Experiment Folder Import, Clean Chunk Splitting & Real Chromium E2E Verification)

### Added
- **Native 4-Page Vector PDF Scientific Report** (`backend/reporting/pdf_report.py`, `GET /api/exports/runs/{run_id}/pdf-report`, `frontend/src/views/ExportAndHistoryView.tsx`):
  - Generates a multi-page publication-ready vector PDF via Matplotlib `PdfPages` covering RUO notice, dataset/SHA-256 provenance, reference DNA calibration histogram + plate population summary (Page 1), treatment stacked cell-cycle distribution + apoptosis-vs-proliferation quadrant (Page 2), replicate-aware 4PL concentration-response curves + potency table (Page 3), and structured observations vs tentative interpretations + scientific limitations (Page 4).
- **Experiment Folder Upload (`webkitdirectory`)** (`frontend/src/views/ImportMappingView.tsx`):
  - Added direct experiment folder import filtering supported Harmony TXT/TSV/CSV/XLSX/Parquet files into batch multi-plate ingestion.
- **Real Headless Chromium Playwright End-to-End Verification** (`tests/end_to_end/test_browser_e2e.py`):
  - Drives all 11 views end-to-end against the live FastAPI server serving the built React production bundle (`127.0.0.1:8766`), asserting zero console errors, zero uncaught page errors, zero failed HTTP responses, and valid `%PDF-` report download.

### Fixed & Hardened
- **Pharmacology Table Guardrail on Failed/Single-Dose Series** (`frontend/src/views/PharmacologyView.tsx`):
  - Guarded `relative_ec50_nM`, `ec50_ci95_low_uM`, and `ec50_ci95_high_uM` formatting with `typeof === 'number'` so single-dose control series (`< 4` positive concentrations) render cleanly as `N/A` / `—` without runtime exceptions (caught directly by the headless Chromium E2E suite).
- **Vite Production Chunk Splitting** (`frontend/vite.config.ts`):
  - Deterministic function-based `manualChunks` separating `vendor-plotly` (~4.67 MB), `vendor-ui` (~251 KB), and application bundle (~166 KB) with zero Rollup circular-chunk warnings.
- **CI Hardening & Unit Tests** (`.github/workflows/ci.yml`, `tests/test_api_workflow.py`, `frontend/src/App.test.tsx`):
  - Added `/pdf-report` magic-header/size API assertion, `scripts/` ruff linting, PyInstaller spec AST syntax check in CI, and expanded React dark-mode/navigation tests without `act(...)` warnings.

## [0.3.0] — 2026-12-01 (Phase 6 Complete — Exploratory Phenotyping, Calibrated ML, 3D Organoids, Interpretation & Standalone Packaging)

### Added
- **Exploratory High-Dimensional Phenotyping Engine** (`backend/phenotyping/engine.py`, `frontend/src/views/PhenotypingAndMLView.tsx`):
  - Supports PCA, Diffusion-Potential (PHATE-inspired manifold embedding), UMAP (with explicit Spectral Diffusion fallback when `umap-learn` is absent), HDBSCAN, and K-Means clustering.
  - Reference-compound phenotypic cosine similarity matching, putative proliferating resistant subpopulation discovery, and Random Forest cluster feature importance.
  - Strictly preserves marker-based biological cell-cycle classifications alongside exploratory outputs.
- **Calibrated Supervised ML Evaluator** (`backend/classification/ml_classifier.py`):
  - Random Forest and HistGradientBoosting wrapped in Isotonic / Sigmoid `CalibratedClassifierCV`.
  - Evaluated strictly via `GroupKFold` across held-out wells or biological replicates (zero intra-well leakage), reporting held-out accuracy, macro/weighted F1, calibrated Brier score, and confusion matrix.
- **3D Spheroid & Patient-Derived Organoid (PDO) Spatial Profiler** (`backend/spatial_3d/engine.py`, `frontend/src/views/Organoid3DSpatialView.tsx`):
  - Per-organoid cell-cycle composition, organoid-to-organoid variability (CV%), radial Core-vs-Periphery heterogeneity, and Z-depth fluorescence attenuation diagnostics (without applying unvalidated automatic depth correction).
  - Bundled synthetic 3D Organoid PDO fixture (`examples/synthetic_3d_organoids/`: 64 organoids, 5,348 cells across 16 wells with X/Y/Z coordinates and proliferating rim vs core gradients).
- **Read-Only Scientific Interpretation Assistant** (`backend/reporting/interpreter.py`, `frontend/src/views/InterpretationView.tsx`):
  - Local deterministic scientific brief separating observed metrics from tentative biological interpretations and recommended orthogonal follow-ups; external AI disabled by default (`ONCOLAB_EXTERNAL_AI_ENABLED=false`).
- **OncoLab Studio Platform Module Manifest & Standalone Windows Packaging**:
  - Added `GET /api/module-manifest` (`backend/core/module_manifest.py`) for OncoLab Studio platform integration.
  - Added PyInstaller standalone Windows bundle spec (`packaging/oncolab_profiler.spec`) and builder (`packaging/build_windows_bundle.ps1`).

## [0.2.0] — 2026-12-01 (Multi-Plate Comparison, Publication Figures Studio & Extended Edge-Case Validation)

### Added
- **Publication-Quality Scientific Figures Studio** (`backend/reporting/figures.py`, `frontend/src/views/ScientificFiguresView.tsx`):
  - Nine customizable publication figure types: Overlaid DNA-Content Histograms (KDE), Stacked Cell-Cycle Distribution, Grouped Phase & Apoptosis Bars (Mean ± SD), Cell-Cycle Redistribution Waterfall (Δ vs Vehicle), Marker Intensity Distributions (Boxplot/Violin), Apoptosis vs Proliferation Quadrant, Potency (pEC50) vs Maximum Effect, Concentration-Dependent Phenotype Heatmap, and Time-Course Trajectory.
  - Full customization of titles, axis labels, font sizes, error bars, legends, figure dimensions, DPI, plot backgrounds, and population color overrides.
  - Native server-side Matplotlib vector/high-DPI export to **true vector SVG**, **true vector PDF**, **300-DPI PNG**, and **LZW-compressed 300-DPI TIFF** without silently rasterizing vector-compatible figures.
- **Multi-Plate Batch Import & Cross-Run Comparison** (`POST /api/import/commit-batch`, `backend/statistics/comparison.py`, `frontend/src/views/ComparisonView.tsx`):
  - Multi-file batch Harmony TXT/CSV/Excel/Parquet upload into an experiment.
  - Cross-plate and cross-version analysis comparison with automatic DNA calibration strategy consistency checks, raw G1 peak drift spread audit, inter-run CV%, matched treatment matrix, and Pearson $r$ / Spearman $\rho$ concordance plots.
- **Time-Zero (T0) Gated GI50 & GR50 Pharmacology**:
  - Computes true `GI50` / `Gmax` and Hafner et al. `GR50` / `GRmax` strictly when explicit on-plate T0 wells or separate-plate T0 baseline cell counts are provided; continues to refuse GI50/GR50 from endpoint DMSO normalization alone.
- **Expanded Harmony Format & Biological Edge-Case Verification** (`tests/test_v02_features.py`):
  - Harmony 4.9 UTF-16LE encoding, preamble without `[Data]` marker, `[Object Results]` marker, 0-based coordinates, and custom user-defined column names.
  - Synthetic Section 25 edge cases: aneuploid & 1.45× batch-shifted DNA calibration invariance, overlapping broad DNA peaks, weak EdU staining warnings, dual EdU+/pH3+ and atypical pH3+ `Marker_Conflict`, fragmented apoptotic `Ambiguous` phase preserving `Apoptotic (CC3+)`, and bootstrap threshold stability (CV < 3%).

## [0.1.0] — 2026-12-01 (Research Evaluation Release)

### Added
- **Core Platform**: Local-first FastAPI + Polars + DuckDB + PyArrow + SciPy + Scikit-learn backend paired with React 18 + TypeScript + Tailwind + bundled Plotly.js WebGL + TanStack Virtual frontend.
- **Native Harmony TXT Import Engine**: Automatic encoding/EOL/delimiter detection, metadata preamble extraction, `[Data]` section recognition, object vs well-level detection, configurable header/data-start overrides, scientific notation & NaN/invalid-numeric tracking without row dropping, duplicate detection, and chunked Parquet streaming.
- **Interactive Marker Mapping**: Auto-suggestions for Harmony naming patterns, strict integrated-DAPI DNA-content rules, pixel-unit reconstruction guardrails, 3D MIP warnings, and reusable mapping templates.
- **Plate Management & Visual Designer**: 96-well and 384-well interactive designer (click, drag, Shift-rect, Ctrl-multi, row/col headers, copy/paste, fill), CSV/Excel import & export, and pre-analysis validation.
- **Non-Destructive Single-Cell QC**: Preserves every record with `_qc_passed` and `_qc_reason`, detects missing/invalid/saturated/doublet/fragment/morphology anomalies, low-cell wells, outlier fields, and edge-effect ratios.
- **Reference-Well DNA Calibration**: KDE mode detection + 1/2/3-component GMM on designated reference wells (G1 = 1.0), manual peak override, and unimodal/unresolved warnings.
- **Marker Thresholds & FlowJo-Style Gating Studio**: 6 thresholding methods (manual, negative-control percentile, MAD, Otsu, GMM, supervised controls), consistent `linear`/`log10`/`arcsinh` transforms, WebGL scatterplots + 2D density contours, full-dataset gate stats (range/rect/polygon/boolean), undo/redo, gate templates, and advisory local AI Gate Quality Audit.
- **Biologically Constrained Classification**: Independent Cell-Cycle Phase and Apoptosis (CC3+) outputs, optional Early/Mid/Late S subdivisions, explicit `Intermediate_DNA_EdU_Neg`, `Marker_Conflict`, `Sub-G1`, `Polyploid`, `Ambiguous`, and `QC_Failed` classes with per-cell reasons.
- **Plate Viewer & Population Summaries**: Interactive 96/384-well heatmaps (21 endpoints + stacked phase view), clickable well inspector, explicit denominator selection, treatment summaries, and structured observations.
- **Pharmacology Engine**: Replicate-aware 3PL/4PL dose-response fitting with relative EC50/IC50, 95% CIs, absolute potency guardrail, Emax, Hill slope, AUC, residuals, and T0-gated GI50 notice.
- **Reporting & Reproducibility**: Single-cell CSV/Parquet, well CSV, 13-sheet XlsxWriter Excel report, GraphPad Prism CSV, offline HTML report, reproducible JSON manifest, and project ZIP export.
- **Validation & Benchmarks**: Bundled synthetic 96-well and 384-well Harmony fixtures, ground-truth validation suite, and 100k/1M/5M real benchmarks.
