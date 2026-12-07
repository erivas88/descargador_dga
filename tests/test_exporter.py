"""Pruebas de dl.exporter: nombre de archivo, preparación de la tabla y guardado a disco."""
from datetime import date

import pandas as pd
import pytest

from dl import exporter
from dl.scraper import Parameter, Station


def _station(texto="04810001-5 ESTERO PUPIO EN EL ROMERO"):
    return Station(codigo="04810001-5", texto=texto)


# -------------------------------------------------------------------- _safe
def test_safe_reemplaza_caracteres_invalidos_para_windows():
    assert exporter._safe('a/b:c*d?e"f<g>h|i j') == "a_b_c_d_e_f_g_h_i_j"


# ---------------------------------------------------------------- base_name
def test_base_name_con_estacion_normal():
    nombre = exporter.base_name(_station(), "01/01/2024", "31/01/2024")
    assert nombre == "ESTERO_PUPIO_EN_EL_ROMERO_04810001-5_2024-01-01_a_2024-01-31"


def test_base_name_usa_el_codigo_si_no_hay_nombre():
    st = Station(codigo="04810001-5", texto="04810001-5")      # sin texto después del código
    nombre = exporter.base_name(st, "01/01/2024", "31/01/2024")
    assert nombre.startswith("04810001-5_04810001-5_")


def test_base_name_recorta_nombres_muy_largos():
    st = Station(codigo="X-1", texto="X-1 " + "A" * 100)
    nombre = exporter.base_name(st, "01/01/2024", "02/01/2024")
    # 60 caracteres del nombre + "_X-1_2024-01-01_a_2024-01-02"
    assert nombre.split("_X-1_")[0] == "A" * 60


# ----------------------------------------------------------------- _prepare
def test_prepare_quita_columna_nro_y_ordena_por_fecha():
    df = pd.DataFrame({
        "Nro.": [2, 1],
        "Fecha": ["02/01/2024 10:00", "01/01/2024 10:00"],
        "Valor": [20, 10],
    })
    out = exporter._prepare(df)
    assert "Nro." not in out.columns
    assert list(out["Valor"]) == [10, 20]
    assert pd.api.types.is_datetime64_any_dtype(out["Fecha"])


def test_prepare_no_convierte_fecha_si_alguna_fila_no_se_puede_interpretar():
    df = pd.DataFrame({"Fecha": ["01/01/2024 10:00", "no es una fecha"], "Valor": [1, 2]})
    out = exporter._prepare(df)
    assert not pd.api.types.is_datetime64_any_dtype(out["Fecha"])   # se deja como texto, no se intenta ordenar


def test_prepare_deja_fecha_ya_convertida_intacta():
    df = pd.DataFrame({"Fecha": pd.to_datetime(["2024-01-02", "2024-01-01"]), "Valor": [2, 1]})
    out = exporter._prepare(df)
    assert list(out["Valor"]) == [1, 2]


# --------------------------------------------------------------------- save
def test_save_genera_xlsx_y_csv_y_los_ordena(tmp_path):
    df = pd.DataFrame({"Fecha": ["02/01/2024 00:00", "01/01/2024 00:00"], "Nivel (m)": [2.0, 1.0]})
    st = _station()
    param = [Parameter(value="v", etiqueta="Nivel de Agua (m)")]
    rutas, filas = exporter.save(df, st, param, "01/01/2024", "02/01/2024", tmp_path, excel=True, csv=True)
    assert filas == 2
    assert {r.suffix for r in rutas} == {".xlsx", ".csv"}
    for r in rutas:
        assert r.exists()
    leido = pd.read_csv(rutas[[r.suffix for r in rutas].index(".csv")])
    assert list(leido["Nivel (m)"]) == [1.0, 2.0]       # cronológico


def test_save_solo_csv(tmp_path):
    df = pd.DataFrame({"Fecha": ["01/01/2024 00:00"], "Valor": [1]})
    rutas, filas = exporter.save(df, _station(), [], "01/01/2024", "01/01/2024", tmp_path, excel=False, csv=True)
    assert filas == 1
    assert len(rutas) == 1 and rutas[0].suffix == ".csv"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
