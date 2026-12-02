# Scientific Validation & Verification Report — v0.2.0

> **Validation Status**: **Synthetic Ground-Truth & Edge-Case Verification Completed (v0.2.0).**
> Validation on independently annotated real Revvity/PerkinElmer Operetta / Operetta CLS Harmony instrument exports, flow cytometry comparisons, and manually curated real microscopy datasets has **NOT** yet been performed and is required prior to claiming real-world scientific validation.

---

## 1. Synthetic Ground-Truth Validation Results

Executed via `uv run python validation/run_validation.py` on bundled synthetic Harmony-style fixtures (`examples/synthetic_96well/` and `examples/synthetic_384well/`).

### Summary Metrics

| Metric | Synthetic 96-Well (`21,703` cells) | Synthetic 384-Well (`39,912` cells) |
| --- | ---: | ---: |
| Single-Cell QC Accuracy (doublets, fragments, NaNs) | **99.79%** | **99.96%** |
| DNA G1 Peak Relative Estimation Error | **0.455%** (`1.205e6` vs `1.200e6`) | **0.891%** (`1.160e6` vs `1.150e6`) |
| Estimated Reference G2 / G1 Ratio | **1.9226** | **1.8999** |
| Cell-Cycle Phase Accuracy (QC-passed biological cells) | **99.03%** | **98.98%** |
| Cell-Cycle Weighted F1 | **0.9918** | **0.9927** |
| Cell-Cycle Macro F1 (7 classes incl. Intermediate EdU-) | **0.9715** | **0.9650** |
| Independent Apoptosis (Cleaved Caspase-3+) Accuracy | **100.00%** | **100.00%** |
| Independent Apoptosis (Cleaved Caspase-3+) F1 | **1.0000** | **1.0000** |

### Per-Phase Classification Metrics (Synthetic 96-Well)

| Population | Precision | Recall | F1 Score | Support | Population % Abs Error |
| --- | ---: | ---: | ---: | ---: | ---: |
| `G0/G1` | 0.9982 | 1.0000 | 0.9991 | 9,392 | 0.081% |
| `S` | 1.0000 | 1.0000 | 1.0000 | 4,485 | 0.000% |
| `G2` | 0.9722 | 1.0000 | 0.9859 | 3,710 | 0.504% |
| `M` | 1.0000 | 1.0000 | 1.0000 | 1,394 | 0.000% |
| `Sub-G1` | 1.0000 | 0.9202 | 0.9584 | 1,015 | 0.385% |
| `Polyploid` | 1.0000 | 1.0000 | 1.0000 | 545 | 0.000% |
| `Intermediate_DNA_EdU_Neg` | 1.0000 | 0.7500 | 0.8571 | 492 | — |

### Per-Phase Classification Metrics (Synthetic 384-Well)

| Population | Precision | Recall | F1 Score | Support | Population % Abs Error |
| --- | ---: | ---: | ---: | ---: | ---: |
| `G0/G1` | 0.9972 | 1.0000 | 0.9986 | 17,232 | 0.124% |
| `S` | 1.0000 | 1.0000 | 1.0000 | 7,841 | 0.000% |
| `G2` | 0.9886 | 1.0000 | 0.9943 | 7,010 | 0.209% |
| `M` | 1.0000 | 1.0000 | 1.0000 | 2,859 | 0.000% |
| `Sub-G1` | 1.0000 | 0.8874 | 0.9403 | 2,371 | 0.688% |
| `Polyploid` | 1.0000 | 1.0000 | 1.0000 | 1,062 | 0.000% |
| `Intermediate_DNA_EdU_Neg` | 1.0000 | 0.6979 | 0.8221 | 427 | — |

### Pharmacology 4PL Potency Recovery (Known Ground-Truth EC50s)

| Compound | Endpoint | True EC50 (nM) | 96-Well Est. (nM) | 96-Well Fold | 96-Well $R^2$ | 384-Well Est. (nM) | 384-Well Fold | 384-Well $R^2$ |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Palbociclib | `pct_s` (decreasing) | 120.0 | 122.3 | 1.019× | 0.9697 | 129.3 | 1.077× | 0.9280 |
| RO-3306 | `pct_g2` (increasing) | 1500.0 | 1233.8 | 0.823× | 0.9834 | 1550.5 | 1.034× | 0.9785 |
| Nocodazole | `pct_m` (increasing) | 45.0 | 41.7 | 0.927× | 0.9793 | 42.7 | 0.950× | 0.9292 |
| Staurosporine | `pct_apoptotic` (increasing) | 80.0 | 85.4 | 1.067× | 0.9939 | 79.4 | 0.992× | 0.9797 |

All four reference drugs recovered within **0.82× – 1.08×** of ground-truth EC50 with $R^2 \ge 0.928$.

---

## 2. Measured Large-Dataset Performance Benchmarks

Executed via `uv run python benchmarks/run_benchmarks.py` (Ubuntu 24.04 x64 Linux, Python 3.12.16, Polars 1.44.2, DuckDB 1.5.6) on freshly generated synthetic 384-well Harmony TXT datasets (`benchmarks/benchmark_results.json`):

| Scale (Single Cells) | Harmony TXT Size | Parquet Size (Zstd) | Streaming Import Duration | QC + Calibrate + Classify + Parquet Write | DuckDB 384-Well Summary Latency | Peak Process RSS Memory |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **100,000** | 11.82 MB | 6.98 MB | **2.20 s** | **1.44 s** | **92.47 ms** | 460.4 MB |
| **1,000,000** | 119.17 MB | 64.71 MB | **22.18 s** | **5.75 s** | **294.59 ms** | 931.4 MB |
| **5,000,000** | 600.06 MB | 320.30 MB | **99.08 s** | **28.51 s** | **1,374.13 ms** | 2,312.8 MB |

---

## 3. Automated Verification Summary (`v0.2.0`)

- **Python Linting (`ruff check`)**: Passing (0 issues).
- **Python Automated Tests (`pytest`)**: **19/19 passing** across unit, scientific, Section 25 biological edge cases (aneuploid/batch-shifted calibration, overlapping DNA, weak staining, dual EdU+/pH3+ & fragmented apoptotic nuclei, bootstrap threshold stability, T0 GI50/GR50), Harmony 4.9/5.1 format variants (UTF-16LE, missing `[Data]`, `[Object Results]`, 0-based coords), batch import, cross-run comparison, and vector SVG/PDF/PNG/TIFF figure rendering.
- **Python Vulnerability Audit (`pip-audit`)**: 0 known vulnerabilities (`pyarrow 23.0.1`, `matplotlib 3.11.2`, `pillow 13.0.0`).
- **Frontend TypeScript (`tsc --noEmit`)**: Passing (0 errors).
- **Frontend ESLint**: Passing (0 errors, 0 warnings).
- **Frontend Unit Tests (`vitest`)**: 2/2 passing.
- **Frontend Production Build (`vite build`)**: Passing (zero external CDN dependencies).
- **Live Server Smoke Test (`scripts/verify_live_launch.py`)**: Verified HTTP 200 on `/`, `/api/health` (`v0.2.0`), and `/api/import/load-example` bound to `127.0.0.1`.

---

## 4. Remaining External Validation Requirements

Before claiming scientific validation for regulated or publication-grade oncology screening:
1. Validate native Harmony TXT parsing against real Revvity/PerkinElmer Harmony 4.x and 5.x TXT exports from multiple instruments and analysis pipelines.
2. Benchmark cell-cycle phase assignments against manually reviewed Harmony classifications and orthogonal EdU/DAPI flow cytometry datasets.
3. Validate 3D spheroid / organoid nuclear DNA-content workflows using true 3D voxel-integrated intensities rather than 2D projections.
4. Perform Windows 10/11 x64 installation and runtime verification on a physical/CI Windows host.
