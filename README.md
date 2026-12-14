<p align="center">
  <img src="assets/logo_gp.png" alt="GP Consultores" width="220">
</p>

<h1 align="center">Descargador SNIA</h1>

<p align="center">
  Aplicación de escritorio para descargar datos de estaciones hidrométricas de la DGA<br>
  desde el SNIA del MOP, guardarlos en Excel/CSV y, si se desea, enviarlos a S3.
</p>

<p align="center">
  <img alt="Versión" src="https://img.shields.io/badge/versi%C3%B3n-1.4.1-1f6feb">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <img alt="Plataforma" src="https://img.shields.io/badge/plataforma-Windows-0078d4">
</p>

---

## Qué hace

El [SNIA](https://snia.mop.gob.cl/dgasat/pages/dgasat_param/dgasat_param.jsp?param=1) publica las mediciones de la red
DGA una estación y un periodo a la vez. Este programa convierte eso en un flujo simple:

1. Eliges una estación entre las ~1.800 del listado (buscador sin acentos y con varios términos).
2. Marcas los parámetros que quieres (nivel, caudal, conductividad, temperatura, pH…).
3. Eliges el periodo y descargas. El resultado es un Excel o CSV con nombre
   `<Estación>_<código>_<desde>_a_<hasta>`.

### Características

| | |
|---|---|
| **Buscador de estaciones** | Por código o nombre, sin acentos, con varios términos. Listado guardado en disco: no consulta al SNIA cada vez. |
| **Parámetros por estación** | Se cargan como casillas al elegir la estación y se renuevan solos en cada descarga. |
| **Periodos largos** | Rangos de más de 31 días se parten en meses, se unen sin duplicados y quedan ordenados. Un mes sin mediciones no es un error. |
| **Panel de avance** | Mapa de meses por año, barra continua, filas descargadas, tiempo restante. Pausar, reanudar y cancelar. |
| **Descargas reanudables** | Cada mes se guarda en disco apenas termina. Si se cierra la aplicación, se retoma desde donde quedó. |
| **Cola** | Deja varias descargas listas y las ejecuta una tras otra (el SNIA admite una sola sesión a la vez). |
| **Ubicación** | Coordenadas de la estación sobre un mapa interactivo (calle y satélite). |
| **Analizar** | Abre un archivo ya descargado y grafica sus parámetros, con zoom y desplazamiento. |
| **Envío a S3 (opcional)** | Sube una copia en el formato histórico que espera un proceso de ingesta. Ver [más abajo](#envío-opcional-a-s3). |
| **Sin base de datos** | La descarga no necesita base de datos ni credenciales: solo el SNIA. |

## Instalación

### Usuarios

Descarga el instalador `Instalador_Descargador_SNIA_<versión>.exe` y ejecútalo. Se instala **por usuario, sin permisos de
administrador**. Al desinstalar se conservan el catálogo y las descargas.

> El instalador no está firmado con certificado de código, así que Windows SmartScreen puede mostrar un aviso la primera
> vez. Junto a cada instalador se genera su huella SHA-256 (`*.sha256.txt`) para verificar que no fue alterado.

### Desarrollo

Requiere Python 3.10 o superior.

```bash
git clone https://github.com/erivas88/descargador_dga.git
cd descargador_dga
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python descargador.py
```

También puedes abrir `Iniciar_Descargador.bat`.

## Uso rápido

1. Escribe en el buscador parte del nombre o del código (por ejemplo `pupio`) y selecciona la estación.
2. Marca los parámetros en el panel derecho (o *Seleccionar todos*).
3. Define **Desde** y **Hasta**, o usa los atajos *7 días*, *30 días* y *1 año*.
4. En **Guardar en**, elige la carpeta y el formato (Excel, CSV o ambos).
5. Pulsa **Descargar**. Para dejar el trabajo preparado sin iniciarlo, usa **Agregar a la cola**.

Por defecto los archivos se guardan en `Documentos\DescargadorSNIA`.

### Descargas de varios meses

- La app pide confirmación si el periodo supera los 12 bloques mensuales.
- **Pausar** deja terminar el mes en curso y espera; el tiempo en pausa no cuenta.
- **Cancelar** guarda lo ya descargado, con el periodo realmente cubierto en el nombre del archivo.
- Si hay trabajos sin terminar al abrir la aplicación, aparece el diálogo **Descargas pendientes**: reanudar, generar
  el archivo con lo descargado o descartar. Desde ahí también se reordena la cola y se pulsa **Iniciar cola**.
- Los archivos Excel con más de 1.000.000 de filas se reparten en varias hojas.

## Envío opcional a S3

Con la casilla **Enviar también a S3**, además del Excel/CSV local (que **siempre** se conserva), la app sube una copia a un
bucket de S3. Está pensado para alimentar un proceso de ingesta que carga las mediciones en una base de datos.

**Configuración (una vez por equipo)** — botón *Configurar S3*: clave de acceso, clave secreta, región y bucket. El botón
*Probar conexión* verifica las credenciales antes de guardar.

**Qué se envía**

- Un archivo por mes, `resultado_<nombre>_<AAAA-MM>_<fecha>.xlsx`, guardado también en `<carpeta>\enviados_s3\`.
- Formato histórico: columnas `estacion`, `fecha_hora` (texto `dd/mm/aaaa HH:MM`) y las variables
  `Nivel`, `Caudal`, `Temperatura`, `Conductividad`, `pH`. Otras variables (temperatura de sonda, precipitación, oxígeno)
  no forman parte de ese formato y no se envían.
- Máximo 2 archivos en vuelo a la vez. La app espera a que cada archivo desaparezca del bucket (señal de que el proceso
  de ingesta terminó) y lo informa en el registro.

**Nombre de la estación.** La columna `estacion` debe coincidir **exactamente** con el nombre registrado en la base de
datos de destino. Si no coincide, el proceso de ingesta descarta los datos sin avisar. La primera vez que se envía una
estación, la app pregunta ese nombre y lo recuerda. La estación debe estar dada de alta en la base antes de enviar.

**Reenvíos.** Enviar dos veces el mismo periodo es seguro: los registros que ya existen se omiten.

**Seguridad.** Las claves se guardan en el perfil del usuario (`%APPDATA%\DescargadorSNIA\s3.json`), nunca dentro del
repositorio. Usa una credencial con permisos mínimos (solo escritura sobre el bucket de destino).

## Actualizar parámetros en lote

Guarda en el catálogo local los parámetros de cada estación sin abrir la interfaz:

```bash
python actualizar_parametros.py                 # solo estaciones sin parámetros guardados
python actualizar_parametros.py --filtro 0471   # solo códigos o nombres que contengan ese texto
python actualizar_parametros.py --max 200       # se detiene tras 200 consultas
python actualizar_parametros.py --pausa 3       # segundos entre consultas (por defecto 1,5)
python actualizar_parametros.py --todas         # renueva también las ya guardadas
```

Se puede interrumpir con `Ctrl+C` y continuar después. No abrir el Descargador al mismo tiempo: ambos escriben el mismo
catálogo. Hay un atajo en `Actualizar_Parametros.bat`.

## Datos locales

Todo lo que la aplicación guarda vive en `%APPDATA%\DescargadorSNIA\`:

| Archivo | Contenido |
|---|---|
| `catalogo.json` | Listado de estaciones y parámetros de cada una |
| `trabajos\` | Descargas de varios meses en curso (se borran al terminar) |
| `s3.json` | Configuración del envío a S3 |
| `nombres_bd.json` | Nombre de cada estación en la base de datos de destino |
| `teselas\` | Caché de los mapas |
| `log.txt` | Registro de la aplicación |

## Pruebas

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Cubren la lógica sin acceso a red: división en bloques mensuales, fusión de tablas, nombres de archivo, fechas,
catálogo, trabajos en disco, lectura de archivos para análisis y el formato y envío a S3 (con un cliente simulado).

## Compilar el instalador

Requiere Python 3.10+ e [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```bat
installer\build_installer.bat
```

Genera `installer\Output\Instalador_Descargador_SNIA_<versión>.exe` y su huella SHA-256 con PyInstaller + Inno Setup. La
versión se toma de `installer\Descargador_SNIA.iss`. Para reducir falsos positivos de antivirus se compila con `--noupx`
y con datos de versión en el ejecutable. **Firma de código opcional:** define `SIGN_THUMBPRINT` (huella del certificado
instalado) antes de ejecutarlo; usa `signtool` del Windows SDK.

## Estructura

| Ruta | Contenido |
|---|---|
| `descargador.py` | Punto de entrada |
| `actualizar_parametros.py` | Actualización de parámetros en lote (consola) |
| `dl/scraper.py` | Cliente HTTP del SNIA (`curl_cffi`, imita a Chrome) |
| `dl/blocks.py` | Descarga por bloques mensuales |
| `dl/jobs.py` | Trabajos persistentes y cola |
| `dl/exporter.py` | Excel y CSV |
| `dl/catalog.py` | Catálogo local de estaciones y parámetros |
| `dl/s3envio.py` | Formato histórico y envío a S3 (sin dependencias de interfaz) |
| `dl/ubicacion.py` | Coordenadas (capa pública de la DGA) y teselas de mapa |
| `dl/analisis.py` | Lectura de un archivo ya descargado, para graficarlo |
| `dl/ui.py`, `dl/ui_*.py` | Interfaz tkinter (pestañas Descargar, Ubicación y Analizar) |
| `installer/` | Instalador (PyInstaller + Inno Setup) |
| `tests/` | Pruebas con `pytest` |

## Buenas prácticas con el SNIA

El SNIA es un servicio público y lento con rangos largos. La aplicación está pensada para no abusar de él:

- Guarda el listado de estaciones y los parámetros en disco; no recorre las 1.800 estaciones.
- Descarga por meses, con reintentos y una pausa corta entre bloques.
- Admite una sola sesión a la vez (el SNIA no permite dos). La sesión expira tras unos minutos sin uso; la aplicación la
  renueva sola y reintenta una vez.

## Solución de problemas

| Síntoma | Causa y solución |
|---|---|
| «No se pudo conectar con el SNIA» o *timeout* | El SNIA a veces tarda o responde HTTP 500. Reintenta en unos minutos; los meses ya descargados no se repiten. |
| Una estación aparece sin parámetros | La sesión del SNIA expiró. Pulsa *Actualizar* en el panel de parámetros. |
| «Ningún parámetro descargado se guarda en la base» | Para S3 solo cuentan nivel, caudal, temperatura del agua, conductividad y pH. Marca al menos uno. |
| El envío dice «procesados» pero no hay datos en la base | El nombre de la estación no coincide con el de la base, o la estación no está dada de alta. Corrige el nombre en *Configurar S3* y reenvía. |
| Windows SmartScreen bloquea el instalador | El instalador no está firmado. Verifica la huella SHA-256 y usa *Más información → Ejecutar de todas formas*. |

## Créditos

Desarrollado por **GP Consultores**. Los datos pertenecen a la Dirección General de Aguas (DGA), Ministerio de Obras Públicas
de Chile, y se obtienen del Sistema Nacional de Información del Agua (SNIA).
