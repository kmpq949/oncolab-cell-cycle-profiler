"""Plate management, 96/384-well validation, and CSV/Excel plate map import & export."""

from __future__ import annotations

import csv
import io
import math
import re
import uuid
from pathlib import Path
from typing import Any

import openpyxl

from backend.core.database import dumps, get_conn, loads, utc_now
from backend.core.models import WellAnnotation
from backend.importers.harmony.parser import normalize_well_string

VALID_UNITS = {"pM", "nM", "uM", "µM", "mM", "M", "ng/mL", "ug/mL", "µg/mL", "mg/mL", "%", "v/v%", "ratio", ""}
CONCENTRATION_TO_UM: dict[str, float] = {
    "pm": 1e-6,
    "nm": 1e-3,
    "um": 1.0,
    "µm": 1.0,
    "μm": 1.0,
    "mm": 1e3,
    "m": 1e6,
}


def convert_to_uM(conc: float | None, unit: str) -> float | None:
    """Convert molar concentration into micromolar (µM) when unit is molar."""
    if conc is None or not math.isfinite(conc):
        return None
    factor = CONCENTRATION_TO_UM.get(unit.strip().lower())
    if factor is None:
        return conc
    return conc * factor


def all_plate_wells(plate_format: int) -> list[str]:
    """Return ordered standardized well IDs for 96-well (A01-H12) or 384-well (A01-P24)."""
    n_rows, n_cols = (8, 12) if plate_format == 96 else (16, 24)
    return [f"{chr(ord('A') + r)}{c:02d}" for r in range(n_rows) for c in range(1, n_cols + 1)]


def is_valid_well_for_format(well_id: str, plate_format: int) -> bool:
    m = re.match(r"^([A-P])(\d{2})$", well_id)
    if not m:
        return False
    r_idx = ord(m.group(1)) - ord("A") + 1
    c_idx = int(m.group(2))
    max_r, max_c = (8, 12) if plate_format == 96 else (16, 24)
    return 1 <= r_idx <= max_r and 1 <= c_idx <= max_c


def validate_plate_map(
    wells: list[WellAnnotation],
    plate_format: int,
    dataset_wells: list[str] | None = None,
) -> dict[str, Any]:
    """Validate plate map integrity before analysis."""
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    duplicates: list[str] = []
    out_of_bounds: list[str] = []
    invalid_conc: list[str] = []

    for w in wells:
        wid = normalize_well_string(w.well_id)
        if wid in seen:
            duplicates.append(wid)
        seen.add(wid)
        if not is_valid_well_for_format(wid, plate_format):
            out_of_bounds.append(wid)
        if w.concentration is not None:
            if not math.isfinite(w.concentration) or w.concentration < 0:
                invalid_conc.append(f"{wid}={w.concentration}")
        if w.concentration_unit and w.concentration_unit.strip() not in VALID_UNITS:
            warnings.append(f"Non-standard concentration unit '{w.concentration_unit}' in well {wid}.")

    if duplicates:
        errors.append(f"Duplicate well annotations detected: {', '.join(sorted(set(duplicates))[:15])}.")
    if out_of_bounds:
        errors.append(
            f"{len(out_of_bounds)} well(s) exceed {plate_format}-well plate dimensions: "
            f"{', '.join(out_of_bounds[:12])}."
        )
    if invalid_conc:
        errors.append(f"Invalid negative or non-finite concentrations: {', '.join(invalid_conc[:12])}.")

    missing_from_map: list[str] = []
    unmatched_in_data: list[str] = []
    if dataset_wells is not None:
        ds_set = {normalize_well_string(w) for w in dataset_wells if w and w != "UNKNOWN"}
        missing_from_map = sorted(ds_set - seen)
        unmatched_in_data = sorted(seen - ds_set)
        if missing_from_map:
            warnings.append(
                f"{len(missing_from_map)} well(s) present in dataset have no plate-map annotation "
                f"(e.g., {', '.join(missing_from_map[:10])})."
            )
        if unmatched_in_data:
            warnings.append(
                f"{len(unmatched_in_data)} plate-map well(s) have no single-cell records in the dataset."
            )

    ref_controls = [w.well_id for w in wells if w.control_type in {"vehicle_dmso", "untreated"}]
    if not ref_controls:
        warnings.append(
            "No Vehicle/DMSO or Untreated reference control wells assigned. "
            "Reference wells are strongly recommended for DNA-content calibration."
        )

    return {
        "valid": len(errors) == 0,
        "plate_format": plate_format,
        "annotated_wells": len(seen),
        "reference_control_count": len(ref_controls),
        "missing_from_map": missing_from_map,
        "unmatched_in_data": unmatched_in_data,
        "errors": errors,
        "warnings": warnings,
    }


def _parse_float_opt(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"na", "n/a", "nan", "null", "none", "-"}:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def parse_plate_map_rows(rows: list[dict[str, Any]]) -> list[WellAnnotation]:
    """Normalize arbitrary CSV/Excel plate map rows into WellAnnotation models."""
    col_aliases = {
        "well_id": ["well_id", "well", "wellname", "well name", "well_position", "position"],
        "cell_line": ["cell_line", "cell line", "cellline", "model", "cell_model"],
        "organoid_model": ["organoid_model", "organoid", "organoid model", "pdo_model"],
        "model_type": ["model_type", "assay_type", "dimension"],
        "compound": ["compound", "drug", "treatment", "agent", "compound_name"],
        "concentration": ["concentration", "conc", "dose", "concentration_value"],
        "concentration_unit": ["concentration_unit", "conc_unit", "unit", "dose_unit"],
        "treatment_duration_h": ["treatment_duration_h", "duration_h", "duration", "hours", "exposure_h"],
        "time_point": ["time_point", "timepoint", "time"],
        "biological_replicate": ["biological_replicate", "bio_rep", "biorep", "replicate", "run"],
        "technical_replicate": ["technical_replicate", "tech_rep", "techrep"],
        "condition": ["condition", "group", "experimental_condition", "treatment_group"],
        "control_type": ["control_type", "control", "well_role", "role"],
        "notes": ["notes", "note", "comment", "comments"],
    }

    annotations: list[WellAnnotation] = []
    for raw in rows:
        lower_map = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}

        def _get(field: str, default: Any = "", _row: dict[str, Any] = lower_map) -> Any:
            for alias in col_aliases[field]:
                if alias in _row and _row[alias] is not None and str(_row[alias]).strip() != "":
                    return _row[alias]
            return default

        raw_well = str(_get("well_id", "")).strip()
        if not raw_well:
            continue
        well_id = normalize_well_string(raw_well)
        ctrl = str(_get("control_type", "treatment")).strip().lower().replace(" ", "_").replace("-", "_")
        if ctrl in {"dmso", "vehicle", "vehicle_control", "dmso_control"}:
            ctrl = "vehicle_dmso"
        elif ctrl in {"", "sample", "treated", "test"}:
            ctrl = "treatment"

        annotations.append(
            WellAnnotation(
                well_id=well_id,
                cell_line=str(_get("cell_line", "")).strip(),
                organoid_model=str(_get("organoid_model", "")).strip(),
                model_type=str(_get("model_type", "2d_monolayer")).strip() or "2d_monolayer",
                compound=str(_get("compound", "")).strip(),
                concentration=_parse_float_opt(_get("concentration", None)),
                concentration_unit=str(_get("concentration_unit", "nM")).strip() or "nM",
                treatment_duration_h=_parse_float_opt(_get("treatment_duration_h", None)),
                time_point=str(_get("time_point", "")).strip(),
                biological_replicate=str(_get("biological_replicate", "Rep1")).strip() or "Rep1",
                technical_replicate=str(_get("technical_replicate", "1")).strip() or "1",
                condition=str(_get("condition", "")).strip(),
                control_type=ctrl,
                notes=str(_get("notes", "")).strip(),
            )
        )
    return annotations


def import_plate_map_file(path: Path) -> list[WellAnnotation]:
    """Load a plate map from CSV or Excel (.xlsx)."""
    ext = path.suffix.lower()
    rows: list[dict[str, Any]] = []
    if ext in {".csv", ".tsv", ".txt"}:
        delim = "\t" if ext == ".tsv" else ","
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh, delimiter=delim)
            rows = list(reader)
    elif ext in {".xlsx", ".xls"}:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        wb.close()
        if len(all_rows) >= 2:
            headers = [str(h) if h is not None else "" for h in all_rows[0]]
            for r in all_rows[1:]:
                if any(v is not None for v in r):
                    rows.append({headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))})
    else:
        raise ValueError(f"Unsupported plate map file type: {ext}")
    return parse_plate_map_rows(rows)


def export_plate_map_csv(wells: list[WellAnnotation]) -> str:
    """Serialize plate map to CSV string."""
    buf = io.StringIO()
    fields = list(WellAnnotation.model_fields.keys())
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for w in wells:
        writer.writerow(w.model_dump())
    return buf.getvalue()


def save_plate_map(
    experiment_id: str,
    dataset_id: str | None,
    plate_id: str,
    plate_format: int,
    wells: list[WellAnnotation],
    dataset_wells: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and persist a plate map to SQLite."""
    normalized_wells = [
        w.model_copy(update={"well_id": normalize_well_string(w.well_id)}) for w in wells
    ]
    validation = validate_plate_map(normalized_wells, plate_format, dataset_wells=dataset_wells)
    now = utc_now()
    pm_id = str(uuid.uuid4())
    wells_payload = [w.model_dump() for w in normalized_wells]

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM plate_maps WHERE experiment_id = ? AND COALESCE(dataset_id, '') = COALESCE(?, '') AND plate_id = ?",
            (experiment_id, dataset_id, plate_id),
        ).fetchone()
        if existing:
            pm_id = existing["id"]
            conn.execute(
                """
                UPDATE plate_maps
                SET plate_format = ?, wells_json = ?, validation_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (plate_format, dumps(wells_payload), dumps(validation), now, pm_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO plate_maps (id, experiment_id, dataset_id, plate_id, plate_format, wells_json, validation_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pm_id,
                    experiment_id,
                    dataset_id,
                    plate_id,
                    plate_format,
                    dumps(wells_payload),
                    dumps(validation),
                    now,
                    now,
                ),
            )

    return {
        "id": pm_id,
        "experiment_id": experiment_id,
        "dataset_id": dataset_id,
        "plate_id": plate_id,
        "plate_format": plate_format,
        "wells": wells_payload,
        "validation": validation,
        "updated_at": now,
    }


def get_plate_map(dataset_id: str | None = None, experiment_id: str | None = None) -> dict[str, Any] | None:
    """Fetch the latest plate map for a dataset or experiment."""
    with get_conn() as conn:
        row = None
        if dataset_id:
            row = conn.execute(
                "SELECT * FROM plate_maps WHERE dataset_id = ? ORDER BY updated_at DESC LIMIT 1",
                (dataset_id,),
            ).fetchone()
        if row is None and experiment_id:
            row = conn.execute(
                "SELECT * FROM plate_maps WHERE experiment_id = ? ORDER BY updated_at DESC LIMIT 1",
                (experiment_id,),
            ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "experiment_id": row["experiment_id"],
        "dataset_id": row["dataset_id"],
        "plate_id": row["plate_id"],
        "plate_format": row["plate_format"],
        "wells": loads(row["wells_json"], []),
        "validation": loads(row["validation_json"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
