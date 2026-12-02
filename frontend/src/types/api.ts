export const POPULATION_COLORS: Record<string, string> = {
  'G0/G1': '#2563eb',
  S: '#16a34a',
  'Early S': '#4ade80',
  'Mid S': '#16a34a',
  'Late S': '#15803d',
  G2: '#ea580c',
  M: '#9333ea',
  'Apoptotic (CC3+)': '#dc2626',
  'Sub-G1': '#be185d',
  Polyploid: '#92400e',
  Intermediate_DNA_EdU_Neg: '#64748b',
  Marker_Conflict: '#475569',
  Ambiguous: '#94a3b8',
  Unclassified: '#94a3b8',
  QC_Failed: '#cbd5e1',
};

export interface Project {
  id: string;
  name: string;
  description: string;
  model_type: string;
  experiment_count?: number;
  dataset_count?: number;
  created_at: string;
  updated_at: string;
}

export interface Experiment {
  id: string;
  project_id: string;
  name: string;
  description: string;
  model_type: string;
  assay_notes: string;
  created_at: string;
  updated_at: string;
}

export interface ColumnMapping {
  plate_id: string | null;
  row: string | null;
  column: string | null;
  well_id: string | null;
  field_id: string | null;
  object_id: string | null;
  population_id: string | null;
  dapi_integrated: string | null;
  dapi_mean: string | null;
  edu_intensity: string | null;
  ph3_intensity: string | null;
  cc3_intensity: string | null;
  nuclear_area: string | null;
  nuclear_area_unit: 'px' | 'um2' | 'unknown';
  reconstruct_dapi_from_mean_and_px: boolean;
  allow_mean_dapi_fallback: boolean;
  is_3d_projected: boolean;
  nuclear_circularity: string | null;
  nuclear_compactness: string | null;
  cell_area: string | null;
  nuclear_texture: string | null;
  x_position: string | null;
  y_position: string | null;
  z_position: string | null;
  organoid_id: string | null;
  ki67_intensity: string | null;
  gh2ax_intensity: string | null;
  tp53bp1_intensity: string | null;
  extra_biomarkers: Record<string, string>;
}

export interface Dataset {
  id: string;
  project_id: string;
  experiment_id: string;
  name: string;
  source_filename: string;
  source_path: string;
  source_sha256: string;
  source_format: string;
  parquet_path: string;
  row_count: number;
  column_count: number;
  plate_format: number;
  plate_format_inferred: boolean;
  coordinate_base: number;
  columns: string[];
  metadata: Record<string, any>;
  parse_report: Record<string, any>;
  mapping: ColumnMapping;
  warnings: string[];
  unique_wells?: string[];
  created_at: string;
}

export interface WellAnnotation {
  well_id: string;
  cell_line: string;
  organoid_model: string;
  model_type: string;
  compound: string;
  concentration: number | null;
  concentration_unit: string;
  treatment_duration_h: number | null;
  time_point: string;
  biological_replicate: string;
  technical_replicate: string;
  condition: string;
  control_type: string;
  notes: string;
}

export interface PlateMap {
  id: string;
  experiment_id: string;
  dataset_id: string | null;
  plate_id: string;
  plate_format: 96 | 384;
  wells: WellAnnotation[];
  validation: {
    valid: boolean;
    plate_format: number;
    annotated_wells: number;
    reference_control_count: number;
    missing_from_map: string[];
    unmatched_in_data: string[];
    errors: string[];
    warnings: string[];
  };
  updated_at: string;
}

export interface QCConfig {
  min_nuclear_area: number | null;
  max_nuclear_area: number | null;
  min_circularity: number | null;
  max_dapi_saturation: number | null;
  max_edu_saturation: number | null;
  max_ph3_saturation: number | null;
  max_cc3_saturation: number | null;
  flag_doublets: boolean;
  doublet_area_iqr_factor: number;
  flag_fragments: boolean;
  fragment_area_percentile: number;
  min_cells_per_well: number;
  min_cells_per_field: number;
  outlier_field_zscore: number;
  exclude_missing_core: boolean;
  exclude_negative_dna: boolean;
  excluded_wells: string[];
}

export interface MarkerThresholdConfig {
  marker: 'edu' | 'ph3' | 'cc3';
  method: 'manual' | 'neg_control_percentile' | 'mad' | 'otsu' | 'gmm' | 'supervised_controls';
  transform: 'linear' | 'log10' | 'arcsinh';
  cofactor: number;
  threshold_transformed: number;
  threshold_raw: number | null;
  frozen: boolean;
}

export interface GateDefinition {
  id: string;
  name: string;
  gate_type: 'range' | 'rectangle' | 'polygon' | 'boolean';
  x_feature?: string | null;
  y_feature?: string | null;
  x_transform: 'linear' | 'log10' | 'arcsinh';
  y_transform: 'linear' | 'log10' | 'arcsinh';
  x_cofactor: number;
  y_cofactor: number;
  x_min?: number | null;
  x_max?: number | null;
  y_min?: number | null;
  y_max?: number | null;
  polygon: [number, number][];
  parent_gate_id?: string | null;
  boolean_op?: 'AND' | 'OR' | 'NOT' | null;
  operand_gate_ids: string[];
  color: string;
}

export interface ClassificationConfig {
  sub_g1_max: number;
  g1_min: number;
  g1_max: number;
  g2_min: number;
  g2_max: number;
  polyploid_min: number;
  s_dna_min: number;
  s_dna_max: number;
  m_dna_min: number;
  m_dna_max: number;
  subdivide_s_phase: boolean;
  early_s_max: number;
  mid_s_max: number;
  detect_edu_low_stress: boolean;
  edu_low_factor: number;
  flag_fragmented_as_ambiguous: boolean;
}

export interface AnalysisRun {
  id: string;
  experiment_id: string;
  dataset_id: string;
  version_number: number;
  name: string;
  software_version: string;
  status: string;
  qc_config: QCConfig;
  qc_summary: Record<string, any>;
  dna_calibration: Record<string, any>;
  thresholds: Record<string, MarkerThresholdConfig>;
  gates: GateDefinition[];
  classification_config: ClassificationConfig;
  classification_summary: Record<string, any>;
  classified_parquet_path: string;
  warnings: string[];
  created_at: string;
}
