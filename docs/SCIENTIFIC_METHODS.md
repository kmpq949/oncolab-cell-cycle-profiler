# Scientific Methods & Limitations — v0.1.0

## 1. DNA-Content Estimation
- DNA content MUST be estimated from **integrated (sum) nuclear DAPI/Hoechst intensity**.
- Mean nuclear DAPI intensity reflects chromatin compaction rather than total DNA quantity and is rejected by default unless explicitly overridden with a persistent warning.
- Pixel reconstruction (`DAPI Mean × Nuclear Area [px]`) is permitted only when nuclear area is confirmed in pixels; multiplying mean intensity by µm² is blocked.
- For 3D maximum-intensity projections (MIPs), a warning is recorded noting that projected intensity is not equivalent to integrated 3D voxel DNA content.

## 2. Reference-Well Calibration
- Reference wells (Vehicle/DMSO or Untreated controls) are pooled to estimate the model-specific reference G0/G1 peak (`dna_norm = dna_raw / g1_peak_raw`).
- Peak estimation combines Scott-bandwidth Gaussian KDE mode detection in $\log_2(\text{DNA})$ space with 1-, 2-, and 3-component (G1 + S bridge + G2/M) Gaussian Mixture Models so proliferating S-phase cells do not bias the G2 peak downward.
- Treated wells are **never** independently normalized to their own G1 peak, preserving drug-induced ploidy/arrest shifts.

## 3. Marker Positivity Thresholding
- Consistent transforms (`arcsinh(x / cofactor)`, `log10(x)`, or `linear`) are applied identically during estimation and classification.
- Six candidate methods are compared: manual, negative-control percentile, median + $k \times 1.4826 \times \text{MAD}$, Otsu, 2-component GMM posterior crossover, and supervised control Youden's $J$ optimization.
- Confirmed thresholds are frozen uniformly across comparable treatment wells.

## 4. Biologically Constrained Classification
- Cell-cycle phase (`_cell_cycle_phase`) and apoptosis status (`_apoptosis_status`, based on Cleaved Caspase-3) are maintained as **independent outputs**, alongside a mutually exclusive view (`_mutually_exclusive_state`).
- Cells are never forced into G0/G1, S, G2, or M: `Sub-G1`, `Polyploid`, `Intermediate_DNA_EdU_Neg`, `Marker_Conflict`, `Ambiguous`, `Unclassified`, and `QC_Failed` are preserved explicitly with per-cell reasons.

## 5. Pharmacology Guardrails
- Curve fitting uses well replicates (not individual cells) as the experimental unit.
- Absolute potency thresholds are strictly omitted if observed data do not cross the threshold.
- GI50/GR50 are never computed from endpoint DMSO normalization alone without explicit Time-Zero (T0) measurements.

## 6. Key Biological Limitations
1. G0 and G1 cannot be separated from DNA + EdU + pH3 + CC3 alone without proliferation markers (e.g., Ki67, pRb).
2. Early/Mid/Late S partitions are approximate relative DNA-content subdivisions, not direct replication-timing measurements.
3. Phospho-Histone H3 (Ser10) may mark late G2 and may under-detect late anaphase/telophase.
4. Cleaved Caspase-3 captures caspase-3-dependent apoptosis only, not all forms of cell death.
5. Compatibility with real Revvity/PerkinElmer Harmony instrument TXT files across all software versions requires verification against real experimental exports prior to production use.
