"""Pruebas de dl.scraper: parseo de fechas y lectura de parámetros desde HTML (sin red)."""
import pandas as pd
import pytest

from dl.scraper import SniaClient, _decode, _fechas_reales


# --------------------------------------------------------------------- _decode
def test_decode_utf8():
    assert _decode("Río Ñuble".encode("utf-8")) == "Río Ñuble"


def test_decode_cae_a_windows_1252():
    contenido = "Río Ñuble".encode("windows-1252")
    assert _decode(contenido) == "Río Ñuble"


# --------------------------------------------------------------- _fechas_reales
def test_fechas_reales_con_hora_minuto():
    df = pd.DataFrame({"Fecha": ["04/12/2026 09:30", "05/12/2026 10:00"], "Valor": [1, 2]})
    out = _fechas_reales(df)
    assert pd.api.types.is_datetime64_any_dtype(out["Fecha"])
    assert list(out["Fecha"].dt.day) == [4, 5]


def test_fechas_reales_sin_hora():
    df = pd.DataFrame({"Fecha": ["04/12/2026", "05/12/2026"]})
    out = _fechas_reales(df)
    assert pd.api.types.is_datetime64_any_dtype(out["Fecha"])


def test_fechas_reales_no_confunde_dia_con_mes():
    """04/12 debe quedar después de 04/11 (día/mes, no mes/día)."""
    df = pd.DataFrame({"Fecha": ["04/12/2026 00:00", "04/11/2026 00:00"]})
    out = _fechas_reales(df)
    assert list(out["Fecha"].dt.month) == [12, 11]


def test_fechas_reales_deja_texto_si_no_se_puede_interpretar():
    df = pd.DataFrame({"Fecha": ["no es una fecha", "tampoco"]})
    out = _fechas_reales(df)
    assert not pd.api.types.is_datetime64_any_dtype(out["Fecha"])


def test_fechas_reales_no_toca_columna_ya_convertida():
    original = pd.to_datetime(["2024-01-01"])
    df = pd.DataFrame({"Fecha": original})
    out = _fechas_reales(df)
    assert list(out["Fecha"]) == list(original)


# ----------------------------------------------------------- _leer_parametros
def test_leer_parametros_desde_html():
    html = """
    <html><body><form>
      <label><input type="checkbox" name="parametros" value="04810001-5_1_Nivel"> Nivel de Agua (m)</label>
      <label><input type="checkbox" name="parametros" value="04810001-5_2_Caudal"> Caudal (m3/s)</label>
      <input type="checkbox" name="otro" value="x">
    </form></body></html>
    """
    out = SniaClient._leer_parametros(html.encode("utf-8"))
    assert [p.value for p in out] == ["04810001-5_1_Nivel", "04810001-5_2_Caudal"]
    assert [p.etiqueta for p in out] == ["Nivel de Agua (m)", "Caudal (m3/s)"]


def test_leer_parametros_sin_checkboxes():
    assert SniaClient._leer_parametros(b"<html><body>sin parametros</body></html>") == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
