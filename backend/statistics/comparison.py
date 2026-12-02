"""Multi-plate and cross-version analysis run comparison engine.

Supports comparing:
- Multiple plates / biological replicates within an experiment
- Multiple gate/threshold versions of the same dataset

Explicitly audits calibration strategy consistency (DNA strategy, G1/G2 peak drift,
threshold transform consistency) and computes treatment-level deltas, replicate CV%,
and Pearson/Spearman concordance across matched treatments.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import pearsonr, spearmanr


def compare_runs_payload(
    run_items: list[dict[str, Any]],
    endpoint: str = "pct_s",
) -> dict[str, Any]:
    """Compare 2 or more classified runs (with precomputed summary payloads).

    Each entry in ``run_items`` should contain:
        ``{"run": run_record, "dataset": dataset_record, "summary": summary_payload}``
    """
    if len(run_items) < 2:
        raise ValueError("Select at least 2 analysis runs to compare.")

    warnings: list[str] = []

    # 1. Calibration & methodology consistency audit
    dna_strategies = {
        (item["run"].get("qc_summary") or {}).get("dna_strategy", "unknown") for item in run_items
    }
    if len(dna_strategies) > 1:
        warnings.append(
            f"Runs used differing DNA-content measurement strategies ({sorted(dna_strategies)}). "
            "Comparing integrated DAPI against mean-DAPI fallback runs is not scientifically equivalent."
        )

    transforms_edu = {
        ((item["run"].get("thresholds") or {}).get("edu") or {}).get("transform") for item in run_items
    }
    if len(transforms_edu) > 1:
        warnings.append(
            f"EdU intensity transforms differ across compared runs ({sorted(str(t) for t in transforms_edu)})."
        )

    g1_peaks = [
        float((item["run"].get("dna_calibration") or {}).get("g1_peak_raw") or 0.0)
        for item in run_items
    ]
    positive_g1 = [g for g in g1_peaks if g > 0]
    g1_drift_pct = 0.0
    if len(positive_g1) >= 2:
        g1_drift_pct = round(100.0 * (max(positive_g1) - min(positive_g1)) / max(min(positive_g1), 1e-9), 2)
        if g1_drift_pct > 15.0:
            warnings.append(
                f"Substantial inter-plate/batch raw DAPI G1 peak shift detected ({g1_drift_pct:.1f}% spread). "
                "Verify batch-specific reference calibration was applied to each plate."
            )

    # 2. Per-run overview table
    run_overviews: list[dict[str, Any]] = []
    for item in run_items:
        r = item["run"]
        ds = item["dataset"]
        s = item["summary"]
        qc = r.get("qc_summary") or {}
        dna = r.get("dna_calibration") or {}
        cls = r.get("classification_summary") or {}
        pcts = cls.get("percentages") or {}
        run_overviews.append(
            {
                "run_id": r["id"],
                "run_label": f"v{r['version_number']} — {r['name']}",
                "dataset_name": ds["name"],
                "plate_format": ds.get("plate_format"),
                "total_cells": qc.get("total_cells", 0),
                "qc_passed_cells": qc.get("qc_passed_cells", 0),
                "qc_pass_rate_pct": qc.get("qc_pass_rate_pct", 0.0),
                "g1_peak_raw": dna.get("g1_peak_raw"),
                "g2_to_g1_ratio": dna.get("g2_to_g1_ratio"),
                "pct_g0_g1": pcts.get("G0/G1", 0.0),
                "pct_s": pcts.get("S", 0.0),
                "pct_g2": pcts.get("G2", 0.0),
                "pct_m": pcts.get("M", 0.0),
                "pct_apoptotic": pcts.get("Apoptotic (CC3+)", 0.0),
                "denominator_label": s.get("denominator_label", "QC-passed cells"),
            }
        )

    # 3. Matched treatment matrix across runs
    # Map endpoint key (e.g. 'pct_s') to treatment summary field ('mean_pct_s')
    trt_field_map = {
        "pct_g0_g1": "mean_pct_g0_g1",
        "pct_s": "mean_pct_s",
        "pct_g2": "mean_pct_g2",
        "pct_m": "mean_pct_m",
        "pct_apoptotic": "mean_pct_apoptotic",
        "pct_sub_g1": "mean_pct_sub_g1",
        "pct_polyploid": "mean_pct_polyploid",
        "qc_passed_cells": "mean_qc_passed_cells",
    }
    t_field = trt_field_map.get(endpoint, "mean_pct_s")

    def _trt_key(t: dict[str, Any]) -> str:
        c = "" if t.get("concentration") is None else f" @ {t['concentration']} {t.get('concentration_unit', '')}".strip()
        return f"{t.get('compound') or t.get('control_type')}{(' ' + c) if c else ''}"

    per_run_trt: list[dict[str, float]] = []
    all_keys: list[str] = []
    seen_keys: set[str] = set()
    for item in run_items:
        m: dict[str, float] = {}
        for t in item["summary"].get("treatment_summaries", []):
            k = _trt_key(t)
            m[k] = float(t.get(t_field, 0.0))
            if k not in seen_keys:
                seen_keys.add(k)
                all_keys.append(k)
        per_run_trt.append(m)

    matched_rows: list[dict[str, Any]] = []
    cv_list: list[float] = []
    for k in all_keys:
        vals = [m.get(k) for m in per_run_trt]
        present = [v for v in vals if v is not None]
        mean_v = float(np.mean(present)) if present else 0.0
        sd_v = float(np.std(present, ddof=1)) if len(present) > 1 else 0.0
        cv_v = (100.0 * sd_v / abs(mean_v)) if len(present) > 1 and abs(mean_v) > 1e-6 else None
        if cv_v is not None:
            cv_list.append(cv_v)
        delta_first_last = (
            round(vals[-1] - vals[0], 3) if (vals[0] is not None and vals[-1] is not None) else None
        )
        row: dict[str, Any] = {
            "treatment": k,
            "values_by_run": {
                run_overviews[idx]["run_label"]: (round(v, 3) if v is not None else None)
                for idx, v in enumerate(vals)
            },
            "mean_across_runs": round(mean_v, 3),
            "sd_across_runs": round(sd_v, 3),
            "cv_pct": round(cv_v, 2) if cv_v is not None else None,
            "delta_last_minus_first": delta_first_last,
            "n_runs_present": len(present),
        }
        matched_rows.append(row)

    # 4. Pairwise concordance between first two runs on matched treatments
    concordance: dict[str, Any] = {}
    paired_a: list[float] = []
    paired_b: list[float] = []
    for k in all_keys:
        va = per_run_trt[0].get(k)
        vb = per_run_trt[1].get(k)
        if va is not None and vb is not None:
            paired_a.append(va)
            paired_b.append(vb)
    if len(paired_a) >= 3:
        arr_a = np.array(paired_a, dtype=np.float64)
        arr_b = np.array(paired_b, dtype=np.float64)
        if np.std(arr_a) > 1e-9 and np.std(arr_b) > 1e-9:
            pr, pp = pearsonr(arr_a, arr_b)
            sr, sp = spearmanr(arr_a, arr_b)
            concordance = {
                "run_a": run_overviews[0]["run_label"],
                "run_b": run_overviews[1]["run_label"],
                "n_matched_treatments": len(paired_a),
                "pearson_r": round(float(pr), 4),
                "pearson_p": float(pp),
                "spearman_rho": round(float(sr), 4),
                "spearman_p": float(sp),
                "mean_abs_diff": round(float(np.mean(np.abs(arr_a - arr_b))), 3),
            }

    return {
        "endpoint": endpoint,
        "runs_compared": len(run_items),
        "g1_peak_spread_pct": g1_drift_pct,
        "median_inter_run_cv_pct": round(float(np.median(cv_list)), 2) if cv_list else None,
        "run_overviews": run_overviews,
        "concordance": concordance,
        "matched_treatments": matched_rows,
        "warnings": warnings,
    }
