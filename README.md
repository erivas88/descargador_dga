# descargador_dga

Descargador de datos de estaciones hidrométricas de la DGA desde el SNIA del MOP
(`https://snia.mop.gob.cl/dgasat/pages/dgasat_param/dgasat_param.jsp?param=1`). Aplicación de escritorio (tkinter) de GP Consultores.

- Lista las ~1.800 estaciones con buscador; al elegir una carga sus parámetros como casillas.
- Descarga a Excel y/o CSV, con el nombre `<Estación>_<código>_<desde>_a_<hasta>`.
- Periodos largos: se dividen en meses, se muestra el avance, se puede pausar y cancelar, y todo se une en un archivo.
- Las descargas largas se guardan mes a mes: si se cierra la aplicación se pueden reanudar. Hay cola de descargas.
- Pestaña **Ubicación**: coordenadas de la estación (capa pública de la DGA) en un mapa interactivo
  (arrastrar, zoom, calle/satélite).
- Pestaña **Analizar**: explora la carpeta de descargas, abre un archivo ya generado y grafica sus
  parámetros por periodo (matplotlib embebido, con zoom/pan).
- Sin base de datos ni AWS: solo descarga.

## Uso

```
pip install -r requirements.txt
python descargador.py
```

O `Iniciar_Descargador.bat`.

## Pruebas

```
pip install -r requirements-dev.txt
python -m pytest
```

Cubren la lógica sin red: división en bloques mensuales, fusión de tablas, nombre de archivo, parseo de
fechas y el catálogo/trabajos guardados en disco.

## Instalador (Windows)

`installer\build_installer.bat` (requiere Python 3.10+ e Inno Setup 6) genera
`installer\Output\Instalador_Descargador_SNIA_<versión>.exe` y su huella SHA-256. Instala por usuario, sin administrador.
Firma de código opcional: definir `SIGN_THUMBPRINT` antes de ejecutarlo.

## Estructura

| Ruta | Contenido |
|---|---|
| `descargador.py` | Punto de entrada |
| `dl/scraper.py` | Cliente HTTP del SNIA (`curl_cffi`, imita Chrome) |
| `dl/blocks.py` | Descarga por bloques mensuales |
| `dl/jobs.py` | Trabajos persistentes y cola |
| `dl/exporter.py` | Excel / CSV |
| `dl/catalog.py` | Catálogo local de estaciones y parámetros |
| `dl/ubicacion.py` | Coordenadas (capa DGA) y teselas de mapa (calle/satélite) |
| `dl/analisis.py` | Lectura de un archivo ya descargado, para graficarlo |
| `dl/ui.py`, `dl/ui_*.py` | Interfaz (pestañas Descargar / Ubicación / Analizar) |
| `installer/` | Instalador (PyInstaller + Inno Setup) |
| `tests/` | Pruebas (`pytest`) de la lógica sin red |

## Envío opcional a S3

Casilla *Enviar también a S3* en "Guardar en" (botón *Configurar S3* para claves, bucket y nombres de estación en la BD). El Excel/CSV siempre queda en la carpeta de descargas; la copia enviada (formato histórico, por mes) queda en `enviados_s3\`. Código: `dl/s3envio.py`, `dl/ui_s3.py`; pruebas: `tests/test_s3envio.py`.
