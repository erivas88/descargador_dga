"""Pruebas de dl.ubicacion: solo la lógica sin red (proyección de teselas). buscar_coordenadas() y
mapa_estatico() requieren internet y no se prueban aquí."""
import pytest

from dl.ubicacion import Coordenada, deg2tile, tile2deg


def test_deg2tile_origen_en_zoom_0():
    x, y = deg2tile(0.0, 0.0, 0)
    assert x == pytest.approx(0.5)
    assert y == pytest.approx(0.5)


def test_deg2tile_crece_con_el_zoom():
    x0, y0 = deg2tile(-33.45, -70.65, 10)   # Santiago
    x1, y1 = deg2tile(-33.45, -70.65, 11)
    assert x1 == pytest.approx(x0 * 2, abs=0.01)
    assert y1 == pytest.approx(y0 * 2, abs=0.01)


def test_deg2tile_longitud_oeste_da_tesela_menor_que_el_centro():
    n = 2 ** 10
    x, _ = deg2tile(-33.45, -70.65, 10)
    assert 0 < x < n / 2          # Chile está al oeste del meridiano de Greenwich


def test_tile2deg_es_la_inversa_de_deg2tile():
    lat0, lon0 = -31.95113111, -71.07511925
    for zoom in (3, 10, 15):
        x, y = deg2tile(lat0, lon0, zoom)
        lat1, lon1 = tile2deg(x, y, zoom)
        assert lat1 == pytest.approx(lat0, abs=1e-6)
        assert lon1 == pytest.approx(lon0, abs=1e-6)


def test_coordenada_es_inmutable():
    c = Coordenada(lat=-31.95, lon=-71.07, utm_este=303871, utm_norte=6463101, huso=19,
                  datum="WGS 1984", altitud=570, region="Región de Coquimbo")
    with pytest.raises(AttributeError):
        c.lat = 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
