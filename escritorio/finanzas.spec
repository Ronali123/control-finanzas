# -*- mode: python ; coding: utf-8 -*-
# PyInstaller (modo carpeta, sin consola). Se invoca desde build.ps1:
#   python -m PyInstaller escritorio/finanzas.spec --noconfirm --distpath build/pyi-dist --workpath build/pyi-work
from pathlib import Path

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
                                                 VSVersionInfo)

AQUI = Path(SPECPATH)
version = (AQUI / "version.txt").read_text(encoding="utf-8").strip()
v = tuple(int(x) for x in version.split(".")) + (0,)

datas, binaries, hidden = [], [], []
for paquete in ("webview", "clr_loader", "pythonnet", "proxy_tools", "bottle"):
    try:
        d, b, h = collect_all(paquete)
    except Exception:  # noqa: BLE001 - paquete opcional ausente
        continue
    datas += d
    binaries += b
    hidden += h

info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=v, prodvers=v, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "Zulueta Agencia de Aduana"), StringStruct("FileDescription", "Control de Finanzas"),
        StringStruct("FileVersion", version), StringStruct("InternalName", "ControlFinanzas"), StringStruct("OriginalFilename", "ControlFinanzas.exe"),
        StringStruct("ProductName", "Control de Finanzas"), StringStruct("ProductVersion", version)])]),
          VarFileInfo([VarStruct("Translation", [0x0409, 1200])])],
)

a = Analysis([str(AQUI / "lanzador.py")], pathex=[str(AQUI)], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "pytest", "matplotlib", "numpy"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ControlFinanzas", console=False, icon=str(AQUI / "finanzas.ico"),
          version=info, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ControlFinanzas", upx=False)
