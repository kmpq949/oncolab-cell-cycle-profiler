"""Scientific validation runner on ground-truth synthetic 96-well and 384-well Harmony assays.

Measures real, reproducible classification accuracy, precision, recall, F1,
confusion matrices, population percentage MAE, DNA peak estimation error,
and pharmacology EC50 recovery against known ground-truth parameters.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from backend.classification.engine import classify_cells
from backend.core.models import ClassificationConfig, ColumnMapping, MarkerThresholdConfig, QCConfig
from backend.dna_calibration.engine import calibrate_dna_content
from backend.gating.thresholds import estimate_marker_thresholds
from backend.importers.harmony.parser import parse_harmony_txt_to_parquet
from backend.importers.mapping import suggest_column_mapping
from backend.pharmacology.fitting import run_pharmacology_analysis
from backend.plate_mapping.service import import_plate_map_file
from backend.quality_control.engine import compute_dna_raw_series, evaluate_single_cell_qc
from backend.statistics.summaries import compute_well_summaries

REPO_ROOT = Path(__file__).resolve().parents[1]


def validate_fixture(name: str, folder: Path, txt_name: str, pm_name: str, gt_name: str, plate_format: int, true_g1: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        pq_path = Path(tmp) / f"{name}.parquet"
        parsed = parse_harmony_txt_to_parquet(folder / txt_name, pq_path, dataset_id=f"val_{name}")
        df = pl.read_parquet(pq_path)
        gt = pl.read_csv(folder / gt_name)
        assert df.height == gt.height, f"Row count mismatch: {df.height} vs {gt.height}"

        mapping = ColumnMapping(**suggest_column_mapping(parsed["columns"])["suggested_mapping"])
        pm_wells = [w.model_dump() for w in import_plate_map_file(folder / pm_name)]
        ref_wells = [w["well_id"] for w in pm_wells if w["control_type"] in {"vehicle_dmso", "untreated"}]

        qc_passed, qc_reason, qc_summary = evaluate_single_cell_qc(df, mapping, QCConfig(), plate_format=plate_format)
        dna_raw, _, _ = compute_dna_raw_series(df, mapping)
        ref_mask = qc_passed & np.isin(df["_well_id"].to_numpy(), ref_wells)
        cal = calibrate_dna_content(dna_raw[ref_mask], reference_wells=ref_wells)

        qc_df = df.filter(pl.Series(qc_passed))
        thresholds: dict[str, MarkerThresholdConfig] = {}
        for m_key, col in [
            ("edu", mapping.edu_intensity),
            ("ph3", mapping.ph3_intensity),
            ("cc3", mapping.cc3_intensity),
        ]:
            vals = qc_df[col].cast(pl.Float64).to_numpy()
            est = estimate_marker_thresholds(vals, marker=m_key, transform="arcsinh", cofactor=150.0)
            rec = est["recommended_method"]
            thresholds[m_key] = MarkerThresholdConfig(
                marker=m_key,
                method=rec,
                transform="arcsinh",
                cofactor=150.0,
                threshold_transformed=est["candidates"][rec]["threshold_transformed"],
                threshold_raw=est["candidates"][rec]["threshold_raw"],
                frozen=True,
            )

        cls_cfg = ClassificationConfig(**cal["suggested_dna_boundaries"], subdivide_s_phase=True)
        classified_df, _ = classify_cells(df, mapping, qc_passed, qc_reason, cal["g1_peak_raw"], thresholds, cls_cfg)

        # Evaluate on true QC-passed biological cells
        true_qc = gt["true_qc"].to_numpy().astype(bool)
        true_phase = gt["true_phase"].to_numpy()
        pred_phase = classified_df["_cell_cycle_coarse"].to_numpy()
        true_apop = gt["true_apop"].to_numpy()
        pred_apop = classified_df["_apoptosis_status"].to_numpy()

        # Cell-cycle classification accuracy on biologically valid cells passing QC
        eval_mask = true_qc & qc_passed
        core_labels = ["G0/G1", "S", "G2", "M", "Sub-G1", "Polyploid", "Intermediate_DNA_EdU_Neg"]
        y_true = true_phase[eval_mask]
        y_pred = pred_phase[eval_mask]
        phase_acc = float(accuracy_score(y_true, y_pred))
        phase_macro_f1 = float(f1_score(y_true, y_pred, labels=core_labels, average="macro", zero_division=0))
        phase_weighted_f1 = float(f1_score(y_true, y_pred, labels=core_labels, average="weighted", zero_division=0))
        phase_report = classification_report(y_true, y_pred, labels=core_labels, output_dict=True, zero_division=0)
        cm = confusion_matrix(y_true, y_pred, labels=core_labels).tolist()

        # Apoptosis accuracy
        apop_acc = float(accuracy_score(true_apop[eval_mask], pred_apop[eval_mask]))
        apop_f1 = float(
            f1_score(
                true_apop[eval_mask] == "Apoptotic (CC3+)",
                pred_apop[eval_mask] == "Apoptotic (CC3+)",
                zero_division=0,
            )
        )

        # QC sensitivity/specificity against synthetic doublets/fragments/NaNs
        qc_acc = float(accuracy_score(true_qc, qc_passed))

        # DNA peak error
        g1_rel_err_pct = abs(cal["g1_peak_raw"] - true_g1) / true_g1 * 100.0
        g2_ratio_err = abs(cal["g2_to_g1_ratio"] - 2.0)

        # Population percentage MAE across main phases
        pop_errors: dict[str, float] = {}
        for lbl in ["G0/G1", "S", "G2", "M", "Sub-G1", "Polyploid"]:
            t_pct = 100.0 * float(np.mean(y_true == lbl))
            p_pct = 100.0 * float(np.mean(y_pred == lbl))
            pop_errors[lbl] = round(abs(p_pct - t_pct), 3)

        # Pharmacology EC50 recovery
        cls_pq = Path(tmp) / f"cls_{name}.parquet"
        classified_df.write_parquet(cls_pq)
        summ = compute_well_summaries(cls_pq, mapping, plate_map_wells=pm_wells, denominator="qc_passed")

        ec50_checks: list[dict[str, Any]] = []
        for comp, ep, direction, true_ec50_nM in [
            ("Palbociclib", "pct_s", "decreasing", 120.0),
            ("RO-3306", "pct_g2", "increasing", 1500.0),
            ("Nocodazole", "pct_m", "increasing", 45.0),
            ("Staurosporine", "pct_apoptotic", "increasing", 80.0),
        ]:
            pharm = run_pharmacology_analysis(
                summ["wells"], endpoint=ep, model="4pl", direction=direction, compounds=[comp]
            )
            if pharm["fits"]:
                f = pharm["fits"][0]
                est_nM = f.get("relative_ec50_nM")
                fold_err = (est_nM / true_ec50_nM) if est_nM else None
                ec50_checks.append(
                    {
                        "compound": comp,
                        "endpoint": ep,
                        "true_ec50_nM": true_ec50_nM,
                        "estimated_ec50_nM": est_nM,
                        "fold_ratio": round(fold_err, 3) if fold_err else None,
                        "r_squared": f.get("r_squared"),
                    }
                )

        return {
            "fixture": name,
            "plate_format": plate_format,
            "total_cells": df.height,
            "qc_accuracy": round(qc_acc, 4),
            "dna_g1_peak_estimated": cal["g1_peak_raw"],
            "dna_g1_peak_true": true_g1,
            "dna_g1_rel_error_pct": round(g1_rel_err_pct, 3),
            "dna_g2_g1_ratio": cal["g2_to_g1_ratio"],
            "dna_g2_ratio_abs_error": round(g2_ratio_err, 4),
            "phase_accuracy": round(phase_acc, 4),
            "phase_macro_f1": round(phase_macro_f1, 4),
            "phase_weighted_f1": round(phase_weighted_f1, 4),
            "apoptosis_accuracy": round(apop_acc, 4),
            "apoptosis_f1": round(apop_f1, 4),
            "population_pct_abs_errors": pop_errors,
            "per_phase_metrics": {
                lbl: {
                    "precision": round(phase_report[lbl]["precision"], 4),
                    "recall": round(phase_report[lbl]["recall"], 4),
                    "f1": round(phase_report[lbl]["f1-score"], 4),
                    "support": int(phase_report[lbl]["support"]),
                }
                for lbl in core_labels
            },
            "confusion_matrix_labels": core_labels,
            "confusion_matrix": cm,
            "pharmacology_ec50_recovery": ec50_checks,
        }


def main() -> None:
    examples = REPO_ROOT / "examples"
    res96 = validate_fixture(
        "synthetic_96well",
        examples / "synthetic_96well",
        "harmony_96well_synthetic.txt",
        "plate_map_96well.csv",
        "ground_truth_96well.csv",
        plate_format=96,
        true_g1=1.20e6,
    )
    res384 = validate_fixture(
        "synthetic_384well",
        examples / "synthetic_384well",
        "harmony_384well_synthetic.txt",
        "plate_map_384well.csv",
        "ground_truth_384well.csv",
        plate_format=384,
        true_g1=1.15e6,
    )
    report = {"synthetic_96well": res96, "synthetic_384well": res384}
    out_json = REPO_ROOT / "validation" / "validation_results.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
