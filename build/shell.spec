# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：onedir + 内置模型/语料/图标。"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()
PROJECT = ROOT
while not (PROJECT / "run.py").exists() and PROJECT.parent != PROJECT:
    PROJECT = PROJECT.parent

datas = [(str(p), p.name) for p in (PROJECT / "models", PROJECT / "data", PROJECT / "assets") if p.exists()]

# 拖放支持：tkinterdnd2 自带 tkdnd 的原生库，得一起塞进包里
try:
    from PyInstaller.utils.hooks import collect_data_files
    datas += collect_data_files("tkinterdnd2")
except Exception:
    pass

a = Analysis(
    [str(PROJECT / "run.py")],
    pathex=[str(PROJECT)],
    binaries=[],
    datas=datas,
    hiddenimports=["numpy", "numpy.core._multiarray_umath", "tkinter", "tkinterdnd2"],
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
