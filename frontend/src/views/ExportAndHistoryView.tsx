import React from 'react';
import { Archive, Download, FileCode, FileSpreadsheet, FileText, History, Lock } from 'lucide-react';
import type { AnalysisRun, Project } from '../types/api';

interface ExportAndHistoryViewProps {
  activeProject: Project | null;
  activeRun: AnalysisRun | null;
  runs: AnalysisRun[];
  denominator: string;
  onSelectRun: (r: AnalysisRun) => void;
  healthInfo: any | null;
}

export const ExportAndHistoryView: React.FC<ExportAndHistoryViewProps> = ({
  activeProject,
  activeRun,
  runs,
  denominator,
  onSelectRun,
  healthInfo,
}) => {
  return (
    <div className="space-y-5">
      {/* Export Center */}
      <div className="sci-card p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Download className="h-4 w-4 text-teal-600" />
            Export Center &amp; Reproducible Scientific Reports
          </h2>
          <p className="text-xs text-slate-500">
            All exports preserve source checksums, frozen thresholds, denominator definitions, and scientific limitations.
            Large single-cell tables export to CSV or Parquet rather than overflowing Excel&apos;s row limit.
          </p>
        </div>

        {activeRun ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/excel?denominator=${encodeURIComponent(denominator)}`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileSpreadsheet className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">13-Sheet Scientific Excel Report (.xlsx)</div>
                <div className="text-slate-500">Summary, plate map, counts, percentages, apoptosis, treatments, pharmacology, QC, gates &amp; limitations.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/well-summary-csv?denominator=${encodeURIComponent(denominator)}`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileText className="h-5 w-5 text-teal-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Well-Level Summaries (.csv)</div>
                <div className="text-slate-500">Absolute counts, percentages, indices, ratios, and deltas vs vehicle for all wells.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/single-cell?fmt=csv`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <Download className="h-5 w-5 text-blue-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Single-Cell Classified Data (.csv)</div>
                <div className="text-slate-500">All original columns + _dna_norm, phase, apoptosis, QC reason, classification reason &amp; metadata.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/single-cell?fmt=parquet`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <Download className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Single-Cell Classified Data (.parquet)</div>
                <div className="text-slate-500">High-performance compressed Parquet for Python/R/DuckDB downstream analysis.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/prism-csv?endpoint=pct_s&denominator=${encodeURIComponent(denominator)}`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileSpreadsheet className="h-5 w-5 text-purple-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">GraphPad Prism Table (.csv)</div>
                <div className="text-slate-500">Concentration × replicate wide table ready for Prism dose-response import.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/pdf-report?denominator=${encodeURIComponent(denominator)}`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileText className="h-5 w-5 text-red-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Multi-Page Vector PDF Report (.pdf)</div>
                <div className="text-slate-500">4-page publication PDF with DNA calibration, phase breakdown, 4PL curves, observations &amp; limitations.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/html-report?denominator=${encodeURIComponent(denominator)}`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileText className="h-5 w-5 text-orange-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Offline HTML Scientific Report (.html)</div>
                <div className="text-slate-500">Self-contained printable HTML summary report with zero external links.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/manifest`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileCode className="h-5 w-5 text-slate-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Reproducible Analysis Manifest (.json)</div>
                <div className="text-slate-500">Source SHA-256, frozen thresholds, calibration, QC parameters, and warnings.</div>
              </div>
            </a>

            <a
              href={`/api/exports/runs/${encodeURIComponent(activeRun.id)}/gates-json`}
              className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
            >
              <FileCode className="h-5 w-5 text-teal-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-navy-900 dark:text-white">Gate Configuration (.json)</div>
                <div className="text-slate-500">Portable DNA boundaries, marker thresholds, and custom gate coordinates.</div>
              </div>
            </a>

            {activeProject && (
              <a
                href={`/api/projects/${encodeURIComponent(activeProject.id)}/export`}
                className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-teal-600 flex items-start gap-3 transition-colors"
              >
                <Archive className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold text-navy-900 dark:text-white">Complete Project Archive (.oncolab.zip)</div>
                  <div className="text-slate-500">Export full project metadata, plate maps, and all versioned analysis runs.</div>
                </div>
              </a>
            )}
          </div>
        ) : (
          <div className="text-xs text-slate-500">Run a classification analysis first to enable run exports.</div>
        )}
      </div>

      {/* Analysis Run Version History */}
      <div className="sci-card p-5 space-y-3">
        <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
          <History className="h-4 w-4 text-teal-600" />
          Analysis Run Version History ({runs.length})
        </h3>
        <div className="space-y-2 text-xs">
          {runs.length === 0 && <div className="text-slate-500">No saved runs yet.</div>}
          {runs.map((r) => (
            <button
              key={r.id}
              type="button"
              onClick={() => onSelectRun(r)}
              className={`w-full text-left p-3 rounded border flex flex-wrap items-center justify-between gap-2 ${
                activeRun?.id === r.id
                  ? 'border-teal-600 bg-teal-50 dark:bg-teal-950/30'
                  : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-navy-800'
              }`}
            >
              <div>
                <div className="font-semibold">
                  v{r.version_number} — {r.name} <span className="font-normal text-slate-500">(OncoLab v{r.software_version})</span>
                </div>
                <div className="text-[11px] text-slate-500">
                  {new Date(r.created_at).toLocaleString()} • G1 peak: {r.dna_calibration?.g1_peak_raw} • QC pass: {r.qc_summary?.qc_pass_rate_pct}%
                </div>
              </div>
              <div className="flex gap-2 font-mono text-[11px]">
                <span>G0/G1: {r.classification_summary?.percentages?.['G0/G1']}%</span>
                <span>S: {r.classification_summary?.percentages?.S}%</span>
                <span>G2: {r.classification_summary?.percentages?.G2}%</span>
                <span>M: {r.classification_summary?.percentages?.M}%</span>
                <span className="text-red-600">CC3+: {r.classification_summary?.percentages?.['Apoptotic (CC3+)']}%</span>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* System Information, Scientific Limitations & Planned v0.2+ Modules */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sci-card p-5 space-y-2 text-xs">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white">Scientific Limitations &amp; Local Storage</h3>
          <div className="p-2 rounded bg-slate-50 dark:bg-navy-800 font-mono text-[11px] break-all">
            Local storage root: {healthInfo?.data_dir || './data'}
          </div>
          <ul className="list-disc pl-4 space-y-1 text-slate-600 dark:text-slate-300">
            {(healthInfo?.scientific_limitations || []).map((s: string, i: number) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>

        <div className="sci-card p-5 space-y-2.5 text-xs">
          <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Lock className="h-4 w-4 text-teal-600" /> OncoLab Studio Platform Integration &amp; Governance (v0.3.1)
          </h3>
          <p className="text-slate-500">
            All Phase 1–6 scientific modules are active locally. This standalone module exposes a standardized platform contract for host integration:
          </p>
          <ul className="space-y-1.5 text-slate-600 dark:text-slate-300">
            <li className="p-2 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
              <strong>Exploratory High-Dimensional Phenotyping</strong> — PCA, Diffusion (PHATE-like), UMAP/Spectral, HDBSCAN, K-Means, Reference Similarity &amp; Resistant Subpopulations.
            </li>
            <li className="p-2 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
              <strong>Calibrated Supervised ML Evaluator</strong> — Random Forest &amp; Gradient Boosting with Isotonic/Sigmoid calibration and held-out group CV.
            </li>
            <li className="p-2 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
              <strong>3D Spheroid &amp; PDO Spatial Profiler</strong> — Per-organoid heterogeneity, Core-vs-Periphery gradients &amp; Z-depth attenuation diagnostics.
            </li>
            <li className="p-2 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
              <strong>Read-Only Interpretation Assistant</strong> — Local deterministic mode active; external AI disabled by default.
            </li>
          </ul>
          <a
            href="/api/module-manifest"
            target="_blank"
            rel="noreferrer"
            className="sci-btn-secondary inline-flex"
          >
            <FileCode className="h-3.5 w-3.5" /> Inspect OncoLab Module Manifest (JSON)
          </a>
        </div>
      </div>
    </div>
  );
};
