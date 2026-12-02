import React, { useEffect, useState } from 'react';
import { BookOpen, Lock, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import type { AnalysisRun } from '../types/api';

interface InterpretationViewProps {
  activeRun: AnalysisRun | null;
  denominator: string;
}

export const InterpretationView: React.FC<InterpretationViewProps> = ({ activeRun, denominator }) => {
  const [endpoint, setEndpoint] = useState('pct_s');
  const [brief, setBrief] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);

  const runId = activeRun?.id;
  useEffect(() => {
    if (!runId) return;
    setLoading(true);
    api
      .interpretRun({ run_id: runId, denominator, pharmacology_endpoint: endpoint })
      .then(setBrief)
      .finally(() => setLoading(false));
  }, [runId, denominator, endpoint]);

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Complete a classification run first to generate a read-only structured scientific brief.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="sci-card p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-teal-600" />
            Read-Only Scientific Interpretation Assistant
          </h2>
          <p className="text-xs text-slate-500">
            Strictly separates observed quantitative shifts from tentative biological hypotheses and recommended orthogonal follow-ups.
          </p>
        </div>
        <select value={endpoint} onChange={(e) => setEndpoint(e.target.value)} className="sci-input w-48 text-xs">
          <option value="pct_s">Pharmacology Summary: S Phase (%)</option>
          <option value="pct_g2">Pharmacology Summary: G2 (%)</option>
          <option value="pct_m">Pharmacology Summary: M Phase (%)</option>
          <option value="pct_apoptotic">Pharmacology Summary: CC3+ Apop (%)</option>
        </select>
      </div>

      {loading && <div className="text-xs text-slate-500">Generating local structured scientific brief...</div>}

      {brief && (
        <>
          <div className="p-3.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-300 dark:border-emerald-800 text-xs text-emerald-900 dark:text-emerald-200 flex items-start gap-2.5">
            <Lock className="h-4 w-4 shrink-0 mt-0.5 text-emerald-600" />
            <div>
              <div className="font-semibold">
                AI Governance Mode: {brief.policy?.mode === 'local_deterministic_only' ? '100% Local Deterministic (External AI Disabled by Default)' : 'Enterprise Approved Adapter'}
              </div>
              <div>{brief.policy?.privacy_notice} {brief.read_only_guarantee}</div>
            </div>
          </div>

          <div className="sci-card p-5 space-y-2.5 text-xs">
            <h3 className="text-sm font-semibold text-navy-900 dark:text-white flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-teal-600" /> Assay Quality &amp; Calibration Observations
            </h3>
            <ul className="list-disc pl-5 space-y-1">
              {(brief.assay_quality_observations || []).map((line: string, idx: number) => (
                <li key={idx}>{line}</li>
              ))}
            </ul>
            {brief.pharmacology_observations?.length > 0 && (
              <div className="pt-2 border-t border-slate-200 dark:border-slate-700">
                <div className="font-semibold mb-1">Observed Potency Highlights</div>
                <ul className="list-disc pl-5 space-y-1">
                  {brief.pharmacology_observations.map((p: string, idx: number) => (
                    <li key={idx}>{p}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="sci-card p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
              Treatment Findings: Quantitative Observations vs Tentative Biological Interpretations
            </h3>
            <div className="text-xs text-amber-800 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/30 p-2.5 rounded border border-amber-200 dark:border-amber-800">
              {brief.methodological_disclaimer}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {(brief.phenotypic_cards || []).map((c: any, idx: number) => (
                <div key={idx} className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-navy-800 space-y-1.5">
                  <div className="font-semibold text-navy-900 dark:text-white">{c.treatment} ({c.cell_line})</div>
                  <div>
                    <span className="font-semibold text-teal-700 dark:text-teal-300">Observed:</span> {c.observed_metrics}
                  </div>
                  <div>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Tentative interpretation:</span>{' '}
                    {c.tentative_biological_interpretation}
                  </div>
                  {c.suggested_orthogonal_followups?.length > 0 && (
                    <div className="pt-1 border-t border-slate-200 dark:border-slate-700 text-[11px] text-slate-500">
                      <strong>Suggested orthogonal verification:</strong> {c.suggested_orthogonal_followups.join(' ')}
                    </div>
                  )}
                </div>
              ))}
              {(!brief.phenotypic_cards || brief.phenotypic_cards.length === 0) && (
                <div className="text-slate-500">No major phase shifts vs vehicle detected or vehicle reference wells were not mapped.</div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
