import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Save, Upload } from 'lucide-react';
import { api } from '../api/client';
import { VirtualDataTable } from '../components/VirtualDataTable';
import type { ColumnMapping, Dataset, Experiment, Project } from '../types/api';

interface ImportMappingViewProps {
  activeProject: Project | null;
  activeExperiment: Experiment | null;
  activeDataset: Dataset | null;
  onDatasetReady: (ds: Dataset) => Promise<void>;
  onNavigate: (tab: string) => void;
}

const CORE_MAPPING_FIELDS: { key: keyof ColumnMapping; label: string; help: string }[] = [
  { key: 'dapi_integrated', label: 'DAPI / Hoechst Integrated Sum (Preferred DNA)', help: 'Required default DNA-content measurement' },
  { key: 'dapi_mean', label: 'DAPI / Hoechst Mean (Secondary)', help: 'Not used alone by default for DNA content' },
  { key: 'edu_intensity', label: 'EdU Intensity (S Phase)', help: 'DNA synthesis marker' },
  { key: 'ph3_intensity', label: 'Phospho-Histone H3 (M Phase)', help: 'Mitotic marker (Ser10)' },
  { key: 'cc3_intensity', label: 'Cleaved Caspase-3 (Apoptosis)', help: 'Apoptosis marker evaluated independently' },
  { key: 'nuclear_area', label: 'Nuclear Area (Optional QC)', help: 'Used for doublet, fragment & reconstruction checks' },
  { key: 'nuclear_circularity', label: 'Nuclear Circularity / Roundness (Optional QC)', help: 'Used for doublet & fragmentation QC' },
  { key: 'nuclear_compactness', label: 'Nuclear Compactness (Optional)', help: 'Nuclear morphology metric' },
  { key: 'plate_id', label: 'Plate Identifier', help: 'Optional plate name column' },
  { key: 'well_id', label: 'Well Identifier (e.g. A01)', help: 'Direct well string if present' },
  { key: 'row', label: 'Numeric Row', help: 'Harmony numeric Row column' },
  { key: 'column', label: 'Numeric Column', help: 'Harmony numeric Column column' },
  { key: 'field_id', label: 'Field / Site ID', help: 'Microscopy field index' },
  { key: 'object_id', label: 'Object / Cell ID', help: 'Harmony Object No' },
  { key: 'organoid_id', label: 'Organoid / Spheroid ID (3D)', help: 'Optional 3D multicellular identifier' },
  { key: 'z_position', label: 'Z-Position / Plane (3D)', help: 'Imaging depth or plane' },
  { key: 'ki67_intensity', label: 'Ki67 (Optional Biomarker)', help: 'Proliferation / G0-vs-G1 marker' },
  { key: 'gh2ax_intensity', label: 'Gamma-H2AX (Optional Biomarker)', help: 'DNA damage response marker' },
];

export const ImportMappingView: React.FC<ImportMappingViewProps> = ({
  activeProject,
  activeExperiment,
  activeDataset,
  onDatasetReady,
  onNavigate,
}) => {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<any | null>(null);
  const [headerOverride, setHeaderOverride] = useState<string>('');
  const [dataStartOverride, setDataStartOverride] = useState<string>('');
  const [delimiterOverride, setDelimiterOverride] = useState<string>('');
  const [plateFormat, setPlateFormat] = useState<96 | 384>(96);
  const [coordBase, setCoordBase] = useState<0 | 1>(1);
  const [datasetName, setDatasetName] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  // Active dataset mapping & data browser state
  const [mapping, setMapping] = useState<ColumnMapping | null>(null);
  const [mappingValidation, setMappingValidation] = useState<any | null>(null);
  const [templates, setTemplates] = useState<any[]>([]);
  const [templateName, setTemplateName] = useState('');
  const [browserRows, setBrowserRows] = useState<{ total_rows: number; columns: string[]; rows: Record<string, any>[] } | null>(null);
  const [browserOffset, setBrowserOffset] = useState(0);

  useEffect(() => {
    api.listMappingTemplates().then(setTemplates).catch(() => {});
  }, []);

  useEffect(() => {
    if (!activeDataset) return;
    setMapping(activeDataset.mapping);
    setPlateFormat((activeDataset.plate_format === 384 ? 384 : 96) as 96 | 384);
    api
      .suggestMapping(activeDataset.id)
      .then((s) => setMappingValidation(s.validation))
      .catch(() => {});
    api
      .getDatasetRows(activeDataset.id, 0, 100)
      .then(setBrowserRows)
      .catch(() => {});
    setBrowserOffset(0);
  }, [activeDataset]);

  const handlePreview = async (file: File) => {
    setSelectedFile(file);
    setDatasetName(file.name.replace(/\.[^.]+$/, ''));
    setBusy(true);
    setMsg('');
    try {
      const p = await api.previewImport(file, {
        header_row: headerOverride !== '' ? Number(headerOverride) : undefined,
        data_start_row: dataStartOverride !== '' ? Number(dataStartOverride) : undefined,
        delimiter: delimiterOverride || undefined,
      });
      setPreview(p);
      if (p.inferred_plate_format === 96 || p.inferred_plate_format === 384) {
        setPlateFormat(p.inferred_plate_format);
      }
      setCoordBase(p.coordinate_base_suggestion === 0 ? 0 : 1);
    } catch (err: any) {
      setMsg(`Preview error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleCommitImport = async () => {
    if (!selectedFile) return;
    setBusy(true);
    setMsg('');
    try {
      let pid = activeProject?.id;
      let eid = activeExperiment?.id;
      if (!pid) {
        const p = await api.createProject('Default Oncology Project', 'Auto-created on import');
        pid = p.id;
      }
      if (!eid) {
        const ex = await api.createExperiment(pid, 'Experiment 1', '');
        eid = ex.id;
      }
      const ds = await api.commitImport(selectedFile, {
        project_id: pid,
        experiment_id: eid,
        dataset_name: datasetName || selectedFile.name,
        plate_format: plateFormat,
        coordinate_base: coordBase,
        header_row: headerOverride !== '' ? Number(headerOverride) : undefined,
        data_start_row: dataStartOverride !== '' ? Number(dataStartOverride) : undefined,
        delimiter: delimiterOverride || undefined,
      });
      await onDatasetReady(ds);
      setMsg(`Imported ${ds.row_count.toLocaleString()} single-cell records into Parquet cache (SHA-256 verified).`);
    } catch (err: any) {
      setMsg(`Import error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMapping = async () => {
    if (!activeDataset || !mapping) return;
    setBusy(true);
    try {
      const res = await api.saveMapping(activeDataset.id, mapping);
      setMappingValidation(res.validation);
      await api.setPlateFormat(activeDataset.id, plateFormat, coordBase);
      const refreshed = await api.getDataset(activeDataset.id);
      await onDatasetReady(refreshed);
      setMsg(res.validation.valid ? 'Column mapping validated and saved.' : 'Mapping saved with validation errors — review below.');
    } catch (err: any) {
      setMsg(`Error saving mapping: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveTemplate = async () => {
    if (!mapping || !templateName.trim()) return;
    try {
      await api.saveMappingTemplate(templateName.trim(), 'Saved Harmony column mapping template', mapping);
      setTemplateName('');
      setTemplates(await api.listMappingTemplates());
      setMsg('Mapping template saved.');
    } catch (err: any) {
      setMsg(`Template error: ${err.message}`);
    }
  };

  const loadBrowserPage = async (nextOffset: number) => {
    if (!activeDataset) return;
    const clamped = Math.max(0, nextOffset);
    const data = await api.getDatasetRows(activeDataset.id, clamped, 100);
    setBrowserRows(data);
    setBrowserOffset(clamped);
  };

  const handleBatchImport = async (files: FileList) => {
    const allowedExt = /\.(txt|tsv|csv|xlsx|xls|parquet)$/i;
    const fileArr = Array.from(files).filter((f) => allowedExt.test(f.name));
    if (fileArr.length === 0) {
      setMsg('No supported Harmony TXT / CSV / TSV / XLSX / Parquet files found in selection.');
      return;
    }
    setBusy(true);
    setMsg(`Batch importing ${fileArr.length} plate file(s)...`);
    try {
      let pid = activeProject?.id;
      let eid = activeExperiment?.id;
      if (!pid) {
        const p = await api.createProject('Multi-Plate Oncology Project', 'Auto-created on batch import');
        pid = p.id;
      }
      if (!eid) {
        const ex = await api.createExperiment(pid, 'Multi-Plate Experiment', '');
        eid = ex.id;
      }
      const res = await api.commitBatchImport(fileArr, {
        project_id: pid,
        experiment_id: eid,
        plate_format: plateFormat,
        coordinate_base: coordBase,
      });
      if (res.datasets.length > 0) {
        await onDatasetReady(res.datasets[0]);
      }
      setMsg(
        `Batch import finished: ${res.imported_count} plate(s) imported` +
          (res.error_count > 0 ? `, ${res.error_count} failed.` : '.')
      );
    } catch (err: any) {
      setMsg(`Batch import error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Native Harmony TXT / Generic Import Card */}
      <div className="sci-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
              <Upload className="h-4 w-4 text-teal-600" />
              Native Harmony TXT &amp; Tabular Single-Cell Import Engine
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Directly imports Revvity/PerkinElmer Harmony &ldquo;Evaluation Results per Well and Object (Tab-separated Text)&rdquo;,
              TSV, CSV, Excel (.xlsx), or Parquet into a local Parquet cache. Original source files are archived untouched.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <label className="sci-btn-primary cursor-pointer">
              <Upload className="h-3.5 w-3.5" /> Select Single File (Preview)
              <input
                type="file"
                accept=".txt,.tsv,.csv,.xlsx,.xls,.parquet"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handlePreview(f);
                }}
              />
            </label>
            <label className="sci-btn-secondary cursor-pointer">
              <Upload className="h-3.5 w-3.5" /> Batch Multiple Plates
              <input
                type="file"
                multiple
                accept=".txt,.tsv,.csv,.xlsx,.xls,.parquet"
                className="hidden"
                onChange={(e) => {
                  if (e.target.files && e.target.files.length > 0) handleBatchImport(e.target.files);
                }}
              />
            </label>
            <label className="sci-btn-secondary cursor-pointer">
              <Upload className="h-3.5 w-3.5" /> Import Experiment Folder
              <input
                type="file"
                multiple
                {...({ webkitdirectory: '', directory: '' } as any)}
                className="hidden"
                onChange={(e) => {
                  if (e.target.files && e.target.files.length > 0) handleBatchImport(e.target.files);
                }}
              />
            </label>
          </div>
        </div>

        {/* Manual fallback override controls */}
        {selectedFile && (
          <div className="grid grid-cols-1 md:grid-cols-6 gap-3 bg-slate-50 dark:bg-navy-800/70 p-3 rounded-md border border-slate-200 dark:border-slate-700 text-xs">
            <div className="md:col-span-2">
              <label className="block font-medium mb-1">Dataset Name</label>
              <input value={datasetName} onChange={(e) => setDatasetName(e.target.value)} className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">Plate Format</label>
              <select
                value={plateFormat}
                onChange={(e) => setPlateFormat(Number(e.target.value) as 96 | 384)}
                className="sci-input"
              >
                <option value={96}>96-Well (8×12)</option>
                <option value={384}>384-Well (16×24)</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">Coord Base</label>
              <select
                value={coordBase}
                onChange={(e) => setCoordBase(Number(e.target.value) as 0 | 1)}
                className="sci-input"
              >
                <option value={1}>1-based (Row 1 = A)</option>
                <option value={0}>0-based (Row 0 = A)</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">Header / Data Row</label>
              <div className="flex gap-1">
                <input
                  type="number"
                  min={0}
                  placeholder={preview ? String(preview.header_row) : 'Hdr'}
                  value={headerOverride}
                  onChange={(e) => setHeaderOverride(e.target.value)}
                  className="sci-input"
                  title="Header row override (0-indexed)"
                />
                <input
                  type="number"
                  min={0}
                  placeholder={preview ? String(preview.data_start_row) : 'Data'}
                  value={dataStartOverride}
                  onChange={(e) => setDataStartOverride(e.target.value)}
                  className="sci-input"
                  title="Data start row override (0-indexed)"
                />
              </div>
            </div>
            <div>
              <label className="block font-medium mb-1">Delimiter</label>
              <select value={delimiterOverride} onChange={(e) => setDelimiterOverride(e.target.value)} className="sci-input">
                <option value="">Auto ({preview?.delimiter || 'tab'})</option>
                <option value="tab">Tab (\t)</option>
                <option value=",">Comma (,)</option>
                <option value=";">Semicolon (;)</option>
              </select>
            </div>
            <div className="md:col-span-6 flex items-center gap-2 pt-1">
              <button type="button" disabled={busy} onClick={() => handlePreview(selectedFile)} className="sci-btn-secondary">
                Re-Preview with Overrides
              </button>
              <button type="button" disabled={busy} onClick={handleCommitImport} className="sci-btn-primary">
                Commit Import to Local Parquet Cache
              </button>
              <span className="text-slate-500">File: {selectedFile.name} ({(selectedFile.size / 1024 / 1024).toFixed(2)} MB)</span>
            </div>
          </div>
        )}

        {preview && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
              <div className="p-2 rounded bg-slate-100 dark:bg-navy-800">
                <span className="text-slate-500 block">Encoding / EOL</span>
                <span className="font-mono font-semibold">{preview.encoding} / {preview.line_ending}</span>
              </div>
              <div className="p-2 rounded bg-slate-100 dark:bg-navy-800">
                <span className="text-slate-500 block">Header / Data Row</span>
                <span className="font-mono font-semibold">{preview.header_row} / {preview.data_start_row}</span>
              </div>
              <div className="p-2 rounded bg-slate-100 dark:bg-navy-800">
                <span className="text-slate-500 block">Detected Level</span>
                <span className="font-semibold">{preview.estimated_data_level}</span>
              </div>
              <div className="p-2 rounded bg-slate-100 dark:bg-navy-800">
                <span className="text-slate-500 block">Columns</span>
                <span className="font-mono font-semibold">{preview.columns.length}</span>
              </div>
              <div className="p-2 rounded bg-slate-100 dark:bg-navy-800">
                <span className="text-slate-500 block">Inferred Plate</span>
                <span className="font-semibold">{preview.inferred_plate_format ? `${preview.inferred_plate_format}-well` : 'Confirm Manually'}</span>
              </div>
            </div>

            {preview.warnings?.length > 0 && (
              <div className="rounded-md bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700 p-3 text-xs space-y-1 text-amber-900 dark:text-amber-200">
                {preview.warnings.map((w: string, i: number) => (
                  <div key={i} className="flex items-start gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" /> <span>{w}</span>
                  </div>
                ))}
              </div>
            )}

            <VirtualDataTable columns={preview.columns} rows={preview.sample_rows} maxHeight={240} />
          </div>
        )}

        {msg && (
          <div className="text-xs font-medium text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/40 px-3 py-2 rounded">
            {msg}
          </div>
        )}
      </div>

      {/* Interactive Marker Mapping Card */}
      {activeDataset && mapping && (
        <div className="sci-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
                <FileSpreadsheet className="h-4 w-4 text-teal-600" />
                Interactive Marker &amp; Feature Mapping — {activeDataset.name}
              </h3>
              <p className="text-xs text-slate-600 dark:text-slate-400">
                Integrated nuclear DAPI intensity is strictly preferred for DNA content. Mean DAPI is never used alone by default.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {templates.length > 0 && (
                <select
                  onChange={(e) => {
                    const tpl = templates.find((t) => t.id === e.target.value);
                    if (tpl) setMapping(tpl.mapping);
                  }}
                  defaultValue=""
                  className="sci-input w-48"
                >
                  <option value="">Load Saved Template...</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>{t.name}</option>
                  ))}
                </select>
              )}
              <button type="button" disabled={busy} onClick={handleSaveMapping} className="sci-btn-primary">
                <Save className="h-3.5 w-3.5" /> Validate &amp; Save Mapping
              </button>
              <button type="button" onClick={() => onNavigate('plate_map')} className="sci-btn-secondary">
                Next: Plate Map →
              </button>
            </div>
          </div>

          {mappingValidation && (
            <div className="space-y-2 text-xs">
              {mappingValidation.errors?.length > 0 && (
                <div className="p-3 rounded bg-red-50 dark:bg-red-950/40 border border-red-300 dark:border-red-800 text-red-800 dark:text-red-200 space-y-1">
                  {mappingValidation.errors.map((e: string, i: number) => (
                    <div key={i} className="font-medium">• {e}</div>
                  ))}
                </div>
              )}
              {mappingValidation.valid && (
                <div className="p-2.5 rounded bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-300 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  <span>
                    Mapping valid — DNA strategy: <strong>{mappingValidation.dna_strategy}</strong>
                  </span>
                </div>
              )}
              {mappingValidation.warnings?.length > 0 && (
                <div className="p-2.5 rounded bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800 text-amber-900 dark:text-amber-200 space-y-1">
                  {mappingValidation.warnings.map((w: string, i: number) => (
                    <div key={i}>⚠ {w}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* DNA integrity toggles */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 bg-slate-50 dark:bg-navy-800/70 p-3 rounded border border-slate-200 dark:border-slate-700 text-xs">
            <div>
              <label className="block font-medium mb-1">Nuclear Area Unit</label>
              <select
                value={mapping.nuclear_area_unit}
                onChange={(e) => setMapping({ ...mapping, nuclear_area_unit: e.target.value as any })}
                className="sci-input"
              >
                <option value="px">Pixels (px² / pixel count)</option>
                <option value="um2">Square micrometers (µm²)</option>
                <option value="unknown">Unknown</option>
              </select>
            </div>
            <label className="flex items-center gap-2 cursor-pointer pt-4">
              <input
                type="checkbox"
                checked={mapping.reconstruct_dapi_from_mean_and_px}
                onChange={(e) => setMapping({ ...mapping, reconstruct_dapi_from_mean_and_px: e.target.checked })}
              />
              <span>Reconstruct DNA = Mean × Area [px]</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer pt-4">
              <input
                type="checkbox"
                checked={mapping.allow_mean_dapi_fallback}
                onChange={(e) => setMapping({ ...mapping, allow_mean_dapi_fallback: e.target.checked })}
              />
              <span>Allow Mean DAPI fallback (warns)</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer pt-4">
              <input
                type="checkbox"
                checked={mapping.is_3d_projected}
                onChange={(e) => setMapping({ ...mapping, is_3d_projected: e.target.checked })}
              />
              <span>3D Maximum-Intensity Projection</span>
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {CORE_MAPPING_FIELDS.map(({ key, label, help }) => (
              <div key={key} className="text-xs">
                <label className="block font-medium text-slate-700 dark:text-slate-200">{label}</label>
                <span className="block text-[11px] text-slate-500 mb-1">{help}</span>
                <select
                  value={(mapping[key] as string) || ''}
                  onChange={(e) => setMapping({ ...mapping, [key]: e.target.value || null })}
                  className="sci-input"
                >
                  <option value="">— Not Mapped —</option>
                  {activeDataset.columns.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200 dark:border-slate-700">
            <input
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
              placeholder="Save mapping as reusable template name..."
              className="sci-input max-w-xs"
            />
            <button type="button" onClick={handleSaveTemplate} disabled={!templateName.trim()} className="sci-btn-secondary">
              Save Mapping Template
            </button>
          </div>
        </div>
      )}

      {/* Virtualized Single-Cell Data Browser */}
      {activeDataset && browserRows && (
        <div className="sci-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
                Single-Cell Parquet Data Browser ({browserRows.total_rows.toLocaleString()} total rows)
              </h3>
              <p className="text-xs text-slate-500">
                Paged server-side from local Parquet cache; showing rows {browserOffset + 1}–{Math.min(browserOffset + 100, browserRows.total_rows)}.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={browserOffset === 0}
                onClick={() => loadBrowserPage(browserOffset - 100)}
                className="sci-btn-secondary"
              >
                ← Prev 100
              </button>
              <button
                type="button"
                disabled={browserOffset + 100 >= browserRows.total_rows}
                onClick={() => loadBrowserPage(browserOffset + 100)}
                className="sci-btn-secondary"
              >
                Next 100 →
              </button>
            </div>
          </div>
          <VirtualDataTable columns={browserRows.columns} rows={browserRows.rows} maxHeight={340} />
        </div>
      )}
    </div>
  );
};
