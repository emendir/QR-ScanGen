# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['../../src/__main__.py'],
    pathex=[],
    binaries=[],
    datas=[('./../../src/./../../src/qr_scangen/Icon.svg', '.')],
    hiddenimports=['pywifi', 'pyzbar', 'qrcode'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5'],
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
    name='QR-ScanGen',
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
)
