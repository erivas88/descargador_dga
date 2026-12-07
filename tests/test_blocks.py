"""Pruebas de dl.blocks: división en bloques mensuales, etiquetas, fusión y orquestación de la descarga."""
from datetime import date

import pandas as pd
import pytest

from dl import blocks
from dl.scraper import ScrapeError, SinDatos


# ---------------------------------------------------------------- bloques()
def test_periodo_corto_es_un_solo_bloque():
    ini, fin = date(2024, 5, 10), date(2024, 5, 20)
    assert blocks.bloques(ini, fin) == [(ini, fin)]


def test_periodo_de_exactamente_31_dias_no_se_divide():
    ini, fin = date(2024, 1, 1), date(2024, 1, 31)
    assert blocks.bloques(ini, fin) == [(ini, fin)]


def test_periodo_de_32_dias_se_divide_en_dos():
    ini, fin = date(2024, 1, 1), date(2024, 2, 1)
    out = blocks.bloques(ini, fin)
    assert out == [(date(2024, 1, 1), date(2024, 1, 31)), (date(2024, 2, 1), date(2024, 2, 1))]


def test_periodo_largo_respeta_meses_calendario_y_cruce_de_año():
    ini, fin = date(2023, 12, 15), date(2024, 2, 10)
    out = blocks.bloques(ini, fin)
    assert out == [
        (date(2023, 12, 15), date(2023, 12, 31)),
        (date(2024, 1, 1), date(2024, 1, 31)),
        (date(2024, 2, 1), date(2024, 2, 10)),
    ]


def test_periodo_de_varios_meses_completos():
    ini, fin = date(2024, 3, 1), date(2024, 5, 31)
    out = blocks.bloques(ini, fin)
    assert out == [
        (date(2024, 3, 1), date(2024, 3, 31)),
        (date(2024, 4, 1), date(2024, 4, 30)),
        (date(2024, 5, 1), date(2024, 5, 31)),
    ]


# ---------------------------------------------------------------- etiqueta()
def test_etiqueta_mes_completo():
    assert blocks.etiqueta(date(2024, 5, 1), date(2024, 5, 31)) == "mayo 2024"


def test_etiqueta_mes_parcial():
    assert blocks.etiqueta(date(2023, 12, 15), date(2023, 12, 31)) == "15/12/2023 a 31/12/2023"


def test_etiqueta_febrero_bisiesto_completo():
    assert blocks.etiqueta(date(2024, 2, 1), date(2024, 2, 29)) == "febrero 2024"


# --------------------------------------------------------------------- _unir
def test_unir_ordena_cronologicamente_y_quita_duplicados():
    f1 = pd.DataFrame({"Nro.": [1, 2], "Fecha": pd.to_datetime(["2024-01-02", "2024-01-01"]), "Valor": [20, 10]})
    f2 = pd.DataFrame({"Nro.": [1], "Fecha": pd.to_datetime(["2024-01-02"]), "Valor": [99]})  # mes repetido
    out = blocks._unir([f1, f2])
    assert "Nro." not in out.columns
    assert list(out["Fecha"]) == list(pd.to_datetime(["2024-01-01", "2024-01-02"]))
    assert list(out["Valor"]) == [10, 20]          # se queda con la primera ocurrencia


def test_unir_sin_columna_fecha_no_falla():
    f1 = pd.DataFrame({"A": [1]})
    f2 = pd.DataFrame({"A": [2]})
    out = blocks._unir([f1, f2])
    assert list(out["A"]) == [1, 2]


# ------------------------------------------------------------------ descargar
class _ClienteFalso:
    """Simula SniaClient.fetch_table: devuelve un resultado o lanza una excepción por llamada, en orden."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []
        self.renovaciones = 0

    def fetch_table(self, station, parametros, f_ini, f_fin, on_parametros=None, on_query=None):
        self.llamadas.append((f_ini, f_fin))
        if on_parametros:
            on_parametros([])
        if on_query:
            on_query(1, 1)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def renovar_sesion(self):
        self.renovaciones += 1


def _df(fecha, valor):
    return pd.DataFrame({"Fecha": pd.to_datetime([fecha]), "Valor": [valor]})


def test_descargar_periodo_corto_feliz():
    cliente = _ClienteFalso([_df("2024-05-10", 1)])
    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 5, 10), fin=date(2024, 5, 10),
                           pausa=0)
    assert res.total == 1 and res.hechos == 1
    assert len(res.df) == 1
    assert not res.fallidos and not res.sin_datos and not res.cancelado


def test_descargar_mezcla_ok_sin_datos_y_fallo():
    cliente = _ClienteFalso([
        _df("2024-01-05", 1),               # enero: ok
        SinDatos("sin mediciones"),         # febrero: sin datos
        ScrapeError("boom"), ScrapeError("boom de nuevo"),   # marzo: falla y el reintento también falla
    ])
    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 1, 1), fin=date(2024, 3, 31),
                           pausa=0)
    assert res.total == 3 and res.hechos == 3
    assert res.sin_datos == ["febrero 2024"]
    assert len(res.fallidos) == 1 and res.fallidos[0][0] == "marzo 2024"
    assert res.fallidos[0][1] == "boom de nuevo"     # se reporta el error del reintento
    assert len(res.df) == 1                           # solo el mes que trajo datos


def test_descargar_falla_y_se_recupera_con_reintento():
    cliente = _ClienteFalso([ScrapeError("sesión caída"), _df("2024-05-10", 7)])
    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 5, 10), fin=date(2024, 5, 10),
                           pausa=0)
    assert not res.fallidos
    assert len(res.df) == 1 and res.df["Valor"].iloc[0] == 7


def test_descargar_se_puede_cancelar_entre_bloques():
    cliente = _ClienteFalso([_df("2024-01-05", 1), _df("2024-02-05", 2), _df("2024-03-05", 3)])
    llamados = []

    def cancelado():
        llamados.append(1)
        return len(llamados) > 1          # cancela antes de empezar el segundo bloque

    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 1, 1), fin=date(2024, 3, 31),
                           cancelado=cancelado, pausa=0)
    assert res.cancelado is True
    assert res.hechos == 1
    assert len(cliente.llamadas) == 1


def test_descargar_respeta_pausa():
    cliente = _ClienteFalso([_df("2024-05-10", 1)])
    estados = iter([True, False])         # pausado una vez, luego sigue
    fases = []
    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 5, 10), fin=date(2024, 5, 10),
                           pausado=lambda: next(estados, False),
                           on_bloque=lambda fase, *a: fases.append(fase), pausa=0)
    assert "pausa" in fases and "reanuda" in fases
    assert res.hechos == 1


class _JobFalso:
    """Simula jobs.Trabajo: el mes 1 ya está guardado (se salta); el mes 2 se pide y se registra."""

    def __init__(self):
        self.registrados = []

    def estado(self, i):
        return "ok" if i == 1 else "pend"

    def df(self, i):
        return _df("2024-01-15", 100)

    def registrar(self, i, estado, df=None, error=""):
        self.registrados.append((i, estado))


def test_descargar_salta_meses_ya_guardados_en_el_job():
    cliente = _ClienteFalso([_df("2024-02-10", 2)])
    job = _JobFalso()
    res = blocks.descargar(cliente, station=None, parametros=[], ini=date(2024, 1, 1), fin=date(2024, 2, 29),
                           job=job, pausa=0)
    assert len(cliente.llamadas) == 1                 # enero no se volvió a pedir
    assert job.registrados == [(2, "ok")]
    assert len(res.df) == 2                           # el de enero (guardado) + el de febrero (recién pedido)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
