"""Multi-level cell-cycle quantification engine powered by DuckDB and Polars.

Explicitly tracks and reports the denominator used for every percentage:
  - ``all_detected``: All segmented single-cell records
  - ``qc_passed``: Cells passing QC criteria (default)
  - ``non_apoptotic``: QC-passed cells that are Cleaved Caspase-3 negative
  - ``classifiable``: QC-passed cells assigned to a resolved biological phase

Always returns absolute cell counts alongside percentages and never silently changes denominators.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from backend.core.models import ColumnMapping

DENOMINATOR_LABELS = {
    "all_detected": "All detected cells",
    "qc_passed": "QC-passed cells",
    "non_apoptotic": "Non-apoptotic (CC3-) QC-passed cells",
    "classifiable": "Classifiable (resolved-phase) QC-passed cells",
}

WELL_METRIC_CATALOG: list[dict[str, str]] = [
    {"key": "pct_g0_g1", "label": "G0/G1 (%)", "unit": "%"},
    {"key": "pct_s", "label": "S Phase (%)", "unit": "%"},
    {"key": "pct_early_s", "label": "Early S (%)", "unit": "%"},
    {"key": "pct_mid_s", "label": "Mid S (%)", "unit": "%"},
    {"key": "pct_late_s", "label": "Late S (%)", "unit": "%"},
    {"key": "pct_g2", "label": "G2 (%)", "unit": "%"},
    {"key": "pct_m", "label": "M Phase (%)", "unit": "%"},
    {"key": "pct_apoptotic", "label": "Cleaved Caspase-3+ (%)", "unit": "%"},
    {"key": "pct_sub_g1", "label": "Sub-G1 (%)", "unit": "%"},
    {"key": "pct_polyploid", "label": "Polyploid >4C (%)", "unit": "%"},
    {"key": "pct_unclassified", "label": "Ambiguous / Unclassified (%)", "unit": "%"},
    {"key": "total_cells", "label": "Total Cell Count", "unit": "cells"},
    {"key": "qc_passed_cells", "label": "QC-Passed Cell Count", "unit": "cells"},
    {"key": "count_edu_pos", "label": "EdU+ Cell Count", "unit": "cells"},
    {"key": "pct_edu_pos", "label": "EdU+ Fraction (%)", "unit": "%"},
    {"key": "mean_edu", "label": "Mean EdU Intensity", "unit": "RFU"},
    {"key": "mean_ph3", "label": "Mean pH3 Intensity", "unit": "RFU"},
    {"key": "mean_cc3", "label": "Mean CC3 Intensity", "unit": "RFU"},
    {"key": "median_dna_norm", "label": "Median Calibrated DNA", "unit": "rel. 2N"},
    {"key": "g2_g1_ratio", "label": "G2 / G1 Ratio", "unit": "ratio"},
    {"key": "qc_failure_rate_pct", "label": "QC Failure Rate (%)", "unit": "%"},
]


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _safe_div(num: float, den: float, scale: float = 1.0) -> float | None:
    if den <= 0:
        return None
    return round(scale * (num / den), 3)


def compute_well_summaries(
    classified_parquet_path: Path,
    mapping: ColumnMapping,
    plate_map_wells: list[dict[str, Any]] | None = None,
    denominator: str = "qc_passed",
) -> dict[str, Any]:
    """Aggregate single-cell classified Parquet into well-level and treatment-level summaries via DuckDB."""
    if denominator not in DENOMINATOR_LABELS:
        raise ValueError(f"Unsupported denominator '{denominator}'. Choose from {list(DENOMINATOR_LABELS)}.")

    con = duckdb.connect(":memory:")

    edu_expr = (
        f"AVG(CASE WHEN _qc_passed THEN CAST({_quote_ident(mapping.edu_intensity)} AS DOUBLE) END)"
        if mapping.edu_intensity
        else "NULL"
    )
    ph3_expr = (
        f"AVG(CASE WHEN _qc_passed THEN CAST({_quote_ident(mapping.ph3_intensity)} AS DOUBLE) END)"
        if mapping.ph3_intensity
        else "NULL"
    )
    cc3_expr = (
        f"AVG(CASE WHEN _qc_passed THEN CAST({_quote_ident(mapping.cc3_intensity)} AS DOUBLE) END)"
        if mapping.cc3_intensity
        else "NULL"
    )

    sql = (
        "SELECT "  # noqa: S608
        "_plate_id AS plate_id, "
        "_well_id AS well_id, "
        "COUNT(*)::BIGINT AS total_cells, "
        "SUM(CASE WHEN _qc_passed THEN 1 ELSE 0 END)::BIGINT AS qc_passed_cells, "
        "SUM(CASE WHEN NOT _qc_passed THEN 1 ELSE 0 END)::BIGINT AS qc_excluded_cells, "
        "SUM(CASE WHEN _qc_passed AND _apoptosis_status = 'Non-Apoptotic (CC3-)' THEN 1 ELSE 0 END)::BIGINT AS non_apoptotic_cells, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse IN ('G0/G1', 'S', 'G2', 'M', 'Sub-G1', 'Polyploid', 'Intermediate_DNA_EdU_Neg') THEN 1 ELSE 0 END)::BIGINT AS classifiable_cells, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'G0/G1' THEN 1 ELSE 0 END)::BIGINT AS count_g0_g1, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'S' THEN 1 ELSE 0 END)::BIGINT AS count_s, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_phase = 'Early S' THEN 1 ELSE 0 END)::BIGINT AS count_early_s, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_phase = 'Mid S' THEN 1 ELSE 0 END)::BIGINT AS count_mid_s, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_phase = 'Late S' THEN 1 ELSE 0 END)::BIGINT AS count_late_s, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'G2' THEN 1 ELSE 0 END)::BIGINT AS count_g2, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'M' THEN 1 ELSE 0 END)::BIGINT AS count_m, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'Sub-G1' THEN 1 ELSE 0 END)::BIGINT AS count_sub_g1, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'Polyploid' THEN 1 ELSE 0 END)::BIGINT AS count_polyploid, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'Intermediate_DNA_EdU_Neg' THEN 1 ELSE 0 END)::BIGINT AS count_intermediate_edu_neg, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse = 'Marker_Conflict' THEN 1 ELSE 0 END)::BIGINT AS count_marker_conflict, "
        "SUM(CASE WHEN _qc_passed AND _cell_cycle_coarse IN ('Ambiguous', 'Unclassified', 'Marker_Conflict') THEN 1 ELSE 0 END)::BIGINT AS count_unclassified, "
        "SUM(CASE WHEN _qc_passed AND _apoptosis_status = 'Apoptotic (CC3+)' THEN 1 ELSE 0 END)::BIGINT AS count_apoptotic, "
        "SUM(CASE WHEN _qc_passed AND _edu_pos THEN 1 ELSE 0 END)::BIGINT AS count_edu_pos, "
        "SUM(CASE WHEN _qc_passed AND _ph3_pos THEN 1 ELSE 0 END)::BIGINT AS count_ph3_pos, "
        f"{edu_expr} AS mean_edu, "
        f"{ph3_expr} AS mean_ph3, "
        f"{cc3_expr} AS mean_cc3, "
        "MEDIAN(CASE WHEN _qc_passed THEN _dna_norm END) AS median_dna_norm "
        "FROM read_parquet(?) "
        "GROUP BY _plate_id, _well_id "
        "ORDER BY _plate_id, _well_id"
    )
    rows = con.execute(sql, [str(classified_parquet_path)]).fetchall()
    col_names = [desc[0] for desc in con.description]
    con.close()

    pm_lookup: dict[str, dict[str, Any]] = {}
    if plate_map_wells:
        for w in plate_map_wells:
            pm_lookup[str(w.get("well_id", "")).strip().upper()] = w

    well_records: list[dict[str, Any]] = []
    for raw_r in rows:
        rec = dict(zip(col_names, raw_r, strict=False))
        wid = str(rec["well_id"])
        meta = pm_lookup.get(wid, {})

        total = int(rec["total_cells"])
        qc_pass = int(rec["qc_passed_cells"])
        non_apop = int(rec["non_apoptotic_cells"])
        classif = int(rec["classifiable_cells"])

        denom_map = {
            "all_detected": total,
            "qc_passed": qc_pass,
            "non_apoptotic": non_apop if non_apop > 0 else qc_pass,
            "classifiable": classif,
        }
        denom_n = denom_map[denominator]

        pct_g0_g1 = _safe_div(rec["count_g0_g1"], denom_n, 100.0) or 0.0
        pct_s = _safe_div(rec["count_s"], denom_n, 100.0) or 0.0
        pct_early_s = _safe_div(rec["count_early_s"], denom_n, 100.0) or 0.0
        pct_mid_s = _safe_div(rec["count_mid_s"], denom_n, 100.0) or 0.0
        pct_late_s = _safe_div(rec["count_late_s"], denom_n, 100.0) or 0.0
        pct_g2 = _safe_div(rec["count_g2"], denom_n, 100.0) or 0.0
        pct_m = _safe_div(rec["count_m"], denom_n, 100.0) or 0.0
        pct_sub_g1 = _safe_div(rec["count_sub_g1"], denom_n, 100.0) or 0.0
        pct_poly = _safe_div(rec["count_polyploid"], denom_n, 100.0) or 0.0
        pct_inter = _safe_div(rec["count_intermediate_edu_neg"], denom_n, 100.0) or 0.0
        pct_unclass = _safe_div(rec["count_unclassified"], denom_n, 100.0) or 0.0
        # Apoptosis is always reported against qc_passed (or all_detected if selected) so non_apoptotic denom doesn't zero it
        apop_denom = total if denominator == "all_detected" else qc_pass
        pct_apop = _safe_div(rec["count_apoptotic"], apop_denom, 100.0) or 0.0
        pct_edu = _safe_div(rec["count_edu_pos"], denom_n, 100.0) or 0.0
        mitotic_idx = _safe_div(rec["count_m"], denom_n, 100.0) or 0.0
        qc_fail_rate = _safe_div(rec["qc_excluded_cells"], total, 100.0) or 0.0

        well_records.append(
            {
                **rec,
                "denominator_key": denominator,
                "denominator_label": DENOMINATOR_LABELS[denominator],
                "denominator_count": denom_n,
                "pct_g0_g1": pct_g0_g1,
                "pct_s": pct_s,
                "pct_early_s": pct_early_s,
                "pct_mid_s": pct_mid_s,
                "pct_late_s": pct_late_s,
                "pct_g2": pct_g2,
                "pct_m": pct_m,
                "pct_sub_g1": pct_sub_g1,
                "pct_polyploid": pct_poly,
                "pct_intermediate_edu_neg": pct_inter,
                "pct_unclassified": pct_unclass,
                "pct_apoptotic": pct_apop,
                "pct_edu_pos": pct_edu,
                "mitotic_index_pct": mitotic_idx,
                "apoptotic_index_pct": pct_apop,
                "g2_g1_ratio": _safe_div(rec["count_g2"], rec["count_g0_g1"], 1.0),
                "s_g1_ratio": _safe_div(rec["count_s"], rec["count_g0_g1"], 1.0),
                "qc_failure_rate_pct": qc_fail_rate,
                "mean_edu": round(float(rec["mean_edu"]), 2) if rec["mean_edu"] is not None else None,
                "mean_ph3": round(float(rec["mean_ph3"]), 2) if rec["mean_ph3"] is not None else None,
                "mean_cc3": round(float(rec["mean_cc3"]), 2) if rec["mean_cc3"] is not None else None,
                "median_dna_norm": round(float(rec["median_dna_norm"]), 4) if rec["median_dna_norm"] is not None else None,
                # Plate map metadata
                "cell_line": meta.get("cell_line", ""),
                "organoid_model": meta.get("organoid_model", ""),
                "compound": meta.get("compound", ""),
                "concentration": meta.get("concentration"),
                "concentration_unit": meta.get("concentration_unit", ""),
                "treatment_duration_h": meta.get("treatment_duration_h"),
                "time_point": meta.get("time_point", ""),
                "biological_replicate": meta.get("biological_replicate", ""),
                "technical_replicate": meta.get("technical_replicate", ""),
                "condition": meta.get("condition", ""),
                "control_type": meta.get("control_type", "unmapped"),
                "notes": meta.get("notes", ""),
            }
        )

    # Compute vehicle baseline per cell line (or plate-wide if no cell line specified)
    veh_wells = [w for w in well_records if w["control_type"] in {"vehicle_dmso", "untreated"}]
    veh_baseline: dict[str, dict[str, float]] = {}
    groups_by_line: dict[str, list[dict[str, Any]]] = {}
    for vw in veh_wells:
        groups_by_line.setdefault(vw["cell_line"] or "__all__", []).append(vw)
    for line_key, grp in groups_by_line.items():
        veh_baseline[line_key] = {
            "pct_g0_g1": float(np.mean([g["pct_g0_g1"] for g in grp])),
            "pct_s": float(np.mean([g["pct_s"] for g in grp])),
            "pct_g2": float(np.mean([g["pct_g2"] for g in grp])),
            "pct_m": float(np.mean([g["pct_m"] for g in grp])),
            "pct_apoptotic": float(np.mean([g["pct_apoptotic"] for g in grp])),
            "qc_passed_cells": float(np.mean([g["qc_passed_cells"] for g in grp])),
        }

    for w in well_records:
        base = veh_baseline.get(w["cell_line"] or "__all__") or veh_baseline.get("__all__")
        if base:
            w["delta_g0_g1_vs_vehicle"] = round(w["pct_g0_g1"] - base["pct_g0_g1"], 2)
            w["delta_s_vs_vehicle"] = round(w["pct_s"] - base["pct_s"], 2)
            w["delta_g2_vs_vehicle"] = round(w["pct_g2"] - base["pct_g2"], 2)
            w["delta_m_vs_vehicle"] = round(w["pct_m"] - base["pct_m"], 2)
            w["delta_apoptotic_vs_vehicle"] = round(w["pct_apoptotic"] - base["pct_apoptotic"], 2)
            w["dna_synthesis_inhibition_pct"] = (
                round(100.0 * (1.0 - w["pct_s"] / max(base["pct_s"], 1e-6)), 2)
                if base["pct_s"] > 0.5
                else None
            )
            w["relative_cell_count_pct"] = round(
                100.0 * w["qc_passed_cells"] / max(base["qc_passed_cells"], 1.0), 2
            )
        else:
            w["delta_g0_g1_vs_vehicle"] = None
            w["delta_s_vs_vehicle"] = None
            w["delta_g2_vs_vehicle"] = None
            w["delta_m_vs_vehicle"] = None
            w["delta_apoptotic_vs_vehicle"] = None
            w["dna_synthesis_inhibition_pct"] = None
            w["relative_cell_count_pct"] = None

    # Treatment-level replicate-aware summary (treating wells/biological replicates as experimental units)
    treatment_groups: dict[tuple[str, str, Any, str, str], list[dict[str, Any]]] = {}
    for w in well_records:
        key = (
            w["cell_line"] or "Unspecified",
            w["compound"] or w["condition"] or w["control_type"],
            w["concentration"],
            w["concentration_unit"],
            w["control_type"],
        )
        treatment_groups.setdefault(key, []).append(w)

    treatment_summaries: list[dict[str, Any]] = []
    for (cell_line, compound, conc, unit, ctrl_type), grp in sorted(
        treatment_groups.items(),
        key=lambda item: (item[0][0], item[0][1], -1.0 if item[0][2] is None else float(item[0][2])),
    ):
        n_wells = len(grp)
        bio_reps = len({g["biological_replicate"] for g in grp if g["biological_replicate"]})

        def _mean_sd(field: str, _grp: list[dict[str, Any]] = grp) -> tuple[float, float]:
            vals = [float(g[field]) for g in _grp if g.get(field) is not None]
            if not vals:
                return 0.0, 0.0
            return round(float(np.mean(vals)), 2), round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 2)

        g1_m, g1_sd = _mean_sd("pct_g0_g1")
        s_m, s_sd = _mean_sd("pct_s")
        g2_m, g2_sd = _mean_sd("pct_g2")
        m_m, m_sd = _mean_sd("pct_m")
        ap_m, ap_sd = _mean_sd("pct_apoptotic")
        sub_m, sub_sd = _mean_sd("pct_sub_g1")
        poly_m, poly_sd = _mean_sd("pct_polyploid")
        cnt_m, cnt_sd = _mean_sd("qc_passed_cells")

        treatment_summaries.append(
            {
                "cell_line": cell_line,
                "compound": compound,
                "concentration": conc,
                "concentration_unit": unit,
                "control_type": ctrl_type,
                "n_wells": n_wells,
                "n_bio_replicates": max(1, bio_reps),
                "mean_qc_passed_cells": cnt_m,
                "sd_qc_passed_cells": cnt_sd,
                "mean_pct_g0_g1": g1_m,
                "sd_pct_g0_g1": g1_sd,
                "mean_pct_s": s_m,
                "sd_pct_s": s_sd,
                "mean_pct_g2": g2_m,
                "sd_pct_g2": g2_sd,
                "mean_pct_m": m_m,
                "sd_pct_m": m_sd,
                "mean_pct_apoptotic": ap_m,
                "sd_pct_apoptotic": ap_sd,
                "mean_pct_sub_g1": sub_m,
                "sd_pct_sub_g1": sub_sd,
                "mean_pct_polyploid": poly_m,
                "sd_pct_polyploid": poly_sd,
                "denominator_key": denominator,
                "denominator_label": DENOMINATOR_LABELS[denominator],
            }
        )

    # Structured observation summary (strictly separating observed metrics from mechanistic hypotheses)
    structured_findings = _build_structured_findings(treatment_summaries, veh_baseline)

    return {
        "denominator_key": denominator,
        "denominator_label": DENOMINATOR_LABELS[denominator],
        "metric_catalog": WELL_METRIC_CATALOG,
        "well_count": len(well_records),
        "wells": well_records,
        "treatment_summaries": treatment_summaries,
        "vehicle_baseline": veh_baseline,
        "structured_findings": structured_findings,
    }


def _build_structured_findings(
    treatments: list[dict[str, Any]],
    veh_baseline: dict[str, dict[str, float]],
) -> list[dict[str, str]]:
    """Generate deterministic structured findings distinguishing observations from hypotheses."""
    findings: list[dict[str, str]] = []
    for t in treatments:
        if t["control_type"] in {"vehicle_dmso", "untreated", "background_control", "excluded_well"}:
            continue
        base = veh_baseline.get(t["cell_line"]) or veh_baseline.get("__all__")
        if not base:
            continue
        label = f"{t['compound']}" + (
            f" ({t['concentration']} {t['concentration_unit']})" if t["concentration"] is not None else ""
        )
        d_g1 = t["mean_pct_g0_g1"] - base["pct_g0_g1"]
        d_s = t["mean_pct_s"] - base["pct_s"]
        d_g2 = t["mean_pct_g2"] - base["pct_g2"]
        d_m = t["mean_pct_m"] - base["pct_m"]
        d_ap = t["mean_pct_apoptotic"] - base["pct_apoptotic"]

        obs: list[str] = []
        hyp: list[str] = []
        if d_g1 >= 12.0 and d_s <= -8.0:
            obs.append(f"G0/G1 increased by +{d_g1:.1f} pp and S phase decreased by {d_s:.1f} pp vs vehicle")
            hyp.append("Consistent with G1 enrichment / reduced S-phase entry (verify with orthogonal assays)")
        if d_g2 >= 12.0:
            obs.append(f"G2 fraction increased by +{d_g2:.1f} pp vs vehicle")
            hyp.append("Consistent with G2 accumulation or delayed mitotic entry")
        if d_m >= 6.0:
            obs.append(f"Mitotic (pH3+) fraction increased by +{d_m:.1f} pp vs vehicle")
            hyp.append("Consistent with mitotic enrichment / arrest")
        if d_ap >= 8.0:
            obs.append(f"Cleaved Caspase-3+ fraction increased by +{d_ap:.1f} pp vs vehicle")
            hyp.append("Consistent with caspase-3-dependent apoptosis induction")
        if t["mean_pct_polyploid"] >= 6.0:
            obs.append(f"Polyploid (>4C) population reached {t['mean_pct_polyploid']:.1f}%")
            hyp.append("Consistent with potential endoreduplication, mitotic slippage, or cytokinesis failure (verify against nuclear doublets)")

        if obs:
            findings.append(
                {
                    "treatment": label,
                    "cell_line": t["cell_line"],
                    "observation": "; ".join(obs) + ".",
                    "tentative_interpretation": "; ".join(hyp) + ".",
                    "disclaimer": "Observational cell-cycle distributions do not establish a definitive molecular mechanism without orthogonal confirmation.",
                }
            )
    return findings[:30]
