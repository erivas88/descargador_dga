"""Constantes de configuración. No requiere base de datos ni credenciales."""
import os
from pathlib import Path

BASE_URL = "https://snia.mop.gob.cl/dgasat/pages/dgasat_param/"
PAGE_URL = BASE_URL + "dgasat_param.jsp?param=1"

DOWNLOAD_TIMEOUT_S = 300     # rangos largos son lentos
PAGE_TIMEOUT_S = 40
HTTP_RETRIES = 3
MAX_PARAMS_PER_QUERY = 6     # límite del propio sitio

def _documentos():
    """Carpeta Documentos real del usuario. En muchos equipos Windows está redirigida a OneDrive
    (por ejemplo ...\\OneDrive\\Documents), así que no se puede asumir <usuario>\\Documents."""
    try:
        import winreg
        clave = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            ruta = os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0])
        if ruta and Path(ruta).is_dir():
            return Path(ruta)
    except Exception:  # noqa: BLE001 - sin registro (no es Windows) o valor ausente
        pass
    return Path.home() / "Documents"


DEFAULT_OUTPUT_DIR = _documentos() / "DescargadorSNIA"

# Listado de estaciones y parámetros guardado en el equipo (solo se actualiza cuando el usuario lo pide)
CATALOG_FILE = Path(os.environ.get("APPDATA") or Path.home()) / "DescargadorSNIA" / "catalogo.json"
JOBS_DIR = CATALOG_FILE.parent / "trabajos"          # descargas de varios meses guardadas para reanudar
S3_FILE = CATALOG_FILE.parent / "s3.json"                  # claves y bucket del envío opcional a S3
NOMBRES_BD_FILE = CATALOG_FILE.parent / "nombres_bd.json"   # código SNIA -> nombre de la estación en la base

# El .exe se compila sin consola (--windowed): sin este archivo, un fallo no deja ningún rastro visible.
LOG_FILE = CATALOG_FILE.parent / "log.txt"

# Teselas de mapa (pestaña Ubicación): se guardan para no volver a pedirlas al arrastrar o hacer zoom.
TILES_DIR = CATALOG_FILE.parent / "teselas"
