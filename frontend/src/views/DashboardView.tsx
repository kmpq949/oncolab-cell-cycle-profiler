import React, { useState } from 'react';
import { Database, FlaskConical, FolderPlus, Layers, Play, ShieldAlert } from 'lucide-react';
import { api } from '../api/client';
import type { AnalysisRun, Dataset, Experiment, Project } from '../types/api';

interface DashboardViewProps {
  projects: Project[];
  experiments: Experiment[];
  datasets: Dataset[];
  runs: AnalysisRun[];
  activeProject: Project | null;
  activeExperiment: Experiment | null;
  activeDataset: Dataset | null;
  activeRun: AnalysisRun | null;
  onSelectProject: (p: Project) => void;
  onSelectExperiment: (e: Experiment) => void;
  onSelectDataset: (d: Dataset) => void;
  onSelectRun: (r: AnalysisRun) => void;
  onRefresh: () => Promise<void>;
  onLoadedExample: (res: any) => Promise<void>;
  onNavigate: (tab: string) => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  projects,
  experiments,
  datasets,
  runs,
  activeProject,
  activeExperiment,
  activeDataset,
  activeRun,
  onSelectProject,
  onSelectExperiment,
  onSelectDataset,
  onSelectRun,
  onRefresh,
  onLoadedExample,
  onNavigate,
}) => {
  const [projName, setProjName] = useState('');
  const [projDesc, setProjDesc] = useState('');
  const [projModel, setProjModel] = useState('2d_monolayer');
  const [expName, setExpName] = useState('');
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projName.trim()) return;
    setBusy(true);
    setStatusMsg('');
    try {
      const p = await api.createProject(projName.trim(), projDesc.trim(), projModel);
      const ex = await api.createExperiment(p.id, `${projName.trim()} — Exp 1`, 'Primary experiment', projModel);
      setProjName('');
      setProjDesc('');
      await onRefresh();
      onSelectProject(p);
      onSelectExperiment(ex);
      setStatusMsg(`Created project "${p.name}" and default experiment.`);
    } catch (err: any) {
      setStatusMsg(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateExperiment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject || !expName.trim()) return;
    setBusy(true);
    try {
      const ex = await api.createExperiment(activeProject.id, expName.trim(), '', activeProject.model_type);
      setExpName('');
      await onRefresh();
      onSelectExperiment(ex);
      setStatusMsg(`Created experiment "${ex.name}".`);
    } catch (err: any) {
      setStatusMsg(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleLoadExample = async (key: 'synthetic_96well' | 'synthetic_384well' | 'synthetic_3d_organoids') => {
    setBusy(true);
    setStatusMsg(`Loading ${key} synthetic Harmony fixture...`);
    try {
      const res = await api.loadExample(key);
      await onLoadedExample(res);
      setStatusMsg(`Loaded ${res.dataset.name} (${res.dataset.row_count.toLocaleString()} single cells).`);
    } catch (err: any) {
      setStatusMsg(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Research Use Only Banner */}
      <div className="flex items-start gap-3 rounded-lg border border-amber-300/80 dark:border-amber-700/70 bg-amber-50/90 dark:bg-amber-950/30 p-3.5 text-xs text-amber-950 dark:text-amber-200">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
        <div>
          <span className="font-semibold">Research Use Only (RUO) — v0.3.0 Complete Release:</span>{' '}
          Designed for local-first in vitro oncology high-content microscopy analysis (Revvity/PerkinElmer Operetta Harmony TXT exports).
          All data remains strictly on local storage with zero external telemetry or cloud transmission.
        </div>
      </div>

      {/* Quick Start Synthetic Examples */}
      <div className="sci-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <FlaskConical className="h-4 w-4 text-teal-600" />
              Rapid Evaluation — Bundled Synthetic Harmony TXT Assays
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
              Load clearly labeled synthetic Harmony-style single-cell TXT exports (2D 96-well, 2D 384-well, or 3D Patient-Derived Organoids with X/Y/Z spatial coordinates) to evaluate every workflow module immediately.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleLoadExample('synthetic_96well')}
              className="sci-btn-primary"
            >
              <Play className="h-3.5 w-3.5" /> 96-Well 2D Assay (~21.7k cells)
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleLoadExample('synthetic_384well')}
              className="sci-btn-secondary"
            >
              <Play className="h-3.5 w-3.5" /> 384-Well 2D Assay (~39.9k cells)
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleLoadExample('synthetic_3d_organoids')}
              className="sci-btn-secondary"
            >
              <Play className="h-3.5 w-3.5" /> 3D Organoid PDO Assay (~5.3k cells)
            </button>
          </div>
        </div>
        {statusMsg && (
          <div className="mt-3 text-xs font-medium text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/40 px-3 py-2 rounded">
            {statusMsg}
          </div>
        )}
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="sci-card p-4">
          <div className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">Projects</div>
          <div className="text-2xl font-bold text-navy-900 dark:text-white mt-1">{projects.length}</div>
          <div className="text-xs text-slate-500 mt-1 truncate">
            Active: {activeProject?.name || 'None selected'}
          </div>
        </div>
        <div className="sci-card p-4">
          <div className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">Datasets (Parquet)</div>
          <div className="text-2xl font-bold text-navy-900 dark:text-white mt-1">{datasets.length}</div>
          <div className="text-xs text-slate-500 mt-1 truncate">
            Active: {activeDataset ? `${activeDataset.row_count.toLocaleString()} cells (${activeDataset.plate_format || '?'}-well)` : 'None'}
          </div>
        </div>
        <div className="sci-card p-4">
          <div className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">Analysis Runs</div>
          <div className="text-2xl font-bold text-navy-900 dark:text-white mt-1">{runs.length}</div>
          <div className="text-xs text-slate-500 mt-1 truncate">
            Latest: {activeRun ? `v${activeRun.version_number} — ${activeRun.name}` : 'Not classified yet'}
          </div>
        </div>
        <div className="sci-card p-4 flex flex-col justify-between">
          <div className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">Next Step</div>
          <div className="mt-2">
            {!activeDataset ? (
              <button type="button" onClick={() => onNavigate('import')} className="sci-btn-primary w-full">
                Import Harmony TXT
              </button>
            ) : !activeRun ? (
              <button type="button" onClick={() => onNavigate('gating')} className="sci-btn-primary w-full">
                Continue to Gating &amp; Classification
              </button>
            ) : (
              <button type="button" onClick={() => onNavigate('plate_viewer')} className="sci-btn-primary w-full">
                Inspect Plate Heatmap &amp; Results
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Project & Experiment Management */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="sci-card p-5 space-y-4">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <FolderPlus className="h-4 w-4 text-teal-600" /> Create New Project
          </h3>
          <form onSubmit={handleCreateProject} className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">Project Name</label>
              <input
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
                placeholder="e.g., CDK4/6i Cell Cycle Screen — MDA-MB-231"
                className="sci-input"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">Biological Model Type</label>
                <select value={projModel} onChange={(e) => setProjModel(e.target.value)} className="sci-input">
                  <option value="2d_monolayer">2D Cell Monolayer</option>
                  <option value="3d_spheroid">3D Spheroid</option>
                  <option value="pdo_organoid">Patient-Derived Organoid (PDO)</option>
                  <option value="other_3d">Other 3D Multicellular Model</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">Description</label>
                <input
                  value={projDesc}
                  onChange={(e) => setProjDesc(e.target.value)}
                  placeholder="Optional study notes"
                  className="sci-input"
                />
              </div>
            </div>
            <button type="submit" disabled={busy} className="sci-btn-primary">
              Create Project
            </button>
          </form>

          <div className="pt-3 border-t border-slate-200 dark:border-slate-700">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">Existing Projects</h4>
            <div className="space-y-1.5 max-h-52 overflow-auto">
              {projects.length === 0 && (
                <div className="text-xs text-slate-500">No saved projects yet. Create one or load a synthetic example above.</div>
              )}
              {projects.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onSelectProject(p)}
                  className={`w-full text-left px-3 py-2 rounded-md border text-xs transition-colors ${
                    activeProject?.id === p.id
                      ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/40 text-teal-900 dark:text-teal-100'
                      : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-navy-800'
                  }`}
                >
                  <div className="font-semibold flex justify-between">
                    <span>{p.name}</span>
                    <span className="text-[11px] font-normal text-slate-500">{p.dataset_count ?? 0} datasets</span>
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">{p.model_type} • {p.description || 'No description'}</div>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="sci-card p-5 space-y-4">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Database className="h-4 w-4 text-teal-600" /> Experiments, Datasets &amp; Saved Runs
          </h3>

          {activeProject && (
            <form onSubmit={handleCreateExperiment} className="flex gap-2">
              <input
                value={expName}
                onChange={(e) => setExpName(e.target.value)}
                placeholder={`New experiment in ${activeProject.name}...`}
                className="sci-input"
              />
              <button type="submit" disabled={busy || !expName.trim()} className="sci-btn-secondary shrink-0">
                Add Experiment
              </button>
            </form>
          )}

          <div className="grid grid-cols-1 gap-3">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Experiments</div>
              <div className="space-y-1 max-h-28 overflow-auto">
                {experiments.map((ex) => (
                  <button
                    key={ex.id}
                    type="button"
                    onClick={() => onSelectExperiment(ex)}
                    className={`w-full text-left px-2.5 py-1.5 rounded border text-xs ${
                      activeExperiment?.id === ex.id
                        ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/40 font-medium'
                        : 'border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    {ex.name}
                  </button>
                ))}
                {experiments.length === 0 && <div className="text-xs text-slate-400">Select or create a project.</div>}
              </div>
            </div>

            <div>
              <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1.5 flex items-center gap-1.5">
                <Layers className="h-3.5 w-3.5" /> Imported Datasets
              </div>
              <div className="space-y-1 max-h-32 overflow-auto">
                {datasets.map((ds) => (
                  <button
                    key={ds.id}
                    type="button"
                    onClick={() => onSelectDataset(ds)}
                    className={`w-full text-left px-2.5 py-1.5 rounded border text-xs flex justify-between items-center ${
                      activeDataset?.id === ds.id
                        ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/40 font-medium'
                        : 'border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    <span className="truncate">{ds.name} ({ds.source_filename})</span>
                    <span className="font-mono text-[11px] text-slate-500 ml-2 shrink-0">
                      {ds.row_count.toLocaleString()} cells • {ds.plate_format || '?'}-well
                    </span>
                  </button>
                ))}
                {datasets.length === 0 && <div className="text-xs text-slate-400">No datasets imported yet.</div>}
              </div>
            </div>

            {runs.length > 0 && (
              <div>
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Saved Analysis Runs</div>
                <div className="space-y-1 max-h-28 overflow-auto">
                  {runs.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => onSelectRun(r)}
                      className={`w-full text-left px-2.5 py-1.5 rounded border text-xs flex justify-between ${
                        activeRun?.id === r.id
                          ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/40 font-medium'
                          : 'border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      <span>v{r.version_number}: {r.name}</span>
                      <span className="text-[11px] text-slate-500">
                        {r.classification_summary?.qc_passed_cells?.toLocaleString()} QC-passed
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
