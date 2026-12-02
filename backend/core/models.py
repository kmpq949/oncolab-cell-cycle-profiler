"""Pydantic v2 domain models for OncoLab Studio — Cell Cycle & Apoptosis Profiler."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    model_type: Literal["2d_monolayer", "3d_spheroid", "pdo_organoid", "other_3d"] = "2d_monolayer"


class ExperimentCreate(BaseModel):
    project_id: str
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    model_type: Literal["2d_monolayer", "3d_spheroid", "pdo_organoid", "other_3d"] = "2d_monolayer"
    assay_notes: str = ""


class ColumnMapping(BaseModel):
    plate_id: str | None = None
    row: str | None = None
    column: str | None = None
    well_id: str | None = None
    field_id: str | None = None
    object_id: str | None = None
    population_id: str | None = None
    dapi_integrated: str | None = None
    dapi_mean: str | None = None
    edu_intensity: str | None = None
    ph3_intensity: str | None = None
    cc3_intensity: str | None = None
    nuclear_area: str | None = None
    nuclear_area_unit: Literal["px", "um2", "unknown"] = "unknown"
    reconstruct_dapi_from_mean_and_px: bool = False
    allow_mean_dapi_fallback: bool = False
    is_3d_projected: bool = False
    nuclear_circularity: str | None = None
    nuclear_compactness: str | None = None
    cell_area: str | None = None
    nuclear_texture: str | None = None
    x_position: str | None = None
    y_position: str | None = None
    z_position: str | None = None
    organoid_id: str | None = None
    ki67_intensity: str | None = None
    gh2ax_intensity: str | None = None
    tp53bp1_intensity: str | None = None
    extra_biomarkers: dict[str, str] = Field(default_factory=dict)


class MappingTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    description: str = ""
    mapping: ColumnMapping


class WellAnnotation(BaseModel):
    well_id: str
    cell_line: str = ""
    organoid_model: str = ""
    model_type: str = "2d_monolayer"
    compound: str = ""
    concentration: float | None = None
    concentration_unit: str = "nM"
    treatment_duration_h: float | None = None
    time_point: str = ""
    biological_replicate: str = "Rep1"
    technical_replicate: str = "1"
    condition: str = ""
    control_type: str = "treatment"
    notes: str = ""


class PlateMapSaveRequest(BaseModel):
    experiment_id: str
    dataset_id: str | None = None
    plate_id: str = "Plate_1"
    plate_format: Literal[96, 384] = 96
    wells: list[WellAnnotation]


class QCConfig(BaseModel):
    min_nuclear_area: float | None = None
    max_nuclear_area: float | None = None
    min_circularity: float | None = None
    max_dapi_saturation: float | None = None
    max_edu_saturation: float | None = None
    max_ph3_saturation: float | None = None
    max_cc3_saturation: float | None = None
    flag_doublets: bool = True
    doublet_area_iqr_factor: float = 3.0
    flag_fragments: bool = True
    fragment_area_percentile: float = 1.0
    min_cells_per_well: int = 50
    min_cells_per_field: int = 10
    outlier_field_zscore: float = 3.5
    exclude_missing_core: bool = True
    exclude_negative_dna: bool = True
    excluded_wells: list[str] = Field(default_factory=list)


class DNACalibrationRequest(BaseModel):
    dataset_id: str
    reference_wells: list[str] = Field(default_factory=list)
    use_qc_passed_only: bool = True
    manual_g1_peak: float | None = None
    manual_g2_peak: float | None = None
    manual_g1_cv: float | None = None
    n_bins: int = 160


class ThresholdEstimateRequest(BaseModel):
    dataset_id: str
    marker: Literal["edu", "ph3", "cc3"]
    transform: Literal["linear", "log10", "arcsinh"] = "arcsinh"
    cofactor: float = 150.0
    negative_control_wells: list[str] = Field(default_factory=list)
    positive_control_wells: list[str] = Field(default_factory=list)
    percentile: float = 99.0
    mad_k: float = 4.0
    use_qc_passed_only: bool = True


class MarkerThresholdConfig(BaseModel):
    marker: Literal["edu", "ph3", "cc3"]
    method: Literal["manual", "neg_control_percentile", "mad", "otsu", "gmm", "supervised_controls"] = "gmm"
    transform: Literal["linear", "log10", "arcsinh"] = "arcsinh"
    cofactor: float = 150.0
    threshold_transformed: float
    threshold_raw: float | None = None
    frozen: bool = True


class GateDefinition(BaseModel):
    id: str
    name: str
    gate_type: Literal["range", "rectangle", "polygon", "boolean"]
    x_feature: str | None = None
    y_feature: str | None = None
    x_transform: Literal["linear", "log10", "arcsinh"] = "linear"
    y_transform: Literal["linear", "log10", "arcsinh"] = "linear"
    x_cofactor: float = 150.0
    y_cofactor: float = 150.0
    x_min: float | None = None
    x_max: float | None = None
    y_min: float | None = None
    y_max: float | None = None
    polygon: list[tuple[float, float]] = Field(default_factory=list)
    parent_gate_id: str | None = None
    boolean_op: Literal["AND", "OR", "NOT"] | None = None
    operand_gate_ids: list[str] = Field(default_factory=list)
    color: str = "#0d9488"


class ClassificationConfig(BaseModel):
    sub_g1_max: float = 0.65
    g1_min: float = 0.70
    g1_max: float = 1.30
    g2_min: float = 1.65
    g2_max: float = 2.40
    polyploid_min: float = 2.45
    s_dna_min: float = 0.70
    s_dna_max: float = 2.45
    m_dna_min: float = 1.45
    m_dna_max: float = 2.60
    subdivide_s_phase: bool = True
    early_s_max: float = 1.25
    mid_s_max: float = 1.70
    detect_edu_low_stress: bool = False
    edu_low_factor: float = 0.65
    flag_fragmented_as_ambiguous: bool = True


class RunClassificationRequest(BaseModel):
    experiment_id: str
    dataset_id: str
    run_name: str = "Analysis Run"
    qc_config: QCConfig = Field(default_factory=QCConfig)
    reference_wells: list[str] = Field(default_factory=list)
    manual_g1_peak: float | None = None
    manual_g2_peak: float | None = None
    thresholds: dict[str, MarkerThresholdConfig]
    gates: list[GateDefinition] = Field(default_factory=list)
    classification_config: ClassificationConfig = Field(default_factory=ClassificationConfig)


class PlotRequest(BaseModel):
    dataset_id: str
    run_id: str | None = None
    x_feature: str
    y_feature: str | None = None
    x_transform: Literal["linear", "log10", "arcsinh"] = "linear"
    y_transform: Literal["linear", "log10", "arcsinh"] = "linear"
    x_cofactor: float = 150.0
    y_cofactor: float = 150.0
    wells: list[str] = Field(default_factory=list)
    use_qc_passed_only: bool = True
    max_points: int = 18000
    n_bins: int = 140
    gates: list[GateDefinition] = Field(default_factory=list)


class PharmacologyRequest(BaseModel):
    run_id: str
    endpoint: str = "pct_s"
    denominator: Literal["all_detected", "qc_passed", "non_apoptotic", "classifiable"] = "qc_passed"
    model: Literal["4pl", "3pl"] = "4pl"
    direction: Literal["auto", "decreasing", "increasing"] = "auto"
    compounds: list[str] = Field(default_factory=list)
    cell_lines: list[str] = Field(default_factory=list)
    absolute_threshold: float | None = None
    t0_wells: list[str] = Field(default_factory=list)
    t0_baseline_override: float | None = None


class CompareRunsRequest(BaseModel):
    run_ids: list[str] = Field(..., min_length=2)
    endpoint: str = "pct_s"
    denominator: Literal["all_detected", "qc_passed", "non_apoptotic", "classifiable"] = "qc_passed"


class FigureDataRequest(BaseModel):
    run_id: str
    figure_type: Literal[
        "overlaid_dna_histogram",
        "stacked_cell_cycle",
        "grouped_phase_bars",
        "redistribution_waterfall",
        "marker_distributions",
        "apoptosis_vs_proliferation",
        "potency_vs_emax",
        "phenotype_heatmap",
        "time_course",
    ]
    denominator: Literal["all_detected", "qc_passed", "non_apoptotic", "classifiable"] = "qc_passed"
    endpoint: str = "pct_s"
    marker: Literal["edu", "ph3", "cc3", "dna"] = "edu"
    max_groups: int = 12
    selected_compounds: list[str] = Field(default_factory=list)


class FigureExportRequest(FigureDataRequest):
    format: Literal["svg", "pdf", "png", "tiff"] = "svg"
    width_in: float = 8.5
    height_in: float = 5.2
    dpi: int = 300
    title_override: str | None = None
    x_label_override: str | None = None
    y_label_override: str | None = None
    font_size: int = 10
    show_error_bars: bool = True
    show_legend: bool = True
    background: str = "white"
    color_overrides: dict[str, str] = Field(default_factory=dict)


class GateTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    description: str = ""
    config: dict[str, Any]


class PhenotypingRequest(BaseModel):
    run_id: str
    embedding_method: Literal["pca", "umap", "diffusion_phate"] = "pca"
    cluster_method: Literal["hdbscan", "kmeans"] = "hdbscan"
    n_clusters: int = 6
    max_cells: int = 6000
    extra_features: list[str] = Field(default_factory=list)


class SupervisedMLRequest(BaseModel):
    run_id: str
    model_type: Literal["random_forest", "gradient_boosting"] = "random_forest"
    calibration_method: Literal["isotonic", "sigmoid"] = "isotonic"
    group_by: Literal["well", "biological_replicate"] = "well"
    max_cells: int = 10_000


class Organoid3DRequest(BaseModel):
    run_id: str
    core_radius_fraction: float = 0.55
    min_cells_per_organoid: int = 15
    n_depth_bins: int = 8


class InterpretationRequest(BaseModel):
    run_id: str
    denominator: Literal["all_detected", "qc_passed", "non_apoptotic", "classifiable"] = "qc_passed"
    pharmacology_endpoint: str = "pct_s"
