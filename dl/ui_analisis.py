"""Pestaña «Analizar»: explora la carpeta de descargas, abre un archivo ya generado y grafica sus
parámetros por periodo.

Usa matplotlib embebido para el gráfico (eje de fechas, leyenda y zoom/pan ya resueltos por la librería;
el resto de la interfaz se dibuja a mano para no sumar dependencias, pero un gráfico de series de tiempo
de verdad no vale la pena reinventarlo). `AnalisisMixin` se mezcla en `App`: usa self._enviar/self.q igual
que el resto de la aplicación, y self._fecha/self._poner_fecha/self._leer_fecha (los mismos selectores de
fecha de la pestaña Descargar)."""
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, ttk

import matplotlib
import pandas as pd

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from . import analisis, config
from .ui_theme import BLUE, GREEN, INK, LINE, RED, SOFT, SURF, TEAL

ANCHO_GRAFICO, ALTO_GRAFICO = 620, 380
COLORES_SERIE = [BLUE, TEAL, GREEN, RED, "#B26A00", "#7A5195", "#444E7E", "#8FA3AC"]


def _miles(n):
    return f"{n:,}".replace(",", ".")


def _acortar(texto, largo):
    """Tkinter solo ajusta el texto de un Label en espacios: un nombre de archivo con guiones bajos no
    tiene dónde cortar y se sale del ancho, así que se recorta a mano."""
    return texto if len(texto) <= largo else texto[:largo - 1] + "…"


def _etiquetas_parametros(columnas):
    """El encabezado de cada columna viene tal cual del SNIA: '<nombre de la estación> <parámetro>'. Con
    dos o más parámetros, todas las columnas repiten el mismo nombre de estación al inicio, así que se
    detecta ese prefijo común (cortando en el último espacio, para no partir una palabra) y se quita."""
    cols = [str(c) for c in columnas]
    if len(cols) < 2:
        return {c: c for c in cols}
    mas_corta = min(cols, key=len)
    largo = next((i for i in range(len(mas_corta)) if any(c[i] != mas_corta[i] for c in cols)),
                len(mas_corta))
    prefijo = mas_corta[:largo]
    prefijo = prefijo[:prefijo.rfind(" ")] if " " in prefijo else ""
    if not prefijo.strip():
        return {c: c for c in cols}
    return {c: c[len(prefijo):].strip() or c for c in cols}


class AnalisisMixin:
    # ------------------------------------------------------------- layout
    def _panel_analisis(self, parent):
        s = self._s
        p = ttk.Frame(parent, style="Surf.TFrame")
        p.columnconfigure(2, weight=1)
        p.rowconfigure(0, weight=1)

        # -- izquierda: carpeta y archivos
        izq = ttk.Frame(p, style="Surf.TFrame", padding=(s(24), s(20), s(18), s(16)))
        izq.grid(row=0, column=0, sticky="nsew")
        izq.columnconfigure(0, weight=1)
        izq.rowconfigure(3, weight=1)
        ttk.Label(izq, text="Carpeta", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        fila_carpeta = ttk.Frame(izq, style="Surf.TFrame")
        fila_carpeta.grid(row=1, column=0, sticky="ew", pady=(s(8), s(10)))
        fila_carpeta.columnconfigure(0, weight=1)
        self.var_dir_analisis = tk.StringVar(value=str(config.DEFAULT_OUTPUT_DIR))
        ttk.Entry(fila_carpeta, textvariable=self.var_dir_analisis).grid(row=0, column=0, sticky="ew")
        ttk.Button(fila_carpeta, text="Examinar", style="Ghost.TButton",
                  image=self._icono("carpeta", BLUE), compound="left",
                  command=self._examinar_carpeta_analisis).grid(row=0, column=1, padx=(s(8), 0))

        cab = ttk.Frame(izq, style="Surf.TFrame")
        cab.grid(row=2, column=0, sticky="ew")
        cab.columnconfigure(0, weight=1)
        ttk.Label(cab, text="Archivos", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(cab, style="Chip.TButton", image=self._icono("refrescar", INK, s(13)),
                  command=self._listar_archivos_analisis).grid(row=0, column=1, sticky="e")

        caja = ttk.Frame(izq, style="Surf.TFrame")
        caja.grid(row=3, column=0, sticky="nsew", pady=(s(8), 0))
        caja.columnconfigure(0, weight=1)
        caja.rowconfigure(0, weight=1)
        self.tree_archivos = ttk.Treeview(caja, columns=("nombre", "modificado"), show="headings",
                                          selectmode="browse", style="Tree.Treeview")
        self.tree_archivos.heading("nombre", text="Archivo", anchor="w")
        self.tree_archivos.heading("modificado", text="Modificado", anchor="w")
        self.tree_archivos.column("nombre", width=s(190), anchor="w")
        self.tree_archivos.column("modificado", width=s(110), anchor="w")
        sb = ttk.Scrollbar(caja, command=self.tree_archivos.yview)
        self.tree_archivos.configure(yscrollcommand=sb.set)
        self.tree_archivos.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree_archivos.bind("<<TreeviewSelect>>", self._seleccion_archivo_analisis)
        self.lbl_archivos_vacio = ttk.Label(izq, text="", style="Soft.TLabel", wraplength=s(220),
                                           justify="left")
        self.lbl_archivos_vacio.grid(row=4, column=0, sticky="w", pady=(s(6), 0))

        tk.Frame(p, bg=LINE, width=1).grid(row=0, column=1, sticky="ns", pady=s(18))

        # -- derecha: parámetros, periodo y gráfico
        der = ttk.Frame(p, style="Surf.TFrame", padding=(s(18), s(20), s(24), s(16)))
        der.grid(row=0, column=2, sticky="nsew")
        der.columnconfigure(0, weight=1)
        der.rowconfigure(2, weight=1)
        fila_estado = ttk.Frame(der, style="Surf.TFrame")
        fila_estado.grid(row=0, column=0, sticky="ew")
        fila_estado.columnconfigure(0, weight=1)
        self.lbl_analisis_estado = ttk.Label(fila_estado, text="Elige un archivo de la lista para analizarlo.",
                                            style="H2.TLabel", wraplength=s(ANCHO_GRAFICO - 90))
        self.lbl_analisis_estado.grid(row=0, column=0, sticky="w")
        self.lbl_analisis_filas = ttk.Label(fila_estado, text="", style="Count.TLabel")
        self.lbl_analisis_filas.grid(row=0, column=1, sticky="e")

        fila_periodo = ttk.Frame(der, style="Surf.TFrame")
        fila_periodo.grid(row=1, column=0, sticky="ew", pady=(s(8), s(8)))
        ttk.Label(fila_periodo, text="Parámetros", style="Surf.TLabel").grid(row=0, column=0, padx=(0, s(6)))
        self.menu_params_analisis = tk.Menu(self, tearoff=0)
        self.var_params_boton = tk.StringVar(value="Elegir…")
        ttk.Menubutton(fila_periodo, textvariable=self.var_params_boton, style="Ghost.TMenubutton",
                      menu=self.menu_params_analisis).grid(row=0, column=1)
        tk.Frame(fila_periodo, bg=LINE, width=1).grid(row=0, column=2, sticky="ns", padx=s(16))
        ttk.Label(fila_periodo, text="Periodo", style="Surf.TLabel").grid(row=0, column=3, padx=(0, s(6)))
        self.e_desde_analisis = self._fecha(fila_periodo, date.today() - timedelta(days=365))
        self.e_desde_analisis.grid(row=0, column=4)
        ttk.Label(fila_periodo, text="a", style="Surf.TLabel").grid(row=0, column=5, padx=s(6))
        self.e_hasta_analisis = self._fecha(fila_periodo, date.today())
        self.e_hasta_analisis.grid(row=0, column=6)
        ttk.Button(fila_periodo, text="Graficar", style="Primary.TButton",
                  command=self._graficar).grid(row=0, column=7, padx=(s(14), 0))

        marco_grafico = ttk.Frame(der, style="Surf.TFrame")
        marco_grafico.grid(row=2, column=0, sticky="nsew")
        self.fig = Figure(figsize=(ANCHO_GRAFICO / 100, ALTO_GRAFICO / 100), dpi=100 * self.k)
        self.canvas_grafico = FigureCanvasTkAgg(self.fig, master=marco_grafico)
        self.canvas_grafico.get_tk_widget().configure(highlightthickness=1, highlightbackground=LINE)
        self.canvas_grafico.get_tk_widget().pack(fill="both", expand=True)
        barra_tk = ttk.Frame(der, style="Surf.TFrame")
        barra_tk.grid(row=3, column=0, sticky="ew", pady=(s(2), 0))
        self.barra_grafico = NavigationToolbar2Tk(self.canvas_grafico, barra_tk)
        self.barra_grafico.update()

        self._datos_analisis = None
        self.vars_analisis = {}
        self._limpiar_grafico()
        self._listar_archivos_analisis()
        return p

    # ------------------------------------------------------------- archivos
    def _examinar_carpeta_analisis(self):
        d = filedialog.askdirectory(initialdir=self.var_dir_analisis.get() or str(Path.home()))
        if d:
            self.var_dir_analisis.set(d)
            self._listar_archivos_analisis()

    def _listar_archivos_analisis(self):
        carpeta = self.var_dir_analisis.get().strip()
        archivos = analisis.listar_archivos(carpeta)
        self.tree_archivos.delete(*self.tree_archivos.get_children())
        self._archivos_analisis = {}
        for ruta in archivos:
            iid = str(ruta)
            self._archivos_analisis[iid] = ruta
            modificado = date.fromtimestamp(ruta.stat().st_mtime).strftime("%d/%m/%Y")
            self.tree_archivos.insert("", "end", iid=iid, values=(ruta.name, modificado))
        self.lbl_archivos_vacio.configure(
            text="" if archivos else "No hay archivos .xlsx o .csv generados en esta carpeta.")

    def _seleccion_archivo_analisis(self, _e):
        sel = self.tree_archivos.selection()
        if sel:
            self._cargar_archivo_analisis(self._archivos_analisis[sel[0]])

    # ------------------------------------------------------------- carga
    def _cargar_archivo_analisis(self, ruta):
        self._token_analisis = getattr(self, "_token_analisis", 0) + 1
        token = self._token_analisis
        self.lbl_analisis_estado.configure(text=f"Cargando {_acortar(ruta.name, 44)}...")
        self.lbl_analisis_filas.configure(text="")

        def tarea():
            try:
                datos = analisis.cargar_archivo(ruta)
            except analisis.AnalisisError as e:
                self.q.put(("analisis_error", token, str(e)))
                return
            except Exception as e:  # noqa: BLE001
                self.q.put(("analisis_error", token, f"Error inesperado: {type(e).__name__}: {e}"))
                return
            self.q.put(("analisis_ok", token, datos))
        self._enviar(tarea)

    def _analisis_resultado(self, msg):
        tipo, token = msg[0], msg[1]
        self._terminar_tarea()
        if token != getattr(self, "_token_analisis", None):
            return    # ya se eligió otro archivo mientras se cargaba
        if tipo == "analisis_error":
            self._datos_analisis = None
            self.lbl_analisis_estado.configure(text=msg[2])
            self.lbl_analisis_filas.configure(text="")
            self.menu_params_analisis.delete(0, "end")
            self.vars_analisis = {}
            self.var_params_boton.set("Elegir…")
            self._limpiar_grafico("No se logró obtener información de este archivo.")
            return
        datos = msg[2]
        self._datos_analisis = datos
        self.lbl_analisis_estado.configure(text=_acortar(datos.ruta.name, 44))
        self.lbl_analisis_filas.configure(text=f"{_miles(len(datos.df))} filas")
        self.menu_params_analisis.delete(0, "end")
        self.vars_analisis = {}
        etiquetas = _etiquetas_parametros(datos.columnas_parametros)
        for col in datos.columnas_parametros:
            v = tk.BooleanVar(value=len(datos.columnas_parametros) <= 4)    # con muchos, parte sin marcar
            v.trace_add("write", lambda *_: self._cambio_parametro_analisis())
            self.vars_analisis[col] = v
            self.menu_params_analisis.add_checkbutton(label=etiquetas[col], variable=v)
        self._actualizar_boton_parametros()
        fmin, fmax = datos.df[datos.columna_fecha].min(), datos.df[datos.columna_fecha].max()
        self._poner_fecha(self.e_desde_analisis, fmin.date())
        self._poner_fecha(self.e_hasta_analisis, fmax.date())
        self._graficar()

    def _actualizar_boton_parametros(self):
        total = len(self.vars_analisis)
        marcados = sum(1 for v in self.vars_analisis.values() if v.get())
        if not total:
            texto = "Elegir…"
        elif marcados == total:
            texto = f"Todos ({total})"
        elif marcados == 0:
            texto = "Ninguno"
        else:
            texto = f"{marcados} de {total}"
        self.var_params_boton.set(texto)

    def _cambio_parametro_analisis(self):
        self._actualizar_boton_parametros()
        self._graficar()

    # ------------------------------------------------------------- gráfico
    def _limpiar_grafico(self, mensaje=None):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.text(0.5, 0.5, mensaje or "Elige un archivo y los parámetros a graficar.", ha="center",
               va="center", color=SOFT, wrap=True, transform=ax.transAxes, fontsize=9)
        ax.set_xticks([])
        ax.set_yticks([])
        for lado in ("top", "right", "left", "bottom"):
            ax.spines[lado].set_visible(False)
        self._pintar_fondo(ax)
        self.canvas_grafico.draw_idle()

    def _pintar_fondo(self, ax):
        self.fig.patch.set_facecolor(SURF)
        ax.set_facecolor(SURF)

    def _graficar(self):
        datos = self._datos_analisis
        if datos is None:
            return
        try:
            desde = self._leer_fecha(self.e_desde_analisis, "Desde")
            hasta = self._leer_fecha(self.e_hasta_analisis, "Hasta")
        except ValueError:
            return     # fecha a medio escribir: se gráfica de nuevo cuando quede válida
        seleccionados = [c for c, v in self.vars_analisis.items() if v.get()]

        self.fig.clear()
        ax = self.fig.add_subplot(111)
        col_f = datos.columna_fecha
        mascara = (datos.df[col_f].dt.date >= desde) & (datos.df[col_f].dt.date <= hasta)
        sub = datos.df.loc[mascara]
        if not seleccionados:
            self._limpiar_grafico("Marca al menos un parámetro para graficar.")
            return
        if sub.empty:
            self._limpiar_grafico("No hay datos en ese periodo.")
            return
        etiquetas = _etiquetas_parametros(datos.columnas_parametros)
        for i, col in enumerate(seleccionados):
            valores = pd.to_numeric(sub[col], errors="coerce")
            ax.plot(sub[col_f], valores, label=etiquetas[col], color=COLORES_SERIE[i % len(COLORES_SERIE)],
                    linewidth=1.3)
        leyenda = ax.legend(loc="best", fontsize=8, frameon=True, facecolor=SURF, edgecolor=LINE,
                           framealpha=0.95)
        leyenda.get_frame().set_linewidth(0.7)
        ax.grid(True, color=LINE, linewidth=0.7)
        ax.tick_params(colors=SOFT, labelsize=8)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)
        for lado in ("left", "bottom"):
            ax.spines[lado].set_color(LINE)
        for etiqueta in ax.get_xticklabels():
            etiqueta.set_color(INK)
        self.fig.autofmt_xdate()
        self._pintar_fondo(ax)
        self.fig.tight_layout()
        self.canvas_grafico.draw_idle()
