"""End-to-end FastAPI integration tests verifying the complete v0.1.0 release workflow."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core.database import init_db


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ONCOLAB_DATA_DIR", str(tmp_path / "oncolab_data"))
    init_db()
    with TestClient(app) as client:
        yield client


@pytest.mark.integration
def test_security_rejects_non_localhost_origin(api_client: TestClient) -> None:
    r_ok = api_client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert r_ok.status_code == 200
    assert r_ok.json()["version"] == "0.3.1"

    r_bad = api_client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert r_bad.status_code == 403


@pytest.mark.integration
def test_full_import_to_export_and_reopen_workflow(api_client: TestClient) -> None:
    # 1. Load bundled synthetic 96-well Harmony TXT + plate map
    load_r = api_client.post("/api/import/load-example?example_key=synthetic_96well")
    assert load_r.status_code == 200, load_r.text
    bundle = load_r.json()
    project_id = bundle["project_id"]
    exp_id = bundle["experiment_id"]
    ds_id = bundle["dataset"]["id"]
    assert bundle["dataset"]["plate_format"] == 96
    assert bundle["plate_map"]["validation"]["valid"] is True

    # 2. Verify data browser pagination
    rows_r = api_client.get(f"/api/datasets/{ds_id}/rows?offset=0&limit=25")
    assert rows_r.status_code == 200
    assert len(rows_r.json()["rows"]) == 25

    # 3. Verify mapping template save/list
    mapping = bundle["dataset"]["mapping"]
    tpl_r = api_client.post(
        "/api/templates/mappings",
        json={"name": "Harmony_4Marker_Std", "description": "Test template", "mapping": mapping},
    )
    assert tpl_r.status_code == 200
    assert len(api_client.get("/api/templates/mappings").json()) >= 1

    # 4. Run QC preview & DNA calibration on DMSO reference wells
    qc_r = api_client.post(f"/api/analysis/qc-preview?dataset_id={ds_id}", json={})
    assert qc_r.status_code == 200
    assert qc_r.json()["qc_pass_rate_pct"] > 90.0

    cal_r = api_client.post(
        "/api/analysis/dna-calibration",
        json={"dataset_id": ds_id, "reference_wells": ["A01", "A02", "A03", "A04"]},
    )
    assert cal_r.status_code == 200
    cal = cal_r.json()
    assert cal["two_peak_supported"] is True

    # 5. Estimate thresholds for EdU, pH3, CC3
    thresholds = {}
    for m in ("edu", "ph3", "cc3"):
        tr = api_client.post(
            "/api/analysis/thresholds/estimate",
            json={"dataset_id": ds_id, "marker": m, "transform": "arcsinh", "cofactor": 150.0},
        )
        assert tr.status_code == 200
        d = tr.json()
        rec = d["recommended_method"]
        thresholds[m] = {
            "marker": m,
            "method": rec,
            "transform": "arcsinh",
            "cofactor": 150.0,
            "threshold_transformed": d["candidates"][rec]["threshold_transformed"],
            "threshold_raw": d["candidates"][rec]["threshold_raw"],
            "frozen": True,
        }

    # 6. Run AI-assisted Gate Quality Audit
    audit_r = api_client.post(f"/api/analysis/gate-assistant?dataset_id={ds_id}")
    assert audit_r.status_code == 200
    assert audit_r.json()["advisory_only"] is True

    # 7. Run biologically constrained classification
    cls_r = api_client.post(
        "/api/analysis/classify",
        json={
            "experiment_id": exp_id,
            "dataset_id": ds_id,
            "run_name": "Integration Test Run",
            "qc_config": {},
            "reference_wells": ["A01", "A02", "A03", "A04"],
            "thresholds": thresholds,
            "gates": [],
            "classification_config": cal["suggested_dna_boundaries"],
        },
    )
    assert cls_r.status_code == 200, cls_r.text
    run = cls_r.json()
    run_id = run["id"]
    assert run["version_number"] == 1

    # 8. Bivariate WebGL plot & well inspector
    plot_r = api_client.post(
        "/api/analysis/plot",
        json={"dataset_id": ds_id, "run_id": run_id, "x_feature": "_dna_norm", "y_feature": "edu", "y_transform": "arcsinh"},
    )
    assert plot_r.status_code == 200
    assert plot_r.json()["total_eligible"] > 15_000

    wi_r = api_client.get(f"/api/analysis/runs/{run_id}/well/A07")
    assert wi_r.status_code == 200
    assert wi_r.json()["well"]["pct_g0_g1"] > 75.0

    # 9. Pharmacology 4PL fit
    pharm_r = api_client.post(
        "/api/pharmacology/fit",
        json={"run_id": run_id, "endpoint": "pct_s", "denominator": "qc_passed", "model": "4pl", "direction": "decreasing"},
    )
    assert pharm_r.status_code == 200
    assert pharm_r.json()["fits_count"] >= 3

    # 10. All export endpoints succeed and return non-empty files
    for url in [
        f"/api/exports/runs/{run_id}/single-cell?fmt=csv",
        f"/api/exports/runs/{run_id}/single-cell?fmt=parquet",
        f"/api/exports/runs/{run_id}/well-summary-csv",
        f"/api/exports/runs/{run_id}/excel",
        f"/api/exports/runs/{run_id}/prism-csv?endpoint=pct_s",
        f"/api/exports/runs/{run_id}/html-report",
        f"/api/exports/runs/{run_id}/pdf-report",
        f"/api/exports/runs/{run_id}/manifest",
        f"/api/exports/runs/{run_id}/gates-json",
        f"/api/projects/{project_id}/export",
    ]:
        er = api_client.get(url)
        assert er.status_code == 200, f"Export failed for {url}: {er.text}"
        assert len(er.content) > 200
        if url.endswith("/pdf-report"):
            assert er.content.startswith(b"%PDF-"), "PDF report must start with %PDF- magic header"
            assert len(er.content) > 10_000, f"PDF report unexpectedly small: {len(er.content)} bytes"

    # 11. Reopen project / runs persistence check
    assert any(p["id"] == project_id for p in api_client.get("/api/projects").json())
    assert any(r["id"] == run_id for r in api_client.get(f"/api/analysis/runs?dataset_id={ds_id}").json())

    # 12. Also verify 384-well synthetic Harmony import works end-to-end
    load_384 = api_client.post("/api/import/load-example?example_key=synthetic_384well")
    assert load_384.status_code == 200
    assert load_384.json()["dataset"]["plate_format"] == 384
    assert os.path.exists(load_384.json()["dataset"]["parquet_path"])
