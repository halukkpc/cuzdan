# -*- mode: python ; coding: utf-8 -*-
#
# Doğrudan çağırmak yerine "python yap.py" kullanın: sürüm bilgisini üretir,
# testleri çalıştırır ve kurulum dosyasını da derler.

import os

# version_info.txt'yi yap.py üretir; yoksa exe sürüm bilgisi olmadan derlenir
surum_bilgisi = 'version_info.txt' if os.path.exists('version_info.txt') else None

a = Analysis(
    ['cuzdan.py'],
    pathex=[],
    binaries=[],
    datas=[('cuzdan.ico', '.')],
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
    name='Cuzdan',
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
    icon=['cuzdan.ico'],
    version=surum_bilgisi,
)
