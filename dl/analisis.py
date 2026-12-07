"""Análisis de un archivo ya descargado: lista los .xlsx/.csv de una carpeta y los carga para graficar.

No vuelve a tocar el SNIA ni la DGA: solo lee archivos que ya están en el equipo (los que genera
`dl/exporter.py`), así que no hay sesión ni reintentos que manejar aquí.
"""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

EXTENSIONES = (".xlsx", ".csv")


class AnalisisError(RuntimeError):
    """El archivo no se pudo leer, o no tiene el formato que genera esta aplicación
    (una columna de fecha y una o más columnas de parámetros)."""


@dataclass
class Datos:
    ruta: Path
    df: pd.DataFrame
    columna_fecha: str
    columnas_parametros: list


def listar_archivos(carpeta):
    """Archivos .xlsx/.csv de la carpeta (no busca en subcarpetas), más recientes primero."""
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return []
    archivos = [p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES]
    return sorted(archivos, key=lambda p: p.stat().st_mtime, reverse=True)


def _leer_tabla(ruta):
    if ruta.suffix.lower() == ".csv":
        return pd.read_csv(ruta)
    hojas = pd.read_excel(ruta, sheet_name=None)
    partes = [df for nombre, df in hojas.items() if str(nombre).lower().startswith("datos")]
    if not partes:
        raise AnalisisError('El Excel no tiene ninguna hoja "Datos" (¿es un archivo de otro origen?).')
    return pd.concat(partes, ignore_index=True) if len(partes) > 1 else partes[0]


def cargar_archivo(ruta):
    """Datos del archivo, listos para elegir parámetros y periodo. Lanza AnalisisError si no se pudo leer
    o no tiene la forma esperada (columna de fecha + parámetros)."""
    ruta = Path(ruta)
    try:
        df = _leer_tabla(ruta)
    except AnalisisError:
        raise
    except Exception as e:  # noqa: BLE001 - archivo dañado, formato inesperado, hoja vacía...
        raise AnalisisError(f"No se pudo leer el archivo ({type(e).__name__}: {e}).") from e

    df = df.drop(columns=[c for c in df.columns if str(c).strip().lower().startswith("nro")])
    col_fecha = next((c for c in df.columns if "fecha" in str(c).lower()), None)
    if col_fecha is None:
        raise AnalisisError("El archivo no tiene una columna de fecha reconocible.")
    if not pd.api.types.is_datetime64_any_dtype(df[col_fecha]):
        df[col_fecha] = pd.to_datetime(df[col_fecha], errors="coerce", dayfirst=True)
    df = df.dropna(subset=[col_fecha]).sort_values(col_fecha, ignore_index=True)
    if df.empty:
        raise AnalisisError("El archivo no tiene filas con una fecha válida.")

    columnas_parametros = [c for c in df.columns if c != col_fecha]
    if not columnas_parametros:
        raise AnalisisError("El archivo no tiene columnas de parámetros para graficar.")
    return Datos(ruta=ruta, df=df, columna_fecha=col_fecha, columnas_parametros=columnas_parametros)
