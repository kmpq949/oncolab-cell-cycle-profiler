"""Native Revvity/PerkinElmer Harmony single-cell TXT parser with streaming Parquet conversion.

Targets Harmony exports such as:
    "Evaluation Results per Well and Object (Tab-separated Text)"

Supports variations across Harmony versions (4.x / 5.x), metadata preambles,
optional ``[Data]`` section markers, scientific notation, missing/NaN values,
and manual header/data-start overrides.

Note: Compatibility is verified against synthetic Harmony-style fixtures in v0.1.0;
validation against real instrument TXT exports across Harmony versions remains
required before production sign-off.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "—", "inf", "-inf", "#n/a", "#value!", "#div/0!"}

HARMONY_HEADER_KEYWORDS = {
    "row",
    "column",
    "col",
    "well",
    "wellname",
    "well name",
    "field",
    "plane",
    "timepoint",
    "object no",
    "object id",
    "object",
    "cell id",
    "nuclei",
    "plate",
    "plate name",
    "compound",
    "concentration",
    "population",
    "bounding box",
    "x",
    "y",
}

OBJECT_LEVEL_TOKENS = {
    "object no",
    "object id",
    "objectno",
    "objectid",
    "cell id",
    "cell_id",
    "cellid",
    "object",
    "nucleus id",
    "field",
    "x [px]",
    "y [px]",
    "position x",
    "position y",
}

WELL_SUMMARY_TOKENS = {
    "number of analyzed fields",
    "number of objects",
    "cell count",
    "- mean per well",
    "- sum per well",
    "- sd per well",
}

ROW_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def format_well_id(row: int, col: int, coordinate_base: int = 1) -> str:
    """Convert numeric row and column coordinates into standardized well ID (e.g. A01, P24)."""
    r_idx = row - coordinate_base
    c_num = col if coordinate_base == 1 else col + 1
    if r_idx < 0 or r_idx >= len(ROW_LETTERS) or c_num < 1:
        return f"R{row}C{col}"
    return f"{ROW_LETTERS[r_idx]}{c_num:02d}"


def normalize_well_string(val: str) -> str:
    """Standardize well string such as 'A1', 'a01', 'B 12' -> 'A01', 'B12'."""
    s = val.strip().upper().replace(" ", "")
    m = re.match(r"^([A-P])0*(\d{1,2})$", s)
    if m:
        return f"{m.group(1)}{int(m.group(2)):02d}"
    return s


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming 1 MB blocks."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def detect_encoding_and_eol(path: Path) -> tuple[str, str]:
    """Detect text encoding and dominant line ending from file header bytes."""
    with path.open("rb") as fh:
        raw = fh.read(65536)

    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        encoding = "utf-16"
    elif raw.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    else:
        try:
            raw.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            try:
                raw.decode("cp1252")
                encoding = "cp1252"
            except UnicodeDecodeError:
                encoding = "latin-1"

    decoded = raw.decode(encoding, errors="replace")
    crlf = decoded.count("\r\n")
    lf = decoded.count("\n") - crlf
    cr = decoded.count("\r") - crlf
    if crlf >= lf and crlf >= cr and crlf > 0:
        eol = "CRLF"
    elif cr > lf and cr > 0:
        eol = "CR"
    else:
        eol = "LF"
    return encoding, eol


def _is_numeric_token(tok: str) -> bool:
    s = tok.strip()
    if s.lower() in MISSING_TOKENS:
        return True
    try:
        v = float(s)
        return not math.isnan(v) or s.lower() == "nan"
    except ValueError:
        return False


def _detect_delimiter(sample_lines: list[str]) -> str:
    """Detect column delimiter favoring tab for Harmony TXT files."""
    counts = {"\t": 0, ",": 0, ";": 0}
    for line in sample_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("["):
            continue
        for sep in counts:
            counts[sep] += stripped.count(sep)
    if counts["\t"] > 0 and counts["\t"] >= max(counts[","], counts[";"]) * 0.5:
        return "\t"
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else "\t"


@dataclass
class HarmonyPreview:
    """Structured preview returned before committing an import."""

    source_filename: str
    encoding: str
    line_ending: str
    delimiter: str
    header_row: int
    data_start_row: int
    metadata: dict[str, Any]
    metadata_lines: list[str]
    columns: list[str]
    column_types: dict[str, str]
    sample_rows: list[dict[str, Any]]
    estimated_data_level: str  # "object_level" | "well_summary" | "unknown"
    inferred_plate_format: int  # 0 (ambiguous), 96, or 384
    coordinate_base_suggestion: int
    warnings: list[str] = field(default_factory=list)


def _deduplicate_columns(raw_cols: list[str]) -> tuple[list[str], list[str]]:
    seen: dict[str, int] = {}
    out: list[str] = []
    warnings: list[str] = []
    for idx, c in enumerate(raw_cols):
        name = c.strip() or f"Column_{idx + 1}"
        if name in seen:
            seen[name] += 1
            new_name = f"{name} ({seen[name]})"
            warnings.append(f"Duplicate column name '{name}' renamed to '{new_name}'.")
            out.append(new_name)
        else:
            seen[name] = 1
            out.append(name)
    return out, warnings


def _classify_data_level(columns: list[str], metadata: dict[str, Any]) -> tuple[str, list[str]]:
    lower_cols = [c.lower().strip() for c in columns]
    warnings: list[str] = []
    has_summary = any(any(tok in lc for tok in WELL_SUMMARY_TOKENS) for lc in lower_cols)
    non_summary_cols = [lc for lc in lower_cols if not any(tok in lc for tok in WELL_SUMMARY_TOKENS)]
    has_object = any(
        any(tok == lc or re.search(rf"\b{re.escape(tok)}\b", lc) for tok in OBJECT_LEVEL_TOKENS)
        for lc in non_summary_cols
    )
    meta_text = " ".join(str(v).lower() for v in metadata.values())

    if has_summary and not has_object:
        warnings.append(
            "File appears to contain well-level summary measurements rather than single-cell object records. "
            "Export 'Evaluation Results per Well and Object (Tab-separated Text)' from Harmony for single-cell profiling."
        )
        return "well_summary", warnings
    if has_object and not has_summary:
        return "object_level", warnings
    if "per well and object" in meta_text:
        return "object_level", warnings
    if not has_object:
        warnings.append(
            "Could not confirm an object-level identifier column (e.g., 'Object No', 'Object ID', 'Field'). "
            "Verify this file contains single-cell object measurements."
        )
        return "unknown", warnings
    return "object_level", warnings


def _infer_plate_format(
    metadata: dict[str, Any],
    sample_rows: list[dict[str, Any]],
    columns: list[str],
) -> tuple[int, int, list[str]]:
    """Infer 96 vs 384 plate format strictly from reliable evidence.

    Never assumes a sparsely populated 384-well plate is a 96-well plate.
    Returns ``(plate_format, coordinate_base_suggestion, warnings)``.
    """
    warnings: list[str] = []
    for k, v in metadata.items():
        combined = f"{k} {v}".lower()
        if "384" in combined:
            return 384, 1, warnings
        if "96" in combined and ("plate" in combined or "well" in combined or "format" in combined):
            return 96, 1, warnings

    # Check coordinates in sample rows
    row_col = next((c for c in columns if c.strip().lower() in {"row", "well row", "row index"}), None)
    col_col = next((c for c in columns if c.strip().lower() in {"column", "col", "well column", "column index"}), None)
    well_col = next((c for c in columns if c.strip().lower() in {"well", "wellname", "well name", "well_id", "well id"}), None)

    max_r, min_r, max_c, min_c = -1, 999, -1, 999
    for r in sample_rows:
        if row_col and r.get(row_col) not in (None, ""):
            try:
                rv = int(float(str(r[row_col])))
                max_r = max(max_r, rv)
                min_r = min(min_r, rv)
            except ValueError:
                pass
        if col_col and r.get(col_col) not in (None, ""):
            try:
                cv = int(float(str(r[col_col])))
                max_c = max(max_c, cv)
                min_c = min(min_c, cv)
            except ValueError:
                pass
        if well_col and r.get(well_col):
            m = re.match(r"^([A-P])0*(\d{1,2})$", str(r[well_col]).strip().upper())
            if m:
                rv = ord(m.group(1)) - ord("A") + 1
                cv = int(m.group(2))
                max_r = max(max_r, rv)
                max_c = max(max_c, cv)

    coord_base = 0 if (min_r == 0 or min_c == 0) else 1
    if coord_base == 0:
        warnings.append(
            "Zero-based Row/Column coordinates detected (minimum coordinate = 0). "
            "Review coordinate base before completing import."
        )

    if max_r > 8 or max_c > 12:
        return 384, coord_base, warnings

    warnings.append(
        "Plate format (96-well vs 384-well) could not be conclusively determined from metadata or preview coordinates. "
        "Please confirm plate format explicitly; sparsely populated 384-well plates are never assumed to be 96-well."
    )
    return 0, coord_base, warnings


def inspect_harmony_txt(
    path: Path,
    header_row_override: int | None = None,
    data_start_row_override: int | None = None,
    delimiter_override: str | None = None,
    preview_rows: int = 25,
) -> HarmonyPreview:
    """Inspect a Harmony TXT (or TSV/CSV) file and detect metadata, header, types, and warnings."""
    encoding, eol = detect_encoding_and_eol(path)

    head_lines: list[str] = []
    with path.open("r", encoding=encoding, errors="replace") as fh:
        for _ in range(250):
            line = fh.readline()
            if not line:
                break
            head_lines.append(line.rstrip("\r\n"))

    if not head_lines:
        raise ValueError(f"File '{path.name}' is empty.")

    delimiter = delimiter_override or _detect_delimiter(head_lines[:100])
    warnings: list[str] = []

    # Locate [Data] marker if present
    data_marker_idx: int | None = None
    for idx, line in enumerate(head_lines):
        if line.strip().lower() in {"[data]", "[object results]", "[results]", "data:"}:
            data_marker_idx = idx
            break

    if header_row_override is not None:
        header_row = header_row_override
    elif data_marker_idx is not None:
        # First non-empty line after [Data]
        header_row = data_marker_idx + 1
        while header_row < len(head_lines) and not head_lines[header_row].strip():
            header_row += 1
    else:
        # Score candidate header lines
        best_idx = 0
        best_score = -1.0
        for idx, line in enumerate(head_lines[:100]):
            stripped = line.strip()
            if not stripped or stripped.startswith("[") or stripped.startswith("#"):
                continue
            parts = line.split(delimiter)
            if len(parts) < 3:
                continue
            lower_parts = [p.strip().lower() for p in parts]
            # Header lines should mostly be non-numeric strings
            non_numeric_frac = sum(1 for p in lower_parts if p and not _is_numeric_token(p)) / len(lower_parts)
            kw_hits = sum(
                1
                for p in lower_parts
                if any(kw == p or kw in p for kw in HARMONY_HEADER_KEYWORDS)
            )
            # Check next non-empty line has matching column count and numeric values
            next_match_bonus = 0.0
            for j in range(idx + 1, min(idx + 5, len(head_lines))):
                if head_lines[j].strip():
                    next_parts = head_lines[j].split(delimiter)
                    if abs(len(next_parts) - len(parts)) <= 1:
                        num_frac = sum(1 for p in next_parts if _is_numeric_token(p)) / max(1, len(next_parts))
                        next_match_bonus = 5.0 + 4.0 * num_frac
                    break
            score = len(parts) * 0.4 + kw_hits * 3.0 + non_numeric_frac * 5.0 + next_match_bonus
            if score > best_score:
                best_score = score
                best_idx = idx
        header_row = best_idx

    data_start_row = (
        data_start_row_override
        if data_start_row_override is not None
        else header_row + 1
    )

    # Extract metadata preceding header_row
    metadata_lines = head_lines[:header_row]
    metadata: dict[str, Any] = {}
    for line in metadata_lines:
        s = line.strip()
        if not s or s.startswith("["):
            continue
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            if len(parts) >= 2:
                metadata[parts[0].rstrip(":")] = " | ".join(parts[1:])
            elif parts:
                metadata[f"HeaderLine_{len(metadata) + 1}"] = parts[0]
        elif ":" in s:
            k, v = s.split(":", 1)
            metadata[k.strip()] = v.strip()
        else:
            metadata[f"HeaderLine_{len(metadata) + 1}"] = s

    raw_header = head_lines[header_row].split(delimiter)
    columns, col_warnings = _deduplicate_columns(raw_header)
    warnings.extend(col_warnings)

    sample_rows: list[dict[str, Any]] = []
    numeric_votes: dict[str, list[bool]] = {c: [] for c in columns}
    for line in head_lines[data_start_row : data_start_row + preview_rows]:
        if not line.strip():
            continue
        parts = line.split(delimiter)
        if len(parts) < len(columns):
            parts = parts + [""] * (len(columns) - len(parts))
        row_dict: dict[str, Any] = {}
        for col, val in zip(columns, parts[: len(columns)], strict=False):
            v = val.strip()
            row_dict[col] = v
            if v.lower() not in MISSING_TOKENS:
                numeric_votes[col].append(_is_numeric_token(v))
        sample_rows.append(row_dict)

    column_types: dict[str, str] = {}
    for c in columns:
        votes = numeric_votes[c]
        num_yes = sum(votes)
        if votes and ((num_yes / len(votes) >= 0.70 and num_yes >= 2) or (len(votes) == 1 and num_yes == 1)):
            column_types[c] = "float64"
        else:
            column_types[c] = "string"

    data_level, level_warnings = _classify_data_level(columns, metadata)
    warnings.extend(level_warnings)

    plate_fmt, coord_base, plate_warnings = _infer_plate_format(metadata, sample_rows, columns)
    warnings.extend(plate_warnings)

    return HarmonyPreview(
        source_filename=path.name,
        encoding=encoding,
        line_ending=eol,
        delimiter=delimiter,
        header_row=header_row,
        data_start_row=data_start_row,
        metadata=metadata,
        metadata_lines=metadata_lines,
        columns=columns,
        column_types=column_types,
        sample_rows=sample_rows,
        estimated_data_level=data_level,
        inferred_plate_format=plate_fmt,
        coordinate_base_suggestion=coord_base,
        warnings=warnings,
    )


def _find_col(columns: list[str], candidates: list[str]) -> str | None:
    lower_map = {c.lower().strip(): c for c in columns}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    return None


def parse_harmony_txt_to_parquet(
    source_path: Path,
    parquet_path: Path,
    dataset_id: str,
    header_row_override: int | None = None,
    data_start_row_override: int | None = None,
    delimiter_override: str | None = None,
    plate_id_override: str | None = None,
    coordinate_base: int = 1,
    chunk_rows: int = 100_000,
    progress_cb: Any | None = None,
) -> dict[str, Any]:
    """Stream-parse a Harmony TXT file into a local Parquet cache without dropping invalid records.

    Original column names and metadata are preserved. Internal standardized columns
    ``_cell_uid``, ``_plate_id``, ``_well_id``, and ``_source_row`` are appended so
    downstream QC, gating, and plate-mapping remain reliable across arbitrary Harmony schemas.
    """
    preview = inspect_harmony_txt(
        source_path,
        header_row_override=header_row_override,
        data_start_row_override=data_start_row_override,
        delimiter_override=delimiter_override,
        preview_rows=50,
    )
    columns = preview.columns
    col_types = preview.column_types
    n_cols = len(columns)
    delim = preview.delimiter

    # Identify coordinate/ID columns for _well_id and _cell_uid generation
    plate_col = _find_col(columns, ["plate", "plate name", "plate_id", "plate id", "barcode"])
    row_col = _find_col(columns, ["row", "well row", "row index"])
    col_col = _find_col(columns, ["column", "col", "well column", "column index"])
    well_col = _find_col(columns, ["well", "wellname", "well name", "well_id", "well id"])
    field_col = _find_col(columns, ["field", "field_id", "field id", "site"])
    obj_col = _find_col(columns, ["object no", "object id", "object_id", "cell id", "cell_id", "object"])
    pop_col = _find_col(columns, ["population", "population_id", "class"])

    default_plate = (
        plate_id_override
        or str(preview.metadata.get("Plate Name") or preview.metadata.get("PlateName") or source_path.stem)
    )

    # PyArrow schema: internal columns + original columns
    pa_fields = [
        pa.field("_cell_uid", pa.string()),
        pa.field("_plate_id", pa.string()),
        pa.field("_well_id", pa.string()),
        pa.field("_source_row", pa.int64()),
    ]
    for c in columns:
        pa_fields.append(pa.field(c, pa.float64() if col_types[c] == "float64" else pa.string()))
    schema = pa.schema(pa_fields)

    col_indices = {c: i for i, c in enumerate(columns)}
    idx_plate = col_indices.get(plate_col) if plate_col else None
    idx_row = col_indices.get(row_col) if row_col else None
    idx_col = col_indices.get(col_col) if col_col else None
    idx_well = col_indices.get(well_col) if well_col else None
    idx_field = col_indices.get(field_col) if field_col else None
    idx_obj = col_indices.get(obj_col) if obj_col else None
    idx_pop = col_indices.get(pop_col) if pop_col else None
    is_float_col = [col_types[c] == "float64" for c in columns]

    total_bytes = max(1, source_path.stat().st_size)
    bytes_read = 0

    total_rows = 0
    incomplete_rows = 0
    extra_col_rows = 0
    invalid_numeric_count = 0
    invalid_numeric_samples: list[dict[str, Any]] = []
    duplicate_key_count = 0
    seen_keys: set[str] = set()
    track_duplicates = True
    max_row_seen = 0
    max_col_seen = 0
    min_coord_seen = 999
    unique_wells: set[str] = set()

    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pq.ParquetWriter(str(parquet_path), schema, compression="zstd")

    buf_uid: list[str] = []
    buf_plate: list[str] = []
    buf_well: list[str] = []
    buf_srow: list[int] = []
    buf_cols: list[list[Any]] = [[] for _ in range(n_cols)]

    def _flush() -> None:
        if not buf_srow:
            return
        arrays: list[pa.Array] = [
            pa.array(buf_uid, type=pa.string()),
            pa.array(buf_plate, type=pa.string()),
            pa.array(buf_well, type=pa.string()),
            pa.array(buf_srow, type=pa.int64()),
        ]
        for ci in range(n_cols):
            if is_float_col[ci]:
                arrays.append(pa.array(buf_cols[ci], type=pa.float64()))
            else:
                arrays.append(pa.array(buf_cols[ci], type=pa.string()))
        writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
        buf_uid.clear()
        buf_plate.clear()
        buf_well.clear()
        buf_srow.clear()
        for ci in range(n_cols):
            buf_cols[ci].clear()

    ds_prefix = dataset_id[:8]
    try:
        with source_path.open("r", encoding=preview.encoding, errors="replace") as fh:
            for line_num, raw_line in enumerate(fh):
                bytes_read += len(raw_line.encode("utf-8", errors="ignore"))
                if line_num < preview.data_start_row:
                    continue
                stripped = raw_line.rstrip("\r\n")
                if not stripped:
                    continue
                parts = stripped.split(delim)
                if len(parts) < n_cols:
                    incomplete_rows += 1
                    parts.extend([""] * (n_cols - len(parts)))
                elif len(parts) > n_cols:
                    extra_col_rows += 1
                    parts = parts[:n_cols]

                total_rows += 1
                # Determine standardized plate & well
                plate_val = parts[idx_plate].strip() if idx_plate is not None and parts[idx_plate].strip() else default_plate
                well_val = ""
                if idx_well is not None and parts[idx_well].strip():
                    well_val = normalize_well_string(parts[idx_well])
                elif idx_row is not None and idx_col is not None:
                    try:
                        r_int = int(float(parts[idx_row].strip()))
                        c_int = int(float(parts[idx_col].strip()))
                        max_row_seen = max(max_row_seen, r_int)
                        max_col_seen = max(max_col_seen, c_int)
                        min_coord_seen = min(min_coord_seen, r_int, c_int)
                        well_val = format_well_id(r_int, c_int, coordinate_base=coordinate_base)
                    except ValueError:
                        well_val = "UNKNOWN"
                else:
                    well_val = "UNKNOWN"

                if well_val != "UNKNOWN":
                    unique_wells.add(well_val)
                    m_w = re.match(r"^([A-P])(\d{2})$", well_val)
                    if m_w:
                        max_row_seen = max(max_row_seen, ord(m_w.group(1)) - ord("A") + 1)
                        max_col_seen = max(max_col_seen, int(m_w.group(2)))

                f_val = parts[idx_field].strip() if idx_field is not None else "1"
                o_val = parts[idx_obj].strip() if idx_obj is not None else str(total_rows)
                p_val = parts[idx_pop].strip() if idx_pop is not None else "Nuclei"

                obj_key = f"{plate_val}|{well_val}|{f_val}|{p_val}|{o_val}"
                if track_duplicates:
                    if obj_key in seen_keys:
                        duplicate_key_count += 1
                    else:
                        seen_keys.add(obj_key)
                    if len(seen_keys) > 2_000_000:
                        # Bound RAM on multi-million cell imports
                        track_duplicates = False
                        seen_keys.clear()

                buf_uid.append(f"{ds_prefix}|{obj_key}|{total_rows}")
                buf_plate.append(plate_val)
                buf_well.append(well_val)
                buf_srow.append(line_num + 1)

                for ci in range(n_cols):
                    token = parts[ci].strip()
                    if is_float_col[ci]:
                        if token.lower() in MISSING_TOKENS:
                            buf_cols[ci].append(None)
                        else:
                            try:
                                val_f = float(token)
                                if math.isfinite(val_f):
                                    buf_cols[ci].append(val_f)
                                else:
                                    buf_cols[ci].append(None)
                                    invalid_numeric_count += 1
                            except ValueError:
                                buf_cols[ci].append(None)
                                invalid_numeric_count += 1
                                if len(invalid_numeric_samples) < 20:
                                    invalid_numeric_samples.append(
                                        {"line": line_num + 1, "column": columns[ci], "raw_value": token}
                                    )
                    else:
                        buf_cols[ci].append(token if token != "" else None)

                if len(buf_srow) >= chunk_rows:
                    _flush()
                    if progress_cb is not None:
                        pct = min(95.0, (bytes_read / total_bytes) * 95.0)
                        progress_cb(pct, f"Parsed {total_rows:,} single-cell records...")

        _flush()
    finally:
        writer.close()

    inferred_plate_fmt = preview.inferred_plate_format
    if inferred_plate_fmt == 0 and (max_row_seen > 8 or max_col_seen > 12):
        inferred_plate_fmt = 384

    parse_warnings = list(preview.warnings)
    if incomplete_rows > 0:
        parse_warnings.append(
            f"{incomplete_rows:,} rows had fewer columns than the header; missing cells were padded as null (no rows dropped)."
        )
    if extra_col_rows > 0:
        parse_warnings.append(
            f"{extra_col_rows:,} rows had extra trailing columns beyond the header."
        )
    if invalid_numeric_count > 0:
        parse_warnings.append(
            f"{invalid_numeric_count:,} non-finite or invalid numeric entries were coerced to null and preserved for QC inspection."
        )
    if duplicate_key_count > 0:
        parse_warnings.append(
            f"{duplicate_key_count:,} duplicate (Plate, Well, Field, Population, Object) keys detected; unique _cell_uid assigned."
        )

    return {
        "row_count": total_rows,
        "column_count": n_cols,
        "columns": columns,
        "column_types": col_types,
        "metadata": preview.metadata,
        "encoding": preview.encoding,
        "line_ending": preview.line_ending,
        "delimiter": delim,
        "header_row": preview.header_row,
        "data_start_row": preview.data_start_row,
        "estimated_data_level": preview.estimated_data_level,
        "inferred_plate_format": inferred_plate_fmt,
        "unique_wells_count": len(unique_wells),
        "unique_wells": sorted(unique_wells),
        "parse_report": {
            "total_rows": total_rows,
            "incomplete_rows": incomplete_rows,
            "extra_column_rows": extra_col_rows,
            "invalid_numeric_count": invalid_numeric_count,
            "invalid_numeric_samples": invalid_numeric_samples,
            "duplicate_object_keys": duplicate_key_count,
            "duplicate_check_complete": track_duplicates,
            "max_row_seen": max_row_seen,
            "max_col_seen": max_col_seen,
        },
        "warnings": parse_warnings,
    }
