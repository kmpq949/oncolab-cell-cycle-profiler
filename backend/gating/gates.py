"""FlowJo-inspired interactive gating evaluator and WebGL plot aggregator.

All quantitative gate statistics are ALWAYS computed on the FULL eligible dataset,
while interactive scatterplot rendering receives a deterministic stratified subsample
plus 2D density aggregation so millions of cells never overwhelm the browser.
"""

from __future__ import annotations

import uuid
from typing import Any

import numpy as np
import polars as pl

from backend.core.database import dumps, get_conn, loads, utc_now
from backend.core.models import ColumnMapping, GateDefinition
from backend.gating.thresholds import transform_intensity
from backend.quality_control.engine import compute_dna_raw_series


def _point_in_polygon(px: np.ndarray, py: np.ndarray, polygon: list[tuple[float, float]]) -> np.ndarray:
    """Vectorized ray-casting point-in-polygon test."""
    n = px.shape[0]
    inside = np.zeros(n, dtype=bool)
    if len(polygon) < 3:
        return inside
    valid = np.isfinite(px) & np.isfinite(py)
    vx = px[valid]
    vy = py[valid]
    res = np.zeros(vx.shape[0], dtype=bool)
    num = len(polygon)
    j = num - 1
    for i in range(num):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        intersect = ((yi > vy) != (yj > vy)) & (
            vx < (xj - xi) * (vy - yi) / ((yj - yi) + 1e-15) + xi
        )
        res ^= intersect
        j = i
    inside[valid] = res
    return inside


def resolve_feature_array(
    df: pl.DataFrame,
    feature_name: str,
    mapping: ColumnMapping | None = None,
    g1_peak: float | None = None,
) -> np.ndarray:
    """Resolve either an internal derived feature or any raw dataset column into float64 numpy array."""
    if feature_name in df.columns:
        return df[feature_name].cast(pl.Float64, strict=False).to_numpy()

    if feature_name == "_dna_raw" and mapping is not None:
        arr, _, _ = compute_dna_raw_series(df, mapping)
        return arr

    if feature_name == "_dna_norm":
        if "_dna_norm" in df.columns:
            return df["_dna_norm"].cast(pl.Float64, strict=False).to_numpy()
        if mapping is not None:
            arr, _, _ = compute_dna_raw_series(df, mapping)
            peak = g1_peak if g1_peak and g1_peak > 0 else float(np.nanmedian(arr[arr > 0]))
            return arr / max(peak, 1e-9)

    alias_map: dict[str, str | None] = {}
    if mapping is not None:
        alias_map = {
            "dapi": mapping.dapi_integrated or mapping.dapi_mean,
            "edu": mapping.edu_intensity,
            "ph3": mapping.ph3_intensity,
            "cc3": mapping.cc3_intensity,
            "nuclear_area": mapping.nuclear_area,
            "nuclear_circularity": mapping.nuclear_circularity,
        }
    col = alias_map.get(feature_name)
    if col and col in df.columns:
        return df[col].cast(pl.Float64, strict=False).to_numpy()

    raise ValueError(f"Feature '{feature_name}' could not be resolved in dataset.")


def evaluate_gates(
    df: pl.DataFrame,
    gates: list[GateDefinition],
    mapping: ColumnMapping | None = None,
    g1_peak: float | None = None,
    eligible_mask: np.ndarray | None = None,
) -> tuple[dict[str, np.ndarray], list[dict[str, Any]]]:
    """Evaluate range, rectangular, polygon, sequential, and boolean gates on FULL dataset."""
    n = df.height
    base_mask = eligible_mask if eligible_mask is not None else np.ones(n, dtype=bool)
    base_count = int(np.sum(base_mask))
    masks: dict[str, np.ndarray] = {}
    stats: list[dict[str, Any]] = []

    for g in gates:
        parent_mask = (
            masks[g.parent_gate_id]
            if g.parent_gate_id and g.parent_gate_id in masks
            else base_mask
        )
        parent_count = int(np.sum(parent_mask))

        if g.gate_type == "range":
            if not g.x_feature:
                m = np.zeros(n, dtype=bool)
            else:
                x = transform_intensity(
                    resolve_feature_array(df, g.x_feature, mapping, g1_peak),
                    g.x_transform,
                    g.x_cofactor,
                )
                m = np.isfinite(x)
                if g.x_min is not None:
                    m &= x >= g.x_min
                if g.x_max is not None:
                    m &= x <= g.x_max
            m &= parent_mask

        elif g.gate_type == "rectangle":
            if not g.x_feature or not g.y_feature:
                m = np.zeros(n, dtype=bool)
            else:
                x = transform_intensity(
                    resolve_feature_array(df, g.x_feature, mapping, g1_peak),
                    g.x_transform,
                    g.x_cofactor,
                )
                y = transform_intensity(
                    resolve_feature_array(df, g.y_feature, mapping, g1_peak),
                    g.y_transform,
                    g.y_cofactor,
                )
                m = np.isfinite(x) & np.isfinite(y)
                if g.x_min is not None:
                    m &= x >= g.x_min
                if g.x_max is not None:
                    m &= x <= g.x_max
                if g.y_min is not None:
                    m &= y >= g.y_min
                if g.y_max is not None:
                    m &= y <= g.y_max
            m &= parent_mask

        elif g.gate_type == "polygon":
            if not g.x_feature or not g.y_feature or len(g.polygon) < 3:
                m = np.zeros(n, dtype=bool)
            else:
                x = transform_intensity(
                    resolve_feature_array(df, g.x_feature, mapping, g1_peak),
                    g.x_transform,
                    g.x_cofactor,
                )
                y = transform_intensity(
                    resolve_feature_array(df, g.y_feature, mapping, g1_peak),
                    g.y_transform,
                    g.y_cofactor,
                )
                m = _point_in_polygon(x, y, g.polygon) & parent_mask

        elif g.gate_type == "boolean":
            op_masks = [masks[oid] for oid in g.operand_gate_ids if oid in masks]
            if not op_masks:
                m = np.zeros(n, dtype=bool)
            elif g.boolean_op == "AND":
                m = np.logical_and.reduce(op_masks) & parent_mask
            elif g.boolean_op == "OR":
                m = np.logical_or.reduce(op_masks) & parent_mask
            elif g.boolean_op == "NOT":
                m = (~op_masks[0]) & parent_mask
            else:
                m = np.zeros(n, dtype=bool)
        else:
            m = np.zeros(n, dtype=bool)

        masks[g.id] = m
        cnt = int(np.sum(m))
        stats.append(
            {
                "gate_id": g.id,
                "name": g.name,
                "gate_type": g.gate_type,
                "parent_gate_id": g.parent_gate_id,
                "count": cnt,
                "parent_count": parent_count,
                "eligible_count": base_count,
                "pct_of_parent": round(100.0 * cnt / max(1, parent_count), 2),
                "pct_of_eligible": round(100.0 * cnt / max(1, base_count), 2),
                "color": g.color,
            }
        )

    return masks, stats


def build_plot_payload(
    df: pl.DataFrame,
    x_feature: str,
    y_feature: str | None = None,
    x_transform: str = "linear",
    y_transform: str = "linear",
    x_cofactor: float = 150.0,
    y_cofactor: float = 150.0,
    mapping: ColumnMapping | None = None,
    g1_peak: float | None = None,
    eligible_mask: np.ndarray | None = None,
    max_points: int = 18_000,
    n_bins: int = 140,
    gates: list[GateDefinition] | None = None,
) -> dict[str, Any]:
    """Compute exact full-dataset histograms/density/gate stats + WebGL scatterplot subsample."""
    n = df.height
    mask = eligible_mask if eligible_mask is not None else np.ones(n, dtype=bool)

    x_raw = resolve_feature_array(df, x_feature, mapping, g1_peak)
    x_tr = transform_intensity(x_raw, x_transform, x_cofactor)

    gate_stats: list[dict[str, Any]] = []
    if gates:
        _, gate_stats = evaluate_gates(df, gates, mapping=mapping, g1_peak=g1_peak, eligible_mask=mask)

    if y_feature is None:
        valid = mask & np.isfinite(x_tr)
        xv = x_tr[valid]
        if xv.size == 0:
            return {
                "plot_type": "histogram",
                "total_eligible": int(np.sum(mask)),
                "plotted_points": 0,
                "x": [],
                "counts": [],
                "gate_stats": gate_stats,
            }
        lo, hi = float(np.percentile(xv, 0.2)), float(np.percentile(xv, 99.8))
        if hi <= lo:
            hi = lo + 1.0
        counts, edges = np.histogram(xv, bins=n_bins, range=(lo, hi))
        centers = 0.5 * (edges[:-1] + edges[1:])
        return {
            "plot_type": "histogram",
            "x_feature": x_feature,
            "x_transform": x_transform,
            "total_eligible": int(xv.size),
            "plotted_points": int(xv.size),
            "subsampled": False,
            "x": [round(float(v), 4) for v in centers],
            "counts": [int(c) for c in counts],
            "summary": {
                "median": round(float(np.median(xv)), 4),
                "mean": round(float(np.mean(xv)), 4),
                "p05": round(float(np.percentile(xv, 5)), 4),
                "p95": round(float(np.percentile(xv, 95)), 4),
            },
            "gate_stats": gate_stats,
        }

    # Bivariate scatterplot + 2D density grid on full eligible dataset
    y_raw = resolve_feature_array(df, y_feature, mapping, g1_peak)
    y_tr = transform_intensity(y_raw, y_transform, y_cofactor)
    valid = mask & np.isfinite(x_tr) & np.isfinite(y_tr)
    valid_idx = np.flatnonzero(valid)
    total_valid = int(valid_idx.size)

    if total_valid == 0:
        return {
            "plot_type": "bivariate",
            "total_eligible": 0,
            "plotted_points": 0,
            "subsampled": False,
            "points": {"x": [], "y": [], "phase": [], "apoptosis": [], "well": []},
            "density": None,
            "gate_stats": gate_stats,
        }

    xv_all = x_tr[valid_idx]
    yv_all = y_tr[valid_idx]
    x_lo, x_hi = float(np.percentile(xv_all, 0.2)), float(np.percentile(xv_all, 99.8))
    y_lo, y_hi = float(np.percentile(yv_all, 0.2)), float(np.percentile(yv_all, 99.8))
    if x_hi <= x_lo:
        x_hi = x_lo + 1.0
    if y_hi <= y_lo:
        y_hi = y_lo + 1.0

    # 2D density grid computed on 100% of eligible cells
    grid_n = 75
    H, x_edges, y_edges = np.histogram2d(
        xv_all, yv_all, bins=grid_n, range=[[x_lo, x_hi], [y_lo, y_hi]]
    )
    x_grid = 0.5 * (x_edges[:-1] + x_edges[1:])
    y_grid = 0.5 * (y_edges[:-1] + y_edges[1:])

    # Deterministic representative subsample for WebGL scatter rendering
    subsampled = total_valid > max_points
    if subsampled:
        rng = np.random.default_rng(42)
        pick = rng.choice(valid_idx, size=max_points, replace=False)
        pick.sort()
    else:
        pick = valid_idx

    phases = (
        df["_cell_cycle_phase"].to_numpy()[pick].tolist()
        if "_cell_cycle_phase" in df.columns
        else ["Unclassified"] * pick.size
    )
    apop = (
        df["_apoptosis_status"].to_numpy()[pick].tolist()
        if "_apoptosis_status" in df.columns
        else ["Not_Evaluated"] * pick.size
    )
    wells = (
        df["_well_id"].to_numpy()[pick].tolist()
        if "_well_id" in df.columns
        else [""] * pick.size
    )

    return {
        "plot_type": "bivariate",
        "x_feature": x_feature,
        "y_feature": y_feature,
        "x_transform": x_transform,
        "y_transform": y_transform,
        "total_eligible": total_valid,
        "plotted_points": int(pick.size),
        "subsampled": subsampled,
        "ranges": {
            "x": [round(x_lo, 4), round(x_hi, 4)],
            "y": [round(y_lo, 4), round(y_hi, 4)],
        },
        "points": {
            "x": [round(float(v), 4) for v in x_tr[pick]],
            "y": [round(float(v), 4) for v in y_tr[pick]],
            "phase": phases,
            "apoptosis": apop,
            "well": wells,
        },
        "density": {
            "x": [round(float(v), 4) for v in x_grid],
            "y": [round(float(v), 4) for v in y_grid],
            "z": H.T.astype(int).tolist(),
        },
        "gate_stats": gate_stats,
    }


def save_gate_template(name: str, description: str, config: dict[str, Any]) -> dict[str, Any]:
    now = utc_now()
    tpl_id = str(uuid.uuid4())
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM gate_templates WHERE name = ?", (name,)).fetchone()
        if existing:
            tpl_id = existing["id"]
            conn.execute(
                "UPDATE gate_templates SET description = ?, config_json = ?, updated_at = ? WHERE id = ?",
                (description, dumps(config), now, tpl_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO gate_templates (id, name, description, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tpl_id, name, description, dumps(config), now, now),
            )
    return {"id": tpl_id, "name": name, "description": description, "config": config, "updated_at": now}


def list_gate_templates() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM gate_templates ORDER BY updated_at DESC").fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "config": loads(r["config_json"], {}),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
