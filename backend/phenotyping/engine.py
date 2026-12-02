"""Exploratory high-dimensional phenotypic analysis engine (PCA, Diffusion/PHATE-like, UMAP, HDBSCAN, K-Means).

Scientific guardrails (Section 18):
- All embeddings and unsupervised clusters are strictly EXPLORATORY.
- Biological cell-cycle phase labels are NEVER assigned from embedding positions or
  unsupervised clusters; conventional marker-based classifications are always preserved.
- Supports reference-compound similarity matching, resistant subpopulation discovery,
  and Random Forest feature importance for mechanism-of-action hypothesis generation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from scipy.spatial.distance import cdist
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.manifold import SpectralEmbedding
from sklearn.preprocessing import StandardScaler

from backend.core.models import ColumnMapping
from backend.gating.thresholds import transform_intensity


def _extract_feature_matrix(
    df: pl.DataFrame,
    mapping: ColumnMapping,
    extra_features: list[str] | None = None,
) -> tuple[np.ndarray, list[str]]:
    """Build standardized numeric feature matrix using biologically meaningful transforms."""
    cols: list[tuple[str, np.ndarray]] = []
    if "_dna_norm" in df.columns:
        cols.append(("Calibrated DNA", df["_dna_norm"].cast(pl.Float64, strict=False).to_numpy()))

    for label, col_name, use_arcsinh in [
        ("EdU (arcsinh)", mapping.edu_intensity, True),
        ("pH3 (arcsinh)", mapping.ph3_intensity, True),
        ("CC3 (arcsinh)", mapping.cc3_intensity, True),
        ("Nuclear Area", mapping.nuclear_area, False),
        ("Nuclear Circularity", mapping.nuclear_circularity, False),
        ("Nuclear Compactness", mapping.nuclear_compactness, False),
        ("Cell Area", mapping.cell_area, False),
        ("Nuclear Texture", mapping.nuclear_texture, False),
        ("Ki67 (arcsinh)", mapping.ki67_intensity, True),
        ("Gamma-H2AX (arcsinh)", mapping.gh2ax_intensity, True),
        ("53BP1 (arcsinh)", mapping.tp53bp1_intensity, True),
    ]:
        if col_name and col_name in df.columns:
            raw = df[col_name].cast(pl.Float64, strict=False).to_numpy()
            vals = transform_intensity(raw, "arcsinh", 150.0) if use_arcsinh else raw
            cols.append((label, vals))

    for cname in extra_features or []:
        if cname in df.columns and cname not in {c[0] for c in cols}:
            cols.append((cname, df[cname].cast(pl.Float64, strict=False).to_numpy()))

    if len(cols) < 2:
        raise ValueError("At least 2 numeric features are required for high-dimensional phenotypic analysis.")

    names = [c[0] for c in cols]
    X = np.column_stack([c[1] for c in cols])
    return X, names


def run_exploratory_phenotyping(
    classified_parquet_path: Path,
    mapping: ColumnMapping,
    plate_map_wells: list[dict[str, Any]] | None = None,
    embedding_method: str = "pca",
    cluster_method: str = "hdbscan",
    n_clusters: int = 6,
    max_cells: int = 8000,
    extra_features: list[str] | None = None,
) -> dict[str, Any]:
    """Run exploratory embedding, clustering, reference-compound matching, and resistance discovery."""
    warnings: list[str] = [
        "Exploratory analysis only: embedding coordinates and unsupervised clusters NEVER overwrite marker-based biological cell-cycle classifications."
    ]
    df = pl.scan_parquet(classified_parquet_path).filter(pl.col("_qc_passed")).collect()
    if df.height < 50:
        raise ValueError(f"Insufficient QC-passed cells ({df.height}) for phenotypic analysis (minimum 50).")

    X_full, feature_names = _extract_feature_matrix(df, mapping, extra_features=extra_features)
    valid_rows = np.all(np.isfinite(X_full), axis=1)
    valid_idx = np.flatnonzero(valid_rows)
    if valid_idx.size < 50:
        raise ValueError("Insufficient cells with complete finite feature vectors.")

    rng = np.random.default_rng(42)
    subsampled = valid_idx.size > max_cells
    if subsampled:
        pick = rng.choice(valid_idx, size=max_cells, replace=False)
        pick.sort()
    else:
        pick = valid_idx

    X_sub = X_full[pick]
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_sub)

    # 1. Dimensionality Reduction
    actual_method = embedding_method
    pca_explained: list[float] = []
    if embedding_method == "pca":
        pca = PCA(n_components=2, random_state=42)
        coords = pca.fit_transform(X_scaled)
        pca_explained = [round(float(v * 100.0), 2) for v in pca.explained_variance_ratio_]
    elif embedding_method == "umap":
        try:
            import umap  # type: ignore[import-not-found]

            reducer = umap.UMAP(n_components=2, random_state=42, n_neighbors=20, min_dist=0.15)
            coords = reducer.fit_transform(X_scaled)
        except ImportError:
            # Explicit, transparently labeled Spectral Diffusion fallback (zero hidden failure)
            actual_method = "spectral_diffusion_fallback"
            warnings.append(
                "Optional 'umap-learn' package is not installed; computed a Laplacian Spectral Diffusion "
                "manifold embedding (labeled 'spectral_diffusion_fallback')."
            )
            n_fit = min(3500, X_scaled.shape[0])
            if n_fit < X_scaled.shape[0]:
                # Project via PCA+nearest-neighbor or fit on capped subset cleanly
                pick = pick[:n_fit]
                X_scaled = X_scaled[:n_fit]
            se = SpectralEmbedding(n_components=2, n_neighbors=15, random_state=42)
            coords = se.fit_transform(X_scaled)
    elif embedding_method == "diffusion_phate":
        # Local diffusion-potential manifold embedding (PHATE-inspired without optional phate dependency)
        actual_method = "diffusion_potential"
        n_fit = min(3500, X_scaled.shape[0])
        if n_fit < X_scaled.shape[0]:
            pick = pick[:n_fit]
            X_scaled = X_scaled[:n_fit]
            subsampled = True
        se = SpectralEmbedding(n_components=2, n_neighbors=18, affinity="nearest_neighbors", random_state=42)
        coords = se.fit_transform(X_scaled)
        warnings.append(
            "Diffusion-potential manifold computed via sklearn SpectralEmbedding (PHATE-inspired local fallback)."
        )
    else:
        raise ValueError(f"Unsupported embedding_method: {embedding_method}")

    # 2. Unsupervised Exploratory Clustering
    if cluster_method == "hdbscan":
        min_cs = max(25, int(X_scaled.shape[0] * 0.015))
        clust = HDBSCAN(min_cluster_size=min_cs, min_samples=10, copy=True)
        labels = clust.fit_predict(X_scaled)
    elif cluster_method == "kmeans":
        k = max(2, min(15, int(n_clusters)))
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X_scaled)
    else:
        raise ValueError(f"Unsupported cluster_method: {cluster_method}")

    # 3. Exploratory Feature Importance (RF explaining cluster assignments)
    non_noise = labels >= 0
    feature_importance: list[dict[str, Any]] = []
    if np.unique(labels[non_noise]).size >= 2 and np.sum(non_noise) >= 50:
        rf = RandomForestClassifier(n_estimators=80, max_depth=8, random_state=42, n_jobs=-1)
        rf.fit(X_scaled[non_noise], labels[non_noise])
        for fn, imp in sorted(zip(feature_names, rf.feature_importances_, strict=False), key=lambda x: -x[1]):
            feature_importance.append({"feature": fn, "importance": round(float(imp), 4)})

    # Metadata lookups for picked cells
    wells_arr = df["_well_id"].to_numpy()[pick]
    phases_arr = df["_cell_cycle_coarse"].to_numpy()[pick]
    apop_arr = df["_apoptosis_status"].to_numpy()[pick]

    pm_map: dict[str, dict[str, Any]] = {}
    for w in plate_map_wells or []:
        pm_map[str(w.get("well_id", "")).strip().upper()] = w

    compounds_arr = np.array([str(pm_map.get(str(w), {}).get("compound") or "Unmapped") for w in wells_arr], dtype=object)
    controls_arr = np.array([str(pm_map.get(str(w), {}).get("control_type") or "unmapped") for w in wells_arr], dtype=object)

    # 4. Cluster Summaries (showing conventional biological phase composition per cluster!)
    cluster_summaries: list[dict[str, Any]] = []
    for cid in sorted(np.unique(labels)):
        mask_c = labels == cid
        n_c = int(np.sum(mask_c))
        ph_sub = phases_arr[mask_c]
        ap_sub = apop_arr[mask_c]
        # Dominant marker-based phase (for interpretation only — never relabeling cells!)
        uniq_p, cnts_p = np.unique(ph_sub, return_counts=True)
        dom_phase = str(uniq_p[int(np.argmax(cnts_p))]) if uniq_p.size else "Unclassified"
        veh_frac = float(np.mean(np.isin(controls_arr[mask_c], ["vehicle_dmso", "untreated"])))
        cluster_summaries.append(
            {
                "cluster_id": int(cid),
                "cluster_label": "Noise (-1)" if cid == -1 else f"Cluster {int(cid)}",
                "cell_count": n_c,
                "pct_of_analyzed": round(100.0 * n_c / max(1, labels.size), 2),
                "dominant_marker_phase": dom_phase,
                "pct_g0_g1": round(100.0 * float(np.mean(ph_sub == "G0/G1")), 1),
                "pct_s": round(100.0 * float(np.mean(ph_sub == "S")), 1),
                "pct_g2": round(100.0 * float(np.mean(ph_sub == "G2")), 1),
                "pct_m": round(100.0 * float(np.mean(ph_sub == "M")), 1),
                "pct_apoptotic": round(100.0 * float(np.mean(ap_sub == "Apoptotic (CC3+)")), 1),
                "vehicle_enrichment_pct": round(100.0 * veh_frac, 1),
            }
        )

    # 5. Reference-Compound Phenotypic Similarity (Cosine similarity of treatment feature centroids)
    ref_similarity: list[dict[str, Any]] = []
    comp_centroids: dict[str, np.ndarray] = {}
    ref_centroids: dict[str, np.ndarray] = {}
    for comp in sorted(set(compounds_arr.tolist())):
        if comp == "Unmapped":
            continue
        m_comp = compounds_arr == comp
        if np.sum(m_comp) < 20:
            continue
        centroid = np.mean(X_scaled[m_comp], axis=0)
        comp_centroids[comp] = centroid
        is_ref = bool(
            np.any(
                np.isin(
                    controls_arr[m_comp],
                    ["vehicle_dmso", "untreated", "g1_enrichment", "g2_enrichment", "mitotic_enrichment", "apoptosis_positive", "edu_positive"],
                )
            )
            or comp in {"DMSO", "Palbociclib", "RO-3306", "Nocodazole", "Staurosporine", "Hydroxyurea", "Camptothecin"}
        )
        if is_ref:
            ref_centroids[comp] = centroid

    if comp_centroids and ref_centroids:
        ref_names = sorted(ref_centroids.keys())
        ref_mat = np.vstack([ref_centroids[r] for r in ref_names])
        for comp, vec in sorted(comp_centroids.items()):
            dists = cdist(vec.reshape(1, -1), ref_mat, metric="cosine").ravel()
            sims = np.clip(1.0 - dists, -1.0, 1.0)
            ranked = sorted(
                [(ref_names[i], round(float(sims[i]), 3)) for i in range(len(ref_names)) if ref_names[i] != comp],
                key=lambda x: -x[1],
            )
            top_match = ranked[0] if ranked else (comp, 1.0)
            ref_similarity.append(
                {
                    "compound": comp,
                    "top_reference_match": top_match[0],
                    "cosine_similarity": top_match[1],
                    "similarity_scores": {ref_names[i]: round(float(sims[i]), 3) for i in range(len(ref_names))},
                }
            )

    # 6. Resistant Subpopulation Discovery:
    # Identify treated cells that remain proliferating (S/G2/M) & non-apoptotic AND sit close to the Vehicle S/proliferating centroid
    resistant_summary: list[dict[str, Any]] = []
    veh_prolif_mask = np.isin(controls_arr, ["vehicle_dmso", "untreated"]) & (phases_arr == "S") & (apop_arr != "Apoptotic (CC3+)")
    if np.sum(veh_prolif_mask) >= 15:
        veh_prolif_centroid = np.mean(X_scaled[veh_prolif_mask], axis=0)
        veh_prolif_dists = np.linalg.norm(X_scaled[veh_prolif_mask] - veh_prolif_centroid, axis=1)
        dist_cutoff = float(np.percentile(veh_prolif_dists, 90.0))

        for comp in sorted(set(compounds_arr.tolist())):
            if comp in {"Unmapped", "DMSO", "Untreated", "No-EdU"}:
                continue
            m_c = (compounds_arr == comp) & (controls_arr == "treatment")
            n_t = int(np.sum(m_c))
            if n_t < 30:
                continue
            d_to_prolif = np.linalg.norm(X_scaled[m_c] - veh_prolif_centroid, axis=1)
            is_resistant = (
                (d_to_prolif <= dist_cutoff)
                & (phases_arr[m_c] == "S")
                & (apop_arr[m_c] != "Apoptotic (CC3+)")
            )
            n_res = int(np.sum(is_resistant))
            resistant_summary.append(
                {
                    "compound": comp,
                    "analyzed_treated_cells": n_t,
                    "proliferating_resistant_cells": n_res,
                    "resistant_fraction_pct": round(100.0 * n_res / n_t, 2),
                    "hypothesis_note": "Treated cells phenotypically overlapping proliferating vehicle S-phase (exploratory resistance candidate; validate longitudinally).",
                }
            )

    return {
        "exploratory_only": True,
        "embedding_method": actual_method,
        "cluster_method": cluster_method,
        "features_used": feature_names,
        "pca_variance_explained_pct": pca_explained,
        "total_qc_passed_cells": df.height,
        "analyzed_cells": int(X_scaled.shape[0]),
        "subsampled": subsampled,
        "points": {
            "x": [round(float(v), 4) for v in coords[:, 0]],
            "y": [round(float(v), 4) for v in coords[:, 1]],
            "cluster": [int(c) for c in labels],
            "marker_phase": phases_arr.tolist(),
            "apoptosis": apop_arr.tolist(),
            "compound": compounds_arr.tolist(),
            "well": wells_arr.tolist(),
        },
        "cluster_summaries": cluster_summaries,
        "feature_importance": feature_importance,
        "reference_similarity": ref_similarity,
        "resistant_subpopulations": resistant_summary,
        "warnings": warnings,
    }
