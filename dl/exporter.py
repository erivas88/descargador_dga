"""Guarda la tabla descargada en Excel y/o CSV."""
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def _safe(text):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", text).strip("_")


def _prepare(df):
    """Quita la columna 'Nro.' y convierte la fecha a datetime si todas las filas se pueden interpretar."""
    df = df.copy()
    df = df.drop(columns=[c for c in df.columns if str(c).strip().lower().startswith("nro")])
    fecha = next((c for c in df.columns if "fecha" in str(c).lower()), None)
    if fecha is not None and not pd.api.types.is_datetime64_any_dtype(df[fecha]):
        conv = pd.to_datetime(df[fecha], dayfirst=True, errors="coerce")     # el SNIA usa día/mes/año
        if conv.notna().all():
            df[fecha] = conv
    if fecha is not None:
        df = df.sort_values(fecha, ignore_index=True)                        # siempre cronológico
    return df


def base_name(station, fecha_inicio, fecha_fin):
    """Nombre del archivo: <nombre de la estación>_<código>_<desde>_a_<hasta>, ej.
    Estero_Pupio_en_el_Romero_04810001-5_2026-12-03_a_2026-12-04"""
    def d(s):
        return datetime.strptime(s, "%d/%m/%Y").strftime("%Y-%m-%d")
    nombre = station.texto[len(station.codigo):].strip() or station.codigo
    nombre = _safe(nombre)[:60].strip("_.")
    return f"{nombre}_{_safe(station.codigo)}_{d(fecha_inicio)}_a_{d(fecha_fin)}"


MAX_FILAS_HOJA = 1_000_000          # Excel admite 1.048.576 filas por hoja


def save(df, station, parameters, fecha_inicio, fecha_fin, folder, excel=True, csv=True, notas=None):
    """Guarda los archivos pedidos y devuelve (rutas, filas). `notas` queda en la hoja Info (ej. meses que fallaron)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    df = _prepare(df)
    name = base_name(station, fecha_inicio, fecha_fin)
    out = []
    if excel:
        path = folder / f"{name}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl", datetime_format="DD/MM/YYYY HH:MM") as xw:
            if len(df) <= MAX_FILAS_HOJA:
                partes = [("Datos", df)]
            else:                                           # periodos enormes: varias hojas
                partes = [(f"Datos {k}", df.iloc[i:i + MAX_FILAS_HOJA])
                          for k, i in enumerate(range(0, len(df), MAX_FILAS_HOJA), start=1)]
            for nombre, parte in partes:
                parte.to_excel(xw, sheet_name=nombre, index=False)
            campos = ["Estación", "Parámetros", "Desde", "Hasta", "Filas", "Generado"]
            valores = [station.texto, "; ".join(p.etiqueta for p in parameters), fecha_inicio, fecha_fin,
                       len(df), datetime.now().strftime("%d/%m/%Y %H:%M")]
            if notas:
                campos.append("Observaciones")
                valores.append(notas)
            info = pd.DataFrame({"Campo": campos, "Valor": valores})
            info.to_excel(xw, sheet_name="Info", index=False)
            for nombre, parte in partes:
                _style(xw.book[nombre], parte)
            _style(xw.book["Info"], info)
        out.append(path)
    if csv:
        path = folder / f"{name}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S")
        out.append(path)
    return out, len(df)


def _style(ws, df):
    head = PatternFill("solid", fgColor="1F4E78")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    for i, col in enumerate(df.columns, start=1):
        largos = [len(str(v)) for v in df[col].head(200)]
        ancho = max([len(str(col)), *largos])
        ws.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 12), 60)
