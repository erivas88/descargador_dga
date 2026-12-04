"""Cliente HTTP del SNIA/DGASAT (sin navegador).

Flujo (el mismo del formulario web):
  1. GET  dgasat_param.jsp          -> cookie de sesión + lista de TODAS las estaciones
  2. POST dgasat_param_1.jsp        -> parámetros (checkboxes) de la estación elegida
  3. POST dgasat_param_tablas.jsp   -> tabla con los datos (máx. 6 parámetros por consulta)
"""
import io
import logging
import re
import time
from dataclasses import dataclass
from functools import reduce
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup
from curl_cffi.requests import Session

from . import config

log = logging.getLogger("dl.scraper")


class ScrapeError(RuntimeError):
    """Algo falló al interactuar con el SNIA."""


class SinDatos(ScrapeError):
    """El SNIA respondió bien, pero no hay mediciones en ese periodo (no es un error de conexión)."""


@dataclass(frozen=True)
class Station:
    codigo: str          # ej. 04810001-5
    texto: str           # ej. "04810001-5 ESTERO PUPIO"
    es_dl: bool = False  # estación NO satelital: datos con rezago de 2 a 3 meses

    def __str__(self):
        return self.texto


@dataclass(frozen=True)
class Parameter:
    value: str           # valor del checkbox (ej. 04810001-5_1_Nivel de Agua (m))
    etiqueta: str        # texto mostrado (ej. "Nivel de Agua (m)")

    def __str__(self):
        return self.etiqueta


def _decode(content):
    """El sitio declara windows-1252 pero algunas páginas llegan en UTF-8."""
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("windows-1252", errors="replace")


class SniaClient:
    def __init__(self):
        self.session = Session(impersonate="chrome")
        self._listo = False          # ya se abrió la página inicial (cookie de sesión)
        self._abierta = None         # código de la estación abierta en la sesión del servidor

    def renovar_sesion(self):
        """Descarta la sesión actual: la próxima consulta vuelve a abrir la página y la estación."""
        try:
            self.session.cookies.clear()
        except Exception:  # noqa: BLE001
            pass
        self._listo, self._abierta = False, None

    def close(self):
        try:
            self.session.close()
        except Exception:  # noqa: BLE001
            pass

    # -- HTTP con reintentos ------------------------------------------------
    def _request(self, method, url, data=None, timeout=None, allow_redirects=True):
        timeout = timeout or config.PAGE_TIMEOUT_S
        ultimo = None
        for intento in range(1, config.HTTP_RETRIES + 1):
            try:
                r = self.session.request(method, url, data=data, timeout=timeout, allow_redirects=allow_redirects)
                if r.status_code >= 500 or r.status_code == 429:
                    raise ScrapeError(f"El SNIA respondió HTTP {r.status_code}.")
                if r.status_code >= 400:
                    raise ScrapeError(f"El SNIA respondió HTTP {r.status_code} en {url}.")
                return r
            except ScrapeError as e:
                ultimo = e
                if "HTTP 4" in str(e) and "429" not in str(e):
                    raise
            except Exception as e:  # noqa: BLE001 - timeouts, cortes de red
                ultimo = ScrapeError(f"No se pudo conectar con el SNIA ({type(e).__name__}: {e}).")
            if intento < config.HTTP_RETRIES:
                espera = 3 * intento
                log.warning("%s Reintento %d/%d en %d s...", ultimo, intento, config.HTTP_RETRIES - 1, espera)
                time.sleep(espera)
        raise ultimo

    # -- 1) estaciones ------------------------------------------------------
    def list_stations(self):
        """Todas las estaciones que ofrece el SNIA (renueva también la sesión)."""
        r = self._request("GET", config.PAGE_URL)
        self._listo, self._abierta = True, None
        soup = BeautifulSoup(_decode(r.content), "html.parser")
        sel = soup.find("select", {"name": "estacion1"})
        if sel is None:
            raise ScrapeError("La página del SNIA no mostró la lista de estaciones.")
        out = []
        for o in sel.find_all("option"):
            codigo = o.get("value", "").strip()
            if not codigo or codigo == "-1":          # "- Seleccione Estación 1 -"
                continue
            texto = re.sub(r"\s+", " ", o.get_text(" ", strip=True))
            out.append(Station(codigo, texto, "(DL)" in texto))
        if not out:
            raise ScrapeError("El SNIA no devolvió estaciones.")
        log.info("Estaciones disponibles en el SNIA: %d", len(out))
        return out

    # -- 2) parámetros de una estación --------------------------------------
    def _form(self, station, extra=None):
        base = {
            "estacion1": station.codigo, "estacion2": "-1", "estacion3": "-1",
            "param": "1", "tipo": "ANO", "UserID": "nobody",
            "EsDL1": "1" if station.es_dl else "0", "EsDL2": "0", "EsDL3": "0",
            "tiporep": "I", "period": "rango", "hora_fin": "0",
        }
        base.update(extra or {})
        return base

    def list_parameters(self, station):
        """Parámetros disponibles de la estación (dependen de la estación elegida)."""
        out = self._abrir_estacion(station)
        if not out:
            raise ScrapeError(f"La estación {station.codigo} no muestra parámetros en el SNIA.")
        return out

    def _abrir_estacion(self, station):
        """Pide al SNIA los parámetros de la estación. El SNIA cierra la sesión tras unos minutos sin uso y, en
        ese caso, responde una página sin parámetros (igual que si la estación no tuviera): se renueva la sesión
        y se reintenta una vez antes de darla por vacía."""
        for intento in (1, 2):
            if not self._listo or intento == 2:
                log.info("Renovando la sesión con el SNIA...")
                self._request("GET", config.PAGE_URL)
                self._listo = True
            r = self._request("POST", config.BASE_URL + "dgasat_param_1.jsp",
                              data=self._form(station, {"accion": "refresca"}))
            self._abierta = station.codigo
            out = self._leer_parametros(r.content)
            if out:
                return out
        return []

    @staticmethod
    def _leer_parametros(content):
        soup = BeautifulSoup(_decode(content), "html.parser")
        out = []
        for cb in soup.find_all("input", {"name": "parametros", "type": "checkbox"}):
            valor = cb.get("value", "")
            etiqueta = (cb.parent.get_text(" ", strip=True) if cb.parent else "") or valor
            out.append(Parameter(valor, re.sub(r"\s+", " ", etiqueta)))
        return out

    # -- 3) datos -----------------------------------------------------------
    def _preparar(self, station):
        """El SNIA exige una sesión con la estación 'abierta' antes de entregar datos (si no, HTTP 500).
        Con el listado guardado en el equipo no se pasó por esos pasos, así que se hacen aquí.
        Devuelve los parámetros vigentes de la estación (los mismos que muestra la página)."""
        return self._abrir_estacion(station)

    def fetch_table(self, station, parameters, fecha_inicio, fecha_fin, on_query=None, on_parametros=None):
        """Descarga la tabla de los parámetros elegidos (en tandas de 6). Fechas en dd/mm/aaaa.

        `on_parametros(lista)` recibe los parámetros vigentes de la estación (para mantener el catálogo al día)."""
        if not parameters:
            raise ScrapeError("No hay parámetros elegidos.")
        frescos = self._preparar(station)
        if frescos:
            if on_parametros:
                on_parametros(frescos)
            vigentes = {p.value for p in frescos}
            faltan = [p for p in parameters if p.value not in vigentes]
            if faltan:
                log.warning("Ya no existen en el SNIA: %s", ", ".join(p.etiqueta for p in faltan))
                parameters = [p for p in parameters if p.value in vigentes]
                if not parameters:
                    raise ScrapeError("Los parámetros elegidos ya no existen en esa estación. "
                                      "Vuelve a elegirla para ver la lista actual.")
        url = config.BASE_URL + "dgasat_param_tablas.jsp"
        valores = [p.value for p in parameters]
        n_max = config.MAX_PARAMS_PER_QUERY
        tandas = [valores[i:i + n_max] for i in range(0, len(valores), n_max)]
        frames = []
        for n, tanda in enumerate(tandas, start=1):
            if on_query:
                on_query(n, len(tandas))
            form = self._form(station, {"accion": "refresca", "fechaInicioTabla": fecha_inicio,
                                        "fechaFinTabla": fecha_fin, "fechaFinGrafico": fecha_fin})
            data = list(form.items()) + [("parametros", v) for v in tanda]
            frames.append(self._fetch_all_rows(url, data))
        if len(frames) == 1:
            return frames[0]
        fecha = next(c for c in frames[0].columns if "fecha" in str(c).lower())
        frames = [f.drop(columns=[c for c in f.columns if str(c).strip().lower().startswith("nro")]) for f in frames]
        return reduce(lambda a, b: a.merge(b, on=fecha, how="outer"), frames).sort_values(fecha, ignore_index=True)

    def _fetch_all_rows(self, url, data):
        """La tabla viene paginada (48 filas); `pag=0` entrega todas. Si falla, se recorre página por página."""
        timeout = config.DOWNLOAD_TIMEOUT_S
        r = self._request("POST", url, data=data, timeout=timeout, allow_redirects=False)
        loc = r.headers.get("location")
        if not loc:
            return self._parse_table(_decode(r.content))
        page_url = urljoin(url, loc).replace("http://", "https://", 1).split("?")[0]
        try:
            return self._parse_table(_decode(self._request("GET", page_url + "?pag=0", timeout=timeout).content))
        except SinDatos:
            raise
        except ScrapeError as e:
            log.warning("pag=0 no devolvió la tabla completa (%s); se recorrerán las páginas una a una.", e)
        html = _decode(self._request("GET", page_url + "?pag=1", timeout=timeout).content)
        m = re.search(r'name="totalpag"\s+value="(\d+)"', html) or re.search(r"Pagina\s+1\s+de\s+(\d+)", html)
        total = int(m.group(1)) if m else 1
        frames = [self._parse_table(html)]
        for n in range(2, total + 1):
            frames.append(self._parse_table(
                _decode(self._request("GET", f"{page_url}?pag={n}", timeout=timeout).content)))
        return pd.concat(frames, ignore_index=True)

    @staticmethod
    def _parse_table(html):
        try:
            tablas = pd.read_html(io.StringIO(html), flavor="lxml")
        except ValueError as e:
            raise SinDatos("El SNIA no devolvió una tabla de resultados (¿sin datos en el rango?).") from e
        for t in tablas:
            if any("fecha" in str(c).lower() for c in t.columns):
                return _fechas_reales(t)
        raise SinDatos("La respuesta del SNIA no incluye la tabla de mediciones (¿sin datos en el rango?).")


def _fechas_reales(df):
    """Convierte la columna de fecha (el SNIA la entrega como texto dd/mm/aaaa hh:mm) a fecha real.

    Debe hacerse con el formato exacto: dejarla como texto rompe el orden (04/12 quedaría antes que 04/11 al
    ordenar y unir tandas) y una lectura automática confunde día con mes."""
    df = df.copy()
    col = next(c for c in df.columns if "fecha" in str(c).lower())
    if pd.api.types.is_datetime64_any_dtype(df[col]):
        return df
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        conv = pd.to_datetime(df[col], format=fmt, errors="coerce")
        if conv.notna().all():
            df[col] = conv
            return df
    log.warning("No se pudo interpretar la columna de fechas; se deja como texto.")
    return df
