"""Project, experiment, dataset, and reproducible analysis-version lifecycle management."""

from __future__ import annotations

import json
import uuid
import zipfile
from pathlib import Path
from typing import Any

from backend.core.config import APP_VERSION, get_data_dir
from backend.core.database import dumps, get_conn, loads, utc_now


def create_project(name: str, description: str = "", model_type: str = "2d_monolayer") -> dict[str, Any]:
    pid = str(uuid.uuid4())
    now = utc_now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO projects (id, name, description, model_type, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (pid, name, description, model_type, now, now),
        )
    return {
        "id": pid,
        "name": name,
        "description": description,
        "model_type": model_type,
        "created_at": now,
        "updated_at": now,
    }


def list_projects() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.*,
                (SELECT COUNT(*) FROM experiments e WHERE e.project_id = p.id) AS experiment_count,
                (SELECT COUNT(*) FROM datasets d WHERE d.project_id = p.id) AS dataset_count
            FROM projects p
            ORDER BY p.updated_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def create_experiment(
    project_id: str,
    name: str,
    description: str = "",
    model_type: str = "2d_monolayer",
    assay_notes: str = "",
) -> dict[str, Any]:
    eid = str(uuid.uuid4())
    now = utc_now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO experiments (id, project_id, name, description, model_type, assay_notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (eid, project_id, name, description, model_type, assay_notes, now, now),
        )
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
    return {
        "id": eid,
        "project_id": project_id,
        "name": name,
        "description": description,
        "model_type": model_type,
        "assay_notes": assay_notes,
        "created_at": now,
        "updated_at": now,
    }


def list_experiments(project_id: str | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if project_id:
            rows = conn.execute(
                "SELECT * FROM experiments WHERE project_id = ? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM experiments ORDER BY updated_at DESC").fetchall()
    return [dict(r) for r in rows]


def list_datasets(experiment_id: str | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if experiment_id:
            rows = conn.execute(
                "SELECT * FROM datasets WHERE experiment_id = ? ORDER BY created_at DESC",
                (experiment_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM datasets ORDER BY created_at DESC").fetchall()
    return [_deserialize_dataset(r) for r in rows]


def get_dataset(dataset_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    return _deserialize_dataset(row) if row else None


def _deserialize_dataset(r: Any) -> dict[str, Any]:
    return {
        "id": r["id"],
        "project_id": r["project_id"],
        "experiment_id": r["experiment_id"],
        "name": r["name"],
        "source_filename": r["source_filename"],
        "source_path": r["source_path"],
        "source_sha256": r["source_sha256"],
        "source_format": r["source_format"],
        "parquet_path": r["parquet_path"],
        "row_count": r["row_count"],
        "column_count": r["column_count"],
        "plate_format": r["plate_format"],
        "plate_format_inferred": bool(r["plate_format_inferred"]),
        "coordinate_base": r["coordinate_base"],
        "columns": loads(r["columns_json"], []),
        "metadata": loads(r["metadata_json"], {}),
        "parse_report": loads(r["parse_report_json"], {}),
        "mapping": loads(r["mapping_json"], {}),
        "warnings": loads(r["warnings_json"], []),
        "created_at": r["created_at"],
    }


def save_analysis_run(
    experiment_id: str,
    dataset_id: str,
    name: str,
    qc_config: dict[str, Any],
    qc_summary: dict[str, Any],
    dna_calibration: dict[str, Any],
    thresholds: dict[str, Any],
    gates: list[dict[str, Any]],
    classification_config: dict[str, Any],
    classification_summary: dict[str, Any],
    classified_parquet_path: str,
    warnings: list[str],
) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    now = utc_now()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM analysis_runs WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchone()
        version_number = int(row["max_v"]) + 1 if row else 1
        conn.execute(
            """
            INSERT INTO analysis_runs (
                id, experiment_id, dataset_id, version_number, name, software_version, status,
                qc_config_json, qc_summary_json, dna_calibration_json, thresholds_json,
                gates_json, classification_config_json, classification_summary_json,
                classified_parquet_path, warnings_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                experiment_id,
                dataset_id,
                version_number,
                name,
                APP_VERSION,
                dumps(qc_config),
                dumps(qc_summary),
                dumps(dna_calibration),
                dumps(thresholds),
                dumps(gates),
                dumps(classification_config),
                dumps(classification_summary),
                classified_parquet_path,
                dumps(warnings),
                now,
                now,
            ),
        )
    return get_analysis_run(run_id) or {}


def get_analysis_run(run_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM analysis_runs WHERE id = ?", (run_id,)).fetchone()
    return _deserialize_run(row) if row else None


def list_analysis_runs(dataset_id: str | None = None, experiment_id: str | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if dataset_id:
            rows = conn.execute(
                "SELECT * FROM analysis_runs WHERE dataset_id = ? ORDER BY version_number DESC",
                (dataset_id,),
            ).fetchall()
        elif experiment_id:
            rows = conn.execute(
                "SELECT * FROM analysis_runs WHERE experiment_id = ? ORDER BY created_at DESC",
                (experiment_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM analysis_runs ORDER BY created_at DESC LIMIT 100").fetchall()
    return [_deserialize_run(r) for r in rows]


def _deserialize_run(r: Any) -> dict[str, Any]:
    return {
        "id": r["id"],
        "experiment_id": r["experiment_id"],
        "dataset_id": r["dataset_id"],
        "version_number": r["version_number"],
        "name": r["name"],
        "software_version": r["software_version"],
        "status": r["status"],
        "qc_config": loads(r["qc_config_json"], {}),
        "qc_summary": loads(r["qc_summary_json"], {}),
        "dna_calibration": loads(r["dna_calibration_json"], {}),
        "thresholds": loads(r["thresholds_json"], {}),
        "gates": loads(r["gates_json"], []),
        "classification_config": loads(r["classification_config_json"], {}),
        "classification_summary": loads(r["classification_summary_json"], {}),
        "classified_parquet_path": r["classified_parquet_path"],
        "warnings": loads(r["warnings_json"], []),
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def export_project_bundle(project_id: str) -> Path:
    """Export a complete project metadata + plate maps + analysis configurations archive (.zip)."""
    with get_conn() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise ValueError(f"Project '{project_id}' not found.")
        exps = [dict(r) for r in conn.execute("SELECT * FROM experiments WHERE project_id = ?", (project_id,)).fetchall()]
        datasets = [_deserialize_dataset(r) for r in conn.execute("SELECT * FROM datasets WHERE project_id = ?", (project_id,)).fetchall()]
        exp_ids = [e["id"] for e in exps]
        plate_maps = []
        runs = []
        for eid in exp_ids:
            plate_maps.extend(
                [dict(r) for r in conn.execute("SELECT * FROM plate_maps WHERE experiment_id = ?", (eid,)).fetchall()]
            )
            runs.extend(list_analysis_runs(experiment_id=eid))

    bundle = {
        "software_version": APP_VERSION,
        "exported_at": utc_now(),
        "project": dict(proj),
        "experiments": exps,
        "datasets": datasets,
        "plate_maps": plate_maps,
        "analysis_runs": runs,
    }
    out_path = get_data_dir() / "exports" / f"project_{project_id[:8]}.oncolab.zip"
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project_manifest.json", json.dumps(bundle, indent=2, default=str))
    return out_path
