"""Descarga por bloques mensuales: para periodos largos (varios meses o años).

Un periodo de más de 31 días se divide en meses calendario; cada mes se pide por separado al SNIA y al final
se unen en una sola tabla. Así cada consulta es pequeña, el avance se puede mostrar, un mes que falla no tira
abajo todo el trabajo y el usuario puede cancelar y quedarse con lo ya descargado.
"""
import calendar
import logging
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from .scraper import ScrapeError, SinDatos

log = logging.getLogger("dl.blocks")

DIAS_SIN_DIVIDIR = 31          # hasta este largo se pide todo de una vez, como antes
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
FMT = "%d/%m/%Y"


def bloques(ini, fin):
    """Lista de (desde, hasta) por mes calendario. Un periodo corto es un único bloque."""
    if (fin - ini).days + 1 <= DIAS_SIN_DIVIDIR:
        return [(ini, fin)]
    out, cur = [], ini
    while cur <= fin:
        ultimo = date(cur.year, cur.month, calendar.monthrange(cur.year, cur.month)[1])
        out.append((cur, min(ultimo, fin)))
        cur = ultimo + timedelta(days=1)
    return out


def etiqueta(desde, hasta):
    """'mayo 2024' si es el mes completo; si no, 'dd/mm/aaaa a dd/mm/aaaa'."""
    ultimo = calendar.monthrange(desde.year, desde.month)[1]
    if desde.day == 1 and hasta == date(desde.year, desde.month, ultimo):
        return f"{MESES[desde.month - 1]} {desde.year}"
    return f"{desde.strftime(FMT)} a {hasta.strftime(FMT)}"


@dataclass
class Resultado:
    total: int                                   # bloques planificados
    hechos: int = 0                              # bloques ya procesados
    df: pd.DataFrame = None
    sin_datos: list = field(default_factory=list)    # etiquetas de meses sin mediciones
    fallidos: list = field(default_factory=list)     # (etiqueta, mensaje)
    cancelado: bool = False
    hasta: date = None                           # fin del último bloque procesado


def _unir(frames):
    """Une los bloques en orden cronológico y sin filas repetidas."""
    quitar = lambda f: f.drop(columns=[c for c in f.columns if str(c).strip().lower().startswith("nro")])
    df = pd.concat([quitar(f) for f in frames], ignore_index=True)
    fecha = next((c for c in df.columns if "fecha" in str(c).lower()), None)
    if fecha is not None:
        df = df.drop_duplicates(subset=[fecha], keep="first").sort_values(fecha, ignore_index=True)
    return df


def _pedir(client, station, parametros, desde, hasta, on_parametros, on_query):
    """Un bloque. Si falla, renueva la sesión del SNIA (puede haber expirado en un trabajo largo) y reintenta."""
    f_ini, f_fin = desde.strftime(FMT), hasta.strftime(FMT)
    try:
        return client.fetch_table(station, parametros, f_ini, f_fin, on_parametros=on_parametros, on_query=on_query)
    except SinDatos:
        raise
    except ScrapeError as e:
        log.warning("Falló la consulta (%s). Se renueva la sesión y se reintenta una vez.", e)
        client.renovar_sesion()
        return client.fetch_table(station, parametros, f_ini, f_fin, on_query=on_query)


def descargar(client, station, parametros, ini, fin, on_bloque=None, cancelado=None, on_parametros=None,
              on_query=None, pausa=0.2, pausado=None, job=None):
    """Descarga el periodo por bloques y devuelve un `Resultado`.

    on_bloque(fase, i, total, etiqueta, filas, segundos): fase 'inicio' o 'fin'; en 'fin', filas es el número
        de filas del bloque, 0 si no hubo mediciones, o None si el bloque falló.
    cancelado(): función que devuelve True para detener el trabajo entre bloques.
    pausado(): función que devuelve True para quedar en espera entre bloques (lo descargado se conserva y se
        sigue desde el mismo bloque al volver a False). Fases 'pausa' y 'reanuda' avisan el cambio.
    job: `jobs.Trabajo` opcional. Cada mes terminado se guarda en disco y los meses ya guardados no se piden de nuevo
        (fase 'previo' en on_bloque).
    """
    lista = bloques(ini, fin)
    res = Resultado(total=len(lista))
    frames = []
    for i, (desde, hasta) in enumerate(lista, start=1):
        et = etiqueta(desde, hasta)
        if job is not None and job.estado(i) in ("ok", "vacio"):
            try:
                if job.estado(i) == "ok":
                    previo = job.df(i)
                    frames.append(previo)
                    filas = len(previo)
                else:
                    res.sin_datos.append(et)
                    filas = 0
                res.hechos, res.hasta = i, hasta
                if on_bloque:
                    on_bloque("previo", i, len(lista), et, filas, 0.0)
                continue
            except Exception:  # noqa: BLE001 - archivo guardado dañado: se vuelve a pedir ese mes
                log.warning("No se pudo leer el mes guardado %s; se descargará de nuevo.", et)
        if pausado and pausado() and not (cancelado and cancelado()):
            if on_bloque:
                on_bloque("pausa", i, len(lista), et, None, 0.0)
            while pausado() and not (cancelado and cancelado()):
                time.sleep(0.2)
            if on_bloque:
                on_bloque("reanuda", i, len(lista), et, None, 0.0)
        if cancelado and cancelado():
            res.cancelado = True
            break
        if on_bloque:
            on_bloque("inicio", i, len(lista), et, None, 0.0)
        t0 = time.time()
        try:
            df = _pedir(client, station, parametros, desde, hasta, on_parametros if i == 1 else None,
                        on_query if len(lista) == 1 else None)
            frames.append(df)
            filas = len(df)
            if job is not None:
                job.registrar(i, "ok", df)
        except SinDatos:
            res.sin_datos.append(et)
            filas = 0
            if job is not None:
                job.registrar(i, "vacio")
        except ScrapeError as e:
            res.fallidos.append((et, str(e)))
            filas = None
            if job is not None:
                job.registrar(i, "fallo", error=str(e))
        res.hechos, res.hasta = i, hasta
        if on_bloque:
            on_bloque("fin", i, len(lista), et, filas, time.time() - t0)
        if i < len(lista) and pausa:
            time.sleep(pausa)
    if frames:
        res.df = _unir(frames)
    return res
