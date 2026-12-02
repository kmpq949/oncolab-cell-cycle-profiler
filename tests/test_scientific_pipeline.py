"""Scientific unit tests for QC, DNA calibration, thresholds, gating, classification, summaries, and pharmacology."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from backend.classification.engine import classify_cells
from backend.core.models import (
    ClassificationConfig,
    ColumnMapping,
    GateDefinition,
    MarkerThresholdConfig,
    QCConfig,
)
from backend.dna_calibration.engine import calibrate_dna_content
from backend.gating.gates import evaluate_gates
from backend.gating.thresholds import estimate_marker_thresholds
from backend.importers.harmony.parser import parse_harmony_txt_to_parquet
from backend.importers.mapping import suggest_column_mapping
from backend.pharmacology.fitting import fit_dose_response_series, run_pharmacology_analysis
from backend.plate_mapping.service import import_plate_map_file
from backend.quality_control.engine import compute_dna_raw_series, evaluate_single_cell_qc
from backend.statistics.summaries import compute_well_summaries

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.scientific
def test_end_to_end_scientific_pipeline_on_96well(tmp_path: Path) -> None:
    txt = EXAMPLES_DIR / "synthetic_96well" / "harmony_96well_synthetic.txt"
    pm_csv = EXAMPLES_DIR / "synthetic_96well" / "plate_map_96well.csv"
    pq_path = tmp_path / "96.parquet"
    parsed = parse_harmony_txt_to_parquet(txt, pq_path, dataset_id="sci96test")
    df = pl.read_parquet(pq_path)

    mapping = ColumnMapping(**suggest_column_mapping(parsed["columns"])["suggested_mapping"])
    pm_wells = [w.model_dump() for w in import_plate_map_file(pm_csv)]
    ref_wells = [w["well_id"] for w in pm_wells if w["control_type"] in {"vehicle_dmso", "untreated"}]

    # 1. Non-destructive QC preserves every record
    qc_passed, qc_reason, qc_summary = evaluate_single_cell_qc(df, mapping, QCConfig(), plate_format=96)
    assert len(qc_passed) == df.height
    assert qc_summary["total_cells"] == df.height
    assert qc_summary["qc_pass_rate_pct"] > 90.0
    assert qc_summary["reason_counts"].get("POTENTIAL_DOUBLET", 0) > 0
    assert qc_summary["reason_counts"].get("NUCLEAR_FRAGMENT", 0) > 0

    # 2. DNA calibration on reference wells recovers G1 ~ 1.20e6 and G2/G1 ~ 2.0
    dna_raw, _, _ = compute_dna_raw_series(df, mapping)
    ref_mask = qc_passed & np.isin(df["_well_id"].to_numpy(), ref_wells)
    cal = calibrate_dna_content(dna_raw[ref_mask], reference_wells=ref_wells)
    assert cal["two_peak_supported"] is True
    assert abs(cal["g1_peak_raw"] - 1.20e6) / 1.20e6 < 0.05
    assert 1.85 <= cal["g2_to_g1_ratio"] <= 2.15

    # 3. Marker threshold estimation across all 3 markers
    qc_df = df.filter(pl.Series(qc_passed))
    thresholds: dict[str, MarkerThresholdConfig] = {}
    for m_key, col in [
        ("edu", mapping.edu_intensity),
        ("ph3", mapping.ph3_intensity),
        ("cc3", mapping.cc3_intensity),
    ]:
        vals = qc_df[col].cast(pl.Float64).to_numpy()
        est = estimate_marker_thresholds(vals, marker=m_key, transform="arcsinh", cofactor=150.0)
        assert {"neg_control_percentile", "mad", "otsu", "gmm"}.issubset(est["candidates"].keys())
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

    # 4. Biologically constrained classification
    cls_cfg = ClassificationConfig(**cal["suggested_dna_boundaries"], subdivide_s_phase=True)
    classified_df, cls_sum = classify_cells(
        df=df,
        mapping=mapping,
        qc_passed=qc_passed,
        qc_reason=qc_reason,
        g1_peak_raw=cal["g1_peak_raw"],
        thresholds=thresholds,
        cfg=cls_cfg,
    )
    assert classified_df.height == df.height
    assert {"_cell_cycle_phase", "_apoptosis_status", "_mutually_exclusive_state", "_classification_reason"}.issubset(
        set(classified_df.columns)
    )
    # Independent apoptosis check: verify some cells are simultaneously G0/G1 or G2 AND Apoptotic (CC3+)
    g1_and_apop = classified_df.filter(
        (pl.col("_cell_cycle_coarse") == "G0/G1") & (pl.col("_apoptosis_status") == "Apoptotic (CC3+)")
    ).height
    assert g1_and_apop > 20

    # 5. Gates evaluation (range + rectangle + polygon + boolean)
    gates = [
        GateDefinition(id="g1", name="G1 DNA", gate_type="range", x_feature="_dna_norm", x_min=0.7, x_max=1.3),
        GateDefinition(id="edu_hi", name="EdU+", gate_type="rectangle", x_feature="_dna_norm", y_feature="edu", y_transform="arcsinh", x_min=0.7, x_max=2.4, y_min=thresholds["edu"].threshold_transformed, y_max=8.0),
        GateDefinition(id="poly", name="Poly S", gate_type="polygon", x_feature="_dna_norm", y_feature="edu", y_transform="arcsinh", polygon=[(0.7, 2.0), (2.3, 2.0), (2.3, 6.0), (0.7, 6.0)]),
        GateDefinition(id="bool_or", name="G1 or S", gate_type="boolean", boolean_op="OR", operand_gate_ids=["g1", "edu_hi"]),
    ]
    _, gate_stats = evaluate_gates(classified_df, gates, mapping=mapping, g1_peak=cal["g1_peak_raw"], eligible_mask=qc_passed)
    assert len(gate_stats) == 4
    assert gate_stats[3]["count"] >= gate_stats[0]["count"]

    # 6. Well-level DuckDB summaries across all 4 denominators
    cls_pq = tmp_path / "classified_96.parquet"
    classified_df.write_parquet(cls_pq)
    for denom in ("all_detected", "qc_passed", "non_apoptotic", "classifiable"):
        summ = compute_well_summaries(cls_pq, mapping, plate_map_wells=pm_wells, denominator=denom)
        assert summ["well_count"] == 96
        assert summ["denominator_key"] == denom

    summ_qc = compute_well_summaries(cls_pq, mapping, plate_map_wells=pm_wells, denominator="qc_passed")
    well_map = {w["well_id"]: w for w in summ_qc["wells"]}
    # Verify expected biological phenotypes in synthetic reference wells
    assert well_map["A07"]["pct_g0_g1"] > 75.0  # Palbociclib G1 arrest
    assert well_map["A09"]["pct_m"] > 30.0  # Nocodazole mitotic arrest
    assert well_map["A11"]["pct_apoptotic"] > 55.0  # Staurosporine apoptosis

    # 7. Pharmacology 4PL fitting recovers known Palbociclib S-phase IC50 (~120 nM)
    pharm = run_pharmacology_analysis(summ_qc["wells"], endpoint="pct_s", model="4pl", direction="decreasing")
    palbo = next(f for f in pharm["fits"] if f["compound"] == "Palbociclib")
    assert palbo["fit_succeeded"] is True
    assert 60.0 <= palbo["relative_ec50_nM"] <= 240.0  # True EC50 = 120 nM
    assert palbo["r_squared"] > 0.85


@pytest.mark.unit
def test_pharmacology_guardrails_unreached_threshold_and_gi50() -> None:
    # Flat response from 85% down to 70% — never crosses absolute threshold of 50%
    concs = np.array([0.001, 0.01, 0.1, 1.0, 10.0, 100.0])
    resp = np.array([85.0, 84.0, 82.0, 78.0, 72.0, 70.0])
    fit = fit_dose_response_series(concs, resp, model="4pl", direction="decreasing", absolute_threshold=50.0)
    assert fit["absolute_threshold_reached"] is False
    assert fit["absolute_potency_uM"] is None
    assert "not computed" in fit["gi50_status"].lower()


@pytest.mark.unit
def test_unimodal_dna_calibration_does_not_force_two_peaks() -> None:
    rng = np.random.default_rng(7)
    unimodal = rng.normal(1.0e6, 0.08e6, size=1000)
    cal = calibrate_dna_content(unimodal)
    assert cal["two_peak_supported"] is False
    assert cal["model_status"] == "unimodal_or_unresolved"
    assert len(cal["warnings"]) >= 1
