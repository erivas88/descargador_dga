# descargador_dga

Descargador de datos de estaciones hidrométricas de la DGA desde el SNIA del MOP
(`https://snia.mop.gob.cl/dgasat/pages/dgasat_param/dgasat_param.jsp?param=1`). Aplicación de escritorio (tkinter) de GP Consultores.

- Lista las ~1.800 estaciones con buscador; al elegir una carga sus parámetros como casillas.
- Descarga a Excel y/o CSV, con el nombre `<Estación>_<código>_<desde>_a_<hasta>`.
- Periodos largos: se dividen en meses, se muestra el avance, se puede pausar y cancelar, y todo se une en un archivo.
- Las descargas largas se guardan mes a mes: si se cierra la aplicación se pueden reanudar. Hay cola de descargas.
- Sin base de datos ni AWS: solo descarga.

## Uso

```
pip install -r requirements.txt
python descargador.py
```

O `Iniciar_Descargador.bat`.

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
| `dl/ui.py` | Interfaz |
| `installer/` | Instalador (PyInstaller + Inno Setup) |
