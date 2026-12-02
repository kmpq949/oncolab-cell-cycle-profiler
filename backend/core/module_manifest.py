"""OncoLab Studio platform module integration contract & capability manifest."""

from __future__ import annotations

from typing import Any

from backend.core.config import APP_NAME, APP_VERSION, RUO_NOTICE


def get_module_manifest() -> dict[str, Any]:
    """Return standardized module manifest for standalone or OncoLab Studio host integration."""
    return {
        "module_id": "oncolab.cell_cycle_apoptosis_profiler",
        "module_name": APP_NAME,
        "version": APP_VERSION,
        "platform": "OncoLab Studio",
        "deployment_modes": ["standalone_local_web", "oncolab_studio_plugin"],
        "ruo_designation": RUO_NOTICE,
        "supported_plate_formats": [96, 384],
        "supported_assay_models": ["2d_monolayer", "3d_spheroid", "pdo_organoid", "other_3d"],
        "core_markers": ["DAPI/Hoechst", "EdU", "Phospho-Histone H3", "Cleaved Caspase-3"],
        "capabilities": {
            "native_harmony_txt_import": True,
            "multi_plate_batch_import": True,
            "interactive_plate_map_designer": True,
            "non_destructive_single_cell_qc": True,
            "reference_well_dna_calibration": True,
            "marker_thresholding_6_methods": True,
            "flowjo_style_webgl_gating": True,
            "biologically_constrained_classification": True,
            "multi_plate_comparison": True,
            "pharmacology_4pl_3pl_t0_gr50": True,
            "publication_figures_svg_pdf_png_tiff": True,
            "exploratory_phenotyping_pca_diffusion_hdbscan": True,
            "calibrated_supervised_ml_group_cv": True,
            "organoid_3d_spatial_profiler": True,
            "read_only_interpretation_assistant": True,
        },
        "security": {
            "default_bind": "127.0.0.1",
            "origin_enforcement": "localhost_only",
            "external_telemetry": False,
            "external_ai_default": False,
            "runtime_cdn_dependencies": False,
        },
        "api_prefix": "/api",
    }
