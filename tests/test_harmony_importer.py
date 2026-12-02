"""Unit & regression tests for the Native Harmony TXT importer, generic importer, and marker mapping."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from backend.core.models import ColumnMapping
from backend.importers.generic.parser import import_any_to_parquet
from backend.importers.harmony.parser import (
    inspect_harmony_txt,
    parse_harmony_txt_to_parquet,
)
from backend.importers.mapping import suggest_column_mapping, validate_column_mapping

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.unit
def test_harmony_96well_synthetic_preview_and_parse(tmp_path: Path) -> None:
    txt = EXAMPLES_DIR / "synthetic_96well" / "harmony_96well_synthetic.txt"
    preview = inspect_harmony_txt(txt)
    assert preview.delimiter == "\t"
    assert preview.estimated_data_level == "object_level"
    assert preview.inferred_plate_format == 96
    assert "Plate Name" in preview.metadata
    assert "Nuclei - Intensity Nucleus DAPI Sum" in preview.columns

    out_pq = tmp_path / "96well.parquet"
    res = parse_harmony_txt_to_parquet(txt, out_pq, dataset_id="ds96test0001")
    assert res["row_count"] > 20_000
    assert res["unique_wells_count"] == 96
    assert res["inferred_plate_format"] == 96

    df = pl.read_parquet(out_pq)
    assert df.height == res["row_count"]
    assert "_cell_uid" in df.columns
    assert df["_cell_uid"].n_unique() == df.height
    assert "A01" in df["_well_id"].to_list()
    assert "H12" in df["_well_id"].to_list()


@pytest.mark.unit
def test_harmony_384well_synthetic_parse(tmp_path: Path) -> None:
    txt = EXAMPLES_DIR / "synthetic_384well" / "harmony_384well_synthetic.txt"
    out_pq = tmp_path / "384well.parquet"
    res = parse_harmony_txt_to_parquet(txt, out_pq, dataset_id="ds384test001")
    assert res["unique_wells_count"] == 384
    assert res["inferred_plate_format"] == 384
    assert "P24" in res["unique_wells"]


@pytest.mark.unit
def test_parser_preserves_invalid_rows_and_detects_duplicates(tmp_path: Path) -> None:
    sample = tmp_path / "edge_harmony.txt"
    sample.write_text(
        "Evaluation Results per Well and Object\r\n"
        "Plate Name\tEDGE_PLATE\r\n"
        "[Data]\r\n"
        "Row\tColumn\tField\tObject No\tNuclei - DAPI Sum\tNuclei - EdU Mean\r\n"
        "1\t1\t1\t1\t1.25e+06\t55.4\r\n"
        "1\t1\t1\t1\t1.26e+06\tNaN\r\n"
        "1\t1\t1\t2\tBAD_NUM\t60.1\r\n"
        "1\t2\t1\t1\t1.30e+06\r\n",
        encoding="utf-8-sig",
    )
    preview = inspect_harmony_txt(sample)
    assert preview.encoding == "utf-8-sig"
    assert preview.line_ending == "CRLF"
    # Sparsely populated plate with no 96/384 metadata must NOT be assumed 96-well
    assert preview.inferred_plate_format == 0

    out_pq = tmp_path / "edge.parquet"
    res = parse_harmony_txt_to_parquet(sample, out_pq, dataset_id="edge0001")
    assert res["row_count"] == 4  # Zero rows silently dropped
    assert res["parse_report"]["incomplete_rows"] == 1
    assert res["parse_report"]["invalid_numeric_count"] == 1
    assert res["parse_report"]["duplicate_object_keys"] == 1
    df = pl.read_parquet(out_pq)
    assert df.height == 4
    assert df["_cell_uid"].n_unique() == 4


@pytest.mark.unit
def test_well_level_summary_warning(tmp_path: Path) -> None:
    well_file = tmp_path / "well_summary.txt"
    well_file.write_text(
        "Row\tColumn\tNumber of Analyzed Fields\tNuclei - DAPI Sum - Mean per Well\n"
        "1\t1\t9\t1200000\n",
        encoding="utf-8",
    )
    preview = inspect_harmony_txt(well_file)
    assert preview.estimated_data_level == "well_summary"
    assert any("well-level summary" in w.lower() for w in preview.warnings)


@pytest.mark.unit
def test_generic_csv_and_parquet_import(tmp_path: Path) -> None:
    csv_file = tmp_path / "generic.csv"
    csv_file.write_text(
        "Well,Field,Object ID,DAPI Integrated,EdU Mean,pH3 Mean,CC3 Mean\n"
        "A1,1,1,1200000,45,30,40\n"
        "P24,1,1,2400000,1500,32,42\n",
        encoding="utf-8",
    )
    out_pq = tmp_path / "gen.parquet"
    res = import_any_to_parquet(csv_file, out_pq, dataset_id="gen0001")
    assert res["row_count"] == 2
    assert res["inferred_plate_format"] == 384
    assert set(res["unique_wells"]) == {"A01", "P24"}


@pytest.mark.unit
def test_dna_content_mapping_guardrails() -> None:
    cols = [
        "Nuclei - Intensity Nucleus DAPI Mean",
        "Nuclei - Nucleus Area [µm²]",
        "Nuclei - Intensity Nucleus EdU Mean",
    ]
    # Mean DAPI alone without integrated intensity MUST fail validation by default
    m_mean_only = ColumnMapping(
        dapi_mean="Nuclei - Intensity Nucleus DAPI Mean",
        nuclear_area="Nuclei - Nucleus Area [µm²]",
        nuclear_area_unit="um2",
        edu_intensity="Nuclei - Intensity Nucleus EdU Mean",
    )
    v1 = validate_column_mapping(m_mean_only, cols)
    assert not v1["valid"]

    # Reconstructing mean * um2 MUST be rejected!
    m_um2 = m_mean_only.model_copy(update={"reconstruct_dapi_from_mean_and_px": True})
    v2 = validate_column_mapping(m_um2, cols)
    assert not v2["valid"]
    assert any("pixels" in e.lower() for e in v2["errors"])

    # Explicit mean fallback is permitted only with explicit warning
    m_fb = m_mean_only.model_copy(update={"allow_mean_dapi_fallback": True})
    v3 = validate_column_mapping(m_fb, cols)
    assert v3["valid"]
    assert v3["dna_strategy"] == "mean_dapi_fallback"
    assert any("mean dapi" in w.lower() for w in v3["warnings"])

    # Auto-suggestion prefers integrated sum over mean
    sug = suggest_column_mapping(
        [
            "Nuclei - Intensity Nucleus DAPI Mean",
            "Nuclei - Intensity Nucleus DAPI Sum",
            "Nuclei - Intensity Nucleus EdU Mean",
            "Nuclei - Intensity Nucleus pH3 Mean",
            "Nuclei - Intensity Cell Cleaved Caspase-3 Mean",
        ]
    )
    assert sug["suggested_mapping"]["dapi_integrated"] == "Nuclei - Intensity Nucleus DAPI Sum"
    assert sug["validation"]["valid"]
    assert sug["validation"]["dna_strategy"] == "integrated_dapi"
