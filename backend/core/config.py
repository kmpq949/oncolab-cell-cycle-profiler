"""Core configuration, version metadata, and security path validation for OncoLab Studio."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "OncoLab Studio — Cell Cycle & Apoptosis Profiler"
APP_VERSION = "0.3.1"
RUO_NOTICE = (
    "Research Use Only (RUO). Not for clinical, diagnostic, or therapeutic use. "
    "All analyses run locally with zero external telemetry."
)

DEFAULT_HOST = os.environ.get("ONCOLAB_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("ONCOLAB_PORT", "8000"))
MAX_WORKERS = max(1, int(os.environ.get("ONCOLAB_MAX_WORKERS", str(min(4, os.cpu_count() or 2)))))


def get_data_dir() -> Path:
    """Return the configured local data root directory, creating subdirectories as needed."""
    env_dir = os.environ.get("ONCOLAB_DATA_DIR")
    if env_dir:
        root = Path(env_dir).expanduser().resolve()
    else:
        root = (Path.cwd() / "data").resolve()
    for sub in ("raw", "parquet", "classified", "exports", "projects", "logs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def get_db_path() -> Path:
    """Return path to the local SQLite metadata database."""
    return get_data_dir() / "oncolab_studio.sqlite"


def validate_safe_path(target: str | Path, allowed_root: Path | None = None) -> Path:
    """Validate that a local filesystem path resolves safely without path traversal.

    When ``allowed_root`` is provided, ensures the resolved path resides strictly inside it.
    """
    raw = str(target)
    if "\x00" in raw:
        raise ValueError("Invalid null byte in file path.")
    resolved = Path(raw).expanduser().resolve()
    if allowed_root is not None:
        root_resolved = allowed_root.expanduser().resolve()
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise PermissionError(
                f"Path '{resolved}' escapes allowed storage root '{root_resolved}'."
            ) from exc
    return resolved


POPULATION_COLORS: dict[str, str] = {
    "G0/G1": "#2563eb",
    "S": "#16a34a",
    "Early S": "#4ade80",
    "Mid S": "#16a34a",
    "Late S": "#15803d",
    "G2": "#ea580c",
    "M": "#9333ea",
    "Apoptotic (CC3+)": "#dc2626",
    "Sub-G1": "#be185d",
    "Polyploid": "#92400e",
    "Intermediate_DNA_EdU_Neg": "#64748b",
    "Marker_Conflict": "#475569",
    "Ambiguous": "#94a3b8",
    "Unclassified": "#94a3b8",
    "QC_Failed": "#cbd5e1",
}

REFERENCE_CONTROL_PRESETS: list[dict[str, str]] = [
    {"label": "DMSO (Vehicle)", "control_type": "vehicle_dmso", "expected_phenotype": "Reference cycling population"},
    {"label": "Untreated", "control_type": "untreated", "expected_phenotype": "Baseline untreated population"},
    {"label": "EdU-Negative", "control_type": "edu_negative", "expected_phenotype": "No EdU staining baseline"},
    {"label": "Palbociclib", "control_type": "g1_enrichment", "expected_phenotype": "CDK4/6i — G0/G1 enrichment (model-dependent)"},
    {"label": "Hydroxyurea", "control_type": "edu_positive", "expected_phenotype": "Ribonucleotide reductase inhibitor — S-phase arrest / replication stress"},
    {"label": "Aphidicolin", "control_type": "edu_positive", "expected_phenotype": "DNA polymerase inhibitor — G1/S or early-S arrest"},
    {"label": "RO-3306", "control_type": "g2_enrichment", "expected_phenotype": "CDK1i — G2 accumulation (model-dependent)"},
    {"label": "Nocodazole", "control_type": "mitotic_enrichment", "expected_phenotype": "Microtubule destabilizer — mitotic arrest / pH3+ enrichment"},
    {"label": "Camptothecin", "control_type": "apoptosis_positive", "expected_phenotype": "Topoisomerase I inhibitor — DNA damage & apoptosis"},
    {"label": "Staurosporine", "control_type": "apoptosis_positive", "expected_phenotype": "Pan-kinase inhibitor — rapid Cleaved Caspase-3 induction"},
    {"label": "Background / Unstained", "control_type": "background_control", "expected_phenotype": "Fluorescence background control"},
    {"label": "Excluded Well", "control_type": "excluded_well", "expected_phenotype": "Excluded from analysis"},
]
