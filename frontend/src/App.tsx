import React, { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  BookOpen,
  Box,
  Brain,
  Download,
  FlaskConical,
  GitCompare,
  Grid,
  Grid3X3,
  LayoutDashboard,
  Moon,
  Sliders,
  Sun,
  TrendingDown,
  Upload,
} from 'lucide-react';
import { api } from './api/client';
import type {
  AnalysisRun,
  ClassificationConfig,
  Dataset,
  Experiment,
  GateDefinition,
  MarkerThresholdConfig,
  PlateMap,
  Project,
  QCConfig,
} from './types/api';
import { ComparisonView } from './views/ComparisonView';
import { DashboardView } from './views/DashboardView';
import { ExportAndHistoryView } from './views/ExportAndHistoryView';
import { ImportMappingView } from './views/ImportMappingView';
import { InterpretationView } from './views/InterpretationView';
import { Organoid3DSpatialView } from './views/Organoid3DSpatialView';
import { PharmacologyView } from './views/PharmacologyView';
import { PhenotypingAndMLView } from './views/PhenotypingAndMLView';
import { PlateMapDesignerView } from './views/PlateMapDesignerView';
import { PlateViewerAndAnalysisView } from './views/PlateViewerAndAnalysisView';
import { QCAndCalibrationView } from './views/QCAndCalibrationView';
import { ScientificFiguresView } from './views/ScientificFiguresView';
import { ThresholdsAndGatingView } from './views/ThresholdsAndGatingView';

const DEFAULT_QC: QCConfig = {
  min_nuclear_area: null,
  max_nuclear_area: null,
  min_circularity: null,
  max_dapi_saturation: null,
  max_edu_saturation: null,
  max_ph3_saturation: null,
  max_cc3_saturation: null,
  flag_doublets: true,
  doublet_area_iqr_factor: 3.0,
  flag_fragments: true,
  fragment_area_percentile: 1.0,
  min_cells_per_well: 50,
  min_cells_per_field: 10,
  outlier_field_zscore: 3.5,
  exclude_missing_core: true,
  exclude_negative_dna: true,
  excluded_wells: [],
};

const DEFAULT_CLASSIFICATION_CFG: ClassificationConfig = {
  sub_g1_max: 0.65,
  g1_min: 0.70,
  g1_max: 1.30,
  g2_min: 1.65,
  g2_max: 2.40,
  polyploid_min: 2.45,
  s_dna_min: 0.70,
  s_dna_max: 2.45,
  m_dna_min: 1.45,
  m_dna_max: 2.60,
  subdivide_s_phase: true,
  early_s_max: 1.25,
  mid_s_max: 1.70,
  detect_edu_low_stress: false,
  edu_low_factor: 0.65,
  flag_fragmented_as_ambiguous: true,
};

const WORKFLOW_STEPS = [
  { id: 'import', label: 'Import' },
  { id: 'plate_map', label: 'Plate Mapping' },
  { id: 'qc_calibration', label: 'QC & Calibration' },
  { id: 'gating', label: 'Gating & Classification' },
  { id: 'plate_viewer', label: 'Visualization' },
  { id: 'pharmacology', label: 'Pharmacology' },
  { id: 'export', label: 'Export' },
];

export const App: React.FC = () => {
  const [darkMode, setDarkMode] = useState(false);
  const [activeTab, setActiveTab] = useState('dashboard');
  const [healthInfo, setHealthInfo] = useState<any | null>(null);

  const [projects, setProjects] = useState<Project[]>([]);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [allRuns, setAllRuns] = useState<AnalysisRun[]>([]);

  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [activeExperiment, setActiveExperiment] = useState<Experiment | null>(null);
  const [activeDataset, setActiveDataset] = useState<Dataset | null>(null);
  const [plateMap, setPlateMap] = useState<PlateMap | null>(null);
  const [activeRun, setActiveRun] = useState<AnalysisRun | null>(null);

  // Shared analysis pipeline state
  const [qcConfig, setQcConfig] = useState<QCConfig>(DEFAULT_QC);
  const [referenceWells, setReferenceWells] = useState<string[]>([]);
  const [dnaCalibration, setDnaCalibration] = useState<any | null>(null);
  const [manualG1, setManualG1] = useState<number | null>(null);
  const [manualG2, setManualG2] = useState<number | null>(null);
  const [thresholds, setThresholds] = useState<Record<string, MarkerThresholdConfig>>({});
  const [classificationConfig, setClassificationConfig] = useState<ClassificationConfig>(DEFAULT_CLASSIFICATION_CFG);
  const [gates, setGates] = useState<GateDefinition[]>([]);
  const [denominator, setDenominator] = useState('qc_passed');

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
  }, [darkMode]);

  const refreshWorkspace = async () => {
    const [h, projs, exps, dss, fetchedRuns] = await Promise.all([
      api.health(),
      api.listProjects(),
      api.listExperiments(),
      api.listDatasets(),
      api.listRuns(),
    ]);
    setHealthInfo(h);
    setProjects(projs);
    setExperiments(exps);
    setDatasets(dss);
    setRuns(fetchedRuns);
    setAllRuns(fetchedRuns);
    if (!activeProject && projs.length > 0) setActiveProject(projs[0]);
    if (!activeExperiment && exps.length > 0) setActiveExperiment(exps[0]);
    if (!activeDataset && dss.length > 0) {
      const fullDs = await api.getDataset(dss[0].id);
      setActiveDataset(fullDs);
    }
    if (!activeRun && fetchedRuns.length > 0) setActiveRun(fetchedRuns[0]);
  };

  useEffect(() => {
    refreshWorkspace().catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeDatasetId = activeDataset?.id;
  const activeDatasetExpId = activeDataset?.experiment_id;
  useEffect(() => {
    if (!activeDatasetId) return;
    api
      .getPlateMap(activeDatasetId, activeDatasetExpId)
      .then((res) => setPlateMap(res.plate_map))
      .catch(() => setPlateMap(null));
    api
      .listRuns(activeDatasetId)
      .then((r) => {
        setRuns(r);
        setActiveRun(r[0] || null);
      })
      .catch(() => {});
  }, [activeDatasetId, activeDatasetExpId]);

  const handleSelectDataset = async (ds: Dataset) => {
    const full = await api.getDataset(ds.id);
    setActiveDataset(full);
    setDnaCalibration(null);
    setReferenceWells([]);
    setThresholds({});
    setGates([]);
  };

  const handleLoadedExample = async (res: any) => {
    await refreshWorkspace();
    const fullDs = await api.getDataset(res.dataset.id);
    const projs = await api.listProjects();
    const exps = await api.listExperiments();
    setProjects(projs);
    setExperiments(exps);
    setActiveProject(projs.find((p) => p.id === res.project_id) || projs[0] || null);
    setActiveExperiment(exps.find((e) => e.id === res.experiment_id) || exps[0] || null);
    setActiveDataset(fullDs);
    setPlateMap(res.plate_map || null);
    setDnaCalibration(null);
    setReferenceWells([]);
    setThresholds({});
    setActiveRun(null);
    setActiveTab('import');
  };

  const navSections = [
    {
      title: 'Workspace',
      items: [
        { id: 'dashboard', label: 'Dashboard & Projects', icon: LayoutDashboard },
        { id: 'import', label: 'Import & Marker Map', icon: Upload },
      ],
    },
    {
      title: 'Analysis',
      items: [
        { id: 'plate_map', label: 'Plate Map Designer', icon: Grid },
        { id: 'qc_calibration', label: 'QC & DNA Calibration', icon: Activity },
        { id: 'gating', label: 'Thresholds & Gating Studio', icon: Sliders },
        { id: 'plate_viewer', label: 'Plate Viewer & Populations', icon: Grid3X3 },
        { id: 'pharmacology', label: 'Pharmacology (4PL/3PL)', icon: TrendingDown },
      ],
    },
    {
      title: 'Advanced & 3D',
      items: [
        { id: 'phenotyping', label: 'Phenotyping & ML', icon: Brain },
        { id: 'organoids_3d', label: '3D Organoid Spatial', icon: Box },
        { id: 'interpret', label: 'Scientific Brief', icon: BookOpen },
      ],
    },
    {
      title: 'Results & Settings',
      items: [
        { id: 'figures', label: 'Scientific Figures Studio', icon: BarChart3 },
        { id: 'compare', label: 'Multi-Plate Comparison', icon: GitCompare },
        { id: 'export', label: 'Export Center & History', icon: Download },
      ],
    },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-navy-950 text-slate-900 dark:text-slate-100">
      {/* Top Scientific Header */}
      <header className="sticky top-0 z-30 bg-navy-900 text-white border-b border-slate-800 px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="h-8 w-8 rounded-md bg-teal-600 flex items-center justify-center shadow">
            <FlaskConical className="h-4 w-4 text-white" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight leading-tight">
              OncoLab Studio — Cell Cycle &amp; Apoptosis Profiler
            </div>
            <div className="text-[11px] text-slate-300">
              v0.3.0 • Local-First High-Content Screening Analysis
            </div>
          </div>
          <span className="ml-2 px-2 py-0.5 rounded bg-amber-500/20 border border-amber-400/50 text-amber-200 text-[10px] font-semibold uppercase tracking-wider">
            Research Use Only
          </span>
        </div>

        <div className="flex items-center gap-3 text-xs">
          {activeDataset && (
            <div className="hidden md:flex items-center gap-2 px-2.5 py-1 rounded bg-navy-800 border border-slate-700">
              <span className="text-slate-400">Dataset:</span>
              <span className="font-semibold text-teal-300 truncate max-w-[200px]">{activeDataset.name}</span>
              <span className="text-slate-400">({activeDataset.row_count.toLocaleString()} cells)</span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setDarkMode((d) => !d)}
            className="p-1.5 rounded bg-navy-800 hover:bg-navy-700 border border-slate-700 text-slate-200"
            title="Toggle Light / Dark Mode"
          >
            {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </header>

      {/* Workflow Stepper Indicator */}
      <div className="bg-white dark:bg-navy-900 border-b border-slate-200 dark:border-slate-800 px-4 py-1.5 overflow-x-auto">
        <div className="flex items-center gap-1.5 text-[11px] whitespace-nowrap">
          <span className="font-semibold text-slate-400 uppercase mr-1">Workflow:</span>
          {WORKFLOW_STEPS.map((st, idx) => (
            <React.Fragment key={st.id}>
              <button
                type="button"
                onClick={() => setActiveTab(st.id)}
                className={`px-2 py-0.5 rounded-full font-medium transition-colors ${
                  activeTab === st.id
                    ? 'bg-teal-600 text-white'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-navy-800'
                }`}
              >
                {idx + 1}. {st.label}
              </button>
              {idx < WORKFLOW_STEPS.length - 1 && <span className="text-slate-300 dark:text-slate-600">→</span>}
            </React.Fragment>
          ))}
        </div>
      </div>

      {/* Main Layout */}
      <div className="flex-1 flex min-h-0">
        {/* Sidebar */}
        <aside className="w-56 shrink-0 bg-white dark:bg-navy-900 border-r border-slate-200 dark:border-slate-800 p-3 hidden md:flex flex-col justify-between">
          <nav className="space-y-4">
            {navSections.map((sec) => (
              <div key={sec.title}>
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-2 mb-1.5">
                  {sec.title}
                </div>
                <div className="space-y-0.5">
                  {sec.items.map((item) => {
                    const Icon = item.icon;
                    const active = activeTab === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setActiveTab(item.id)}
                        className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-md text-xs font-medium transition-colors ${
                          active
                            ? 'bg-teal-50 dark:bg-teal-950/50 text-teal-800 dark:text-teal-200 border-l-2 border-teal-600'
                            : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-navy-800'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>

          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 text-[10px] text-slate-500 space-y-1">
            <div className="font-semibold text-slate-600 dark:text-slate-400">Localhost Security</div>
            <div>Bound to 127.0.0.1 • Zero telemetry • Offline runtime</div>
          </div>
        </aside>

        {/* Main Workspace Content */}
        <main className="flex-1 p-4 lg:p-6 overflow-auto max-w-[1600px] mx-auto w-full">
          {activeTab === 'dashboard' && (
            <DashboardView
              projects={projects}
              experiments={experiments}
              datasets={datasets}
              runs={runs}
              activeProject={activeProject}
              activeExperiment={activeExperiment}
              activeDataset={activeDataset}
              activeRun={activeRun}
              onSelectProject={setActiveProject}
              onSelectExperiment={setActiveExperiment}
              onSelectDataset={handleSelectDataset}
              onSelectRun={setActiveRun}
              onRefresh={refreshWorkspace}
              onLoadedExample={handleLoadedExample}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'import' && (
            <ImportMappingView
              activeProject={activeProject}
              activeExperiment={activeExperiment}
              activeDataset={activeDataset}
              onDatasetReady={async (ds) => {
                await refreshWorkspace();
                await handleSelectDataset(ds);
              }}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'plate_map' && (
            <PlateMapDesignerView
              activeExperiment={activeExperiment}
              activeDataset={activeDataset}
              plateMap={plateMap}
              onPlateMapSaved={setPlateMap}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'qc_calibration' && (
            <QCAndCalibrationView
              activeDataset={activeDataset}
              plateMap={plateMap}
              qcConfig={qcConfig}
              onChangeQcConfig={setQcConfig}
              referenceWells={referenceWells}
              onChangeReferenceWells={setReferenceWells}
              dnaCalibration={dnaCalibration}
              onDnaCalibrationReady={(cal, mg1, mg2) => {
                setDnaCalibration(cal);
                setManualG1(mg1);
                setManualG2(mg2);
              }}
              classificationConfig={classificationConfig}
              onChangeClassificationConfig={setClassificationConfig}
              darkMode={darkMode}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'gating' && (
            <ThresholdsAndGatingView
              activeExperiment={activeExperiment}
              activeDataset={activeDataset}
              activeRun={activeRun}
              qcConfig={qcConfig}
              referenceWells={referenceWells}
              manualG1={manualG1}
              manualG2={manualG2}
              thresholds={thresholds}
              onChangeThresholds={setThresholds}
              classificationConfig={classificationConfig}
              onChangeClassificationConfig={setClassificationConfig}
              gates={gates}
              onChangeGates={setGates}
              onClassificationComplete={async (run) => {
                setActiveRun(run);
                if (activeDataset) {
                  setRuns(await api.listRuns(activeDataset.id));
                }
                setAllRuns(await api.listRuns());
              }}
              darkMode={darkMode}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'plate_viewer' && (
            <PlateViewerAndAnalysisView
              activeDataset={activeDataset}
              activeRun={activeRun}
              denominator={denominator}
              onChangeDenominator={setDenominator}
              darkMode={darkMode}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'pharmacology' && (
            <PharmacologyView
              activeRun={activeRun}
              denominator={denominator}
              darkMode={darkMode}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === 'figures' && (
            <ScientificFiguresView
              activeRun={activeRun}
              denominator={denominator}
              darkMode={darkMode}
            />
          )}

          {activeTab === 'compare' && (
            <ComparisonView
              allRuns={allRuns}
              denominator={denominator}
              darkMode={darkMode}
            />
          )}

          {activeTab === 'phenotyping' && (
            <PhenotypingAndMLView activeRun={activeRun} darkMode={darkMode} />
          )}

          {activeTab === 'organoids_3d' && (
            <Organoid3DSpatialView activeRun={activeRun} darkMode={darkMode} />
          )}

          {activeTab === 'interpret' && (
            <InterpretationView activeRun={activeRun} denominator={denominator} />
          )}

          {activeTab === 'export' && (
            <ExportAndHistoryView
              activeProject={activeProject}
              activeRun={activeRun}
              runs={runs}
              denominator={denominator}
              onSelectRun={setActiveRun}
              healthInfo={healthInfo}
            />
          )}
        </main>
      </div>
    </div>
  );
};

export default App;
