"""Genera build/version_info.txt (datos de versión del .exe: empresa, producto, descripción).

Los programas sin estos datos levantan más sospechas en los antivirus. La versión se lee de
installer/Descargador_SNIA.iss (#define MyAppVersion), así hay una sola fuente.
"""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
iss = (RAIZ / "installer" / "Descargador_SNIA.iss").read_text(encoding="utf-8")
version = re.search(r'#define\s+MyAppVersion\s+"([\d.]+)"', iss).group(1)
partes = (version.split(".") + ["0", "0", "0", "0"])[:4]
tupla = ", ".join(partes)
cadena = ".".join(partes)

texto = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({tupla}),
    prodvers=({tupla}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040A04B0', [
        StringStruct('CompanyName', 'GP Consultores'),
        StringStruct('FileDescription', 'Descargador de datos hidrometricos SNIA/DGA'),
        StringStruct('FileVersion', '{cadena}'),
        StringStruct('InternalName', 'Descargador-SNIA'),
        StringStruct('LegalCopyright', 'Copyright (c) GP Consultores'),
        StringStruct('OriginalFilename', 'Descargador-SNIA.exe'),
        StringStruct('ProductName', 'Descargador SNIA'),
        StringStruct('ProductVersion', '{cadena}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [0x040A, 1200])])
  ]
)
"""
salida = RAIZ / "build" / "version_info.txt"
salida.parent.mkdir(exist_ok=True)
salida.write_text(texto, encoding="utf-8")
print(f"Datos de version generados: {cadena}")
