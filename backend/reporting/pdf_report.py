"""Native multi-page vector PDF scientific report generator using Matplotlib PdfPages."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages

from backend.classification.engine import SCIENTIFIC_LIMITATIONS
from backend.core.config import APP_NAME, APP_VERSION, POPULATION_COLORS, RUO_NOTICE

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def export_pdf_scientific_report(
    output_path: Path,
    run_record: dict[str, Any],
    dataset_record: dict[str, Any],
    summary_payload: dict[str, Any],
    pharmacology_payload: dict[str, Any] | None = None,
) -> Path:
    """Generate a 4-page publication-quality vector PDF scientific summary report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    qc = run_record.get("qc_summary") or {}
    dna = run_record.get("dna_calibration") or {}
    cls_sum = run_record.get("classification_summary") or {}
    treatments = summary_payload.get("treatment_summaries") or []
    findings = summary_payload.get("structured_findings") or []

    plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#334155", "axes.linewidth": 0.8})

    with PdfPages(str(output_path)) as pdf:
        # ------------------------------------------------------------------
        # PAGE 1: Cover Metadata, KPIs & Reference DNA Calibration Curve
        # ------------------------------------------------------------------
        fig = plt.figure(figsize=(11.0, 8.5))
        fig.patch.set_facecolor("white")
        fig.text(0.05, 0.94, f"{APP_NAME} v{APP_VERSION}", fontsize=16, fontweight="bold", color="#0f172a")
        fig.text(
            0.05,
            0.905,
            RUO_NOTICE,
            fontsize=8.5,
            color="#92400e",
            bbox={"facecolor": "#fef3c7", "edgecolor": "#f59e0b", "boxstyle": "round,pad=0.4"},
        )

        meta_lines = [
            f"Analysis Run: {run_record.get('name')} (Version v{run_record.get('version_number')})   |   Timestamp (UTC): {run_record.get('created_at', '')[:19]}",
            f"Dataset: {dataset_record.get('name')} ({dataset_record.get('source_filename')})   |   Format: {dataset_record.get('plate_format')}-well",
            f"Source SHA-256: {str(dataset_record.get('source_sha256', ''))[:32]}...   |   Denominator: {summary_payload.get('denominator_label', 'QC-passed cells')}",
            f"Cells: Total = {qc.get('total_cells', 0):,}   |   QC-Passed = {qc.get('qc_passed_cells', 0):,} ({qc.get('qc_pass_rate_pct', 0)}%)   |   DNA Strategy: {qc.get('dna_strategy', 'integrated_dapi')}",
            f"Reference DNA Calibration: G1 Peak = {dna.get('g1_peak_raw', 'N/A')}   |   G2/G1 Ratio = {dna.get('g2_to_g1_ratio', 'N/A')}   |   G1 CV = {dna.get('g1_cv_pct', 'N/A')}%   |   Status: {dna.get('model_status', 'N/A')}",
        ]
        fig.text(0.05, 0.74, "\n".join(meta_lines), fontsize=9, color="#1e293b", linespacing=1.55)

        # Reference DNA histogram subplot
        ax1 = fig.add_axes([0.07, 0.14, 0.56, 0.52])
        hnorm = dna.get("histogram_norm") or {}
        if hnorm.get("x"):
            xs = hnorm["x"]
            ax1.bar(xs, hnorm["density"], width=(xs[1] - xs[0]) if len(xs) > 1 else 0.03, color="#94a3b8", alpha=0.45, label="Histogram")
            ax1.plot(xs, hnorm["kde"], color="#0f172a", lw=1.8, label="KDE")
            ax1.plot(xs, hnorm["gmm_g1"], color="#2563eb", lw=1.5, ls="--", label="GMM G0/G1")
            ax1.plot(xs, hnorm["gmm_g2"], color="#ea580c", lw=1.5, ls="--", label="GMM G2/M")
            ax1.axvline(1.0, color="#2563eb", ls=":", lw=1.0)
            ax1.axvline(float(dna.get("g2_to_g1_ratio") or 2.0), color="#ea580c", ls=":", lw=1.0)
            ax1.legend(frameon=False, fontsize=8)
        ax1.set_title("Reference-Well Calibrated DNA-Content Distribution (G1 = 1.0)", fontweight="bold")
        ax1.set_xlabel("Calibrated Relative DNA Content")
        ax1.set_ylabel("Probability Density")
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        # Overall phase distribution bar subplot
        ax2 = fig.add_axes([0.69, 0.14, 0.27, 0.52])
        pcts = cls_sum.get("percentages") or {}
        bar_keys = ["G0/G1", "S", "G2", "M", "Apoptotic (CC3+)", "Sub-G1", "Polyploid"]
        vals = [float(pcts.get(k, 0.0)) for k in bar_keys]
        cols = [POPULATION_COLORS.get(k, "#64748b") for k in bar_keys]
        y_pos = np.arange(len(bar_keys))
        ax2.barh(y_pos, vals, color=cols, height=0.62)
        ax2.set_yticks(y_pos)
        ax2.set_yticklabels(bar_keys, fontsize=8)
        ax2.invert_yaxis()
        ax2.set_xlabel("% of QC-Passed Cells")
        ax2.set_title("Plate-Wide Population Summary", fontweight="bold")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)
        for yi, v in enumerate(vals):
            ax2.text(v + 0.8, yi, f"{v:.1f}%", va="center", fontsize=7.5)

        fig.text(0.95, 0.03, "Page 1 of 4 — OncoLab Studio", ha="right", fontsize=8, color="#64748b")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # PAGE 2: Treatment Stacked Cell-Cycle Bar & Apoptosis vs Proliferation
        # ------------------------------------------------------------------
        fig = plt.figure(figsize=(11.0, 8.5))
        fig.patch.set_facecolor("white")
        fig.text(0.05, 0.94, "Treatment-Level Cell Cycle & Apoptosis Profiling", fontsize=14, fontweight="bold", color="#0f172a")

        ax_top = fig.add_axes([0.07, 0.53, 0.88, 0.35])
        trts_show = treatments[:24]
        labels = [
            f"{t.get('compound') or t.get('control_type')}" + (f" ({t['concentration']:g}{t.get('concentration_unit', '')})" if t.get("concentration") is not None else "")
            for t in trts_show
        ]
        x = np.arange(len(labels))
        bottom = np.zeros(len(labels))
        for ph, key in [
            ("G0/G1", "mean_pct_g0_g1"),
            ("S", "mean_pct_s"),
            ("G2", "mean_pct_g2"),
            ("M", "mean_pct_m"),
            ("Sub-G1", "mean_pct_sub_g1"),
            ("Polyploid", "mean_pct_polyploid"),
        ]:
            v = np.array([float(t.get(key, 0.0)) for t in trts_show])
            ax_top.bar(x, v, bottom=bottom, label=ph, color=POPULATION_COLORS.get(ph, "#64748b"), width=0.72)
            bottom += v
        ax_top.set_xticks(x)
        ax_top.set_xticklabels(labels, rotation=38, ha="right", fontsize=7)
        ax_top.set_ylabel("% of Cells")
        ax_top.set_title("Stacked Cell-Cycle Distribution Across Treatments", fontweight="bold")
        ax_top.legend(ncol=6, frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, 1.15))
        ax_top.spines["top"].set_visible(False)
        ax_top.spines["right"].set_visible(False)

        ax_bot = fig.add_axes([0.08, 0.10, 0.86, 0.30])
        palette = ["#0f172a", "#0d9488", "#2563eb", "#ea580c", "#9333ea", "#dc2626", "#16a34a"]
        comps = sorted({str(t.get("compound") or t.get("control_type")) for t in treatments})
        for ci, comp in enumerate(comps[:10]):
            sub = [t for t in treatments if str(t.get("compound") or t.get("control_type")) == comp]
            ax_bot.scatter(
                [t["mean_pct_s"] for t in sub],
                [t["mean_pct_apoptotic"] for t in sub],
                s=[max(28.0, min(160.0, t["mean_qc_passed_cells"] * 0.4)) for t in sub],
                color=palette[ci % len(palette)],
                alpha=0.82,
                edgecolors="white",
                label=comp,
            )
        ax_bot.set_xlabel("Proliferation — S Phase (%)")
        ax_bot.set_ylabel("Apoptosis — Cleaved Caspase-3+ (%)")
        ax_bot.set_title("Apoptosis vs Proliferation Phenotypic Quadrant", fontweight="bold")
        ax_bot.grid(linestyle=":", alpha=0.45)
        ax_bot.legend(frameon=False, fontsize=7.5, ncol=4, loc="best")
        ax_bot.spines["top"].set_visible(False)
        ax_bot.spines["right"].set_visible(False)

        fig.text(0.95, 0.03, "Page 2 of 4 — OncoLab Studio", ha="right", fontsize=8, color="#64748b")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # PAGE 3: Concentration-Response Pharmacology (4PL)
        # ------------------------------------------------------------------
        fig = plt.figure(figsize=(11.0, 8.5))
        fig.patch.set_facecolor("white")
        ep = (pharmacology_payload or {}).get("endpoint", "pct_s")
        fig.text(0.05, 0.94, f"Concentration-Response Pharmacology Summary (Endpoint: {ep})", fontsize=14, fontweight="bold", color="#0f172a")

        fits = [f for f in (pharmacology_payload or {}).get("fits", []) if f.get("fit_succeeded")]
        ax_p = fig.add_axes([0.08, 0.44, 0.86, 0.44])
        if fits:
            for idx, f in enumerate(fits[:8]):
                col = palette[idx % len(palette)]
                ax_p.plot(
                    f["curve"]["concentration_uM"],
                    f["curve"]["response"],
                    color=col,
                    lw=2.0,
                    label=f"{f['compound']} ({f['cell_line']}) — EC50={f['relative_ec50_nM']:.1f} nM (R²={f['r_squared']})",
                )
                ax_p.scatter(
                    [p["concentration_uM"] for p in f["observed_points"]],
                    [p["response"] for p in f["observed_points"]],
                    color=col,
                    s=24,
                    alpha=0.7,
                )
            ax_p.set_xscale("log")
            ax_p.legend(frameon=False, fontsize=8, loc="best")
        else:
            ax_p.text(0.5, 0.5, "No multi-concentration series (>=4 doses) available for 4PL fitting.", ha="center", va="center")
        ax_p.set_xlabel("Concentration (µM, log10 scale)")
        ax_p.set_ylabel(ep)
        ax_p.set_title("Replicate-Aware 4-Parameter Logistic Curves (Unit: Well Replicates)", fontweight="bold")
        ax_p.grid(linestyle=":", alpha=0.45)
        ax_p.spines["top"].set_visible(False)
        ax_p.spines["right"].set_visible(False)

        # Potency summary text table
        tbl_lines = ["Compound             | Model       | Dir        | Rel EC50 (nM) | Hill  | Emax   | R²"]
        tbl_lines.append("-" * 88)
        for f in fits[:12]:
            tbl_lines.append(
                f"{str(f['compound'])[:20]:<20} | {str(f['cell_line'])[:11]:<11} | {str(f['direction'])[:10]:<10} | "
                f"{f['relative_ec50_nM']:>13.1f} | {f['hill_slope']:>5.2f} | {f['emax_fitted']:>6.1f} | {f['r_squared']:>5.3f}"
            )
        fig.text(0.06, 0.35, "\n".join(tbl_lines), family="monospace", fontsize=8, va="top", color="#0f172a")
        fig.text(0.95, 0.03, "Page 3 of 4 — OncoLab Studio", ha="right", fontsize=8, color="#64748b")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # PAGE 4: Structured Observations, QC & Scientific Limitations
        # ------------------------------------------------------------------
        fig = plt.figure(figsize=(11.0, 8.5))
        fig.patch.set_facecolor("white")
        fig.text(0.05, 0.94, "Structured Observations, Tentative Interpretations & Scientific Limitations", fontsize=13.5, fontweight="bold", color="#0f172a")

        y_cursor = 0.88
        fig.text(0.05, y_cursor, "Observed Shifts vs Vehicle (Strictly Distinguished from Definitive Mechanism):", fontsize=10, fontweight="bold", color="#0f766e")
        y_cursor -= 0.035
        if findings:
            for f in findings[:9]:
                line = f"• {f['treatment']} ({f['cell_line']}): {f['observation']}  [Tentative: {f['tentative_interpretation']}]"
                fig.text(0.06, y_cursor, line[:138] + ("..." if len(line) > 138 else ""), fontsize=8.2, color="#1e293b")
                y_cursor -= 0.036
        else:
            fig.text(0.06, y_cursor, "• No major shifts relative to vehicle or vehicle controls were not assigned.", fontsize=8.5, color="#475569")
            y_cursor -= 0.04

        y_cursor = min(y_cursor - 0.03, 0.45)
        fig.text(0.05, y_cursor, "Scientific & Methodological Limitations:", fontsize=10, fontweight="bold", color="#92400e")
        y_cursor -= 0.035
        for lim in SCIENTIFIC_LIMITATIONS:
            fig.text(0.06, y_cursor, f"• {lim}", fontsize=8.2, color="#334155", wrap=True)
            y_cursor -= 0.052

        fig.text(0.95, 0.03, "Page 4 of 4 — OncoLab Studio (Research Use Only)", ha="right", fontsize=8, color="#64748b")
        pdf.savefig(fig)
        plt.close(fig)

    return output_path
