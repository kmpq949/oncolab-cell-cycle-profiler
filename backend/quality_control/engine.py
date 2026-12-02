"""Non-destructive single-cell quality control engine.

Preserves EVERY original cell record and appends ``_qc_passed`` (bool) and
``_qc_reason`` (str) columns instead of permanently deleting cells.
Does NOT automatically exclude sub-G1 or polyploid (>4C) cells.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import polars as pl

from backend.core.models import ColumnMapping, QCConfig


def compute_dna_raw_series(df: pl.DataFrame, mapping: ColumnMapping) -> tuple[np.ndarray, str, list[str]]:
    """Extract raw DNA content array according to scientifically validated mapping rules."""
    warnings: list[str] = []
    if mapping.dapi_integrated and mapping.dapi_integrated in df.columns:
        arr = df[mapping.dapi_integrated].cast(pl.Float64, strict=False).to_numpy()
        return arr, "integrated_dapi", warnings

    if (
        mapping.reconstruct_dapi_from_mean_and_px
        and mapping.nuclear_area_unit == "px"
        and mapping.dapi_mean
        and mapping.nuclear_area
        and mapping.dapi_mean in df.columns
        and mapping.nuclear_area in df.columns
    ):
        mean_arr = df[mapping.dapi_mean].cast(pl.Float64, strict=False).to_numpy()
        area_arr = df[mapping.nuclear_area].cast(pl.Float64, strict=False).to_numpy()
        warnings.append("DNA content reconstructed from DAPI Mean × Nuclear Area [px].")
        return mean_arr * area_arr, "reconstructed_mean_x_px", warnings

    if mapping.allow_mean_dapi_fallback and mapping.dapi_mean and mapping.dapi_mean in df.columns:
        arr = df[mapping.dapi_mean].cast(pl.Float64, strict=False).to_numpy()
        warnings.append(
            "Using MEAN DAPI intensity as DNA content fallback; integrated nuclear DAPI is strongly preferred."
        )
        return arr, "mean_dapi_fallback", warnings

    raise ValueError(
        "No valid DNA-content measurement configured. Map an integrated DAPI column or enable a valid fallback."
    )


def evaluate_single_cell_qc(
    df: pl.DataFrame,
    mapping: ColumnMapping,
    qc: QCConfig,
    plate_format: int = 96,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Run non-destructive single-cell QC, returning ``(qc_passed, qc_reason, qc_summary)``."""
    n = df.height
    warnings: list[str] = []

    dna_raw, dna_strategy, dna_warnings = compute_dna_raw_series(df, mapping)
    warnings.extend(dna_warnings)

    has_area = bool(mapping.nuclear_area and mapping.nuclear_area in df.columns)
    has_circ = bool(mapping.nuclear_circularity and mapping.nuclear_circularity in df.columns)
    if not has_area and not has_circ:
        warnings.append(
            "Nuclear morphology columns (area/circularity) are unavailable: "
            "doublet, fragment, and segmentation QC checks are limited."
        )

    # Accumulate bitmask flags for fast vectorized processing on millions of cells
    # Bit definitions:
    # 1: MISSING_CORE, 2: INVALID_INTENSITY, 4: SATURATED_SIGNAL,
    # 8: SMALL_NUCLEUS, 16: LARGE_NUCLEUS, 32: POTENTIAL_DOUBLET,
    # 64: NUCLEAR_FRAGMENT, 128: ABNORMAL_MORPHOLOGY, 256: EXCLUDED_WELL
    flags = np.zeros(n, dtype=np.uint16)

    # 1. Missing core measurements (DNA + any mapped core marker)
    missing_mask = ~np.isfinite(dna_raw)
    if qc.exclude_missing_core:
        for m_col in (mapping.edu_intensity, mapping.ph3_intensity, mapping.cc3_intensity):
            if m_col and m_col in df.columns:
                vals = df[m_col].cast(pl.Float64, strict=False).to_numpy()
                missing_mask |= ~np.isfinite(vals)
    flags[missing_mask] |= 1

    # 2. Invalid DNA intensity (<= 0)
    if qc.exclude_negative_dna:
        invalid_dna = np.isfinite(dna_raw) & (dna_raw <= 0.0)
        flags[invalid_dna] |= 2

    # 3. Saturated fluorescence channels
    sat_mask = np.zeros(n, dtype=bool)
    if qc.max_dapi_saturation is not None:
        sat_mask |= np.isfinite(dna_raw) & (dna_raw >= qc.max_dapi_saturation)
    for m_col, sat_lim in (
        (mapping.edu_intensity, qc.max_edu_saturation),
        (mapping.ph3_intensity, qc.max_ph3_saturation),
        (mapping.cc3_intensity, qc.max_cc3_saturation),
    ):
        if sat_lim is not None and m_col and m_col in df.columns:
            vals = df[m_col].cast(pl.Float64, strict=False).to_numpy()
            sat_mask |= np.isfinite(vals) & (vals >= sat_lim)
    flags[sat_mask] |= 4

    # 4. Morphology checks (area, circularity, fragments, doublets)
    if has_area and mapping.nuclear_area:
        area = df[mapping.nuclear_area].cast(pl.Float64, strict=False).to_numpy()
        valid_area = area[np.isfinite(area) & (area > 0)]
        if qc.min_nuclear_area is not None:
            flags[np.isfinite(area) & (area < qc.min_nuclear_area)] |= 8
        if qc.max_nuclear_area is not None:
            flags[np.isfinite(area) & (area > qc.max_nuclear_area)] |= 16

        if valid_area.size > 50:
            q25, q50, q75 = np.percentile(valid_area, [25.0, 50.0, 75.0])
            iqr = max(q75 - q25, 1e-6)
            if qc.flag_fragments:
                frag_cut = (
                    qc.min_nuclear_area
                    if qc.min_nuclear_area is not None
                    else float(np.percentile(valid_area, max(0.1, min(5.0, qc.fragment_area_percentile))))
                )
                # Only flag extreme low-area objects (< 35% of median area) as fragmentation artifacts
                # so biological sub-G1 apoptotic nuclei are not blindly discarded
                strict_frag_cut = min(frag_cut, 0.35 * q50)
                flags[np.isfinite(area) & (area < strict_frag_cut)] |= 64

            if qc.flag_doublets:
                # Doublets have disproportionately large nuclear area AND high DNA content
                # while typically exhibiting reduced circularity when available
                area_hi = q75 + qc.doublet_area_iqr_factor * iqr
                valid_dna = dna_raw[np.isfinite(dna_raw) & (dna_raw > 0)]
                dna_med = float(np.median(valid_dna)) if valid_dna.size > 0 else 1.0
                doublet_mask = np.isfinite(area) & (area > area_hi) & np.isfinite(dna_raw) & (dna_raw > 1.7 * dna_med)
                if has_circ and mapping.nuclear_circularity:
                    circ = df[mapping.nuclear_circularity].cast(pl.Float64, strict=False).to_numpy()
                    # Only require low circularity when circularity is present and < 0.72, or extreme area (> 1.4x area_hi)
                    doublet_mask &= ((np.isfinite(circ) & (circ < 0.72)) | (area > area_hi * 1.35))
                flags[doublet_mask] |= 32

    if has_circ and mapping.nuclear_circularity and qc.min_circularity is not None:
        circ = df[mapping.nuclear_circularity].cast(pl.Float64, strict=False).to_numpy()
        flags[np.isfinite(circ) & (circ < qc.min_circularity)] |= 128

    # 5. Excluded wells
    if qc.excluded_wells and "_well_id" in df.columns:
        excl_set = {w.strip().upper() for w in qc.excluded_wells}
        well_arr = df["_well_id"].to_numpy()
        excl_mask = np.isin(well_arr, list(excl_set))
        flags[excl_mask] |= 256

    qc_passed = flags == 0

    # Map unique flag bitmask values to human-readable reason strings (very fast for millions of rows)
    bit_labels = [
        (1, "MISSING_CORE_VALUE"),
        (2, "INVALID_INTENSITY"),
        (4, "SATURATED_SIGNAL"),
        (8, "SMALL_NUCLEUS"),
        (16, "LARGE_NUCLEUS"),
        (32, "POTENTIAL_DOUBLET"),
        (64, "NUCLEAR_FRAGMENT"),
        (128, "ABNORMAL_MORPHOLOGY"),
        (256, "EXCLUDED_WELL"),
    ]
    unique_masks = np.unique(flags)
    reason_lookup: dict[int, str] = {}
    for m in unique_masks:
        mi = int(m)
        if mi == 0:
            reason_lookup[mi] = "PASS"
        else:
            reason_lookup[mi] = ";".join(lbl for bit, lbl in bit_labels if mi & bit)

    qc_reason = np.array([reason_lookup[int(m)] for m in flags], dtype=object)

    # Reason breakdown counts
    reason_counts: dict[str, int] = {}
    for bit, lbl in bit_labels:
        cnt = int(np.sum((flags & bit) != 0))
        if cnt > 0:
            reason_counts[lbl] = cnt

    # Well-level & field-level QC diagnostics
    low_cell_wells: list[dict[str, Any]] = []
    outlier_fields: list[dict[str, Any]] = []
    edge_effect_report: dict[str, Any] = {}

    if "_well_id" in df.columns:
        qc_df = pl.DataFrame(
            {
                "_well_id": df["_well_id"],
                "_qc_passed": qc_passed,
                "_dna": dna_raw,
            }
        )
        well_stats = (
            qc_df.group_by("_well_id")
            .agg(
                pl.len().alias("total_cells"),
                pl.col("_qc_passed").sum().alias("qc_passed_cells"),
                pl.col("_dna").filter(pl.col("_qc_passed")).median().alias("median_dna"),
            )
            .sort("_well_id")
        )
        for row in well_stats.iter_rows(named=True):
            if row["qc_passed_cells"] < qc.min_cells_per_well:
                low_cell_wells.append(
                    {
                        "well_id": row["_well_id"],
                        "total_cells": int(row["total_cells"]),
                        "qc_passed_cells": int(row["qc_passed_cells"]),
                    }
                )

        # Edge-effect diagnostic (border wells vs interior wells)
        max_r, max_c = (8, 12) if plate_format == 96 else (16, 24)
        edge_counts: list[int] = []
        interior_counts: list[int] = []
        edge_dna: list[float] = []
        interior_dna: list[float] = []
        for row in well_stats.iter_rows(named=True):
            m = re.match(r"^([A-P])(\d{2})$", str(row["_well_id"]))
            if not m:
                continue
            r_idx = ord(m.group(1)) - ord("A") + 1
            c_idx = int(m.group(2))
            is_edge = r_idx in {1, max_r} or c_idx in {1, max_c}
            if is_edge:
                edge_counts.append(int(row["qc_passed_cells"]))
                if row["median_dna"] is not None and np.isfinite(row["median_dna"]):
                    edge_dna.append(float(row["median_dna"]))
            else:
                interior_counts.append(int(row["qc_passed_cells"]))
                if row["median_dna"] is not None and np.isfinite(row["median_dna"]):
                    interior_dna.append(float(row["median_dna"]))

        if edge_counts and interior_counts:
            edge_med = float(np.median(edge_counts))
            int_med = float(np.median(interior_counts))
            ratio = edge_med / max(int_med, 1.0)
            edge_flag = abs(1.0 - ratio) > 0.25
            edge_effect_report = {
                "edge_wells_n": len(edge_counts),
                "interior_wells_n": len(interior_counts),
                "edge_median_cells": round(edge_med, 1),
                "interior_median_cells": round(int_med, 1),
                "edge_to_interior_cell_ratio": round(ratio, 3),
                "edge_median_dna": round(float(np.median(edge_dna)), 2) if edge_dna else None,
                "interior_median_dna": round(float(np.median(interior_dna)), 2) if interior_dna else None,
                "potential_edge_effect": edge_flag,
            }
            if edge_flag:
                warnings.append(
                    f"Potential plate edge effect detected: edge-well median cell count ({edge_med:.0f}) "
                    f"differs from interior wells ({int_med:.0f}, ratio={ratio:.2f})."
                )

    if mapping.field_id and mapping.field_id in df.columns and "_well_id" in df.columns:
        fld_df = pl.DataFrame(
            {
                "_well_id": df["_well_id"],
                "_field": df[mapping.field_id].cast(pl.String),
                "_qc_passed": qc_passed,
            }
        )
        fld_stats = fld_df.group_by(["_well_id", "_field"]).agg(
            pl.col("_qc_passed").sum().alias("n_cells")
        )
        well_fld = fld_stats.group_by("_well_id").agg(
            pl.col("n_cells").mean().alias("w_mean"),
            pl.col("n_cells").std().alias("w_std"),
        )
        joined = fld_stats.join(well_fld, on="_well_id")
        for row in joined.iter_rows(named=True):
            nc = int(row["n_cells"])
            w_std = row["w_std"] or 0.0
            z = abs(nc - (row["w_mean"] or 0.0)) / w_std if w_std > 1e-6 else 0.0
            if nc < qc.min_cells_per_field or z >= qc.outlier_field_zscore:
                outlier_fields.append(
                    {
                        "well_id": row["_well_id"],
                        "field_id": row["_field"],
                        "qc_passed_cells": nc,
                        "zscore": round(float(z), 2),
                    }
                )
        outlier_fields = outlier_fields[:100]

    n_passed = int(np.sum(qc_passed))
    n_excluded = n - n_passed
    qc_summary = {
        "total_cells": n,
        "qc_passed_cells": n_passed,
        "qc_excluded_cells": n_excluded,
        "qc_pass_rate_pct": round(100.0 * n_passed / max(1, n), 2),
        "dna_strategy": dna_strategy,
        "morphology_qc_available": has_area or has_circ,
        "reason_counts": reason_counts,
        "low_cell_wells_count": len(low_cell_wells),
        "low_cell_wells": low_cell_wells[:50],
        "outlier_fields_count": len(outlier_fields),
        "outlier_fields": outlier_fields[:50],
        "edge_effect": edge_effect_report,
        "warnings": warnings,
    }
    return qc_passed, qc_reason, qc_summary
