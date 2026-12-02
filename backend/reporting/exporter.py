"""Export & scientific reporting engine (CSV, Parquet, 13-sheet Excel, Prism, HTML, JSON manifest)."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any

import polars as pl
import xlsxwriter

from backend.classification.engine import SCIENTIFIC_LIMITATIONS
from backend.core.config import APP_NAME, APP_VERSION, RUO_NOTICE

EXCEL_MAX_ROWS = 1_048_576


def export_single_cell_file(
    classified_parquet_path: Path,
    plate_map_wells: list[dict[str, Any]] | None,
    output_path: Path,
    fmt: str = "parquet",
) -> dict[str, Any]:
    """Export classified single-cell dataset enriched with plate-map metadata as Parquet or CSV."""
    lf = pl.scan_parquet(classified_parquet_path)
    if plate_map_wells:
        pm_df = pl.DataFrame(
            [
                {
                    "_well_id": str(w.get("well_id", "")).strip().upper(),
                    "meta_cell_line": str(w.get("cell_line", "")),
                    "meta_compound": str(w.get("compound", "")),
                    "meta_concentration": w.get("concentration"),
                    "meta_concentration_unit": str(w.get("concentration_unit", "")),
                    "meta_control_type": str(w.get("control_type", "")),
                    "meta_biological_replicate": str(w.get("biological_replicate", "")),
                    "meta_condition": str(w.get("condition", "")),
                }
                for w in plate_map_wells
            ]
        ).unique(subset=["_well_id"], keep="last")
        lf = lf.join(pm_df.lazy(), on="_well_id", how="left")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df = lf.collect()
    if fmt == "parquet":
        df.write_parquet(output_path, compression="zstd")
    elif fmt == "csv":
        df.write_csv(output_path)
    else:
        raise ValueError(f"Unsupported single-cell export format: {fmt}")

    return {
        "path": str(output_path),
        "format": fmt,
        "row_count": df.height,
        "column_count": df.width,
        "size_bytes": output_path.stat().st_size,
    }


def export_well_summaries_csv(well_summaries: list[dict[str, Any]], output_path: Path) -> Path:
    """Write well-level cell-cycle & apoptosis summary table to CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not well_summaries:
        output_path.write_text("", encoding="utf-8")
        return output_path
    fieldnames = list(well_summaries[0].keys())
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(well_summaries)
    return output_path


def export_prism_table_csv(
    well_summaries: list[dict[str, Any]],
    endpoint: str,
    output_path: Path,
) -> Path:
    """Export a GraphPad Prism-compatible concentration × replicate table for an endpoint."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Pivot by concentration (rows) and compound replicates (columns)
    compounds = sorted({w["compound"] for w in well_summaries if w.get("compound")})
    concs = sorted({w["concentration"] for w in well_summaries if w.get("concentration") is not None})

    max_reps = 1
    grid: dict[tuple[float, str], list[Any]] = {}
    for w in well_summaries:
        c = w.get("concentration")
        comp = w.get("compound")
        if c is not None and comp:
            bucket = grid.setdefault((float(c), str(comp)), [])
            bucket.append(w.get(endpoint))
            max_reps = max(max_reps, len(bucket))

    headers = ["Concentration"]
    for comp in compounds:
        for r in range(1, max_reps + 1):
            headers.append(f"{comp}_Rep{r}")

    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for c in concs:
            row = [c]
            for comp in compounds:
                vals = grid.get((float(c), comp), [])
                for r in range(max_reps):
                    row.append(vals[r] if r < len(vals) else "")
            writer.writerow(row)
    return output_path


def export_excel_report(
    output_path: Path,
    run_record: dict[str, Any],
    dataset_record: dict[str, Any],
    plate_map: dict[str, Any] | None,
    summary_payload: dict[str, Any],
    pharmacology_payload: dict[str, Any] | None = None,
) -> Path:
    """Generate the 13-sheet scientific Excel report using XlsxWriter.

    Enforces Excel's 1,048,576 row limit (never writes raw single-cell tables into Excel).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(str(output_path), {"nan_inf_to_errors": True})

    hdr_fmt = wb.add_format({"bold": True, "bg_color": "#0f172a", "font_color": "#ffffff", "border": 1})
    sub_fmt = wb.add_format({"bold": True, "bg_color": "#e2e8f0"})
    num_fmt = wb.add_format({"num_format": "0.00"})

    def _write_table(sheet_name: str, rows: list[dict[str, Any]], cols: list[str] | None = None) -> None:
        ws = wb.add_worksheet(sheet_name[:31])
        if not rows:
            ws.write(0, 0, "No records available for this section.", sub_fmt)
            return
        keys = cols or list(rows[0].keys())
        for ci, k in enumerate(keys):
            ws.write(0, ci, str(k), hdr_fmt)
            ws.set_column(ci, ci, max(14, min(32, len(str(k)) + 4)))
        limit = min(len(rows), EXCEL_MAX_ROWS - 2)
        for ri in range(limit):
            rec = rows[ri]
            for ci, k in enumerate(keys):
                v = rec.get(k)
                if isinstance(v, (dict, list)):
                    ws.write(ri + 1, ci, json.dumps(v))
                elif isinstance(v, float):
                    ws.write_number(ri + 1, ci, v, num_fmt)
                elif v is None:
                    ws.write_blank(ri + 1, ci, None)
                else:
                    ws.write(ri + 1, ci, v)

    wells = summary_payload.get("wells", [])
    treatments = summary_payload.get("treatment_summaries", [])
    qc_sum = run_record.get("qc_summary", {})
    dna_cal = run_record.get("dna_calibration", {})
    thresholds = run_record.get("thresholds", {})

    # 1. Experiment Summary
    ws1 = wb.add_worksheet("1_Experiment_Summary")
    meta_rows = [
        ("Application", f"{APP_NAME} v{APP_VERSION}"),
        ("Designation", RUO_NOTICE),
        ("Analysis Run ID", run_record.get("id")),
        ("Analysis Run Name", run_record.get("name")),
        ("Analysis Version", run_record.get("version_number")),
        ("Timestamp (UTC)", run_record.get("created_at")),
        ("Dataset Name", dataset_record.get("name")),
        ("Source Filename", dataset_record.get("source_filename")),
        ("Source SHA-256", dataset_record.get("source_sha256")),
        ("Plate Format", f"{dataset_record.get('plate_format')}-well"),
        ("Total Cells", qc_sum.get("total_cells")),
        ("QC-Passed Cells", qc_sum.get("qc_passed_cells")),
        ("QC Pass Rate (%)", qc_sum.get("qc_pass_rate_pct")),
        ("Percentage Denominator", summary_payload.get("denominator_label")),
        ("Reference G1 DNA Peak (raw)", dna_cal.get("g1_peak_raw")),
        ("Reference G2 DNA Peak (raw)", dna_cal.get("g2_peak_raw")),
        ("Reference G2/G1 Ratio", dna_cal.get("g2_to_g1_ratio")),
        ("Single-Cell Export Note", "Single-cell records are exported via CSV/Parquet to avoid Excel's 1,048,576-row limit."),
    ]
    ws1.set_column(0, 0, 32)
    ws1.set_column(1, 1, 72)
    for r_idx, (k, v) in enumerate(meta_rows):
        ws1.write(r_idx, 0, k, hdr_fmt if r_idx == 0 else sub_fmt)
        ws1.write(r_idx, 1, "" if v is None else str(v))

    # 2. Plate Map
    _write_table("2_Plate_Map", (plate_map or {}).get("wells", []))

    # 3. Well-Level Counts
    count_cols = [
        "plate_id", "well_id", "cell_line", "compound", "concentration", "concentration_unit",
        "control_type", "total_cells", "qc_passed_cells", "qc_excluded_cells", "classifiable_cells",
        "count_g0_g1", "count_s", "count_early_s", "count_mid_s", "count_late_s",
        "count_g2", "count_m", "count_sub_g1", "count_polyploid",
        "count_intermediate_edu_neg", "count_unclassified", "count_apoptotic", "count_edu_pos",
    ]
    _write_table("3_Well_Counts", wells, count_cols)

    # 4. Cell-Cycle Percentages
    pct_cols = [
        "plate_id", "well_id", "cell_line", "compound", "concentration", "concentration_unit",
        "control_type", "denominator_label", "denominator_count",
        "pct_g0_g1", "pct_s", "pct_early_s", "pct_mid_s", "pct_late_s",
        "pct_g2", "pct_m", "pct_sub_g1", "pct_polyploid", "pct_intermediate_edu_neg",
        "pct_unclassified", "g2_g1_ratio", "s_g1_ratio", "delta_g0_g1_vs_vehicle",
        "delta_s_vs_vehicle", "delta_g2_vs_vehicle", "delta_m_vs_vehicle",
    ]
    _write_table("4_Cell_Cycle_Pct", wells, pct_cols)

    # 5. Apoptosis Metrics
    apop_cols = [
        "plate_id", "well_id", "cell_line", "compound", "concentration", "concentration_unit",
        "control_type", "qc_passed_cells", "count_apoptotic", "pct_apoptotic",
        "delta_apoptotic_vs_vehicle", "count_sub_g1", "pct_sub_g1", "mean_cc3",
    ]
    _write_table("5_Apoptosis_Metrics", wells, apop_cols)

    # 6. Treatment Summaries
    _write_table("6_Treatment_Summaries", treatments)

    # 7 & 8. Pharmacology Metrics & Fit Parameters
    fits = (pharmacology_payload or {}).get("fits", [])
    pharm_cols = [
        "cell_line", "compound", "endpoint", "model", "direction", "fit_succeeded",
        "relative_ec50_uM", "relative_ec50_nM", "ec50_ci95_low_uM", "ec50_ci95_high_uM",
        "absolute_potency_uM", "emax_fitted", "max_observed_effect", "hill_slope", "auc_log10",
        "r_squared", "rmse", "gi50_status",
    ]
    _write_table("7_Pharmacology_Metrics", fits, pharm_cols)
    fit_param_cols = ["cell_line", "compound", "endpoint", "bottom", "top", "hill_slope", "n_points", "n_concentrations", "ec50_extrapolated", "warnings"]
    _write_table("8_Fit_Parameters", fits, fit_param_cols)

    # 9. QC Results
    qc_rows = [{"metric": k, "value": v} for k, v in qc_sum.items() if k not in {"low_cell_wells", "outlier_fields"}]
    _write_table("9_QC_Results", qc_rows)

    # 10. Gating Parameters
    gate_rows = [
        {"parameter": f"threshold_{m}", "details": cfg} for m, cfg in thresholds.items()
    ] + [
        {"parameter": "dna_calibration", "details": {k: v for k, v in dna_cal.items() if not k.startswith("histogram")}},
        {"parameter": "classification_config", "details": run_record.get("classification_config", {})},
        {"parameter": "custom_gates", "details": run_record.get("gates", [])},
    ]
    _write_table("10_Gating_Parameters", gate_rows)

    # 11. Reference Control Performance
    ref_rows = [w for w in wells if w.get("control_type") not in {"treatment", "unmapped", ""}]
    _write_table("11_Reference_Controls", ref_rows, pct_cols[:16] + ["pct_apoptotic", "qc_failure_rate_pct"])

    # 12. Data Processing Methods
    methods_rows = [
        {"Step": "1. Import", "Method": "Native Harmony / Tabular streaming parser -> Parquet (SHA-256 verified, source preserved read-only)."},
        {"Step": "2. DNA Content", "Method": f"Strategy: {qc_sum.get('dna_strategy', 'integrated_dapi')}. Reference wells calibrated to G1 = 1.0 using KDE + constrained GMM."},
        {"Step": "3. Single-Cell QC", "Method": "Non-destructive bitmask QC preserving every record with _qc_passed and _qc_reason; sub-G1 and >4C not blindly excluded."},
        {"Step": "4. Thresholding", "Method": "Frozen marker thresholds using consistent fluorescence transform applied uniformly across all treatment wells."},
        {"Step": "5. Classification", "Method": "Biologically constrained rule engine maintaining independent Cell-Cycle Phase and Apoptosis (CC3+) outputs plus explicit Ambiguous/Unclassified states."},
        {"Step": "6. Summarization", "Method": f"DuckDB aggregation reporting absolute counts and percentages explicitly using denominator: {summary_payload.get('denominator_label')}."},
    ]
    _write_table("12_Methods", methods_rows)

    # 13. Scientific Limitations & Warnings
    lim_rows = [{"Type": "Limitation", "Description": s} for s in SCIENTIFIC_LIMITATIONS]
    for w_txt in run_record.get("warnings", []):
        lim_rows.append({"Type": "Run Warning", "Description": str(w_txt)})
    _write_table("13_Scientific_Limitations", lim_rows)

    wb.close()
    return output_path


def export_html_report(
    output_path: Path,
    run_record: dict[str, Any],
    dataset_record: dict[str, Any],
    summary_payload: dict[str, Any],
) -> Path:
    """Generate a self-contained offline HTML scientific summary report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    qc = run_record.get("qc_summary", {})
    dna = run_record.get("dna_calibration", {})
    treatments = summary_payload.get("treatment_summaries", [])
    findings = summary_payload.get("structured_findings", [])

    rows_html = "\n".join(
        f"<tr><td>{html.escape(str(t['cell_line']))}</td>"
        f"<td>{html.escape(str(t['compound']))}</td>"
        f"<td>{'' if t['concentration'] is None else html.escape(str(t['concentration']) + ' ' + str(t['concentration_unit']))}</td>"
        f"<td>{t['n_wells']}</td>"
        f"<td>{t['mean_qc_passed_cells']:.0f}</td>"
        f"<td>{t['mean_pct_g0_g1']:.1f} ± {t['sd_pct_g0_g1']:.1f}</td>"
        f"<td>{t['mean_pct_s']:.1f} ± {t['sd_pct_s']:.1f}</td>"
        f"<td>{t['mean_pct_g2']:.1f} ± {t['sd_pct_g2']:.1f}</td>"
        f"<td>{t['mean_pct_m']:.1f} ± {t['sd_pct_m']:.1f}</td>"
        f"<td>{t['mean_pct_apoptotic']:.1f} ± {t['sd_pct_apoptotic']:.1f}</td></tr>"
        for t in treatments
    )
    findings_html = "\n".join(
        f"<li><strong>{html.escape(f['treatment'])} ({html.escape(f['cell_line'])})</strong>: "
        f"<em>Observation:</em> {html.escape(f['observation'])} "
        f"<em>Tentative interpretation:</em> {html.escape(f['tentative_interpretation'])}</li>"
        for f in findings
    ) or "<li>No major shifts relative to vehicle detected or vehicle wells not assigned.</li>"

    lim_html = "\n".join(f"<li>{html.escape(s)}</li>" for s in SCIENTIFIC_LIMITATIONS)

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(APP_NAME)} — Report</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #0f172a; margin: 2rem auto; max-width: 1120px; line-height: 1.5; }}
  h1, h2 {{ color: #0f172a; border-bottom: 2px solid #0d9488; padding-bottom: 0.3rem; }}
  .ruo {{ background: #fef3c7; border-left: 4px solid #d97706; padding: 0.75rem 1rem; margin: 1rem 0; font-size: 0.9rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 1rem; margin: 1rem 0; }}
  .card {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 0.85rem; }}
  .card .k {{ font-size: 0.78rem; color: #475569; text-transform: uppercase; }}
  .card .v {{ font-size: 1.35rem; font-weight: 700; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; margin: 1rem 0; font-size: 0.86rem; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 0.45rem 0.6rem; text-align: left; }}
  th {{ background: #0f172a; color: #ffffff; }}
  tr:nth-child(even) {{ background: #f8fafc; }}
</style>
</head>
<body>
  <h1>{html.escape(APP_NAME)} v{APP_VERSION}</h1>
  <div class="ruo"><strong>{html.escape(RUO_NOTICE)}</strong></div>
  <p><strong>Run:</strong> {html.escape(str(run_record.get('name')))} (v{run_record.get('version_number')}) |
     <strong>Dataset:</strong> {html.escape(str(dataset_record.get('source_filename')))} |
     <strong>Denominator:</strong> {html.escape(str(summary_payload.get('denominator_label')))}</p>

  <div class="grid">
    <div class="card"><div class="k">Total Cells</div><div class="v">{qc.get('total_cells', 0):,}</div></div>
    <div class="card"><div class="k">QC-Passed Cells</div><div class="v">{qc.get('qc_passed_cells', 0):,} ({qc.get('qc_pass_rate_pct', 0)}%)</div></div>
    <div class="card"><div class="k">Reference G1 Peak</div><div class="v">{dna.get('g1_peak_raw', 'N/A')}</div></div>
    <div class="card"><div class="k">G2 / G1 Ratio</div><div class="v">{dna.get('g2_to_g1_ratio', 'N/A')}</div></div>
  </div>

  <h2>Treatment-Level Cell Cycle &amp; Apoptosis Summary (Mean ± SD across wells)</h2>
  <table>
    <thead>
      <tr>
        <th>Model</th><th>Compound</th><th>Conc</th><th>Wells</th><th>Cells/Well</th>
        <th>G0/G1 (%)</th><th>S (%)</th><th>G2 (%)</th><th>M (%)</th><th>CC3+ Apop (%)</th>
      </tr>
    </thead>
    <tbody>{rows_html}</tbody>
  </table>

  <h2>Structured Observations &amp; Tentative Interpretations</h2>
  <ul>{findings_html}</ul>

  <h2>Scientific Limitations</h2>
  <ul>{lim_html}</ul>
</body>
</html>
"""
    output_path.write_text(doc, encoding="utf-8")
    return output_path


def build_reproducible_manifest(
    run_record: dict[str, Any],
    dataset_record: dict[str, Any],
    plate_map: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build complete reproducible JSON analysis manifest with checksums and frozen parameters."""
    return {
        "schema_version": "1.0",
        "application": APP_NAME,
        "software_version": APP_VERSION,
        "ruo_notice": RUO_NOTICE,
        "analysis_run": {
            "id": run_record.get("id"),
            "version_number": run_record.get("version_number"),
            "name": run_record.get("name"),
            "created_at": run_record.get("created_at"),
        },
        "source_dataset": {
            "id": dataset_record.get("id"),
            "name": dataset_record.get("name"),
            "source_filename": dataset_record.get("source_filename"),
            "source_sha256": dataset_record.get("source_sha256"),
            "source_format": dataset_record.get("source_format"),
            "row_count": dataset_record.get("row_count"),
            "plate_format": dataset_record.get("plate_format"),
            "metadata": dataset_record.get("metadata", {}),
            "column_mapping": dataset_record.get("mapping", {}),
        },
        "plate_map": plate_map,
        "qc_config": run_record.get("qc_config", {}),
        "qc_summary": run_record.get("qc_summary", {}),
        "dna_calibration": {
            k: v
            for k, v in (run_record.get("dna_calibration") or {}).items()
            if not k.startswith("histogram")
        },
        "thresholds": run_record.get("thresholds", {}),
        "gates": run_record.get("gates", []),
        "classification_config": run_record.get("classification_config", {}),
        "classification_summary": run_record.get("classification_summary", {}),
        "warnings": run_record.get("warnings", []),
        "scientific_limitations": SCIENTIFIC_LIMITATIONS,
    }
