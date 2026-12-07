"""Pruebas de dl.jobs: trabajos de descarga persistentes (creación, reanudación, cola)."""
from datetime import date

import pandas as pd
import pytest

from dl import config, jobs
from dl.scraper import Parameter, Station


@pytest.fixture(autouse=True)
def _jobs_dir_aislado(tmp_path, monkeypatch):
    """Cada prueba usa su propia carpeta de trabajos, nunca la real del usuario."""
    monkeypatch.setattr(config, "JOBS_DIR", tmp_path / "trabajos")


def _station():
    return Station("04810001-5", "04810001-5 ESTERO PUPIO", False)


def _parametros():
    return [Parameter("v1", "Nivel de Agua (m)")]


def _df(valor):
    return pd.DataFrame({"Fecha": pd.to_datetime(["2024-01-01"]), "Valor": [valor]})


def test_nuevo_crea_un_bloque_por_mes_y_queda_pendiente():
    t = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 3, 31),
                           "C:/salida", True, True)
    assert t.total == 3
    assert all(t.estado(i) == "pend" for i in range(1, 4))
    assert t.hechos == 0 and t.fallidos == 0
    assert [p.id for p in jobs.pendientes()] == [t.id]


def test_leer_reconstruye_el_mismo_trabajo():
    original = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 1, 31), "C:/s", True, False)
    leido = jobs.Trabajo.leer(original.dir)
    assert leido.id == original.id
    assert leido.station() == original.station()
    assert [p.value for p in leido.parametros()] == [p.value for p in original.parametros()]
    assert leido.ini() == date(2024, 1, 1) and leido.fin() == date(2024, 1, 31)


def test_registrar_ok_guarda_el_pickle_y_se_puede_leer():
    t = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 2, 29), "C:/s", True, True)
    t.registrar(1, "ok", _df(42))
    assert t.estado(1) == "ok"
    assert t.hechos == 1
    assert list(t.df(1)["Valor"]) == [42]
    # el estado persiste si se vuelve a leer desde disco
    assert jobs.Trabajo.leer(t.dir).estado(1) == "ok"


def test_registrar_vacio_y_fallo():
    t = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 2, 29), "C:/s", True, True)
    t.registrar(1, "vacio")
    t.registrar(2, "fallo", error="boom")
    assert t.estado(1) == "vacio" and t.estado(2) == "fallo"
    assert t.hechos == 1          # "vacio" cuenta como terminado, "fallo" no
    assert t.fallidos == 1


def test_parcial_junta_meses_ok_y_lista_los_que_faltan():
    t = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 3, 31), "C:/s", True, True)
    t.registrar(1, "ok", _df(1))
    t.registrar(2, "vacio")
    # el mes 3 queda "pend" (falta)
    df, hasta, faltan = t.parcial()
    assert len(df) == 1
    assert hasta == date(2024, 2, 29)         # el último mes cubierto (ok o vacío), no el pendiente
    assert faltan == ["marzo 2024"]


def test_eliminar_borra_la_carpeta():
    t = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 1, 31), "C:/s", True, True)
    assert t.dir.exists()
    t.eliminar()
    assert not t.dir.exists()


def test_pendientes_ignora_trabajos_dañados(tmp_path):
    jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 1, 31), "C:/s", True, True)
    (config.JOBS_DIR / "basura").mkdir(parents=True)
    (config.JOBS_DIR / "basura" / "trabajo.json").write_text("no es json", encoding="utf-8")
    pend = jobs.pendientes()
    assert len(pend) == 1


def test_mover_reordena_la_cola():
    a = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 1, 1), date(2024, 1, 31), "C:/s", True, True)
    b = jobs.Trabajo.nuevo(_station(), _parametros(), date(2024, 2, 1), date(2024, 2, 29), "C:/s", True, True)
    assert [t.id for t in jobs.pendientes()] == [a.id, b.id]
    jobs.mover(b.id, -1)             # sube b, que estaba segundo
    assert [t.id for t in jobs.pendientes()] == [b.id, a.id]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
