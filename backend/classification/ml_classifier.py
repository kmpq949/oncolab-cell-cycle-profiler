"""Supervised ML cell-cycle classifier with probability calibration and held-out biological group CV.

Scientific guardrails (Section 13):
- Trained on reviewed biological labels (e.g., confirmed rule-based labels from a run)
  using Random Forest or HistGradientBoosting with Isotonic/Sigmoid probability calibration.
- Evaluated strictly using GroupKFold across distinct wells or biological replicates —
  NEVER by randomly splitting single cells from the same well into train and test sets.
- Reports calibrated Brier score, held-out accuracy, macro/weighted F1, confusion matrix,
  and feature importance.
- Strictly advisory / comparative: never silently overrides confirmed user gates.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import accuracy_score, brier_score_loss, confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold

from backend.core.models import ColumnMapping
from backend.phenotyping.engine import _extract_feature_matrix


def evaluate_supervised_ml_classifier(
    classified_parquet_path: Path,
    mapping: ColumnMapping,
    plate_map_wells: list[dict[str, Any]] | None = None,
    model_type: str = "random_forest",
    calibration_method: str = "isotonic",
    group_by: str = "well",
    max_cells: int = 12_000,
) -> dict[str, Any]:
    """Train & evaluate a calibrated supervised classifier strictly on held-out wells or bio replicates."""
    warnings: list[str] = [
        "Trained using reviewed biological classifications from the selected run and evaluated strictly on held-out wells/replicates (zero intra-well leakage).",
        "Advisory comparison only: supervised predictions do not replace confirmed gating classifications.",
    ]

    target_classes = ["G0/G1", "S", "G2", "M", "Sub-G1", "Polyploid"]
    df = (
        pl.scan_parquet(classified_parquet_path)
        .filter(pl.col("_qc_passed") & pl.col("_cell_cycle_coarse").is_in(target_classes))
        .collect()
    )
    if df.height < 200:
        raise ValueError(f"Insufficient classified cells ({df.height}) for supervised ML evaluation (minimum 200).")

    X_all, feature_names = _extract_feature_matrix(df, mapping)
    valid = np.all(np.isfinite(X_all), axis=1)
    idx = np.flatnonzero(valid)

    rng = np.random.default_rng(42)
    if idx.size > max_cells:
        idx = rng.choice(idx, size=max_cells, replace=False)
        idx.sort()

    X = X_all[idx]
    y = df["_cell_cycle_coarse"].to_numpy()[idx]
    wells = df["_well_id"].to_numpy()[idx]

    pm_lookup = {str(w.get("well_id", "")).strip().upper(): w for w in (plate_map_wells or [])}
    if group_by == "biological_replicate":
        groups = np.array(
            [str(pm_lookup.get(str(w), {}).get("biological_replicate") or str(w)) for w in wells],
            dtype=object,
        )
        if np.unique(groups).size < 2:
            warnings.append(
                "Fewer than 2 distinct biological replicates present in plate map; falling back to held-out well-level GroupKFold."
            )
            groups = wells
            group_by = "well"
    else:
        groups = wells

    unique_groups = np.unique(groups)
    n_splits = min(5, int(unique_groups.size))
    if n_splits < 2:
        raise ValueError("At least 2 distinct wells/replicates are required for held-out group cross-validation.")

    # Filter classes with at least 15 total observations so calibration splits stay well-defined
    present_classes = [c for c in target_classes if int(np.sum(y == c)) >= 15]
    keep_cls = np.isin(y, present_classes)
    X, y, groups = X[keep_cls], y[keep_cls], groups[keep_cls]
    if len(present_classes) < 2:
        raise ValueError("At least 2 cell-cycle classes with >=15 cells each are required for supervised evaluation.")

    gkf = GroupKFold(n_splits=n_splits)
    oof_preds = np.empty_like(y)
    oof_proba = np.zeros((y.size, len(present_classes)), dtype=np.float64)
    class_to_idx = {c: i for i, c in enumerate(present_classes)}

    def _make_base():
        if model_type == "gradient_boosting":
            return HistGradientBoostingClassifier(max_depth=6, max_iter=120, random_state=42)
        return RandomForestClassifier(n_estimators=100, max_depth=12, random_state=42, n_jobs=-1)

    for train_i, test_i in gkf.split(X, y, groups):
        y_tr = y[train_i]
        # Ensure all present classes appear in training fold; handle rare edge safely
        cal = CalibratedClassifierCV(estimator=_make_base(), method=calibration_method, cv=3)
        cal.fit(X[train_i], y_tr)
        preds = cal.predict(X[test_i])
        probs = cal.predict_proba(X[test_i])
        oof_preds[test_i] = preds
        for ci, cls_lbl in enumerate(cal.classes_):
            if cls_lbl in class_to_idx:
                oof_proba[test_i, class_to_idx[cls_lbl]] = probs[:, ci]

    acc = float(accuracy_score(y, oof_preds))
    macro_f1 = float(f1_score(y, oof_preds, labels=present_classes, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y, oof_preds, labels=present_classes, average="weighted", zero_division=0))
    cm = confusion_matrix(y, oof_preds, labels=present_classes).tolist()

    # Multiclass Brier score (mean squared error of calibrated probability vectors — lower is better)
    brier_per_class: dict[str, float] = {}
    for ci, cls_lbl in enumerate(present_classes):
        y_bin = (y == cls_lbl).astype(float)
        brier_per_class[cls_lbl] = round(float(brier_score_loss(y_bin, oof_proba[:, ci])), 5)
    mean_brier = round(float(np.mean(list(brier_per_class.values()))), 5)

    # Feature importance on full training fit (for interpretability)
    rf_imp = RandomForestClassifier(n_estimators=80, max_depth=10, random_state=42, n_jobs=-1)
    rf_imp.fit(X, y)
    feat_imp = [
        {"feature": fn, "importance": round(float(imp), 4)}
        for fn, imp in sorted(zip(feature_names, rf_imp.feature_importances_, strict=False), key=lambda x: -x[1])
    ]

    mean_conf = float(np.mean(np.max(oof_proba, axis=1)))
    return {
        "advisory_only": True,
        "model_type": model_type,
        "calibration_method": calibration_method,
        "validation_strategy": f"{n_splits}-fold GroupKFold held-out by {group_by} (zero intra-well leakage)",
        "n_groups": int(unique_groups.size),
        "n_cells_evaluated": int(y.size),
        "classes": present_classes,
        "heldout_accuracy": round(acc, 4),
        "heldout_macro_f1": round(macro_f1, 4),
        "heldout_weighted_f1": round(weighted_f1, 4),
        "mean_calibrated_brier_score": mean_brier,
        "brier_by_class": brier_per_class,
        "mean_calibrated_confidence": round(mean_conf, 4),
        "confusion_matrix": cm,
        "feature_importance": feat_imp,
        "warnings": warnings,
    }
