"""Interactive marker/column mapping heuristics, DNA-content guardrails, and templates."""

from __future__ import annotations

import re
import uuid
from typing import Any

from backend.core.database import dumps, get_conn, loads, utc_now
from backend.core.models import ColumnMapping

# Weighted regex matchers for Harmony and generic HCI column names
MAPPING_PATTERNS: dict[str, list[tuple[str, float]]] = {
    "plate_id": [(r"^plate(\s|_|-)?(name|id)?$", 10.0), (r"barcode", 7.0)],
    "row": [(r"^row$", 10.0), (r"well\s*row", 9.0)],
    "column": [(r"^col(umn)?$", 10.0), (r"well\s*col", 9.0)],
    "well_id": [(r"^well(\s|_|-)?(name|id)?$", 10.0), (r"wellname", 10.0)],
    "field_id": [(r"^field(\s|_|-)?(id|no)?$", 10.0), (r"^site$", 8.0)],
    "object_id": [(r"^object(\s|_|-)?(no|id|number)?$", 10.0), (r"^cell(\s|_|-)?id$", 9.0), (r"nucleus.*id", 8.0)],
    "population_id": [(r"^population", 10.0), (r"object\s*class", 7.0)],
    "dapi_integrated": [
        (r"(dapi|hoechst|dna).*(sum|integrated|int\b|total)", 12.0),
        (r"(sum|integrated|total).*(dapi|hoechst|dna)", 12.0),
    ],
    "dapi_mean": [
        (r"(dapi|hoechst|dna).*mean", 10.0),
        (r"mean.*(dapi|hoechst|dna)", 10.0),
        (r"intensity.*(dapi|hoechst)$", 6.0),
    ],
    "edu_intensity": [
        (r"\bedu\b.*(mean|sum|integrated|intensity)", 12.0),
        (r"(intensity|mean|sum).*\bedu\b", 12.0),
        (r"\bedu\b", 9.0),
    ],
    "ph3_intensity": [
        (r"(ph3|p-h3|phospho[-_\s]*h3|phospho[-_\s]*histone|h3s10p).*(mean|sum|intensity)", 12.0),
        (r"(ph3|p-h3|phospho[-_\s]*h3|phospho[-_\s]*histone|h3s10p)", 10.0),
    ],
    "cc3_intensity": [
        (r"(cc3|cleaved[-_\s]*caspase|caspase[-_\s]*3|casp3|cl[-_\s]*casp).*(mean|sum|intensity)", 12.0),
        (r"(cc3|cleaved[-_\s]*caspase|caspase[-_\s]*3|casp3|cl[-_\s]*casp)", 10.0),
    ],
    "nuclear_area": [
        (r"nucle(i|us|ar).*area", 12.0),
        (r"^area(\s*\[.*\])?$", 8.0),
    ],
    "nuclear_circularity": [
        (r"nucle(i|us|ar).*(roundness|circularity)", 12.0),
        (r"(roundness|circularity)", 9.0),
    ],
    "nuclear_compactness": [
        (r"compactness", 10.0),
        (r"solidity", 7.0),
    ],
    "cell_area": [
        (r"cell.*area", 11.0),
        (r"cytoplasm.*area", 8.0),
    ],
    "nuclear_texture": [
        (r"texture|haralick|ser\s", 9.0),
    ],
    "x_position": [(r"^(position\s*)?x(\s*\[.*\])?$", 9.0), (r"x[-_\s]*position", 10.0), (r"centroid.*x", 9.0)],
    "y_position": [(r"^(position\s*)?y(\s*\[.*\])?$", 9.0), (r"y[-_\s]*position", 10.0), (r"centroid.*y", 9.0)],
    "z_position": [(r"^(position\s*)?z(\s*\[.*\])?$", 9.0), (r"z[-_\s]*position", 10.0), (r"^plane$", 8.0), (r"depth", 8.0)],
    "organoid_id": [(r"organoid.*id", 11.0), (r"spheroid.*id", 10.0)],
    "ki67_intensity": [(r"ki[-_\s]*67", 11.0)],
    "gh2ax_intensity": [(r"(gamma|g)[-_\s]*h2ax|h2ax", 11.0)],
    "tp53bp1_intensity": [(r"53bp1", 11.0)],
}


def suggest_column_mapping(columns: list[str]) -> dict[str, Any]:
    """Suggest candidate column mappings with confidence scores and DNA-content warnings."""
    suggestions: dict[str, str | None] = {}
    candidates_by_field: dict[str, list[dict[str, Any]]] = {}
    used_cols: set[str] = set()

    for target_field, rules in MAPPING_PATTERNS.items():
        scored: list[tuple[float, str]] = []
        for col in columns:
            c_low = col.lower().strip()
            best = 0.0
            for pat, weight in rules:
                if re.search(pat, c_low):
                    best = max(best, weight)
            if best > 0:
                scored.append((best, col))
        scored.sort(key=lambda x: (-x[0], len(x[1])))
        candidates_by_field[target_field] = [
            {"column": c, "score": s} for s, c in scored[:5]
        ]
        chosen = None
        for _, c in scored:
            if c not in used_cols or target_field in {"plate_id", "well_id"}:
                chosen = c
                used_cols.add(c)
                break
        suggestions[target_field] = chosen

    # Infer nuclear area unit from column name if present
    area_unit = "unknown"
    area_col = suggestions.get("nuclear_area")
    if area_col:
        a_low = area_col.lower()
        if "px" in a_low or "pixel" in a_low:
            area_unit = "px"
        elif "µm" in a_low or "um" in a_low or "micron" in a_low or "μm" in a_low:
            area_unit = "um2"

    mapping = ColumnMapping(
        **{k: v for k, v in suggestions.items() if k in ColumnMapping.model_fields},
        nuclear_area_unit=area_unit,  # type: ignore[arg-type]
    )
    validation = validate_column_mapping(mapping, columns)
    return {
        "suggested_mapping": mapping.model_dump(),
        "candidates": candidates_by_field,
        "validation": validation,
    }


def validate_column_mapping(mapping: ColumnMapping, available_columns: list[str]) -> dict[str, Any]:
    """Validate mapping integrity, enforcing scientific DNA-content measurement rules."""
    errors: list[str] = []
    warnings: list[str] = []
    avail = set(available_columns)

    for fname in (
        "plate_id",
        "row",
        "column",
        "well_id",
        "field_id",
        "object_id",
        "population_id",
        "dapi_integrated",
        "dapi_mean",
        "edu_intensity",
        "ph3_intensity",
        "cc3_intensity",
        "nuclear_area",
        "nuclear_circularity",
        "nuclear_compactness",
        "cell_area",
        "nuclear_texture",
        "x_position",
        "y_position",
        "z_position",
        "organoid_id",
        "ki67_intensity",
        "gh2ax_intensity",
        "tp53bp1_intensity",
    ):
        val = getattr(mapping, fname)
        if val is not None and val not in avail:
            errors.append(f"Mapped column '{val}' for '{fname}' does not exist in dataset.")

    # Critical DNA-content integrity enforcement (Section 5)
    dna_strategy = "none"
    if mapping.dapi_integrated:
        dna_strategy = "integrated_dapi"
    elif mapping.reconstruct_dapi_from_mean_and_px:
        if not mapping.dapi_mean or not mapping.nuclear_area:
            errors.append(
                "Reconstructing integrated DAPI requires both 'dapi_mean' and 'nuclear_area' columns."
            )
        elif mapping.nuclear_area_unit != "px":
            errors.append(
                "Refusing to multiply mean DAPI intensity by nuclear area unless area is confirmed in pixels ('px'). "
                "Multiplying mean intensity by µm² without pixel calibration introduces scaling errors."
            )
        else:
            dna_strategy = "reconstructed_mean_x_px"
            warnings.append(
                "DNA content is reconstructed as (DAPI Mean × Nuclear Area [px]). "
                "Confirm Harmony mean intensity and pixel-count definitions are strictly compatible."
            )
    elif mapping.allow_mean_dapi_fallback and mapping.dapi_mean:
        dna_strategy = "mean_dapi_fallback"
        warnings.append(
            "WARNING: DNA-content classification is using MEAN DAPI intensity rather than INTEGRATED nuclear DNA intensity. "
            "Mean intensity reflects chromatin condensation rather than total DNA amount and can distort G1/G2 separation."
        )
    else:
        if mapping.dapi_mean:
            errors.append(
                "Integrated nuclear DAPI intensity is required for DNA content. Mean DAPI intensity is NOT used by default. "
                "Map an integrated/sum DAPI column, enable pixel-compatible reconstruction, or explicitly acknowledge mean-DAPI fallback."
            )
        else:
            errors.append("No DAPI/Hoechst DNA-content column is mapped.")

    if mapping.is_3d_projected:
        warnings.append(
            "3D maximum-intensity-projected nuclear fluorescence is NOT equivalent to integrated 3D voxel DNA content. "
            "Fluorescence attenuation, antibody penetration, and incomplete Z-segmentation may compromise DNA classification."
        )

    if not mapping.nuclear_area and not mapping.nuclear_circularity:
        warnings.append(
            "No nuclear morphology columns (area/circularity) mapped: nuclear doublet, fragment, and segmentation QC will be limited."
        )

    if not mapping.edu_intensity:
        warnings.append("EdU intensity column is not mapped; S-phase classification will be unavailable.")
    if not mapping.ph3_intensity:
        warnings.append("Phospho-H3 column is not mapped; mitotic (M-phase) separation will be unavailable.")
    if not mapping.cc3_intensity:
        warnings.append("Cleaved Caspase-3 column is not mapped; apoptosis classification will be unavailable.")

    return {
        "valid": len(errors) == 0,
        "dna_strategy": dna_strategy,
        "errors": errors,
        "warnings": warnings,
    }


def save_mapping_template(name: str, description: str, mapping: ColumnMapping) -> dict[str, Any]:
    now = utc_now()
    tpl_id = str(uuid.uuid4())
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM mapping_templates WHERE name = ?", (name,)).fetchone()
        if existing:
            tpl_id = existing["id"]
            conn.execute(
                "UPDATE mapping_templates SET description = ?, mapping_json = ?, updated_at = ? WHERE id = ?",
                (description, dumps(mapping.model_dump()), now, tpl_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO mapping_templates (id, name, description, mapping_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tpl_id, name, description, dumps(mapping.model_dump()), now, now),
            )
    return {"id": tpl_id, "name": name, "description": description, "mapping": mapping.model_dump(), "updated_at": now}


def list_mapping_templates() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM mapping_templates ORDER BY updated_at DESC").fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "mapping": loads(r["mapping_json"], {}),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
