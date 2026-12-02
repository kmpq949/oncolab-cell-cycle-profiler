import React, { useMemo, useState } from 'react';
import { Brain, Cpu, Layers, ShieldAlert } from 'lucide-react';
import { api } from '../api/client';
import { PlotlyChart } from '../components/PlotlyChart';
import { POPULATION_COLORS, type AnalysisRun } from '../types/api';

interface PhenotypingAndMLViewProps {
  activeRun: AnalysisRun | null;
  darkMode: boolean;
}

const CLUSTER_PALETTE = ['#0d9488', '#2563eb', '#ea580c', '#9333ea', '#dc2626', '#16a34a', '#ca8a04', '#db2777', '#0284c7', '#64748b'];

export const PhenotypingAndMLView: React.FC<PhenotypingAndMLViewProps> = ({ activeRun, darkMode }) => {
  const [embeddingMethod, setEmbeddingMethod] = useState<'pca' | 'umap' | 'diffusion_phate'>('pca');
  const [clusterMethod, setClusterMethod] = useState<'hdbscan' | 'kmeans'>('hdbscan');
  const [nClusters, setNClusters] = useState(6);
  const [colorBy, setColorBy] = useState<'marker_phase' | 'cluster' | 'compound'>('marker_phase');
  const [pheno, setPheno] = useState<any | null>(null);
  const [busyPheno, setBusyPheno] = useState(false);

  // Calibrated Supervised ML state
  const [mlModel, setMlModel] = useState<'random_forest' | 'gradient_boosting'>('random_forest');
  const [calMethod, setCalMethod] = useState<'isotonic' | 'sigmoid'>('isotonic');
  const [groupBy, setGroupBy] = useState<'well' | 'biological_replicate'>('well');
  const [mlResult, setMlResult] = useState<any | null>(null);
  const [busyMl, setBusyMl] = useState(false);
  const [err, setErr] = useState('');

  const handleRunPheno = async () => {
    if (!activeRun) return;
    setBusyPheno(true);
    setErr('');
    try {
      const res = await api.runPhenotyping({
        run_id: activeRun.id,
        embedding_method: embeddingMethod,
        cluster_method: clusterMethod,
        n_clusters: nClusters,
      });
      setPheno(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusyPheno(false);
    }
  };

  const handleRunML = async () => {
    if (!activeRun) return;
    setBusyMl(true);
    setErr('');
    try {
      const res = await api.evaluateML({
        run_id: activeRun.id,
        model_type: mlModel,
        calibration_method: calMethod,
        group_by: groupBy,
      });
      setMlResult(res);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusyMl(false);
    }
  };

  const embeddingTraces = useMemo(() => {
    if (!pheno?.points) return [];
    const pts = pheno.points;
    const grouped: Record<string, { x: number[]; y: number[] }> = {};
    for (let i = 0; i < pts.x.length; i++) {
      const key =
        colorBy === 'marker_phase'
          ? pts.marker_phase[i]
          : colorBy === 'cluster'
            ? pts.cluster[i] === -1
              ? 'Noise (-1)'
              : `Cluster ${pts.cluster[i]}`
            : pts.compound[i];
      if (!grouped[key]) grouped[key] = { x: [], y: [] };
      grouped[key].x.push(pts.x[i]);
      grouped[key].y.push(pts.y[i]);
    }
    return Object.entries(grouped).map(([lbl, coords], idx) => ({
      type: 'scattergl',
      mode: 'markers',
      name: `${lbl} (${coords.x.length})`,
      x: coords.x,
      y: coords.y,
      marker: {
        size: 3.5,
        opacity: 0.72,
        color:
          colorBy === 'marker_phase'
            ? POPULATION_COLORS[lbl] || CLUSTER_PALETTE[idx % CLUSTER_PALETTE.length]
            : CLUSTER_PALETTE[idx % CLUSTER_PALETTE.length],
      },
    }));
  }, [pheno, colorBy]);

  const featureImpTraces = useMemo(() => {
    const fi = pheno?.feature_importance || [];
    if (!fi.length) return [];
    return [
      {
        type: 'bar',
        orientation: 'h',
        x: fi.map((f: any) => f.importance).reverse(),
        y: fi.map((f: any) => f.feature).reverse(),
        marker: { color: '#0d9488' },
      },
    ];
  }, [pheno]);

  if (!activeRun) {
    return (
      <div className="sci-card p-6 text-sm text-slate-500">
        Complete a biological classification run first to launch Exploratory Phenotyping and Calibrated Supervised ML Evaluation.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-2.5 p-3 rounded-lg bg-slate-100 dark:bg-navy-900 border border-slate-300 dark:border-slate-700 text-xs text-slate-700 dark:text-slate-300">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-teal-600" />
        <div>
          <strong>Exploratory &amp; Advisory Only:</strong> Unsupervised embeddings (PCA, Diffusion/PHATE, UMAP) and HDBSCAN/K-Means clusters are strictly exploratory and NEVER overwrite marker-based biological cell-cycle labels. Supervised ML models are evaluated strictly via held-out wells or biological replicates (never intra-well random splits).
        </div>
      </div>

      {err && <div className="p-3 rounded bg-red-50 text-xs text-red-700 border border-red-200">{err}</div>}

      {/* Section 1: Exploratory High-Dimensional Phenotyping */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Layers className="h-4 w-4 text-teal-600" />
              Exploratory High-Dimensional Phenotypic Profiling
            </h2>
            <p className="text-xs text-slate-500">
              Embeds single-cell DNA, EdU, pH3, CC3, and nuclear morphology features to discover phenotypic clusters, reference-compound similarity, and putative resistant subpopulations.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select value={embeddingMethod} onChange={(e) => setEmbeddingMethod(e.target.value as any)} className="sci-input w-40">
              <option value="pca">PCA (Linear)</option>
              <option value="diffusion_phate">Diffusion (PHATE-like)</option>
              <option value="umap">UMAP / Spectral</option>
            </select>
            <select value={clusterMethod} onChange={(e) => setClusterMethod(e.target.value as any)} className="sci-input w-32">
              <option value="hdbscan">HDBSCAN</option>
              <option value="kmeans">K-Means</option>
            </select>
            {clusterMethod === 'kmeans' && (
              <input
                type="number"
                min={2}
                max={15}
                value={nClusters}
                onChange={(e) => setNClusters(Number(e.target.value) || 6)}
                className="sci-input w-16"
                title="Number of clusters"
              />
            )}
            <button type="button" disabled={busyPheno} onClick={handleRunPheno} className="sci-btn-primary">
              Run Phenotyping
            </button>
          </div>
        </div>

        {pheno && (
          <div className="space-y-4">
            {pheno.warnings?.length > 0 && (
              <div className="text-[11px] bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 p-2.5 rounded text-amber-900 dark:text-amber-200 space-y-1">
                {pheno.warnings.map((w: string, i: number) => (
                  <div key={i}>• {w}</div>
                ))}
              </div>
            )}

            <div className="flex items-center gap-2 text-xs">
              <span className="font-medium">Color Embedding By:</span>
              {(['marker_phase', 'cluster', 'compound'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setColorBy(mode)}
                  className={colorBy === mode ? 'sci-btn-primary !py-1 !text-xs' : 'sci-btn-secondary !py-1 !text-xs'}
                >
                  {mode === 'marker_phase' ? 'Marker Biological Phase' : mode === 'cluster' ? 'Unsupervised Cluster' : 'Compound'}
                </button>
              ))}
              <span className="text-slate-500 ml-auto">
                Method: <strong>{pheno.embedding_method}</strong> • Cells analyzed: <strong>{pheno.analyzed_cells.toLocaleString()}</strong>
              </span>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="lg:col-span-2">
                <PlotlyChart
                  data={embeddingTraces}
                  darkMode={darkMode}
                  height={400}
                  exportFilename={`phenotyping_${pheno.embedding_method}`}
                  layout={{
                    title: `${pheno.embedding_method.toUpperCase()} Phenotypic Embedding (Colored by ${colorBy})`,
                    xaxis: {
                      title:
                        pheno.pca_variance_explained_pct?.length >= 2
                          ? `PC1 (${pheno.pca_variance_explained_pct[0]}%)`
                          : 'Dim 1',
                    },
                    yaxis: {
                      title:
                        pheno.pca_variance_explained_pct?.length >= 2
                          ? `PC2 (${pheno.pca_variance_explained_pct[1]}%)`
                          : 'Dim 2',
                    },
                    legend: { orientation: 'h', y: -0.2 },
                  }}
                />
              </div>
              <div>
                <PlotlyChart
                  data={featureImpTraces}
                  darkMode={darkMode}
                  height={400}
                  exportFilename="phenotyping_feature_importance"
                  layout={{
                    title: 'Cluster Feature Importance',
                    xaxis: { title: 'Importance' },
                    margin: { l: 135, r: 15, t: 38, b: 42 },
                  }}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
              <div className="overflow-auto">
                <h3 className="font-semibold text-sm mb-2">Reference-Compound Phenotypic Similarity (Cosine)</h3>
                <table className="min-w-full border-collapse">
                  <thead className="bg-navy-900 text-white">
                    <tr>
                      <th className="px-2 py-1.5 text-left">Compound</th>
                      <th className="px-2 py-1.5 text-left">Closest Reference</th>
                      <th className="px-2 py-1.5 text-right">Cosine Sim.</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                    {(pheno.reference_similarity || []).map((r: any, idx: number) => (
                      <tr key={idx}>
                        <td className="px-2 py-1.5 font-semibold">{r.compound}</td>
                        <td className="px-2 py-1.5">{r.top_reference_match}</td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.cosine_similarity}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="overflow-auto">
                <h3 className="font-semibold text-sm mb-2">Putative Proliferating Resistant Subpopulations</h3>
                <table className="min-w-full border-collapse">
                  <thead className="bg-navy-900 text-white">
                    <tr>
                      <th className="px-2 py-1.5 text-left">Compound</th>
                      <th className="px-2 py-1.5 text-right">Treated Cells</th>
                      <th className="px-2 py-1.5 text-right">Prolif. Overlap</th>
                      <th className="px-2 py-1.5 text-right">Resistant %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                    {(pheno.resistant_subpopulations || []).map((r: any, idx: number) => (
                      <tr key={idx}>
                        <td className="px-2 py-1.5 font-semibold">{r.compound}</td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.analyzed_treated_cells}</td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.proliferating_resistant_cells}</td>
                        <td className="px-2 py-1.5 text-right font-mono font-semibold text-teal-700 dark:text-teal-300">
                          {r.resistant_fraction_pct}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Section 2: Calibrated Supervised ML Evaluation (Held-Out Wells / Biological Replicates) */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Brain className="h-4 w-4 text-teal-600" />
              Calibrated Supervised ML Evaluator (Held-Out Group CV)
            </h2>
            <p className="text-xs text-slate-500">
              Trains Random Forest or Gradient Boosting with Isotonic/Sigmoid probability calibration, strictly evaluated on held-out wells or biological replicates (zero intra-well leakage).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select value={mlModel} onChange={(e) => setMlModel(e.target.value as any)} className="sci-input w-44">
              <option value="random_forest">Random Forest</option>
              <option value="gradient_boosting">HistGradientBoosting</option>
            </select>
            <select value={calMethod} onChange={(e) => setCalMethod(e.target.value as any)} className="sci-input w-32">
              <option value="isotonic">Isotonic Cal.</option>
              <option value="sigmoid">Sigmoid (Platt)</option>
            </select>
            <select value={groupBy} onChange={(e) => setGroupBy(e.target.value as any)} className="sci-input w-44">
              <option value="well">Hold Out: Wells</option>
              <option value="biological_replicate">Hold Out: Bio Replicates</option>
            </select>
            <button type="button" disabled={busyMl} onClick={handleRunML} className="sci-btn-primary">
              <Cpu className="h-3.5 w-3.5" /> Evaluate Calibrated ML
            </button>
          </div>
        </div>

        {mlResult && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Held-Out Accuracy</div>
                <div className="text-lg font-bold font-mono text-emerald-700 dark:text-emerald-300">
                  {(mlResult.heldout_accuracy * 100).toFixed(2)}%
                </div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Held-Out Weighted F1</div>
                <div className="text-lg font-bold font-mono">{mlResult.heldout_weighted_f1}</div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Held-Out Macro F1</div>
                <div className="text-lg font-bold font-mono">{mlResult.heldout_macro_f1}</div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">Calibrated Brier Score</div>
                <div className="text-lg font-bold font-mono">{mlResult.mean_calibrated_brier_score}</div>
              </div>
              <div className="p-2.5 rounded bg-slate-50 dark:bg-navy-800 border border-slate-200 dark:border-slate-700">
                <div className="text-slate-500">CV Groups</div>
                <div className="text-lg font-bold font-mono">{mlResult.n_groups}</div>
              </div>
            </div>
            <div className="text-xs text-slate-500">{mlResult.validation_strategy}</div>
            <PlotlyChart
              data={[
                {
                  type: 'heatmap',
                  x: mlResult.classes,
                  y: mlResult.classes,
                  z: mlResult.confusion_matrix,
                  colorscale: 'Blues',
                },
              ]}
              darkMode={darkMode}
              height={320}
              exportFilename="ml_heldout_confusion_matrix"
              layout={{
                title: 'Held-Out Group Confusion Matrix (Predicted vs Reviewed Biological Labels)',
                xaxis: { title: 'Predicted Class' },
                yaxis: { title: 'Reviewed Biological Class', autorange: 'reversed' },
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
};
