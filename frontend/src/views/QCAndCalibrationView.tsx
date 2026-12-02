import React, { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, Dna, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import type { ClassificationConfig, Dataset, PlateMap, QCConfig } from '../types/api';

interface QCAndCalibrationViewProps {
  activeDataset: Dataset | null;
  plateMap: PlateMap | null;
  qcConfig: QCConfig;
  onChangeQcConfig: (q: QCConfig) => void;
  referenceWells: string[];
  onChangeReferenceWells: (wells: string[]) => void;
  dnaCalibration: any | null;
  onDnaCalibrationReady: (cal: any, manualG1: number | null, manualG2: number | null) => void;
  classificationConfig: ClassificationConfig;
  onChangeClassificationConfig: (c: ClassificationConfig) => void;
  darkMode: boolean;
  onNavigate: (tab: string) => void;
}

export const QCAndCalibrationView: React.FC<QCAndCalibrationViewProps> = ({
  activeDataset,
  plateMap,
  qcConfig,
  onChangeQcConfig,
  referenceWells,
  onChangeReferenceWells,
  dnaCalibration,
  onDnaCalibrationReady,
  classificationConfig,
  onChangeClassificationConfig,
  darkMode,
  onNavigate,
}) => {
  const [qcSummary, setQcSummary] = useState<any | null>(null);
  const [manualG1, setManualG1] = useState<string>('');
  const [manualG2, setManualG2] = useState<string>('');
  const [histMode, setHistMode] = useState<'norm' | 'raw'>('norm');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const availableWells = useMemo(() => activeDataset?.unique_wells || [], [activeDataset]);

  // Auto-populate reference wells from vehicle_dmso / untreated controls if empty
  useEffect(() => {
    if (referenceWells.length === 0 && plateMap) {
      const defaults = plateMap.wells
        .filter((w) => w.control_type === 'vehicle_dmso' || w.control_type === 'untreated')
        .map((w) => w.well_id);
      if (defaults.length > 0) onChangeReferenceWells(defaults);
    }
  }, [plateMap, referenceWells.length, onChangeReferenceWells]);

  const runQcPreview = async () => {
    if (!activeDataset) return;
    setBusy(true);
    setErr('');
    try {
      const res = await api.qcPreview(activeDataset.id, qcConfig);
      setQcSummary(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const runCalibration = async (overrideG1?: number | null, overrideG2?: number | null) => {
    if (!activeDataset) return;
    setBusy(true);
    setErr('');
    try {
      const g1Val = overrideG1 !== undefined ? overrideG1 : manualG1 !== '' ? Number(manualG1) : null;
      const g2Val = overrideG2 !== undefined ? overrideG2 : manualG2 !== '' ? Number(manualG2) : null;
      const res = await api.dnaCalibration({
        dataset_id: activeDataset.id,
        reference_wells: referenceWells,
        use_qc_passed_only: true,
        manual_g1_peak: g1Val,
        manual_g2_peak: g2Val,
      });
      onDnaCalibrationReady(res, g1Val, g2Val);
      if (res.suggested_dna_boundaries) {
        onChangeClassificationConfig({
          ...classificationConfig,
          ...res.suggested_dna_boundaries,
        });
      }
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (activeDataset && !qcSummary) {
      runQcPreview();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDataset?.id]);

  const calPlotTraces = useMemo(() => {
    if (!dnaCalibration) return [];
    if (histMode === 'raw') {
      return [
        {
          type: 'bar',
          name: 'Raw Integrated DAPI',
          x: dnaCalibration.histogram_raw.x,
          y: dnaCalibration.histogram_raw.counts,
          marker: { color: '#0d9488', opacity: 0.72 },
        },
      ];
    }
    const h = dnaCalibration.histogram_norm;
    return [
      {
        type: 'bar',
        name: 'Reference DNA Histogram (density)',
        x: h.x,
        y: h.density,
        marker: { color: '#94a3b8', opacity: 0.45 },
      },
      {
        type: 'scatter',
        mode: 'lines',
        name: 'KDE',
        x: h.x,
        y: h.kde,
        line: { color: '#0f172a', width: 2 },
      },
      {
        type: 'scatter',
        mode: 'lines',
        name: 'GMM G0/G1 Component',
        x: h.x,
        y: h.gmm_g1,
        line: { color: '#2563eb', width: 2, dash: 'dash' },
      },
      {
        type: 'scatter',
        mode: 'lines',
        name: 'GMM G2/M Component',
        x: h.x,
        y: h.gmm_g2,
        line: { color: '#ea580c', width: 2, dash: 'dash' },
      },
    ];
  }, [dnaCalibration, histMode]);

  const calShapes = useMemo(() => {
    if (!dnaCalibration) return [];
    if (histMode === 'raw') {
      return [
        { type: 'line', x0: dnaCalibration.g1_peak_raw, x1: dnaCalibration.g1_peak_raw, y0: 0, y1: 1, yref: 'paper', line: { color: '#2563eb', width: 2 } },
        { type: 'line', x0: dnaCalibration.g2_peak_raw, x1: dnaCalibration.g2_peak_raw, y0: 0, y1: 1, yref: 'paper', line: { color: '#ea580c', width: 2 } },
      ];
    }
    return [
      { type: 'rect', x0: 0, x1: classificationConfig.sub_g1_max, y0: 0, y1: 1, yref: 'paper', fillcolor: '#be185d', opacity: 0.08, line: { width: 0 } },
      { type: 'rect', x0: classificationConfig.g1_min, x1: classificationConfig.g1_max, y0: 0, y1: 1, yref: 'paper', fillcolor: '#2563eb', opacity: 0.1, line: { color: '#2563eb', width: 1 } },
      { type: 'rect', x0: classificationConfig.g2_min, x1: classificationConfig.g2_max, y0: 0, y1: 1, yref: 'paper', fillcolor: '#ea580c', opacity: 0.1, line: { color: '#ea580c', width: 1 } },
      { type: 'rect', x0: classificationConfig.polyploid_min, x1: 5.0, y0: 0, y1: 1, yref: 'paper', fillcolor: '#92400e', opacity: 0.08, line: { width: 0 } },
    ];
  }, [dnaCalibration, histMode, classificationConfig]);

  if (!activeDataset) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Import or select a dataset first to run Quality Control and DNA-Content Calibration.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {err && (
        <div className="p-3 rounded bg-red-50 dark:bg-red-950/40 border border-red-300 text-xs text-red-800 dark:text-red-200">
          {err}
        </div>
      )}

      {/* Section 1: Non-Destructive Single-Cell QC */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-teal-600" />
              Single-Cell Quality Control (Non-Destructive)
            </h2>
            <p className="text-xs text-slate-500">
              Every original cell record is preserved with explicit QC flags and reasons. Sub-G1 and polyploid (&gt;4C) cells are NOT blindly excluded.
            </p>
          </div>
          <button type="button" disabled={busy} onClick={runQcPreview} className="sci-btn-primary">
            <Activity className="h-3.5 w-3.5" /> Evaluate QC Pipeline
          </button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
          <div>
            <label className="block font-medium mb-1">Min Nuclear Area</label>
            <input
              type="number"
              placeholder="Auto"
              value={qcConfig.min_nuclear_area ?? ''}
              onChange={(e) => onChangeQcConfig({ ...qcConfig, min_nuclear_area: e.target.value === '' ? null : Number(e.target.value) })}
              className="sci-input"
            />
          </div>
          <div>
            <label className="block font-medium mb-1">Max Nuclear Area</label>
            <input
              type="number"
              placeholder="Auto"
              value={qcConfig.max_nuclear_area ?? ''}
              onChange={(e) => onChangeQcConfig({ ...qcConfig, max_nuclear_area: e.target.value === '' ? null : Number(e.target.value) })}
              className="sci-input"
            />
          </div>
          <div>
            <label className="block font-medium mb-1">Min Circularity</label>
            <input
              type="number"
              step="0.05"
              placeholder="None (0..1)"
              value={qcConfig.min_circularity ?? ''}
              onChange={(e) => onChangeQcConfig({ ...qcConfig, min_circularity: e.target.value === '' ? null : Number(e.target.value) })}
              className="sci-input"
            />
          </div>
          <div>
            <label className="block font-medium mb-1">Min Cells / Well</label>
            <input
              type="number"
              value={qcConfig.min_cells_per_well}
              onChange={(e) => onChangeQcConfig({ ...qcConfig, min_cells_per_well: Number(e.target.value) || 50 })}
              className="sci-input"
            />
          </div>
          <div className="space-y-1.5 pt-3">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={qcConfig.flag_doublets}
                onChange={(e) => onChangeQcConfig({ ...qcConfig, flag_doublets: e.target.checked })}
              />
              <span>Flag nuclear doublets</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={qcConfig.flag_fragments}
                onChange={(e) => onChangeQcConfig({ ...qcConfig, flag_fragments: e.target.checked })}
              />
              <span>Flag extreme debris fragments</span>
            </label>
          </div>
        </div>

        {qcSummary && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Total Cells</div>
                <div className="text-lg font-bold font-mono">{qcSummary.total_cells.toLocaleString()}</div>
              </div>
              <div className="p-2.5 rounded bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800">
                <div className="text-emerald-700 dark:text-emerald-300">QC Passed</div>
                <div className="text-lg font-bold font-mono text-emerald-900 dark:text-emerald-100">
                  {qcSummary.qc_passed_cells.toLocaleString()} ({qcSummary.qc_pass_rate_pct}%)
                </div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">QC Flagged</div>
                <div className="text-lg font-bold font-mono">{qcSummary.qc_excluded_cells.toLocaleString()}</div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Low-Cell Wells</div>
                <div className="text-lg font-bold font-mono">{qcSummary.low_cell_wells_count}</div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Edge / Interior Ratio</div>
                <div className="text-lg font-bold font-mono">
                  {qcSummary.edge_effect?.edge_to_interior_cell_ratio ?? 'N/A'}
                </div>
              </div>
            </div>

            {Object.keys(qcSummary.reason_counts || {}).length > 0 && (
              <div className="flex flex-wrap gap-2 text-xs">
                {Object.entries(qcSummary.reason_counts).map(([reason, cnt]: [string, any]) => (
                  <span key={reason} className="px-2 py-1 rounded bg-slate-100 dark:bg-navy-800 font-mono">
                    {reason}: <strong>{cnt.toLocaleString()}</strong>
                  </span>
                ))}
              </div>
            )}

            {qcSummary.warnings?.length > 0 && (
              <div className="p-2.5 rounded bg-amber-50 dark:bg-amber-950/30 border border-amber-300 text-xs text-amber-900 dark:text-amber-200 space-y-1">
                {qcSummary.warnings.map((w: string, i: number) => (
                  <div key={i} className="flex items-start gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" /> <span>{w}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Section 2: Reference-Well DNA Calibration */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Dna className="h-4 w-4 text-teal-600" />
              Reference-Well DNA-Content Calibration (G1 = 1.0)
            </h2>
            <p className="text-xs text-slate-500">
              Calibrates the model-specific G0/G1 DNA peak strictly on Vehicle/DMSO or Untreated reference wells (never independently normalizes treated wells).
            </p>
          </div>
          <div className="flex gap-2">
            <button type="button" disabled={busy} onClick={() => runCalibration()} className="sci-btn-primary">
              Fit Reference DNA Model
            </button>
            <button type="button" onClick={() => onNavigate('gating')} className="sci-btn-secondary">
              Next: Thresholds &amp; Gating Studio →
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
          <div className="space-y-2">
            <label className="block font-medium">Reference Wells ({referenceWells.length} selected)</label>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => {
                  if (!plateMap) return;
                  const veh = plateMap.wells
                    .filter((w) => w.control_type === 'vehicle_dmso' || w.control_type === 'untreated')
                    .map((w) => w.well_id);
                  onChangeReferenceWells(veh);
                }}
                className="sci-btn-secondary !text-xs !py-1"
              >
                Use Plate Map DMSO / Untreated
              </button>
              <button
                type="button"
                onClick={() => onChangeReferenceWells([])}
                className="sci-btn-secondary !text-xs !py-1"
              >
                Clear
              </button>
            </div>
            <div className="max-h-28 overflow-auto border border-slate-200 dark:border-slate-700 rounded p-2 flex flex-wrap gap-1">
              {availableWells.map((wid) => {
                const active = referenceWells.includes(wid);
                return (
                  <button
                    key={wid}
                    type="button"
                    onClick={() =>
                      onChangeReferenceWells(
                        active ? referenceWells.filter((x) => x !== wid) : [...referenceWells, wid]
                      )
                    }
                    className={`px-1.5 py-0.5 rounded font-mono text-[11px] border ${
                      active
                        ? 'bg-blue-600 text-white border-blue-600'
                        : 'bg-slate-50 dark:bg-navy-800 border-slate-300 dark:border-slate-600'
                    }`}
                  >
                    {wid}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-2">
            <label className="block font-medium">Manual Peak Override (Optional)</label>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <span className="text-[11px] text-slate-500">Manual G1 Peak (Raw)</span>
                <input
                  type="number"
                  step="any"
                  placeholder={dnaCalibration ? String(dnaCalibration.g1_peak_auto) : 'Auto'}
                  value={manualG1}
                  onChange={(e) => setManualG1(e.target.value)}
                  className="sci-input"
                />
              </div>
              <div>
                <span className="text-[11px] text-slate-500">Manual G2 Peak (Raw)</span>
                <input
                  type="number"
                  step="any"
                  placeholder={dnaCalibration ? String(dnaCalibration.g2_peak_auto) : 'Auto'}
                  value={manualG2}
                  onChange={(e) => setManualG2(e.target.value)}
                  className="sci-input"
                />
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setHistMode('norm')}
                className={histMode === 'norm' ? 'sci-btn-primary !py-1 !text-xs' : 'sci-btn-secondary !py-1 !text-xs'}
              >
                Calibrated DNA (G1 = 1.0)
              </button>
              <button
                type="button"
                onClick={() => setHistMode('raw')}
                className={histMode === 'raw' ? 'sci-btn-primary !py-1 !text-xs' : 'sci-btn-secondary !py-1 !text-xs'}
              >
                Raw DAPI Intensity
              </button>
            </div>
          </div>

          {dnaCalibration && (
            <div className="bg-slate-50 dark:bg-navy-800 p-3 rounded border border-slate-200 dark:border-slate-700 space-y-1.5">
              <div className="font-semibold flex items-center gap-1.5 text-navy-900 dark:text-white">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> Calibration Diagnostics
              </div>
              <div>Reference cells: <strong className="font-mono">{dnaCalibration.reference_cell_count.toLocaleString()}</strong></div>
              <div>G1 Peak (raw → 1.0): <strong className="font-mono">{Number(dnaCalibration.g1_peak_raw).toExponential(3)}</strong> (CV: {dnaCalibration.g1_cv_pct}%)</div>
              <div>G2 Peak (raw): <strong className="font-mono">{Number(dnaCalibration.g2_peak_raw).toExponential(3)}</strong> (G2/G1 ratio: <strong>{dnaCalibration.g2_to_g1_ratio}</strong>)</div>
              <div>Model status: <strong className="font-mono">{dnaCalibration.model_status}</strong> | Fit R²: <strong>{dnaCalibration.diagnostics?.histogram_r2}</strong></div>
            </div>
          )}
        </div>

        {dnaCalibration && (
          <>
            {dnaCalibration.warnings?.length > 0 && (
              <div className="p-2.5 rounded bg-amber-50 dark:bg-amber-950/30 border border-amber-300 text-xs text-amber-900 dark:text-amber-200 space-y-1">
                {dnaCalibration.warnings.map((w: string, i: number) => (
                  <div key={i}>⚠ {w}</div>
                ))}
              </div>
            )}
            <PlotlyChart
              data={calPlotTraces}
              darkMode={darkMode}
              height={340}
              exportFilename="dna_calibration_histogram"
              layout={{
                title: histMode === 'norm' ? 'Reference DNA-Content Calibration (Normalized G1 = 1.0)' : 'Raw Integrated DAPI Distribution',
                xaxis: { title: histMode === 'norm' ? 'Calibrated Relative DNA Content (G1 = 1.0)' : 'Raw DAPI Integrated Intensity' },
                yaxis: { title: histMode === 'norm' ? 'Probability Density' : 'Cell Count' },
                barmode: 'overlay',
                shapes: calShapes,
                legend: { orientation: 'h', y: -0.2 },
              }}
            />
          </>
        )}
      </div>
    </div>
  );
};
