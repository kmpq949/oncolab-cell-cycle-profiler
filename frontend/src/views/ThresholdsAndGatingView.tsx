import React, { useEffect, useMemo, useState } from 'react';
import { Play, Plus, RotateCcw, RotateCw, Save, Sparkles, Sliders, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import {
  POPULATION_COLORS,
  type AnalysisRun,
  type ClassificationConfig,
  type Dataset,
  type Experiment,
  type GateDefinition,
  type MarkerThresholdConfig,
  type QCConfig,
} from '../types/api';

interface ThresholdsAndGatingViewProps {
  activeExperiment: Experiment | null;
  activeDataset: Dataset | null;
  activeRun: AnalysisRun | null;
  qcConfig: QCConfig;
  referenceWells: string[];
  manualG1: number | null;
  manualG2: number | null;
  thresholds: Record<string, MarkerThresholdConfig>;
  onChangeThresholds: (t: Record<string, MarkerThresholdConfig>) => void;
  classificationConfig: ClassificationConfig;
  onChangeClassificationConfig: (c: ClassificationConfig) => void;
  gates: GateDefinition[];
  onChangeGates: (g: GateDefinition[]) => void;
  onClassificationComplete: (run: AnalysisRun) => Promise<void>;
  darkMode: boolean;
  onNavigate: (tab: string) => void;
}

const BIVARIATE_PRESETS: { label: string; x: string; y: string; xt: 'linear' | 'arcsinh'; yt: 'linear' | 'arcsinh' }[] = [
  { label: 'Calibrated DNA vs EdU', x: '_dna_norm', y: 'edu', xt: 'linear', yt: 'arcsinh' },
  { label: 'Calibrated DNA vs Phospho-H3', x: '_dna_norm', y: 'ph3', xt: 'linear', yt: 'arcsinh' },
  { label: 'Calibrated DNA vs Cleaved Caspase-3', x: '_dna_norm', y: 'cc3', xt: 'linear', yt: 'arcsinh' },
  { label: 'EdU vs Phospho-H3', x: 'edu', y: 'ph3', xt: 'arcsinh', yt: 'arcsinh' },
  { label: 'EdU vs Cleaved Caspase-3', x: 'edu', y: 'cc3', xt: 'arcsinh', yt: 'arcsinh' },
  { label: 'Nuclear Area vs Calibrated DNA', x: '_dna_norm', y: 'nuclear_area', xt: 'linear', yt: 'linear' },
  { label: 'Nuclear Circularity vs Calibrated DNA', x: '_dna_norm', y: 'nuclear_circularity', xt: 'linear', yt: 'linear' },
];

export const ThresholdsAndGatingView: React.FC<ThresholdsAndGatingViewProps> = ({
  activeExperiment,
  activeDataset,
  activeRun,
  qcConfig,
  referenceWells,
  manualG1,
  manualG2,
  thresholds,
  onChangeThresholds,
  classificationConfig,
  onChangeClassificationConfig,
  gates,
  onChangeGates,
  onClassificationComplete,
  darkMode,
  onNavigate,
}) => {
  const [selectedMarker, setSelectedMarker] = useState<'edu' | 'ph3' | 'cc3'>('edu');
  const [markerEstimates, setMarkerEstimates] = useState<Record<string, any>>({});
  const [transform, setTransform] = useState<'linear' | 'log10' | 'arcsinh'>('arcsinh');
  const [cofactor, setCofactor] = useState<number>(150);

  // FlowJo-style bivariate workspace state
  const [xFeature, setXFeature] = useState('_dna_norm');
  const [yFeature, setYFeature] = useState('edu');
  const [xTransform, setXTransform] = useState<'linear' | 'log10' | 'arcsinh'>('linear');
  const [yTransform, setYTransform] = useState<'linear' | 'log10' | 'arcsinh'>('arcsinh');
  const [renderMode, setRenderMode] = useState<'scatter' | 'density'>('scatter');
  const [wellFilter, setWellFilter] = useState<string>('');
  const [plotPayload, setPlotPayload] = useState<any | null>(null);

  // Undo / Redo for gates
  const [undoStack, setUndoStack] = useState<GateDefinition[][]>([]);
  const [redoStack, setRedoStack] = useState<GateDefinition[][]>([]);
  const [gateTemplateName, setGateTemplateName] = useState('');
  const [gateTemplates, setGateTemplates] = useState<any[]>([]);

  // Assistant report
  const [assistantReport, setAssistantReport] = useState<any | null>(null);
  const [runName, setRunName] = useState('Cell Cycle & Apoptosis Run');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    api.listGateTemplates().then(setGateTemplates).catch(() => {});
  }, []);

  const estimateAllMarkers = async () => {
    if (!activeDataset) return;
    setBusy(true);
    setMsg('');
    try {
      const nextEst: Record<string, any> = {};
      const nextThr: Record<string, MarkerThresholdConfig> = { ...thresholds };
      for (const m of ['edu', 'ph3', 'cc3'] as const) {
        try {
          const est = await api.estimateThresholds({
            dataset_id: activeDataset.id,
            marker: m,
            transform,
            cofactor,
          });
          nextEst[m] = est;
          const recMethod = est.recommended_method;
          const cand = est.candidates[recMethod];
          nextThr[m] = {
            marker: m,
            method: recMethod,
            transform,
            cofactor,
            threshold_transformed: cand.threshold_transformed,
            threshold_raw: cand.threshold_raw,
            frozen: true,
          };
        } catch {
          // Marker may be unmapped
        }
      }
      setMarkerEstimates(nextEst);
      onChangeThresholds(nextThr);
      setMsg('Estimated candidate thresholds across EdU, pH3, and Cleaved Caspase-3. Review and adjust before freezing.');
    } catch (e: any) {
      setMsg(`Error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const loadPlot = async () => {
    if (!activeDataset) return;
    try {
      const wells = wellFilter
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean);
      const data = await api.getPlotData({
        dataset_id: activeDataset.id,
        run_id: activeRun?.id || null,
        x_feature: xFeature,
        y_feature: yFeature,
        x_transform: xTransform,
        y_transform: yTransform,
        x_cofactor: cofactor,
        y_cofactor: cofactor,
        wells,
        use_qc_passed_only: true,
        gates,
      });
      setPlotPayload(data);
    } catch (e: any) {
      setMsg(`Plot error: ${e.message}`);
    }
  };

  useEffect(() => {
    if (activeDataset && Object.keys(markerEstimates).length === 0) {
      estimateAllMarkers();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDataset?.id]);

  useEffect(() => {
    if (activeDataset) {
      loadPlot();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDataset?.id, activeRun?.id, xFeature, yFeature, xTransform, yTransform, gates]);

  const updateGatesWithHistory = (next: GateDefinition[]) => {
    setUndoStack((s) => [...s.slice(-20), gates]);
    setRedoStack([]);
    onChangeGates(next);
  };

  const handleUndo = () => {
    if (undoStack.length === 0) return;
    const prev = undoStack[undoStack.length - 1];
    setRedoStack((r) => [...r, gates]);
    setUndoStack((s) => s.slice(0, -1));
    onChangeGates(prev);
  };

  const handleRedo = () => {
    if (redoStack.length === 0) return;
    const next = redoStack[redoStack.length - 1];
    setUndoStack((s) => [...s, gates]);
    setRedoStack((r) => r.slice(0, -1));
    onChangeGates(next);
  };

  const addRectGate = () => {
    const newGate: GateDefinition = {
      id: `gate_${Date.now()}`,
      name: `Custom Gate ${gates.length + 1}`,
      gate_type: 'rectangle',
      x_feature: xFeature,
      y_feature: yFeature,
      x_transform: xTransform,
      y_transform: yTransform,
      x_cofactor: cofactor,
      y_cofactor: cofactor,
      x_min: 0.7,
      x_max: 2.3,
      y_min: thresholds[yFeature]?.threshold_transformed ?? 1.5,
      y_max: 6.0,
      polygon: [],
      operand_gate_ids: [],
      color: '#0d9488',
    };
    updateGatesWithHistory([...gates, newGate]);
  };

  const runAssistant = async () => {
    if (!activeDataset) return;
    setBusy(true);
    try {
      const report = await api.gateAssistant(activeDataset.id, activeRun?.id || null);
      setAssistantReport(report);
    } catch (e: any) {
      setMsg(`Assistant error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleRunClassification = async () => {
    if (!activeDataset || !activeExperiment) return;
    setBusy(true);
    setMsg('Running QC + Reference DNA Calibration + Biologically Constrained Classification...');
    try {
      const run = await api.runClassification({
        experiment_id: activeExperiment.id,
        dataset_id: activeDataset.id,
        run_name: runName || 'Cell Cycle Run',
        qc_config: qcConfig,
        reference_wells: referenceWells,
        manual_g1_peak: manualG1,
        manual_g2_peak: manualG2,
        thresholds,
        gates,
        classification_config: classificationConfig,
      });
      await onClassificationComplete(run);
      setMsg(`Classification complete (Run v${run.version_number}) — ${run.classification_summary.qc_passed_cells.toLocaleString()} QC-passed cells classified.`);
    } catch (e: any) {
      setMsg(`Classification error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveGateTemplate = async () => {
    if (!gateTemplateName.trim()) return;
    await api.saveGateTemplate(gateTemplateName.trim(), 'Saved cell-cycle gating configuration', {
      thresholds,
      classification_config: classificationConfig,
      gates,
    });
    setGateTemplateName('');
    setGateTemplates(await api.listGateTemplates());
    setMsg('Gate template saved.');
  };

  const currentEst = markerEstimates[selectedMarker];
  const currentThr = thresholds[selectedMarker];

  const thresholdHistTraces = useMemo(() => {
    if (!currentEst) return [];
    const h = currentEst.histogram;
    const traces: any[] = [
      { type: 'bar', name: 'All QC-Passed Cells', x: h.x, y: h.all_counts, marker: { color: '#64748b', opacity: 0.45 } },
    ];
    if (h.neg_counts) {
      traces.push({ type: 'scatter', mode: 'lines', name: 'Negative Controls', x: h.x, y: h.neg_counts, line: { color: '#2563eb', width: 2 } });
    }
    if (h.pos_counts) {
      traces.push({ type: 'scatter', mode: 'lines', name: 'Positive Controls', x: h.x, y: h.pos_counts, line: { color: '#dc2626', width: 2 } });
    }
    return traces;
  }, [currentEst]);

  const bivariateTraces = useMemo(() => {
    if (!plotPayload || plotPayload.plot_type !== 'bivariate') return [];
    if (renderMode === 'density' && plotPayload.density) {
      return [
        {
          type: 'histogram2dcontour',
          x: plotPayload.points.x,
          y: plotPayload.points.y,
          colorscale: 'Viridis',
          ncontours: 18,
          reversescale: false,
          showscale: true,
        },
      ];
    }
    // Group WebGL scattergl points by cell-cycle phase for clean population coloring
    const pts = plotPayload.points;
    const byPhase: Record<string, { x: number[]; y: number[] }> = {};
    for (let i = 0; i < pts.x.length; i++) {
      const ph = pts.phase[i] || 'Unclassified';
      if (!byPhase[ph]) byPhase[ph] = { x: [], y: [] };
      byPhase[ph].x.push(pts.x[i]);
      byPhase[ph].y.push(pts.y[i]);
    }
    return Object.entries(byPhase).map(([ph, coords]) => ({
      type: 'scattergl',
      mode: 'markers',
      name: `${ph} (${coords.x.length.toLocaleString()})`,
      x: coords.x,
      y: coords.y,
      marker: { size: 3.2, opacity: 0.65, color: POPULATION_COLORS[ph] || '#0d9488' },
    }));
  }, [plotPayload, renderMode]);

  const bivariateShapes = useMemo(() => {
    const shapes: any[] = [];
    // Active threshold line on Y axis if plotting a core marker
    if (thresholds[yFeature]) {
      const tv = thresholds[yFeature].threshold_transformed;
      shapes.push({
        type: 'line',
        x0: 0,
        x1: 1,
        xref: 'paper',
        y0: tv,
        y1: tv,
        line: { color: '#dc2626', width: 2, dash: 'dash' },
      });
    }
    // DNA phase vertical lines when X is calibrated DNA
    if (xFeature === '_dna_norm') {
      for (const [val, col] of [
        [classificationConfig.g1_min, '#2563eb'],
        [classificationConfig.g1_max, '#2563eb'],
        [classificationConfig.g2_min, '#ea580c'],
        [classificationConfig.g2_max, '#ea580c'],
      ] as const) {
        shapes.push({
          type: 'line',
          x0: val,
          x1: val,
          y0: 0,
          y1: 1,
          yref: 'paper',
          line: { color: col, width: 1.3, dash: 'dot' },
        });
      }
    }
    // Custom rectangle gates matching current axes
    for (const g of gates) {
      if (g.gate_type === 'rectangle' && g.x_feature === xFeature && g.y_feature === yFeature) {
        shapes.push({
          type: 'rect',
          x0: g.x_min ?? 0,
          x1: g.x_max ?? 3,
          y0: g.y_min ?? 0,
          y1: g.y_max ?? 5,
          line: { color: g.color || '#0d9488', width: 2 },
          fillcolor: `${g.color || '#0d9488'}18`,
        });
      }
    }
    return shapes;
  }, [thresholds, xFeature, yFeature, classificationConfig, gates]);

  if (!activeDataset) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Import a dataset first to open the Marker Thresholds &amp; Gating Studio.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Top Action Bar: Run Biologically Constrained Classification */}
      <div className="sci-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Sliders className="h-4 w-4 text-teal-600" />
            Marker Thresholds, FlowJo-Style Gating Studio &amp; Classification
          </h2>
          <p className="text-xs text-slate-500">
            Freeze consistent marker thresholds across treatment wells, inspect WebGL single-cell plots, and run biologically constrained classification.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={runName}
            onChange={(e) => setRunName(e.target.value)}
            className="sci-input w-48"
            placeholder="Run name"
          />
          <button type="button" disabled={busy} onClick={runAssistant} className="sci-btn-secondary">
            <Sparkles className="h-3.5 w-3.5 text-teal-600" /> AI Gate Quality Audit
          </button>
          <button type="button" disabled={busy} onClick={handleRunClassification} className="sci-btn-primary">
            <Play className="h-3.5 w-3.5" /> Run Classification
          </button>
          {activeRun && (
            <button type="button" onClick={() => onNavigate('plate_viewer')} className="sci-btn-secondary">
              Next: Plate Viewer →
            </button>
          )}
        </div>
      </div>

      {msg && (
        <div className="text-xs font-medium text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/40 px-3 py-2 rounded">
          {msg}
        </div>
      )}

      {/* AI Gate Quality Report (Strictly Advisory) */}
      {assistantReport && (
        <div className="sci-card p-4 space-y-2 border-teal-500/50">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-teal-600" /> Transparent Gate Quality Report — Score: {assistantReport.quality_score}/100
            </h3>
            <span className="text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-navy-800 text-slate-600 dark:text-slate-300">
              Advisory Only — Local Statistical Audit
            </span>
          </div>
          <p className="text-xs text-slate-500">{assistantReport.notice}</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
            {assistantReport.checks.map((ck: any, idx: number) => (
              <div
                key={idx}
                className={`p-2 rounded border ${
                  ck.status === 'pass'
                    ? 'border-emerald-200 bg-emerald-50/70 dark:bg-emerald-950/20'
                    : ck.status === 'error'
                      ? 'border-red-300 bg-red-50/80 dark:bg-red-950/20'
                      : 'border-amber-300 bg-amber-50/80 dark:bg-amber-950/20'
                }`}
              >
                <span className="font-semibold">{ck.category}:</span> {ck.message}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Marker Positivity Thresholds Comparison */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex gap-1.5">
            {(['edu', 'ph3', 'cc3'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setSelectedMarker(m)}
                className={selectedMarker === m ? 'sci-btn-primary !text-xs' : 'sci-btn-secondary !text-xs'}
              >
                {m === 'edu' ? 'EdU (S Phase)' : m === 'ph3' ? 'Phospho-H3 (M Phase)' : 'Cleaved Caspase-3 (Apoptosis)'}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select value={transform} onChange={(e) => setTransform(e.target.value as any)} className="sci-input w-28">
              <option value="arcsinh">Arcsinh</option>
              <option value="log10">Log10</option>
              <option value="linear">Linear</option>
            </select>
            {transform === 'arcsinh' && (
              <input
                type="number"
                value={cofactor}
                onChange={(e) => setCofactor(Number(e.target.value) || 150)}
                className="sci-input w-20"
                title="Arcsinh cofactor"
              />
            )}
            <button type="button" disabled={busy} onClick={estimateAllMarkers} className="sci-btn-secondary">
              Re-Estimate All 6 Methods
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <div className="lg:col-span-3">
            {currentEst ? (
              <PlotlyChart
                data={thresholdHistTraces}
                darkMode={darkMode}
                height={290}
                exportFilename={`threshold_${selectedMarker}`}
                layout={{
                  title: `${selectedMarker.toUpperCase()} Intensity Distribution (${currentEst.transform})`,
                  xaxis: { title: `${selectedMarker.toUpperCase()} (${currentEst.transform})` },
                  yaxis: { title: 'Cell Count' },
                  barmode: 'overlay',
                  shapes: currentThr
                    ? [
                        {
                          type: 'line',
                          x0: currentThr.threshold_transformed,
                          x1: currentThr.threshold_transformed,
                          y0: 0,
                          y1: 1,
                          yref: 'paper',
                          line: { color: '#dc2626', width: 2.5 },
                        },
                      ]
                    : [],
                }}
              />
            ) : (
              <div className="p-6 text-xs text-slate-500">Click Re-Estimate to analyze {selectedMarker.toUpperCase()}.</div>
            )}
          </div>

          <div className="lg:col-span-2 space-y-2.5 text-xs">
            <div className="font-semibold text-navy-900 dark:text-white">
              Candidate Threshold Comparison ({selectedMarker.toUpperCase()})
            </div>
            {currentEst && (
              <div className="space-y-1.5 max-h-48 overflow-auto">
                {Object.values(currentEst.candidates).map((cand: any) => {
                  const isActive = currentThr?.method === cand.method;
                  return (
                    <button
                      key={cand.method}
                      type="button"
                      onClick={() =>
                        onChangeThresholds({
                          ...thresholds,
                          [selectedMarker]: {
                            marker: selectedMarker,
                            method: cand.method,
                            transform: currentEst.transform,
                            cofactor: currentEst.cofactor,
                            threshold_transformed: cand.threshold_transformed,
                            threshold_raw: cand.threshold_raw,
                            frozen: true,
                          },
                        })
                      }
                      className={`w-full text-left p-2 rounded border transition-colors ${
                        isActive
                          ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/40'
                          : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-navy-800'
                      }`}
                    >
                      <div className="flex justify-between font-semibold">
                        <span>{cand.method} {cand.method === currentEst.recommended_method ? '(Recommended)' : ''}</span>
                        <span className="font-mono">{cand.threshold_transformed} (raw {cand.threshold_raw})</span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        All+: {cand.all_positive_pct}%
                        {cand.neg_control_positive_pct !== null && ` | Neg Ctrl+: ${cand.neg_control_positive_pct}%`}
                        {cand.pos_control_positive_pct !== null && ` | Pos Ctrl+: ${cand.pos_control_positive_pct}%`}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
            {currentThr && (
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700 space-y-1.5">
                <div className="flex justify-between">
                  <span className="font-medium">Manual Threshold Adjust ({currentThr.transform}):</span>
                  <span className="font-mono font-bold text-red-600">{currentThr.threshold_transformed.toFixed(3)}</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={7}
                  step={0.02}
                  value={currentThr.threshold_transformed}
                  onChange={(e) =>
                    onChangeThresholds({
                      ...thresholds,
                      [selectedMarker]: {
                        ...currentThr,
                        method: 'manual',
                        threshold_transformed: Number(e.target.value),
                      },
                    })
                  }
                  className="w-full accent-teal-600"
                />
              </div>
            )}
          </div>
        </div>
      </div>

      {/* FlowJo-Inspired Interactive WebGL Bivariate Gating Workspace */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
            Interactive Bivariate Gating Workspace (WebGL + Full-Dataset Statistics)
          </h3>
          <div className="flex flex-wrap gap-1.5 text-xs">
            {BIVARIATE_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setXFeature(p.x);
                  setYFeature(p.y);
                  setXTransform(p.xt);
                  setYTransform(p.yt);
                }}
                className={
                  xFeature === p.x && yFeature === p.y ? 'sci-btn-primary !py-1 !text-[11px]' : 'sci-btn-secondary !py-1 !text-[11px]'
                }
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-6 gap-2 text-xs">
          <div>
            <label className="block font-medium mb-1">X Feature</label>
            <select value={xFeature} onChange={(e) => setXFeature(e.target.value)} className="sci-input">
              <option value="_dna_norm">Calibrated DNA (_dna_norm)</option>
              <option value="_dna_raw">Raw DNA (_dna_raw)</option>
              <option value="edu">EdU</option>
              <option value="ph3">Phospho-H3</option>
              <option value="cc3">Cleaved Caspase-3</option>
              <option value="nuclear_area">Nuclear Area</option>
              <option value="nuclear_circularity">Nuclear Circularity</option>
              {activeDataset.columns.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Y Feature</label>
            <select value={yFeature} onChange={(e) => setYFeature(e.target.value)} className="sci-input">
              <option value="edu">EdU</option>
              <option value="ph3">Phospho-H3</option>
              <option value="cc3">Cleaved Caspase-3</option>
              <option value="nuclear_area">Nuclear Area</option>
              <option value="nuclear_circularity">Nuclear Circularity</option>
              <option value="_dna_norm">Calibrated DNA (_dna_norm)</option>
              {activeDataset.columns.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Y Scale</label>
            <select value={yTransform} onChange={(e) => setYTransform(e.target.value as any)} className="sci-input">
              <option value="arcsinh">Arcsinh</option>
              <option value="linear">Linear</option>
              <option value="log10">Log10</option>
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Display Mode</label>
            <select value={renderMode} onChange={(e) => setRenderMode(e.target.value as any)} className="sci-input">
              <option value="scatter">WebGL Scatter</option>
              <option value="density">2D Density Contour</option>
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Filter Wells (optional)</label>
            <input
              value={wellFilter}
              onChange={(e) => setWellFilter(e.target.value)}
              placeholder="e.g. A01,A02,B08"
              className="sci-input"
            />
          </div>
          <div className="flex items-end">
            <button type="button" onClick={loadPlot} className="sci-btn-secondary w-full">
              Refresh Plot
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2">
            {plotPayload && (
              <>
                <PlotlyChart
                  data={bivariateTraces}
                  darkMode={darkMode}
                  height={400}
                  exportFilename={`bivariate_${xFeature}_vs_${yFeature}`}
                  layout={{
                    title: `${xFeature} vs ${yFeature} (Displayed: ${plotPayload.plotted_points?.toLocaleString()} / Full Eligible: ${plotPayload.total_eligible?.toLocaleString()})`,
                    xaxis: { title: `${xFeature} (${xTransform})`, range: xFeature === '_dna_norm' ? [0, 4.5] : undefined },
                    yaxis: { title: `${yFeature} (${yTransform})` },
                    shapes: bivariateShapes,
                    legend: { orientation: 'h', y: -0.18 },
                  }}
                />
                {plotPayload.subsampled && (
                  <div className="text-[11px] text-slate-500 mt-1">
                    Representative stratified WebGL subsample rendered for smooth interaction; all gate counts and percentages below are computed on 100% of eligible cells ({plotPayload.total_eligible.toLocaleString()}).
                  </div>
                )}
              </>
            )}
          </div>

          {/* Biologically Constrained Boundaries & Custom Gates */}
          <div className="space-y-3 text-xs">
            <div className="p-3 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700 space-y-2">
              <div className="font-semibold text-navy-900 dark:text-white">Biological Phase DNA Boundaries (G1 = 1.0)</div>
              <div className="grid grid-cols-2 gap-2">
                {(
                  [
                    ['sub_g1_max', 'Sub-G1 Max'],
                    ['g1_min', 'G1 Min'],
                    ['g1_max', 'G1 Max'],
                    ['g2_min', 'G2 Min'],
                    ['g2_max', 'G2 Max'],
                    ['polyploid_min', 'Polyploid Min'],
                  ] as const
                ).map(([k, lbl]) => (
                  <div key={k}>
                    <span className="text-[11px] text-slate-500">{lbl}</span>
                    <input
                      type="number"
                      step="0.05"
                      value={classificationConfig[k]}
                      onChange={(e) =>
                        onChangeClassificationConfig({
                          ...classificationConfig,
                          [k]: Number(e.target.value),
                        })
                      }
                      className="sci-input !py-1"
                    />
                  </div>
                ))}
              </div>
              <label className="flex items-center gap-2 cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={classificationConfig.subdivide_s_phase}
                  onChange={(e) =>
                    onChangeClassificationConfig({
                      ...classificationConfig,
                      subdivide_s_phase: e.target.checked,
                    })
                  }
                />
                <span>Subdivide S phase into approximate Early / Mid / Late S</span>
              </label>
            </div>

            <div className="p-3 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-navy-900 dark:text-white">Custom Gates ({gates.length})</span>
                <div className="flex gap-1">
                  <button type="button" onClick={handleUndo} disabled={undoStack.length === 0} className="sci-btn-secondary !p-1" title="Undo">
                    <RotateCcw className="h-3 w-3" />
                  </button>
                  <button type="button" onClick={handleRedo} disabled={redoStack.length === 0} className="sci-btn-secondary !p-1" title="Redo">
                    <RotateCw className="h-3 w-3" />
                  </button>
                  <button type="button" onClick={addRectGate} className="sci-btn-primary !px-2 !py-1 !text-[11px]">
                    <Plus className="h-3 w-3" /> Rect Gate
                  </button>
                </div>
              </div>

              {gates.map((g, idx) => {
                const st = plotPayload?.gate_stats?.find((s: any) => s.gate_id === g.id);
                return (
                  <div key={g.id} className="p-2 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-navy-900 space-y-1.5">
                    <div className="flex items-center justify-between gap-1">
                      <input
                        value={g.name}
                        onChange={(e) => {
                          const copy = [...gates];
                          copy[idx] = { ...g, name: e.target.value };
                          updateGatesWithHistory(copy);
                        }}
                        className="sci-input !py-0.5 !text-xs font-medium"
                      />
                      <button
                        type="button"
                        onClick={() => updateGatesWithHistory(gates.filter((x) => x.id !== g.id))}
                        className="text-red-500 hover:text-red-700 p-1"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="grid grid-cols-4 gap-1">
                      <input
                        type="number"
                        step="0.1"
                        value={g.x_min ?? ''}
                        onChange={(e) => {
                          const copy = [...gates];
                          copy[idx] = { ...g, x_min: Number(e.target.value) };
                          updateGatesWithHistory(copy);
                        }}
                        className="sci-input !p-1 !text-[11px]"
                        title="X min"
                      />
                      <input
                        type="number"
                        step="0.1"
                        value={g.x_max ?? ''}
                        onChange={(e) => {
                          const copy = [...gates];
                          copy[idx] = { ...g, x_max: Number(e.target.value) };
                          updateGatesWithHistory(copy);
                        }}
                        className="sci-input !p-1 !text-[11px]"
                        title="X max"
                      />
                      <input
                        type="number"
                        step="0.1"
                        value={g.y_min ?? ''}
                        onChange={(e) => {
                          const copy = [...gates];
                          copy[idx] = { ...g, y_min: Number(e.target.value) };
                          updateGatesWithHistory(copy);
                        }}
                        className="sci-input !p-1 !text-[11px]"
                        title="Y min"
                      />
                      <input
                        type="number"
                        step="0.1"
                        value={g.y_max ?? ''}
                        onChange={(e) => {
                          const copy = [...gates];
                          copy[idx] = { ...g, y_max: Number(e.target.value) };
                          updateGatesWithHistory(copy);
                        }}
                        className="sci-input !p-1 !text-[11px]"
                        title="Y max"
                      />
                    </div>
                    {st && (
                      <div className="text-[11px] font-mono text-teal-700 dark:text-teal-300">
                        Full dataset: {st.count.toLocaleString()} cells ({st.pct_of_eligible}%)
                      </div>
                    )}
                  </div>
                );
              })}

              <div className="flex gap-1 pt-1">
                <input
                  value={gateTemplateName}
                  onChange={(e) => setGateTemplateName(e.target.value)}
                  placeholder="Save gate template..."
                  className="sci-input !py-1 !text-xs"
                />
                <button type="button" onClick={handleSaveGateTemplate} disabled={!gateTemplateName.trim()} className="sci-btn-secondary !py-1">
                  <Save className="h-3 w-3" />
                </button>
              </div>
              {gateTemplates.length > 0 && (
                <select
                  defaultValue=""
                  onChange={(e) => {
                    const t = gateTemplates.find((x) => x.id === e.target.value);
                    if (t?.config) {
                      if (t.config.thresholds) onChangeThresholds(t.config.thresholds);
                      if (t.config.classification_config) onChangeClassificationConfig(t.config.classification_config);
                      if (t.config.gates) updateGatesWithHistory(t.config.gates);
                    }
                  }}
                  className="sci-input !py-1 !text-xs"
                >
                  <option value="">Load Saved Gate Template...</option>
                  {gateTemplates.map((t) => (
                    <option key={t.id} value={t.id}>{t.name}</option>
                  ))}
                </select>
              )}
            </div>
          </div>
        </div>

        {/* Live Classification Breakdown Banner */}
        {activeRun?.classification_summary && (
          <div className="pt-3 border-t border-slate-200 dark:border-slate-700 space-y-2">
            <div className="text-xs font-semibold text-navy-900 dark:text-white">
              Latest Classification Summary (Run v{activeRun.version_number} — Denominator: QC-passed cells = {activeRun.classification_summary.qc_passed_cells.toLocaleString()})
            </div>
            <div className="flex flex-wrap gap-2 text-xs">
              {Object.entries(activeRun.classification_summary.percentages).map(([k, pct]: [string, any]) => (
                <span
                  key={k}
                  style={{ borderLeft: `4px solid ${POPULATION_COLORS[k] || '#64748b'}` }}
                  className="px-2.5 py-1 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700 font-mono"
                >
                  {k}: <strong>{pct}%</strong> ({(activeRun.classification_summary.counts?.[k] ?? activeRun.classification_summary.apoptotic_count ?? 0).toLocaleString()})
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
