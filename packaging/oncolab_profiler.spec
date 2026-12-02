# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for standalone Windows x64 OncoLab Studio — Cell Cycle & Apoptosis Profiler."""

from pathlib import Path

block_cipher = None
root = Path(SPECPATH).resolve().parent

datas = [
    (str(root / "frontend" / "dist"), "frontend/dist"),
    (str(root / "examples" / "synthetic_96well"), "examples/synthetic_96well"),
    (str(root / "examples" / "synthetic_384well"), "examples/synthetic_384well"),
    (str(root / "examples" / "synthetic_3d_organoids"), "examples/synthetic_3d_organoids"),
]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "sklearn.calibration",
    "sklearn.cluster",
    "sklearn.ensemble",
    "sklearn.manifold",
    "sklearn.mixture",
]

a = Analysis(
    [str(root / "backend" / "api" / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OncoLabCellCycleProfiler",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="OncoLabCellCycleProfiler",
)
