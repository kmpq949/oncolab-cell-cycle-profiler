"""Reference-well DNA-content calibration engine (KDE, peak finding, constrained GMM).

Uses designated reference wells (e.g. DMSO/vehicle or untreated controls) to identify
the model-specific reference G0/G1 DNA peak and normalize it to 1.0.
Never independently normalizes treated wells to their own G1 peak.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.signal import find_peaks
from scipy.stats import gaussian_kde, norm
from sklearn.mixture import GaussianMixture


def calibrate_dna_content(
    dna_reference: np.ndarray,
    manual_g1_peak: float | None = None,
    manual_g2_peak: float | None = None,
    manual_g1_cv: float | None = None,
    n_bins: int = 160,
    reference_wells: list[str] | None = None,
) -> dict[str, Any]:
    """Fit DNA-content distribution on reference cells and return calibration + histogram curves."""
    valid = dna_reference[np.isfinite(dna_reference) & (dna_reference > 0)]
    warnings: list[str] = []

    if valid.size < 30:
        raise ValueError(
            f"Insufficient valid reference cells ({valid.size}) for DNA-content calibration (minimum 30 required)."
        )

    # Trim extreme >99.7 percentile outliers only for peak fitting (full data retained for classification)
    p01, p995 = np.percentile(valid, [0.3, 99.5])
    fit_vals = valid[(valid >= max(1e-9, p01)) & (valid <= p995)]
    if fit_vals.size < 30:
        fit_vals = valid

    # Subsample strictly for KDE/GMM speed if > 60,000 reference cells (deterministic seed)
    rng = np.random.default_rng(42)
    fit_sample = (
        rng.choice(fit_vals, size=60_000, replace=False) if fit_vals.size > 60_000 else fit_vals
    )

    # Log-transformed DNA is naturally additive: G2/G1 ratio ≈ 2.0 => log2(G2) - log2(G1) ≈ 1.0
    log_vals = np.log2(fit_sample)

    # 1. KDE + robust peak detection on log2 DNA
    grid_log = np.linspace(float(np.percentile(log_vals, 0.5)), float(np.percentile(log_vals, 99.5)), 400)
    kde = gaussian_kde(log_vals, bw_method="scott")
    kde_density = kde(grid_log)

    peaks_idx, props = find_peaks(
        kde_density,
        prominence=float(np.max(kde_density)) * 0.04,
        distance=18,
    )
    kde_peaks_raw = sorted(
        [(float(2.0 ** grid_log[i]), float(kde_density[i])) for i in peaks_idx],
        key=lambda x: -x[1],
    )

    # 2. Fit 1-component, 2-component, and 3-component (G1 + S bridge + G2/M) GMM on log2 DNA
    X = log_vals.reshape(-1, 1)
    gmm1 = GaussianMixture(n_components=1, random_state=42, n_init=3)
    gmm1.fit(X)
    bic1 = float(gmm1.bic(X))

    gmm2 = GaussianMixture(n_components=2, random_state=42, n_init=5)
    gmm2.fit(X)
    bic2 = float(gmm2.bic(X))

    gmm3 = GaussianMixture(n_components=3, random_state=42, n_init=5)
    gmm3.fit(X)
    bic3 = float(gmm3.bic(X))

    means2 = gmm2.means_.ravel()
    stds2 = np.sqrt(gmm2.covariances_.ravel())
    weights2 = gmm2.weights_.ravel()
    order2 = np.argsort(means2)
    m1_log, m2_log = float(means2[order2[0]]), float(means2[order2[1]])
    s1_log, s2_log = float(stds2[order2[0]]), float(stds2[order2[1]])
    w1, w2 = float(weights2[order2[0]]), float(weights2[order2[1]])

    # Refine G1 and G2 peaks using KDE modes (unaffected by broad S-phase plateau between 1.0 and 2.0)
    primary_kde_g1 = kde_peaks_raw[0][0] if kde_peaks_raw else float(2.0 ** m1_log)
    # Check if KDE resolved a G2 peak near 1.75x - 2.25x of G1
    kde_g2_candidates = [
        (pk, dens)
        for pk, dens in kde_peaks_raw
        if 1.75 * primary_kde_g1 <= pk <= 2.25 * primary_kde_g1
    ]

    # Also inspect 3-component GMM (lower = G1, middle = S, upper = G2/M)
    means3 = gmm3.means_.ravel()
    stds3 = np.sqrt(gmm3.covariances_.ravel())
    weights3 = gmm3.weights_.ravel()
    order3 = np.argsort(means3)
    g1_gmm3 = float(2.0 ** means3[order3[0]])
    g2_gmm3 = float(2.0 ** means3[order3[2]])
    ratio3 = g2_gmm3 / max(g1_gmm3, 1e-9)

    if kde_g2_candidates:
        g1_est = primary_kde_g1
        g2_est = kde_g2_candidates[0][0]
        # Estimate peak widths from nearest GMM components
        s1_est = float(stds3[order3[0]]) if 1.75 <= ratio3 <= 2.25 else s1_log
        s2_est = float(stds3[order3[2]]) if 1.75 <= ratio3 <= 2.25 else s2_log
        w1 = float(weights3[order3[0]]) if 1.75 <= ratio3 <= 2.25 else w1
        w2 = float(weights3[order3[2]]) if 1.75 <= ratio3 <= 2.25 else w2
    elif bic3 < bic2 and 1.75 <= ratio3 <= 2.25 and float(weights3[order3[0]]) >= 0.08 and float(weights3[order3[2]]) >= 0.04:
        g1_est = g1_gmm3
        g2_est = g2_gmm3
        s1_est = float(stds3[order3[0]])
        s2_est = float(stds3[order3[2]])
        w1 = float(weights3[order3[0]])
        w2 = float(weights3[order3[2]])
    else:
        g1_est = float(2.0 ** m1_log)
        g2_est = float(2.0 ** m2_log)
        s1_est = s1_log
        s2_est = s2_log

    g2_g1_ratio = g2_est / max(g1_est, 1e-9)
    two_peak_supported = (
        (min(bic2, bic3) < bic1 - 10.0)
        and (1.65 <= g2_g1_ratio <= 2.35)
        and (w1 >= 0.08)
        and (w2 >= 0.04)
        and (len(kde_peaks_raw) >= 2 or bic2 < bic1 - 40.0)
    )

    # Choose automated G1 & G2 estimates
    if two_peak_supported:
        auto_g1 = g1_est
        auto_g2 = g2_est
        auto_g1_cv = float(np.clip(np.log(2.0) * s1_est, 0.04, 0.25))
        auto_g2_cv = float(np.clip(np.log(2.0) * s2_est, 0.04, 0.25))
        model_status = "two_peak_resolved"
    else:
        # Do not force a two-peak model when control data does not support it
        if kde_peaks_raw:
            auto_g1 = kde_peaks_raw[0][0]
        else:
            auto_g1 = float(np.median(fit_vals))
        auto_g2 = auto_g1 * 2.0
        # Estimate robust sigma around G1
        mad = float(np.median(np.abs(log_vals - np.log2(auto_g1)))) * 1.4826
        auto_g1_cv = max(0.05, min(0.25, float(np.log(2.0) * mad)))
        auto_g2_cv = auto_g1_cv
        model_status = "unimodal_or_unresolved"
        warnings.append(
            f"Two-peak G1/G2 model was not conclusively supported by reference wells "
            f"(estimated G2/G1 ratio={g2_g1_ratio:.2f}, ΔBIC={bic1 - min(bic2, bic3):.1f}). "
            "Normalized G1 to primary density peak and set G2 reference to 2.0× G1; manual review recommended."
        )

    # Check peak separation & aneuploidy/broad CV flags
    if auto_g1_cv > 0.16:
        warnings.append(
            f"Broad reference G1 peak detected (estimated CV={auto_g1_cv * 100:.1f}%). "
            "This may indicate aneuploid heterogeneity, uneven illumination, or suboptimal DAPI segmentation."
        )
    if len(kde_peaks_raw) >= 3:
        warnings.append(
            f"Multiple ({len(kde_peaks_raw)}) DNA density peaks detected in reference population; "
            "check for polyploid or aneuploid subpopulations."
        )

    g1_peak = float(manual_g1_peak) if manual_g1_peak is not None and manual_g1_peak > 0 else auto_g1
    g2_peak = float(manual_g2_peak) if manual_g2_peak is not None and manual_g2_peak > 0 else auto_g2
    g1_cv = float(manual_g1_cv) if manual_g1_cv is not None and manual_g1_cv > 0 else auto_g1_cv
    final_ratio = g2_peak / max(g1_peak, 1e-9)

    # Compute goodness-of-fit R² on normalized DNA histogram
    dna_norm_ref = valid / g1_peak
    hist_min = 0.0
    hist_max = float(min(5.0, max(3.2, np.percentile(dna_norm_ref, 99.6))))
    counts, edges = np.histogram(dna_norm_ref, bins=n_bins, range=(hist_min, hist_max))
    centers = 0.5 * (edges[:-1] + edges[1:])
    bin_w = float(edges[1] - edges[0])
    density_obs = counts / max(1, dna_norm_ref.size * bin_w)

    # Smooth KDE on normalized DNA
    norm_sample = fit_sample / g1_peak
    norm_sample_clip = norm_sample[(norm_sample >= hist_min) & (norm_sample <= hist_max)]
    if norm_sample_clip.size > 10:
        kde_norm = gaussian_kde(norm_sample_clip, bw_method="scott")(centers)
    else:
        kde_norm = density_obs

    # GMM component curves projected to normalized DNA space
    s1_lin = max(0.03, g1_cv)
    s2_lin = max(0.05, auto_g2_cv * final_ratio)
    comp_g1 = w1 * norm.pdf(centers, loc=1.0, scale=s1_lin) if two_peak_supported else 0.7 * norm.pdf(centers, loc=1.0, scale=s1_lin)
    comp_g2 = w2 * norm.pdf(centers, loc=final_ratio, scale=s2_lin) if two_peak_supported else 0.2 * norm.pdf(centers, loc=final_ratio, scale=s2_lin)
    comp_total = comp_g1 + comp_g2

    ss_res = float(np.sum((density_obs - comp_total) ** 2))
    ss_tot = float(np.sum((density_obs - np.mean(density_obs)) ** 2)) + 1e-12
    r2_fit = max(0.0, 1.0 - ss_res / ss_tot)

    # Raw DAPI histogram for comparison
    raw_lo, raw_hi = float(np.percentile(valid, 0.2)), float(np.percentile(valid, 99.5))
    raw_counts, raw_edges = np.histogram(valid, bins=n_bins, range=(raw_lo, raw_hi))
    raw_centers = 0.5 * (raw_edges[:-1] + raw_edges[1:])

    return {
        "reference_wells": reference_wells or [],
        "reference_cell_count": int(valid.size),
        "g1_peak_raw": round(g1_peak, 4),
        "g2_peak_raw": round(g2_peak, 4),
        "g1_peak_auto": round(auto_g1, 4),
        "g2_peak_auto": round(auto_g2, 4),
        "g2_to_g1_ratio": round(final_ratio, 4),
        "g1_cv_pct": round(g1_cv * 100.0, 2),
        "g2_cv_pct": round(auto_g2_cv * 100.0, 2),
        "manual_override": manual_g1_peak is not None or manual_g2_peak is not None,
        "model_status": model_status,
        "two_peak_supported": two_peak_supported,
        "diagnostics": {
            "bic_1comp": round(bic1, 2),
            "bic_2comp": round(bic2, 2),
            "delta_bic": round(bic1 - bic2, 2),
            "histogram_r2": round(r2_fit, 4),
            "kde_peaks_raw": [round(p[0], 2) for p in kde_peaks_raw[:5]],
        },
        "suggested_dna_boundaries": {
            "sub_g1_max": round(max(0.45, 1.0 - 3.2 * g1_cv), 3),
            "g1_min": round(max(0.55, 1.0 - 2.6 * g1_cv), 3),
            "g1_max": round(min(1.40, 1.0 + 2.6 * g1_cv), 3),
            "g2_min": round(max(1.55, final_ratio - 2.6 * auto_g2_cv * final_ratio), 3),
            "g2_max": round(min(2.55, final_ratio + 2.6 * auto_g2_cv * final_ratio), 3),
            "polyploid_min": round(min(2.65, final_ratio + 3.0 * auto_g2_cv * final_ratio), 3),
        },
        "histogram_norm": {
            "x": [round(float(v), 4) for v in centers],
            "counts": [int(c) for c in counts],
            "density": [round(float(v), 5) for v in density_obs],
            "kde": [round(float(v), 5) for v in kde_norm],
            "gmm_g1": [round(float(v), 5) for v in comp_g1],
            "gmm_g2": [round(float(v), 5) for v in comp_g2],
        },
        "histogram_raw": {
            "x": [round(float(v), 2) for v in raw_centers],
            "counts": [int(c) for c in raw_counts],
        },
        "warnings": warnings,
    }
