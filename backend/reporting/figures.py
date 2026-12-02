"""Publication-quality scientific figure data builders and native vector/high-DPI renderers.

Supports vector SVG, vector PDF, 300-DPI PNG, and 300-DPI TIFF exports via Matplotlib
without silently rasterizing vector-compatible plots.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import polars as pl
from scipy.stats import gaussian_kde

from backend.core.config import POPULATION_COLORS
from backend.core.models import ColumnMapping
from backend.gating.thresholds import transform_intensity
from backend.pharmacology.fitting import run_pharmacology_analysis

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

FIGURE_CATALOG: list[dict[str, str]] = [
    {"key": "overlaid_dna_histogram", "label": "Overlaid DNA-Content Histograms (KDE)"},
    {"key": "stacked_cell_cycle", "label": "Stacked Cell-Cycle Distribution"},
    {"key": "grouped_phase_bars", "label": "Grouped Phase & Apoptosis Bars (Mean ± SD)"},
    {"key": "redistribution_waterfall", "label": "Cell-Cycle Redistribution Waterfall (Δ vs Vehicle)"},
    {"key": "marker_distributions", "label": "Marker Intensity Distributions (Boxplot / Violin)"},
    {"key": "apoptosis_vs_proliferation", "label": "Apoptosis vs Proliferation Quadrant"},
    {"key": "potency_vs_emax", "label": "Pharmacology Potency (EC50) vs Maximum Effect"},
    {"key": "phenotype_heatmap", "label": "Concentration-Dependent Phenotype Heatmap"},
    {"key": "time_course", "label": "Time-Course Phase & Apoptosis Trajectory"},
]


def _treatment_label(t: dict[str, Any]) -> str:
    comp = t.get("compound") or t.get("control_type") or "Unspecified"
    conc = t.get("concentration")
    unit = t.get("concentration_unit") or ""
    if conc is not None and comp.lower() not in {"dmso", "untreated", "no-edu"}:
        return f"{comp} ({conc:g} {unit})".strip()
    return str(comp)


def build_figure_data(
    figure_type: str,
    classified_parquet_path: Path,
    mapping: ColumnMapping,
    summary_payload: dict[str, Any],
    endpoint: str = "pct_s",
    marker: str = "edu",
    max_groups: int = 12,
    selected_compounds: list[str] | None = None,
) -> dict[str, Any]:
    """Compute full-dataset statistical figure payload for interactive display and vector rendering."""
    wells = summary_payload.get("wells", [])
    treatments = summary_payload.get("treatment_summaries", [])
    if selected_compounds:
        sel_set = set(selected_compounds)
        treatments = [
            t for t in treatments if t.get("compound") in sel_set or t.get("control_type") in {"vehicle_dmso", "untreated"}
        ]
        wells = [
            w for w in wells if w.get("compound") in sel_set or w.get("control_type") in {"vehicle_dmso", "untreated"}
        ]

    if figure_type == "overlaid_dna_histogram":
        df = pl.scan_parquet(classified_parquet_path).filter(pl.col("_qc_passed")).select(["_well_id", "_dna_norm"]).collect()
        well_to_grp: dict[str, str] = {}
        for w in wells:
            well_to_grp[w["well_id"]] = _treatment_label(w)

        # Pick representative groups: vehicle first, then top highest-concentration / distinct treatments
        grp_wells: dict[str, list[str]] = {}
        for wid, lbl in well_to_grp.items():
            grp_wells.setdefault(lbl, []).append(wid)
        ordered_labels = sorted(
            grp_wells.keys(),
            key=lambda s: (0 if "dmso" in s.lower() or "untreated" in s.lower() else 1, s),
        )[: min(max_groups, 8)]

        x_grid = np.linspace(0.1, 4.2, 220)
        series: list[dict[str, Any]] = []
        for lbl in ordered_labels:
            wids = grp_wells[lbl]
            vals = df.filter(pl.col("_well_id").is_in(wids))["_dna_norm"].to_numpy()
            vals = vals[np.isfinite(vals) & (vals >= 0.05) & (vals <= 4.5)]
            if vals.size < 20:
                continue
            if vals.size > 25_000:
                rng = np.random.default_rng(42)
                vals_kde = rng.choice(vals, size=25_000, replace=False)
            else:
                vals_kde = vals
            kde_y = gaussian_kde(vals_kde, bw_method="scott")(x_grid)
            series.append(
                {
                    "label": lbl,
                    "n_cells": int(vals.size),
                    "x": [round(float(v), 4) for v in x_grid],
                    "density": [round(float(v), 5) for v in kde_y],
                }
            )
        return {
            "figure_type": figure_type,
            "title": "Overlaid Calibrated DNA-Content Distributions (G1 = 1.0)",
            "x_label": "Calibrated Relative DNA Content (G1 = 1.0)",
            "y_label": "Probability Density",
            "series": series,
            "vector_compatible": True,
        }

    if figure_type in {"stacked_cell_cycle", "grouped_phase_bars"}:
        trts = treatments[: max_groups * 2]
        return {
            "figure_type": figure_type,
            "title": (
                "Treatment-Level Cell-Cycle Composition"
                if figure_type == "stacked_cell_cycle"
                else "Cell-Cycle & Apoptosis Summary (Mean ± SD across Wells)"
            ),
            "x_label": "Treatment Condition",
            "y_label": f"Cells (% of {summary_payload.get('denominator_label', 'QC-passed cells')})",
            "labels": [_treatment_label(t) for t in trts],
            "phases": {
                "G0/G1": {"mean": [t["mean_pct_g0_g1"] for t in trts], "sd": [t["sd_pct_g0_g1"] for t in trts]},
                "S": {"mean": [t["mean_pct_s"] for t in trts], "sd": [t["sd_pct_s"] for t in trts]},
                "G2": {"mean": [t["mean_pct_g2"] for t in trts], "sd": [t["sd_pct_g2"] for t in trts]},
                "M": {"mean": [t["mean_pct_m"] for t in trts], "sd": [t["sd_pct_m"] for t in trts]},
                "Apoptotic (CC3+)": {"mean": [t["mean_pct_apoptotic"] for t in trts], "sd": [t["sd_pct_apoptotic"] for t in trts]},
                "Sub-G1": {"mean": [t["mean_pct_sub_g1"] for t in trts], "sd": [t["sd_pct_sub_g1"] for t in trts]},
                "Polyploid": {"mean": [t["mean_pct_polyploid"] for t in trts], "sd": [t["sd_pct_polyploid"] for t in trts]},
            },
            "vector_compatible": True,
        }

    if figure_type == "redistribution_waterfall":
        delta_col_map = {
            "pct_g0_g1": "delta_g0_g1_vs_vehicle",
            "pct_s": "delta_s_vs_vehicle",
            "pct_g2": "delta_g2_vs_vehicle",
            "pct_m": "delta_m_vs_vehicle",
            "pct_apoptotic": "delta_apoptotic_vs_vehicle",
        }
        d_col = delta_col_map.get(endpoint, "delta_s_vs_vehicle")
        by_lbl: dict[str, list[float]] = {}
        for w in wells:
            if w.get("control_type") in {"vehicle_dmso", "untreated", "background_control", "excluded_well"}:
                continue
            dv = w.get(d_col)
            if dv is not None:
                by_lbl.setdefault(_treatment_label(w), []).append(float(dv))
        items = [
            {
                "label": lbl,
                "mean_delta": round(float(np.mean(vs)), 2),
                "sd_delta": round(float(np.std(vs, ddof=1)) if len(vs) > 1 else 0.0, 2),
                "n_wells": len(vs),
            }
            for lbl, vs in by_lbl.items()
        ]
        items.sort(key=lambda x: x["mean_delta"])
        return {
            "figure_type": figure_type,
            "endpoint": endpoint,
            "title": f"Cell-Cycle Redistribution Waterfall — Δ {endpoint} vs Vehicle",
            "x_label": "Treatment Condition (sorted)",
            "y_label": f"Δ {endpoint} vs Vehicle (percentage points)",
            "items": items[:30],
            "vector_compatible": True,
        }

    if figure_type == "marker_distributions":
        col_lookup = {
            "edu": mapping.edu_intensity,
            "ph3": mapping.ph3_intensity,
            "cc3": mapping.cc3_intensity,
            "dna": "_dna_norm",
        }
        col = col_lookup.get(marker, "_dna_norm")
        if not col:
            raise ValueError(f"Marker '{marker}' is not mapped.")
        df = pl.scan_parquet(classified_parquet_path).filter(pl.col("_qc_passed")).select(["_well_id", col]).collect()
        grp_wells = {}
        for w in wells:
            grp_wells.setdefault(_treatment_label(w), []).append(w["well_id"])
        ordered_labels = sorted(
            grp_wells.keys(),
            key=lambda s: (0 if "dmso" in s.lower() or "untreated" in s.lower() else 1, s),
        )[: min(max_groups, 10)]

        groups_out: list[dict[str, Any]] = []
        rng = np.random.default_rng(42)
        for lbl in ordered_labels:
            raw = df.filter(pl.col("_well_id").is_in(grp_wells[lbl]))[col].cast(pl.Float64, strict=False).to_numpy()
            vals = raw if marker == "dna" else transform_intensity(raw, "arcsinh", 150.0)
            vals = vals[np.isfinite(vals)]
            if vals.size < 5:
                continue
            sample = rng.choice(vals, size=min(800, vals.size), replace=False)
            q10, q25, q50, q75, q90 = np.percentile(vals, [10, 25, 50, 75, 90])
            groups_out.append(
                {
                    "label": lbl,
                    "n_cells": int(vals.size),
                    "q10": round(float(q10), 4),
                    "q25": round(float(q25), 4),
                    "median": round(float(q50), 4),
                    "q75": round(float(q75), 4),
                    "q90": round(float(q90), 4),
                    "sample_values": [round(float(v), 4) for v in sample],
                }
            )
        return {
            "figure_type": figure_type,
            "marker": marker,
            "title": f"{marker.upper()} Single-Cell Intensity Distribution by Treatment",
            "x_label": "Treatment Condition",
            "y_label": "Calibrated DNA (G1 = 1.0)" if marker == "dna" else f"{marker.upper()} Intensity (arcsinh, cofactor=150)",
            "groups": groups_out,
            "vector_compatible": True,
        }

    if figure_type == "apoptosis_vs_proliferation":
        veh = summary_payload.get("vehicle_baseline") or {}
        veh_first = next(iter(veh.values()), None)
        points = [
            {
                "label": _treatment_label(t),
                "compound": t.get("compound") or t.get("control_type"),
                "control_type": t.get("control_type"),
                "pct_s": t["mean_pct_s"],
                "sd_s": t["sd_pct_s"],
                "pct_apoptotic": t["mean_pct_apoptotic"],
                "sd_apoptotic": t["sd_pct_apoptotic"],
                "mean_cells": t["mean_qc_passed_cells"],
            }
            for t in treatments
        ]
        return {
            "figure_type": figure_type,
            "title": "Apoptosis (Cleaved Caspase-3+) vs Proliferation (S Phase)",
            "x_label": "Proliferation — S Phase (%)",
            "y_label": "Apoptosis — Cleaved Caspase-3+ (%)",
            "vehicle_s": round(float(veh_first["pct_s"]), 2) if veh_first else None,
            "vehicle_apoptotic": round(float(veh_first["pct_apoptotic"]), 2) if veh_first else None,
            "points": points,
            "vector_compatible": True,
        }

    if figure_type == "potency_vs_emax":
        pharm = run_pharmacology_analysis(wells, endpoint=endpoint, model="4pl", direction="auto")
        pts = [
            {
                "compound": f["compound"],
                "cell_line": f["cell_line"],
                "ec50_uM": f["relative_ec50_uM"],
                "ec50_nM": f["relative_ec50_nM"],
                "pec50": round(-float(np.log10(max(f["relative_ec50_uM"] * 1e-6, 1e-12))), 3),
                "emax_fitted": f["emax_fitted"],
                "max_observed_effect": f["max_observed_effect"],
                "r_squared": f["r_squared"],
            }
            for f in pharm.get("fits", [])
            if f.get("fit_succeeded")
        ]
        return {
            "figure_type": figure_type,
            "endpoint": endpoint,
            "title": f"Potency (pEC50) vs Maximum Observed Effect — {endpoint}",
            "x_label": "Potency — pEC50 (-log10 M)",
            "y_label": f"Maximum Observed Effect ({endpoint})",
            "points": pts,
            "vector_compatible": True,
        }

    if figure_type == "phenotype_heatmap":
        trts_conc = [t for t in treatments if t.get("concentration") is not None]
        metrics = [
            ("G0/G1 %", "mean_pct_g0_g1"),
            ("S %", "mean_pct_s"),
            ("G2 %", "mean_pct_g2"),
            ("M %", "mean_pct_m"),
            ("CC3+ Apop %", "mean_pct_apoptotic"),
            ("Sub-G1 %", "mean_pct_sub_g1"),
            ("Polyploid %", "mean_pct_polyploid"),
        ]
        row_labels = [_treatment_label(t) for t in trts_conc[:32]]
        z_matrix = [[float(t.get(m_key, 0.0)) for _, m_key in metrics] for t in trts_conc[:32]]
        return {
            "figure_type": figure_type,
            "title": "Concentration-Dependent Cell-Cycle & Apoptosis Phenotype Heatmap",
            "x_labels": [m[0] for m in metrics],
            "y_labels": row_labels,
            "z": z_matrix,
            "vector_compatible": True,
        }

    if figure_type == "time_course":
        by_tp: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for w in wells:
            tp = str(w.get("time_point") or (f"{w['treatment_duration_h']}h" if w.get("treatment_duration_h") is not None else "Endpoint"))
            comp = str(w.get("compound") or w.get("control_type") or "Unspecified")
            by_tp.setdefault((comp, tp), []).append(w)
        time_points = sorted({k[1] for k in by_tp})
        compounds = sorted({k[0] for k in by_tp})[:8]
        series = []
        for comp in compounds:
            ys = []
            sds = []
            for tp in time_points:
                grp = by_tp.get((comp, tp), [])
                vals = [float(g.get(endpoint, 0.0)) for g in grp if g.get(endpoint) is not None]
                ys.append(round(float(np.mean(vals)), 2) if vals else None)
                sds.append(round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 2))
            series.append({"compound": comp, "time_points": time_points, "mean": ys, "sd": sds})
        return {
            "figure_type": figure_type,
            "endpoint": endpoint,
            "title": f"Time-Course Profile — {endpoint}",
            "x_label": "Time Point",
            "y_label": endpoint,
            "time_points": time_points,
            "series": series,
            "vector_compatible": True,
        }

    raise ValueError(f"Unsupported figure_type: {figure_type}")


def render_publication_figure(
    fig_data: dict[str, Any],
    fmt: str = "svg",
    width_in: float = 8.5,
    height_in: float = 5.2,
    dpi: int = 300,
    title_override: str | None = None,
    x_label_override: str | None = None,
    y_label_override: str | None = None,
    font_size: int = 10,
    show_error_bars: bool = True,
    show_legend: bool = True,
    background: str = "white",
    color_overrides: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Render a publication-grade figure directly to vector SVG, vector PDF, 300-DPI PNG, or 300-DPI TIFF."""
    fmt_low = fmt.lower()
    if fmt_low not in {"svg", "pdf", "png", "tiff"}:
        raise ValueError("Supported export formats are: svg, pdf, png, tiff.")

    colors = {**POPULATION_COLORS, **(color_overrides or {})}
    plt.rcParams.update({"font.size": font_size, "axes.edgecolor": "#334155", "axes.linewidth": 0.9})

    transparent = background == "transparent"
    fig, ax = plt.subplots(figsize=(max(4.0, min(18.0, width_in)), max(3.0, min(14.0, height_in))))
    if not transparent:
        fig.patch.set_facecolor(background)
        ax.set_facecolor(background)

    ftype = fig_data["figure_type"]
    palette = ["#0f172a", "#0d9488", "#2563eb", "#ea580c", "#9333ea", "#dc2626", "#16a34a", "#92400e"]

    if ftype == "overlaid_dna_histogram":
        for idx, s in enumerate(fig_data.get("series", [])):
            ax.plot(s["x"], s["density"], label=f"{s['label']} (n={s['n_cells']:,})", color=palette[idx % len(palette)], lw=1.8)
            ax.fill_between(s["x"], s["density"], alpha=0.10, color=palette[idx % len(palette)])
        ax.axvline(1.0, color="#2563eb", ls="--", lw=1.0, alpha=0.6)
        ax.axvline(2.0, color="#ea580c", ls="--", lw=1.0, alpha=0.6)

    elif ftype == "stacked_cell_cycle":
        labels = fig_data.get("labels", [])
        x = np.arange(len(labels))
        bottom = np.zeros(len(labels))
        for ph in ["G0/G1", "S", "G2", "M", "Sub-G1", "Polyploid"]:
            vals = np.array(fig_data["phases"][ph]["mean"], dtype=float)
            ax.bar(x, vals, bottom=bottom, label=ph, color=colors.get(ph, "#64748b"), width=0.72)
            bottom += vals
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=35, ha="right")

    elif ftype == "grouped_phase_bars":
        labels = fig_data.get("labels", [])[:12]
        x = np.arange(len(labels))
        phases = ["G0/G1", "S", "G2", "M", "Apoptotic (CC3+)"]
        w = 0.15
        for pi, ph in enumerate(phases):
            vals = fig_data["phases"][ph]["mean"][: len(labels)]
            sds = fig_data["phases"][ph]["sd"][: len(labels)] if show_error_bars else None
            ax.bar(x + (pi - 2) * w, vals, width=w, yerr=sds, capsize=2, label=ph, color=colors.get(ph, "#64748b"))
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=32, ha="right")

    elif ftype == "redistribution_waterfall":
        items = fig_data.get("items", [])
        labels = [it["label"] for it in items]
        vals = [it["mean_delta"] for it in items]
        sds = [it["sd_delta"] for it in items] if show_error_bars else None
        bar_cols = ["#dc2626" if v < 0 else "#0d9488" for v in vals]
        x = np.arange(len(labels))
        ax.bar(x, vals, yerr=sds, capsize=2, color=bar_cols, width=0.7)
        ax.axhline(0.0, color="#0f172a", lw=1.0)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=38, ha="right")

    elif ftype == "marker_distributions":
        groups = fig_data.get("groups", [])
        data_lists = [g["sample_values"] for g in groups]
        labels = [g["label"] for g in groups]
        if data_lists:
            bp = ax.boxplot(data_lists, patch_artist=True, showfliers=False)
            for idx, box in enumerate(bp["boxes"]):
                box.set_facecolor(palette[idx % len(palette)])
                box.set_alpha(0.45)
            ax.set_xticks(range(1, len(labels) + 1))
            ax.set_xticklabels(labels, rotation=32, ha="right")

    elif ftype == "apoptosis_vs_proliferation":
        pts = fig_data.get("points", [])
        comps = sorted({p["compound"] for p in pts})
        for ci, comp in enumerate(comps):
            sub = [p for p in pts if p["compound"] == comp]
            ax.scatter(
                [p["pct_s"] for p in sub],
                [p["pct_apoptotic"] for p in sub],
                s=[max(35.0, min(220.0, p["mean_cells"] * 0.45)) for p in sub],
                color=palette[ci % len(palette)],
                alpha=0.82,
                edgecolors="white",
                linewidth=0.7,
                label=comp,
            )
        if fig_data.get("vehicle_s") is not None:
            ax.axvline(fig_data["vehicle_s"], color="#64748b", ls="--", lw=1.0)
        if fig_data.get("vehicle_apoptotic") is not None:
            ax.axhline(fig_data["vehicle_apoptotic"], color="#64748b", ls="--", lw=1.0)

    elif ftype == "potency_vs_emax":
        pts = fig_data.get("points", [])
        for idx, p in enumerate(pts):
            ax.scatter(p["pec50"], p["max_observed_effect"], s=95, color=palette[idx % len(palette)], label=f"{p['compound']} ({p['cell_line']})")
            ax.annotate(p["compound"], (p["pec50"], p["max_observed_effect"]), xytext=(6, 4), textcoords="offset points", fontsize=font_size - 1)

    elif ftype == "phenotype_heatmap":
        z = np.array(fig_data.get("z", [[0.0]]), dtype=float)
        im = ax.imshow(z, aspect="auto", cmap="viridis")
        ax.set_xticks(range(len(fig_data.get("x_labels", []))))
        ax.set_xticklabels(fig_data.get("x_labels", []), rotation=28, ha="right")
        ax.set_yticks(range(len(fig_data.get("y_labels", []))))
        ax.set_yticklabels(fig_data.get("y_labels", []))
        fig.colorbar(im, ax=ax, label="% of Cells")

    elif ftype == "time_course":
        tps = fig_data.get("time_points", [])
        x = np.arange(len(tps))
        for idx, s in enumerate(fig_data.get("series", [])):
            ys = [np.nan if v is None else v for v in s["mean"]]
            sds = s["sd"] if show_error_bars else None
            ax.errorbar(x, ys, yerr=sds, marker="o", capsize=3, lw=1.8, color=palette[idx % len(palette)], label=s["compound"])
        ax.set_xticks(x)
        ax.set_xticklabels(tps)

    ax.set_title(title_override or fig_data.get("title", ""), fontweight="bold", pad=10)
    ax.set_xlabel(x_label_override or fig_data.get("x_label", ""))
    ax.set_ylabel(y_label_override or fig_data.get("y_label", ""))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if ftype != "phenotype_heatmap":
        ax.grid(axis="y", linestyle=":", alpha=0.45)
        if show_legend and ax.get_legend_handles_labels()[0]:
            ax.legend(frameon=False, fontsize=max(7, font_size - 1), loc="best")

    fig.tight_layout()
    buf = io.BytesIO()
    if fmt_low == "tiff":
        fig.savefig(buf, format="tiff", dpi=dpi, transparent=transparent, pil_kwargs={"compression": "tiff_lzw"})
        media = "image/tiff"
    elif fmt_low == "png":
        fig.savefig(buf, format="png", dpi=dpi, transparent=transparent)
        media = "image/png"
    elif fmt_low == "pdf":
        fig.savefig(buf, format="pdf", transparent=transparent)
        media = "application/pdf"
    else:
        fig.savefig(buf, format="svg", transparent=transparent)
        media = "image/svg+xml"
    plt.close(fig)
    return buf.getvalue(), media
