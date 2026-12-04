"""Listado local de estaciones y de los parámetros de cada una.

Se guarda en un JSON en el equipo y solo se renueva cuando el usuario lo pide:
  * estaciones:  se reemplazan al pulsar "Actualizar listado".
  * parámetros:  se guardan la primera vez que se abre una estación y se renuevan con "Actualizar".
"""
import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path

from .scraper import Parameter, Station

log = logging.getLogger("dl.catalog")
VERSION = 1


def _ahora():
    return datetime.now().isoformat(timespec="seconds")


def formato_fecha(iso):
    """'2026-12-04T09:30:00' -> '04/12/2026'."""
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return "fecha desconocida"


class Catalog:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data = {"version": VERSION, "estaciones": None, "parametros": {}}
        self._cargar()

    def _cargar(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("version") == VERSION and isinstance(data.get("parametros"), dict):
                self._data = data
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:          # archivo dañado: se ignora y se vuelve a descargar
            log.warning("No se pudo leer el listado guardado (%s); se descargará de nuevo.", e)

    def _guardar(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)                   # escritura atómica: nunca queda a medias

    # -- estaciones ---------------------------------------------------------
    def estaciones(self):
        """(lista de Station, fecha ISO) o None si no hay listado guardado."""
        with self._lock:
            e = self._data.get("estaciones")
            if not e or not e.get("items"):
                return None
            return [Station(i["codigo"], i["texto"], i.get("es_dl", False)) for i in e["items"]], e["fecha"]

    def guardar_estaciones(self, estaciones):
        with self._lock:
            self._data["estaciones"] = {"fecha": _ahora(), "items": [
                {"codigo": s.codigo, "texto": s.texto, "es_dl": s.es_dl} for s in estaciones]}
            self._guardar()
            return self._data["estaciones"]["fecha"]

    # -- parámetros por estación --------------------------------------------
    def parametros(self, codigo):
        """(lista de Parameter, fecha ISO) o None si esa estación aún no se ha guardado."""
        with self._lock:
            p = self._data["parametros"].get(codigo)
            if p is None:
                return None
            return [Parameter(i["value"], i["etiqueta"]) for i in p["items"]], p["fecha"]

    def guardar_parametros(self, codigo, parametros, volcar=True):
        """Guarda los parámetros de una estación (lista vacía = la estación no muestra parámetros).
        Con volcar=False solo queda en memoria: sirve para recorridos largos; luego se llama a volcar()."""
        with self._lock:
            self._data["parametros"][codigo] = {"fecha": _ahora(), "items": [
                {"value": p.value, "etiqueta": p.etiqueta} for p in parametros]}
            if volcar:
                self._guardar()
            return self._data["parametros"][codigo]["fecha"]

    def volcar(self):
        with self._lock:
            self._guardar()

    def con_parametros(self):
        """Códigos de estación cuyos parámetros ya están guardados."""
        with self._lock:
            return set(self._data["parametros"])

    def n_parametros_guardados(self):
        with self._lock:
            return len(self._data["parametros"])
