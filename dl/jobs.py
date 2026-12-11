"""Trabajos de descarga persistentes (periodos de varios meses).

Cada trabajo vive en su carpeta dentro de config.JOBS_DIR:
    trabajo.json   estación, parámetros, periodo, formato, carpeta de salida y estado de cada mes
    mes_0001.pkl   tabla ya descargada de cada mes (se escribe apenas termina)

Si se cierra la aplicación o se corta la luz, al abrir de nuevo se puede reanudar desde el primer mes que falta.
La carpeta se borra cuando el trabajo termina completo y el archivo final está guardado.
"""
import json
import logging
import os
import shutil
import threading
import time
import uuid
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from . import blocks, config
from .scraper import Parameter, Station

log = logging.getLogger("dl.jobs")

LISTO = ("ok", "vacio")          # meses que no hay que volver a pedir


class Trabajo:
    def __init__(self, carpeta, meta):
        self.dir = Path(carpeta)
        self.meta = meta
        self.conservar = False               # True: al cerrar la aplicación no se guarda nada, solo se conserva
        self._lock = threading.Lock()

    # -- creación / lectura ------------------------------------------------
    @classmethod
    def nuevo(cls, station, parametros, ini, fin, salida, excel, csv, s3=None):
        id_ = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        meta = {
            "version": 1, "id": id_, "creado": datetime.now().isoformat(timespec="seconds"),
            "estacion": {"codigo": station.codigo, "texto": station.texto, "es_dl": station.es_dl},
            "parametros": [{"value": p.value, "etiqueta": p.etiqueta} for p in parametros],
            "desde": ini.isoformat(), "hasta": fin.isoformat(),
            "salida": str(salida), "excel": bool(excel), "csv": bool(csv),
            "s3": s3,                            # None o {"nombre_bd": ...}: enviar también al bucket
            "bloques": [{"d": d.isoformat(), "h": h.isoformat(), "estado": "pend", "filas": 0, "error": ""}
                        for d, h in blocks.bloques(ini, fin)],
        }
        t = cls(config.JOBS_DIR / id_, meta)
        t.dir.mkdir(parents=True, exist_ok=True)
        t._escribir()
        orden = _leer_orden()
        orden[id_] = time.time()                 # al final de la cola
        _guardar_orden(orden)
        return t

    @classmethod
    def leer(cls, carpeta):
        meta = json.loads((Path(carpeta) / "trabajo.json").read_text(encoding="utf-8"))
        if meta.get("version") != 1 or not meta.get("bloques"):
            raise ValueError("trabajo no válido")
        return cls(carpeta, meta)

    # -- datos del trabajo ---------------------------------------------------
    @property
    def id(self):
        return self.meta["id"]

    def station(self):
        e = self.meta["estacion"]
        return Station(e["codigo"], e["texto"], e.get("es_dl", False))

    def parametros(self):
        return [Parameter(p["value"], p["etiqueta"]) for p in self.meta["parametros"]]

    def ini(self):
        return date.fromisoformat(self.meta["desde"])

    def fin(self):
        return date.fromisoformat(self.meta["hasta"])

    @property
    def total(self):
        return len(self.meta["bloques"])

    @property
    def hechos(self):
        return sum(1 for b in self.meta["bloques"] if b["estado"] in LISTO)

    @property
    def fallidos(self):
        return sum(1 for b in self.meta["bloques"] if b["estado"] == "fallo")

    def estado(self, i):
        """Estado del mes i (desde 1): pend, ok, vacio o fallo."""
        return self.meta["bloques"][i - 1]["estado"]

    def df(self, i):
        return pd.read_pickle(self.dir / f"mes_{i:04d}.pkl")

    # -- escritura -----------------------------------------------------------
    def _escribir(self):
        tmp = self.dir / "trabajo.json.tmp"
        tmp.write_text(json.dumps(self.meta, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.dir / "trabajo.json")

    def registrar(self, i, estado, df=None, error=""):
        """Guarda el resultado de un mes apenas termina (así no se pierde si se cierra la aplicación)."""
        with self._lock:
            try:
                if estado == "ok" and df is not None:
                    tmp = self.dir / f"mes_{i:04d}.tmp"
                    df.to_pickle(tmp)
                    os.replace(tmp, self.dir / f"mes_{i:04d}.pkl")
                b = self.meta["bloques"][i - 1]
                b["estado"], b["filas"], b["error"] = estado, (0 if df is None else len(df)), error
                self._escribir()
            except OSError as e:     # sin espacio o carpeta bloqueada: la descarga sigue, solo no se podrá reanudar
                log.warning("No se pudo guardar el avance del trabajo: %s", e)

    def eliminar(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # -- archivo con lo descargado hasta ahora ---------------------------------
    def parcial(self):
        """(tabla, fecha 'hasta' cubierta, etiquetas de los meses que faltan). Tabla None si no hay datos."""
        frames, faltan, hasta = [], [], None
        for i, b in enumerate(self.meta["bloques"], start=1):
            d, h = date.fromisoformat(b["d"]), date.fromisoformat(b["h"])
            if b["estado"] == "ok":
                try:
                    frames.append(self.df(i))
                except Exception:  # noqa: BLE001 - archivo dañado: ese mes cuenta como faltante
                    faltan.append(blocks.etiqueta(d, h))
                    continue
            elif b["estado"] != "vacio":
                faltan.append(blocks.etiqueta(d, h))
                continue
            hasta = h
        return (blocks._unir(frames) if frames else None), hasta, faltan


def _leer_orden():
    try:
        return json.loads((config.JOBS_DIR / "orden.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar_orden(orden):
    """El orden de la cola va aparte de cada trabajo: reordenar nunca toca el archivo de un trabajo en marcha."""
    try:
        config.JOBS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = config.JOBS_DIR / "orden.json.tmp"
        tmp.write_text(json.dumps(orden), encoding="utf-8")
        os.replace(tmp, config.JOBS_DIR / "orden.json")
    except OSError as e:
        log.warning("No se pudo guardar el orden de la cola: %s", e)


def mover(id_, delta):
    """Sube (-1) o baja (+1) un trabajo en la cola."""
    ids = [t.id for t in pendientes()]
    if id_ not in ids:
        return
    i = ids.index(id_)
    j = i + delta
    if not 0 <= j < len(ids):
        return
    ids[i], ids[j] = ids[j], ids[i]
    _guardar_orden({k: float(n) for n, k in enumerate(ids)})


def pendientes():
    """Trabajos guardados que no terminaron, en el orden de la cola."""
    out = []
    try:
        carpetas = sorted(p for p in config.JOBS_DIR.iterdir() if p.is_dir())
    except OSError:
        return out
    for c in carpetas:
        try:
            out.append(Trabajo.leer(c))
        except (OSError, ValueError, KeyError) as e:
            log.warning("Se ignora el trabajo %s: %s", c.name, e)
    orden = _leer_orden()
    out.sort(key=lambda t: (orden.get(t.id, 0.0), t.id))
    return out
