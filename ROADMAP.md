# Roadmap — OncoLab Studio: Cell Cycle & Apoptosis Profiler

## Release v0.1.0 (Current — Research Evaluation Release)

- **Phase 1 — Data Foundation (Completed)**: Local-first architecture, SQLite + Parquet storage, project/experiment management, native Harmony TXT streaming importer + generic CSV/TSV/Excel/Parquet fallback, interactive marker mapping with strict integrated-DAPI guardrails & templates, virtualized data browser, 96-well & 384-well plate support, interactive plate map designer + CSV/Excel import/export.
- **Phase 2 — Cell-Cycle Classification (Completed)**: Non-destructive single-cell QC, reference-well DNA calibration (KDE + constrained GMM), 6-method marker thresholds, FlowJo-inspired WebGL gating studio (range/rectangle/polygon/boolean gates, undo/redo, templates), transparent local AI gate quality audit, biologically constrained classification with independent apoptosis status and explicit ambiguous/conflict handling.
- **Phase 3 — Plate-Level Analysis (Completed)**: DuckDB well/treatment summaries with explicit denominator selector, interactive 96/384-well plate heatmaps + stacked phase view + clickable well inspector, treatment stacked bar charts, replicate-aware summaries, structured observations vs tentative interpretations.
- **Phase 4 — Pharmacology (Core Completed)**: Replicate-aware 3PL/4PL logistic dose-response fitting, relative EC50/IC50 with 95% CIs, absolute potency guardrail, Emax, Hill slope, AUC, $R^2$/RMSE/residuals, and T0-only GI50/GR50 guardrail.
- **Phase 5 — Reporting & Synthetic Validation (Core Completed)**: Single-cell CSV/Parquet export, well CSV, 13-sheet XlsxWriter Excel report, GraphPad Prism CSV, offline HTML report, reproducible JSON manifest, project archive export, ground-truth synthetic validation (96 & 384-well), and 100k/1M/5M real benchmarks.

## Release v0.2.0 (Current — Multi-Plate Comparison, Figures Studio & Extended Edge-Case Validation)

- **Multi-Plate Batch Import & Cross-Run Comparison (Completed)**: Batch multi-file Harmony import (`POST /api/import/commit-batch`), cross-plate & cross-version comparison engine (`backend/statistics/comparison.py`), DNA peak drift & calibration consistency audits, matched treatment matrix, inter-run CV%, and Pearson/Spearman concordance.
- **Publication Scientific Figures Studio & True Vector/TIFF Export (Completed)**: 9 customizable scientific figure types with interactive Plotly preview and native vector SVG, vector PDF, 300-DPI PNG, and 300-DPI TIFF export (`backend/reporting/figures.py`).
- **Time-Zero (T0) GI50 & GR50 Pharmacology (Completed)**: Genuine Hafner `GR50`/`GRmax` and `GI50`/`Gmax` strictly gated on explicit T0 baseline wells or separate-plate T0 measurements.
- **Extended Harmony Variants & Section 25 Biological Edge-Case Suite (Completed)**: UTF-16LE, missing `[Data]`, `[Object Results]`, 0-based coordinates, aneuploid/batch-shifted calibration, overlapping DNA, weak staining, ambiguous marker conflicts, and bootstrap threshold stability tests.

## Release v0.3.0 (Current — Phase 6 Complete)

- **Exploratory High-Dimensional Phenotyping (Completed)**: PCA, Diffusion (PHATE-inspired), UMAP/Spectral fallback, HDBSCAN, K-Means, reference-compound cosine similarity, putative proliferating resistant subpopulation discovery, and feature importance — strictly decoupled from biological cell-cycle assignment.
- **Calibrated Supervised ML Evaluator (Completed)**: Random Forest & HistGradientBoosting with Isotonic/Sigmoid probability calibration evaluated strictly on held-out wells or biological replicates (`GroupKFold`, zero intra-well leakage).
- **3D Spheroid & Patient-Derived Organoid (PDO) Spatial Profiler (Completed)**: Per-organoid composition & heterogeneity, Core-vs-Periphery radial profiling, Z-depth fluorescence attenuation diagnostics (no automatic unvalidated correction), and bundled 3D PDO synthetic fixture.
- **Read-Only Scientific Interpretation Assistant (Completed)**: Local deterministic scientific brief separating observations from tentative hypotheses with external AI strictly disabled by default.
- **Standalone Windows Packaging & OncoLab Studio Platform Integration (Completed)**: Standardized `/api/module-manifest` contract and PyInstaller Windows x64 bundle spec & builder.

## Post-v0.3.0 Field Validation & Deployment Milestones

1. **Real Instrument Regression Verification**: Import and validate against anonymized real Revvity/PerkinElmer Operetta / Operetta CLS Harmony 4.x & 5.x TXT exports, manual Harmony classifications, and orthogonal EdU/DAPI flow cytometry datasets.
2. **Physical Windows 10/11 x64 Packaging Verification**: Build and sign `dist/OncoLabCellCycleProfiler` on an enterprise Windows x64 host via `packaging/build_windows_bundle.ps1`.
3. **Enterprise Approved AI Connector Testing**: Optional validation of an approved internal enterprise LLM gateway when explicitly enabled by IT governance.
