"""3D Spheroid & Patient-Derived Organoid (PDO) spatial and depth-attenuation analyzer.

Scientific guardrails (Section 19):
- Quantifies individual organoid cell-cycle composition, organoid-to-organoid variability,
  and within-organoid peripheral vs central (core) spatial gradients when X/Y/(Z) coordinates
  and Organoid IDs are available.
- Quantifies depth-dependent fluorescence changes across Z-position / imaging depth.
- Explicitly warns about fluorescence attenuation, antibody penetration, incomplete 3D
  segmentation, and projected 2D intensity limitations.
- NEVER applies automatic unvalidated depth corrections.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from scipy.stats import spearmanr

from backend.core.models import ColumnMapping

ORGANOID_SCIENTIFIC_WARNINGS: list[str] = [
    "3D fluorescence attenuation, antibody penetration gradients, and incomplete nuclear Z-segmentation can bias intensity-based DNA and biomarker classification.",
    "Maximum-intensity-projected (MIP) nuclear intensity is NOT equivalent to integrated 3D voxel nuclear DNA content.",
    "No automatic depth correction has been applied; depth-dependent fluorescence diagnostics are reported strictly for transparency and QC.",
]


def analyze_3d_organoids(
    classified_parquet_path: Path,
    mapping: ColumnMapping,
    plate_map_wells: list[dict[str, Any]] | None = None,
    core_radius_fraction: float = 0.55,
    min_cells_per_organoid: int = 15,
    n_depth_bins: int = 8,
) -> dict[str, Any]:
    """Compute per-organoid heterogeneity, core-vs-periphery composition, and Z-depth attenuation."""
    warnings = list(ORGANOID_SCIENTIFIC_WARNINGS)
    df = pl.scan_parquet(classified_parquet_path).filter(pl.col("_qc_passed")).collect()
    if df.height == 0:
        raise ValueError("No QC-passed cells available for 3D analysis.")

    has_organoid = bool(mapping.organoid_id and mapping.organoid_id in df.columns)
    has_xy = bool(
        mapping.x_position
        and mapping.y_position
        and mapping.x_position in df.columns
        and mapping.y_position in df.columns
    )
    has_z = bool(mapping.z_position and mapping.z_position in df.columns)

    if not has_organoid:
        warnings.append(
            "No Organoid ID column mapped: per-organoid heterogeneity and core-vs-periphery analysis require an Organoid/Spheroid identifier."
        )
    if not has_z:
        warnings.append(
            "No Z-position / imaging depth column mapped: depth-dependent fluorescence attenuation diagnostics are unavailable."
        )

    pm_lookup = {str(w.get("well_id", "")).strip().upper(): w for w in (plate_map_wells or [])}

    # 1. Per-organoid summaries & core vs periphery spatial analysis
    organoid_summaries: list[dict[str, Any]] = []
    zone_comparison: dict[str, Any] = {}
    variability_summary: dict[str, Any] = {}

    if has_organoid and mapping.organoid_id:
        oid_col = mapping.organoid_id
        # Unique organoid key = (well_id, organoid_id) since organoid IDs often restart per well
        org_df = df.with_columns(
            (pl.col("_well_id").cast(pl.String) + pl.lit("::") + pl.col(oid_col).cast(pl.String)).alias("_org_key")
        )

        # Group by organoid
        grouped = org_df.partition_by("_org_key", as_dict=True)
        core_phases: list[str] = []
        core_apop: list[str] = []
        periph_phases: list[str] = []
        periph_apop: list[str] = []

        for (okey,), sub in grouped.items():
            n_cells = sub.height
            if n_cells < min_cells_per_organoid:
                continue
            wid = str(sub["_well_id"][0])
            raw_oid = str(sub[oid_col][0])
            meta = pm_lookup.get(wid, {})
            ph = sub["_cell_cycle_coarse"].to_numpy()
            ap = sub["_apoptosis_status"].to_numpy()

            pct_g1 = round(100.0 * float(np.mean(ph == "G0/G1")), 2)
            pct_s = round(100.0 * float(np.mean(ph == "S")), 2)
            pct_g2 = round(100.0 * float(np.mean(ph == "G2")), 2)
            pct_m = round(100.0 * float(np.mean(ph == "M")), 2)
            pct_ap = round(100.0 * float(np.mean(ap == "Apoptotic (CC3+)")), 2)

            radius_est = None
            core_s_pct = None
            periph_s_pct = None
            core_ap_pct = None
            periph_ap_pct = None

            if has_xy and mapping.x_position and mapping.y_position:
                xv = sub[mapping.x_position].cast(pl.Float64, strict=False).to_numpy()
                yv = sub[mapping.y_position].cast(pl.Float64, strict=False).to_numpy()
                zv = (
                    sub[mapping.z_position].cast(pl.Float64, strict=False).to_numpy()
                    if has_z and mapping.z_position
                    else np.zeros_like(xv)
                )
                valid_xyz = np.isfinite(xv) & np.isfinite(yv) & np.isfinite(zv)
                if np.sum(valid_xyz) >= min_cells_per_organoid:
                    cx, cy, cz = float(np.mean(xv[valid_xyz])), float(np.mean(yv[valid_xyz])), float(np.mean(zv[valid_xyz]))
                    dist = np.sqrt((xv - cx) ** 2 + (yv - cy) ** 2 + (zv - cz) ** 2)
                    r_max = float(np.percentile(dist[valid_xyz], 95.0))
                    if r_max > 1e-6:
                        radius_est = round(r_max, 2)
                        rel_r = dist / r_max
                        is_core = valid_xyz & (rel_r <= core_radius_fraction)
                        is_periph = valid_xyz & (rel_r > core_radius_fraction)
                        if np.sum(is_core) >= 5 and np.sum(is_periph) >= 5:
                            core_s_pct = round(100.0 * float(np.mean(ph[is_core] == "S")), 2)
                            periph_s_pct = round(100.0 * float(np.mean(ph[is_periph] == "S")), 2)
                            core_ap_pct = round(100.0 * float(np.mean(ap[is_core] == "Apoptotic (CC3+)")), 2)
                            periph_ap_pct = round(100.0 * float(np.mean(ap[is_periph] == "Apoptotic (CC3+)")), 2)
                            core_phases.extend(ph[is_core].tolist())
                            core_apop.extend(ap[is_core].tolist())
                            periph_phases.extend(ph[is_periph].tolist())
                            periph_apop.extend(ap[is_periph].tolist())

            organoid_summaries.append(
                {
                    "organoid_key": str(okey),
                    "well_id": wid,
                    "organoid_id": raw_oid,
                    "compound": meta.get("compound", ""),
                    "concentration": meta.get("concentration"),
                    "concentration_unit": meta.get("concentration_unit", ""),
                    "control_type": meta.get("control_type", "unmapped"),
                    "cell_count": n_cells,
                    "estimated_radius": radius_est,
                    "pct_g0_g1": pct_g1,
                    "pct_s": pct_s,
                    "pct_g2": pct_g2,
                    "pct_m": pct_m,
                    "pct_apoptotic": pct_ap,
                    "core_pct_s": core_s_pct,
                    "periphery_pct_s": periph_s_pct,
                    "core_pct_apoptotic": core_ap_pct,
                    "periphery_pct_apoptotic": periph_ap_pct,
                }
            )

        organoid_summaries.sort(key=lambda r: (r["well_id"], r["organoid_id"]))

        if organoid_summaries:
            s_vals = np.array([o["pct_s"] for o in organoid_summaries], dtype=float)
            ap_vals = np.array([o["pct_apoptotic"] for o in organoid_summaries], dtype=float)
            cnt_vals = np.array([o["cell_count"] for o in organoid_summaries], dtype=float)
            variability_summary = {
                "organoids_analyzed": len(organoid_summaries),
                "median_cells_per_organoid": round(float(np.median(cnt_vals)), 1),
                "mean_pct_s": round(float(np.mean(s_vals)), 2),
                "sd_pct_s_across_organoids": round(float(np.std(s_vals, ddof=1)) if s_vals.size > 1 else 0.0, 2),
                "cv_pct_s_across_organoids": round(float(100.0 * np.std(s_vals, ddof=1) / max(np.mean(s_vals), 1e-6)), 2) if s_vals.size > 1 else 0.0,
                "mean_pct_apoptotic": round(float(np.mean(ap_vals)), 2),
                "sd_pct_apoptotic_across_organoids": round(float(np.std(ap_vals, ddof=1)) if ap_vals.size > 1 else 0.0, 2),
            }

        if core_phases and periph_phases:
            cp = np.array(core_phases)
            ca = np.array(core_apop)
            pp = np.array(periph_phases)
            pa = np.array(periph_apop)
            zone_comparison = {
                "core_radius_fraction": core_radius_fraction,
                "core": {
                    "n_cells": int(cp.size),
                    "pct_g0_g1": round(100.0 * float(np.mean(cp == "G0/G1")), 2),
                    "pct_s": round(100.0 * float(np.mean(cp == "S")), 2),
                    "pct_g2": round(100.0 * float(np.mean(cp == "G2")), 2),
                    "pct_m": round(100.0 * float(np.mean(cp == "M")), 2),
                    "pct_apoptotic": round(100.0 * float(np.mean(ca == "Apoptotic (CC3+)")), 2),
                },
                "periphery": {
                    "n_cells": int(pp.size),
                    "pct_g0_g1": round(100.0 * float(np.mean(pp == "G0/G1")), 2),
                    "pct_s": round(100.0 * float(np.mean(pp == "S")), 2),
                    "pct_g2": round(100.0 * float(np.mean(pp == "G2")), 2),
                    "pct_m": round(100.0 * float(np.mean(pp == "M")), 2),
                    "pct_apoptotic": round(100.0 * float(np.mean(pa == "Apoptotic (CC3+)")), 2),
                },
            }

    # 2. Depth-Dependent Fluorescence Attenuation Diagnostics (strictly diagnostic — zero auto-correction)
    depth_diagnostics: dict[str, Any] = {"available": False}
    if has_z and mapping.z_position:
        z_arr = df[mapping.z_position].cast(pl.Float64, strict=False).to_numpy()
        valid_z = np.isfinite(z_arr)
        if np.sum(valid_z) >= 50 and float(np.ptp(z_arr[valid_z])) > 1e-6:
            z_v = z_arr[valid_z]
            edges = np.linspace(float(np.min(z_v)), float(np.max(z_v)), n_depth_bins + 1)
            bin_centers = [round(float(0.5 * (edges[i] + edges[i + 1])), 2) for i in range(n_depth_bins)]
            bin_idx = np.clip(np.digitize(z_v, edges) - 1, 0, n_depth_bins - 1)

            channels: dict[str, dict[str, Any]] = {}
            for ch_name, col_name in [
                ("Calibrated DNA", "_dna_norm"),
                ("EdU", mapping.edu_intensity),
                ("Phospho-H3", mapping.ph3_intensity),
                ("Cleaved Caspase-3", mapping.cc3_intensity),
            ]:
                if not col_name or col_name not in df.columns:
                    continue
                vals = df[col_name].cast(pl.Float64, strict=False).to_numpy()[valid_z]
                ok = np.isfinite(vals)
                if np.sum(ok) < 50:
                    continue
                rho, pval = spearmanr(z_v[ok], vals[ok])
                medians = []
                for bi in range(n_depth_bins):
                    bm = (bin_idx == bi) & ok
                    medians.append(round(float(np.median(vals[bm])), 4) if np.sum(bm) >= 5 else None)
                non_null = [m for m in medians if m is not None]
                atten_pct = (
                    round(100.0 * (non_null[-1] - non_null[0]) / max(abs(non_null[0]), 1e-9), 2)
                    if len(non_null) >= 2
                    else 0.0
                )
                channels[ch_name] = {
                    "spearman_rho": round(float(rho), 4),
                    "spearman_p": float(pval),
                    "shallow_to_deep_change_pct": atten_pct,
                    "bin_medians": medians,
                }
                if ch_name == "Calibrated DNA" and abs(atten_pct) > 12.0:
                    warnings.append(
                        f"Depth-dependent DNA intensity shift detected ({atten_pct:+.1f}% from shallowest to deepest Z bin; Spearman ρ={rho:.2f}). "
                        "Inspect Z-slices before comparing DNA phases across depths."
                    )

            depth_diagnostics = {
                "available": True,
                "z_column": mapping.z_position,
                "z_min": round(float(np.min(z_v)), 2),
                "z_max": round(float(np.max(z_v)), 2),
                "bin_centers": bin_centers,
                "channels": channels,
                "auto_correction_applied": False,
            }

    return {
        "has_organoid_ids": has_organoid,
        "has_xy_coordinates": has_xy,
        "has_z_depth": has_z,
        "organoid_count": len(organoid_summaries),
        "variability_summary": variability_summary,
        "zone_comparison": zone_comparison,
        "depth_diagnostics": depth_diagnostics,
        "organoids": organoid_summaries[:500],
        "warnings": warnings,
    }
