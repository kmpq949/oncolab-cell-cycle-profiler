import React, { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clipboard, Copy, Download, Grid, Save, Upload } from 'lucide-react';
import { api } from '../api/client';
import type { Dataset, Experiment, PlateMap, WellAnnotation } from '../types/api';

interface PlateMapDesignerViewProps {
  activeExperiment: Experiment | null;
  activeDataset: Dataset | null;
  plateMap: PlateMap | null;
  onPlateMapSaved: (pm: PlateMap) => void;
  onNavigate: (tab: string) => void;
}

const CONTROL_TYPES: { value: string; label: string; color: string }[] = [
  { value: 'treatment', label: 'Treatment', color: '#0d9488' },
  { value: 'vehicle_dmso', label: 'Vehicle / DMSO', color: '#2563eb' },
  { value: 'untreated', label: 'Untreated', color: '#3b82f6' },
  { value: 'edu_negative', label: 'EdU-Negative', color: '#64748b' },
  { value: 'edu_positive', label: 'EdU-Positive', color: '#16a34a' },
  { value: 'g1_enrichment', label: 'G1 Enrichment (e.g. Palbociclib)', color: '#1d4ed8' },
  { value: 'g2_enrichment', label: 'G2 Enrichment (e.g. RO-3306)', color: '#ea580c' },
  { value: 'mitotic_enrichment', label: 'Mitotic Enrichment (e.g. Nocodazole)', color: '#9333ea' },
  { value: 'apoptosis_positive', label: 'Apoptosis-Positive (e.g. Staurosporine)', color: '#dc2626' },
  { value: 'background_control', label: 'Background / Staining Control', color: '#475569' },
  { value: 'excluded_well', label: 'Excluded Well', color: '#94a3b8' },
];

const CONTROL_COLOR_MAP: Record<string, string> = Object.fromEntries(CONTROL_TYPES.map((c) => [c.value, c.color]));

function defaultWell(well_id: string): WellAnnotation {
  return {
    well_id,
    cell_line: '',
    organoid_model: '',
    model_type: '2d_monolayer',
    compound: '',
    concentration: null,
    concentration_unit: 'nM',
    treatment_duration_h: 24,
    time_point: '24h',
    biological_replicate: 'Rep1',
    technical_replicate: '1',
    condition: '',
    control_type: 'treatment',
    notes: '',
  };
}

export const PlateMapDesignerView: React.FC<PlateMapDesignerViewProps> = ({
  activeExperiment,
  activeDataset,
  plateMap,
  onPlateMapSaved,
  onNavigate,
}) => {
  const [plateFormat, setPlateFormat] = useState<96 | 384>(
    (plateMap?.plate_format || (activeDataset?.plate_format === 384 ? 384 : 96)) as 96 | 384
  );
  const [wellsMap, setWellsMap] = useState<Record<string, WellAnnotation>>({});
  const [selectedWells, setSelectedWells] = useState<Set<string>>(new Set());
  const [anchorWell, setAnchorWell] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [clipboard, setClipboard] = useState<WellAnnotation | null>(null);
  const [colorBy, setColorBy] = useState<'control_type' | 'compound'>('control_type');
  const [form, setForm] = useState<WellAnnotation>(defaultWell('A01'));
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const nRows = plateFormat === 96 ? 8 : 16;
  const nCols = plateFormat === 96 ? 12 : 24;
  const rowLetters = useMemo(() => Array.from({ length: nRows }, (_, i) => String.fromCharCode(65 + i)), [nRows]);
  const colNums = useMemo(() => Array.from({ length: nCols }, (_, i) => i + 1), [nCols]);

  useEffect(() => {
    const map: Record<string, WellAnnotation> = {};
    if (plateMap) {
      setPlateFormat(plateMap.plate_format);
      for (const w of plateMap.wells) {
        map[w.well_id] = w;
      }
    }
    setWellsMap(map);
  }, [plateMap]);

  const compoundPalette = useMemo(() => {
    const palette = ['#0d9488', '#2563eb', '#ea580c', '#9333ea', '#dc2626', '#16a34a', '#ca8a04', '#db2777', '#0284c7'];
    const comps = Array.from(new Set(Object.values(wellsMap).map((w) => w.compound).filter(Boolean))).sort();
    const out: Record<string, string> = {};
    comps.forEach((c, idx) => {
      out[c] = palette[idx % palette.length];
    });
    return out;
  }, [wellsMap]);

  const selectRect = (w1: string, w2: string) => {
    const r1 = w1.charCodeAt(0) - 65;
    const c1 = parseInt(w1.slice(1), 10);
    const r2 = w2.charCodeAt(0) - 65;
    const c2 = parseInt(w2.slice(1), 10);
    const s = new Set<string>();
    for (let r = Math.min(r1, r2); r <= Math.max(r1, r2); r++) {
      for (let c = Math.min(c1, c2); c <= Math.max(c1, c2); c++) {
        s.add(`${String.fromCharCode(65 + r)}${String(c).padStart(2, '0')}`);
      }
    }
    setSelectedWells(s);
  };

  const handleWellMouseDown = (wid: string, e: React.MouseEvent) => {
    if (e.shiftKey && anchorWell) {
      selectRect(anchorWell, wid);
      return;
    }
    if (e.ctrlKey || e.metaKey) {
      const next = new Set(selectedWells);
      if (next.has(wid)) next.delete(wid);
      else next.add(wid);
      setSelectedWells(next);
      setAnchorWell(wid);
    } else {
      setSelectedWells(new Set([wid]));
      setAnchorWell(wid);
      setDragging(true);
    }
    const existing = wellsMap[wid];
    if (existing) setForm(existing);
  };

  const handleWellMouseEnter = (wid: string) => {
    if (dragging && anchorWell) {
      selectRect(anchorWell, wid);
    }
  };

  const selectRow = (rChar: string) => {
    const s = new Set<string>();
    for (let c = 1; c <= nCols; c++) s.add(`${rChar}${String(c).padStart(2, '0')}`);
    setSelectedWells(s);
  };

  const selectCol = (cNum: number) => {
    const s = new Set<string>();
    for (const rChar of rowLetters) s.add(`${rChar}${String(cNum).padStart(2, '0')}`);
    setSelectedWells(s);
  };

  const applyToSelected = () => {
    if (selectedWells.size === 0) return;
    const next = { ...wellsMap };
    selectedWells.forEach((wid) => {
      next[wid] = { ...form, well_id: wid };
    });
    setWellsMap(next);
    setMsg(`Applied properties to ${selectedWells.size} selected well(s). Remember to click Save Plate Map.`);
  };

  const handleCopy = () => {
    const first = Array.from(selectedWells)[0];
    if (first && wellsMap[first]) {
      setClipboard(wellsMap[first]);
      setMsg(`Copied well ${first} annotation.`);
    }
  };

  const handlePaste = () => {
    if (!clipboard || selectedWells.size === 0) return;
    const next = { ...wellsMap };
    selectedWells.forEach((wid) => {
      next[wid] = { ...clipboard, well_id: wid };
    });
    setWellsMap(next);
    setMsg(`Pasted annotation into ${selectedWells.size} well(s).`);
  };

  const handleSave = async () => {
    if (!activeExperiment) {
      setMsg('Create or select an experiment first.');
      return;
    }
    setBusy(true);
    try {
      const wells = Object.values(wellsMap);
      const saved = await api.savePlateMap({
        experiment_id: activeExperiment.id,
        dataset_id: activeDataset?.id || null,
        plate_id: activeDataset?.metadata?.['Plate Name'] || 'Plate_1',
        plate_format: plateFormat,
        wells,
      });
      onPlateMapSaved(saved);
      setMsg(`Saved plate map (${saved.wells.length} annotated wells).`);
    } catch (err: any) {
      setMsg(`Error saving plate map: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleImportFile = async (file: File) => {
    if (!activeExperiment) {
      setMsg('Select an experiment first.');
      return;
    }
    setBusy(true);
    try {
      const saved = await api.importPlateMapFile(file, activeExperiment.id, activeDataset?.id || null, plateFormat);
      onPlateMapSaved(saved);
      setMsg(`Imported plate map from ${file.name} (${saved.wells.length} wells).`);
    } catch (err: any) {
      setMsg(`Import error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4" onMouseUp={() => setDragging(false)}>
      <div className="sci-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-900 dark:text-white flex items-center gap-2">
            <Grid className="h-4 w-4 text-teal-600" />
            Interactive Plate Map Designer ({plateFormat}-Well)
          </h2>
          <p className="text-xs text-slate-500">
            Click, drag, Shift+click (rectangle), Ctrl+click (multi-select), or click row/column headers to assign treatments &amp; controls.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={plateFormat}
            onChange={(e) => setPlateFormat(Number(e.target.value) as 96 | 384)}
            className="sci-input w-28"
          >
            <option value={96}>96-Well</option>
            <option value={384}>384-Well</option>
          </select>
          <select
            value={colorBy}
            onChange={(e) => setColorBy(e.target.value as any)}
            className="sci-input w-36"
          >
            <option value="control_type">Color: Control Role</option>
            <option value="compound">Color: Compound</option>
          </select>
          <label className="sci-btn-secondary cursor-pointer">
            <Upload className="h-3.5 w-3.5" /> Import CSV/XLSX
            <input
              type="file"
              accept=".csv,.tsv,.xlsx,.xls"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleImportFile(f);
              }}
            />
          </label>
          {activeDataset && (
            <a
              href={`/api/plate-maps/${encodeURIComponent(activeDataset.id)}/export-csv`}
              className="sci-btn-secondary"
            >
              <Download className="h-3.5 w-3.5" /> Export CSV
            </a>
          )}
          <button type="button" disabled={busy} onClick={handleSave} className="sci-btn-primary">
            <Save className="h-3.5 w-3.5" /> Save Plate Map
          </button>
          <button type="button" onClick={() => onNavigate('qc_calibration')} className="sci-btn-secondary">
            Next: QC &amp; DNA Calibration →
          </button>
        </div>
      </div>

      {plateMap?.validation && (
        <div
          className={`p-3 rounded-lg border text-xs flex flex-wrap items-center justify-between gap-2 ${
            plateMap.validation.valid
              ? 'bg-emerald-50 dark:bg-emerald-950/30 border-emerald-300 dark:border-emerald-800 text-emerald-900 dark:text-emerald-200'
              : 'bg-red-50 dark:bg-red-950/30 border-red-300 dark:border-red-800 text-red-900 dark:text-red-200'
          }`}
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>
              Annotated: <strong>{plateMap.validation.annotated_wells}</strong> wells | Reference controls:{' '}
              <strong>{plateMap.validation.reference_control_count}</strong>
              {plateMap.validation.warnings?.length > 0 && ` | ${plateMap.validation.warnings[0]}`}
            </span>
          </div>
          {plateMap.validation.errors?.length > 0 && (
            <span className="font-semibold">{plateMap.validation.errors.join(' ')}</span>
          )}
        </div>
      )}

      {msg && (
        <div className="text-xs font-medium text-teal-700 dark:text-teal-300 bg-teal-50 dark:bg-teal-950/40 px-3 py-2 rounded">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-4 gap-4">
        {/* Interactive Plate Grid */}
        <div className="xl:col-span-3 sci-card p-3 overflow-auto select-none">
          <div
            className="grid gap-1"
            style={{ gridTemplateColumns: `28px repeat(${nCols}, minmax(${plateFormat === 96 ? '48px' : '28px'}, 1fr))` }}
          >
            <div />
            {colNums.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => selectCol(c)}
                className="text-[10px] font-bold text-slate-500 hover:text-teal-600 text-center py-0.5"
                title={`Select column ${c}`}
              >
                {c}
              </button>
            ))}

            {rowLetters.map((rChar) => (
              <React.Fragment key={rChar}>
                <button
                  type="button"
                  onClick={() => selectRow(rChar)}
                  className="text-[10px] font-bold text-slate-500 hover:text-teal-600 flex items-center justify-center"
                  title={`Select row ${rChar}`}
                >
                  {rChar}
                </button>
                {colNums.map((c) => {
                  const wid = `${rChar}${String(c).padStart(2, '0')}`;
                  const w = wellsMap[wid];
                  const isSel = selectedWells.has(wid);
                  const bg = w
                    ? colorBy === 'control_type'
                      ? CONTROL_COLOR_MAP[w.control_type] || '#0d9488'
                      : compoundPalette[w.compound] || '#64748b'
                    : undefined;
                  return (
                    <div
                      key={wid}
                      onMouseDown={(e) => handleWellMouseDown(wid, e)}
                      onMouseEnter={() => handleWellMouseEnter(wid)}
                      title={
                        w
                          ? `${wid}: ${w.compound || w.control_type} ${w.concentration ?? ''} ${w.concentration_unit} (${w.cell_line})`
                          : `${wid}: Unassigned`
                      }
                      style={{ backgroundColor: bg ? `${bg}24` : undefined, borderColor: isSel ? '#0d9488' : bg || undefined }}
                      className={`rounded border cursor-pointer transition-all flex flex-col items-center justify-center p-0.5 ${
                        plateFormat === 96 ? 'h-11 text-[10px]' : 'h-7 text-[8px]'
                      } ${isSel ? 'ring-2 ring-teal-500 scale-[1.03] z-10' : 'border-slate-200 dark:border-slate-700'}`}
                    >
                      <span className="font-mono font-semibold leading-none">{wid}</span>
                      {plateFormat === 96 && w && (
                        <span className="truncate max-w-full text-[9px] text-slate-700 dark:text-slate-200 mt-0.5">
                          {w.compound || w.control_type.slice(0, 6)}
                        </span>
                      )}
                    </div>
                  );
                })}
              </React.Fragment>
            ))}
          </div>
        </div>

        {/* Well Property Editor Panel */}
        <div className="sci-card p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-sm text-navy-900 dark:text-white">
              Well Editor ({selectedWells.size} selected)
            </h3>
            <div className="flex gap-1">
              <button type="button" onClick={handleCopy} className="sci-btn-secondary !px-2 !py-1" title="Copy">
                <Copy className="h-3 w-3" />
              </button>
              <button type="button" onClick={handlePaste} disabled={!clipboard} className="sci-btn-secondary !px-2 !py-1" title="Paste">
                <Clipboard className="h-3 w-3" />
              </button>
            </div>
          </div>

          <div>
            <label className="block font-medium mb-1">Control / Role Type</label>
            <select
              value={form.control_type}
              onChange={(e) => setForm({ ...form, control_type: e.target.value })}
              className="sci-input"
            >
              {CONTROL_TYPES.map((ct) => (
                <option key={ct.value} value={ct.value}>{ct.label}</option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-medium mb-1">Cell Line</label>
              <input value={form.cell_line} onChange={(e) => setForm({ ...form, cell_line: e.target.value })} className="sci-input" placeholder="MDA-MB-231" />
            </div>
            <div>
              <label className="block font-medium mb-1">Organoid Model</label>
              <input value={form.organoid_model} onChange={(e) => setForm({ ...form, organoid_model: e.target.value })} className="sci-input" placeholder="Optional PDO" />
            </div>
          </div>
          <div>
            <label className="block font-medium mb-1">Compound / Reference Label</label>
            <input
              value={form.compound}
              onChange={(e) => setForm({ ...form, compound: e.target.value })}
              list="compound-presets"
              className="sci-input"
              placeholder="DMSO, Palbociclib, Nocodazole..."
            />
            <datalist id="compound-presets">
              <option value="DMSO" />
              <option value="Palbociclib" />
              <option value="Nocodazole" />
              <option value="RO-3306" />
              <option value="Hydroxyurea" />
              <option value="Aphidicolin" />
              <option value="Camptothecin" />
              <option value="Staurosporine" />
            </datalist>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-medium mb-1">Concentration</label>
              <input
                type="number"
                step="any"
                value={form.concentration ?? ''}
                onChange={(e) => setForm({ ...form, concentration: e.target.value === '' ? null : Number(e.target.value) })}
                className="sci-input"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Unit</label>
              <select
                value={form.concentration_unit}
                onChange={(e) => setForm({ ...form, concentration_unit: e.target.value })}
                className="sci-input"
              >
                <option value="nM">nM</option>
                <option value="uM">uM</option>
                <option value="mM">mM</option>
                <option value="pM">pM</option>
                <option value="%">%</option>
                <option value="ng/mL">ng/mL</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block font-medium mb-1">Bio Replicate</label>
              <input value={form.biological_replicate} onChange={(e) => setForm({ ...form, biological_replicate: e.target.value })} className="sci-input" />
            </div>
            <div>
              <label className="block font-medium mb-1">Time Point</label>
              <input value={form.time_point} onChange={(e) => setForm({ ...form, time_point: e.target.value })} className="sci-input" placeholder="24h" />
            </div>
          </div>
          <div>
            <label className="block font-medium mb-1">Notes</label>
            <input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="sci-input" />
          </div>
          <button
            type="button"
            disabled={selectedWells.size === 0}
            onClick={applyToSelected}
            className="sci-btn-primary w-full"
          >
            Fill {selectedWells.size} Selected Well(s)
          </button>
        </div>
      </div>
    </div>
  );
};
