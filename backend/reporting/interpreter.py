"""Read-only scientific interpretation assistant with optional enterprise AI adapter hook.

Scientific & security guardrails (Section 24):
- External AI integration is DISABLED by default (`ONCOLAB_EXTERNAL_AI_ENABLED=false`).
- Never transmits confidential experimental data to unauthorized external AI services.
- Strictly read-only: NEVER modifies measurements, alters gates, excludes cells, or changes results.
- Strictly separates quantitative observations from tentative biological interpretations and
  recommends orthogonal mechanistic validation.
"""

from __future__ import annotations

import os
from typing import Any

from backend.classification.engine import SCIENTIFIC_LIMITATIONS


def get_ai_policy_status() -> dict[str, Any]:
    """Return current local vs enterprise AI adapter configuration status."""
    external_enabled = os.environ.get("ONCOLAB_EXTERNAL_AI_ENABLED", "false").strip().lower() == "true"
    endpoint = os.environ.get("ONCOLAB_ENTERPRISE_AI_ENDPOINT", "").strip()
    return {
        "external_ai_enabled": external_enabled and bool(endpoint),
        "external_ai_default": False,
        "enterprise_endpoint_configured": bool(endpoint),
        "mode": "enterprise_approved_adapter" if (external_enabled and endpoint) else "local_deterministic_only",
        "read_only_enforced": True,
        "privacy_notice": (
            "External AI services are disabled by default. All structured scientific summaries are generated "
            "100% locally without transmitting any experimental data off this machine."
        ),
    }


def generate_structured_interpretation(
    run_record: dict[str, Any],
    summary_payload: dict[str, Any],
    pharmacology_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a structured, read-only scientific brief separating observations from hypotheses."""
    policy = get_ai_policy_status()
    qc = run_record.get("qc_summary") or {}
    dna = run_record.get("dna_calibration") or {}
    treatments = summary_payload.get("treatment_summaries") or []
    veh_base = summary_payload.get("vehicle_baseline") or {}
    findings = summary_payload.get("structured_findings") or []

    # Summarize assay quality observations
    qc_observations = [
        f"Total segmented objects: {qc.get('total_cells', 0):,}; QC-passed cells: {qc.get('qc_passed_cells', 0):,} ({qc.get('qc_pass_rate_pct', 0)}%).",
        f"Reference G0/G1 DNA peak calibrated at {dna.get('g1_peak_raw', 'N/A')} with G2/G1 ratio = {dna.get('g2_to_g1_ratio', 'N/A')} (model status: {dna.get('model_status', 'unknown')}).",
        f"Percentages reported using explicit denominator: {summary_payload.get('denominator_label', 'QC-passed cells')}.",
    ]
    if (qc.get("edge_effect") or {}).get("potential_edge_effect"):
        qc_observations.append(
            f"Potential plate edge effect flagged (edge-to-interior cell ratio = {qc['edge_effect']['edge_to_interior_cell_ratio']})."
        )

    # Categorize treatment phenotype observations
    phenotypic_cards: list[dict[str, Any]] = []
    for f in findings:
        obs = f["observation"]
        interp = f["tentative_interpretation"]
        followups: list[str] = []
        low_o = obs.lower()
        if "g0/g1 increased" in low_o:
            followups.append("Confirm Rb phosphorylation (pRb) / Ki67 status to distinguish G1 arrest from G0 quiescence.")
        if "g2 fraction increased" in low_o:
            followups.append("Evaluate Cyclin B1 / p-CDK1 (Tyr15) or DNA damage markers (γ-H2AX / p-CHK1) to distinguish G2 arrest from replication stress.")
        if "mitotic" in low_o:
            followups.append("Inspect mitotic nuclear morphology / spindle organization to distinguish prometaphase arrest from mitotic slippage.")
        if "caspase-3" in low_o:
            followups.append("Consider live-cell Annexin V / membrane-permeability kinetic assays to capture caspase-independent death and kinetics.")
        if "polyploid" in low_o:
            followups.append("Verify single-cell nuclear images to confirm true >4C endoreduplication/multinucleation vs segmented doublets.")
        phenotypic_cards.append(
            {
                "treatment": f["treatment"],
                "cell_line": f["cell_line"],
                "observed_metrics": obs,
                "tentative_biological_interpretation": interp,
                "suggested_orthogonal_followups": followups,
            }
        )

    # Pharmacology highlights (if provided)
    pharm_observations: list[str] = []
    for fit in (pharmacology_payload or {}).get("fits", []):
        if fit.get("fit_succeeded"):
            pharm_observations.append(
                f"{fit['compound']} ({fit['cell_line']}) on {fit['endpoint']}: "
                f"relative {'IC50' if fit['direction'] == 'decreasing' else 'EC50'} = {fit['relative_ec50_nM']:.1f} nM "
                f"(Hill={fit['hill_slope']}, R²={fit['r_squared']})."
            )

    # Heterogeneity check (elevated SD across replicate wells within a treatment)
    heterogeneous_conditions = [
        f"{t['compound']} ({t['concentration']} {t['concentration_unit']}): S-phase SD = ±{t['sd_pct_s']} pp across {t['n_wells']} wells"
        for t in treatments
        if t.get("n_wells", 0) >= 2 and float(t.get("sd_pct_s", 0.0)) >= 8.0
    ]

    return {
        "policy": policy,
        "read_only_guarantee": "This assistant cannot modify measurements, alter gates, exclude data, or change classification results.",
        "run_id": run_record.get("id"),
        "run_name": run_record.get("name"),
        "vehicle_baseline": veh_base,
        "assay_quality_observations": qc_observations,
        "phenotypic_cards": phenotypic_cards,
        "pharmacology_observations": pharm_observations,
        "heterogeneity_alerts": heterogeneous_conditions[:15],
        "methodological_disclaimer": (
            "Cell-cycle distributions and Cleaved Caspase-3 positivity are observational phenotypes and do NOT establish "
            "a definitive molecular mechanism of action without orthogonal target-engagement and pathway assays."
        ),
        "scientific_limitations": SCIENTIFIC_LIMITATIONS,
    }
