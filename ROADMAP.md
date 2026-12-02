# Roadmap — OncoLab Studio: Cell Cycle & Apoptosis Profiler

## Release v0.1.0 (Current — Research Evaluation Release)

- **Phase 1 — Data Foundation (Completed)**: Local-first architecture, SQLite + Parquet storage, project/experiment management, native Harmony TXT streaming importer + generic CSV/TSV/Excel/Parquet fallback, interactive marker mapping with strict integrated-DAPI guardrails & templates, virtualized data browser, 96-well & 384-well plate support, interactive plate map designer + CSV/Excel import/export.
- **Phase 2 — Cell-Cycle Classification (Completed)**: Non-destructive single-cell QC, reference-well DNA calibration (KDE + constrained GMM), 6-method marker thresholds, FlowJo-inspired WebGL gating studio (range/rectangle/polygon/boolean gates, undo/redo, templates), transparent local AI gate quality audit, biologically constrained classification with independent apoptosis status and explicit ambiguous/conflict handling.
- **Phase 3 — Plate-Level Analysis (Completed)**: DuckDB well/treatment summaries with explicit denominator selector, interactive 96/384-well plate heatmaps + stacked phase view + clickable well inspector, treatment stacked bar charts, replicate-aware summaries, structured observations vs tentative interpretations.
- **Phase 4 — Pharmacology (Core Completed)**: Replicate-aware 3PL/4PL logistic dose-response fitting, relative EC50/IC50 with 95% CIs, absolute potency guardrail, Emax, Hill slope, AUC, $R^2$/RMSE/residuals, and T0-only GI50/GR50 guardrail.
- **Phase 5 — Reporting & Synthetic Validation (Core Completed)**: Single-cell CSV/Parquet export, well CSV, 13-sheet XlsxWriter Excel report, GraphPad Prism CSV, offline HTML report, reproducible JSON manifest, project archive export, ground-truth synthetic validation (96 & 384-well), and 100k/1M/5M real benchmarks.

## Release v0.2.0 (Planned Next Phase)

1. **Real Instrument Verification**: Regression testing against real Revvity/PerkinElmer Operetta / Operetta CLS Harmony 4.x & 5.x TXT exports across multiple core facilities and staining protocols.
2. **Multi-Plate & Multi-Batch Experiment Comparisons**: Cross-plate normalization review, batch-specific frozen threshold sets, and comparative multi-compound / multi-cell-line pharmacology overlays.
3. **Additional Publication Figures & Native PDF Export**: Overlaid multi-well DNA histograms, violin/boxplots, waterfall plots, apoptosis-vs-proliferation quadrants, potency-vs-Emax plots, time-course plots, and native vector PDF/TIFF export.
4. **Windows x64 End-to-End Packaging & Installer Verification**: Automated CI Windows packaging validation and standalone desktop launcher verification.

## Release v0.3.0+ (Phase 6 — Advanced Exploratory & 3D Modules)

- Exploratory phenotypic embeddings (PCA, UMAP, PHATE, HDBSCAN, K-means) strictly separated from marker-based biological cell-cycle assignment.
- Supervised ML cell-cycle classifier (Random Forest / Gradient Boosting) with probability calibration and held-out biological experiment validation.
- 3D Spheroid & Patient-Derived Organoid (PDO) per-organoid heterogeneity, depth attenuation diagnostics, and core-vs-periphery spatial analysis.
- Optional enterprise-approved AI interpretation adapter (disabled by default; strictly read-only).
- Integration into the modular OncoLab Studio platform.
