"""FastAPI application for OncoLab Studio — Cell Cycle & Apoptosis Profiler."""

from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import duckdb
import numpy as np
import polars as pl
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.classification.engine import SCIENTIFIC_LIMITATIONS, classify_cells
from backend.classification.ml_classifier import evaluate_supervised_ml_classifier
from backend.core.config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_HOST,
    DEFAULT_PORT,
    POPULATION_COLORS,
    REFERENCE_CONTROL_PRESETS,
    RUO_NOTICE,
    get_data_dir,
    validate_safe_path,
)
from backend.core.database import dumps, get_conn, init_db, utc_now
from backend.core.jobs import job_manager
from backend.core.models import (
    ClassificationConfig,
    ColumnMapping,
    CompareRunsRequest,
    DNACalibrationRequest,
    ExperimentCreate,
    FigureDataRequest,
    FigureExportRequest,
    GateTemplateCreate,
    InterpretationRequest,
    MappingTemplateCreate,
    Organoid3DRequest,
    PharmacologyRequest,
    PhenotypingRequest,
    PlateMapSaveRequest,
    PlotRequest,
    ProjectCreate,
    QCConfig,
    RunClassificationRequest,
    SupervisedMLRequest,
    ThresholdEstimateRequest,
    WellAnnotation,
)
from backend.core.module_manifest import get_module_manifest
from backend.dna_calibration.engine import calibrate_dna_content
from backend.gating.assistant import generate_gate_quality_report
from backend.gating.gates import build_plot_payload, list_gate_templates, save_gate_template
from backend.gating.thresholds import estimate_marker_thresholds
from backend.importers.generic.parser import (
    detect_source_format,
    import_any_to_parquet,
    inspect_any_file,
)
from backend.importers.harmony.parser import compute_sha256
from backend.importers.mapping import (
    list_mapping_templates,
    save_mapping_template,
    suggest_column_mapping,
    validate_column_mapping,
)
from backend.pharmacology.fitting import run_pharmacology_analysis
from backend.phenotyping.engine import run_exploratory_phenotyping
from backend.plate_mapping.service import (
    export_plate_map_csv,
    get_plate_map,
    import_plate_map_file,
    save_plate_map,
)
from backend.projects.service import (
    create_experiment,
    create_project,
    export_project_bundle,
    get_analysis_run,
    get_dataset,
    list_analysis_runs,
    list_datasets,
    list_experiments,
    list_projects,
    save_analysis_run,
)
from backend.quality_control.engine import compute_dna_raw_series, evaluate_single_cell_qc
from backend.reporting.exporter import (
    build_reproducible_manifest,
    export_excel_report,
    export_html_report,
    export_prism_table_csv,
    export_single_cell_file,
    export_well_summaries_csv,
)
from backend.reporting.figures import FIGURE_CATALOG, build_figure_data, render_publication_figure
from backend.reporting.interpreter import generate_structured_interpretation, get_ai_policy_status
from backend.reporting.pdf_report import export_pdf_scientific_report
from backend.spatial_3d.engine import analyze_3d_organoids
from backend.statistics.comparison import compare_runs_payload
from backend.statistics.summaries import (
    DENOMINATOR_LABELS,
    WELL_METRIC_CATALOG,
    compute_well_summaries,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("oncolab.api")

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWED_ORIGIN_HOSTS = {"localhost", "127.0.0.1", "::1"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    get_data_dir()
    logger.info("%s v%s initialized (data_dir=%s)", APP_NAME, APP_VERSION, get_data_dir())
    yield


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def reject_non_localhost_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.hostname not in ALLOWED_ORIGIN_HOSTS:
            return JSONResponse(
                status_code=403,
                content={"detail": f"Rejected non-localhost Origin header: {origin}"},
            )
    return await call_next(request)


# ---------------------------------------------------------------------------
# Health & System Metadata
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict[str, Any]:
    examples_dir = REPO_ROOT / "examples"
    available_examples = []
    for key, sub, txt_name, pm_name, fmt, lbl in [
        ("synthetic_96well", "synthetic_96well", "harmony_96well_synthetic.txt", "plate_map_96well.csv", 96, "Synthetic 96-Well Harmony Assay"),
        ("synthetic_384well", "synthetic_384well", "harmony_384well_synthetic.txt", "plate_map_384well.csv", 384, "Synthetic 384-Well Harmony Assay"),
        ("synthetic_3d_organoids", "synthetic_3d_organoids", "harmony_3d_organoids_synthetic.txt", "plate_map_3d_organoids.csv", 96, "Synthetic 3D Organoid (PDO) Assay"),
    ]:
        if (examples_dir / sub / txt_name).exists():
            available_examples.append(
                {"key": key, "label": lbl, "plate_format": fmt, "txt": txt_name, "plate_map": pm_name}
            )
    return {
        "status": "ok",
        "app_name": APP_NAME,
        "version": APP_VERSION,
        "ruo_notice": RUO_NOTICE,
        "data_dir": str(get_data_dir()),
        "population_colors": POPULATION_COLORS,
        "reference_control_presets": REFERENCE_CONTROL_PRESETS,
        "denominator_labels": DENOMINATOR_LABELS,
        "well_metrics": WELL_METRIC_CATALOG,
        "figure_catalog": FIGURE_CATALOG,
        "ai_policy": get_ai_policy_status(),
        "scientific_limitations": SCIENTIFIC_LIMITATIONS,
        "available_examples": available_examples,
    }


@app.get("/api/module-manifest")
def api_module_manifest() -> dict[str, Any]:
    """Return OncoLab Studio platform integration contract & capabilities manifest."""
    return get_module_manifest()


# ---------------------------------------------------------------------------
# Projects & Experiments
# ---------------------------------------------------------------------------

@app.get("/api/projects")
def api_list_projects() -> list[dict[str, Any]]:
    return list_projects()


@app.post("/api/projects")
def api_create_project(payload: ProjectCreate) -> dict[str, Any]:
    return create_project(payload.name, payload.description, payload.model_type)


@app.get("/api/projects/{project_id}/export")
def api_export_project(project_id: str) -> FileResponse:
    try:
        out_path = export_project_bundle(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(str(out_path), filename=out_path.name, media_type="application/zip")


@app.get("/api/experiments")
def api_list_experiments(project_id: str | None = None) -> list[dict[str, Any]]:
    return list_experiments(project_id)


@app.post("/api/experiments")
def api_create_experiment(payload: ExperimentCreate) -> dict[str, Any]:
    return create_experiment(
        payload.project_id,
        payload.name,
        payload.description,
        payload.model_type,
        payload.assay_notes,
    )


# ---------------------------------------------------------------------------
# Import Engine (Harmony TXT & Generic Fallback)
# ---------------------------------------------------------------------------

@app.post("/api/import/preview")
async def api_import_preview(
    file: UploadFile = File(...),
    header_row: int | None = Form(default=None),
    data_start_row: int | None = Form(default=None),
    delimiter: str | None = Form(default=None),
) -> dict[str, Any]:
    suffix = Path(file.filename or "upload.txt").suffix or ".txt"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        delim = "\t" if delimiter == "tab" else (delimiter or None)
        preview = inspect_any_file(
            tmp_path,
            header_row_override=header_row,
            data_start_row_override=data_start_row,
            delimiter_override=delim,
        )
        mapping_info = suggest_column_mapping(preview.columns)
        return {
            "source_filename": file.filename or tmp_path.name,
            "encoding": preview.encoding,
            "line_ending": preview.line_ending,
            "delimiter": "tab" if preview.delimiter == "\t" else preview.delimiter,
            "header_row": preview.header_row,
            "data_start_row": preview.data_start_row,
            "metadata": preview.metadata,
            "metadata_lines": preview.metadata_lines[:30],
            "columns": preview.columns,
            "column_types": preview.column_types,
            "sample_rows": preview.sample_rows,
            "estimated_data_level": preview.estimated_data_level,
            "inferred_plate_format": preview.inferred_plate_format,
            "coordinate_base_suggestion": preview.coordinate_base_suggestion,
            "warnings": preview.warnings,
            "mapping_suggestion": mapping_info,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to preview file: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


def _commit_local_file_to_dataset(
    source_path: Path,
    original_filename: str,
    project_id: str,
    experiment_id: str,
    dataset_name: str,
    plate_format: int = 0,
    coordinate_base: int = 1,
    header_row: int | None = None,
    data_start_row: int | None = None,
    delimiter: str | None = None,
    plate_id_override: str | None = None,
    progress_cb: Any | None = None,
) -> dict[str, Any]:
    data_dir = get_data_dir()
    dataset_id = str(uuid.uuid4())
    raw_dir = data_dir / "raw" / dataset_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(original_filename).name
    archived_raw = validate_safe_path(raw_dir / safe_name, allowed_root=data_dir)
    if source_path.resolve() != archived_raw.resolve():
        shutil.copy2(source_path, archived_raw)

    sha256 = compute_sha256(archived_raw)
    parquet_path = validate_safe_path(data_dir / "parquet" / f"{dataset_id}.parquet", allowed_root=data_dir)
    src_fmt = detect_source_format(archived_raw)

    parsed = import_any_to_parquet(
        source_path=archived_raw,
        parquet_path=parquet_path,
        dataset_id=dataset_id,
        header_row_override=header_row,
        data_start_row_override=data_start_row,
        delimiter_override=delimiter,
        plate_id_override=plate_id_override,
        coordinate_base=coordinate_base,
        progress_cb=progress_cb,
    )

    final_plate_fmt = plate_format if plate_format in {96, 384} else parsed["inferred_plate_format"]
    suggested = suggest_column_mapping(parsed["columns"])["suggested_mapping"]
    now = utc_now()

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO datasets (
                id, project_id, experiment_id, name, source_filename, source_path, source_sha256,
                source_format, parquet_path, row_count, column_count, plate_format, plate_format_inferred,
                coordinate_base, columns_json, metadata_json, parse_report_json, mapping_json, warnings_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dataset_id,
                project_id,
                experiment_id,
                dataset_name or Path(safe_name).stem,
                safe_name,
                str(archived_raw),
                sha256,
                src_fmt,
                str(parquet_path),
                parsed["row_count"],
                parsed["column_count"],
                final_plate_fmt,
                1 if parsed["inferred_plate_format"] in {96, 384} else 0,
                coordinate_base,
                dumps(parsed["columns"]),
                dumps(parsed["metadata"]),
                dumps(parsed["parse_report"]),
                dumps(suggested),
                dumps(parsed["warnings"]),
                now,
            ),
        )
    return get_dataset(dataset_id) or {}


@app.post("/api/import/commit")
async def api_import_commit(
    file: UploadFile = File(...),
    project_id: str = Form(...),
    experiment_id: str = Form(...),
    dataset_name: str = Form(default=""),
    plate_format: int = Form(default=0),
    coordinate_base: int = Form(default=1),
    header_row: int | None = Form(default=None),
    data_start_row: int | None = Form(default=None),
    delimiter: str | None = Form(default=None),
    plate_id: str | None = Form(default=None),
    async_mode: bool = Form(default=False),
) -> dict[str, Any]:
    data_dir = get_data_dir()
    staging = data_dir / "raw" / f"staging_{uuid.uuid4().hex}_{Path(file.filename or 'upload.txt').name}"
    staging = validate_safe_path(staging, allowed_root=data_dir)
    with staging.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    delim = "\t" if delimiter == "tab" else (delimiter or None)
    orig_name = file.filename or "upload.txt"

    if async_mode:
        def _job(handle) -> dict[str, Any]:
            try:
                ds = _commit_local_file_to_dataset(
                    source_path=staging,
                    original_filename=orig_name,
                    project_id=project_id,
                    experiment_id=experiment_id,
                    dataset_name=dataset_name,
                    plate_format=plate_format,
                    coordinate_base=coordinate_base,
                    header_row=header_row,
                    data_start_row=data_start_row,
                    delimiter=delim,
                    plate_id_override=plate_id,
                    progress_cb=handle.update,
                )
                return {"dataset_id": ds["id"], "row_count": ds["row_count"]}
            finally:
                staging.unlink(missing_ok=True)

        job_id = job_manager.submit("import_dataset", _job, initial_message=f"Importing {orig_name}")
        return {"job_id": job_id, "status": "queued"}

    try:
        return _commit_local_file_to_dataset(
            source_path=staging,
            original_filename=orig_name,
            project_id=project_id,
            experiment_id=experiment_id,
            dataset_name=dataset_name,
            plate_format=plate_format,
            coordinate_base=coordinate_base,
            header_row=header_row,
            data_start_row=data_start_row,
            delimiter=delim,
            plate_id_override=plate_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Import failed: {exc}") from exc
    finally:
        staging.unlink(missing_ok=True)


@app.post("/api/import/commit-batch")
async def api_import_commit_batch(
    files: list[UploadFile] = File(...),
    project_id: str = Form(...),
    experiment_id: str = Form(...),
    plate_format: int = Form(default=0),
    coordinate_base: int = Form(default=1),
) -> dict[str, Any]:
    """Import multiple Harmony TXT / CSV / Excel / Parquet plate files into one experiment."""
    if not files:
        raise HTTPException(status_code=400, detail="At least one file is required.")
    data_dir = get_data_dir()
    imported: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for f in files:
        orig_name = f.filename or "plate.txt"
        staging = validate_safe_path(
            data_dir / "raw" / f"batch_{uuid.uuid4().hex}_{Path(orig_name).name}",
            allowed_root=data_dir,
        )
        try:
            with staging.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            ds = _commit_local_file_to_dataset(
                source_path=staging,
                original_filename=orig_name,
                project_id=project_id,
                experiment_id=experiment_id,
                dataset_name=Path(orig_name).stem,
                plate_format=plate_format,
                coordinate_base=coordinate_base,
            )
            imported.append(ds)
        except Exception as exc:
            errors.append({"filename": orig_name, "error": str(exc)})
        finally:
            staging.unlink(missing_ok=True)
    return {
        "imported_count": len(imported),
        "error_count": len(errors),
        "datasets": imported,
        "errors": errors,
    }


@app.post("/api/import/load-example")
def api_load_example(
    example_key: str = Query(default="synthetic_96well"),
    project_id: str | None = Query(default=None),
    experiment_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Load one of the bundled synthetic Harmony TXT + plate-map example datasets."""
    spec = {
        "synthetic_96well": ("synthetic_96well", "harmony_96well_synthetic.txt", "plate_map_96well.csv", 96, "Synthetic 96-Well Cell Cycle Assay"),
        "synthetic_384well": ("synthetic_384well", "harmony_384well_synthetic.txt", "plate_map_384well.csv", 384, "Synthetic 384-Well Dose-Response Assay"),
        "synthetic_3d_organoids": ("synthetic_3d_organoids", "harmony_3d_organoids_synthetic.txt", "plate_map_3d_organoids.csv", 96, "Synthetic 3D Organoid (PDO) Assay"),
    }.get(example_key)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown example dataset '{example_key}'.")

    sub, txt_name, pm_name, plate_fmt, title = spec
    examples_root = (REPO_ROOT / "examples").resolve()
    txt_path = validate_safe_path(examples_root / sub / txt_name, allowed_root=examples_root)
    pm_path = validate_safe_path(examples_root / sub / pm_name, allowed_root=examples_root)
    if not txt_path.exists():
        raise HTTPException(status_code=404, detail=f"Example file not found: {txt_path.name}")

    if not project_id:
        proj = create_project(f"Demo — {title}", "Bundled synthetic Harmony-style evaluation project (Research Use Only).")
        project_id = proj["id"]
    if not experiment_id:
        exp = create_experiment(project_id, title, f"Synthetic {plate_fmt}-well Harmony TXT evaluation fixture.")
        experiment_id = exp["id"]

    ds = _commit_local_file_to_dataset(
        source_path=txt_path,
        original_filename=txt_name,
        project_id=project_id,
        experiment_id=experiment_id,
        dataset_name=title,
        plate_format=plate_fmt,
        coordinate_base=1,
    )
    plate_map_rec = None
    if pm_path.exists():
        wells = import_plate_map_file(pm_path)
        ds_wells = _get_dataset_unique_wells(Path(ds["parquet_path"]))
        plate_map_rec = save_plate_map(
            experiment_id=experiment_id,
            dataset_id=ds["id"],
            plate_id=ds["metadata"].get("Plate Name", f"Plate_{plate_fmt}"),
            plate_format=plate_fmt,
            wells=wells,
            dataset_wells=ds_wells,
        )
    return {
        "project_id": project_id,
        "experiment_id": experiment_id,
        "dataset": ds,
        "plate_map": plate_map_rec,
    }


def _get_dataset_unique_wells(parquet_path: Path) -> list[str]:
    con = duckdb.connect(":memory:")
    rows = con.execute(
        "SELECT DISTINCT _well_id FROM read_parquet(?) ORDER BY _well_id",
        [str(parquet_path)],
    ).fetchall()
    con.close()
    return [str(r[0]) for r in rows if r[0] is not None]


# ---------------------------------------------------------------------------
# Datasets, Data Browser & Column Mapping
# ---------------------------------------------------------------------------

@app.get("/api/datasets")
def api_list_datasets(experiment_id: str | None = None) -> list[dict[str, Any]]:
    return list_datasets(experiment_id)


@app.get("/api/datasets/{dataset_id}")
def api_get_dataset(dataset_id: str) -> dict[str, Any]:
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    ds["unique_wells"] = _get_dataset_unique_wells(Path(ds["parquet_path"]))
    return ds


@app.get("/api/datasets/{dataset_id}/rows")
def api_dataset_rows(
    dataset_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    well_id: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    pq_path = Path(ds["parquet_path"])
    if run_id:
        run = get_analysis_run(run_id)
        if run and run.get("classified_parquet_path") and Path(run["classified_parquet_path"]).exists():
            pq_path = Path(run["classified_parquet_path"])

    lf = pl.scan_parquet(pq_path)
    if well_id:
        lf = lf.filter(pl.col("_well_id") == well_id.strip().upper())
    total = int(lf.select(pl.len()).collect().item())
    page = lf.slice(offset, limit).collect()
    return {
        "total_rows": total,
        "offset": offset,
        "limit": limit,
        "columns": page.columns,
        "rows": page.to_dicts(),
    }


@app.get("/api/datasets/{dataset_id}/mapping/suggest")
def api_suggest_mapping(dataset_id: str) -> dict[str, Any]:
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return suggest_column_mapping(ds["columns"])


@app.put("/api/datasets/{dataset_id}/mapping")
def api_save_mapping(dataset_id: str, mapping: ColumnMapping) -> dict[str, Any]:
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    validation = validate_column_mapping(mapping, ds["columns"])
    with get_conn() as conn:
        conn.execute(
            "UPDATE datasets SET mapping_json = ? WHERE id = ?",
            (dumps(mapping.model_dump()), dataset_id),
        )
    return {"dataset_id": dataset_id, "mapping": mapping.model_dump(), "validation": validation}


@app.put("/api/datasets/{dataset_id}/plate-format")
def api_set_plate_format(
    dataset_id: str,
    plate_format: int = Query(..., description="96 or 384"),
    coordinate_base: int = Query(default=1),
) -> dict[str, Any]:
    if plate_format not in {96, 384}:
        raise HTTPException(status_code=400, detail="Plate format must be 96 or 384.")
    with get_conn() as conn:
        conn.execute(
            "UPDATE datasets SET plate_format = ?, coordinate_base = ? WHERE id = ?",
            (plate_format, coordinate_base, dataset_id),
        )
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return ds


# ---------------------------------------------------------------------------
# Templates (Column Mapping & Gates)
# ---------------------------------------------------------------------------

@app.get("/api/templates/mappings")
def api_list_mapping_templates() -> list[dict[str, Any]]:
    return list_mapping_templates()


@app.post("/api/templates/mappings")
def api_save_mapping_template(payload: MappingTemplateCreate) -> dict[str, Any]:
    return save_mapping_template(payload.name, payload.description, payload.mapping)


@app.get("/api/templates/gates")
def api_list_gate_templates() -> list[dict[str, Any]]:
    return list_gate_templates()


@app.post("/api/templates/gates")
def api_save_gate_template(payload: GateTemplateCreate) -> dict[str, Any]:
    return save_gate_template(payload.name, payload.description, payload.config)


# ---------------------------------------------------------------------------
# Plate Maps
# ---------------------------------------------------------------------------

@app.get("/api/plate-maps")
def api_get_plate_map(dataset_id: str | None = None, experiment_id: str | None = None) -> dict[str, Any]:
    pm = get_plate_map(dataset_id=dataset_id, experiment_id=experiment_id)
    if not pm:
        return {"found": False, "plate_map": None}
    return {"found": True, "plate_map": pm}


@app.post("/api/plate-maps")
def api_save_plate_map(payload: PlateMapSaveRequest) -> dict[str, Any]:
    ds_wells = None
    if payload.dataset_id:
        ds = get_dataset(payload.dataset_id)
        if ds:
            ds_wells = _get_dataset_unique_wells(Path(ds["parquet_path"]))
    return save_plate_map(
        experiment_id=payload.experiment_id,
        dataset_id=payload.dataset_id,
        plate_id=payload.plate_id,
        plate_format=payload.plate_format,
        wells=payload.wells,
        dataset_wells=ds_wells,
    )


@app.post("/api/plate-maps/import")
async def api_import_plate_map(
    file: UploadFile = File(...),
    experiment_id: str = Form(...),
    dataset_id: str | None = Form(default=None),
    plate_id: str = Form(default="Plate_1"),
    plate_format: int = Form(default=96),
) -> dict[str, Any]:
    suffix = Path(file.filename or "plate_map.csv").suffix or ".csv"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        wells = import_plate_map_file(tmp_path)
        ds_wells = None
        if dataset_id:
            ds = get_dataset(dataset_id)
            if ds:
                ds_wells = _get_dataset_unique_wells(Path(ds["parquet_path"]))
        return save_plate_map(
            experiment_id=experiment_id,
            dataset_id=dataset_id,
            plate_id=plate_id,
            plate_format=plate_format if plate_format in {96, 384} else 96,
            wells=wells,
            dataset_wells=ds_wells,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Plate map import failed: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


@app.get("/api/plate-maps/{dataset_id}/export-csv")
def api_export_plate_map_csv(dataset_id: str) -> Response:
    pm = get_plate_map(dataset_id=dataset_id)
    if not pm:
        raise HTTPException(status_code=404, detail="No plate map saved for this dataset.")
    wells = [WellAnnotation(**w) for w in pm["wells"]]
    csv_text = export_plate_map_csv(wells)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="plate_map_{dataset_id[:8]}.csv"'},
    )


# ---------------------------------------------------------------------------
# QC, DNA Calibration, Thresholds, Plots & Classification
# ---------------------------------------------------------------------------

def _load_dataset_and_mapping(dataset_id: str) -> tuple[dict[str, Any], pl.DataFrame, ColumnMapping]:
    ds = get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    df = pl.read_parquet(ds["parquet_path"])
    return ds, df, mapping


@app.post("/api/analysis/qc-preview")
def api_qc_preview(dataset_id: str = Query(...), qc_config: QCConfig | None = None) -> dict[str, Any]:
    ds, df, mapping = _load_dataset_and_mapping(dataset_id)
    cfg = qc_config or QCConfig()
    try:
        _, _, summary = evaluate_single_cell_qc(
            df, mapping, cfg, plate_format=ds["plate_format"] or 96
        )
        return summary
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/dna-calibration")
def api_dna_calibration(payload: DNACalibrationRequest) -> dict[str, Any]:
    ds, df, mapping = _load_dataset_and_mapping(payload.dataset_id)
    ref_wells = [w.strip().upper() for w in payload.reference_wells if w.strip()]
    if not ref_wells:
        pm = get_plate_map(dataset_id=payload.dataset_id, experiment_id=ds["experiment_id"])
        if pm:
            ref_wells = [
                str(w["well_id"]).upper()
                for w in pm["wells"]
                if w.get("control_type") in {"vehicle_dmso", "untreated"}
            ]

    sub_df = df.filter(pl.col("_well_id").is_in(ref_wells)) if ref_wells else df
    if sub_df.height < 30:
        sub_df = df

    try:
        if payload.use_qc_passed_only:
            qc_pass, _, _ = evaluate_single_cell_qc(
                sub_df, mapping, QCConfig(), plate_format=ds["plate_format"] or 96
            )
            dna_raw, _, _ = compute_dna_raw_series(sub_df, mapping)
            dna_ref = dna_raw[qc_pass]
        else:
            dna_ref, _, _ = compute_dna_raw_series(sub_df, mapping)

        result = calibrate_dna_content(
            dna_reference=dna_ref,
            manual_g1_peak=payload.manual_g1_peak,
            manual_g2_peak=payload.manual_g2_peak,
            manual_g1_cv=payload.manual_g1_cv,
            n_bins=payload.n_bins,
            reference_wells=ref_wells,
        )
        if not ref_wells:
            result["warnings"].append(
                "No Vehicle/DMSO or Untreated reference wells were selected; DNA calibration used all wells. "
                "Assign reference control wells in the Plate Map to avoid treatment-induced shifts."
            )
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/thresholds/estimate")
def api_estimate_thresholds(payload: ThresholdEstimateRequest) -> dict[str, Any]:
    ds, df, mapping = _load_dataset_and_mapping(payload.dataset_id)
    col_map = {
        "edu": mapping.edu_intensity,
        "ph3": mapping.ph3_intensity,
        "cc3": mapping.cc3_intensity,
    }
    col = col_map.get(payload.marker)
    if not col or col not in df.columns:
        raise HTTPException(status_code=400, detail=f"Marker '{payload.marker}' is not mapped in dataset.")

    if payload.use_qc_passed_only:
        qc_pass, _, _ = evaluate_single_cell_qc(df, mapping, QCConfig(), plate_format=ds["plate_format"] or 96)
        df = df.filter(pl.Series(qc_pass))

    all_vals = df[col].cast(pl.Float64, strict=False).to_numpy()
    neg_wells = [w.strip().upper() for w in payload.negative_control_wells if w.strip()]
    pos_wells = [w.strip().upper() for w in payload.positive_control_wells if w.strip()]

    # Auto-pull control wells from plate map if none explicitly supplied
    if not neg_wells or not pos_wells:
        pm = get_plate_map(dataset_id=payload.dataset_id, experiment_id=ds["experiment_id"])
        if pm:
            if not neg_wells:
                if payload.marker == "edu":
                    neg_wells = [w["well_id"] for w in pm["wells"] if w.get("control_type") in {"edu_negative", "background_control"}]
                else:
                    neg_wells = [w["well_id"] for w in pm["wells"] if w.get("control_type") in {"vehicle_dmso", "untreated", "background_control"}]
            if not pos_wells:
                pos_types = {
                    "edu": {"edu_positive", "vehicle_dmso"},
                    "ph3": {"mitotic_enrichment"},
                    "cc3": {"apoptosis_positive"},
                }[payload.marker]
                pos_wells = [w["well_id"] for w in pm["wells"] if w.get("control_type") in pos_types]

    neg_vals = (
        df.filter(pl.col("_well_id").is_in(neg_wells))[col].cast(pl.Float64, strict=False).to_numpy()
        if neg_wells
        else None
    )
    pos_vals = (
        df.filter(pl.col("_well_id").is_in(pos_wells))[col].cast(pl.Float64, strict=False).to_numpy()
        if pos_wells
        else None
    )

    try:
        res = estimate_marker_thresholds(
            all_values=all_vals,
            marker=payload.marker,
            transform=payload.transform,
            cofactor=payload.cofactor,
            negative_values=neg_vals,
            positive_values=pos_vals,
            percentile=payload.percentile,
            mad_k=payload.mad_k,
        )
        res["negative_control_wells_used"] = neg_wells
        res["positive_control_wells_used"] = pos_wells
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/plot")
def api_plot_data(payload: PlotRequest) -> dict[str, Any]:
    ds = get_dataset(payload.dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    pq_path = Path(ds["parquet_path"])
    g1_peak: float | None = None
    if payload.run_id:
        run = get_analysis_run(payload.run_id)
        if run and run.get("classified_parquet_path") and Path(run["classified_parquet_path"]).exists():
            pq_path = Path(run["classified_parquet_path"])
            g1_peak = (run.get("dna_calibration") or {}).get("g1_peak_raw")

    lf = pl.scan_parquet(pq_path)
    if payload.wells:
        w_up = [w.strip().upper() for w in payload.wells]
        lf = lf.filter(pl.col("_well_id").is_in(w_up))
    df = lf.collect()

    eligible_mask: np.ndarray | None = None
    if payload.use_qc_passed_only and "_qc_passed" in df.columns:
        eligible_mask = df["_qc_passed"].to_numpy().astype(bool)

    try:
        return build_plot_payload(
            df=df,
            x_feature=payload.x_feature,
            y_feature=payload.y_feature,
            x_transform=payload.x_transform,
            y_transform=payload.y_transform,
            x_cofactor=payload.x_cofactor,
            y_cofactor=payload.y_cofactor,
            mapping=mapping,
            g1_peak=g1_peak,
            eligible_mask=eligible_mask,
            max_points=payload.max_points,
            n_bins=payload.n_bins,
            gates=payload.gates,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/gate-assistant")
def api_gate_assistant(
    dataset_id: str = Query(...),
    run_id: str | None = Query(default=None),
) -> dict[str, Any]:
    ds, df, mapping = _load_dataset_and_mapping(dataset_id)
    pm = get_plate_map(dataset_id=dataset_id, experiment_id=ds["experiment_id"])
    ref_wells = (
        [w["well_id"] for w in pm["wells"] if w.get("control_type") in {"vehicle_dmso", "untreated"}]
        if pm
        else []
    )
    sub_df = df.filter(pl.col("_well_id").is_in(ref_wells)) if ref_wells else df
    qc_pass, _, _ = evaluate_single_cell_qc(df, mapping, QCConfig(), plate_format=ds["plate_format"] or 96)
    dna_ref, _, _ = compute_dna_raw_series(sub_df, mapping)
    dna_cal = calibrate_dna_content(dna_ref, reference_wells=ref_wells)

    qc_df = df.filter(pl.Series(qc_pass))
    t_ests: dict[str, dict[str, Any]] = {}
    for m_key, col in [("edu", mapping.edu_intensity), ("ph3", mapping.ph3_intensity), ("cc3", mapping.cc3_intensity)]:
        if col and col in qc_df.columns:
            vals = qc_df[col].cast(pl.Float64, strict=False).to_numpy()
            t_ests[m_key] = estimate_marker_thresholds(vals, marker=m_key, transform="arcsinh", cofactor=150.0)

    cls_cfg = ClassificationConfig(**(dna_cal.get("suggested_dna_boundaries") or {}))
    cls_sum = None
    if run_id:
        run = get_analysis_run(run_id)
        if run:
            cls_sum = run.get("classification_summary")
            if run.get("classification_config"):
                cls_cfg = ClassificationConfig(**run["classification_config"])

    return generate_gate_quality_report(dna_cal, t_ests, cls_cfg, cls_sum)


@app.post("/api/analysis/classify")
def api_run_classification(payload: RunClassificationRequest) -> dict[str, Any]:
    ds, df, mapping = _load_dataset_and_mapping(payload.dataset_id)
    val = validate_column_mapping(mapping, ds["columns"])
    if not val["valid"]:
        raise HTTPException(status_code=400, detail="; ".join(val["errors"]))

    all_warnings: list[str] = list(val["warnings"])

    # 1. Non-destructive single-cell QC
    qc_passed, qc_reason, qc_summary = evaluate_single_cell_qc(
        df, mapping, payload.qc_config, plate_format=ds["plate_format"] or 96
    )
    all_warnings.extend(qc_summary.get("warnings", []))

    # 2. DNA-content calibration on reference wells (NEVER normalize each treated well independently)
    ref_wells = [w.strip().upper() for w in payload.reference_wells if w.strip()]
    if not ref_wells:
        pm = get_plate_map(dataset_id=payload.dataset_id, experiment_id=payload.experiment_id)
        if pm:
            ref_wells = [
                str(w["well_id"]).upper()
                for w in pm["wells"]
                if w.get("control_type") in {"vehicle_dmso", "untreated"}
            ]
    dna_raw_all, _, _ = compute_dna_raw_series(df, mapping)
    if ref_wells:
        ref_mask = qc_passed & np.isin(df["_well_id"].to_numpy(), ref_wells)
        dna_ref = dna_raw_all[ref_mask]
        if dna_ref.size < 30:
            dna_ref = dna_raw_all[qc_passed]
            all_warnings.append("Reference wells had <30 QC-passed cells; fell back to all QC-passed cells for DNA calibration.")
    else:
        dna_ref = dna_raw_all[qc_passed]
        all_warnings.append("No Vehicle/DMSO reference wells supplied; DNA calibration used all QC-passed cells.")

    dna_cal = calibrate_dna_content(
        dna_reference=dna_ref,
        manual_g1_peak=payload.manual_g1_peak,
        manual_g2_peak=payload.manual_g2_peak,
        reference_wells=ref_wells,
    )
    all_warnings.extend(dna_cal.get("warnings", []))

    # 3. Biologically constrained cell-cycle & apoptosis classification
    classified_df, cls_summary = classify_cells(
        df=df,
        mapping=mapping,
        qc_passed=qc_passed,
        qc_reason=qc_reason,
        g1_peak_raw=dna_cal["g1_peak_raw"],
        thresholds=payload.thresholds,
        cfg=payload.classification_config,
    )
    all_warnings.extend(cls_summary.get("warnings", []))

    # Persist classified Parquet cache (never modifies raw source file)
    data_dir = get_data_dir()
    classified_path = validate_safe_path(
        data_dir / "classified" / f"{payload.dataset_id}_{uuid.uuid4().hex[:8]}.parquet",
        allowed_root=data_dir,
    )
    classified_df.write_parquet(classified_path, compression="zstd")

    run_record = save_analysis_run(
        experiment_id=payload.experiment_id,
        dataset_id=payload.dataset_id,
        name=payload.run_name,
        qc_config=payload.qc_config.model_dump(),
        qc_summary=qc_summary,
        dna_calibration=dna_cal,
        thresholds={k: v.model_dump() for k, v in payload.thresholds.items()},
        gates=[g.model_dump() for g in payload.gates],
        classification_config=payload.classification_config.model_dump(),
        classification_summary=cls_summary,
        classified_parquet_path=str(classified_path),
        warnings=list(dict.fromkeys(all_warnings)),
    )
    return run_record


@app.get("/api/analysis/runs")
def api_list_runs(dataset_id: str | None = None, experiment_id: str | None = None) -> list[dict[str, Any]]:
    return list_analysis_runs(dataset_id=dataset_id, experiment_id=experiment_id)


@app.get("/api/analysis/runs/{run_id}")
def api_get_run(run_id: str) -> dict[str, Any]:
    run = get_analysis_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return run


@app.get("/api/analysis/runs/{run_id}/summaries")
def api_run_summaries(
    run_id: str,
    denominator: str = Query(default="qc_passed"),
) -> dict[str, Any]:
    run = get_analysis_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    ds = get_dataset(run["dataset_id"])
    if not ds:
        raise HTTPException(status_code=404, detail="Associated dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    pm = get_plate_map(dataset_id=ds["id"], experiment_id=ds["experiment_id"])
    return compute_well_summaries(
        classified_parquet_path=Path(run["classified_parquet_path"]),
        mapping=mapping,
        plate_map_wells=pm["wells"] if pm else None,
        denominator=denominator,
    )


@app.get("/api/analysis/runs/{run_id}/well/{well_id}")
def api_well_inspector(
    run_id: str,
    well_id: str,
    denominator: str = Query(default="qc_passed"),
) -> dict[str, Any]:
    run = get_analysis_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    ds = get_dataset(run["dataset_id"])
    if not ds:
        raise HTTPException(status_code=404, detail="Associated dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    pm = get_plate_map(dataset_id=ds["id"], experiment_id=ds["experiment_id"])
    summaries = compute_well_summaries(
        classified_parquet_path=Path(run["classified_parquet_path"]),
        mapping=mapping,
        plate_map_wells=pm["wells"] if pm else None,
        denominator=denominator,
    )
    wid = well_id.strip().upper()
    well_rec = next((w for w in summaries["wells"] if w["well_id"] == wid), None)
    if not well_rec:
        raise HTTPException(status_code=404, detail=f"Well '{wid}' not found in run.")

    w_df = pl.scan_parquet(run["classified_parquet_path"]).filter(pl.col("_well_id") == wid).collect()
    qc_mask = w_df["_qc_passed"].to_numpy().astype(bool) if "_qc_passed" in w_df.columns else None
    g1_peak = (run.get("dna_calibration") or {}).get("g1_peak_raw")

    dna_hist = build_plot_payload(
        w_df, x_feature="_dna_norm", x_transform="linear", mapping=mapping, g1_peak=g1_peak, eligible_mask=qc_mask, n_bins=90
    )
    edu_scatter = None
    if mapping.edu_intensity:
        edu_scatter = build_plot_payload(
            w_df,
            x_feature="_dna_norm",
            y_feature="edu",
            x_transform="linear",
            y_transform="arcsinh",
            mapping=mapping,
            g1_peak=g1_peak,
            eligible_mask=qc_mask,
            max_points=6000,
        )
    return {
        "well": well_rec,
        "dna_histogram": dna_hist,
        "dna_vs_edu": edu_scatter,
    }


# ---------------------------------------------------------------------------
# Pharmacology
# ---------------------------------------------------------------------------

@app.post("/api/pharmacology/fit")
def api_pharmacology_fit(payload: PharmacologyRequest) -> dict[str, Any]:
    run = get_analysis_run(payload.run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    ds = get_dataset(run["dataset_id"])
    if not ds:
        raise HTTPException(status_code=404, detail="Associated dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    pm = get_plate_map(dataset_id=ds["id"], experiment_id=ds["experiment_id"])
    summaries = compute_well_summaries(
        classified_parquet_path=Path(run["classified_parquet_path"]),
        mapping=mapping,
        plate_map_wells=pm["wells"] if pm else None,
        denominator=payload.denominator,
    )
    return run_pharmacology_analysis(
        well_summaries=summaries["wells"],
        endpoint=payload.endpoint,
        model=payload.model,
        direction=payload.direction,
        compounds=payload.compounds or None,
        cell_lines=payload.cell_lines or None,
        absolute_threshold=payload.absolute_threshold,
        t0_wells=payload.t0_wells or None,
        t0_baseline_override=payload.t0_baseline_override,
    )


# ---------------------------------------------------------------------------
# Multi-Plate / Cross-Version Comparison & Publication Scientific Figures
# ---------------------------------------------------------------------------

@app.post("/api/analysis/compare-runs")
def api_compare_runs(payload: CompareRunsRequest) -> dict[str, Any]:
    run_items: list[dict[str, Any]] = []
    for rid in payload.run_ids:
        run, ds, _, summ = _load_run_bundle(rid, denominator=payload.denominator)
        run_items.append({"run": run, "dataset": ds, "summary": summ})
    try:
        return compare_runs_payload(run_items, endpoint=payload.endpoint)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/figures/data")
def api_figure_data(payload: FigureDataRequest) -> dict[str, Any]:
    run, ds, _, summ = _load_run_bundle(payload.run_id, denominator=payload.denominator)
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    try:
        return build_figure_data(
            figure_type=payload.figure_type,
            classified_parquet_path=Path(run["classified_parquet_path"]),
            mapping=mapping,
            summary_payload=summ,
            endpoint=payload.endpoint,
            marker=payload.marker,
            max_groups=payload.max_groups,
            selected_compounds=payload.selected_compounds or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/exports/figures/render")
def api_export_figure_render(payload: FigureExportRequest) -> Response:
    run, ds, _, summ = _load_run_bundle(payload.run_id, denominator=payload.denominator)
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    try:
        fig_data = build_figure_data(
            figure_type=payload.figure_type,
            classified_parquet_path=Path(run["classified_parquet_path"]),
            mapping=mapping,
            summary_payload=summ,
            endpoint=payload.endpoint,
            marker=payload.marker,
            max_groups=payload.max_groups,
            selected_compounds=payload.selected_compounds or None,
        )
        raw_bytes, media = render_publication_figure(
            fig_data=fig_data,
            fmt=payload.format,
            width_in=payload.width_in,
            height_in=payload.height_in,
            dpi=payload.dpi,
            title_override=payload.title_override,
            x_label_override=payload.x_label_override,
            y_label_override=payload.y_label_override,
            font_size=payload.font_size,
            show_error_bars=payload.show_error_bars,
            show_legend=payload.show_legend,
            background=payload.background,
            color_overrides=payload.color_overrides,
        )
        fname = f"oncolab_{payload.figure_type}_{payload.run_id[:8]}.{payload.format}"
        return Response(
            content=raw_bytes,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Figure export failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Phase 6: Exploratory Phenotyping, Calibrated Supervised ML, 3D Organoids & Interpretation
# ---------------------------------------------------------------------------

@app.post("/api/analysis/phenotyping")
def api_exploratory_phenotyping(payload: PhenotypingRequest) -> dict[str, Any]:
    run, ds, pm, _ = _load_run_bundle(payload.run_id)
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    try:
        return run_exploratory_phenotyping(
            classified_parquet_path=Path(run["classified_parquet_path"]),
            mapping=mapping,
            plate_map_wells=pm["wells"] if pm else None,
            embedding_method=payload.embedding_method,
            cluster_method=payload.cluster_method,
            n_clusters=payload.n_clusters,
            max_cells=payload.max_cells,
            extra_features=payload.extra_features,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/ml-evaluate")
def api_ml_evaluate(payload: SupervisedMLRequest) -> dict[str, Any]:
    run, ds, pm, _ = _load_run_bundle(payload.run_id)
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    try:
        return evaluate_supervised_ml_classifier(
            classified_parquet_path=Path(run["classified_parquet_path"]),
            mapping=mapping,
            plate_map_wells=pm["wells"] if pm else None,
            model_type=payload.model_type,
            calibration_method=payload.calibration_method,
            group_by=payload.group_by,
            max_cells=payload.max_cells,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/organoids-3d")
def api_organoids_3d(payload: Organoid3DRequest) -> dict[str, Any]:
    run, ds, pm, _ = _load_run_bundle(payload.run_id)
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    try:
        return analyze_3d_organoids(
            classified_parquet_path=Path(run["classified_parquet_path"]),
            mapping=mapping,
            plate_map_wells=pm["wells"] if pm else None,
            core_radius_fraction=payload.core_radius_fraction,
            min_cells_per_organoid=payload.min_cells_per_organoid,
            n_depth_bins=payload.n_depth_bins,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analysis/interpret")
def api_interpret_run(payload: InterpretationRequest) -> dict[str, Any]:
    run, _, _, summ = _load_run_bundle(payload.run_id, denominator=payload.denominator)
    pharm = run_pharmacology_analysis(summ["wells"], endpoint=payload.pharmacology_endpoint)
    return generate_structured_interpretation(run, summ, pharmacology_payload=pharm)


# ---------------------------------------------------------------------------
# Exports & Reports
# ---------------------------------------------------------------------------

def _load_run_bundle(run_id: str, denominator: str = "qc_passed"):
    run = get_analysis_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    ds = get_dataset(run["dataset_id"])
    if not ds:
        raise HTTPException(status_code=404, detail="Associated dataset not found.")
    mapping = ColumnMapping(**(ds.get("mapping") or {}))
    pm = get_plate_map(dataset_id=ds["id"], experiment_id=ds["experiment_id"])
    summaries = compute_well_summaries(
        classified_parquet_path=Path(run["classified_parquet_path"]),
        mapping=mapping,
        plate_map_wells=pm["wells"] if pm else None,
        denominator=denominator,
    )
    return run, ds, pm, summaries


@app.get("/api/exports/runs/{run_id}/single-cell")
def api_export_single_cell(run_id: str, fmt: str = Query(default="csv")) -> FileResponse:
    run, ds, pm, _ = _load_run_bundle(run_id)
    ext = "parquet" if fmt == "parquet" else "csv"
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"single_cell_{run_id[:8]}_v{run['version_number']}.{ext}",
        allowed_root=data_dir,
    )
    export_single_cell_file(
        classified_parquet_path=Path(run["classified_parquet_path"]),
        plate_map_wells=pm["wells"] if pm else None,
        output_path=out_path,
        fmt=ext,
    )
    media = "application/octet-stream" if ext == "parquet" else "text/csv"
    return FileResponse(str(out_path), filename=out_path.name, media_type=media)


@app.get("/api/exports/runs/{run_id}/well-summary-csv")
def api_export_well_csv(run_id: str, denominator: str = Query(default="qc_passed")) -> FileResponse:
    run, _, _, summaries = _load_run_bundle(run_id, denominator=denominator)
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"well_summary_{run_id[:8]}_v{run['version_number']}.csv",
        allowed_root=data_dir,
    )
    export_well_summaries_csv(summaries["wells"], out_path)
    return FileResponse(str(out_path), filename=out_path.name, media_type="text/csv")


@app.get("/api/exports/runs/{run_id}/excel")
def api_export_excel(run_id: str, denominator: str = Query(default="qc_passed")) -> FileResponse:
    run, ds, pm, summaries = _load_run_bundle(run_id, denominator=denominator)
    pharm = run_pharmacology_analysis(summaries["wells"], endpoint="pct_s")
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"oncolab_report_{run_id[:8]}_v{run['version_number']}.xlsx",
        allowed_root=data_dir,
    )
    export_excel_report(out_path, run, ds, pm, summaries, pharmacology_payload=pharm)
    return FileResponse(
        str(out_path),
        filename=out_path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.get("/api/exports/runs/{run_id}/prism-csv")
def api_export_prism(
    run_id: str,
    endpoint: str = Query(default="pct_s"),
    denominator: str = Query(default="qc_passed"),
) -> FileResponse:
    run, _, _, summaries = _load_run_bundle(run_id, denominator=denominator)
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"prism_{endpoint}_{run_id[:8]}.csv",
        allowed_root=data_dir,
    )
    export_prism_table_csv(summaries["wells"], endpoint, out_path)
    return FileResponse(str(out_path), filename=out_path.name, media_type="text/csv")


@app.get("/api/exports/runs/{run_id}/html-report")
def api_export_html(run_id: str, denominator: str = Query(default="qc_passed")) -> FileResponse:
    run, ds, _, summaries = _load_run_bundle(run_id, denominator=denominator)
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"report_{run_id[:8]}_v{run['version_number']}.html",
        allowed_root=data_dir,
    )
    export_html_report(out_path, run, ds, summaries)
    return FileResponse(str(out_path), filename=out_path.name, media_type="text/html")


@app.get("/api/exports/runs/{run_id}/pdf-report")
def api_export_pdf(run_id: str, denominator: str = Query(default="qc_passed")) -> FileResponse:
    run, ds, _, summaries = _load_run_bundle(run_id, denominator=denominator)
    pharm = run_pharmacology_analysis(summaries["wells"], endpoint="pct_s")
    data_dir = get_data_dir()
    out_path = validate_safe_path(
        data_dir / "exports" / f"scientific_report_{run_id[:8]}_v{run['version_number']}.pdf",
        allowed_root=data_dir,
    )
    export_pdf_scientific_report(out_path, run, ds, summaries, pharmacology_payload=pharm)
    return FileResponse(str(out_path), filename=out_path.name, media_type="application/pdf")


@app.get("/api/exports/runs/{run_id}/manifest")
def api_export_manifest(run_id: str) -> Response:
    run, ds, pm, _ = _load_run_bundle(run_id)
    manifest = build_reproducible_manifest(run, ds, pm)
    return Response(
        content=dumps(manifest),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="manifest_{run_id[:8]}_v{run["version_number"]}.json"'},
    )


@app.get("/api/exports/runs/{run_id}/gates-json")
def api_export_gates(run_id: str) -> Response:
    run = get_analysis_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    payload = {
        "software_version": APP_VERSION,
        "dna_calibration": {
            k: v for k, v in (run.get("dna_calibration") or {}).items() if not k.startswith("histogram")
        },
        "thresholds": run.get("thresholds", {}),
        "classification_config": run.get("classification_config", {}),
        "gates": run.get("gates", []),
    }
    return Response(
        content=dumps(payload),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="gates_{run_id[:8]}.json"'},
    )


# ---------------------------------------------------------------------------
# Background Jobs
# ---------------------------------------------------------------------------

@app.get("/api/jobs")
def api_list_jobs() -> list[dict[str, Any]]:
    return job_manager.list_recent()


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str) -> dict[str, Any]:
    job = job_manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.post("/api/jobs/{job_id}/cancel")
def api_cancel_job(job_id: str) -> dict[str, Any]:
    ok = job_manager.cancel(job_id)
    return {"job_id": job_id, "cancelled": ok}


# ---------------------------------------------------------------------------
# Serve Built Frontend SPA (when available)
# ---------------------------------------------------------------------------

FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
else:
    @app.get("/")
    def root_notice() -> PlainTextResponse:
        return PlainTextResponse(
            f"{APP_NAME} v{APP_VERSION} API is running. Build frontend (`npm --prefix frontend run build`) "
            "or run Vite dev server to view the web interface."
        )


def run_server() -> None:
    """Launch local-first FastAPI server bound strictly to 127.0.0.1 by default."""
    uvicorn.run(
        "backend.api.main:app",
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run_server()
