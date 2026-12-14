"""Pruebas del envío a S3: formato que espera la base, archivos mensuales y espera del procesamiento (sin red)."""
import pandas as pd
import pytest

from dl import config, s3envio
from dl.s3envio import ConfigS3, EnvioError


def _tabla(desde="2026-11-29 00:00", periodos=200, freq="30min"):
    f = pd.date_range(desde, periods=periodos, freq=freq)
    return pd.DataFrame({
        "Nro.": range(1, periodos + 1),
        "Fecha-Hora de Medicion": f,
        "Nivel de Agua (m)": [0.6 + i / 1000 for i in range(periodos)],
        "Temp.del Agua (ºC)": [13.5] * periodos,
        "Caudal (m3/seg)": [4.0] * periodos,
        "Conductividad especif.25° (us/cm)": [283.0] * periodos,
        "Temp. Sonda (ºC)": [14.0] * periodos,
        "Pptación Acum. (mm)": [0.0] * periodos,
    })


CFG = ConfigS3(access_key="AK", secret_key="SK", region="us-east-1", bucket="b")


# -- formato -----------------------------------------------------------------
@pytest.mark.parametrize("titulo,esperado", [
    ("Fecha-Hora de Medicion", "fecha_hora"),
    ("Nivel de Agua (m)", "Nivel"),
    ("Caudal (m3/seg)", "Caudal"),
    ("Conductividad especif.25° (us/cm)", "Conductividad"),
    ("PH (ph)", "pH"),
    ("RIO CHOAPA E PH (ph)", "pH"),      # con el prefijo de estación que pone el SNIA
    ("RIO CHOAPA E Nivel de Agua (m)", "Nivel"),
    ("RIO CHOAPA E Temp.del Agua (ºC)", "Temperatura"),
    ("RIO CHOAPA E Temp. Sonda (ºC)", None),
    ("RIO CHOAPA E Oxígeno Disuelto 2 (ppm)", None),
    ("Temp.del Agua (ºC)", "Temperatura"),
    ("Temp. Sonda (ºC)", None),          # la base no la usa
    ("Pptación Acum. (mm)", None),
    ("Oxígeno Disuelto 2 (ppm)", None),
    ("Turbiedad (NTU)", None),
])
def test_columna_bd(titulo, esperado):
    assert s3envio.columna_bd(titulo) == esperado


def test_formato_bd_solo_variables_de_la_base():
    out = s3envio.a_formato_bd(_tabla(), "DGA-01")
    assert list(out.columns) == ["fecha", "Nivel", "Caudal", "Temperatura", "Conductividad"]
    assert len(out) == 200


def test_formato_bd_sin_variables_utiles_devuelve_none():
    df = _tabla()[["Fecha-Hora de Medicion", "Temp. Sonda (ºC)", "Pptación Acum. (mm)"]]
    assert s3envio.a_formato_bd(df, "DGA-01") is None


def test_formato_bd_numeros_con_coma_y_filas_vacias():
    df = pd.DataFrame({"Fecha-Hora de Medicion": ["01/12/2026 00:00", "01/12/2026 00:30", "01/12/2026 01:00"],
                       "Nivel de Agua (m)": ["0,64", "", "0,66"]})
    out = s3envio.a_formato_bd(df, "X")
    assert out["Nivel"].tolist() == [0.64, 0.66]          # la fila sin valor no se envía
    assert out["fecha"].iloc[0] == pd.Timestamp("2026-12-01 00:00")


def test_se_guarda_en_bd():
    class P:
        def __init__(self, e):
            self.etiqueta = e
    ps = [P("Nivel de Agua (m)"), P("Temp. Sonda (ºC)"), P("Caudal (m3/seg)"), P("Pptación Acum. (mm)")]
    assert [p.etiqueta for p in s3envio.se_guarda_en_bd(ps)] == ["Nivel de Agua (m)", "Caudal (m3/seg)"]


# -- archivos ----------------------------------------------------------------
def test_archivos_por_mes_con_el_formato_de_la_base(tmp_path):
    rutas = s3envio.preparar_archivos(_tabla(), "Rio Cuncumen", tmp_path)      # 29-nov a 3-dic: dos meses
    assert [r.parent.name for r in rutas] == ["enviados_s3", "enviados_s3"]
    assert [r.name.split("_")[2] for r in rutas] == ["2026-11", "2026-12"]
    assert all(r.name.startswith("resultado_Rio Cuncumen_") and r.suffix == ".xlsx" for r in rutas)
    nov = pd.read_excel(rutas[0])
    assert list(nov.columns) == ["estacion", "fecha_hora", "Nivel", "Caudal", "Temperatura", "Conductividad"]
    assert set(nov["estacion"]) == {"Rio Cuncumen"}
    assert nov["fecha_hora"].iloc[0] == "29/11/2026 00:00"                       # texto dd/mm/aaaa, como lee la Lambda
    assert sum(len(pd.read_excel(r)) for r in rutas) == 200


def test_sin_nombre_o_sin_variables_no_prepara(tmp_path):
    with pytest.raises(EnvioError, match="nombre"):
        s3envio.preparar_archivos(_tabla(), "  ", tmp_path)
    solo_sonda = _tabla()[["Fecha-Hora de Medicion", "Temp. Sonda (ºC)"]]
    with pytest.raises(EnvioError, match="Ningún parámetro"):
        s3envio.preparar_archivos(solo_sonda, "DGA-01", tmp_path)


def test_nombre_con_caracteres_invalidos_en_el_archivo(tmp_path):
    rutas = s3envio.preparar_archivos(_tabla(periodos=4), "Rio/Raro:1", tmp_path)
    assert "/" not in rutas[0].name and ":" not in rutas[0].name
    assert set(pd.read_excel(rutas[0])["estacion"]) == {"Rio/Raro:1"}            # la columna conserva el nombre real


# -- envío -------------------------------------------------------------------
class FakeS3:
    """Cliente S3 mínimo: tras `procesa_tras` consultas del objeto, la «Lambda» lo mueve (desaparece)."""

    def __init__(self, procesa_tras=1, permiso=True, nunca=()):
        self.subidos, self.consultas = [], {}
        self.procesa_tras, self.permiso, self.nunca = procesa_tras, permiso, set(nunca)

    def upload_file(self, ruta, bucket, key):
        self.subidos.append((bucket, key))

    def head_object(self, Bucket, Key):
        from botocore.exceptions import ClientError
        if not self.permiso:
            raise ClientError({"Error": {"Code": "403"}}, "HeadObject")
        n = self.consultas[Key] = self.consultas.get(Key, 0) + 1
        if Key in self.nunca or n <= self.procesa_tras:
            return {}
        raise ClientError({"Error": {"Code": "404"}}, "HeadObject")


def _archivos(tmp_path, n=3):
    rutas = []
    for i in range(n):
        r = tmp_path / f"resultado_X_{i}.xlsx"
        r.write_bytes(b"x")
        rutas.append(r)
    return rutas


def test_envio_espera_a_que_la_lambda_procese(tmp_path):
    cli = FakeS3(procesa_tras=2)
    res = s3envio.enviar_archivos(_archivos(tmp_path), CFG, cliente=cli, sondeo=0)
    assert [k for _b, k in cli.subidos] == ["resultado_X_0.xlsx", "resultado_X_1.xlsx", "resultado_X_2.xlsx"]
    assert len(res.procesados) == 3 and not res.pendientes and not res.sin_verificar
    assert s3envio.resumen(res)[0] == "OK"


def test_envio_limita_los_archivos_en_vuelo(tmp_path):
    en_vuelo, maximo = set(), [0]

    class Contador(FakeS3):
        def upload_file(self, ruta, bucket, key):
            super().upload_file(ruta, bucket, key)
            en_vuelo.add(key)
            maximo[0] = max(maximo[0], len(en_vuelo))

        def head_object(self, Bucket, Key):
            try:
                return super().head_object(Bucket, Key)
            finally:
                if self.consultas.get(Key, 0) > self.procesa_tras:
                    en_vuelo.discard(Key)
    s3envio.enviar_archivos(_archivos(tmp_path, 6), CFG, cliente=Contador(procesa_tras=1), sondeo=0, en_vuelo=2)
    assert maximo[0] <= 2


def test_archivo_que_no_se_procesa_queda_pendiente(tmp_path):
    cli = FakeS3(nunca={"resultado_X_1.xlsx"})
    res = s3envio.enviar_archivos(_archivos(tmp_path), CFG, cliente=cli, sondeo=0, espera_max=0)
    assert res.pendientes == ["resultado_X_1.xlsx"] and len(res.procesados) == 2
    assert s3envio.resumen(res)[0] == "WARNING"


def test_sin_permiso_de_lectura_no_se_puede_verificar(tmp_path):
    res = s3envio.enviar_archivos(_archivos(tmp_path), CFG, cliente=FakeS3(permiso=False), sondeo=0)
    assert len(res.sin_verificar) == 3 and not res.procesados


def test_cancelar_detiene_el_envio(tmp_path):
    cli = FakeS3()
    llamadas = [0]

    def cancelado():
        llamadas[0] += 1
        return llamadas[0] > 2
    res = s3envio.enviar_archivos(_archivos(tmp_path, 6), CFG, cliente=cli, sondeo=0, cancelado=cancelado)
    assert res.detenido and len(cli.subidos) < 6


def test_error_de_subida_se_informa(tmp_path):
    from botocore.exceptions import ClientError

    class Malo(FakeS3):
        def upload_file(self, *a):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "PutObject")
    with pytest.raises(EnvioError, match="No se pudo subir"):
        s3envio.enviar_archivos(_archivos(tmp_path), CFG, cliente=Malo(), sondeo=0)


def test_enviar_df_deja_copia_local_y_envia(tmp_path):
    cli = FakeS3()
    res = s3envio.enviar_df(_tabla(), "DGA-01", tmp_path, cfg=CFG, cliente=cli, sondeo=0)
    assert len(res.copias) == 2 and all(r.exists() for r in res.copias)
    assert len(cli.subidos) == 2 and {b for b, _ in cli.subidos} == {"b"}


def test_sin_configuracion_no_envia(tmp_path):
    with pytest.raises(EnvioError, match="configurar"):
        s3envio.enviar_df(_tabla(), "DGA-01", tmp_path, cfg=ConfigS3())


# -- configuración guardada ----------------------------------------------------
def test_config_y_nombres_se_guardan(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "S3_FILE", tmp_path / "s3.json")
    monkeypatch.setattr(config, "NOMBRES_BD_FILE", tmp_path / "nombres.json")
    assert not s3envio.cargar_config().completa
    s3envio.guardar_config(ConfigS3("AK", "SK", "us-east-1", "b", True))
    c = s3envio.cargar_config()
    assert c.completa and c.activo and c.bucket == "b"

    assert s3envio.cargar_nombres()["04810001-5"] == "DGA-01"                  # de fábrica
    s3envio.guardar_nombre("04704001-9", "Otro Nombre")
    s3envio.guardar_nombre("99999999-9", "DGA-09")
    n = s3envio.cargar_nombres()
    assert n["04704001-9"] == "Otro Nombre" and n["99999999-9"] == "DGA-09"    # lo del usuario manda
    s3envio.quitar_nombre("04704001-9")
    assert s3envio.cargar_nombres()["04704001-9"] == "Rio Cuncumen"
