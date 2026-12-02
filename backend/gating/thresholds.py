"""Marker positivity thresholding engine for EdU, Phospho-H3, and Cleaved Caspase-3.

Supports consistent intensity transformations (linear, log10, arcsinh) and six
thresholding methods:
  1. manual
  2. neg_control_percentile
  3. mad (median + k * 1.4826 * MAD)
  4. otsu (with bimodality check)
  5. gmm (2-component Gaussian mixture posterior crossover)
  6. supervised_controls (optimal Youden's J / balanced accuracy on negative & positive controls)
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.mixture import GaussianMixture


def transform_intensity(
    values: np.ndarray,
    transform: str = "arcsinh",
    cofactor: float = 150.0,
) -> np.ndarray:
    """Apply consistent fluorescence intensity transform."""
    arr = np.asarray(values, dtype=np.float64)
    if transform == "linear":
        return arr
    if transform == "arcsinh":
        cf = max(1e-6, float(cofactor))
        return np.arcsinh(arr / cf)
    if transform == "log10":
        # Safe log10 only for positive values; clamp non-positive to NaN with warning handled upstream
        out = np.full_like(arr, np.nan, dtype=np.float64)
        pos = np.isfinite(arr) & (arr > 0)
        out[pos] = np.log10(arr[pos])
        return out
    raise ValueError(f"Unsupported intensity transform: {transform}")


def inverse_transform_scalar(
    val: float,
    transform: str = "arcsinh",
    cofactor: float = 150.0,
) -> float:
    """Invert scalar threshold back to raw intensity units."""
    if transform == "linear":
        return float(val)
    if transform == "arcsinh":
        return float(math.sinh(val) * max(1e-6, float(cofactor)))
    if transform == "log10":
        return float(10.0 ** val)
    return float(val)


def _otsu_threshold(values: np.ndarray, n_bins: int = 128) -> tuple[float, float]:
    """Compute Otsu threshold and between-class variance ratio (eta = separability 0..1)."""
    counts, edges = np.histogram(values, bins=n_bins)
    centers = 0.5 * (edges[:-1] + edges[1:])
    probs = counts.astype(np.float64) / max(1, counts.sum())
    omega = np.cumsum(probs)
    mu = np.cumsum(probs * centers)
    mu_t = mu[-1]
    denom = omega * (1.0 - omega)
    valid = denom > 1e-12
    sigma_b2 = np.zeros_like(denom)
    sigma_b2[valid] = ((mu_t * omega[valid] - mu[valid]) ** 2) / denom[valid]
    best_idx = int(np.argmax(sigma_b2))
    total_var = float(np.sum(((centers - mu_t) ** 2) * probs)) + 1e-12
    separability = float(sigma_b2[best_idx] / total_var)
    return float(centers[best_idx]), separability


def _gmm_threshold(values: np.ndarray) -> tuple[float, dict[str, Any]]:
    """Fit 2-component GMM and locate posterior crossover between lower (neg) and upper (pos) modes."""
    rng = np.random.default_rng(42)
    sample = rng.choice(values, size=40_000, replace=False) if values.size > 40_000 else values
    X = sample.reshape(-1, 1)
    gmm = GaussianMixture(n_components=2, random_state=42, n_init=4)
    gmm.fit(X)
    means = gmm.means_.ravel()
    stds = np.sqrt(gmm.covariances_.ravel())
    weights = gmm.weights_.ravel()
    order = np.argsort(means)
    m0, m1 = float(means[order[0]]), float(means[order[1]])
    s0, s1 = float(stds[order[0]]), float(stds[order[1]])
    w0, w1 = float(weights[order[0]]), float(weights[order[1]])

    # Evaluate posterior probability along dense grid between m0 and m1
    grid = np.linspace(m0, m1, 500).reshape(-1, 1)
    probs = gmm.predict_proba(grid)[:, order[1]]
    idx = int(np.argmin(np.abs(probs - 0.5)))
    thresh = float(grid[idx, 0])
    ashman_d = abs(m1 - m0) / max(1e-6, math.sqrt(0.5 * (s0 ** 2 + s1 ** 2)))
    return thresh, {
        "neg_mean": round(m0, 4),
        "pos_mean": round(m1, 4),
        "neg_std": round(s0, 4),
        "pos_std": round(s1, 4),
        "neg_weight": round(w0, 4),
        "pos_weight": round(w1, 4),
        "ashman_d": round(ashman_d, 3),
        "bimodal_well_separated": ashman_d >= 2.0,
    }


def estimate_marker_thresholds(
    all_values: np.ndarray,
    marker: str,
    transform: str = "arcsinh",
    cofactor: float = 150.0,
    negative_values: np.ndarray | None = None,
    positive_values: np.ndarray | None = None,
    percentile: float = 99.0,
    mad_k: float = 4.0,
    n_bins: int = 120,
) -> dict[str, Any]:
    """Compute and compare all candidate thresholding methods for a fluorescence marker."""
    warnings: list[str] = []
    t_all = transform_intensity(all_values, transform=transform, cofactor=cofactor)
    t_all = t_all[np.isfinite(t_all)]
    if t_all.size < 20:
        raise ValueError(f"Insufficient valid fluorescence measurements ({t_all.size}) for marker '{marker}'.")

    if transform == "log10":
        n_nonpos = int(np.sum(np.isfinite(all_values) & (all_values <= 0)))
        if n_nonpos > 0:
            warnings.append(
                f"{n_nonpos:,} cells had <= 0 raw intensity and cannot be log10-transformed; "
                "arcsinh transformation is recommended for fluorescence data near zero."
            )

    t_neg = None
    if negative_values is not None and negative_values.size >= 15:
        t_neg = transform_intensity(negative_values, transform=transform, cofactor=cofactor)
        t_neg = t_neg[np.isfinite(t_neg)]
        if t_neg.size < 15:
            t_neg = None

    t_pos = None
    if positive_values is not None and positive_values.size >= 15:
        t_pos = transform_intensity(positive_values, transform=transform, cofactor=cofactor)
        t_pos = t_pos[np.isfinite(t_pos)]
        if t_pos.size < 15:
            t_pos = None

    candidates: dict[str, dict[str, Any]] = {}

    def _eval_candidate(method_name: str, thr: float, note: str = "", extra: dict[str, Any] | None = None) -> None:
        all_pct = float(100.0 * np.mean(t_all >= thr))
        neg_pct = float(100.0 * np.mean(t_neg >= thr)) if t_neg is not None else None
        pos_pct = float(100.0 * np.mean(t_pos >= thr)) if t_pos is not None else None
        candidates[method_name] = {
            "method": method_name,
            "threshold_transformed": round(float(thr), 5),
            "threshold_raw": round(inverse_transform_scalar(thr, transform, cofactor), 3),
            "all_positive_pct": round(all_pct, 2),
            "neg_control_positive_pct": round(neg_pct, 2) if neg_pct is not None else None,
            "pos_control_positive_pct": round(pos_pct, 2) if pos_pct is not None else None,
            "note": note,
            **(extra or {}),
        }

    # 1. Negative-control percentile (uses negative controls if provided, else lower half baseline)
    base_neg = t_neg if t_neg is not None else t_all[t_all <= np.percentile(t_all, 75.0)]
    p_thr = float(np.percentile(base_neg, max(50.0, min(99.9, percentile))))
    _eval_candidate(
        "neg_control_percentile",
        p_thr,
        note=(
            f"P{percentile:.1f} of designated negative-control wells (n={base_neg.size:,})"
            if t_neg is not None
            else f"P{percentile:.1f} of lower baseline distribution (no dedicated negative control wells provided)"
        ),
    )

    # 2. MAD (median + k * 1.4826 * MAD)
    med = float(np.median(base_neg))
    mad = float(np.median(np.abs(base_neg - med))) * 1.4826
    if mad < 1e-6:
        mad = float(np.std(base_neg))
    mad_thr = med + mad_k * max(mad, 1e-6)
    _eval_candidate(
        "mad",
        mad_thr,
        note=f"Median ({med:.3f}) + {mad_k:.1f} × MAD ({mad:.3f})",
    )

    # 3. Otsu thresholding
    otsu_thr, otsu_sep = _otsu_threshold(t_all, n_bins=n_bins)
    otsu_note = f"Otsu between-class separability η={otsu_sep:.3f}"
    if otsu_sep < 0.55:
        otsu_note += " (weak bimodality — review carefully)"
    _eval_candidate("otsu", otsu_thr, note=otsu_note, extra={"separability": round(otsu_sep, 4)})

    # 4. 2-Component GMM
    gmm_thr, gmm_info = _gmm_threshold(t_all)
    gmm_note = f"2-component GMM crossover (Ashman's D={gmm_info['ashman_d']:.2f})"
    if not gmm_info["bimodal_well_separated"]:
        gmm_note += " (overlapping components)"
    _eval_candidate("gmm", gmm_thr, note=gmm_note, extra={"gmm_info": gmm_info})

    # 5. Supervised calibration using negative + positive controls (Youden's J maximization)
    if t_neg is not None and t_pos is not None:
        lo = min(float(np.percentile(t_neg, 5)), float(np.percentile(t_pos, 5)))
        hi = max(float(np.percentile(t_neg, 99)), float(np.percentile(t_pos, 99)))
        grid = np.linspace(lo, hi, 300)
        # Vectorized TPR (positive control) and FPR (negative control)
        # Subsample to 20k each for fast exact grid search
        rng = np.random.default_rng(42)
        ns = rng.choice(t_neg, min(20_000, t_neg.size), replace=False)
        ps = rng.choice(t_pos, min(20_000, t_pos.size), replace=False)
        best_j = -2.0
        best_t = gmm_thr
        for g in grid:
            tpr = float(np.mean(ps >= g))
            fpr = float(np.mean(ns >= g))
            j = tpr - fpr
            if j > best_j:
                best_j = j
                best_t = float(g)
        _eval_candidate(
            "supervised_controls",
            best_t,
            note=f"Supervised control optimization (Youden's J={best_j:.3f})",
            extra={"youden_j": round(best_j, 4)},
        )

    # Recommend best scientifically grounded method
    if "supervised_controls" in candidates and candidates["supervised_controls"].get("youden_j", 0) >= 0.35:
        recommended = "supervised_controls"
    elif gmm_info["bimodal_well_separated"]:
        recommended = "gmm"
    elif t_neg is not None:
        recommended = "mad" if marker in {"ph3", "cc3"} else "neg_control_percentile"
    elif otsu_sep >= 0.60:
        recommended = "otsu"
    else:
        recommended = "mad"
        warnings.append(
            f"Marker '{marker}' distribution shows weak bimodality (Ashman's D={gmm_info['ashman_d']:.2f}). "
            "Confirm threshold manually or provide dedicated positive/negative reference control wells."
        )

    # Build histogram for visual comparison across all, negative, and positive pools
    h_lo, h_hi = float(np.percentile(t_all, 0.2)), float(np.percentile(t_all, 99.8))
    if h_hi <= h_lo:
        h_hi = h_lo + 1.0
    all_cnt, edges = np.histogram(t_all, bins=n_bins, range=(h_lo, h_hi))
    centers = 0.5 * (edges[:-1] + edges[1:])
    neg_cnt = np.histogram(t_neg, bins=edges)[0] if t_neg is not None else None
    pos_cnt = np.histogram(t_pos, bins=edges)[0] if t_pos is not None else None

    return {
        "marker": marker,
        "transform": transform,
        "cofactor": cofactor,
        "recommended_method": recommended,
        "recommended_threshold": candidates[recommended]["threshold_transformed"],
        "candidates": candidates,
        "histogram": {
            "x": [round(float(v), 4) for v in centers],
            "all_counts": [int(c) for c in all_cnt],
            "neg_counts": [int(c) for c in neg_cnt] if neg_cnt is not None else None,
            "pos_counts": [int(c) for c in pos_cnt] if pos_cnt is not None else None,
        },
        "warnings": warnings,
    }
