"""Comprehensive v0.2.0 tests: Harmony format variants, batch import, multi-plate comparison,
publication figures (SVG/PDF/PNG/TIFF), T0 GI50/GR50, and Section 25 biological edge cases.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.classification.engine import classify_cells
from backend.core.database import init_db
from backend.core.models import (
    ClassificationConfig,
    ColumnMapping,
    MarkerThresholdConfig,
    QCConfig,
)
from backend.dna_calibration.engine import calibrate_dna_content
from backend.gating.thresholds import estimate_marker_thresholds
from backend.importers.harmony.parser import inspect_harmony_txt, parse_harmony_txt_to_parquet
from backend.pharmacology.fitting import fit_dose_response_series
from backend.quality_control.engine import evaluate_single_cell_qc


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ONCOLAB_DATA_DIR", str(tmp_path / "oncolab_v02"))
    init_db()
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------------------
# 1. Harmony Format Variation Regression Tests
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_harmony_utf16le_no_data_marker_and_zero_based_coords(tmp_path: Path) -> None:
    """Test Harmony-style UTF-16LE export without [Data] marker and 0-based Row/Col."""
    p = tmp_path / "harmony_v49_utf16.txt"
    content = (
        "Evaluation Results per Well and Object\r\n"
        "Harmony Version\t4.9\r\n"
        "Plate Name\tLEGACY_V49_PLATE\r\n"
        "\r\n"
        "Row\tColumn\tField\tObject No\tSelected Nuclei - Intensity DAPI Sum\tSelected Nuclei - Intensity Alexa 488 EdU Mean\r\n"
        "0\t0\t1\t1\t1.10e+06\t42.0\r\n"
        "0\t1\t1\t1\t2.20e+06\t1480.0\r\n"
    )
    p.write_bytes(content.encode("utf-16"))

    prev = inspect_harmony_txt(p)
    assert prev.encoding == "utf-16"
    assert prev.coordinate_base_suggestion == 0
    assert prev.estimated_data_level == "object_level"
    assert "Selected Nuclei - Intensity DAPI Sum" in prev.columns

    out_pq = tmp_path / "v49.parquet"
    res = parse_harmony_txt_to_parquet(p, out_pq, dataset_id="v49test", coordinate_base=0)
    assert res["row_count"] == 2
    assert set(res["unique_wells"]) == {"A01", "A02"}


@pytest.mark.unit
def test_harmony_object_results_marker_variant(tmp_path: Path) -> None:
    p = tmp_path / "harmony_obj_marker.txt"
    p.write_text(
        "[Header]\nPlate Type\t384-well\n[Object Results]\n"
        "Row\tColumn\tField\tObject ID\tNuclei - Intensity Hoechst Integrated\tNuclei - EdU\n"
        "16\t24\t1\t1\t980000\t30.5\n",
        encoding="utf-8",
    )
    prev = inspect_harmony_txt(p)
    assert prev.inferred_plate_format == 384
    assert prev.estimated_data_level == "object_level"
    out_pq = tmp_path / "objm.parquet"
    res = parse_harmony_txt_to_parquet(p, out_pq, dataset_id="objm01")
    assert res["unique_wells"] == ["P24"]


# ---------------------------------------------------------------------------
# 2. Section 25 Biological & Technical Edge Cases
# ---------------------------------------------------------------------------

@pytest.mark.scientific
def test_aneuploid_and_batch_shift_calibration_invariance() -> None:
    """Verify model-specific / batch-specific DNA calibration normalizes aneuploid & shifted batches accurately."""
    rng = np.random.default_rng(101)
    # Normal diploid batch (G1 = 1.0e6) vs Aneuploid / 1.45x laser-shifted batch (G1 = 1.45e6)
    def _make_batch(g1: float) -> np.ndarray:
        n_g1, n_s, n_g2 = 1100, 500, 400
        return np.concatenate([
            rng.normal(g1, g1 * 0.075, n_g1),
            rng.uniform(g1 * 1.08, g1 * 1.92, n_s),
            rng.normal(g1 * 2.0, g1 * 0.10, n_g2),
        ])

    cal_a = calibrate_dna_content(_make_batch(1.00e6))
    cal_b = calibrate_dna_content(_make_batch(1.45e6))

    assert abs(cal_a["g1_peak_raw"] - 1.00e6) / 1.00e6 < 0.04
    assert abs(cal_b["g1_peak_raw"] - 1.45e6) / 1.45e6 < 0.04
    assert 1.85 <= cal_a["g2_to_g1_ratio"] <= 2.15
    assert 1.85 <= cal_b["g2_to_g1_ratio"] <= 2.15


@pytest.mark.scientific
def test_overlapping_dna_peaks_and_weak_staining_warnings() -> None:
    """Overlapping broad DNA distribution and weak EdU staining should emit clear warnings."""
    rng = np.random.default_rng(202)
    broad_dna = np.concatenate([
        rng.normal(1.0e6, 0.24e6, 1200),
        rng.normal(1.8e6, 0.30e6, 500),
    ])
    broad_dna = np.clip(broad_dna, 1e5, 5e6)
    cal = calibrate_dna_content(broad_dna)
    assert len(cal["warnings"]) >= 1

    # Weak EdU staining (genuinely low separation between negative and weak-positive modes)
    weak_edu = np.concatenate([rng.normal(80.0, 35.0, 900), rng.normal(135.0, 45.0, 300)])
    est = estimate_marker_thresholds(weak_edu, marker="edu", transform="arcsinh", cofactor=150.0)
    assert est["candidates"]["gmm"]["gmm_info"]["bimodal_well_separated"] is False


@pytest.mark.scientific
def test_ambiguous_markers_and_fragmented_apoptosis_handling() -> None:
    """Dual EdU+/pH3+, atypical pH3+ G1 cells, and fragmented CC3+ nuclei must never be forced into G1/S/G2/M."""
    df = pl.DataFrame({
        "_cell_uid": [f"c{i}" for i in range(5)],
        "_plate_id": ["P1"] * 5,
        "_well_id": ["A01"] * 5,
        "DAPI_Sum": [1.0e6, 2.0e6, 1.0e6, 0.45e6, 1.50e6],
        "EdU": [2000.0, 2000.0, 40.0, 40.0, 40.0],
        "pH3": [2500.0, 2500.0, 2500.0, 35.0, 35.0],
        "CC3": [40.0, 40.0, 40.0, 2400.0, 40.0],
        "Area_px": [240.0, 250.0, 230.0, 140.0, 250.0],
        "Circularity": [0.88, 0.88, 0.88, 0.35, 0.88],  # cell 3 is severely fragmented apoptotic
    })
    mapping = ColumnMapping(
        dapi_integrated="DAPI_Sum",
        edu_intensity="EdU",
        ph3_intensity="pH3",
        cc3_intensity="CC3",
        nuclear_area="Area_px",
        nuclear_area_unit="px",
        nuclear_circularity="Circularity",
    )
    qc_passed, qc_reason, _ = evaluate_single_cell_qc(
        df, mapping, QCConfig(flag_doublets=False, flag_fragments=False), plate_format=96
    )
    thresholds = {
        "edu": MarkerThresholdConfig(marker="edu", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=1.5),
        "ph3": MarkerThresholdConfig(marker="ph3", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=1.5),
        "cc3": MarkerThresholdConfig(marker="cc3", method="manual", transform="arcsinh", cofactor=150.0, threshold_transformed=1.5),
    }
    res_df, _ = classify_cells(df, mapping, qc_passed, qc_reason, 1.0e6, thresholds, ClassificationConfig())
    phases = res_df["_cell_cycle_phase"].to_list()
    apops = res_df["_apoptosis_status"].to_list()

    assert phases[0] == "Marker_Conflict"  # Dual EdU+ & pH3+
    assert phases[1] == "Marker_Conflict"  # Dual EdU+ & pH3+
    assert phases[2] == "Marker_Conflict"  # pH3+ with G1 DNA
    assert phases[3] == "Ambiguous"        # Fragmented apoptotic nucleus -> Ambiguous phase
    assert apops[3] == "Apoptotic (CC3+)"  # ...while preserving apoptosis status!
    assert phases[4] == "Intermediate_DNA_EdU_Neg"  # Never forced into G1 or G2


@pytest.mark.scientific
def test_threshold_bootstrap_stability() -> None:
    """GMM EdU threshold must remain stable (CV < 3%) under bootstrap resampling."""
    rng = np.random.default_rng(77)
    vals = np.concatenate([rng.normal(45.0, 15.0, 2000), rng.lognormal(np.log(1500.0), 0.28, 900)])
    boot_thrs = []
    for _ in range(10):
        sample = rng.choice(vals, size=vals.size, replace=True)
        est = estimate_marker_thresholds(sample, marker="edu", transform="arcsinh", cofactor=150.0)
        boot_thrs.append(est["candidates"]["gmm"]["threshold_transformed"])
    cv_pct = float(np.std(boot_thrs) / np.mean(boot_thrs) * 100.0)
    assert cv_pct < 3.0


@pytest.mark.scientific
def test_t0_enabled_gi50_and_gr50_calculation() -> None:
    """Verify genuine Hafner GR50/GRmax and GI50/Gmax when Time-Zero T0 baseline is provided."""
    # T0 = 100 cells, Vehicle = 400 cells (2 doublings).
    # Cytostatic drug reduces endpoint cell count from 400 -> 100 with EC50 = 0.1 uM.
    concs = np.array([0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0])
    counts = 100.0 + 300.0 / (1.0 + (concs / 0.1) ** 1.5)

    fit_no_t0 = fit_dose_response_series(concs, counts, model="4pl", direction="decreasing", vehicle_mean=400.0, t0_mean=None)
    assert fit_no_t0["gi50_uM"] is None
    assert fit_no_t0["gr50_uM"] is None

    fit_with_t0 = fit_dose_response_series(concs, counts, model="4pl", direction="decreasing", vehicle_mean=400.0, t0_mean=100.0)
    assert fit_with_t0["gi50_uM"] is not None
    assert 0.07 <= fit_with_t0["gi50_uM"] <= 0.14  # GI=50 at N=250 -> exact 0.1 uM
    assert fit_with_t0["gr50_uM"] is not None
    assert fit_with_t0["grmax"] is not None
    assert abs(fit_with_t0["grmax"] - 0.0) < 0.08  # Cytostatic plateau at N=T0 => GRmax ≈ 0


# ---------------------------------------------------------------------------
# 3. API Integration: Batch Import, Multi-Plate Comparison & Figures (SVG/PDF/PNG/TIFF)
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_v02_batch_import_compare_runs_and_publication_figures(api_client: TestClient) -> None:
    # 1. Batch import 2 synthetic Harmony TXT plates into one experiment
    proj = api_client.post("/api/projects", json={"name": "Batch Multi-Plate Study"}).json()
    exp = api_client.post("/api/experiments", json={"project_id": proj["id"], "name": "Replicate Plates"}).json()
    ex_txt = Path(__file__).resolve().parents[1] / "examples" / "synthetic_96well" / "harmony_96well_synthetic.txt"
    txt_bytes = ex_txt.read_bytes()

    batch_r = api_client.post(
        "/api/import/commit-batch",
        data={"project_id": proj["id"], "experiment_id": exp["id"], "plate_format": "96"},
        files=[
            ("files", ("plate_rep1.txt", txt_bytes, "text/plain")),
            ("files", ("plate_rep2.txt", txt_bytes, "text/plain")),
        ],
    )
    assert batch_r.status_code == 200, batch_r.text
    assert batch_r.json()["imported_count"] == 2
    assert batch_r.json()["error_count"] == 0

    # 2. Load bundled 96-well example and create 2 versioned analysis runs to compare
    ex = api_client.post("/api/import/load-example?example_key=synthetic_96well").json()
    ds_id = ex["dataset"]["id"]
    exp_id = ex["experiment_id"]

    thresholds = {}
    for m in ("edu", "ph3", "cc3"):
        est = api_client.post(
            "/api/analysis/thresholds/estimate",
            json={"dataset_id": ds_id, "marker": m, "transform": "arcsinh", "cofactor": 150.0},
        ).json()
        rec = est["recommended_method"]
        thresholds[m] = {
            "marker": m,
            "method": rec,
            "transform": "arcsinh",
            "cofactor": 150.0,
            "threshold_transformed": est["candidates"][rec]["threshold_transformed"],
            "threshold_raw": est["candidates"][rec]["threshold_raw"],
            "frozen": True,
        }

    run1 = api_client.post(
        "/api/analysis/classify",
        json={
            "experiment_id": exp_id,
            "dataset_id": ds_id,
            "run_name": "Gate v1 (Auto)",
            "qc_config": {},
            "reference_wells": ["A01", "A02", "A03", "A04"],
            "thresholds": thresholds,
            "gates": [],
            "classification_config": {},
        },
    ).json()

    # Run 2 with slightly shifted EdU threshold
    t2 = {**thresholds, "edu": {**thresholds["edu"], "threshold_transformed": thresholds["edu"]["threshold_transformed"] + 0.15}}
    run2 = api_client.post(
        "/api/analysis/classify",
        json={
            "experiment_id": exp_id,
            "dataset_id": ds_id,
            "run_name": "Gate v2 (Stricter EdU)",
            "qc_config": {},
            "reference_wells": ["A01", "A02", "A03", "A04"],
            "thresholds": t2,
            "gates": [],
            "classification_config": {},
        },
    ).json()

    # 3. Cross-run comparison endpoint
    cmp_r = api_client.post(
        "/api/analysis/compare-runs",
        json={"run_ids": [run1["id"], run2["id"]], "endpoint": "pct_s", "denominator": "qc_passed"},
    )
    assert cmp_r.status_code == 200, cmp_r.text
    cmp_data = cmp_r.json()
    assert cmp_data["runs_compared"] == 2
    assert cmp_data["concordance"]["pearson_r"] > 0.99

    # 4. All 9 publication figure data endpoints
    for ftype in [
        "overlaid_dna_histogram",
        "stacked_cell_cycle",
        "grouped_phase_bars",
        "redistribution_waterfall",
        "marker_distributions",
        "apoptosis_vs_proliferation",
        "potency_vs_emax",
        "phenotype_heatmap",
        "time_course",
    ]:
        fr = api_client.post(
            "/api/analysis/figures/data",
            json={"run_id": run1["id"], "figure_type": ftype, "denominator": "qc_passed", "endpoint": "pct_s", "marker": "edu"},
        )
        assert fr.status_code == 200, f"Figure data failed for {ftype}: {fr.text}"
        assert fr.json()["vector_compatible"] is True

    # 5. Native vector SVG, vector PDF, 300-DPI PNG, and 300-DPI TIFF figure rendering
    magic_checks = [
        ("svg", b"<svg"),
        ("pdf", b"%PDF-"),
        ("png", b"\x89PNG"),
        ("tiff", b"II*\x00"),
    ]
    for fmt, magic in magic_checks:
        er = api_client.post(
            "/api/exports/figures/render",
            json={
                "run_id": run1["id"],
                "figure_type": "overlaid_dna_histogram",
                "denominator": "qc_passed",
                "format": fmt,
                "width_in": 7.5,
                "height_in": 4.5,
                "dpi": 150,
                "title_override": "Custom Publication Figure",
            },
        )
        assert er.status_code == 200, f"Render failed for {fmt}: {er.text}"
        if fmt == "svg":
            assert magic in er.content[:1024]
        elif fmt == "tiff":
            assert er.content.startswith(b"II*\x00") or er.content.startswith(b"MM\x00*")
        else:
            assert er.content.startswith(magic)

    # 6. T0 pharmacology API check
    pharm_t0 = api_client.post(
        "/api/pharmacology/fit",
        json={
            "run_id": run1["id"],
            "endpoint": "qc_passed_cells",
            "denominator": "qc_passed",
            "model": "4pl",
            "direction": "decreasing",
            "t0_baseline_override": 120.0,
        },
    )
    assert pharm_t0.status_code == 200
    assert pharm_t0.json()["t0_provided"] is True
