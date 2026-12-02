# User Guide — OncoLab Studio: Cell Cycle & Apoptosis Profiler v0.1.0

> **Research Use Only (RUO)** — For non-clinical in vitro oncology research evaluation.

## Quick Start

1. Launch locally (Linux/macOS: `./scripts/launch_local.sh`, Windows: `scripts\launch_windows.bat`).
2. Open `http://127.0.0.1:8000` in Chrome, Edge, or Firefox.
3. On **Dashboard & Projects**, either create a new project or click **Load 96-Well Synthetic Assay** / **Load 384-Well Synthetic Assay** to evaluate the complete workflow immediately.

## End-to-End Scientific Workflow

1. **Import & Marker Map**: Upload a Harmony TXT export (`Evaluation Results per Well and Object (Tab-separated Text)`), CSV, TSV, Excel, or Parquet file. Inspect the preview (encoding, metadata, header row, object-level confirmation, plate format). Confirm column mappings — ensuring **Integrated Nuclear DAPI Sum** is mapped for DNA content. Save reusable mapping templates if desired.
2. **Plate Map Designer**: Import a separate CSV/Excel plate map or paint wells interactively (click, drag, Shift+click rectangle, Ctrl+click multi-select, row/column headers, copy/paste). Assign **Vehicle / DMSO** or **Untreated** reference wells and optional positive/negative controls. Click **Save Plate Map**.
3. **QC & DNA Calibration**: Review non-destructive single-cell QC flags (doublets, debris fragments, missing values, edge effects). Select reference control wells and click **Fit Reference DNA Model** to normalize the model-specific G0/G1 peak to `1.0`. Manually adjust G1/G2 peaks if needed.
4. **Thresholds & Gating Studio**: Estimate candidate thresholds across all 6 methods for EdU, Phospho-H3, and Cleaved Caspase-3 using consistent `arcsinh` (recommended), `log10`, or `linear` transforms. Inspect WebGL scatterplots (`Calibrated DNA vs EdU`, `DNA vs pH3`, `DNA vs CC3`, `Area vs DNA`), optionally add custom gates, run the **AI Gate Quality Audit**, and click **Run Classification**.
5. **Plate Viewer & Populations**: Choose your explicit percentage denominator (`QC-Passed Cells`, `All Detected`, `Non-Apoptotic`, or `Classifiable`). Inspect the 96-well or 384-well heatmap (or Stacked Phase Composition), click any well for single-cell histograms/scatterplots, and review treatment-level summaries.
6. **Pharmacology (4PL/3PL)**: Select any quantitative endpoint (e.g., `S Phase (%)`, `M Phase (%)`, `Cleaved Caspase-3+ (%)`, `Absolute S-Phase Cell Count`) and fit replicate-aware 4PL or 3PL curves.
7. **Export Center & History**: Export classified single-cell CSV/Parquet, well-level CSV, 13-sheet Excel report, GraphPad Prism CSV, offline HTML report, JSON gate configuration, reproducible JSON manifest, or full `.oncolab.zip` project archive.
