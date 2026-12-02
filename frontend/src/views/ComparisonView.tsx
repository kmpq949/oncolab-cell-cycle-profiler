import React, { useMemo, useState } from 'react';
import { AlertTriangle, GitCompare } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import type { AnalysisRun } from '../types/api';

interface ComparisonViewProps {
  allRuns: AnalysisRun[];
  denominator: string;
  darkMode: boolean;
}

export const ComparisonView: React.FC<ComparisonViewProps> = ({ allRuns, denominator, darkMode }) => {
  const [selectedIds, setSelectedIds] = useState<string[]>(() => allRuns.slice(0, 2).map((r) => r.id));
  const [endpoint, setEndpoint] = useState('pct_s');
  const [result, setResult] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const toggleRun = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleCompare = async () => {
    if (selectedIds.length < 2) {
      setErr('Select at least 2 saved analysis runs (across plates or gate versions) to compare.');
      return;
    }
    setBusy(true);
    setErr('');
    try {
      const res = await api.compareRuns({ run_ids: selectedIds, endpoint, denominator });
      setResult(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const concordanceTraces = useMemo(() => {
    if (!result?.matched_treatments || !result?.run_overviews || result.run_overviews.length < 2) return [];
    const labelA = result.run_overviews[0].run_label;
    const labelB = result.run_overviews[1].run_label;
    const pts = result.matched_treatments.filter(
      (r: any) => r.values_by_run[labelA] !== null && r.values_by_run[labelB] !== null
    );
    const xs = pts.map((p: any) => p.values_by_run[labelA]);
    const ys = pts.map((p: any) => p.values_by_run[labelB]);
    const maxV = Math.max(10, ...xs, ...ys);
    return [
      {
        type: 'scatter',
        mode: 'markers',
        name: 'Matched Treatments',
        x: xs,
        y: ys,
        text: pts.map((p: any) => p.treatment),
        marker: { size: 8, color: '#0d9488', opacity: 0.85 },
      },
      {
        type: 'scatter',
        mode: 'lines',
        name: 'Identity (y = x)',
        x: [0, maxV],
        y: [0, maxV],
        line: { color: '#64748b', dash: 'dash', width: 1.5 },
      },
    ];
  }, [result]);

  return (
    <div className="space-y-5">
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <GitCompare className="h-4 w-4 text-teal-600" />
              Multi-Plate &amp; Analysis-Version Comparison
            </h2>
            <p className="text-xs text-slate-500">
              Compare 2 or more saved analysis runs across biological replicate plates or gate versions. Automatically audits DNA calibration drift and threshold consistency.
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select value={endpoint} onChange={(e) => setEndpoint(e.target.value)} className="sci-input w-44">
              <option value="pct_s">S Phase (%)</option>
              <option value="pct_g0_g1">G0/G1 (%)</option>
              <option value="pct_g2">G2 (%)</option>
              <option value="pct_m">M Phase (%)</option>
              <option value="pct_apoptotic">Cleaved Caspase-3+ (%)</option>
              <option value="qc_passed_cells">QC-Passed Cells</option>
            </select>
            <button type="button" disabled={busy || selectedIds.length < 2} onClick={handleCompare} className="sci-btn-primary">
              Compare {selectedIds.length} Runs
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 text-xs max-h-48 overflow-auto">
          {allRuns.length < 2 && (
            <div className="text-slate-500 col-span-full">
              At least 2 saved analysis runs are needed. Re-run classification with adjusted gates or classify a second plate to compare runs.
            </div>
          )}
          {allRuns.map((r) => {
            const checked = selectedIds.includes(r.id);
            return (
              <label
                key={r.id}
                className={`p-2.5 rounded border cursor-pointer flex items-start gap-2 ${
                  checked
                    ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/30'
                    : 'border-slate-200 dark:border-slate-700'
                }`}
              >
                <input type="checkbox" checked={checked} onChange={() => toggleRun(r.id)} className="mt-0.5" />
                <div>
                  <div className="font-semibold">v{r.version_number} — {r.name}</div>
                  <div className="text-[11px] text-slate-500">
                    {new Date(r.created_at).toLocaleString()} • G1: {r.dna_calibration?.g1_peak_raw}
                  </div>
                </div>
              </label>
            );
          })}
        </div>

        {err && <div className="text-xs text-red-600">{err}</div>}
      </div>

      {result && (
        <>
          {result.warnings?.length > 0 && (
            <div className="p-3 rounded bg-amber-50 dark:bg-amber-950/30 border border-amber-300 text-xs text-amber-900 dark:text-amber-200 space-y-1">
              {result.warnings.map((w: string, i: number) => (
                <div key={i} className="flex items-start gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" /> <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
            <div className="sci-card p-3.5">
              <div className="text-slate-500">Runs Compared</div>
              <div className="text-xl font-bold font-mono">{result.runs_compared}</div>
            </div>
            <div className="sci-card p-3.5">
              <div className="text-slate-500">Raw G1 Peak Spread</div>
              <div className="text-xl font-bold font-mono">{result.g1_peak_spread_pct}%</div>
            </div>
            <div className="sci-card p-3.5">
              <div className="text-slate-500">Median Inter-Run CV</div>
              <div className="text-xl font-bold font-mono">{result.median_inter_run_cv_pct ?? 'N/A'}%</div>
            </div>
            <div className="sci-card p-3.5">
              <div className="text-slate-500">Pearson r / Spearman ρ</div>
              <div className="text-xl font-bold font-mono">
                {result.concordance?.pearson_r ?? 'N/A'} / {result.concordance?.spearman_rho ?? 'N/A'}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="sci-card p-4">
              <PlotlyChart
                data={concordanceTraces}
                darkMode={darkMode}
                height={340}
                exportFilename="cross_run_concordance"
                layout={{
                  title: `Cross-Run Concordance — ${result.endpoint}`,
                  xaxis: { title: result.run_overviews[0]?.run_label || 'Run A' },
                  yaxis: { title: result.run_overviews[1]?.run_label || 'Run B' },
                }}
              />
            </div>

            <div className="sci-card p-4 overflow-auto">
              <h3 className="text-sm font-semibold mb-2">Matched Treatments Matrix ({result.endpoint})</h3>
              <table className="min-w-full text-xs border-collapse">
                <thead className="bg-navy-900 text-white">
                  <tr>
                    <th className="px-2 py-1.5 text-left">Treatment</th>
                    {result.run_overviews.map((ro: any) => (
                      <th key={ro.run_id} className="px-2 py-1.5 text-right">{ro.run_label}</th>
                    ))}
                    <th className="px-2 py-1.5 text-right">Mean ± SD</th>
                    <th className="px-2 py-1.5 text-right">CV%</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                  {result.matched_treatments.map((mt: any, idx: number) => (
                    <tr key={idx}>
                      <td className="px-2 py-1.5 font-medium">{mt.treatment}</td>
                      {result.run_overviews.map((ro: any) => (
                        <td key={ro.run_id} className="px-2 py-1.5 text-right font-mono">
                          {mt.values_by_run[ro.run_label] ?? '—'}
                        </td>
                      ))}
                      <td className="px-2 py-1.5 text-right font-mono">
                        {mt.mean_across_runs} ± {mt.sd_across_runs}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{mt.cv_pct ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
