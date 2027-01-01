# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：onedir + 内置模型/语料/图标。"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()
PROJECT = ROOT
while not (PROJECT / "run.py").exists() and PROJECT.parent != PROJECT:
    PROJECT = PROJECT.parent

datas = [
    (str(PROJECT / "models"), "models"),
    (str(PROJECT / "data"), "data"),
    (str(PROJECT / "assets"), "assets"),
]

a = Analysis(
    [str(PROJECT / "run.py")],
    pathex=[str(PROJECT)],
    binaries=[],
    datas=datas,
    hiddenimports=["numpy", "numpy.core._multiarray_umath", "tkinter"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "pandas", "scipy", "PIL", "IPython", "pytest", "setuptools"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Shell",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(PROJECT / "assets" / "shell.ico") if (PROJECT / "assets" / "shell.ico").exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Shell",
)
