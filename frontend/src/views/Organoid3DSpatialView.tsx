import React, { useMemo, useState } from 'react';
import { AlertTriangle, Box, Layers } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import { VirtualDataTable } from '../components/VirtualDataTable';
import { POPULATION_COLORS, type AnalysisRun } from '../types/api';

interface Organoid3DSpatialViewProps {
  activeRun: AnalysisRun | null;
  darkMode: boolean;
}

export const Organoid3DSpatialView: React.FC<Organoid3DSpatialViewProps> = ({ activeRun, darkMode }) => {
  const [coreRadius, setCoreRadius] = useState(0.55);
  const [minCells, setMinCells] = useState(15);
  const [res, setRes] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const handleAnalyze = async () => {
    if (!activeRun) return;
    setBusy(true);
    setErr('');
    try {
      const data = await api.analyzeOrganoids3D({
        run_id: activeRun.id,
        core_radius_fraction: coreRadius,
        min_cells_per_organoid: minCells,
      });
      setRes(data);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const zoneTraces = useMemo(() => {
    if (!res?.zone_comparison?.core) return [];
    const metrics = [
      ['G0/G1 %', 'pct_g0_g1', POPULATION_COLORS['G0/G1']],
      ['S Phase %', 'pct_s', POPULATION_COLORS.S],
      ['G2 %', 'pct_g2', POPULATION_COLORS.G2],
      ['M Phase %', 'pct_m', POPULATION_COLORS.M],
      ['Apoptotic (CC3+) %', 'pct_apoptotic', POPULATION_COLORS['Apoptotic (CC3+)']],
    ];
    return [
      {
        type: 'bar',
        name: `Core (r/R ≤ ${res.zone_comparison.core_radius_fraction}, n=${res.zone_comparison.core.n_cells.toLocaleString()})`,
        x: metrics.map((m) => m[0]),
        y: metrics.map((m) => res.zone_comparison.core[m[1]]),
        marker: { color: '#0f172a' },
      },
      {
        type: 'bar',
        name: `Periphery / Rim (r/R > ${res.zone_comparison.core_radius_fraction}, n=${res.zone_comparison.periphery.n_cells.toLocaleString()})`,
        x: metrics.map((m) => m[0]),
        y: metrics.map((m) => res.zone_comparison.periphery[m[1]]),
        marker: { color: '#0d9488' },
      },
    ];
  }, [res]);

  const depthTraces = useMemo(() => {
    if (!res?.depth_diagnostics?.available) return [];
    const dd = res.depth_diagnostics;
    const chPalette = ['#2563eb', '#16a34a', '#9333ea', '#dc2626'];
    return Object.entries(dd.channels || {}).map(([chName, info]: [string, any], idx) => {
      // Normalize to shallowest non-null bin = 100% for multi-channel visual overlay
      const first = info.bin_medians.find((v: any) => v !== null && v > 0) || 1;
      return {
        type: 'scatter',
        mode: 'lines+markers',
        name: `${chName} (${info.shallow_to_deep_change_pct > 0 ? '+' : ''}${info.shallow_to_deep_change_pct}%, ρ=${info.spearman_rho})`,
        x: dd.bin_centers,
        y: info.bin_medians.map((v: any) => (v !== null ? Number(((v / first) * 100).toFixed(1)) : null)),
        line: { color: chPalette[idx % chPalette.length], width: 2 },
      };
    });
  }, [res]);

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Classify a 3D spheroid or organoid dataset first (try &ldquo;Load 3D Organoid Synthetic Assay&rdquo; on the Dashboard) to run spatial analysis.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Box className="h-4 w-4 text-teal-600" />
              3D Spheroid &amp; Patient-Derived Organoid (PDO) Spatial Profiler
            </h2>
            <p className="text-xs text-slate-500">
              Quantifies per-organoid cell-cycle heterogeneity, core-vs-periphery radial gradients, and Z-depth fluorescence attenuation diagnostics (without applying unvalidated automatic depth corrections).
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <label className="flex items-center gap-1">
              <span>Core r/R:</span>
              <input
                type="number"
                step="0.05"
                min={0.2}
                max={0.85}
                value={coreRadius}
                onChange={(e) => setCoreRadius(Number(e.target.value) || 0.55)}
                className="sci-input w-20"
              />
            </label>
            <label className="flex items-center gap-1">
              <span>Min Cells/Org:</span>
              <input
                type="number"
                min={5}
                value={minCells}
                onChange={(e) => setMinCells(Number(e.target.value) || 15)}
                className="sci-input w-20"
              />
            </label>
            <button type="button" disabled={busy} onClick={handleAnalyze} className="sci-btn-primary">
              <Layers className="h-3.5 w-3.5" /> Run 3D Spatial Analysis
            </button>
          </div>
        </div>

        {err && <div className="text-xs text-red-600">{err}</div>}
      </div>

      {res && (
        <>
          {res.warnings?.length > 0 && (
            <div className="p-3 rounded bg-amber-50 dark:bg-amber-950/30 border border-amber-300 text-xs text-amber-900 dark:text-amber-200 space-y-1">
              {res.warnings.map((w: string, i: number) => (
                <div key={i} className="flex items-start gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" /> <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {res.variability_summary?.organoids_analyzed > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="sci-card p-3.5">
                <div className="text-slate-500">Organoids Analyzed</div>
                <div className="text-xl font-bold font-mono">{res.variability_summary.organoids_analyzed}</div>
              </div>
              <div className="sci-card p-3.5">
                <div className="text-slate-500">Median Cells / Organoid</div>
                <div className="text-xl font-bold font-mono">{res.variability_summary.median_cells_per_organoid}</div>
              </div>
              <div className="sci-card p-3.5">
                <div className="text-slate-500">Organoid-to-Organoid S % (Mean ± SD)</div>
                <div className="text-xl font-bold font-mono">
                  {res.variability_summary.mean_pct_s}% ± {res.variability_summary.sd_pct_s_across_organoids}%
                </div>
              </div>
              <div className="sci-card p-3.5">
                <div className="text-slate-500">Inter-Organoid S CV%</div>
                <div className="text-xl font-bold font-mono">{res.variability_summary.cv_pct_s_across_organoids}%</div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {zoneTraces.length > 0 && (
              <div className="sci-card p-4">
                <PlotlyChart
                  data={zoneTraces}
                  darkMode={darkMode}
                  height={340}
                  exportFilename="organoid_core_vs_periphery"
                  layout={{
                    title: 'Within-Organoid Radial Heterogeneity: Core vs Periphery',
                    barmode: 'group',
                    yaxis: { title: 'Cell Population (%)' },
                    legend: { orientation: 'h', y: -0.2 },
                  }}
                />
              </div>
            )}

            {depthTraces.length > 0 && (
              <div className="sci-card p-4">
                <PlotlyChart
                  data={depthTraces}
                  darkMode={darkMode}
                  height={340}
                  exportFilename="organoid_depth_attenuation"
                  layout={{
                    title: `Z-Depth Fluorescence Attenuation Diagnostic (${res.depth_diagnostics.z_column})`,
                    xaxis: { title: `${res.depth_diagnostics.z_column}` },
                    yaxis: { title: 'Relative Median Intensity (% of Shallowest Bin)' },
                    legend: { orientation: 'h', y: -0.22 },
                  }}
                />
              </div>
            )}
          </div>

          {res.organoids?.length > 0 && (
            <div className="sci-card p-5 space-y-2">
              <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
                Individual Organoid Profiles ({res.organoids.length})
              </h3>
              <VirtualDataTable
                columns={[
                  'well_id', 'organoid_id', 'compound', 'cell_count', 'estimated_radius',
                  'pct_g0_g1', 'pct_s', 'pct_g2', 'pct_m', 'pct_apoptotic',
                  'core_pct_s', 'periphery_pct_s', 'core_pct_apoptotic', 'periphery_pct_apoptotic',
                ]}
                rows={res.organoids}
                maxHeight={340}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
};
