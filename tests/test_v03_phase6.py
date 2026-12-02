"""Phase 6 (v0.3.0) tests: exploratory phenotyping, calibrated ML, 3D organoid spatial profiler,
read-only interpretation assistant, and OncoLab Studio platform module manifest.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core.database import init_db


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ONCOLAB_DATA_DIR", str(tmp_path / "oncolab_v03"))
    init_db()
    with TestClient(app) as client:
        yield client


def _classify_loaded_example(api_client: TestClient, example_key: str) -> tuple[str, str]:
    loaded = api_client.post(f"/api/import/load-example?example_key={example_key}")
    assert loaded.status_code == 200, loaded.text
    bundle = loaded.json()
    ds_id = bundle["dataset"]["id"]
    exp_id = bundle["experiment_id"]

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

    run_r = api_client.post(
        "/api/analysis/classify",
        json={
            "experiment_id": exp_id,
            "dataset_id": ds_id,
            "run_name": f"Phase6 {example_key}",
            "qc_config": {},
            "reference_wells": ["A01", "A02", "A03", "A04"],
            "thresholds": thresholds,
            "gates": [],
            "classification_config": {},
        },
    )
    assert run_r.status_code == 200, run_r.text
    return ds_id, run_r.json()["id"]


@pytest.mark.integration
def test_module_manifest_contract(api_client: TestClient) -> None:
    r = api_client.get("/api/module-manifest")
    assert r.status_code == 200
    m = r.json()
    assert m["module_id"] == "oncolab.cell_cycle_apoptosis_profiler"
    assert m["version"] == "0.3.1"
    assert m["security"]["external_telemetry"] is False
    assert m["security"]["external_ai_default"] is False
    assert m["capabilities"]["organoid_3d_spatial_profiler"] is True


@pytest.mark.scientific
def test_exploratory_phenotyping_calibrated_ml_and_interpretation(api_client: TestClient) -> None:
    _, run_id = _classify_loaded_example(api_client, "synthetic_96well")

    # 1. Exploratory PCA + HDBSCAN phenotyping
    ph_pca = api_client.post(
        "/api/analysis/phenotyping",
        json={"run_id": run_id, "embedding_method": "pca", "cluster_method": "hdbscan", "max_cells": 2500},
    )
    assert ph_pca.status_code == 200, ph_pca.text
    d = ph_pca.json()
    assert d["exploratory_only"] is True
    assert len(d["pca_variance_explained_pct"]) == 2
    assert len(d["cluster_summaries"]) >= 2
    assert len(d["feature_importance"]) >= 4
    assert len(d["reference_similarity"]) >= 3
    assert len(d["resistant_subpopulations"]) >= 1

    # 2. Exploratory Diffusion (PHATE-like) + K-Means
    ph_diff = api_client.post(
        "/api/analysis/phenotyping",
        json={"run_id": run_id, "embedding_method": "diffusion_phate", "cluster_method": "kmeans", "n_clusters": 5, "max_cells": 1000},
    )
    assert ph_diff.status_code == 200, ph_diff.text
    assert ph_diff.json()["embedding_method"] == "diffusion_potential"

    # 3. Calibrated Supervised ML evaluated strictly on held-out wells (zero intra-well leakage)
    ml_rf = api_client.post(
        "/api/analysis/ml-evaluate",
        json={"run_id": run_id, "model_type": "random_forest", "calibration_method": "isotonic", "group_by": "well", "max_cells": 4000},
    )
    assert ml_rf.status_code == 200, ml_rf.text
    mld = ml_rf.json()
    assert mld["advisory_only"] is True
    assert "zero intra-well leakage" in mld["validation_strategy"]
    assert mld["heldout_accuracy"] > 0.94
    assert mld["mean_calibrated_brier_score"] < 0.05

    # Also test Gradient Boosting + Sigmoid held-out by biological_replicate
    ml_gb = api_client.post(
        "/api/analysis/ml-evaluate",
        json={"run_id": run_id, "model_type": "gradient_boosting", "calibration_method": "sigmoid", "group_by": "biological_replicate", "max_cells": 3000},
    )
    assert ml_gb.status_code == 200, ml_gb.text
    assert ml_gb.json()["heldout_accuracy"] > 0.92

    # 4. Read-only scientific interpretation assistant
    interp = api_client.post(
        "/api/analysis/interpret",
        json={"run_id": run_id, "denominator": "qc_passed", "pharmacology_endpoint": "pct_s"},
    )
    assert interp.status_code == 200, interp.text
    idict = interp.json()
    assert idict["policy"]["external_ai_enabled"] is False
    assert idict["policy"]["mode"] == "local_deterministic_only"
    assert idict["policy"]["read_only_enforced"] is True
    assert len(idict["phenotypic_cards"]) >= 3


@pytest.mark.scientific
def test_3d_organoid_spatial_profiler_and_depth_attenuation(api_client: TestClient) -> None:
    _, run_id = _classify_loaded_example(api_client, "synthetic_3d_organoids")

    org_r = api_client.post(
        "/api/analysis/organoids-3d",
        json={"run_id": run_id, "core_radius_fraction": 0.55, "min_cells_per_organoid": 15, "n_depth_bins": 6},
    )
    assert org_r.status_code == 200, org_r.text
    od = org_r.json()
    assert od["has_organoid_ids"] is True
    assert od["has_xy_coordinates"] is True
    assert od["has_z_depth"] is True
    assert od["organoid_count"] == 64

    # Verify spatial biology recovery: proliferating rim has higher S-phase % than hypoxic core!
    zones = od["zone_comparison"]
    assert zones["periphery"]["pct_s"] > zones["core"]["pct_s"]

    # Verify depth-attenuation diagnostic detects negative DNA slope without auto-correction
    dd = od["depth_diagnostics"]
    assert dd["available"] is True
    assert dd["auto_correction_applied"] is False
    assert dd["channels"]["Calibrated DNA"]["spearman_rho"] < 0.0
