# OncoLab Studio — Cell Cycle & Apoptosis Profiler (v0.3.1)

> **Research Use Only (RUO) — Research Evaluation Release**
> Intended strictly for non-clinical, in vitro oncology research analysis of high-content fluorescence microscopy data. Runs 100% locally with zero cloud uploads, zero external telemetry, and zero external CDN runtime dependencies.

---

## Overview

**OncoLab Studio — Cell Cycle & Apoptosis Profiler** is a local-first, browser-based scientific application built for oncology researchers analyzing single-cell high-content screening (HCS) data from 96-well and 384-well plates acquired on **Revvity/PerkinElmer Operetta** and **Operetta CLS** instruments using **Harmony** software.

### Core Biological Markers
- **DAPI / Hoechst** (Integrated Nuclear DNA Intensity — strictly preferred over mean intensity)
- **EdU** (DNA synthesis / S-phase marker)
- **Phospho-Histone H3 (pH3)** (Mitotic marker)
- **Cleaved Caspase-3 (CC3)** (Apoptosis marker — classified independently of cell-cycle phase)
- Optional morphology & biomarker support (nuclear area, circularity/roundness, compactness, Ki67, $\gamma$-H2AX, 53BP1, organoid ID, X/Y/Z spatial coordinates).

---

## Implemented Capabilities (Phases 1–6 — v0.3.1)

- **Native Harmony TXT Import Engine + Multi-Plate Batch & Folder Import**: Streams Harmony `Evaluation Results per Well and Object (Tab-separated Text)` (including Harmony 4.9/5.1 variants, UTF-16LE, missing `[Data]`, `[Object Results]`, 0-based/1-based coords), TSV, CSV, Excel (`.xlsx`), Parquet, multi-plate batches, and experiment folders (`webkitdirectory`) directly into Zstd-compressed local Parquet caches while archiving unmodified source files with SHA-256 checksums.
- **Interactive Marker Mapping & Templates**: Auto-suggests Harmony column names, enforces integrated-DAPI DNA-content rules (refuses multiplying mean DAPI by $\mu\text{m}^2$ area; explicitly warns on mean-DAPI fallback or 3D projections), and saves reusable templates.
- **96-Well & 384-Well Visual Plate Map Designer**: Interactive plate grid (click, drag, Shift-rectangle, Ctrl-multi, row/column selection, copy/paste, fill), CSV/Excel import & export, reference control presets, and pre-analysis validation.
- **Non-Destructive Single-Cell QC**: Preserves every original cell record with `_qc_passed` and `_qc_reason` flags (missing values, saturation, doublets, fragments, morphology, low-cell wells, outlier fields, plate edge-effect ratio) without blindly discarding sub-G1 or polyploid (>4C) cells.
- **Reference-Well DNA-Content Calibration**: Pools designated Vehicle/DMSO or Untreated reference wells (never independently normalizing treated wells) using Gaussian KDE + constrained 1/2/3-component GMM to normalize G0/G1 to `1.0`, with manual peak override and goodness-of-fit diagnostics.
- **6-Method Marker Thresholding & FlowJo-Inspired Gating Studio**: Manual, negative-control percentile, MAD, Otsu, 2-component GMM, and supervised control optimization under consistent `arcsinh`/`log10`/`linear` transforms; WebGL scatterplots + 2D density contours; full-dataset range/rectangle/polygon/boolean gate evaluation; undo/redo; gate templates; and transparent local advisory **AI Gate Quality Audit**.
- **Biologically Constrained Cell-Cycle & Apoptosis Classification**: Maintains independent Cell-Cycle Phase (`G0/G1`, `S` / approximate `Early/Mid/Late S`, `G2`, `M`, `Sub-G1`, `Polyploid`, `Intermediate_DNA_EdU_Neg`, `Marker_Conflict`, `Ambiguous`, `Unclassified`, `QC_Failed`) and Apoptosis (`Apoptotic (CC3+)` / `Non-Apoptotic (CC3-)`) outputs plus a mutually exclusive state and per-cell classification reasons.
- **Interactive Plate Viewer & Multi-Plate Comparison**: DuckDB well & treatment summaries with explicit selectable denominators, 96/384-well heatmaps across 21 endpoints, stacked phase view, clickable Well Inspector, and cross-plate / cross-version comparison with DNA peak drift audits and Pearson/Spearman concordance.
- **Concentration-Response Pharmacology (3PL/4PL + T0 GI50/GR50)**: Replicate-aware (well-level) logistic fitting with relative EC50/IC50, 95% CIs, absolute-threshold guardrail, Emax, Hill slope, AUC, residuals, and true Hafner `GR50`/`GRmax` & `GI50`/`Gmax` strictly gated on explicit Time-Zero (T0) measurements.
- **Publication Scientific Figures Studio & Exports**: 9 customizable publication figure types exported natively to **vector SVG**, **vector PDF**, **300-DPI PNG**, and **LZW-compressed 300-DPI TIFF**, alongside a **native 4-page vector PDF scientific report**, single-cell CSV & Parquet, well summary CSV, 13-sheet XlsxWriter Excel report, GraphPad Prism CSV, offline HTML report, JSON gate configuration, reproducible JSON manifest, and `.oncolab.zip` project archives.
- **Exploratory High-Dimensional Phenotyping & Calibrated Supervised ML**: PCA, Diffusion (PHATE-like), UMAP/Spectral fallback, HDBSCAN, K-Means, reference-compound cosine similarity, putative proliferating resistant subpopulation discovery, and Isotonic/Sigmoid calibrated Random Forest & Gradient Boosting evaluated strictly on held-out wells/replicates.
- **3D Spheroid & Patient-Derived Organoid (PDO) Spatial Profiler**: Per-organoid heterogeneity, Core-vs-Periphery radial profiling, Z-depth fluorescence attenuation diagnostics (without unvalidated auto-correction), and bundled 3D PDO synthetic fixture.
- **Read-Only Interpretation Assistant & OncoLab Platform Integration**: Local deterministic scientific briefs (external AI disabled by default), `/api/module-manifest` integration contract, and standalone Windows PyInstaller packaging spec.

---

## Installation & Local Launch

### Linux / macOS
```bash
# 1. Install locked Python backend environment
uv sync --extra dev

# 2. Install & build local React/TypeScript frontend
npm --prefix frontend ci
npm --prefix frontend run build

# 3. Launch strictly on 127.0.0.1:8000
./scripts/launch_local.sh
```

### Windows x64
```powershell
# 1. Install backend & build frontend
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1

# 2. Launch locally on http://127.0.0.1:8000
scripts\launch_windows.bat
```

Configure custom local storage (or approved shared drive) via `ONCOLAB_DATA_DIR=/path/to/storage` before launch.

---

## Synthetic Validation & Real Benchmarks (v0.1.0)

Full details and confusion matrices are recorded in [`VALIDATION.md`](VALIDATION.md).

- **Synthetic 96-Well Harmony Assay (21,703 cells)**: Phase accuracy **99.03%** (weighted F1 `0.9918`), Apoptosis accuracy **100.0%**, DNA G1 peak error **0.455%**, EC50 recovery **0.82×–1.07×** across Palbociclib, RO-3306, Nocodazole, and Staurosporine ($R^2 = 0.970\text{–}0.994$).
- **Synthetic 384-Well Harmony Assay (39,912 cells)**: Phase accuracy **98.98%** (weighted F1 `0.9927`), Apoptosis accuracy **100.0%**, DNA G1 peak error **0.891%**, EC50 recovery **0.95×–1.08×** ($R^2 = 0.928\text{–}0.980$).

| Synthetic Scale | TXT Size | Parquet Size | Import Duration | Classify + Write | DuckDB 384-Well Query | Peak RSS |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100,000 cells | 11.82 MB | 6.98 MB | 2.20 s | 1.44 s | 92.47 ms | 460.4 MB |
| 1,000,000 cells | 119.17 MB | 64.71 MB | 22.18 s | 5.75 s | 294.59 ms | 931.4 MB |
| 5,000,000 cells | 600.06 MB | 320.30 MB | 99.08 s | 28.51 s | 1,374.13 ms | 2,312.8 MB |

---

## Documentation

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — System architecture, storage invariants, and security boundaries
- [`VALIDATION.md`](VALIDATION.md) — Ground-truth synthetic validation and measured benchmarks
- [`ROADMAP.md`](ROADMAP.md) — Completed v0.1.0 scope and v0.2+/v0.3+ roadmap
- [`SECURITY.md`](SECURITY.md) — Local-first enterprise security posture & dependency auditing
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — Scientist workflow guide
- [`docs/SCIENTIFIC_METHODS.md`](docs/SCIENTIFIC_METHODS.md) — Mathematical & biological methods and limitations
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) — Common import, calibration, and runtime troubleshooting
- [`packaging/LICENSE_INVENTORY.md`](packaging/LICENSE_INVENTORY.md) & [`packaging/sbom-python.cdx.json`](packaging/sbom-python.cdx.json) — Dependency license inventory and CycloneDX SBOM

## Licensing Notice

No open-source license has been selected without authorization. Treat this repository as proprietary / internal research evaluation software pending enterprise authorization.
