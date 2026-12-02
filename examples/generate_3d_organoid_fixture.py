"""Generate synthetic 3D Patient-Derived Organoid (PDO) Harmony-style TXT & plate map fixture.

Simulates 3D multicellular organoids with:
- Explicit Organoid ID, X, Y, and Z-Position [µm]
- Biologically realistic proliferating rim (elevated EdU+ S phase) vs hypoxic/quiescent core
  (elevated G0/G1 and apoptosis under cytotoxic drug exposure)
- Mild Z-depth fluorescence attenuation (~15% across 120 µm depth) for diagnostic verification

SYNTHETIC EVALUATION FIXTURE ONLY — not real Operetta 3D instrument output.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np


def generate_synthetic_3d_organoids(out_dir: Path, seed: int = 303) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    headers = [
        "Row",
        "Column",
        "Field",
        "Organoid ID",
        "Object No",
        "X",
        "Y",
        "Z-Position [µm]",
        "Nuclei - Intensity Nucleus DAPI Sum",
        "Nuclei - Intensity Nucleus DAPI Mean",
        "Nuclei - Intensity Nucleus EdU Mean",
        "Nuclei - Intensity Nucleus pH3 Mean",
        "Nuclei - Intensity Cell Cleaved Caspase-3 Mean",
        "Nuclei - Nucleus Area [px²]",
        "Nuclei - Nucleus Roundness",
    ]

    well_configs = [
        # DMSO Vehicle (A01-A04)
        *[("A", c, "DMSO", 0.1, "%", "vehicle_dmso", 0.42, 0.12, 0.04, 0.10) for c in range(1, 5)],
        # Palbociclib 1 uM (B01-B04): suppresses rim S-phase strongly
        *[("B", c, "Palbociclib", 1000.0, "nM", "treatment", 0.08, 0.03, 0.06, 0.12) for c in range(1, 5)],
        # Nocodazole 300 nM (C01-C04): mitotic enrichment in periphery
        *[("C", c, "Nocodazole", 300.0, "nM", "mitotic_enrichment", 0.10, 0.04, 0.22, 0.28) for c in range(1, 5)],
        # Staurosporine 1 uM (D01-D04): strong apoptosis across core & rim
        *[("D", c, "Staurosporine", 1000.0, "nM", "apoptosis_positive", 0.09, 0.03, 0.58, 0.78) for c in range(1, 5)],
    ]

    txt_path = out_dir / "harmony_3d_organoids_synthetic.txt"
    pm_path = out_dir / "plate_map_3d_organoids.csv"
    g1_base = 1.18e6
    total_cells = 0
    total_organoids = 0

    with txt_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("Evaluation Results per Well and Object\n")
        fh.write("Harmony Software Version\t5.1 (SYNTHETIC 3D ORGANOID FIXTURE)\n")
        fh.write("Plate Name\tSYNTH_PDO_3D_96_001\n")
        fh.write("Plate Type\t96-well CellCarrier Ultra 3D\n")
        fh.write("Assay Model\tPatient-Derived Organoid (3D Z-Stack Integrated Voxel Simulation)\n")
        fh.write("\n[Data]\n")
        fh.write("\t".join(headers) + "\n")

        for r_char, c_num, comp, _conc, _unit, _ctrl, rim_s, core_s, rim_ap, core_ap in well_configs:
            r_num = ord(r_char) - ord("A") + 1
            n_orgs = 4
            obj_counter = 0
            for org_idx in range(1, n_orgs + 1):
                total_organoids += 1
                org_id = f"ORG_{org_idx:02d}"
                # Organoid 3D center
                cx = float(rng.uniform(180.0, 820.0))
                cy = float(rng.uniform(180.0, 820.0))
                cz = 60.0
                radius = float(rng.uniform(45.0, 68.0))
                n_cells = int(rng.integers(65, 105))

                for _ in range(n_cells):
                    obj_counter += 1
                    # Sample point uniformly inside 3D sphere of radius R
                    vec = rng.normal(0.0, 1.0, size=3)
                    vec = vec / max(np.linalg.norm(vec), 1e-9)
                    rel_r = float(rng.random() ** (1.0 / 3.0))
                    px = cx + vec[0] * rel_r * radius
                    py = cy + vec[1] * rel_r * radius
                    pz = float(np.clip(cz + vec[2] * rel_r * radius, 5.0, 125.0))

                    is_core = rel_r <= 0.55
                    p_s = core_s if is_core else rim_s
                    p_m = 0.28 if (comp == "Nocodazole" and not is_core) else (0.04 if not is_core else 0.01)
                    p_g2 = 0.14 if not is_core else 0.09
                    p_ap = core_ap if is_core else rim_ap

                    u = float(rng.random())
                    if u < p_s:
                        dna = float(g1_base * rng.uniform(1.08, 1.92))
                        edu = float(rng.lognormal(np.log(1400.0), 0.28))
                        ph3 = float(rng.normal(38.0, 14.0))
                    elif u < p_s + p_m:
                        dna = float(rng.normal(g1_base * 2.0, g1_base * 0.10))
                        edu = float(rng.normal(45.0, 16.0))
                        ph3 = float(rng.lognormal(np.log(2300.0), 0.28))
                    elif u < p_s + p_m + p_g2:
                        dna = float(rng.normal(g1_base * 2.0, g1_base * 0.10))
                        edu = float(rng.normal(48.0, 16.0))
                        ph3 = float(rng.normal(44.0, 15.0))
                    else:
                        dna = float(rng.normal(g1_base, g1_base * 0.08))
                        edu = float(rng.normal(44.0, 15.0))
                        ph3 = float(rng.normal(35.0, 12.0))

                    cc3 = (
                        float(rng.lognormal(np.log(2100.0), 0.30))
                        if rng.random() < p_ap
                        else float(rng.normal(40.0, 14.0))
                    )

                    # Realistic optical Z-depth attenuation (~14% reduction from z=0 to z=120 um)
                    atten = 1.0 - 0.14 * (pz / 125.0)
                    dna = max(1000.0, dna * atten)
                    edu = max(1.0, edu * (1.0 - 0.10 * (pz / 125.0)))
                    area_px = max(110.0, float(rng.normal(240.0, 26.0)))
                    rnd = float(np.clip(rng.normal(0.86, 0.05), 0.55, 0.99))

                    fh.write(
                        "\t".join(
                            [
                                str(r_num),
                                str(c_num),
                                "1",
                                org_id,
                                str(obj_counter),
                                f"{px:.2f}",
                                f"{py:.2f}",
                                f"{pz:.2f}",
                                f"{dna:.6e}",
                                f"{dna / area_px:.3f}",
                                f"{edu:.3f}",
                                f"{ph3:.3f}",
                                f"{cc3:.3f}",
                                f"{area_px:.2f}",
                                f"{rnd:.4f}",
                            ]
                        )
                        + "\n"
                    )
                    total_cells += 1

    pm_cols = [
        "well_id", "cell_line", "organoid_model", "model_type", "compound",
        "concentration", "concentration_unit", "treatment_duration_h", "time_point",
        "biological_replicate", "technical_replicate", "condition", "control_type", "notes",
    ]
    with pm_path.open("w", encoding="utf-8", newline="") as pmfh:
        writer = csv.DictWriter(pmfh, fieldnames=pm_cols)
        writer.writeheader()
        for r_char, c_num, comp, conc, unit, ctrl, *_ in well_configs:
            writer.writerow(
                {
                    "well_id": f"{r_char}{c_num:02d}",
                    "cell_line": "CRC-PDO-04",
                    "organoid_model": "CRC-PDO-04",
                    "model_type": "pdo_organoid",
                    "compound": comp,
                    "concentration": conc,
                    "concentration_unit": unit,
                    "treatment_duration_h": 48,
                    "time_point": "48h",
                    "biological_replicate": f"Rep{((c_num - 1) % 2) + 1}",
                    "technical_replicate": str(c_num),
                    "condition": comp,
                    "control_type": ctrl,
                    "notes": "Synthetic 3D PDO with proliferating rim and Z-depth attenuation",
                }
            )

    return {"plate_format": 96, "wells": len(well_configs), "organoids": total_organoids, "total_cells": total_cells}


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    info = generate_synthetic_3d_organoids(root / "synthetic_3d_organoids")
    print(json.dumps(info, indent=2))
