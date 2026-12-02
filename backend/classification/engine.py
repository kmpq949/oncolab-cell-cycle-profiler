"""Biologically constrained single-cell cycle and apoptosis classification engine.

Key scientific invariants:
- Combines reference-calibrated DNA content (G1 = 1.0) with frozen marker thresholds.
- Maintains TWO independent classification outputs:
    1. ``_cell_cycle_phase`` (G0/G1, S / Early-Mid-Late S, G2, M, Sub-G1, Polyploid,
       Intermediate_DNA_EdU_Neg, Marker_Conflict, Ambiguous, Unclassified, QC_Failed)
    2. ``_apoptosis_status`` (Apoptotic (CC3+), Non-Apoptotic (CC3-), Not_Evaluated)
- Also provides ``_mutually_exclusive_state`` separating Apoptotic (CC3+) cells from
  non-apoptotic cell-cycle phases for mutually exclusive bar/plate visualizations.
- Stores an explicit ``_classification_reason`` for every single cell.
- Never forces all cells into G0/G1, S, G2, or M.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from backend.core.models import (
    ClassificationConfig,
    ColumnMapping,
    MarkerThresholdConfig,
)
from backend.gating.thresholds import transform_intensity
from backend.quality_control.engine import compute_dna_raw_series

SCIENTIFIC_LIMITATIONS: list[str] = [
    "G0 and G1 populations are reported jointly as 'G0/G1'; DNA + EdU + pH3 + CC3 alone cannot distinguish quiescent G0 from cycling G1 without additional markers (e.g. Ki67, pRb).",
    "Early S, Mid S, and Late S subdivisions are approximate relative DNA-content partitions, not direct measurements of DNA replication timing.",
    "Phospho-Histone H3 (Ser10) positivity can begin in late G2 and may diminish in late anaphase/telophase; it does not capture every mitotic substage with 100% sensitivity.",
    "Cleaved Caspase-3 detects caspase-3-dependent apoptosis and does not capture all forms of cell death (e.g., necroptosis, ferroptosis, caspase-independent death).",
    "Heuristic confidence scores reflect distance from DNA/marker gate boundaries and are NOT calibrated posterior probabilities.",
]


def classify_cells(
    df: pl.DataFrame,
    mapping: ColumnMapping,
    qc_passed: np.ndarray,
    qc_reason: np.ndarray,
    g1_peak_raw: float,
    thresholds: dict[str, MarkerThresholdConfig],
    cfg: ClassificationConfig,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Run vectorized biologically constrained classification on the full dataset."""
    n = df.height
    warnings: list[str] = []

    if g1_peak_raw <= 0 or not np.isfinite(g1_peak_raw):
        raise ValueError(f"Invalid reference G1 DNA peak: {g1_peak_raw}")

    dna_raw, _, dna_warnings = compute_dna_raw_series(df, mapping)
    warnings.extend(dna_warnings)
    dna_norm = dna_raw / float(g1_peak_raw)

    # Evaluate marker positivity using frozen thresholds & consistent transforms
    def _eval_marker(key: str, col_name: str | None) -> tuple[np.ndarray, np.ndarray, bool]:
        if not col_name or col_name not in df.columns or key not in thresholds:
            return np.zeros(n, dtype=bool), np.full(n, np.nan, dtype=np.float64), False
        tcfg = thresholds[key]
        raw_vals = df[col_name].cast(pl.Float64, strict=False).to_numpy()
        tr_vals = transform_intensity(raw_vals, tcfg.transform, tcfg.cofactor)
        pos = np.isfinite(tr_vals) & (tr_vals >= tcfg.threshold_transformed)
        return pos, tr_vals, True

    edu_pos, edu_tr, has_edu = _eval_marker("edu", mapping.edu_intensity)
    ph3_pos, ph3_tr, has_ph3 = _eval_marker("ph3", mapping.ph3_intensity)
    cc3_pos, cc3_tr, has_cc3 = _eval_marker("cc3", mapping.cc3_intensity)

    if not has_edu:
        warnings.append("EdU marker not available/configured: S-phase cannot be directly identified.")
    if not has_ph3:
        warnings.append("Phospho-H3 marker not available/configured: M-phase cannot be separated from G2.")
    if not has_cc3:
        warnings.append("Cleaved Caspase-3 marker not available/configured: apoptosis status marked Not_Evaluated.")

    # Detect severe nuclear fragmentation when morphology is present (for phase ambiguity rule)
    fragmented_morph = np.zeros(n, dtype=bool)
    if cfg.flag_fragmented_as_ambiguous and mapping.nuclear_circularity and mapping.nuclear_circularity in df.columns:
        circ = df[mapping.nuclear_circularity].cast(pl.Float64, strict=False).to_numpy()
        # Highly irregular, fragmented CC3+ nuclei prevent reliable cell-cycle DNA phase assignment
        fragmented_morph = cc3_pos & np.isfinite(circ) & (circ < 0.45) & (dna_norm < cfg.g1_min)

    # Output arrays (integer-coded first for maximum speed on 5M+ cells, then mapped to strings)
    # Phase codes:
    # 0: Unclassified
    # 1: QC_Failed
    # 2: G0/G1
    # 3: S (or 11=Early S, 12=Mid S, 13=Late S)
    # 4: G2
    # 5: M
    # 6: Sub-G1
    # 7: Polyploid
    # 8: Intermediate_DNA_EdU_Neg
    # 9: Marker_Conflict
    # 10: Ambiguous
    phase_code = np.zeros(n, dtype=np.int8)
    reason_code = np.zeros(n, dtype=np.int8)

    valid_dna = qc_passed & np.isfinite(dna_norm) & (dna_norm > 0)

    # Start with QC_Failed
    phase_code[~qc_passed] = 1
    reason_code[~qc_passed] = 1

    # Missing/non-finite DNA even if qc_passed somehow True
    bad_dna = qc_passed & ~valid_dna
    phase_code[bad_dna] = 10
    reason_code[bad_dna] = 2

    # Marker conflicts:
    # A) Dual EdU+ AND pH3+ (unusual overlap — late S/G2 transition or spillover)
    dual_edu_ph3 = valid_dna & edu_pos & ph3_pos
    # B) pH3+ outside G2/M DNA range (atypical DNA content)
    ph3_atypical = valid_dna & ph3_pos & (~edu_pos) & ((dna_norm < cfg.m_dna_min) | (dna_norm > cfg.m_dna_max))
    conflict_mask = dual_edu_ph3 | ph3_atypical

    # Assign standard biologically constrained rules on eligible, non-conflicting cells
    rem = valid_dna & ~conflict_mask

    # Fragmented apoptotic nuclei where phase cannot be reliably determined
    frag_ambig = rem & fragmented_morph
    phase_code[frag_ambig] = 10
    reason_code[frag_ambig] = 3
    rem &= ~frag_ambig

    # M phase: pH3+ with DNA compatible with G2/M
    m_mask = rem & ph3_pos & (dna_norm >= cfg.m_dna_min) & (dna_norm <= cfg.m_dna_max)
    phase_code[m_mask] = 5
    reason_code[m_mask] = 4
    rem &= ~m_mask

    # Polyploid (>4C): DNA > polyploid_min (not already assigned to M)
    poly_mask = rem & (dna_norm > cfg.polyploid_min)
    phase_code[poly_mask] = 7
    reason_code[poly_mask] = 5
    rem &= ~poly_mask

    # S phase: EdU+ with DNA compatible with G1..G2 interval
    s_mask = rem & edu_pos & (dna_norm >= cfg.s_dna_min) & (dna_norm <= cfg.s_dna_max)
    if cfg.subdivide_s_phase:
        early_s = s_mask & (dna_norm < cfg.early_s_max)
        mid_s = s_mask & (dna_norm >= cfg.early_s_max) & (dna_norm < cfg.mid_s_max)
        late_s = s_mask & (dna_norm >= cfg.mid_s_max)
        phase_code[early_s] = 11
        reason_code[early_s] = 6
        phase_code[mid_s] = 12
        reason_code[mid_s] = 7
        phase_code[late_s] = 13
        reason_code[late_s] = 8
    else:
        phase_code[s_mask] = 3
        reason_code[s_mask] = 9
    rem &= ~s_mask

    # EdU+ but DNA < s_dna_min (sub-G1 EdU+ anomaly -> Marker_Conflict)
    edu_subg1 = rem & edu_pos & (dna_norm < cfg.s_dna_min)
    phase_code[edu_subg1] = 9
    reason_code[edu_subg1] = 10
    rem &= ~edu_subg1

    # Sub-G1: DNA < sub_g1_max
    subg1_mask = rem & (dna_norm < cfg.sub_g1_max)
    phase_code[subg1_mask] = 6
    reason_code[subg1_mask] = 11
    rem &= ~subg1_mask

    # G0/G1: DNA in [g1_min, g1_max], EdU-, pH3-
    g1_mask = rem & (dna_norm >= cfg.g1_min) & (dna_norm <= cfg.g1_max)
    phase_code[g1_mask] = 2
    reason_code[g1_mask] = 12
    rem &= ~g1_mask

    # G2: DNA in [g2_min, g2_max], EdU-, pH3-
    g2_mask = rem & (dna_norm >= cfg.g2_min) & (dna_norm <= cfg.g2_max)
    phase_code[g2_mask] = 4
    reason_code[g2_mask] = 13
    rem &= ~g2_mask

    # Intermediate DNA / EdU-negative: between G1 and G2, EdU-, pH3- (NEVER forced into G1 or G2)
    inter_mask = rem & (dna_norm > cfg.g1_max) & (dna_norm < cfg.g2_min)
    phase_code[inter_mask] = 8
    reason_code[inter_mask] = 14
    rem &= ~inter_mask

    # Marker conflicts recorded explicitly
    phase_code[dual_edu_ph3] = 9
    reason_code[dual_edu_ph3] = 15
    phase_code[ph3_atypical] = 9
    reason_code[ph3_atypical] = 16

    # Remaining boundary-gap cells (e.g. between sub_g1_max and g1_min, or g2_max and polyploid_min)
    phase_code[rem] = 10
    reason_code[rem] = 17

    phase_labels = {
        0: "Unclassified",
        1: "QC_Failed",
        2: "G0/G1",
        3: "S",
        4: "G2",
        5: "M",
        6: "Sub-G1",
        7: "Polyploid",
        8: "Intermediate_DNA_EdU_Neg",
        9: "Marker_Conflict",
        10: "Ambiguous",
        11: "Early S",
        12: "Mid S",
        13: "Late S",
    }
    coarse_labels = {
        0: "Unclassified",
        1: "QC_Failed",
        2: "G0/G1",
        3: "S",
        4: "G2",
        5: "M",
        6: "Sub-G1",
        7: "Polyploid",
        8: "Intermediate_DNA_EdU_Neg",
        9: "Marker_Conflict",
        10: "Ambiguous",
        11: "S",
        12: "S",
        13: "S",
    }
    reason_labels = {
        0: "Unclassified",
        1: "Excluded by single-cell QC",
        2: "Missing or non-positive calibrated DNA intensity",
        3: "Fragmented apoptotic nuclear morphology prevented reliable cell-cycle phase assignment",
        4: "pH3-positive with G2/M-compatible DNA content",
        5: "DNA content exceeds polyploid (>4C) threshold",
        6: "EdU-positive with early S-phase approximate relative DNA content",
        7: "EdU-positive with mid S-phase approximate relative DNA content",
        8: "EdU-positive with late S-phase approximate relative DNA content",
        9: "EdU-positive with S-phase-compatible DNA content",
        10: "Marker conflict: EdU-positive with sub-G1 DNA content",
        11: "DNA content below Sub-G1 threshold (EdU-, pH3-)",
        12: "DNA content within reference G0/G1 interval (EdU-, pH3-)",
        13: "DNA content within reference G2 interval (EdU-, pH3-)",
        14: "Intermediate DNA content between G1 and G2 with EdU-negative signal (not forced into G1/G2)",
        15: "Marker conflict: dual EdU-positive and pH3-positive",
        16: "Marker conflict: pH3-positive with atypical DNA content outside G2/M window",
        17: "DNA content falls in boundary transition zone between defined phase intervals",
    }

    # Fast lookup-array string conversion (works cleanly in Polars for millions of cells)
    phase_lut = pl.DataFrame(
        {
            "_code": list(phase_labels.keys()),
            "_cell_cycle_phase": list(phase_labels.values()),
            "_cell_cycle_coarse": list(coarse_labels.values()),
        }
    ).with_columns(pl.col("_code").cast(pl.Int8))

    reason_lut = pl.DataFrame(
        {
            "_rcode": list(reason_labels.keys()),
            "_classification_reason": list(reason_labels.values()),
        }
    ).with_columns(pl.col("_rcode").cast(pl.Int8))

    # Independent Apoptosis status
    if has_cc3:
        apop_status = np.where(
            ~qc_passed,
            "QC_Failed",
            np.where(cc3_pos, "Apoptotic (CC3+)", "Non-Apoptotic (CC3-)"),
        )
    else:
        apop_status = np.where(~qc_passed, "QC_Failed", "Not_Evaluated")

    # Heuristic confidence score (distance to gate margin in [0, 1], clearly labeled heuristic)
    conf = np.full(n, 0.5, dtype=np.float32)
    g1_center = 0.5 * (cfg.g1_min + cfg.g1_max)
    g1_half = max(0.05, 0.5 * (cfg.g1_max - cfg.g1_min))
    g2_center = 0.5 * (cfg.g2_min + cfg.g2_max)
    g2_half = max(0.05, 0.5 * (cfg.g2_max - cfg.g2_min))

    conf[g1_mask] = np.clip(1.0 - 0.45 * np.abs(dna_norm[g1_mask] - g1_center) / g1_half, 0.55, 0.99)
    conf[g2_mask] = np.clip(1.0 - 0.45 * np.abs(dna_norm[g2_mask] - g2_center) / g2_half, 0.55, 0.99)
    if has_edu and "edu" in thresholds:
        edu_t = thresholds["edu"].threshold_transformed
        edu_scale = max(0.25, float(np.nanstd(edu_tr[valid_dna]))) if np.any(valid_dna) else 1.0
        conf[s_mask] = np.clip(0.65 + 0.34 * np.tanh(np.maximum(0.0, edu_tr[s_mask] - edu_t) / edu_scale), 0.65, 0.99)
    if has_ph3 and "ph3" in thresholds:
        ph3_t = thresholds["ph3"].threshold_transformed
        ph3_scale = max(0.25, float(np.nanstd(ph3_tr[valid_dna]))) if np.any(valid_dna) else 1.0
        conf[m_mask] = np.clip(0.65 + 0.34 * np.tanh(np.maximum(0.0, ph3_tr[m_mask] - ph3_t) / ph3_scale), 0.65, 0.99)
    conf[phase_code == 1] = 0.0
    conf[(phase_code == 9) | (phase_code == 10)] = 0.25

    derived = pl.DataFrame(
        {
            "_dna_raw": dna_raw.astype(np.float64),
            "_dna_norm": dna_norm.astype(np.float64),
            "_edu_pos": edu_pos,
            "_ph3_pos": ph3_pos,
            "_cc3_pos": cc3_pos,
            "_qc_passed": qc_passed,
            "_qc_reason": qc_reason.tolist(),
            "_code": phase_code,
            "_rcode": reason_code,
            "_apoptosis_status": apop_status.tolist(),
            "_heuristic_confidence": conf,
        }
    )
    derived = (
        derived.join(phase_lut, on="_code", how="left")
        .join(reason_lut, on="_rcode", how="left")
        .drop(["_code", "_rcode"])
        .with_columns(
            pl.when(~pl.col("_qc_passed"))
            .then(pl.lit("QC_Failed"))
            .when(pl.col("_apoptosis_status") == "Apoptotic (CC3+)")
            .then(pl.lit("Apoptotic (CC3+)"))
            .otherwise(pl.col("_cell_cycle_coarse"))
            .alias("_mutually_exclusive_state")
        )
    )

    # Drop any previously computed internal classification columns before concatenating
    keep_cols = [c for c in df.columns if c not in derived.columns]
    result_df = pl.concat([df.select(keep_cols), derived], how="horizontal_extend")

    # Compute overall summary stats on QC-passed denominator
    n_qc = int(np.sum(qc_passed))
    counts_by_phase: dict[str, int] = {}
    for code_val, lbl in phase_labels.items():
        cnt = int(np.sum(phase_code == code_val))
        if cnt > 0 or lbl in {"G0/G1", "S", "G2", "M", "Sub-G1", "Polyploid"}:
            counts_by_phase[lbl] = cnt

    # Also compute coarse S count when subdivided
    coarse_counts = {
        "G0/G1": int(np.sum(phase_code == 2)),
        "S": int(np.sum((phase_code == 3) | (phase_code == 11) | (phase_code == 12) | (phase_code == 13))),
        "Early S": int(np.sum(phase_code == 11)),
        "Mid S": int(np.sum(phase_code == 12)),
        "Late S": int(np.sum(phase_code == 13)),
        "G2": int(np.sum(phase_code == 4)),
        "M": int(np.sum(phase_code == 5)),
        "Sub-G1": int(np.sum(phase_code == 6)),
        "Polyploid": int(np.sum(phase_code == 7)),
        "Intermediate_DNA_EdU_Neg": int(np.sum(phase_code == 8)),
        "Marker_Conflict": int(np.sum(phase_code == 9)),
        "Ambiguous": int(np.sum(phase_code == 10)),
        "Unclassified": int(np.sum(phase_code == 0)),
        "QC_Failed": int(np.sum(phase_code == 1)),
    }
    apop_count = int(np.sum(qc_passed & cc3_pos)) if has_cc3 else 0
    denom = max(1, n_qc)
    percentages = {k: round(100.0 * v / denom, 2) for k, v in coarse_counts.items() if k != "QC_Failed"}
    percentages["Apoptotic (CC3+)"] = round(100.0 * apop_count / denom, 2)

    summary = {
        "total_cells": n,
        "qc_passed_cells": n_qc,
        "qc_excluded_cells": n - n_qc,
        "denominator_used": "qc_passed",
        "counts": coarse_counts,
        "apoptotic_count": apop_count,
        "percentages": percentages,
        "warnings": warnings,
        "scientific_limitations": SCIENTIFIC_LIMITATIONS,
    }
    return result_df, summary
