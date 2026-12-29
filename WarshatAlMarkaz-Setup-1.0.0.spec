# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['build\\installer_app.py'],
    pathex=[],
    binaries=[('/home/hatch/workspace/wine-warshat/python/Lib/site-packages/PySide6/icuuc.dll', 'PySide6'), ('/home/hatch/workspace/wine-warshat/python/Lib/site-packages/PySide6/icuin74.dll', 'PySide6'), ('/home/hatch/workspace/wine-warshat/python/Lib/site-packages/PySide6/icudt74.dll', 'PySide6')],
    datas=[('build/payload.zip', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='WarshatAlMarkaz-Setup-1.0.0',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['build\\icon.ico'],
)
