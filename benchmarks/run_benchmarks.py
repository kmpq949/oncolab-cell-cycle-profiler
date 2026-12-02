"""Real performance benchmark suite for 100k, 1M, and 5M synthetic single-cell datasets.

Measures actual wall-clock import duration (Harmony TXT -> Parquet),
single-cell QC + classification duration, DuckDB well-summary query latency,
and peak process RSS memory. Never fabricates numbers.
"""

from __future__ import annotations

import gc
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import psutil

from backend.classification.engine import classify_cells
from backend.core.models import ClassificationConfig, ColumnMapping, MarkerThresholdConfig, QCConfig
from backend.dna_calibration.engine import calibrate_dna_content
from backend.importers.harmony.parser import parse_harmony_txt_to_parquet
from backend.quality_control.engine import evaluate_single_cell_qc
from backend.statistics.summaries import compute_well_summaries

REPO_ROOT = Path(__file__).resolve().parents[1]


def _rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)


def _generate_harmony_txt_fast(path: Path, n_cells: int, seed: int = 42) -> None:
    """Fast chunked writer generating a realistic synthetic Harmony TXT file of arbitrary scale."""
    rng = np.random.default_rng(seed)
    chunk = 250_000
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("Evaluation Results per Well and Object\n")
        fh.write("Plate Name\tBENCH_384_PLATE\n")
        fh.write("Plate Type\t384-well\n")
        fh.write("[Data]\n")
        fh.write(
            "Row\tColumn\tField\tObject No\t"
            "Nuclei - Intensity Nucleus DAPI Sum\tNuclei - Intensity Nucleus EdU Mean\t"
            "Nuclei - Intensity Nucleus pH3 Mean\tNuclei - Intensity Cell Cleaved Caspase-3 Mean\t"
            "Nuclei - Nucleus Area [px²]\tNuclei - Nucleus Roundness\n"
        )
        written = 0
        while written < n_cells:
            m = min(chunk, n_cells - written)
            rows = rng.integers(1, 17, size=m)
            cols = rng.integers(1, 25, size=m)
            fields = rng.integers(1, 10, size=m)
            objs = np.arange(written + 1, written + m + 1)
            # Mix of G1 (55%), S (25%), G2 (15%), M (5%)
            u = rng.random(m)
            dna = np.where(
                u < 0.55,
                rng.normal(1.2e6, 9e4, size=m),
                np.where(u < 0.80, rng.uniform(1.2e6, 2.4e6, size=m), rng.normal(2.4e6, 1.5e5, size=m)),
            )
            edu = np.where((u >= 0.55) & (u < 0.80), rng.normal(1500.0, 250.0, size=m), rng.normal(45.0, 15.0, size=m))
            ph3 = np.where(u >= 0.95, rng.normal(2200.0, 350.0, size=m), rng.normal(35.0, 12.0, size=m))
            cc3 = np.where(rng.random(m) < 0.06, rng.normal(2000.0, 300.0, size=m), rng.normal(40.0, 14.0, size=m))
            area = rng.normal(240.0, 30.0, size=m)
            rnd = np.clip(rng.normal(0.87, 0.05, size=m), 0.4, 0.99)

            df_chunk = pl.DataFrame(
                {
                    "Row": rows,
                    "Column": cols,
                    "Field": fields,
                    "Object No": objs,
                    "dapi": np.maximum(1000.0, dna),
                    "edu": np.maximum(1.0, edu),
                    "ph3": np.maximum(1.0, ph3),
                    "cc3": np.maximum(1.0, cc3),
                    "area": np.maximum(50.0, area),
                    "rnd": rnd,
                }
            )
            fh.write(df_chunk.write_csv(separator="\t", include_header=False))
            written += m


def benchmark_scale(n_cells: int) -> dict[str, Any]:
    gc.collect()
    rss_start = _rss_mb()
    peak_rss = rss_start

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        txt_path = tmp_dir / f"bench_{n_cells}.txt"
        pq_path = tmp_dir / f"bench_{n_cells}.parquet"
        cls_pq = tmp_dir / f"bench_{n_cells}_classified.parquet"

        _generate_harmony_txt_fast(txt_path, n_cells)
        txt_size_mb = txt_path.stat().st_size / (1024 * 1024)
        peak_rss = max(peak_rss, _rss_mb())

        # 1. Import benchmark (Harmony TXT -> Parquet)
        t0 = time.perf_counter()
        parse_harmony_txt_to_parquet(txt_path, pq_path, dataset_id=f"bench_{n_cells}", chunk_rows=200_000)
        import_sec = time.perf_counter() - t0
        pq_size_mb = pq_path.stat().st_size / (1024 * 1024)
        peak_rss = max(peak_rss, _rss_mb())

        # 2. Load + QC + Calibration + Classification benchmark
        t1 = time.perf_counter()
        df = pl.read_parquet(pq_path)
        mapping = ColumnMapping(
            dapi_integrated="Nuclei - Intensity Nucleus DAPI Sum",
            edu_intensity="Nuclei - Intensity Nucleus EdU Mean",
            ph3_intensity="Nuclei - Intensity Nucleus pH3 Mean",
            cc3_intensity="Nuclei - Intensity Cell Cleaved Caspase-3 Mean",
            nuclear_area="Nuclei - Nucleus Area [px²]",
            nuclear_area_unit="px",
            nuclear_circularity="Nuclei - Nucleus Roundness",
        )
        qc_passed, qc_reason, _ = evaluate_single_cell_qc(df, mapping, QCConfig(), plate_format=384)
        dna_ref = df["Nuclei - Intensity Nucleus DAPI Sum"].head(20_000).to_numpy()
        cal = calibrate_dna_content(dna_ref)
        thresholds = {
            "edu": MarkerThresholdConfig(marker="edu", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=1.8),
            "ph3": MarkerThresholdConfig(marker="ph3", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=2.0),
            "cc3": MarkerThresholdConfig(marker="cc3", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=2.0),
        }
        cls_df, _ = classify_cells(df, mapping, qc_passed, qc_reason, cal["g1_peak_raw"], thresholds, ClassificationConfig())
        cls_df.write_parquet(cls_pq, compression="zstd")
        classify_sec = time.perf_counter() - t1
        peak_rss = max(peak_rss, _rss_mb())

        # Release dataframes before DuckDB query check
        del df, cls_df, qc_passed, qc_reason
        gc.collect()

        # 3. DuckDB well-level summary query latency
        t2 = time.perf_counter()
        summ = compute_well_summaries(cls_pq, mapping, denominator="qc_passed")
        query_ms = (time.perf_counter() - t2) * 1000.0
        peak_rss = max(peak_rss, _rss_mb())

        return {
            "cells": n_cells,
            "txt_size_mb": round(txt_size_mb, 2),
            "parquet_size_mb": round(pq_size_mb, 2),
            "import_duration_s": round(import_sec, 3),
            "classify_and_write_duration_s": round(classify_sec, 3),
            "duckdb_well_summary_latency_ms": round(query_ms, 2),
            "wells_aggregated": summ["well_count"],
            "peak_rss_mb": round(peak_rss, 1),
        }


def main() -> None:
    results = []
    for n in (100_000, 1_000_000, 5_000_000):
        print(f"Benchmarking {n:,} cells...", flush=True)
        res = benchmark_scale(n)
        print(json.dumps(res), flush=True)
        results.append(res)
    out = REPO_ROOT / "benchmarks" / "benchmark_results.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
