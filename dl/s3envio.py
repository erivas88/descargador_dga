"""Envío opcional de lo descargado al bucket de ingesta de S3 (el que alimenta la base de datos).

Cómo funciona el destino: al llegar un `.xlsx` al bucket, una Lambda lo lee e inserta cada valor en la base
(tabla `datos`, vía `sp_insert_dato`, que ignora filas ya existentes para ese sensor y fecha: reenviar un periodo
no duplica). Para eso el archivo debe tener el "formato histórico":

    estacion | fecha_hora | Nivel | Caudal | Temperatura | Conductividad | pH

* `estacion` debe ser IDÉNTICA a `estaciones.nombre` en la base (ej. "DGA-01", "Rio Cuncumen"), no el nombre que
  usa el SNIA. Si no coincide, la Lambda descarta los valores en silencio: por eso el nombre se pide y se guarda.
* Solo esas variables se guardan en la base; el resto (precipitación, oxígeno, Temp. Sonda...) no se envía.

Este módulo no usa tkinter: la interfaz solo lo invoca.
"""
import json
import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import config

log = logging.getLogger("dl.s3")

BUCKET_DEFECTO = "gp-public-uploads"
REGION_DEFECTO = "us-east-1"
CARPETA_COPIAS = "enviados_s3"          # dentro de la carpeta de descargas: copia de lo que se envió
MAX_EN_VUELO = 2                        # archivos a la vez esperando a la Lambda (cuida las conexiones a la base)
ESPERA_MAX_S = 300                      # tiempo máximo esperando que la Lambda procese un archivo
SONDEO_S = 4

# Estaciones ya cargadas en la base (tabla estaciones): código SNIA -> nombre. Se pueden editar en la configuración.
NOMBRES_BASE = {
    "04810001-5": "DGA-01",
    "04810005-8": "DGA-02",
    "04810006-6": "DGA-03",
    "04704001-9": "Rio Cuncumen",
    "04711001-7": "Rio Choapa en Salamanca",
    "04703002-1": "Rio Choapa en Cuncumen",
    "04716004-9": "Rio Choapa en Puente Negro",
}


class EnvioError(RuntimeError):
    """No se pudo enviar (falta configuración, red, permisos...). Lo descargado en el equipo no se ve afectado."""


# --------------------------------------------------------------------- configuración
@dataclass
class ConfigS3:
    access_key: str = ""
    secret_key: str = ""
    region: str = REGION_DEFECTO
    bucket: str = BUCKET_DEFECTO
    activo: bool = False                # casilla «Enviar a S3» recordada entre sesiones

    @property
    def completa(self):
        return bool(self.access_key and self.secret_key and self.region and self.bucket)


def _leer_json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _escribir_json(ruta, datos):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def cargar_config():
    d = _leer_json(config.S3_FILE)
    return ConfigS3(
        access_key=str(d.get("access_key", "")).strip(), secret_key=str(d.get("secret_key", "")).strip(),
        region=str(d.get("region") or REGION_DEFECTO).strip(), bucket=str(d.get("bucket") or BUCKET_DEFECTO).strip(),
        activo=bool(d.get("activo", False)))


def guardar_config(cfg):
    _escribir_json(config.S3_FILE, {"access_key": cfg.access_key.strip(), "secret_key": cfg.secret_key.strip(),
                                    "region": cfg.region.strip(), "bucket": cfg.bucket.strip(), "activo": cfg.activo})


def importar_de_dga_snia():
    """Toma las claves AWS de la aplicación de escritorio DGA-SNIA (%APPDATA%\\DGA-SNIA\\.env), si existe.
    Devuelve (access_key, secret_key, region) o None. No se muestra ni se registra su contenido."""
    ruta = Path(os.environ.get("APPDATA") or Path.home()) / "DGA-SNIA" / ".env"
    try:
        lineas = ruta.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    v = {}
    for ln in lineas:
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, _, val = ln.partition("=")
            v[k.strip()] = val.strip().strip('"').strip("'")
    if not (v.get("AWS_ACCESS_KEY_ID") and v.get("AWS_SECRET_ACCESS_KEY")):
        return None
    return v["AWS_ACCESS_KEY_ID"], v["AWS_SECRET_ACCESS_KEY"], v.get("AWS_DEFAULT_REGION") or REGION_DEFECTO


# --------------------------------------------------------------------- nombres en la base
def cargar_nombres():
    """código SNIA -> nombre en la base. Los guardados por el usuario mandan sobre los de fábrica."""
    return {**NOMBRES_BASE, **{str(k): str(v) for k, v in _leer_json(config.NOMBRES_BD_FILE).items()}}


def guardar_nombre(codigo, nombre):
    d = _leer_json(config.NOMBRES_BD_FILE)
    d[codigo] = nombre.strip()
    _escribir_json(config.NOMBRES_BD_FILE, d)


def quitar_nombre(codigo):
    d = _leer_json(config.NOMBRES_BD_FILE)
    if d.pop(codigo, None) is not None:
        _escribir_json(config.NOMBRES_BD_FILE, d)


# --------------------------------------------------------------------- formato de la base
def _sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn")


def columna_bd(titulo):
    """Nombre de la columna en el formato histórico para un encabezado del SNIA, o None si no se guarda en la base."""
    t = _sin_acentos(titulo)
    if "fecha" in t:
        return "fecha_hora"
    if "sonda" in t:
        return None
    if "nivel" in t:
        return "Nivel"
    if "caudal" in t:
        return "Caudal"
    if "conductividad" in t:
        return "Conductividad"
    if re.search(r"\bph\b", t):            # el SNIA antepone el nombre de la estación: "RIO CHOAPA E PH (ph)"
        return "pH"
    if "temp" in t and "agua" in t:
        return "Temperatura"
    return None


def se_guarda_en_bd(parametros):
    """Etiquetas (de los parámetros elegidos) que sí llegan a la base."""
    return [p for p in parametros if columna_bd(getattr(p, "etiqueta", p)) not in (None, "fecha_hora")]


def _numerico(serie):
    if not pd.api.types.is_numeric_dtype(serie):         # texto (puede traer coma decimal)
        serie = serie.astype(str).str.replace(",", ".", regex=False)
    return pd.to_numeric(serie, errors="coerce")


def a_formato_bd(df, nombre_bd):
    """Tabla del SNIA -> formato histórico. Devuelve None si no queda ninguna variable que se guarde en la base."""
    fecha = next((c for c in df.columns if columna_bd(c) == "fecha_hora"), None)
    if fecha is None:
        raise EnvioError("La tabla descargada no tiene columna de fecha.")
    f = df[fecha]
    if not pd.api.types.is_datetime64_any_dtype(f):
        f = pd.to_datetime(f, dayfirst=True, errors="coerce")
    out = pd.DataFrame({"fecha": f})
    for c in df.columns:
        nombre = columna_bd(c)
        if nombre not in (None, "fecha_hora") and nombre not in out.columns:
            out[nombre] = _numerico(df[c])
    valores = [c for c in out.columns if c != "fecha"]
    if not valores:
        return None
    out = out.dropna(subset=["fecha"]).dropna(subset=valores, how="all").sort_values("fecha", ignore_index=True)
    orden = [c for c in ("Nivel", "Caudal", "Temperatura", "Conductividad", "pH") if c in out.columns]
    return out[["fecha"] + orden]


def trozos_mensuales(df):
    """[(AAAA-MM, tabla)]: un archivo por mes para que la Lambda procese archivos pequeños (límite de 15 min)."""
    return [(str(p), g) for p, g in df.groupby(df["fecha"].dt.to_period("M"), sort=True)]


def _seguro(texto):
    return re.sub(r'[\\/:*?"<>|]+', "-", texto).strip()


def preparar_archivos(df, nombre_bd, carpeta, ahora=None):
    """Escribe en <carpeta>/enviados_s3/ un `resultado_<nombre>_<AAAA-MM>_<fecha>.xlsx` por mes. Devuelve las rutas.
    Quedan guardados en el equipo aunque luego no se envíen. Lanza EnvioError si no hay nada que enviar."""
    nombre_bd = (nombre_bd or "").strip()
    if not nombre_bd:
        raise EnvioError("Falta el nombre de la estación en la base de datos.")
    formato = a_formato_bd(df, nombre_bd)
    if formato is None or formato.empty:
        raise EnvioError("Ningún parámetro descargado se guarda en la base (solo nivel, temperatura del agua, "
                         "caudal, conductividad y pH).")
    destino = Path(carpeta) / CARPETA_COPIAS
    destino.mkdir(parents=True, exist_ok=True)
    marca = (ahora or datetime.now()).strftime("%Y-%m-%d_%H-%M")
    rutas = []
    for mes, parte in trozos_mensuales(formato):
        salida = parte.copy()
        salida.insert(0, "estacion", nombre_bd)
        salida.insert(1, "fecha_hora", salida.pop("fecha").dt.strftime("%d/%m/%Y %H:%M"))
        ruta = destino / f"resultado_{_seguro(nombre_bd)}_{mes}_{marca}.xlsx"
        salida.to_excel(ruta, index=False)
        rutas.append(ruta)
    return rutas


# --------------------------------------------------------------------- AWS
def _cliente(cfg):
    if not cfg.completa:
        raise EnvioError("Falta configurar el envío a S3 (claves, región y bucket).")
    try:
        import boto3
        from botocore.config import Config
    except ImportError as e:                                    # pragma: no cover
        raise EnvioError("Falta el componente boto3 para enviar a S3.") from e
    return boto3.client("s3", aws_access_key_id=cfg.access_key, aws_secret_access_key=cfg.secret_key,
                        region_name=cfg.region,
                        config=Config(retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=15,
                                      read_timeout=60))


def probar(cfg):
    """Comprueba las claves. Devuelve un texto para mostrar al usuario; lanza EnvioError si no sirven."""
    if not cfg.completa:
        raise EnvioError("Completa las claves, la región y el bucket.")
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
    try:
        ses = boto3.client("sts", aws_access_key_id=cfg.access_key, aws_secret_access_key=cfg.secret_key,
                           region_name=cfg.region)
        quien = ses.get_caller_identity()["Arn"].split(":")[-1]
    except (BotoCoreError, ClientError) as e:
        raise EnvioError(f"Las claves no son válidas o no hay conexión: {_resumen_error(e)}") from e
    extra = ""
    try:
        _cliente(cfg).head_bucket(Bucket=cfg.bucket)
    except ClientError as e:
        codigo = str(e.response.get("Error", {}).get("Code", ""))
        if codigo in ("403", "AccessDenied"):
            extra = " No se pudo verificar el bucket (sin permiso de lectura); el envío puede funcionar igual."
        elif codigo in ("404", "NoSuchBucket"):
            raise EnvioError(f"Las claves sirven ({quien}), pero el bucket «{cfg.bucket}» no existe.") from e
        else:
            raise EnvioError(f"Las claves sirven ({quien}), pero el bucket falló: {_resumen_error(e)}") from e
    except BotoCoreError as e:
        raise EnvioError(f"No hay conexión con AWS: {_resumen_error(e)}") from e
    return f"Conexión correcta como {quien}." + extra


def _resumen_error(e):
    return str(e).replace("\n", " ")[:200]


@dataclass
class ResultadoEnvio:
    copias: list = field(default_factory=list)          # archivos guardados en el equipo (enviados_s3)
    procesados: list = field(default_factory=list)      # la Lambda ya los tomó (desaparecieron del bucket)
    pendientes: list = field(default_factory=list)      # siguen en el bucket tras la espera
    sin_verificar: list = field(default_factory=list)   # subidos, pero sin permiso para comprobarlo
    detenido: bool = False

    @property
    def subidos(self):
        return len(self.procesados) + len(self.pendientes) + len(self.sin_verificar)


def _existe(cli, bucket, key):
    """True si el objeto sigue en el bucket, False si ya no está, None si no hay permiso para saberlo."""
    from botocore.exceptions import ClientError
    try:
        cli.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as e:
        codigo = str(e.response.get("Error", {}).get("Code", ""))
        if codigo in ("404", "NoSuchKey", "NotFound"):
            return False
        if codigo in ("403", "AccessDenied"):
            return None
        raise


def enviar_archivos(rutas, cfg, on_estado=None, cancelado=None, verificar=True, cliente=None,
                    espera_max=ESPERA_MAX_S, sondeo=SONDEO_S, en_vuelo=MAX_EN_VUELO):
    """Sube los archivos de a pocos y espera a que la Lambda los procese (el archivo desaparece del bucket).

    on_estado(texto): avance para mostrar. cancelado(): True detiene el envío (lo ya subido sigue su curso).
    """
    cli = cliente or _cliente(cfg)
    res = ResultadoEnvio(copias=list(rutas))
    por_subir = list(rutas)
    activos = {}                                        # key -> instante de subida
    total = len(rutas)

    def avisar():
        if on_estado:
            hechos = len(res.procesados) + len(res.pendientes) + len(res.sin_verificar)
            on_estado(f"Enviando a S3: {hechos} de {total} archivos procesados")

    try:
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:                                  # pragma: no cover
        BotoCoreError = ClientError = Exception
    while por_subir or activos:
        if cancelado and cancelado():
            res.detenido = True
            break
        if por_subir and len(activos) < en_vuelo:
            ruta = por_subir.pop(0)
            try:
                cli.upload_file(str(ruta), cfg.bucket, ruta.name)
            except (BotoCoreError, ClientError) as e:
                raise EnvioError(f"No se pudo subir {ruta.name}: {_resumen_error(e)}") from e
            log.info("Subido a S3: %s", ruta.name)
            if not verificar:
                res.sin_verificar.append(ruta.name)
            else:
                activos[ruta.name] = time.time()
            avisar()
            continue
        for key in list(activos):
            try:
                sigue = _existe(cli, cfg.bucket, key)
            except (BotoCoreError, ClientError):
                sigue = None
            if sigue is None:
                res.sin_verificar.append(key)
                del activos[key]
            elif sigue is False:
                res.procesados.append(key)
                del activos[key]
            elif time.time() - activos[key] > espera_max:
                res.pendientes.append(key)
                del activos[key]
        avisar()
        if activos and not (por_subir and len(activos) < en_vuelo):
            time.sleep(sondeo)
    return res


def enviar_df(df, nombre_bd, carpeta, cfg=None, on_estado=None, cancelado=None, verificar=True, cliente=None,
              **kw):
    """Prepara los archivos en formato de la base (copia en <carpeta>/enviados_s3) y los envía."""
    cfg = cfg or cargar_config()
    if cliente is None and not cfg.completa:
        raise EnvioError("Falta configurar el envío a S3 (botón «Configurar S3»).")
    rutas = preparar_archivos(df, nombre_bd, carpeta)
    res = enviar_archivos(rutas, cfg, on_estado=on_estado, cancelado=cancelado, verificar=verificar,
                          cliente=cliente, **kw)
    return res


def resumen(res):
    """(nivel, texto) para el registro de la interfaz."""
    n = len(res.copias)
    if res.detenido:
        return "WARNING", (f"Envío a S3 detenido: {res.subidos} de {n} archivos subidos. "
                           "Pueden estar procesándose; reenviar el periodo no duplica datos.")
    partes = []
    if res.procesados:
        partes.append(f"{len(res.procesados)} procesados por la base de datos")
    if res.sin_verificar:
        partes.append(f"{len(res.sin_verificar)} subidos (sin permiso para comprobar si se procesaron)")
    if res.pendientes:
        partes.append(f"{len(res.pendientes)} siguen en el bucket tras {ESPERA_MAX_S // 60} min "
                      "(aún procesándose o con error: revísalos más tarde)")
    texto = f"S3: {n} archivo{'s' if n != 1 else ''} enviado{'s' if n != 1 else ''}: " + "; ".join(partes) + "."
    return ("WARNING" if res.pendientes else "OK"), texto
