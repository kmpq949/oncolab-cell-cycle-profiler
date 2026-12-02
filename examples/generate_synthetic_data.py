"""Synthetic Harmony-style single-cell TXT and plate-map generator for testing & validation.

IMPORTANT: These are SYNTHETIC Harmony-style fixtures created for software verification
and scientific algorithm validation. Compatibility with actual Revvity/PerkinElmer
Operetta Harmony TXT exports across software versions must be verified separately.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np


def _simulate_well_cells(
    rng: np.random.Generator,
    n_cells: int,
    g1_center: float,
    phase_probs: dict[str, float],
    apop_rate: float,
    doublet_rate: float = 0.015,
    fragment_rate: float = 0.012,
    missing_rate: float = 0.004,
    edu_scale: float = 1.0,
    ph3_scale: float = 1.0,
) -> list[dict[str, Any]]:
    """Generate realistic single-cell nuclear measurements with known biological ground truth."""
    labels = list(phase_probs.keys())
    probs = np.array([phase_probs[k] for k in labels], dtype=np.float64)
    probs = probs / probs.sum()

    # Reserve small fraction for QC doublets and fragments
    n_doublets = int(round(n_cells * doublet_rate))
    n_fragments = int(round(n_cells * fragment_rate))
    n_bio = max(1, n_cells - n_doublets - n_fragments)

    chosen = rng.choice(labels, size=n_bio, p=probs)
    records: list[dict[str, Any]] = []

    for phase in chosen:
        is_apop = bool(rng.random() < apop_rate)
        # Base nuclear area (px) and roundness
        area_px = float(rng.normal(240.0, 28.0))
        roundness = float(np.clip(rng.normal(0.87, 0.045), 0.55, 0.99))

        if phase == "G0/G1":
            dna = float(rng.normal(g1_center, g1_center * 0.075))
            edu = float(rng.normal(45.0, 18.0))
            ph3 = float(rng.normal(35.0, 14.0))
        elif phase == "S":
            # Uniform across G1..G2 DNA interval
            u = float(rng.uniform(0.05, 0.95))
            dna = float(g1_center * (1.0 + u) + rng.normal(0.0, g1_center * 0.05))
            edu = float(rng.lognormal(np.log(1450.0 * edu_scale), 0.28))
            ph3 = float(rng.normal(38.0, 15.0))
            area_px += 45.0 * u
        elif phase == "G2":
            dna = float(rng.normal(g1_center * 2.0, g1_center * 0.11))
            edu = float(rng.normal(52.0, 20.0))
            ph3 = float(rng.normal(48.0, 18.0))
            area_px += 55.0
        elif phase == "M":
            dna = float(rng.normal(g1_center * 2.0, g1_center * 0.10))
            edu = float(rng.normal(45.0, 18.0))
            ph3 = float(rng.lognormal(np.log(2400.0 * ph3_scale), 0.30))
            area_px -= 35.0  # Condensed mitotic chromatin
            roundness = float(np.clip(rng.normal(0.90, 0.04), 0.65, 0.99))
        elif phase == "Sub-G1":
            dna = float(rng.uniform(g1_center * 0.25, g1_center * 0.56))
            edu = float(rng.normal(40.0, 16.0))
            ph3 = float(rng.normal(32.0, 14.0))
            area_px = float(rng.normal(145.0, 22.0))
            roundness = float(np.clip(rng.normal(0.76, 0.08), 0.52, 0.95))
        elif phase == "Polyploid":
            dna = float(rng.normal(g1_center * 3.85, g1_center * 0.24))
            edu = float(rng.normal(55.0, 20.0))
            ph3 = float(rng.normal(45.0, 18.0))
            area_px = float(rng.normal(335.0, 32.0))
            roundness = float(np.clip(rng.normal(0.84, 0.05), 0.62, 0.97))
        elif phase == "Intermediate_DNA_EdU_Neg":
            dna = float(rng.uniform(g1_center * 1.38, g1_center * 1.60))
            edu = float(rng.normal(48.0, 18.0))
            ph3 = float(rng.normal(38.0, 14.0))
            area_px += 25.0
        else:
            dna = float(rng.normal(g1_center, g1_center * 0.08))
            edu = float(rng.normal(45.0, 18.0))
            ph3 = float(rng.normal(35.0, 14.0))

        cc3 = (
            float(rng.lognormal(np.log(2100.0), 0.30))
            if is_apop
            else float(rng.normal(42.0, 16.0))
        )

        dna = max(1000.0, dna)
        area_px = max(95.0, area_px)
        dapi_mean = dna / area_px
        records.append(
            {
                "dna_sum": dna,
                "dapi_mean": dapi_mean,
                "edu": max(1.0, edu),
                "ph3": max(1.0, ph3),
                "cc3": max(1.0, cc3),
                "area_px": area_px,
                "area_um2": area_px * 0.4225,  # 0.65 µm/px -> 0.4225 µm²/px
                "roundness": roundness,
                "compactness": float(np.clip(roundness * rng.normal(0.98, 0.02), 0.4, 1.0)),
                "true_phase": phase,
                "true_apop": "Apoptotic (CC3+)" if is_apop else "Non-Apoptotic (CC3-)",
                "true_qc": True,
            }
        )

    # Synthetic nuclear doublets (very large area + high DNA + low roundness)
    for _ in range(n_doublets):
        area_px = float(rng.normal(620.0, 65.0))
        dna = float(rng.normal(g1_center * 2.35, g1_center * 0.20))
        records.append(
            {
                "dna_sum": max(1000.0, dna),
                "dapi_mean": dna / max(100.0, area_px),
                "edu": float(rng.normal(55.0, 20.0)),
                "ph3": float(rng.normal(42.0, 15.0)),
                "cc3": float(rng.normal(40.0, 15.0)),
                "area_px": area_px,
                "area_um2": area_px * 0.4225,
                "roundness": float(np.clip(rng.normal(0.56, 0.06), 0.30, 0.69)),
                "compactness": float(np.clip(rng.normal(0.62, 0.06), 0.35, 0.75)),
                "true_phase": "QC_Failed",
                "true_apop": "QC_Failed",
                "true_qc": False,
            }
        )

    # Synthetic tiny nuclear debris/fragments (<30% median area)
    for _ in range(n_fragments):
        area_px = float(rng.uniform(22.0, 58.0))
        dna = float(rng.uniform(g1_center * 0.08, g1_center * 0.25))
        records.append(
            {
                "dna_sum": dna,
                "dapi_mean": dna / area_px,
                "edu": float(rng.normal(35.0, 15.0)),
                "ph3": float(rng.normal(30.0, 12.0)),
                "cc3": float(rng.normal(50.0, 20.0)),
                "area_px": area_px,
                "area_um2": area_px * 0.4225,
                "roundness": float(np.clip(rng.normal(0.60, 0.12), 0.25, 0.85)),
                "compactness": float(np.clip(rng.normal(0.65, 0.10), 0.30, 0.88)),
                "true_phase": "QC_Failed",
                "true_apop": "QC_Failed",
                "true_qc": False,
            }
        )

    # Inject a small fraction of NaN / missing values for parser & QC resilience testing
    for rec in records:
        if rng.random() < missing_rate:
            rec["edu"] = float("nan")
            rec["true_phase"] = "QC_Failed"
            rec["true_apop"] = "QC_Failed"
            rec["true_qc"] = False

    return records


def _hill_effect(conc_nM: float, ec50_nM: float, hill: float = 1.4) -> float:
    return float((conc_nM ** hill) / ((conc_nM ** hill) + (ec50_nM ** hill)))


def _write_harmony_dataset(
    out_dir: Path,
    txt_filename: str,
    pm_filename: str,
    gt_filename: str,
    plate_format: int,
    plate_name: str,
    well_specs: list[dict[str, Any]],
    seed: int = 42,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    headers = [
        "Row",
        "Column",
        "Plane",
        "Timepoint",
        "Field",
        "Object No",
        "X",
        "Y",
        "Nuclei - Intensity Nucleus DAPI Sum",
        "Nuclei - Intensity Nucleus DAPI Mean",
        "Nuclei - Intensity Nucleus EdU Mean",
        "Nuclei - Intensity Nucleus pH3 Mean",
        "Nuclei - Intensity Cell Cleaved Caspase-3 Mean",
        "Nuclei - Nucleus Area [px²]",
        "Nuclei - Nucleus Area [µm²]",
        "Nuclei - Nucleus Roundness",
        "Nuclei - Nucleus Compactness",
    ]

    txt_path = out_dir / txt_filename
    pm_path = out_dir / pm_filename
    gt_path = out_dir / gt_filename

    total_cells = 0
    with txt_path.open("w", encoding="utf-8", newline="\n") as fh, gt_path.open("w", encoding="utf-8", newline="") as gtfh:
        # Authentic Harmony-style metadata header preamble
        fh.write("Evaluation Results per Well and Object\n")
        fh.write("Harmony Software Version\t5.1 (SYNTHETIC EVALUATION FIXTURE)\n")
        fh.write(f"Plate Name\t{plate_name}\n")
        fh.write(f"Plate Type\t{plate_format}-well CellCarrier Ultra\n")
        fh.write("Evaluation Signature\tSYNTH-ONCOLAB-CELLCYCLE-V010\n")
        fh.write("Measurement Date\t2026-12-01T10:00:00Z\n")
        fh.write("Synthetic Fixture Notice\tGenerated synthetic Harmony-style TXT — not real instrument output\n")
        fh.write("\n")
        fh.write("[Data]\n")
        fh.write("\t".join(headers) + "\n")

        gt_writer = csv.writer(gtfh)
        gt_writer.writerow(["well_id", "field", "object_no", "true_phase", "true_apop", "true_qc"])

        for spec in well_specs:
            wid = spec["well_id"]
            r_num = ord(wid[0]) - ord("A") + 1
            c_num = int(wid[1:])
            cells = _simulate_well_cells(
                rng=rng,
                n_cells=spec["n_cells"],
                g1_center=spec["g1_center"],
                phase_probs=spec["phase_probs"],
                apop_rate=spec["apop_rate"],
                edu_scale=spec.get("edu_scale", 1.0),
                ph3_scale=spec.get("ph3_scale", 1.0),
            )
            n_fields = 4
            for idx, cell in enumerate(cells):
                field_no = (idx % n_fields) + 1
                obj_no = (idx // n_fields) + 1
                x_pos = round(float(rng.uniform(20.0, 1060.0)), 2)
                y_pos = round(float(rng.uniform(20.0, 1060.0)), 2)

                # Use scientific notation on DAPI sum to test scientific-notation parsing
                dna_str = f"{cell['dna_sum']:.6e}"
                edu_str = "NaN" if np.isnan(cell["edu"]) else f"{cell['edu']:.3f}"
                row_vals = [
                    str(r_num),
                    str(c_num),
                    "1",
                    "1",
                    str(field_no),
                    str(obj_no),
                    f"{x_pos:.2f}",
                    f"{y_pos:.2f}",
                    dna_str,
                    f"{cell['dapi_mean']:.3f}",
                    edu_str,
                    f"{cell['ph3']:.3f}",
                    f"{cell['cc3']:.3f}",
                    f"{cell['area_px']:.2f}",
                    f"{cell['area_um2']:.3f}",
                    f"{cell['roundness']:.4f}",
                    f"{cell['compactness']:.4f}",
                ]
                fh.write("\t".join(row_vals) + "\n")
                gt_writer.writerow([wid, field_no, obj_no, cell["true_phase"], cell["true_apop"], cell["true_qc"]])
                total_cells += 1

    # Write separate plate map CSV
    pm_cols = [
        "well_id", "cell_line", "organoid_model", "model_type", "compound",
        "concentration", "concentration_unit", "treatment_duration_h", "time_point",
        "biological_replicate", "technical_replicate", "condition", "control_type", "notes",
    ]
    with pm_path.open("w", encoding="utf-8", newline="") as pmfh:
        writer = csv.DictWriter(pmfh, fieldnames=pm_cols)
        writer.writeheader()
        for spec in well_specs:
            writer.writerow({k: spec.get(k, "") for k in pm_cols})

    return {"plate_name": plate_name, "plate_format": plate_format, "wells": len(well_specs), "total_cells": total_cells}


def generate_synthetic_96well(out_dir: Path, cells_per_well: int = 260, seed: int = 42) -> dict[str, Any]:
    """Generate a rich 96-well synthetic Harmony TXT assay with controls and 4 reference drugs."""
    specs: list[dict[str, Any]] = []
    g1_base = 1.20e6
    doses_nM = [3.0, 10.0, 30.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0]

    # Row A: Reference Controls (A01-A04 DMSO, A05-A06 EdU-Neg, A07-A08 Palbociclib 1uM, A09-A10 Nocodazole 300nM, A11-A12 Staurosporine 1uM)
    for c in range(1, 5):
        specs.append({
            "well_id": f"A{c:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "DMSO", "concentration": 0.1, "concentration_unit": "%",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(c), "condition": "Vehicle", "control_type": "vehicle_dmso",
            "notes": "Proliferating DMSO vehicle reference",
            "n_cells": cells_per_well, "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.50, "S": 0.30, "G2": 0.14, "M": 0.03, "Sub-G1": 0.01, "Polyploid": 0.01, "Intermediate_DNA_EdU_Neg": 0.01},
            "apop_rate": 0.02,
        })
    for c in range(5, 7):
        specs.append({
            "well_id": f"A{c:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "No-EdU", "concentration": 0.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(c - 4), "condition": "EdU-Negative Control", "control_type": "edu_negative",
            "notes": "No EdU click-staining control",
            "n_cells": cells_per_well, "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.54, "G2": 0.20, "M": 0.03, "Intermediate_DNA_EdU_Neg": 0.21, "Sub-G1": 0.01, "Polyploid": 0.01},
            "apop_rate": 0.02,
        })
    for c in range(7, 9):
        specs.append({
            "well_id": f"A{c:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "Palbociclib", "concentration": 1000.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(c - 6), "condition": "G1 Positive Control", "control_type": "g1_enrichment",
            "notes": "CDK4/6i G1 arrest reference",
            "n_cells": int(cells_per_well * 0.85), "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.86, "S": 0.04, "G2": 0.07, "M": 0.01, "Sub-G1": 0.01, "Polyploid": 0.01},
            "apop_rate": 0.03,
        })
    for c in range(9, 11):
        specs.append({
            "well_id": f"A{c:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "Nocodazole", "concentration": 300.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(c - 8), "condition": "Mitotic Control", "control_type": "mitotic_enrichment",
            "notes": "Microtubule inhibitor mitotic arrest",
            "n_cells": int(cells_per_well * 0.78), "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.14, "S": 0.06, "G2": 0.24, "M": 0.42, "Polyploid": 0.10, "Sub-G1": 0.04},
            "apop_rate": 0.18,
        })
    for c in range(11, 13):
        specs.append({
            "well_id": f"A{c:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "Staurosporine", "concentration": 1000.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(c - 10), "condition": "Apoptosis Control", "control_type": "apoptosis_positive",
            "notes": "Strong CC3+ apoptosis control",
            "n_cells": int(cells_per_well * 0.65), "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.42, "S": 0.08, "G2": 0.14, "M": 0.02, "Sub-G1": 0.32, "Polyploid": 0.02},
            "apop_rate": 0.72,
        })

    # Rows B & C: Palbociclib 8-pt dose-response (EC50 = 120 nM) in duplicate (Cols 1-8), Hydroxyurea in Cols 9-12
    for rep_idx, row_char in enumerate(["B", "C"], start=1):
        for ci, dose in enumerate(doses_nM, start=1):
            eff = _hill_effect(dose, ec50_nM=120.0, hill=1.4)
            s_p = max(0.03, 0.30 * (1.0 - 0.88 * eff))
            g1_p = 0.50 + 0.36 * eff
            g2_p = max(0.05, 0.14 * (1.0 - 0.55 * eff))
            m_p = max(0.005, 0.03 * (1.0 - 0.80 * eff))
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "Palbociclib", "concentration": dose, "concentration_unit": "nM",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": "1", "condition": "Dose-Response", "control_type": "treatment",
                "notes": "True EC50=120 nM",
                "n_cells": int(cells_per_well * (1.0 - 0.25 * eff)), "g1_center": g1_base,
                "phase_probs": {"G0/G1": g1_p, "S": s_p, "G2": g2_p, "M": m_p, "Sub-G1": 0.015, "Polyploid": 0.01},
                "apop_rate": 0.02 + 0.03 * eff,
            })
        for ci in range(9, 13):
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "Hydroxyurea", "concentration": 2000.0, "concentration_unit": "uM",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": str(ci - 8), "condition": "Replication Stress", "control_type": "treatment",
                "notes": "Induces S-phase / Intermediate DNA EdU-neg stress",
                "n_cells": int(cells_per_well * 0.82), "g1_center": g1_base,
                "phase_probs": {"G0/G1": 0.32, "S": 0.34, "Intermediate_DNA_EdU_Neg": 0.22, "G2": 0.08, "M": 0.01, "Sub-G1": 0.03},
                "apop_rate": 0.10, "edu_scale": 0.72,
            })

    # Rows D & E: RO-3306 8-pt dose-response (G2 arrest, EC50 = 1500 nM) in Cols 1-8, DMSO in Cols 9-12
    for rep_idx, row_char in enumerate(["D", "E"], start=1):
        for ci, dose in enumerate(doses_nM, start=1):
            eff = _hill_effect(dose, ec50_nM=1500.0, hill=1.5)
            g2_p = 0.14 + 0.56 * eff
            g1_p = max(0.12, 0.50 * (1.0 - 0.72 * eff))
            s_p = max(0.06, 0.30 * (1.0 - 0.72 * eff))
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "RO-3306", "concentration": dose, "concentration_unit": "nM",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": "1", "condition": "Dose-Response", "control_type": "treatment",
                "notes": "True EC50=1500 nM (1.5 uM)",
                "n_cells": int(cells_per_well * (1.0 - 0.18 * eff)), "g1_center": g1_base,
                "phase_probs": {"G0/G1": g1_p, "S": s_p, "G2": g2_p, "M": 0.015, "Polyploid": 0.02 + 0.04 * eff, "Sub-G1": 0.02},
                "apop_rate": 0.03 + 0.08 * eff,
            })
        for ci in range(9, 13):
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "DMSO", "concentration": 0.1, "concentration_unit": "%",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": str(ci - 8), "condition": "Vehicle", "control_type": "vehicle_dmso",
                "notes": "Interior DMSO vehicle control",
                "n_cells": cells_per_well, "g1_center": g1_base,
                "phase_probs": {"G0/G1": 0.51, "S": 0.29, "G2": 0.14, "M": 0.03, "Sub-G1": 0.01, "Polyploid": 0.01, "Intermediate_DNA_EdU_Neg": 0.01},
                "apop_rate": 0.02,
            })

    # Rows F & G: Nocodazole (Cols 1-8, EC50 = 45 nM) & Staurosporine (Row H, Cols 1-8, EC50 = 80 nM)
    for rep_idx, row_char in enumerate(["F", "G"], start=1):
        for ci, dose in enumerate(doses_nM, start=1):
            eff = _hill_effect(dose, ec50_nM=45.0, hill=1.6)
            m_p = 0.03 + 0.42 * eff
            poly_p = 0.01 + 0.11 * eff
            g1_p = max(0.10, 0.50 * (1.0 - 0.76 * eff))
            s_p = max(0.05, 0.30 * (1.0 - 0.78 * eff))
            g2_p = 0.14 + 0.08 * eff
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "Nocodazole", "concentration": dose, "concentration_unit": "nM",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": "1", "condition": "Dose-Response", "control_type": "treatment",
                "notes": "True EC50=45 nM",
                "n_cells": int(cells_per_well * (1.0 - 0.25 * eff)), "g1_center": g1_base,
                "phase_probs": {"G0/G1": g1_p, "S": s_p, "G2": g2_p, "M": m_p, "Polyploid": poly_p, "Sub-G1": 0.02 + 0.04 * eff},
                "apop_rate": 0.02 + 0.20 * eff,
            })
        for ci in range(9, 13):
            specs.append({
                "well_id": f"{row_char}{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
                "compound": "Camptothecin", "concentration": 500.0, "concentration_unit": "nM",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": f"Rep{rep_idx}",
                "technical_replicate": str(ci - 8), "condition": "DNA Damage", "control_type": "treatment",
                "notes": "Topo-I inhibitor",
                "n_cells": int(cells_per_well * 0.72), "g1_center": g1_base,
                "phase_probs": {"G0/G1": 0.24, "S": 0.28, "G2": 0.26, "M": 0.01, "Sub-G1": 0.18, "Polyploid": 0.03},
                "apop_rate": 0.42,
            })

    # Row H: Staurosporine 8-pt dose-response (Cols 1-8, EC50 = 80 nM) + Untreated (Cols 9-12)
    for ci, dose in enumerate(doses_nM, start=1):
        eff = _hill_effect(dose, ec50_nM=80.0, hill=1.5)
        ap_rate = 0.02 + 0.72 * eff
        sub_p = 0.01 + 0.30 * eff
        specs.append({
            "well_id": f"H{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "Staurosporine", "concentration": dose, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": "1", "condition": "Dose-Response", "control_type": "treatment",
            "notes": "True Apoptosis EC50=80 nM",
            "n_cells": int(cells_per_well * (1.0 - 0.38 * eff)), "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.48 * (1 - 0.3 * eff), "S": 0.28 * (1 - 0.7 * eff), "G2": 0.15, "M": 0.02, "Sub-G1": sub_p, "Polyploid": 0.01},
            "apop_rate": ap_rate,
        })
    for ci in range(9, 13):
        specs.append({
            "well_id": f"H{ci:02d}", "cell_line": "MDA-MB-231", "model_type": "2d_monolayer",
            "compound": "Untreated", "concentration": 0.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": "Rep1",
            "technical_replicate": str(ci - 8), "condition": "Untreated", "control_type": "untreated",
            "notes": "Untreated baseline",
            "n_cells": cells_per_well, "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.50, "S": 0.30, "G2": 0.14, "M": 0.03, "Sub-G1": 0.01, "Polyploid": 0.01, "Intermediate_DNA_EdU_Neg": 0.01},
            "apop_rate": 0.02,
        })

    return _write_harmony_dataset(
        out_dir=out_dir,
        txt_filename="harmony_96well_synthetic.txt",
        pm_filename="plate_map_96well.csv",
        gt_filename="ground_truth_96well.csv",
        plate_format=96,
        plate_name="SYNTH_PLATE_96_001",
        well_specs=specs,
        seed=seed,
    )


def generate_synthetic_384well(out_dir: Path, cells_per_well: int = 120, seed: int = 137) -> dict[str, Any]:
    """Generate a synthetic 384-well Harmony TXT plate (16x24, A01-P24) with multi-drug dose responses."""
    specs: list[dict[str, Any]] = []
    g1_base = 1.15e6
    doses_nM = [1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0, 30000.0]

    drugs = [
        ("Palbociclib", 120.0, "g1"),
        ("RO-3306", 1500.0, "g2"),
        ("Nocodazole", 45.0, "m"),
        ("Staurosporine", 80.0, "apop"),
    ]

    for r_idx in range(16):
        row_char = chr(ord("A") + r_idx)
        drug_name, ec50, mode = drugs[r_idx % len(drugs)]
        bio_rep = f"Rep{(r_idx // len(drugs)) + 1}"
        # Col 1-2: DMSO Vehicle
        for c in (1, 2):
            specs.append({
                "well_id": f"{row_char}{c:02d}", "cell_line": "HCT116", "model_type": "2d_monolayer",
                "compound": "DMSO", "concentration": 0.1, "concentration_unit": "%",
                "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": bio_rep,
                "technical_replicate": str(c), "condition": "Vehicle", "control_type": "vehicle_dmso",
                "n_cells": cells_per_well, "g1_center": g1_base,
                "phase_probs": {"G0/G1": 0.48, "S": 0.32, "G2": 0.14, "M": 0.03, "Sub-G1": 0.01, "Polyploid": 0.01, "Intermediate_DNA_EdU_Neg": 0.01},
                "apop_rate": 0.02,
            })
        # Col 3-12: 10-pt Dose Response (Tech Rep 1) and Col 13-22: 10-pt Dose Response (Tech Rep 2)
        for tech_idx, col_offset in enumerate((3, 13), start=1):
            for di, dose in enumerate(doses_nM):
                c = col_offset + di
                eff = _hill_effect(dose, ec50_nM=ec50, hill=1.45)
                if mode == "g1":
                    p = {"G0/G1": 0.48 + 0.38 * eff, "S": max(0.03, 0.32 * (1 - 0.88 * eff)), "G2": max(0.05, 0.14 * (1 - 0.5 * eff)), "M": 0.015, "Sub-G1": 0.01, "Polyploid": 0.01}
                    ap = 0.02 + 0.02 * eff
                elif mode == "g2":
                    p = {"G0/G1": max(0.12, 0.48 * (1 - 0.7 * eff)), "S": max(0.06, 0.32 * (1 - 0.72 * eff)), "G2": 0.14 + 0.56 * eff, "M": 0.02, "Polyploid": 0.02 + 0.05 * eff, "Sub-G1": 0.02}
                    ap = 0.02 + 0.07 * eff
                elif mode == "m":
                    p = {"G0/G1": max(0.10, 0.48 * (1 - 0.75 * eff)), "S": max(0.05, 0.32 * (1 - 0.78 * eff)), "G2": 0.14 + 0.08 * eff, "M": 0.03 + 0.42 * eff, "Polyploid": 0.01 + 0.10 * eff, "Sub-G1": 0.02 + 0.04 * eff}
                    ap = 0.02 + 0.22 * eff
                else:
                    p = {"G0/G1": 0.46 * (1 - 0.3 * eff), "S": 0.30 * (1 - 0.7 * eff), "G2": 0.14, "M": 0.02, "Sub-G1": 0.01 + 0.32 * eff, "Polyploid": 0.01}
                    ap = 0.02 + 0.74 * eff
                specs.append({
                    "well_id": f"{row_char}{c:02d}", "cell_line": "HCT116", "model_type": "2d_monolayer",
                    "compound": drug_name, "concentration": dose, "concentration_unit": "nM",
                    "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": bio_rep,
                    "technical_replicate": str(tech_idx), "condition": "Dose-Response", "control_type": "treatment",
                    "n_cells": int(cells_per_well * (1.0 - 0.28 * eff)), "g1_center": g1_base,
                    "phase_probs": p, "apop_rate": ap,
                })
        # Col 23: Positive Control (Nocodazole or Staurosporine), Col 24: EdU-Negative Control
        specs.append({
            "well_id": f"{row_char}23", "cell_line": "HCT116", "model_type": "2d_monolayer",
            "compound": "Staurosporine" if r_idx % 2 == 0 else "Nocodazole",
            "concentration": 1000.0 if r_idx % 2 == 0 else 300.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": bio_rep,
            "technical_replicate": "1",
            "condition": "Apoptosis Control" if r_idx % 2 == 0 else "Mitotic Control",
            "control_type": "apoptosis_positive" if r_idx % 2 == 0 else "mitotic_enrichment",
            "n_cells": int(cells_per_well * 0.72), "g1_center": g1_base,
            "phase_probs": (
                {"G0/G1": 0.40, "S": 0.08, "G2": 0.14, "M": 0.02, "Sub-G1": 0.34, "Polyploid": 0.02}
                if r_idx % 2 == 0
                else {"G0/G1": 0.14, "S": 0.06, "G2": 0.22, "M": 0.44, "Polyploid": 0.10, "Sub-G1": 0.04}
            ),
            "apop_rate": 0.72 if r_idx % 2 == 0 else 0.18,
        })
        specs.append({
            "well_id": f"{row_char}24", "cell_line": "HCT116", "model_type": "2d_monolayer",
            "compound": "No-EdU", "concentration": 0.0, "concentration_unit": "nM",
            "treatment_duration_h": 24, "time_point": "24h", "biological_replicate": bio_rep,
            "technical_replicate": "1", "condition": "EdU-Negative Control", "control_type": "edu_negative",
            "n_cells": cells_per_well, "g1_center": g1_base,
            "phase_probs": {"G0/G1": 0.54, "G2": 0.20, "M": 0.03, "Intermediate_DNA_EdU_Neg": 0.21, "Sub-G1": 0.01, "Polyploid": 0.01},
            "apop_rate": 0.02,
        })

    return _write_harmony_dataset(
        out_dir=out_dir,
        txt_filename="harmony_384well_synthetic.txt",
        pm_filename="plate_map_384well.csv",
        gt_filename="ground_truth_384well.csv",
        plate_format=384,
        plate_name="SYNTH_PLATE_384_001",
        well_specs=specs,
        seed=seed,
    )


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    info96 = generate_synthetic_96well(root / "synthetic_96well")
    info384 = generate_synthetic_384well(root / "synthetic_384well")
    print(json.dumps({"96well": info96, "384well": info384}, indent=2))
