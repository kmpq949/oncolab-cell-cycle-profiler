import type {
  AnalysisRun,
  ClassificationConfig,
  ColumnMapping,
  Dataset,
  Experiment,
  GateDefinition,
  MarkerThresholdConfig,
  PlateMap,
  Project,
  QCConfig,
  WellAnnotation,
} from '../types/api';

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || JSON.stringify(data);
    } catch {
      msg = await res.text();
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<any>('/api/health'),

  // Projects & Experiments
  listProjects: () => apiFetch<Project[]>('/api/projects'),
  createProject: (name: string, description: string, model_type = '2d_monolayer') =>
    apiFetch<Project>('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description, model_type }),
    }),
  listExperiments: (projectId?: string) =>
    apiFetch<Experiment[]>(projectId ? `/api/experiments?project_id=${encodeURIComponent(projectId)}` : '/api/experiments'),
  createExperiment: (project_id: string, name: string, description = '', model_type = '2d_monolayer') =>
    apiFetch<Experiment>('/api/experiments', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project_id, name, description, model_type }),
    }),

  // Import & Datasets
  previewImport: (file: File, opts?: { header_row?: number; data_start_row?: number; delimiter?: string }) => {
    const fd = new FormData();
    fd.append('file', file);
    if (opts?.header_row !== undefined) fd.append('header_row', String(opts.header_row));
    if (opts?.data_start_row !== undefined) fd.append('data_start_row', String(opts.data_start_row));
    if (opts?.delimiter) fd.append('delimiter', opts.delimiter);
    return apiFetch<any>('/api/import/preview', { method: 'POST', body: fd });
  },
  commitImport: (
    file: File,
    params: {
      project_id: string;
      experiment_id: string;
      dataset_name?: string;
      plate_format?: number;
      coordinate_base?: number;
      header_row?: number;
      data_start_row?: number;
      delimiter?: string;
    }
  ) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('project_id', params.project_id);
    fd.append('experiment_id', params.experiment_id);
    if (params.dataset_name) fd.append('dataset_name', params.dataset_name);
    if (params.plate_format !== undefined) fd.append('plate_format', String(params.plate_format));
    if (params.coordinate_base !== undefined) fd.append('coordinate_base', String(params.coordinate_base));
    if (params.header_row !== undefined) fd.append('header_row', String(params.header_row));
    if (params.data_start_row !== undefined) fd.append('data_start_row', String(params.data_start_row));
    if (params.delimiter) fd.append('delimiter', params.delimiter);
    return apiFetch<Dataset>('/api/import/commit', { method: 'POST', body: fd });
  },
  loadExample: (exampleKey: 'synthetic_96well' | 'synthetic_384well' | 'synthetic_3d_organoids') =>
    apiFetch<{ project_id: string; experiment_id: string; dataset: Dataset; plate_map: PlateMap | null }>(
      `/api/import/load-example?example_key=${encodeURIComponent(exampleKey)}`,
      { method: 'POST' }
    ),
  listDatasets: (experimentId?: string) =>
    apiFetch<Dataset[]>(experimentId ? `/api/datasets?experiment_id=${encodeURIComponent(experimentId)}` : '/api/datasets'),
  getDataset: (datasetId: string) => apiFetch<Dataset>(`/api/datasets/${encodeURIComponent(datasetId)}`),
  getDatasetRows: (datasetId: string, offset = 0, limit = 100, wellId?: string, runId?: string) => {
    const q = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (wellId) q.set('well_id', wellId);
    if (runId) q.set('run_id', runId);
    return apiFetch<{ total_rows: number; offset: number; limit: number; columns: string[]; rows: Record<string, any>[] }>(
      `/api/datasets/${encodeURIComponent(datasetId)}/rows?${q.toString()}`
    );
  },
  suggestMapping: (datasetId: string) => apiFetch<any>(`/api/datasets/${encodeURIComponent(datasetId)}/mapping/suggest`),
  saveMapping: (datasetId: string, mapping: ColumnMapping) =>
    apiFetch<any>(`/api/datasets/${encodeURIComponent(datasetId)}/mapping`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(mapping),
    }),
  setPlateFormat: (datasetId: string, plateFormat: 96 | 384, coordinateBase = 1) =>
    apiFetch<Dataset>(
      `/api/datasets/${encodeURIComponent(datasetId)}/plate-format?plate_format=${plateFormat}&coordinate_base=${coordinateBase}`,
      { method: 'PUT' }
    ),

  // Templates
  listMappingTemplates: () => apiFetch<any[]>('/api/templates/mappings'),
  saveMappingTemplate: (name: string, description: string, mapping: ColumnMapping) =>
    apiFetch<any>('/api/templates/mappings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description, mapping }),
    }),
  listGateTemplates: () => apiFetch<any[]>('/api/templates/gates'),
  saveGateTemplate: (name: string, description: string, config: Record<string, any>) =>
    apiFetch<any>('/api/templates/gates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description, config }),
    }),

  // Plate Maps
  getPlateMap: (datasetId?: string, experimentId?: string) => {
    const q = new URLSearchParams();
    if (datasetId) q.set('dataset_id', datasetId);
    if (experimentId) q.set('experiment_id', experimentId);
    return apiFetch<{ found: boolean; plate_map: PlateMap | null }>(`/api/plate-maps?${q.toString()}`);
  },
  savePlateMap: (payload: {
    experiment_id: string;
    dataset_id: string | null;
    plate_id: string;
    plate_format: 96 | 384;
    wells: WellAnnotation[];
  }) =>
    apiFetch<PlateMap>('/api/plate-maps', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  importPlateMapFile: (file: File, experimentId: string, datasetId: string | null, plateFormat: 96 | 384) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('experiment_id', experimentId);
    if (datasetId) fd.append('dataset_id', datasetId);
    fd.append('plate_format', String(plateFormat));
    return apiFetch<PlateMap>('/api/plate-maps/import', { method: 'POST', body: fd });
  },

  // QC, DNA Calibration, Thresholds, Plots, Assistant, Classification
  qcPreview: (datasetId: string, qcConfig: QCConfig) =>
    apiFetch<any>(`/api/analysis/qc-preview?dataset_id=${encodeURIComponent(datasetId)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(qcConfig),
    }),
  dnaCalibration: (payload: {
    dataset_id: string;
    reference_wells: string[];
    use_qc_passed_only?: boolean;
    manual_g1_peak?: number | null;
    manual_g2_peak?: number | null;
  }) =>
    apiFetch<any>('/api/analysis/dna-calibration', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  estimateThresholds: (payload: {
    dataset_id: string;
    marker: 'edu' | 'ph3' | 'cc3';
    transform: 'linear' | 'log10' | 'arcsinh';
    cofactor: number;
    negative_control_wells?: string[];
    positive_control_wells?: string[];
    percentile?: number;
    mad_k?: number;
  }) =>
    apiFetch<any>('/api/analysis/thresholds/estimate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getPlotData: (payload: {
    dataset_id: string;
    run_id?: string | null;
    x_feature: string;
    y_feature?: string | null;
    x_transform?: 'linear' | 'log10' | 'arcsinh';
    y_transform?: 'linear' | 'log10' | 'arcsinh';
    x_cofactor?: number;
    y_cofactor?: number;
    wells?: string[];
    use_qc_passed_only?: boolean;
    max_points?: number;
    gates?: GateDefinition[];
  }) =>
    apiFetch<any>('/api/analysis/plot', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  gateAssistant: (datasetId: string, runId?: string | null) => {
    const q = new URLSearchParams({ dataset_id: datasetId });
    if (runId) q.set('run_id', runId);
    return apiFetch<any>(`/api/analysis/gate-assistant?${q.toString()}`, { method: 'POST' });
  },
  runClassification: (payload: {
    experiment_id: string;
    dataset_id: string;
    run_name: string;
    qc_config: QCConfig;
    reference_wells: string[];
    manual_g1_peak?: number | null;
    manual_g2_peak?: number | null;
    thresholds: Record<string, MarkerThresholdConfig>;
    gates: GateDefinition[];
    classification_config: ClassificationConfig;
  }) =>
    apiFetch<AnalysisRun>('/api/analysis/classify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listRuns: (datasetId?: string) =>
    apiFetch<AnalysisRun[]>(datasetId ? `/api/analysis/runs?dataset_id=${encodeURIComponent(datasetId)}` : '/api/analysis/runs'),
  getRunSummaries: (runId: string, denominator = 'qc_passed') =>
    apiFetch<any>(`/api/analysis/runs/${encodeURIComponent(runId)}/summaries?denominator=${encodeURIComponent(denominator)}`),
  getWellInspector: (runId: string, wellId: string, denominator = 'qc_passed') =>
    apiFetch<any>(
      `/api/analysis/runs/${encodeURIComponent(runId)}/well/${encodeURIComponent(wellId)}?denominator=${encodeURIComponent(denominator)}`
    ),

  // Pharmacology
  fitPharmacology: (payload: {
    run_id: string;
    endpoint: string;
    denominator: string;
    model: '4pl' | '3pl';
    direction: 'auto' | 'decreasing' | 'increasing';
    absolute_threshold?: number | null;
    t0_wells?: string[];
    t0_baseline_override?: number | null;
  }) =>
    apiFetch<any>('/api/pharmacology/fit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Batch Multi-Plate Import
  commitBatchImport: (
    files: File[],
    params: { project_id: string; experiment_id: string; plate_format?: number; coordinate_base?: number }
  ) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('project_id', params.project_id);
    fd.append('experiment_id', params.experiment_id);
    if (params.plate_format !== undefined) fd.append('plate_format', String(params.plate_format));
    if (params.coordinate_base !== undefined) fd.append('coordinate_base', String(params.coordinate_base));
    return apiFetch<{ imported_count: number; error_count: number; datasets: Dataset[]; errors: any[] }>(
      '/api/import/commit-batch',
      { method: 'POST', body: fd }
    );
  },

  // Multi-Plate & Cross-Version Comparison
  compareRuns: (payload: { run_ids: string[]; endpoint: string; denominator: string }) =>
    apiFetch<any>('/api/analysis/compare-runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Scientific Figures Studio & Native Vector/High-DPI Export
  getFigureData: (payload: {
    run_id: string;
    figure_type: string;
    denominator: string;
    endpoint?: string;
    marker?: string;
    max_groups?: number;
  }) =>
    apiFetch<any>('/api/analysis/figures/data', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  downloadPublicationFigure: async (payload: {
    run_id: string;
    figure_type: string;
    denominator: string;
    endpoint?: string;
    marker?: string;
    format: 'svg' | 'pdf' | 'png' | 'tiff';
    width_in: number;
    height_in: number;
    dpi: number;
    title_override?: string | null;
    x_label_override?: string | null;
    y_label_override?: string | null;
    font_size: number;
    show_error_bars: boolean;
    show_legend: boolean;
    background: string;
    color_overrides?: Record<string, string>;
  }) => {
    const res = await fetch('/api/exports/figures/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(await res.text());
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `oncolab_${payload.figure_type}_${payload.run_id.slice(0, 8)}.${payload.format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Phase 6: Exploratory Phenotyping, Calibrated ML, 3D Organoids, Interpretation & Manifest
  moduleManifest: () => apiFetch<any>('/api/module-manifest'),
  runPhenotyping: (payload: {
    run_id: string;
    embedding_method: 'pca' | 'umap' | 'diffusion_phate';
    cluster_method: 'hdbscan' | 'kmeans';
    n_clusters?: number;
    max_cells?: number;
  }) =>
    apiFetch<any>('/api/analysis/phenotyping', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  evaluateML: (payload: {
    run_id: string;
    model_type: 'random_forest' | 'gradient_boosting';
    calibration_method: 'isotonic' | 'sigmoid';
    group_by: 'well' | 'biological_replicate';
  }) =>
    apiFetch<any>('/api/analysis/ml-evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  analyzeOrganoids3D: (payload: {
    run_id: string;
    core_radius_fraction?: number;
    min_cells_per_organoid?: number;
    n_depth_bins?: number;
  }) =>
    apiFetch<any>('/api/analysis/organoids-3d', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  interpretRun: (payload: { run_id: string; denominator: string; pharmacology_endpoint?: string }) =>
    apiFetch<any>('/api/analysis/interpret', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
