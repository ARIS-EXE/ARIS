# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from runpy import run_path

from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo,
    FixedFileInfo,
    StringFileInfo,
    StringTable,
    StringStruct,
    VarFileInfo,
    VarStruct,
)


APP_VERSION = run_path(
    str(Path(SPECPATH) / "app_version.py")
)["APP_VERSION"]

version_tuple = tuple(
    int(part) for part in APP_VERSION.split(".")
) + (0,)


version_info = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=version_tuple,
        prodvers=version_tuple,
        mask=0x3F,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo([
            StringTable(
                "041904B0",
                [
                    StringStruct("CompanyName", "ARIS"),
                    StringStruct(
                        "FileDescription",
                        "ARIS — программа товарного учёта"
                    ),
                    StringStruct("FileVersion", APP_VERSION),
                    StringStruct("InternalName", "ARIS"),
                    StringStruct("OriginalFilename", "ARIS.exe"),
                    StringStruct("ProductName", "ARIS"),
                    StringStruct("ProductVersion", APP_VERSION),
                    StringStruct("LegalCopyright", "© Iev37"),
                ]
            )
        ]),
        VarFileInfo([
            VarStruct("Translation", [1049, 1200])
        ])
    ]
)
a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('aris.ico', '.'),
        ('licensing/public_key.pem', 'licensing'),
        ('assets/payment_qr.jpg', 'assets'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Исключаем неиспользуемые GPL-компоненты Qt
excluded_qt_components = (
    "qtvirtualkeyboard",
    "qt6virtualkeyboard",
    "qtcharts",
    "qt6charts",
    "qtdatavisualization",
    "qt6datavisualization",
)


def is_excluded_component(entry):
    name = entry[0].lower()

    return any(
        component in name
        for component in excluded_qt_components
    )


a.binaries = [
    entry for entry in a.binaries
    if not is_excluded_component(entry)
]

a.datas = [
    entry for entry in a.datas
    if not is_excluded_component(entry)
]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ARIS',
    icon='aris.ico',
    version=version_info,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='RC_Inventory',
)
