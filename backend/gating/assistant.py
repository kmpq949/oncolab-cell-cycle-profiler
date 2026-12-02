"""Transparent, interpretable AI-assisted gating & quality advisor.

Runs 100% locally with zero external AI calls. Generates suggestions for DNA peaks,
marker thresholds, control quality audits, overlapping gate detection, and abnormal
population warnings. Never silently modifies confirmed user gates.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from backend.core.models import ClassificationConfig


def generate_gate_quality_report(
    dna_calibration: dict[str, Any],
    threshold_estimates: dict[str, dict[str, Any]],
    classification_config: ClassificationConfig,
    classification_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a transparent, interpretable Gate Quality Report & actionable suggestions."""
    checks: list[dict[str, Any]] = []
    suggestions: list[dict[str, Any]] = []
    score = 100

    # 1. Reference control sample size & G1/G2 calibration audit
    ref_n = int(dna_calibration.get("reference_cell_count", 0))
    if ref_n < 200:
        score -= 20
        checks.append(
            {
                "category": "Reference Controls",
                "status": "warning",
                "message": f"Low reference control cell count ({ref_n} cells). Recommend >= 500 pooled control cells for stable DNA peak calibration.",
            }
        )
    else:
        checks.append(
            {
                "category": "Reference Controls",
                "status": "pass",
                "message": f"Reference DNA calibration used {ref_n:,} eligible cells.",
            }
        )

    g1_cv = float(dna_calibration.get("g1_cv_pct", 0.0))
    ratio = float(dna_calibration.get("g2_to_g1_ratio", 2.0))
    two_peak = bool(dna_calibration.get("two_peak_supported", False))
    if not two_peak:
        score -= 15
        checks.append(
            {
                "category": "DNA Calibration",
                "status": "warning",
                "message": "Reference wells did not cleanly resolve a two-peak G1/G2 distribution. Inspect DNA histogram and verify reference wells are proliferating vehicle controls.",
            }
        )
    elif g1_cv > 15.0:
        score -= 10
        checks.append(
            {
                "category": "DNA Calibration",
                "status": "warning",
                "message": f"Elevated G1 peak CV ({g1_cv:.1f}% > 15%). Check DAPI illumination uniformity, nuclear segmentation, or model aneuploidy.",
            }
        )
    else:
        checks.append(
            {
                "category": "DNA Calibration",
                "status": "pass",
                "message": f"Well-resolved G1/G2 DNA distribution (G2/G1 ratio={ratio:.2f}, G1 CV={g1_cv:.1f}%).",
            }
        )

    # 2. Gate overlap detection
    overlaps: list[str] = []
    if classification_config.sub_g1_max > classification_config.g1_min:
        overlaps.append(
            f"Sub-G1 max ({classification_config.sub_g1_max}) overlaps G1 min ({classification_config.g1_min})."
        )
    if classification_config.g1_max > classification_config.g2_min:
        overlaps.append(
            f"G1 max ({classification_config.g1_max}) overlaps G2 min ({classification_config.g2_min})."
        )
    if classification_config.g2_max > classification_config.polyploid_min:
        overlaps.append(
            f"G2 max ({classification_config.g2_max}) overlaps Polyploid min ({classification_config.polyploid_min})."
        )
    if overlaps:
        score -= 15
        for ov in overlaps:
            checks.append({"category": "Gate Geometry", "status": "error", "message": ov})
        suggestions.append(
            {
                "target": "classification_config",
                "action": "Apply calibration-derived non-overlapping DNA boundaries",
                "proposed_values": dna_calibration.get("suggested_dna_boundaries", {}),
                "requires_user_confirmation": True,
            }
        )
    else:
        checks.append(
            {
                "category": "Gate Geometry",
                "status": "pass",
                "message": "DNA-content gate intervals (Sub-G1, G1, G2, Polyploid) are mutually non-overlapping.",
            }
        )

    # 3. Marker threshold separability audit
    for marker, est in threshold_estimates.items():
        rec_method = est.get("recommended_method", "gmm")
        cand = est.get("candidates", {}).get(rec_method, {})
        gmm_cand = est.get("candidates", {}).get("gmm", {})
        ashman = (gmm_cand.get("gmm_info") or {}).get("ashman_d")
        if ashman is not None and ashman < 1.8:
            score -= 8
            checks.append(
                {
                    "category": f"Marker ({marker.upper()})",
                    "status": "warning",
                    "message": f"{marker.upper()} shows weak bimodal separation (Ashman's D={ashman:.2f}). Confirm threshold visually against reference controls.",
                }
            )
        else:
            checks.append(
                {
                    "category": f"Marker ({marker.upper()})",
                    "status": "pass",
                    "message": f"{marker.upper()} threshold ({cand.get('threshold_transformed')}) via '{rec_method}' shows clear separation.",
                }
            )
        suggestions.append(
            {
                "target": f"threshold_{marker}",
                "action": f"Suggested {marker.upper()} threshold ({rec_method})",
                "proposed_values": {
                    "method": rec_method,
                    "threshold_transformed": cand.get("threshold_transformed"),
                    "threshold_raw": cand.get("threshold_raw"),
                },
                "requires_user_confirmation": True,
            }
        )

    # 4. Population & anomaly audit (if classification summary available)
    if classification_summary:
        pcts = classification_summary.get("percentages", {})
        amb_pct = float(pcts.get("Ambiguous", 0.0)) + float(pcts.get("Unclassified", 0.0)) + float(pcts.get("Marker_Conflict", 0.0))
        poly_pct = float(pcts.get("Polyploid", 0.0))
        inter_pct = float(pcts.get("Intermediate_DNA_EdU_Neg", 0.0))
        if amb_pct > 10.0:
            score -= 10
            checks.append(
                {
                    "category": "Classification Quality",
                    "status": "warning",
                    "message": f"Elevated ambiguous/conflicting population ({amb_pct:.1f}%). Inspect marker thresholds and nuclear segmentation.",
                }
            )
        if poly_pct > 5.0:
            checks.append(
                {
                    "category": "Biological Phenotype Alert",
                    "status": "info",
                    "message": f"Notable polyploid (>4C) population detected ({poly_pct:.1f}%). Verify whether this reflects drug-induced endoreduplication/mitotic slippage or nuclear doublets.",
                }
            )
        if inter_pct > 8.0:
            checks.append(
                {
                    "category": "Biological Phenotype Alert",
                    "status": "info",
                    "message": f"Substantial Intermediate DNA / EdU-negative population ({inter_pct:.1f}%). May indicate replication stress, slow S-phase, or weak EdU incorporation.",
                }
            )

    score = int(np.clip(score, 0, 100))
    return {
        "quality_score": score,
        "advisory_only": True,
        "notice": "All recommendations are advisory statistical diagnostics; confirmed user gates are never modified automatically.",
        "checks": checks,
        "suggestions": suggestions,
    }
