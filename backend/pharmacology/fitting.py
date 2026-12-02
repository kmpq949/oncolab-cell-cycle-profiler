"""Replicate-aware concentration-response pharmacology engine (3PL / 4PL logistic fitting).

Scientific guardrails enforced:
- Experimental unit is the well / biological replicate — NEVER individual single cells.
- Supports both increasing and decreasing concentration-response models.
- Reports relative EC50/IC50, Emax, max observed effect, Hill slope, trapezoidal AUC,
  95% confidence intervals, R², RMSE, and residuals.
- Refuses to report an absolute IC50/EC50 threshold potency when the observed response
  does not cross the specified threshold.
- Reports GI50 / GR50 ONLY when explicit Time-Zero (T0) measurements are supplied;
  never computes GI50 from endpoint cell counts normalized to DMSO alone.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import t as student_t

from backend.plate_mapping.service import convert_to_uM


def _four_pl(log_c: np.ndarray, bottom: float, top: float, log_ec50: float, hill: float) -> np.ndarray:
    """4-parameter logistic curve parameterized in log10(concentration_uM).

    Positive ``hill`` yields a decreasing curve (top -> bottom as conc rises);
    negative ``hill`` yields an increasing curve (bottom -> top as conc rises).
    """
    z = np.clip((log_c - log_ec50) * hill, -40.0, 40.0)
    return bottom + (top - bottom) / (1.0 + np.power(10.0, z))


def fit_dose_response_series(
    concentrations_uM: np.ndarray,
    responses: np.ndarray,
    model: str = "4pl",
    direction: str = "auto",
    absolute_threshold: float | None = None,
    vehicle_mean: float | None = None,
    t0_mean: float | None = None,
) -> dict[str, Any]:
    """Fit a 4PL or 3PL logistic model to replicate well responses across concentrations."""
    warnings: list[str] = []
    valid = np.isfinite(concentrations_uM) & (concentrations_uM > 0) & np.isfinite(responses)
    c = concentrations_uM[valid]
    y = responses[valid]
    unique_c = np.unique(c)

    if unique_c.size < 4:
        return {
            "fit_succeeded": False,
            "reason": f"At least 4 distinct positive concentrations are required for logistic fitting (found {unique_c.size}).",
            "n_points": int(c.size),
            "n_concentrations": int(unique_c.size),
            "warnings": warnings,
        }

    log_c = np.log10(c)
    y_min_obs = float(np.min(y))
    y_max_obs = float(np.max(y))
    span_obs = y_max_obs - y_min_obs

    # Mean response at lowest vs highest concentration to infer direction
    low_mean = float(np.mean(y[c == unique_c[0]]))
    high_mean = float(np.mean(y[c == unique_c[-1]]))
    inferred_dir = "decreasing" if high_mean <= low_mean else "increasing"
    fit_dir = inferred_dir if direction == "auto" else direction

    if span_obs < 1e-6:
        warnings.append("Observed response is nearly constant across concentrations; potency is not estimable.")

    # Bounds and initial guess
    lc_min, lc_max = float(np.min(log_c)), float(np.max(log_c))
    lc_mid = 0.5 * (lc_min + lc_max)
    pad = max(10.0, 0.25 * max(span_obs, 1.0))

    if fit_dir == "decreasing":
        # top >= bottom, hill > 0
        init_bottom = y_min_obs
        init_top = vehicle_mean if vehicle_mean is not None else y_max_obs
        hill_lo, hill_hi, init_hill = 0.2, 6.0, 1.0
    else:
        # increasing curve: hill < 0 so as conc rises, response goes from bottom -> top
        init_bottom = vehicle_mean if vehicle_mean is not None else y_min_obs
        init_top = y_max_obs
        hill_lo, hill_hi, init_hill = -6.0, -0.2, -1.0

    if model == "3pl":
        # Fix Hill slope magnitude to 1.0
        fixed_hill = 1.0 if fit_dir == "decreasing" else -1.0
        p0 = np.array([init_bottom, init_top, lc_mid], dtype=np.float64)
        lb = np.array([y_min_obs - pad, y_min_obs - pad, lc_min - 2.0], dtype=np.float64)
        ub = np.array([y_max_obs + pad, y_max_obs + pad, lc_max + 2.0], dtype=np.float64)

        def _resid(params: np.ndarray) -> np.ndarray:
            return _four_pl(log_c, params[0], params[1], params[2], fixed_hill) - y

        res = least_squares(_resid, p0, bounds=(lb, ub), method="trf", max_nfev=4000)
        bottom, top, log_ec50 = [float(v) for v in res.x]
        hill = fixed_hill
        k_params = 3
    else:
        p0 = np.array([init_bottom, init_top, lc_mid, init_hill], dtype=np.float64)
        lb = np.array([y_min_obs - pad, y_min_obs - pad, lc_min - 2.0, hill_lo], dtype=np.float64)
        ub = np.array([y_max_obs + pad, y_max_obs + pad, lc_max + 2.0, hill_hi], dtype=np.float64)

        def _resid(params: np.ndarray) -> np.ndarray:
            return _four_pl(log_c, params[0], params[1], params[2], params[3]) - y

        res = least_squares(_resid, p0, bounds=(lb, ub), method="trf", max_nfev=5000)
        bottom, top, log_ec50, hill = [float(v) for v in res.x]
        k_params = 4

    y_pred = _four_pl(log_c, bottom, top, log_ec50, hill)
    residuals = y - y_pred
    ss_res = float(np.sum(residuals ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2)) + 1e-12
    r2 = 1.0 - ss_res / ss_tot
    rmse = math.sqrt(ss_res / max(1, y.size))

    # 95% confidence intervals via Jacobian covariance approximation
    dof = max(1, y.size - k_params)
    s2 = ss_res / dof
    ec50_uM = float(10.0 ** log_ec50)
    ec50_ci_low: float | None = None
    ec50_ci_high: float | None = None
    try:
        jtj = res.jac.T @ res.jac
        cov = np.linalg.pinv(jtj) * s2
        se_log_ec50 = math.sqrt(max(0.0, float(cov[2, 2])))
        t_crit = float(student_t.ppf(0.975, dof))
        if se_log_ec50 < 3.0:
            ec50_ci_low = float(10.0 ** (log_ec50 - t_crit * se_log_ec50))
            ec50_ci_high = float(10.0 ** (log_ec50 + t_crit * se_log_ec50))
    except (ValueError, np.linalg.LinAlgError) as exc:
        warnings.append(f"95% CI covariance estimate unavailable: {exc}")

    # Check if EC50 lies outside tested concentration window
    extrapolated = log_ec50 < lc_min or log_ec50 > lc_max
    if extrapolated:
        warnings.append(
            f"Relative {'IC50' if fit_dir == 'decreasing' else 'EC50'} ({ec50_uM:.4g} µM) lies outside the tested "
            f"concentration range [{10**lc_min:.4g}, {10**lc_max:.4g}] µM — treat potency with caution."
        )

    # Absolute threshold potency (strict guardrail: DO NOT report if threshold not reached)
    abs_potency_uM: float | None = None
    abs_threshold_reached = False
    if absolute_threshold is not None:
        if fit_dir == "decreasing":
            abs_threshold_reached = float(np.min(y)) <= absolute_threshold and float(np.max(y)) >= absolute_threshold
        else:
            abs_threshold_reached = float(np.max(y)) >= absolute_threshold and float(np.min(y)) <= absolute_threshold

        if abs_threshold_reached and abs(top - bottom) > 1e-9:
            ratio = (top - absolute_threshold) / (absolute_threshold - bottom) if abs(absolute_threshold - bottom) > 1e-12 else -1.0
            if ratio > 0:
                log_abs = log_ec50 + math.log10(ratio) / hill
                if lc_min - 0.5 <= log_abs <= lc_max + 0.5:
                    abs_potency_uM = float(10.0 ** log_abs)
        else:
            warnings.append(
                f"Absolute threshold ({absolute_threshold}) was not reached within observed data "
                f"[{y_min_obs:.2f}, {y_max_obs:.2f}]; absolute IC50/EC50 intentionally omitted."
            )

    # Trapezoidal AUC over log10 concentration range using mean response per concentration
    mean_by_c = np.array([float(np.mean(y[c == uc])) for uc in unique_c])
    log_uc = np.log10(unique_c)
    auc = float(np.trapezoid(mean_by_c, log_uc)) if unique_c.size >= 2 else 0.0

    # Smooth fitted curve for plotting
    curve_lc = np.linspace(lc_min - 0.2, lc_max + 0.2, 80)
    curve_y = _four_pl(curve_lc, bottom, top, log_ec50, hill)

    emax_fitted = bottom if fit_dir == "decreasing" else top
    max_obs_effect = high_mean if fit_dir == "increasing" else low_mean - high_mean

    # Genuine Time-Zero (T0) GI50 / Gmax and GR50 / GRmax computation (Hafner et al., Nature Methods 2016)
    # Strictly computed ONLY when t0_mean AND vehicle_mean > t0_mean are supplied!
    gi50_uM: float | None = None
    gmax_val: float | None = None
    gr50_uM: float | None = None
    grmax_val: float | None = None
    if t0_mean is not None and vehicle_mean is not None:
        if t0_mean <= 0 or vehicle_mean <= t0_mean * 1.05:
            gi50_note = (
                f"T0 ({t0_mean:.1f}) and Vehicle ({vehicle_mean:.1f}) provided, but net vehicle growth "
                "was insufficient (Vehicle <= 1.05× T0) to compute reliable GI50/GR50."
            )
            warnings.append(gi50_note)
        else:
            # Compute GI(c) in [-100, 100] and GR(c) in [-1, 1] per well observation
            gi_vals = np.where(
                y >= t0_mean,
                100.0 * (y - t0_mean) / (vehicle_mean - t0_mean),
                100.0 * (y - t0_mean) / t0_mean,
            )
            log2_veh_ratio = math.log2(vehicle_mean / t0_mean)
            gr_vals = np.power(2.0, np.log2(np.maximum(y, 1e-6) / t0_mean) / log2_veh_ratio) - 1.0
            gmax_val = float(np.mean(gi_vals[c == unique_c[-1]]))
            grmax_val = float(np.mean(gr_vals[c == unique_c[-1]]))

            # Fit decreasing 4PL to GI(c) to find GI50 (GI = 50) if crossed
            if float(np.min(gi_vals)) <= 50.0 <= float(np.max(gi_vals)):
                gi_fit = fit_dose_response_series(c, gi_vals, model="4pl", direction="decreasing", absolute_threshold=50.0)
                gi50_uM = gi_fit.get("absolute_potency_uM")
            # Fit decreasing 4PL to GR(c) to find GR50 (GR = 0.5) if crossed
            if float(np.min(gr_vals)) <= 0.5 <= float(np.max(gr_vals)):
                gr_fit = fit_dose_response_series(c, gr_vals, model="4pl", direction="decreasing", absolute_threshold=0.5)
                gr50_uM = gr_fit.get("absolute_potency_uM")

            gi50_note = (
                f"Computed with Time-Zero T0={t0_mean:.1f} & Vehicle={vehicle_mean:.1f} "
                f"(GRmax={grmax_val:.3f}, Gmax={gmax_val:.1f}%)."
            )
    else:
        gi50_note = (
            "GI50/GR50 not computed: requires explicit Time-Zero (T0) baseline measurements "
            "(never computed from endpoint DMSO normalization alone)."
        )

    return {
        "fit_succeeded": bool(res.success),
        "model": model,
        "direction": fit_dir,
        "n_points": int(y.size),
        "n_concentrations": int(unique_c.size),
        "relative_ec50_uM": round(ec50_uM, 6),
        "relative_ec50_nM": round(ec50_uM * 1000.0, 3),
        "ec50_ci95_low_uM": round(ec50_ci_low, 6) if ec50_ci_low is not None else None,
        "ec50_ci95_high_uM": round(ec50_ci_high, 6) if ec50_ci_high is not None else None,
        "ec50_extrapolated": extrapolated,
        "absolute_threshold": absolute_threshold,
        "absolute_threshold_reached": abs_threshold_reached,
        "absolute_potency_uM": round(abs_potency_uM, 6) if abs_potency_uM is not None else None,
        "gi50_uM": round(gi50_uM, 6) if gi50_uM is not None else None,
        "gmax_pct": round(gmax_val, 2) if gmax_val is not None else None,
        "gr50_uM": round(gr50_uM, 6) if gr50_uM is not None else None,
        "grmax": round(grmax_val, 3) if grmax_val is not None else None,
        "bottom": round(bottom, 3),
        "top": round(top, 3),
        "emax_fitted": round(emax_fitted, 3),
        "max_observed_effect": round(max_obs_effect, 3),
        "hill_slope": round(abs(hill), 3),
        "auc_log10": round(auc, 3),
        "r_squared": round(r2, 4),
        "rmse": round(rmse, 4),
        "gi50_status": gi50_note,
        "curve": {
            "concentration_uM": [round(float(10.0 ** lv), 6) for lv in curve_lc],
            "response": [round(float(v), 3) for v in curve_y],
        },
        "observed_points": [
            {
                "concentration_uM": round(float(ci), 6),
                "response": round(float(yi), 3),
                "predicted": round(float(pi), 3),
                "residual": round(float(ri), 3),
            }
            for ci, yi, pi, ri in zip(c, y, y_pred, residuals, strict=False)
        ],
        "warnings": warnings,
    }


def run_pharmacology_analysis(
    well_summaries: list[dict[str, Any]],
    endpoint: str = "pct_s",
    model: str = "4pl",
    direction: str = "auto",
    compounds: list[str] | None = None,
    cell_lines: list[str] | None = None,
    absolute_threshold: float | None = None,
    t0_wells: list[str] | None = None,
    t0_baseline_override: float | None = None,
) -> dict[str, Any]:
    """Fit dose-response curves per (cell_line, compound) using well replicates."""
    # Optional T0 mean (either from on-plate T0 wells or explicit separate T0 plate baseline)
    t0_set = {w.strip().upper() for w in (t0_wells or [])}
    t0_vals = [
        float(w[endpoint])
        for w in well_summaries
        if w["well_id"] in t0_set and w.get(endpoint) is not None
    ]
    t0_mean = (
        float(t0_baseline_override)
        if t0_baseline_override is not None and t0_baseline_override > 0
        else (float(np.mean(t0_vals)) if t0_vals else None)
    )

    # Vehicle means per cell line
    veh_by_line: dict[str, list[float]] = {}
    for w in well_summaries:
        if w.get("control_type") in {"vehicle_dmso", "untreated"} and w.get(endpoint) is not None:
            veh_by_line.setdefault(w.get("cell_line") or "Unspecified", []).append(float(w[endpoint]))

    # Group dose-response wells by (cell_line, compound)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for w in well_summaries:
        comp = (w.get("compound") or "").strip()
        line = (w.get("cell_line") or "Unspecified").strip()
        if not comp or w.get("control_type") in {"vehicle_dmso", "untreated", "background_control", "excluded_well"}:
            continue
        if compounds and comp not in compounds:
            continue
        if cell_lines and line not in cell_lines:
            continue
        conc_uM = convert_to_uM(w.get("concentration"), w.get("concentration_unit", "nM"))
        val = w.get(endpoint)
        if conc_uM is not None and conc_uM > 0 and val is not None:
            grouped.setdefault((line, comp), []).append({"conc_uM": conc_uM, "val": float(val), "well_id": w["well_id"]})

    results: list[dict[str, Any]] = []
    for (line, comp), pts in sorted(grouped.items()):
        c_arr = np.array([p["conc_uM"] for p in pts], dtype=np.float64)
        y_arr = np.array([p["val"] for p in pts], dtype=np.float64)
        v_list = veh_by_line.get(line)
        v_mean = float(np.mean(v_list)) if v_list else None
        fit = fit_dose_response_series(
            concentrations_uM=c_arr,
            responses=y_arr,
            model=model,
            direction=direction,
            absolute_threshold=absolute_threshold,
            vehicle_mean=v_mean,
            t0_mean=t0_mean,
        )
        results.append(
            {
                "cell_line": line,
                "compound": comp,
                "endpoint": endpoint,
                "vehicle_mean": round(v_mean, 3) if v_mean is not None else None,
                **fit,
            }
        )

    return {
        "endpoint": endpoint,
        "model": model,
        "direction": direction,
        "experimental_unit": "well_replicate",
        "t0_provided": t0_mean is not None,
        "fits_count": len(results),
        "fits": results,
    }
