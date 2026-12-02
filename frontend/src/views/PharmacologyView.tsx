import React, { useMemo, useState } from 'react';
import { Activity, TrendingDown } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import type { AnalysisRun } from '../types/api';

interface PharmacologyViewProps {
  activeRun: AnalysisRun | null;
  denominator: string;
  darkMode: boolean;
  onNavigate: (tab: string) => void;
}

const PHARM_ENDPOINTS: { key: string; label: string }[] = [
  { key: 'pct_s', label: 'S Phase (%)' },
  { key: 'pct_g0_g1', label: 'G0/G1 (%)' },
  { key: 'pct_g2', label: 'G2 (%)' },
  { key: 'pct_m', label: 'M Phase — Mitotic Index (%)' },
  { key: 'pct_apoptotic', label: 'Cleaved Caspase-3+ Apoptosis (%)' },
  { key: 'pct_edu_pos', label: 'EdU+ Fraction (%)' },
  { key: 'qc_passed_cells', label: 'QC-Passed Cell Count' },
  { key: 'count_s', label: 'Absolute S-Phase Cell Count' },
  { key: 'count_m', label: 'Absolute Mitotic Cell Count' },
  { key: 'count_apoptotic', label: 'Absolute Apoptotic Cell Count' },
  { key: 'mean_edu', label: 'Mean EdU Incorporation Intensity' },
];

const CURVE_COLORS = ['#0d9488', '#2563eb', '#ea580c', '#9333ea', '#dc2626', '#16a34a'];

export const PharmacologyView: React.FC<PharmacologyViewProps> = ({
  activeRun,
  denominator,
  darkMode,
  onNavigate,
}) => {
  const [endpoint, setEndpoint] = useState('pct_s');
  const [model, setModel] = useState<'4pl' | '3pl'>('4pl');
  const [direction, setDirection] = useState<'auto' | 'decreasing' | 'increasing'>('auto');
  const [absThreshold, setAbsThreshold] = useState('');
  const [t0Wells, setT0Wells] = useState('');
  const [t0Override, setT0Override] = useState('');
  const [result, setResult] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const handleFit = async () => {
    if (!activeRun) return;
    setBusy(true);
    setErr('');
    try {
      const res = await api.fitPharmacology({
        run_id: activeRun.id,
        endpoint,
        denominator,
        model,
        direction,
        absolute_threshold: absThreshold !== '' ? Number(absThreshold) : null,
        t0_wells: t0Wells
          .split(',')
          .map((s) => s.trim().toUpperCase())
          .filter(Boolean),
        t0_baseline_override: t0Override !== '' ? Number(t0Override) : null,
      });
      setResult(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const curveTraces = useMemo(() => {
    if (!result?.fits) return [];
    const traces: any[] = [];
    result.fits.forEach((f: any, idx: number) => {
      if (!f.fit_succeeded || !f.curve) return;
      const col = CURVE_COLORS[idx % CURVE_COLORS.length];
      const lbl = `${f.compound} (${f.cell_line})`;
      traces.push({
        type: 'scatter',
        mode: 'lines',
        name: `${lbl} — EC50=${f.relative_ec50_nM.toFixed(1)} nM`,
        x: f.curve.concentration_uM,
        y: f.curve.response,
        line: { color: col, width: 2.5 },
      });
      traces.push({
        type: 'scatter',
        mode: 'markers',
        name: `${lbl} (wells)`,
        showlegend: false,
        x: f.observed_points.map((p: any) => p.concentration_uM),
        y: f.observed_points.map((p: any) => p.response),
        marker: { color: col, size: 6.5, opacity: 0.78 },
      });
    });
    return traces;
  }, [result]);

  const residualTraces = useMemo(() => {
    if (!result?.fits) return [];
    const traces: any[] = [];
    result.fits.forEach((f: any, idx: number) => {
      if (!f.fit_succeeded || !f.observed_points) return;
      traces.push({
        type: 'scatter',
        mode: 'markers',
        name: `${f.compound}`,
        x: f.observed_points.map((p: any) => p.concentration_uM),
        y: f.observed_points.map((p: any) => p.residual),
        marker: { color: CURVE_COLORS[idx % CURVE_COLORS.length], size: 6 },
      });
    });
    return traces;
  }, [result]);

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Complete classification first to run replicate-aware concentration-response pharmacology fitting.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <TrendingDown className="h-4 w-4 text-teal-600" />
              Concentration-Response Pharmacology Engine (3PL / 4PL)
            </h2>
            <p className="text-xs text-slate-500">
              Uses individual wells as the experimental unit (never single cells). Absolute IC50 is withheld if threshold is not reached; GI50/GR50 requires Time-Zero (T0) measurements.
            </p>
          </div>
          <div className="flex gap-2">
            <button type="button" disabled={busy} onClick={handleFit} className="sci-btn-primary">
              <Activity className="h-3.5 w-3.5" /> Fit Dose-Response Curves
            </button>
            <button type="button" onClick={() => onNavigate('figures')} className="sci-btn-secondary">
              Next: Scientific Figures →
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-6 gap-3 text-xs">
          <div className="md:col-span-2">
            <label className="block font-medium mb-1">Quantitative Endpoint</label>
            <select value={endpoint} onChange={(e) => setEndpoint(e.target.value)} className="sci-input">
              {PHARM_ENDPOINTS.map((ep) => (
                <option key={ep.key} value={ep.key}>{ep.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Logistic Model</label>
            <select value={model} onChange={(e) => setModel(e.target.value as any)} className="sci-input">
              <option value="4pl">4-Parameter Logistic (4PL)</option>
              <option value="3pl">3-Parameter Logistic (Hill = 1.0)</option>
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Response Direction</label>
            <select value={direction} onChange={(e) => setDirection(e.target.value as any)} className="sci-input">
              <option value="auto">Auto-detect</option>
              <option value="decreasing">Decreasing</option>
              <option value="increasing">Increasing</option>
            </select>
          </div>
          <div>
            <label className="block font-medium mb-1">Abs Threshold (opt.)</label>
            <input
              type="number"
              step="any"
              placeholder="e.g. 50"
              value={absThreshold}
              onChange={(e) => setAbsThreshold(e.target.value)}
              className="sci-input"
            />
          </div>
          <div>
            <label className="block font-medium mb-1">T0 Baseline / Wells (GI50/GR50)</label>
            <div className="flex gap-1">
              <input
                type="number"
                step="any"
                placeholder="T0 count"
                value={t0Override}
                onChange={(e) => setT0Override(e.target.value)}
                className="sci-input"
                title="Optional separate-plate T0 baseline cell count"
              />
              <input
                placeholder="A01,A02"
                value={t0Wells}
                onChange={(e) => setT0Wells(e.target.value)}
                className="sci-input"
                title="Optional on-plate T0 wells"
              />
            </div>
          </div>
        </div>

        {err && <div className="text-xs text-red-600">{err}</div>}
      </div>

      {result && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 sci-card p-4">
              <PlotlyChart
                data={curveTraces}
                darkMode={darkMode}
                height={380}
                exportFilename={`pharmacology_${endpoint}`}
                layout={{
                  title: `Dose-Response Curves — ${PHARM_ENDPOINTS.find((e) => e.key === endpoint)?.label || endpoint}`,
                  xaxis: { title: 'Concentration (µM, log10 scale)', type: 'log' },
                  yaxis: { title: endpoint },
                  legend: { orientation: 'h', y: -0.2 },
                }}
              />
            </div>
            <div className="sci-card p-4">
              <PlotlyChart
                data={residualTraces}
                darkMode={darkMode}
                height={380}
                exportFilename={`residuals_${endpoint}`}
                layout={{
                  title: 'Fit Residuals (Observed − Predicted)',
                  xaxis: { title: 'Concentration (µM)', type: 'log' },
                  yaxis: { title: 'Residual' },
                  shapes: [{ type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0, y1: 0, line: { color: '#64748b', dash: 'dash' } }],
                  legend: { orientation: 'h', y: -0.2 },
                }}
              />
            </div>
          </div>

          <div className="sci-card p-5 overflow-auto">
            <h3 className="text-sm font-semibold text-navy-900 dark:text-white mb-3">
              Fitted Pharmacology Potency Table ({result.fits.length} Series • Unit: Well Replicates)
            </h3>
            <table className="min-w-full text-xs border-collapse">
              <thead className="bg-navy-900 text-white">
                <tr>
                  <th className="px-2.5 py-2 text-left">Model</th>
                  <th className="px-2.5 py-2 text-left">Compound</th>
                  <th className="px-2.5 py-2 text-left">Dir</th>
                  <th className="px-2.5 py-2 text-right">Rel EC50/IC50 (nM)</th>
                  <th className="px-2.5 py-2 text-right">95% CI (µM)</th>
                  {result.t0_provided && <th className="px-2.5 py-2 text-right">GI50 (µM)</th>}
                  {result.t0_provided && <th className="px-2.5 py-2 text-right">GR50 (µM) / GRmax</th>}
                  <th className="px-2.5 py-2 text-right">Emax</th>
                  <th className="px-2.5 py-2 text-right">Hill</th>
                  <th className="px-2.5 py-2 text-right">AUC</th>
                  <th className="px-2.5 py-2 text-right">R²</th>
                  <th className="px-2.5 py-2 text-right">RMSE</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                {result.fits.map((f: any, idx: number) => (
                  <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-navy-800">
                    <td className="px-2.5 py-2">{f.cell_line}</td>
                    <td className="px-2.5 py-2 font-semibold">{f.compound}</td>
                    <td className="px-2.5 py-2">{f.direction || '—'}</td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {f.fit_succeeded && typeof f.relative_ec50_nM === 'number' ? f.relative_ec50_nM.toFixed(1) : 'N/A'}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {typeof f.ec50_ci95_low_uM === 'number' && typeof f.ec50_ci95_high_uM === 'number'
                        ? `[${f.ec50_ci95_low_uM.toExponential(2)}, ${f.ec50_ci95_high_uM.toExponential(2)}]`
                        : '—'}
                    </td>
                    {result.t0_provided && (
                      <td className="px-2.5 py-2 text-right font-mono">{f.gi50_uM ?? '—'}</td>
                    )}
                    {result.t0_provided && (
                      <td className="px-2.5 py-2 text-right font-mono">
                        {f.gr50_uM ?? '—'} / {f.grmax ?? '—'}
                      </td>
                    )}
                    <td className="px-2.5 py-2 text-right font-mono">{f.emax_fitted ?? '—'}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{f.hill_slope ?? '—'}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{f.auc_log10 ?? '—'}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{f.r_squared ?? '—'}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{f.rmse ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="text-[11px] text-slate-500 mt-3">
              GI50/GR50 Policy: {result.t0_provided ? 'Time-Zero (T0) baseline supplied — GI50 & Hafner GR50/GRmax computed where growth threshold is crossed.' : 'Not computed — requires explicit Time-Zero (T0) measurements; never calculated from endpoint DMSO normalization alone.'}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
