"""Ubicación geográfica de una estación.

El SNIA (dgasat) no entrega coordenadas. Se consulta la capa pública "Red Hidrométrica" de la DGA
(servicio ArcGIS del MOP), que sí las trae, cruzando por `COD_BNA` (el código de la estación sin el
dígito verificador: "04810001-5" -> "04810001"). No todas las ~1.800 estaciones del SNIA están en esa
capa (sobre todo pozos y estaciones chicas recientes quedan afuera): cuando no hay coincidencia, o falla
la consulta o la descarga del mapa, se lanza `UbicacionError` con un mensaje para mostrar tal cual.

El mapa se arma con teselas públicas (OpenStreetMap para la capa de calles, Esri World Imagery para la
satelital), sin depender de ninguna librería de mapas ni API key. `dl/ui_mapa.py` las dibuja en un Canvas
que se puede arrastrar y hacer zoom; este módulo solo sabe pedir una tesela y guardarla en disco para no
volver a pedirla.
"""
import io
import math
import os
from dataclasses import dataclass

from curl_cffi.requests import Session
from PIL import Image

from . import config

CAPA_URL = "https://rest-sit.mop.gob.cl/arcgis/rest/services/DGA/Red_Hidrometrica/MapServer/0/query"
TILE_PX = 256
# Identificación honesta ante los servidores de teselas (a diferencia del cliente del SNIA, aquí no hace
# falta imitar un navegador).
USER_AGENT = "DescargadorSNIA-GPConsultores/1.1"

# {z}/{x}/{y} en OSM; Esri usa {z}/{y}/{x} para sus teselas REST, por eso cada capa trae su propio orden.
CAPAS = {
    "calle": {
        "nombre": "Calle",
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "atribucion": "© OpenStreetMap contributors",
        "zoom_max": 19,
    },
    "satelite": {
        "nombre": "Satélite",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "atribucion": "Esri, Maxar, Earthstar Geographics",
        "zoom_max": 19,
    },
}
ZOOM_MIN = 3


class UbicacionError(RuntimeError):
    """No se pudo mostrar la ubicación: la estación no está en la capa pública de la DGA, o falló la
    consulta o la descarga del mapa."""


@dataclass(frozen=True)
class Coordenada:
    lat: float
    lon: float
    utm_este: int | None
    utm_norte: int | None
    huso: int | None
    datum: str
    altitud: int | None
    region: str


def buscar_coordenadas(codigo_snia):
    """Coordenada de la estación (la primera coincidencia; una misma estación puede tener varias filas,
    una por tipo de medición, todas con las mismas coordenadas). Lanza UbicacionError si no está en la
    capa o si falla la consulta."""
    cod_bna = codigo_snia.split("-")[0]
    try:
        r = Session().get(CAPA_URL, params={
            "f": "json", "where": f"COD_BNA='{cod_bna}'",
            "outFields": "LATITUD,LONGITUD,UTM_ESTE,UTM_NORTE,HUSO,DATUM,ALTITUD,REGION",
            "returnGeometry": "false",
        }, timeout=15)
        data = r.json()
    except Exception as e:  # noqa: BLE001 - sin red, DNS, timeout, JSON inválido...
        raise UbicacionError(f"No se pudo conectar con el servicio de ubicación de la DGA ({e}).") from e
    if "error" in data:
        raise UbicacionError("El servicio de ubicación de la DGA respondió con un error.")
    filas = data.get("features") or []
    if not filas:
        raise UbicacionError("Esta estación no tiene coordenadas en la capa pública de la DGA "
                             "(ocurre con pozos y estaciones chicas agregadas recientemente al SNIA).")
    a = filas[0]["attributes"]
    if a.get("LATITUD") is None or a.get("LONGITUD") is None:
        raise UbicacionError("La DGA no tiene registradas las coordenadas de esta estación.")
    return Coordenada(lat=a["LATITUD"], lon=a["LONGITUD"], utm_este=a.get("UTM_ESTE"),
                      utm_norte=a.get("UTM_NORTE"), huso=a.get("HUSO"), datum=a.get("DATUM") or "",
                      altitud=a.get("ALTITUD"), region=(a.get("REGION") or "").strip())


def deg2tile(lat, lon, zoom):
    """(x, y) de tesela, en coma flotante (la parte decimal es la posición dentro de la tesela)."""
    n = 2 ** zoom
    lat_rad = math.radians(lat)
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def tile2deg(xtile, ytile, zoom):
    """Inversa de deg2tile: (lat, lon) del punto de esa tesela (en coma flotante)."""
    n = 2 ** zoom
    lon = xtile / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ytile / n))))
    return lat, lon


def _ruta_cache(capa, z, x, y):
    return config.TILES_DIR / capa / str(z) / str(x) / f"{y}.png"


def obtener_tesela(capa, z, x, y):
    """Tesela (PIL Image RGB, 256x256) de `capa` ("calle" o "satelite"). Se guarda en disco la primera vez
    (arrastrar o hacer zoom no debería volver a descargar lo ya visto). Lanza UbicacionError si no se pudo
    descargar y tampoco hay copia en disco."""
    n = 2 ** z
    if not (0 <= y < n):
        return Image.new("RGB", (TILE_PX, TILE_PX), "#E8EDEF")      # fuera del mundo (por encima/debajo de los polos)
    x %= n
    ruta = _ruta_cache(capa, z, x, y)
    try:
        return Image.open(ruta).convert("RGB")
    except (FileNotFoundError, OSError):
        pass
    try:
        url = CAPAS[capa]["url"].format(z=z, x=x, y=y)
        r = Session().get(url, headers={"User-Agent": USER_AGENT}, timeout=10)
        if r.status_code != 200:
            raise UbicacionError(f"El servidor de mapas respondió HTTP {r.status_code}.")
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
    except UbicacionError:
        raise
    except Exception as e:  # noqa: BLE001 - sin red, DNS, timeout, imagen corrupta...
        raise UbicacionError(f"No se pudo descargar el mapa ({e}).") from e
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(".tmp")
        im.save(tmp, format="PNG")
        os.replace(tmp, ruta)
    except OSError:
        pass          # sin espacio o carpeta bloqueada: igual se puede mostrar, solo no quedará en caché
    return im
