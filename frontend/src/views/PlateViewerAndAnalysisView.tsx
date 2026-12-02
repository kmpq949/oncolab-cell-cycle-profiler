import React, { useEffect, useMemo, useState } from 'react';
import { BarChart3, Grid3X3, Info } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import { VirtualDataTable } from '../components/VirtualDataTable';
import { POPULATION_COLORS, type AnalysisRun, type Dataset } from '../types/api';

interface PlateViewerAndAnalysisViewProps {
  activeDataset: Dataset | null;
  activeRun: AnalysisRun | null;
  denominator: string;
  onChangeDenominator: (d: string) => void;
  darkMode: boolean;
  onNavigate: (tab: string) => void;
}

const HEATMAP_ENDPOINTS: { key: string; label: string }[] = [
  { key: 'pct_g0_g1', label: 'G0/G1 (%)' },
  { key: 'pct_s', label: 'S Phase (%)' },
  { key: 'pct_early_s', label: 'Early S (%)' },
  { key: 'pct_mid_s', label: 'Mid S (%)' },
  { key: 'pct_late_s', label: 'Late S (%)' },
  { key: 'pct_g2', label: 'G2 (%)' },
  { key: 'pct_m', label: 'M Phase (%)' },
  { key: 'pct_apoptotic', label: 'Cleaved Caspase-3+ (%)' },
  { key: 'pct_sub_g1', label: 'Sub-G1 (%)' },
  { key: 'pct_polyploid', label: 'Polyploid >4C (%)' },
  { key: 'pct_unclassified', label: 'Ambiguous / Unclassified (%)' },
  { key: 'total_cells', label: 'Total Cell Count' },
  { key: 'qc_passed_cells', label: 'QC-Passed Cell Count' },
  { key: 'count_edu_pos', label: 'EdU+ Cell Count' },
  { key: 'mean_edu', label: 'Mean EdU Intensity' },
  { key: 'mean_ph3', label: 'Mean pH3 Intensity' },
  { key: 'mean_cc3', label: 'Mean CC3 Intensity' },
  { key: 'median_dna_norm', label: 'Median DNA Content' },
  { key: 'qc_failure_rate_pct', label: 'QC Failure Rate (%)' },
];

function lerpColor(t: number, scale: string): string {
  const c = Math.max(0, Math.min(1, t));
  if (scale === 'reds') {
    const r = Math.round(254 - 34 * c);
    const g = Math.round(242 - 204 * c);
    const b = Math.round(242 - 204 * c);
    return `rgb(${r},${g},${b})`;
  }
  if (scale === 'blues') {
    const r = Math.round(239 - 202 * c);
    const g = Math.round(246 - 147 * c);
    const b = Math.round(255 - 20 * c);
    return `rgb(${r},${g},${b})`;
  }
  // Default scientific teal-navy ramp
  const r = Math.round(240 - 227 * c);
  const g = Math.round(253 - 105 * c);
  const b = Math.round(250 - 114 * c);
  return `rgb(${r},${g},${b})`;
}

export const PlateViewerAndAnalysisView: React.FC<PlateViewerAndAnalysisViewProps> = ({
  activeDataset,
  activeRun,
  denominator,
  onChangeDenominator,
  darkMode,
  onNavigate,
}) => {
  const [summaries, setSummaries] = useState<any | null>(null);
  const [metric, setMetric] = useState('pct_s');
  const [viewMode, setViewMode] = useState<'heatmap' | 'stacked'>('heatmap');
  const [colorScale, setColorScale] = useState<'teal' | 'blues' | 'reds'>('teal');
  const [selectedWellId, setSelectedWellId] = useState<string | null>(null);
  const [wellInspector, setWellInspector] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeRun) return;
    setLoading(true);
    api
      .getRunSummaries(activeRun.id, denominator)
      .then((res) => {
        setSummaries(res);
        if (!selectedWellId && res.wells?.length > 0) {
          setSelectedWellId(res.wells[0].well_id);
        }
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeRun?.id, denominator]);

  useEffect(() => {
    if (!activeRun || !selectedWellId) return;
    api.getWellInspector(activeRun.id, selectedWellId, denominator).then(setWellInspector).catch(() => {});
  }, [activeRun, selectedWellId, denominator]);

  const plateFormat = (activeDataset?.plate_format === 384 ? 384 : 96) as 96 | 384;
  const nRows = plateFormat === 96 ? 8 : 16;
  const nCols = plateFormat === 96 ? 12 : 24;
  const rowLetters = useMemo(() => Array.from({ length: nRows }, (_, i) => String.fromCharCode(65 + i)), [nRows]);
  const colNums = useMemo(() => Array.from({ length: nCols }, (_, i) => i + 1), [nCols]);

  const wellLookup = useMemo(() => {
    const m: Record<string, any> = {};
    for (const w of summaries?.wells || []) m[w.well_id] = w;
    return m;
  }, [summaries]);

  const [minVal, maxVal] = useMemo(() => {
    const vals = (summaries?.wells || [])
      .map((w: any) => w[metric])
      .filter((v: any) => typeof v === 'number' && Number.isFinite(v));
    if (vals.length === 0) return [0, 100];
    const lo = Math.min(...vals);
    const hi = Math.max(...vals);
    return [lo, hi > lo ? hi : lo + 1];
  }, [summaries, metric]);

  const stackedTreatmentTraces = useMemo(() => {
    const trts = (summaries?.treatment_summaries || []).slice(0, 28);
    const labels = trts.map(
      (t: any) => `${t.compound}${t.concentration !== null ? ` (${t.concentration} ${t.concentration_unit})` : ''}`
    );
    const phases: [string, string, string][] = [
      ['G0/G1', 'mean_pct_g0_g1', POPULATION_COLORS['G0/G1']],
      ['S', 'mean_pct_s', POPULATION_COLORS.S],
      ['G2', 'mean_pct_g2', POPULATION_COLORS.G2],
      ['M', 'mean_pct_m', POPULATION_COLORS.M],
      ['Sub-G1', 'mean_pct_sub_g1', POPULATION_COLORS['Sub-G1']],
      ['Polyploid', 'mean_pct_polyploid', POPULATION_COLORS.Polyploid],
    ];
    return phases.map(([name, key, color]) => ({
      type: 'bar',
      name,
      x: labels,
      y: trts.map((t: any) => t[key]),
      marker: { color },
    }));
  }, [summaries]);

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Run cell-cycle classification in the Gating Studio first to inspect Plate Heatmaps and Population Summaries.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Controls & Explicit Denominator Header */}
      <div className="sci-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Grid3X3 className="h-4 w-4 text-teal-600" />
            Interactive {plateFormat}-Well Plate Viewer &amp; Population Analysis
          </h2>
          <p className="text-xs text-slate-500">
            Explicit percentage denominator:{' '}
            <strong className="text-teal-700 dark:text-teal-300">{summaries?.denominator_label || denominator}</strong>.
            Absolute cell counts are always reported alongside percentages.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select value={denominator} onChange={(e) => onChangeDenominator(e.target.value)} className="sci-input w-56">
            <option value="qc_passed">Denominator: QC-Passed Cells</option>
            <option value="all_detected">Denominator: All Detected Cells</option>
            <option value="non_apoptotic">Denominator: Non-Apoptotic (CC3-) Cells</option>
            <option value="classifiable">Denominator: Classifiable Cells</option>
          </select>
          <select value={viewMode} onChange={(e) => setViewMode(e.target.value as any)} className="sci-input w-44">
            <option value="heatmap">Single Endpoint Heatmap</option>
            <option value="stacked">Stacked Phase Composition</option>
          </select>
          {viewMode === 'heatmap' && (
            <>
              <select value={metric} onChange={(e) => setMetric(e.target.value)} className="sci-input w-48">
                {HEATMAP_ENDPOINTS.map((e) => (
                  <option key={e.key} value={e.key}>{e.label}</option>
                ))}
              </select>
              <select value={colorScale} onChange={(e) => setColorScale(e.target.value as any)} className="sci-input w-24">
                <option value="teal">Teal</option>
                <option value="blues">Blues</option>
                <option value="reds">Reds</option>
              </select>
            </>
          )}
          <button type="button" onClick={() => onNavigate('pharmacology')} className="sci-btn-primary">
            Next: Pharmacology →
          </button>
        </div>
      </div>

      {/* Plate Heatmap + Well Inspector */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 sci-card p-4 overflow-auto">
          {loading ? (
            <div className="text-xs text-slate-500 p-4">Computing DuckDB well-level summaries...</div>
          ) : (
            <>
              <div
                className="grid gap-1"
                style={{ gridTemplateColumns: `24px repeat(${nCols}, minmax(${plateFormat === 96 ? '44px' : '24px'}, 1fr))` }}
              >
                <div />
                {colNums.map((c) => (
                  <div key={c} className="text-[10px] font-bold text-slate-500 text-center">{c}</div>
                ))}
                {rowLetters.map((rChar) => (
                  <React.Fragment key={rChar}>
                    <div className="text-[10px] font-bold text-slate-500 flex items-center justify-center">{rChar}</div>
                    {colNums.map((c) => {
                      const wid = `${rChar}${String(c).padStart(2, '0')}`;
                      const w = wellLookup[wid];
                      const val = w ? w[metric] : null;
                      const norm = typeof val === 'number' ? (val - minVal) / (maxVal - minVal) : 0;
                      const isSel = selectedWellId === wid;

                      return (
                        <button
                          key={wid}
                          type="button"
                          onClick={() => w && setSelectedWellId(wid)}
                          style={{
                            backgroundColor:
                              viewMode === 'heatmap' && typeof val === 'number'
                                ? lerpColor(norm, colorScale)
                                : undefined,
                          }}
                          title={
                            w
                              ? `${wid} (${w.compound || w.control_type}): ${metric}=${val ?? 'N/A'} | n=${w.qc_passed_cells} QC-passed`
                              : `${wid}: No cells`
                          }
                          className={`rounded border text-center overflow-hidden flex flex-col justify-between p-0.5 transition-transform ${
                            plateFormat === 96 ? 'h-12 text-[10px]' : 'h-7 text-[8px]'
                          } ${isSel ? 'ring-2 ring-navy-900 dark:ring-white scale-105 z-10' : 'border-slate-200 dark:border-slate-700'}`}
                        >
                          {viewMode === 'heatmap' ? (
                            <>
                              <span className={`font-mono font-semibold leading-none ${norm > 0.62 ? 'text-white' : 'text-slate-900'}`}>
                                {wid}
                              </span>
                              {plateFormat === 96 && typeof val === 'number' && (
                                <span className={`font-mono text-[9px] font-bold ${norm > 0.62 ? 'text-white' : 'text-slate-800'}`}>
                                  {val >= 1000 ? `${(val / 1000).toFixed(1)}k` : val.toFixed(1)}
                                </span>
                              )}
                            </>
                          ) : w ? (
                            <div className="w-full h-full flex flex-col">
                              <span className="text-[8px] font-mono leading-none">{wid}</span>
                              <div className="flex w-full flex-1 mt-0.5 rounded-sm overflow-hidden">
                                <div style={{ width: `${w.pct_g0_g1}%`, backgroundColor: POPULATION_COLORS['G0/G1'] }} />
                                <div style={{ width: `${w.pct_s}%`, backgroundColor: POPULATION_COLORS.S }} />
                                <div style={{ width: `${w.pct_g2}%`, backgroundColor: POPULATION_COLORS.G2 }} />
                                <div style={{ width: `${w.pct_m}%`, backgroundColor: POPULATION_COLORS.M }} />
                                <div style={{ width: `${w.pct_sub_g1}%`, backgroundColor: POPULATION_COLORS['Sub-G1'] }} />
                                <div style={{ width: `${w.pct_polyploid}%`, backgroundColor: POPULATION_COLORS.Polyploid }} />
                              </div>
                            </div>
                          ) : (
                            <span className="text-slate-300">{wid}</span>
                          )}
                        </button>
                      );
                    })}
                  </React.Fragment>
                ))}
              </div>
              {viewMode === 'heatmap' && (
                <div className="flex items-center justify-between text-[11px] text-slate-500 mt-3 px-2">
                  <span>Min: <strong>{minVal.toFixed(2)}</strong></span>
                  <span>Endpoint: <strong>{HEATMAP_ENDPOINTS.find((e) => e.key === metric)?.label}</strong> (Click any well to inspect single-cell plots)</span>
                  <span>Max: <strong>{maxVal.toFixed(2)}</strong></span>
                </div>
              )}
            </>
          )}
        </div>

        {/* Selected Well Inspector */}
        <div className="sci-card p-4 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-1.5">
            <Info className="h-4 w-4 text-teal-600" /> Well Inspector {selectedWellId ? `— ${selectedWellId}` : ''}
          </h3>
          {wellInspector?.well ? (
            <>
              <div className="grid grid-cols-2 gap-2 bg-slate-50 dark:bg-navy-800 p-2.5 rounded border border-slate-200 dark:border-slate-700">
                <div><span className="text-slate-500">Compound:</span> <strong>{wellInspector.well.compound || 'Unmapped'}</strong></div>
                <div><span className="text-slate-500">Dose:</span> <strong>{wellInspector.well.concentration ?? '—'} {wellInspector.well.concentration_unit}</strong></div>
                <div><span className="text-slate-500">Role:</span> <strong>{wellInspector.well.control_type}</strong></div>
                <div><span className="text-slate-500">Cells (QC/Tot):</span> <strong className="font-mono">{wellInspector.well.qc_passed_cells}/{wellInspector.well.total_cells}</strong></div>
                <div><span className="text-slate-500">G0/G1:</span> <strong className="text-blue-600">{wellInspector.well.pct_g0_g1}% ({wellInspector.well.count_g0_g1})</strong></div>
                <div><span className="text-slate-500">S Phase:</span> <strong className="text-green-600">{wellInspector.well.pct_s}% ({wellInspector.well.count_s})</strong></div>
                <div><span className="text-slate-500">G2 / M:</span> <strong className="text-orange-600">{wellInspector.well.pct_g2}%</strong> / <strong className="text-purple-600">{wellInspector.well.pct_m}%</strong></div>
                <div><span className="text-slate-500">CC3+ Apop:</span> <strong className="text-red-600">{wellInspector.well.pct_apoptotic}% ({wellInspector.well.count_apoptotic})</strong></div>
              </div>
              {wellInspector.dna_histogram && (
                <PlotlyChart
                  data={[
                    {
                      type: 'bar',
                      x: wellInspector.dna_histogram.x,
                      y: wellInspector.dna_histogram.counts,
                      marker: { color: '#0d9488' },
                    },
                  ]}
                  darkMode={darkMode}
                  height={175}
                  exportFilename={`well_${selectedWellId}_dna`}
                  layout={{
                    title: { text: `${selectedWellId} DNA Histogram`, font: { size: 12 } },
                    margin: { l: 38, r: 10, t: 28, b: 30 },
                    xaxis: { title: 'Calibrated DNA', range: [0, 4.2] },
                  }}
                />
              )}
              {wellInspector.dna_vs_edu && (
                <PlotlyChart
                  data={[
                    {
                      type: 'scattergl',
                      mode: 'markers',
                      x: wellInspector.dna_vs_edu.points.x,
                      y: wellInspector.dna_vs_edu.points.y,
                      marker: {
                        size: 3.5,
                        opacity: 0.7,
                        color: wellInspector.dna_vs_edu.points.phase.map((p: string) => POPULATION_COLORS[p] || '#64748b'),
                      },
                    },
                  ]}
                  darkMode={darkMode}
                  height={185}
                  exportFilename={`well_${selectedWellId}_dna_edu`}
                  layout={{
                    title: { text: `${selectedWellId} DNA vs EdU (arcsinh)`, font: { size: 12 } },
                    margin: { l: 40, r: 10, t: 28, b: 30 },
                    xaxis: { title: 'Calibrated DNA', range: [0, 4.2] },
                    yaxis: { title: 'EdU (arcsinh)' },
                  }}
                />
              )}
            </>
          ) : (
            <div className="text-slate-500">Click any populated well on the plate grid to inspect its single-cell distributions.</div>
          )}
        </div>
      </div>

      {/* Treatment Stacked Cell-Cycle Distribution Plot */}
      {summaries?.treatment_summaries?.length > 0 && (
        <div className="sci-card p-5 space-y-3">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-teal-600" />
            Treatment-Level Cell-Cycle Composition (Mean across Wells — Denominator: {summaries.denominator_label})
          </h3>
          <PlotlyChart
            data={stackedTreatmentTraces}
            darkMode={darkMode}
            height={340}
            exportFilename="treatment_cell_cycle_stacked"
            layout={{
              barmode: 'stack',
              yaxis: { title: 'Cell Population (%)' },
              xaxis: { tickangle: -32 },
              legend: { orientation: 'h', y: 1.12 },
              margin: { l: 55, r: 20, t: 45, b: 105 },
            }}
          />
        </div>
      )}

      {/* Structured Observations vs Tentative Interpretations */}
      {summaries?.structured_findings?.length > 0 && (
        <div className="sci-card p-5 space-y-2.5">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
            Structured Phenotypic Observations (Observations Strictly Separated from Tentative Interpretations)
          </h3>
          <div className="space-y-2 max-h-56 overflow-auto text-xs">
            {summaries.structured_findings.map((f: any, idx: number) => (
              <div key={idx} className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="font-semibold text-navy-900 dark:text-white">{f.treatment} ({f.cell_line})</div>
                <div><span className="font-medium text-teal-700 dark:text-teal-300">Observed:</span> {f.observation}</div>
                <div><span className="font-medium text-slate-600 dark:text-slate-300">Tentative interpretation:</span> {f.tentative_interpretation}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Full Well-Level Quantification Table */}
      {summaries?.wells?.length > 0 && (
        <div className="sci-card p-5 space-y-3">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
            Well-Level Counts &amp; Percentages ({summaries.wells.length} Wells)
          </h3>
          <VirtualDataTable
            columns={[
              'well_id', 'compound', 'concentration', 'concentration_unit', 'control_type',
              'total_cells', 'qc_passed_cells', 'count_g0_g1', 'pct_g0_g1',
              'count_s', 'pct_s', 'count_g2', 'pct_g2', 'count_m', 'pct_m',
              'count_apoptotic', 'pct_apoptotic', 'pct_sub_g1', 'pct_polyploid', 'g2_g1_ratio',
            ]}
            rows={summaries.wells}
            maxHeight={340}
          />
        </div>
      )}
    </div>
  );
};
