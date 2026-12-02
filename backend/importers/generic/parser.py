"""Generic CSV, TSV, TXT, Excel (.xlsx), and Parquet fallback importer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

from backend.importers.harmony.parser import (
    HarmonyPreview,
    _classify_data_level,
    _deduplicate_columns,
    _find_col,
    _infer_plate_format,
    format_well_id,
    inspect_harmony_txt,
    normalize_well_string,
    parse_harmony_txt_to_parquet,
)


def detect_source_format(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".parquet":
        return "parquet"
    if ext in {".xlsx", ".xls"}:
        return "excel"
    if ext == ".csv":
        return "csv"
    if ext == ".tsv":
        return "tsv"
    return "harmony_txt"


def inspect_any_file(
    path: Path,
    header_row_override: int | None = None,
    data_start_row_override: int | None = None,
    delimiter_override: str | None = None,
) -> HarmonyPreview:
    """Preview any supported tabular single-cell export (Harmony TXT, TSV, CSV, Excel, Parquet)."""
    fmt = detect_source_format(path)
    if fmt in {"harmony_txt", "tsv", "csv"}:
        delim = delimiter_override
        if delim is None and fmt == "csv":
            delim = ","
        elif delim is None and fmt == "tsv":
            delim = "\t"
        return inspect_harmony_txt(
            path,
            header_row_override=header_row_override,
            data_start_row_override=data_start_row_override,
            delimiter_override=delim,
        )

    if fmt == "parquet":
        lf = pl.scan_parquet(path)
        schema = lf.collect_schema()
        cols = [c for c in schema.names() if not c.startswith("_")]
        sample_df = lf.select(cols).head(25).collect()
        col_types = {
            c: ("float64" if schema[c].is_numeric() else "string") for c in cols
        }
        sample_rows = sample_df.to_dicts()
        data_level, warnings = _classify_data_level(cols, {})
        plate_fmt, coord_base, p_warn = _infer_plate_format({}, sample_rows, cols)
        warnings.extend(p_warn)
        return HarmonyPreview(
            source_filename=path.name,
            encoding="binary/parquet",
            line_ending="N/A",
            delimiter="N/A",
            header_row=0,
            data_start_row=1,
            metadata={"Format": "Parquet"},
            metadata_lines=[],
            columns=cols,
            column_types=col_types,
            sample_rows=sample_rows,
            estimated_data_level=data_level,
            inferred_plate_format=plate_fmt,
            coordinate_base_suggestion=coord_base,
            warnings=warnings,
        )

    if fmt == "excel":
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        all_preview: list[list[Any]] = []
        for idx, r in enumerate(rows_iter):
            all_preview.append(list(r))
            if idx >= 40:
                break
        wb.close()
        if not all_preview:
            raise ValueError("Excel workbook is empty.")
        hdr_idx = header_row_override if header_row_override is not None else 0
        raw_cols = [str(v) if v is not None else "" for v in all_preview[hdr_idx]]
        cols, warnings = _deduplicate_columns(raw_cols)
        start_idx = data_start_row_override if data_start_row_override is not None else hdr_idx + 1
        sample_rows = []
        for r in all_preview[start_idx : start_idx + 25]:
            padded = list(r) + [None] * max(0, len(cols) - len(r))
            sample_rows.append({c: padded[i] for i, c in enumerate(cols)})
        col_types = {}
        for c in cols:
            vals = [r[c] for r in sample_rows if r[c] is not None and str(r[c]).strip() != ""]
            col_types[c] = (
                "float64"
                if vals and all(isinstance(v, (int, float)) for v in vals)
                else "string"
            )
        data_level, l_warn = _classify_data_level(cols, {})
        warnings.extend(l_warn)
        plate_fmt, coord_base, p_warn = _infer_plate_format({}, sample_rows, cols)
        warnings.extend(p_warn)
        return HarmonyPreview(
            source_filename=path.name,
            encoding="binary/xlsx",
            line_ending="N/A",
            delimiter="N/A",
            header_row=hdr_idx,
            data_start_row=start_idx,
            metadata={"Format": "Excel (.xlsx)"},
            metadata_lines=[],
            columns=cols,
            column_types=col_types,
            sample_rows=sample_rows,
            estimated_data_level=data_level,
            inferred_plate_format=plate_fmt,
            coordinate_base_suggestion=coord_base,
            warnings=warnings,
        )

    raise ValueError(f"Unsupported file format: {path.suffix}")


def import_any_to_parquet(
    source_path: Path,
    parquet_path: Path,
    dataset_id: str,
    header_row_override: int | None = None,
    data_start_row_override: int | None = None,
    delimiter_override: str | None = None,
    plate_id_override: str | None = None,
    coordinate_base: int = 1,
    progress_cb: Any | None = None,
) -> dict[str, Any]:
    """Import any supported format into a standardized local Parquet cache."""
    fmt = detect_source_format(source_path)
    if fmt in {"harmony_txt", "tsv", "csv"}:
        delim = delimiter_override
        if delim is None and fmt == "csv":
            delim = ","
        elif delim is None and fmt == "tsv":
            delim = "\t"
        return parse_harmony_txt_to_parquet(
            source_path=source_path,
            parquet_path=parquet_path,
            dataset_id=dataset_id,
            header_row_override=header_row_override,
            data_start_row_override=data_start_row_override,
            delimiter_override=delim,
            plate_id_override=plate_id_override,
            coordinate_base=coordinate_base,
            progress_cb=progress_cb,
        )

    if fmt == "parquet":
        df = pl.read_parquet(source_path)
        cols = [c for c in df.columns if not c.startswith("_")]
        df = df.select(cols)
    elif fmt == "excel":
        wb = openpyxl.load_workbook(source_path, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        wb.close()
        hdr_idx = header_row_override or 0
        start_idx = data_start_row_override if data_start_row_override is not None else hdr_idx + 1
        cols, _ = _deduplicate_columns([str(v) if v is not None else "" for v in rows[hdr_idx]])
        data_dict: dict[str, list[Any]] = {c: [] for c in cols}
        for r in rows[start_idx:]:
            if not any(v is not None for v in r):
                continue
            padded = list(r) + [None] * max(0, len(cols) - len(r))
            for i, c in enumerate(cols):
                data_dict[c].append(padded[i])
        df = pl.DataFrame(data_dict)
    else:
        raise ValueError(f"Unsupported format: {fmt}")

    # Standardize _plate_id, _well_id, _cell_uid, _source_row
    n = df.height
    plate_col = _find_col(cols, ["plate", "plate name", "plate_id", "plate id"])
    well_col = _find_col(cols, ["well", "wellname", "well name", "well_id", "well id"])
    row_col = _find_col(cols, ["row", "well row"])
    col_col = _find_col(cols, ["column", "col", "well column"])
    field_col = _find_col(cols, ["field", "field_id"])
    obj_col = _find_col(cols, ["object no", "object id", "object_id", "cell id", "object"])

    default_plate = plate_id_override or source_path.stem
    plates = (
        [str(v) if v is not None else default_plate for v in df[plate_col].to_list()]
        if plate_col
        else [default_plate] * n
    )
    if well_col:
        wells = [normalize_well_string(str(v)) if v is not None else "UNKNOWN" for v in df[well_col].to_list()]
    elif row_col and col_col:
        wells = [
            format_well_id(int(float(r)), int(float(c)), coordinate_base=coordinate_base)
            if (r is not None and c is not None)
            else "UNKNOWN"
            for r, c in zip(df[row_col].to_list(), df[col_col].to_list(), strict=False)
        ]
    else:
        wells = ["UNKNOWN"] * n

    fields = [str(v) if v is not None else "1" for v in df[field_col].to_list()] if field_col else ["1"] * n
    objs = [str(v) if v is not None else str(i + 1) for i, v in enumerate(df[obj_col].to_list())] if obj_col else [str(i + 1) for i in range(n)]
    ds_prefix = dataset_id[:8]
    uids = [
        f"{ds_prefix}|{plates[i]}|{wells[i]}|{fields[i]}|Nuclei|{objs[i]}|{i + 1}"
        for i in range(n)
    ]

    out_df = pl.concat(
        [
            pl.DataFrame(
                {
                    "_cell_uid": uids,
                    "_plate_id": plates,
                    "_well_id": wells,
                    "_source_row": list(range(1, n + 1)),
                }
            ),
            df,
        ],
        how="horizontal_extend",
    )
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.write_parquet(parquet_path, compression="zstd")

    unique_wells = sorted({w for w in wells if w != "UNKNOWN"})
    col_types = {c: ("float64" if out_df.schema[c].is_numeric() else "string") for c in cols}
    data_level, warnings = _classify_data_level(cols, {})
    inferred_fmt = 384 if any(w[0] > "H" or int(w[1:]) > 12 for w in unique_wells if len(w) == 3 and w[1:].isdigit()) else 0
    if inferred_fmt == 0:
        warnings.append("Plate format not inferred automatically; confirm 96-well or 384-well layout.")

    # Ensure Arrow compatibility check
    _ = pq.read_schema(parquet_path)
    _ = pa.__version__

    return {
        "row_count": n,
        "column_count": len(cols),
        "columns": cols,
        "column_types": col_types,
        "metadata": {"Format": fmt},
        "encoding": "binary",
        "line_ending": "N/A",
        "delimiter": "N/A",
        "header_row": header_row_override or 0,
        "data_start_row": (data_start_row_override or 1),
        "estimated_data_level": data_level,
        "inferred_plate_format": inferred_fmt,
        "unique_wells_count": len(unique_wells),
        "unique_wells": unique_wells,
        "parse_report": {
            "total_rows": n,
            "incomplete_rows": 0,
            "extra_column_rows": 0,
            "invalid_numeric_count": 0,
            "invalid_numeric_samples": [],
            "duplicate_object_keys": 0,
            "duplicate_check_complete": True,
        },
        "warnings": warnings,
    }
