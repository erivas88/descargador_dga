"""Pruebas de dl.catalog: listado local de estaciones y parámetros guardado en disco."""
import pytest

from dl.catalog import Catalog, formato_fecha
from dl.scraper import Parameter, Station


def _estaciones():
    return [Station("04810001-5", "04810001-5 ESTERO PUPIO", False), Station("05410002-3", "05410002-3 RIO MAIPO", True)]


def test_estaciones_none_si_no_hay_archivo(tmp_path):
    cat = Catalog(tmp_path / "catalogo.json")
    assert cat.estaciones() is None


def test_guardar_y_leer_estaciones_persiste_en_un_catalogo_nuevo(tmp_path):
    path = tmp_path / "catalogo.json"
    cat = Catalog(path)
    cat.guardar_estaciones(_estaciones())

    otro = Catalog(path)                 # simula reabrir la aplicación
    estaciones, fecha = otro.estaciones()
    assert [s.codigo for s in estaciones] == ["04810001-5", "05410002-3"]
    assert estaciones[1].es_dl is True
    assert fecha


def test_guardar_y_leer_parametros(tmp_path):
    cat = Catalog(tmp_path / "catalogo.json")
    assert cat.parametros("04810001-5") is None
    params = [Parameter("v1", "Nivel de Agua (m)")]
    cat.guardar_parametros("04810001-5", params)
    leidos, _fecha = cat.parametros("04810001-5")
    assert [p.etiqueta for p in leidos] == ["Nivel de Agua (m)"]
    assert cat.con_parametros() == {"04810001-5"}
    assert cat.n_parametros_guardados() == 1


def test_parametros_lista_vacia_se_distingue_de_no_guardado(tmp_path):
    """Una estación sin parámetros en el SNIA se guarda como lista vacía, no como 'nunca consultada'."""
    cat = Catalog(tmp_path / "catalogo.json")
    cat.guardar_parametros("X", [])
    assert cat.parametros("X") == ([], cat.parametros("X")[1])
    assert cat.parametros("Y") is None


def test_archivo_dañado_se_ignora_sin_lanzar(tmp_path):
    path = tmp_path / "catalogo.json"
    path.write_text("{ esto no es json valido", encoding="utf-8")
    cat = Catalog(path)
    assert cat.estaciones() is None
    # y se puede seguir usando con normalidad
    cat.guardar_estaciones(_estaciones())
    assert cat.estaciones() is not None


def test_version_distinta_se_ignora(tmp_path):
    path = tmp_path / "catalogo.json"
    path.write_text('{"version": 999, "estaciones": null, "parametros": {}}', encoding="utf-8")
    cat = Catalog(path)
    assert cat.estaciones() is None


def test_guardar_parametros_sin_volcar_no_escribe_a_disco(tmp_path):
    path = tmp_path / "catalogo.json"
    cat = Catalog(path)
    cat.guardar_parametros("X", [Parameter("v", "e")], volcar=False)
    assert not path.exists()
    cat.volcar()
    assert path.exists()
    assert Catalog(path).parametros("X") is not None


def test_formato_fecha():
    assert formato_fecha("2026-12-04T09:30:00") == "04/12/2026"


def test_formato_fecha_invalida():
    assert formato_fecha("no-es-fecha") == "fecha desconocida"
    assert formato_fecha(None) == "fecha desconocida"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
