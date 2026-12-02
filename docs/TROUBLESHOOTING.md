# Troubleshooting Guide — OncoLab Studio v0.1.0

## 1. Harmony TXT Import Issues
- **Unexpected header row**: Harmony templates vary across versions 4.x/5.x. Use the **Header Row Override** and **Data Start Row Override** (0-indexed) inputs in **Import & Marker Map**, then click **Re-Preview with Overrides**.
- **"Well-level summary" warning**: Re-export from Harmony using **Evaluation Results per Well and Object (Tab-separated Text)** rather than per-well summary export.
- **Ambiguous 96 vs 384 plate format**: Sparsely populated 384-well plates are intentionally not assumed to be 96-well. Select the correct format explicitly in the import bar.

## 2. DNA Calibration Issues
- **Two-peak model not supported warning**: Confirm that **Vehicle / DMSO** or **Untreated** proliferating wells are selected as reference wells (not G1-arrested or apoptotic wells), or manually enter the G1/G2 raw intensity peaks.
- **Mean DAPI mapping error**: Map an integrated/sum nuclear DAPI column (`Nuclei - Intensity Nucleus DAPI Sum`). Only enable Mean DAPI fallback if integrated intensity is genuinely unavailable from your export.

## 3. Pharmacology Fit Did Not Converge
- Ensure at least **4 distinct positive concentrations** exist for the compound in the Plate Map, and verify concentrations are positive numeric values with consistent units (`nM`, `uM`, `mM`).

## 4. Port Already in Use
- Change the local port via `ONCOLAB_PORT=8010` before running `scripts/launch_windows.bat` or `scripts/launch_local.sh`.
