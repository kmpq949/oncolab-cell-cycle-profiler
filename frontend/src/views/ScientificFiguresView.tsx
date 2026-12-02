import React, { useEffect, useMemo, useState } from 'react';
import { BarChart3, Download, Palette } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import { POPULATION_COLORS, type AnalysisRun } from '../types/api';

interface ScientificFiguresViewProps {
  activeRun: AnalysisRun | null;
  denominator: string;
  darkMode: boolean;
}

const FIGURE_TYPES = [
  { key: 'overlaid_dna_histogram', label: 'Overlaid DNA-Content Histograms (KDE)' },
  { key: 'stacked_cell_cycle', label: 'Stacked Cell-Cycle Distribution' },
  { key: 'grouped_phase_bars', label: 'Grouped Phase & Apoptosis Bars (Mean ± SD)' },
  { key: 'redistribution_waterfall', label: 'Redistribution Waterfall (Δ vs Vehicle)' },
  { key: 'marker_distributions', label: 'Marker Intensity Distributions (Boxplot/Violin)' },
  { key: 'apoptosis_vs_proliferation', label: 'Apoptosis vs Proliferation Quadrant' },
  { key: 'potency_vs_emax', label: 'Potency (pEC50) vs Maximum Effect' },
  { key: 'phenotype_heatmap', label: 'Concentration-Dependent Phenotype Heatmap' },
  { key: 'time_course', label: 'Time-Course Phase & Apoptosis Trajectory' },
];

const PALETTE = ['#0f172a', '#0d9488', '#2563eb', '#ea580c', '#9333ea', '#dc2626', '#16a34a', '#92400e'];

export const ScientificFiguresView: React.FC<ScientificFiguresViewProps> = ({
  activeRun,
  denominator,
  darkMode,
}) => {
  const [figureType, setFigureType] = useState('overlaid_dna_histogram');
  const [endpoint, setEndpoint] = useState('pct_s');
  const [marker, setMarker] = useState<'edu' | 'ph3' | 'cc3' | 'dna'>('edu');
  const [figData, setFigData] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');

  // Publication customization options
  const [titleOverride, setTitleOverride] = useState('');
  const [xLabelOverride, setXLabelOverride] = useState('');
  const [yLabelOverride, setYLabelOverride] = useState('');
  const [widthIn, setWidthIn] = useState(8.5);
  const [heightIn, setHeightIn] = useState(5.2);
  const [dpi, setDpi] = useState(300);
  const [fontSize, setFontSize] = useState(10);
  const [showErrorBars, setShowErrorBars] = useState(true);
  const [showLegend, setShowLegend] = useState(true);
  const [background, setBackground] = useState<'white' | '#f8fafc' | 'transparent'>('white');
  const [colors, setColors] = useState<Record<string, string>>({
    'G0/G1': POPULATION_COLORS['G0/G1'],
    S: POPULATION_COLORS.S,
    G2: POPULATION_COLORS.G2,
    M: POPULATION_COLORS.M,
    'Apoptotic (CC3+)': POPULATION_COLORS['Apoptotic (CC3+)'],
    Polyploid: POPULATION_COLORS.Polyploid,
  });

  const activeRunId = activeRun?.id;
  useEffect(() => {
    if (!activeRunId) return;
    setLoading(true);
    setErr('');
    api
      .getFigureData({
        run_id: activeRunId,
        figure_type: figureType,
        denominator,
        endpoint,
        marker,
      })
      .then((d) => setFigData(d))
      .catch((e: any) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [activeRunId, figureType, denominator, endpoint, marker]);

  const { traces, layout } = useMemo(() => {
    if (!figData) return { traces: [], layout: {} };
    const ftype = figData.figure_type;
    const baseLayout: Record<string, any> = {
      title: titleOverride || figData.title,
      xaxis: { title: xLabelOverride || figData.x_label || '' },
      yaxis: { title: yLabelOverride || figData.y_label || '' },
      showlegend: showLegend,
      font: { size: fontSize + 1 },
    };

    if (ftype === 'overlaid_dna_histogram') {
      const tr = (figData.series || []).map((s: any, idx: number) => ({
        type: 'scatter',
        mode: 'lines',
        fill: 'tozeroy',
        name: `${s.label} (n=${s.n_cells.toLocaleString()})`,
        x: s.x,
        y: s.density,
        line: { color: PALETTE[idx % PALETTE.length], width: 2 },
      }));
      return {
        traces: tr,
        layout: {
          ...baseLayout,
          shapes: [
            { type: 'line', x0: 1.0, x1: 1.0, y0: 0, y1: 1, yref: 'paper', line: { color: '#2563eb', dash: 'dash', width: 1.3 } },
            { type: 'line', x0: 2.0, x1: 2.0, y0: 0, y1: 1, yref: 'paper', line: { color: '#ea580c', dash: 'dash', width: 1.3 } },
          ],
        },
      };
    }

    if (ftype === 'stacked_cell_cycle') {
      const phases = ['G0/G1', 'S', 'G2', 'M', 'Sub-G1', 'Polyploid'];
      const tr = phases.map((ph) => ({
        type: 'bar',
        name: ph,
        x: figData.labels,
        y: figData.phases[ph]?.mean || [],
        marker: { color: colors[ph] || POPULATION_COLORS[ph] || '#64748b' },
      }));
      return {
        traces: tr,
        layout: { ...baseLayout, barmode: 'stack', xaxis: { ...baseLayout.xaxis, tickangle: -32 }, margin: { l: 55, r: 20, t: 45, b: 110 } },
      };
    }

    if (ftype === 'grouped_phase_bars') {
      const phases = ['G0/G1', 'S', 'G2', 'M', 'Apoptotic (CC3+)'];
      const labels = (figData.labels || []).slice(0, 12);
      const tr = phases.map((ph) => ({
        type: 'bar',
        name: ph,
        x: labels,
        y: (figData.phases[ph]?.mean || []).slice(0, 12),
        error_y: showErrorBars ? { type: 'data', array: (figData.phases[ph]?.sd || []).slice(0, 12), visible: true } : undefined,
        marker: { color: colors[ph] || POPULATION_COLORS[ph] || '#64748b' },
      }));
      return {
        traces: tr,
        layout: { ...baseLayout, barmode: 'group', xaxis: { ...baseLayout.xaxis, tickangle: -30 }, margin: { l: 55, r: 20, t: 45, b: 105 } },
      };
    }

    if (ftype === 'redistribution_waterfall') {
      const items = figData.items || [];
      return {
        traces: [
          {
            type: 'bar',
            x: items.map((it: any) => it.label),
            y: items.map((it: any) => it.mean_delta),
            error_y: showErrorBars ? { type: 'data', array: items.map((it: any) => it.sd_delta), visible: true } : undefined,
            marker: { color: items.map((it: any) => (it.mean_delta < 0 ? '#dc2626' : '#0d9488')) },
          },
        ],
        layout: { ...baseLayout, xaxis: { ...baseLayout.xaxis, tickangle: -35 }, margin: { l: 55, r: 20, t: 45, b: 115 } },
      };
    }

    if (ftype === 'marker_distributions') {
      const groups = figData.groups || [];
      const tr = groups.map((g: any, idx: number) => ({
        type: 'violin',
        name: g.label,
        y: g.sample_values,
        box: { visible: true },
        meanline: { visible: true },
        line: { color: PALETTE[idx % PALETTE.length] },
      }));
      return {
        traces: tr,
        layout: { ...baseLayout, xaxis: { ...baseLayout.xaxis, tickangle: -28 }, margin: { l: 55, r: 20, t: 45, b: 105 } },
      };
    }

    if (ftype === 'apoptosis_vs_proliferation') {
      const pts = figData.points || [];
      const byComp: Record<string, any[]> = {};
      pts.forEach((p: any) => {
        if (!byComp[p.compound]) byComp[p.compound] = [];
        byComp[p.compound].push(p);
      });
      const tr = Object.entries(byComp).map(([comp, arr], idx) => ({
        type: 'scatter',
        mode: 'markers',
        name: comp,
        x: arr.map((p) => p.pct_s),
        y: arr.map((p) => p.pct_apoptotic),
        text: arr.map((p) => `${p.label} (n=${p.mean_cells} cells/well)`),
        marker: {
          size: arr.map((p) => Math.max(8, Math.min(24, p.mean_cells / 14))),
          color: PALETTE[idx % PALETTE.length],
          opacity: 0.85,
          line: { color: '#ffffff', width: 1 },
        },
      }));
      const shapes: any[] = [];
      if (figData.vehicle_s !== null && figData.vehicle_s !== undefined) {
        shapes.push({ type: 'line', x0: figData.vehicle_s, x1: figData.vehicle_s, y0: 0, y1: 1, yref: 'paper', line: { color: '#64748b', dash: 'dash' } });
      }
      if (figData.vehicle_apoptotic !== null && figData.vehicle_apoptotic !== undefined) {
        shapes.push({ type: 'line', x0: 0, x1: 1, xref: 'paper', y0: figData.vehicle_apoptotic, y1: figData.vehicle_apoptotic, line: { color: '#64748b', dash: 'dash' } });
      }
      return { traces: tr, layout: { ...baseLayout, shapes } };
    }

    if (ftype === 'potency_vs_emax') {
      const pts = figData.points || [];
      return {
        traces: [
          {
            type: 'scatter',
            mode: 'markers+text',
            text: pts.map((p: any) => p.compound),
            textposition: 'top center',
            x: pts.map((p: any) => p.pec50),
            y: pts.map((p: any) => p.max_observed_effect),
            marker: { size: 12, color: '#0d9488' },
          },
        ],
        layout: baseLayout,
      };
    }

    if (ftype === 'phenotype_heatmap') {
      return {
        traces: [
          {
            type: 'heatmap',
            x: figData.x_labels,
            y: figData.y_labels,
            z: figData.z,
            colorscale: 'Viridis',
          },
        ],
        layout: { ...baseLayout, margin: { l: 155, r: 20, t: 45, b: 60 } },
      };
    }

    if (ftype === 'time_course') {
      const tr = (figData.series || []).map((s: any, idx: number) => ({
        type: 'scatter',
        mode: 'lines+markers',
        name: s.compound,
        x: s.time_points,
        y: s.mean,
        error_y: showErrorBars ? { type: 'data', array: s.sd, visible: true } : undefined,
        line: { color: PALETTE[idx % PALETTE.length], width: 2 },
      }));
      return { traces: tr, layout: baseLayout };
    }

    return { traces: [], layout: baseLayout };
  }, [figData, titleOverride, xLabelOverride, yLabelOverride, showLegend, fontSize, showErrorBars, colors]);

  const handleExport = async (fmt: 'svg' | 'pdf' | 'png' | 'tiff') => {
    if (!activeRun) return;
    setErr('');
    try {
      await api.downloadPublicationFigure({
        run_id: activeRun.id,
        figure_type: figureType,
        denominator,
        endpoint,
        marker,
        format: fmt,
        width_in: widthIn,
        height_in: heightIn,
        dpi,
        title_override: titleOverride || null,
        x_label_override: xLabelOverride || null,
        y_label_override: yLabelOverride || null,
        font_size: fontSize,
        show_error_bars: showErrorBars,
        show_legend: showLegend,
        background,
        color_overrides: colors,
      });
    } catch (e: any) {
      setErr(`Export failed: ${e.message}`);
    }
  };

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Complete a classification run first to generate publication-quality figures.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="sci-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-teal-600" />
            Publication-Quality Scientific Figures Studio
          </h2>
          <p className="text-xs text-slate-500">
            Generate customizable vector-compatible figures and export directly to true vector SVG, vector PDF, 300-DPI PNG, or LZW-compressed TIFF.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(['svg', 'pdf', 'png', 'tiff'] as const).map((fmt) => (
            <button key={fmt} type="button" onClick={() => handleExport(fmt)} className="sci-btn-primary !text-xs">
              <Download className="h-3.5 w-3.5" /> Export {fmt.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {err && <div className="p-3 rounded bg-red-50 text-xs text-red-700 border border-red-200">{err}</div>}

      <div className="grid grid-cols-1 xl:grid-cols-4 gap-4">
        {/* Customization Controls */}
        <div className="sci-card p-4 space-y-3 text-xs">
          <div className="font-semibold text-sm text-navy-900 dark:text-white flex items-center gap-1.5">
            <Palette className="h-4 w-4 text-teal-600" /> Figure Configuration
          </div>
          <div>
            <label className="block font-medium mb-1">Figure Type</label>
            <select value={figureType} onChange={(e) => setFigureType(e.target.value)} className="sci-input">
              {FIGURE_TYPES.map((ft) => (
                <option key={ft.key} value={ft.key}>{ft.label}</option>
              ))}
            </select>
          </div>
          {['redistribution_waterfall', 'potency_vs_emax', 'time_course'].includes(figureType) && (
            <div>
              <label className="block font-medium mb-1">Endpoint</label>
              <select value={endpoint} onChange={(e) => setEndpoint(e.target.value)} className="sci-input">
                <option value="pct_s">S Phase (%)</option>
                <option value="pct_g0_g1">G0/G1 (%)</option>
                <option value="pct_g2">G2 (%)</option>
                <option value="pct_m">M Phase (%)</option>
                <option value="pct_apoptotic">Cleaved Caspase-3+ (%)</option>
              </select>
            </div>
          )}
          {figureType === 'marker_distributions' && (
            <div>
              <label className="block font-medium mb-1">Fluorescence Marker</label>
              <select value={marker} onChange={(e) => setMarker(e.target.value as any)} className="sci-input">
                <option value="edu">EdU (arcsinh)</option>
                <option value="ph3">Phospho-H3 (arcsinh)</option>
                <option value="cc3">Cleaved Caspase-3 (arcsinh)</option>
                <option value="dna">Calibrated DNA (G1 = 1.0)</option>
              </select>
            </div>
          )}
          <div>
            <label className="block font-medium mb-1">Custom Title</label>
            <input value={titleOverride} onChange={(e) => setTitleOverride(e.target.value)} placeholder="Auto" className="sci-input" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-medium mb-1">X Label</label>
              <input value={xLabelOverride} onChange={(e) => setXLabelOverride(e.target.value)} placeholder="Auto" className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">Y Label</label>
              <input value={yLabelOverride} onChange={(e) => setYLabelOverride(e.target.value)} placeholder="Auto" className="sci-input" />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block font-medium mb-1">Width (in)</label>
              <input type="number" step="0.5" value={widthIn} onChange={(e) => setWidthIn(Number(e.target.value) || 8)} className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">Height (in)</label>
              <input type="number" step="0.5" value={heightIn} onChange={(e) => setHeightIn(Number(e.target.value) || 5)} className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">DPI</label>
              <input type="number" step="50" value={dpi} onChange={(e) => setDpi(Number(e.target.value) || 300)} className="sci-input" />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-medium mb-1">Font Size (pt)</label>
              <input type="number" min={7} max={18} value={fontSize} onChange={(e) => setFontSize(Number(e.target.value) || 10)} className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">Background</label>
              <select value={background} onChange={(e) => setBackground(e.target.value as any)} className="sci-input">
                <option value="white">White</option>
                <option value="#f8fafc">Light Neutral</option>
                <option value="transparent">Transparent</option>
              </select>
            </div>
          </div>
          <div className="flex gap-4 pt-1">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={showErrorBars} onChange={(e) => setShowErrorBars(e.target.checked)} />
              <span>Error bars (SD)</span>
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={showLegend} onChange={(e) => setShowLegend(e.target.checked)} />
              <span>Legend</span>
            </label>
          </div>

          <div className="pt-2 border-t border-slate-200 dark:border-slate-700 space-y-1.5">
            <div className="font-medium text-slate-600 dark:text-slate-300">Population Color Scheme</div>
            <div className="grid grid-cols-2 gap-1.5">
              {Object.entries(colors).map(([ph, hex]) => (
                <label key={ph} className="flex items-center gap-1.5 text-[11px]">
                  <input
                    type="color"
                    value={hex}
                    onChange={(e) => setColors({ ...colors, [ph]: e.target.value })}
                    className="h-5 w-6 rounded cursor-pointer border-0"
                  />
                  <span className="truncate">{ph}</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        {/* Interactive Preview */}
        <div className="xl:col-span-3 sci-card p-4">
          {loading ? (
            <div className="p-8 text-xs text-slate-500">Computing full-dataset figure geometry...</div>
          ) : (
            <PlotlyChart
              data={traces}
              layout={layout}
              darkMode={darkMode}
              height={490}
              exportFilename={`oncolab_${figureType}`}
            />
          )}
        </div>
      </div>
    </div>
  );
};
