"""Pruebas de dl.analisis: listado de archivos y carga de xlsx/csv ya descargados."""
import pandas as pd
import pytest

from dl import analisis, exporter
from dl.scraper import Parameter, Station


def _df():
    return pd.DataFrame({
        "Fecha": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
        "Nivel de Agua (m)": [1.1, 1.2, 1.3],
        "Caudal (m3/s)": [10, 11, 12],
    })


def _station():
    return Station("04810001-5", "04810001-5 ESTERO PUPIO", False)


def _params():
    return [Parameter("v1", "Nivel de Agua (m)"), Parameter("v2", "Caudal (m3/s)")]


# ---------------------------------------------------------------- listar_archivos
def test_listar_archivos_carpeta_inexistente(tmp_path):
    assert analisis.listar_archivos(tmp_path / "no_existe") == []


def test_listar_archivos_ordena_por_fecha_de_modificacion(tmp_path):
    import os
    import time
    a = tmp_path / "a.csv"
    b = tmp_path / "b.xlsx"
    otro = tmp_path / "notas.txt"
    a.write_text("x")
    time.sleep(0.01)
    b.write_bytes(b"\x00")
    otro.write_text("no cuenta")
    out = analisis.listar_archivos(tmp_path)
    assert [p.name for p in out] == ["b.xlsx", "a.csv"]      # más reciente primero, sin el .txt


# -------------------------------------------------------------------- cargar_archivo
def test_cargar_archivo_csv(tmp_path):
    ruta = tmp_path / "datos.csv"
    _df().to_csv(ruta, index=False)
    datos = analisis.cargar_archivo(ruta)
    assert datos.columna_fecha == "Fecha"
    assert set(datos.columnas_parametros) == {"Nivel de Agua (m)", "Caudal (m3/s)"}
    assert len(datos.df) == 3
    assert pd.api.types.is_datetime64_any_dtype(datos.df["Fecha"])


def test_cargar_archivo_xlsx_generado_por_exporter(tmp_path):
    """El xlsx real que genera la aplicación (hoja 'Datos' + hoja 'Info')."""
    rutas, _filas = exporter.save(_df(), _station(), _params(), "01/01/2024", "03/01/2024", tmp_path,
                                  excel=True, csv=False)
    datos = analisis.cargar_archivo(rutas[0])
    assert datos.columna_fecha == "Fecha"
    assert set(datos.columnas_parametros) == {"Nivel de Agua (m)", "Caudal (m3/s)"}
    assert len(datos.df) == 3


def test_cargar_archivo_sin_columna_fecha(tmp_path):
    ruta = tmp_path / "x.csv"
    pd.DataFrame({"A": [1, 2], "B": [3, 4]}).to_csv(ruta, index=False)
    with pytest.raises(analisis.AnalisisError, match="fecha"):
        analisis.cargar_archivo(ruta)


def test_cargar_archivo_sin_parametros(tmp_path):
    ruta = tmp_path / "x.csv"
    pd.DataFrame({"Fecha": ["01/01/2024"]}).to_csv(ruta, index=False)
    with pytest.raises(analisis.AnalisisError, match="parámetros"):
        analisis.cargar_archivo(ruta)


def test_cargar_archivo_inexistente(tmp_path):
    with pytest.raises(analisis.AnalisisError):
        analisis.cargar_archivo(tmp_path / "no_existe.csv")


def test_cargar_archivo_descarta_filas_sin_fecha_valida(tmp_path):
    ruta = tmp_path / "x.csv"
    pd.DataFrame({"Fecha": ["01/01/2024", "no es fecha"], "Valor": [1, 2]}).to_csv(ruta, index=False)
    datos = analisis.cargar_archivo(ruta)
    assert len(datos.df) == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
