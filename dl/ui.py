"""Interfaz gráfica: buscador de estaciones -> parámetros con casillas -> periodo -> descarga."""
import logging
import os
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

try:
    from tkcalendar import DateEntry
except ImportError:  # sin tkcalendar se usa un campo de texto dd/mm/aaaa
    DateEntry = None

from . import blocks, catalog, config, exporter, jobs, s3envio
from .scraper import Parameter, ScrapeError, SniaClient
from .ui_analisis import AnalisisMixin
from .ui_cola import ColaMixin
from .ui_mapa import MapaMixin
from .ui_pendientes import PendientesMixin
from .ui_s3 import S3Mixin
from .ui_theme import AMBER, BG, BLUE, GREEN, INK, LINE, RED, SOFT, SURF, TemaMixin

FMT = "%d/%m/%Y"
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _norm(texto):
    """Minúsculas sin acentos, para buscar 'rio' y encontrar 'Río'."""
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def _miles(n):
    return f"{n:,}".replace(",", ".")


class _QueueHandler(logging.Handler):
    """Envía los logs del scraper a la ventana."""

    def __init__(self, q):
        super().__init__(logging.INFO)
        self.q = q

    def emit(self, record):
        self.q.put(("log", record.levelname, self.format(record)))


class App(TemaMixin, ColaMixin, PendientesMixin, S3Mixin, MapaMixin, AnalisisMixin, tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Descargador de datos hidrométricos · GP Consultores")
        self.configure(bg=BG)
        self.k = max(1.0, self.winfo_fpixels("1i") / 96)       # escala de pantalla
        alto = min(self._s(1000), self.winfo_screenheight() - self._s(90))     # el árbol de parámetros necesita aire
        self.geometry(f"{self._s(1060)}x{alto}")
        self.minsize(self._s(900), min(self._s(760), alto))

        fam = set(tkfont.families())
        self.f_title = "Montserrat" if "Montserrat" in fam else "Segoe UI Semibold"
        self.f_body = "Segoe UI Variable Text" if "Segoe UI Variable Text" in fam else "Segoe UI"

        self.cat = catalog.Catalog(config.CATALOG_FILE)     # listado guardado en el equipo
        self.fecha_est = None       # cuándo se guardó el listado de estaciones
        self.q = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=1)   # un solo hilo: la sesión HTTP no se comparte
        self.client = None
        self.stations = {}          # código -> Station
        self.norm = {}              # código -> texto normalizado para buscar
        self.station = None
        self.multi = []             # estaciones marcadas cuando hay más de una (entonces self.station es None)
        self.par_multi = {}         # código -> [Parameter] de cada estación marcada (modo varias)
        self.sel_multi = {}         # código -> conjunto de value de los parámetros elegidos
        self.marcadas = {}          # código -> None: estaciones marcadas, se mantienen al cambiar la búsqueda
        self._multi_id = None       # temporizador para esperar a que termine de marcar
        self.params = []
        self.vars = []              # BooleanVar por parámetro
        self._token = 0             # descarta respuestas de una estación ya cambiada
        self._tareas = 0            # tareas en curso en el hilo de trabajo
        self._timer = None
        self._ph = True             # el buscador muestra el texto de ayuda
        self._silencio = False      # evita reaccionar a selecciones hechas por código

        h = _QueueHandler(self.q)
        h.setFormatter(logging.Formatter("%(message)s"))
        logging.getLogger("dl").addHandler(h)
        logging.getLogger("dl").setLevel(logging.INFO)

        self._estilos()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.after(100, self._poll)
        self._iniciar()
        self.after(900, self._inicio_pend)          # ofrece reanudar descargas que quedaron a medias

    def report_callback_exception(self, exc, val, tb):
        """Tkinter no deja pasar estos errores a sys.excepthook: hay que capturarlos aquí para que
        queden en el archivo de registro y el usuario se entere (si no, la ventana sigue como si nada)."""
        logging.getLogger("dl.ui").critical("Error no controlado en la interfaz", exc_info=(exc, val, tb))
        messagebox.showerror("Error inesperado",
                             f"Ocurrió un error inesperado: {val}\n\nMás detalles en el archivo de registro "
                             f"({config.LOG_FILE}).")

    def _s(self, n):
        return int(round(n * self.k))

    # ------------------------------------------------------------- layout
    def _build(self):
        s = self._s
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # --- encabezado: logo + título, y la línea de degradé del logo
        cab = ttk.Frame(self, style="Surf.TFrame")
        cab.grid(row=0, column=0, sticky="ew")
        cab.columnconfigure(2, weight=1)
        logo = Image.open(ASSETS / "logo_gp.png")
        alto = s(46)
        logo = logo.resize((int(logo.width * alto / logo.height), alto), Image.LANCZOS)
        self._logo = ImageTk.PhotoImage(logo)
        ttk.Label(cab, image=self._logo, style="Surf.TLabel").grid(row=0, column=0, padx=(s(24), s(18)), pady=s(14))
        tk.Frame(cab, bg=LINE, width=1).grid(row=0, column=1, sticky="ns", pady=s(16))
        tit = ttk.Frame(cab, style="Surf.TFrame")
        tit.grid(row=0, column=2, sticky="w", padx=s(18))
        ttk.Label(tit, text="Descargador de datos hidrométricos", style="H1.TLabel").pack(anchor="w")
        ttk.Label(tit, text="Elige una estación de la red DGA, marca los parámetros y descarga desde el SNIA.",
                  style="Sub.TLabel").pack(anchor="w", pady=(2, 0))
        try:
            self._icono_ventana = ImageTk.PhotoImage(Image.open(ASSETS / "marca_gp.png"))
            self.iconphoto(True, self._icono_ventana)
        except Exception:  # noqa: BLE001
            pass

        self.grad = tk.Canvas(self, height=s(4), highlightthickness=0, bd=0, bg=BG)
        self.grad.grid(row=0, column=0, sticky="sew")
        self.grad.bind("<Configure>", self._pintar_degrade)

        # --- cuerpo: pestañas «Descargar» (estaciones | parámetros y salida) y «Ubicación» (mapa)
        self.nb = nb = ttk.Notebook(self, style="Main.TNotebook")
        nb.grid(row=1, column=0, sticky="nsew")

        cuerpo = ttk.Frame(nb, style="Surf.TFrame")
        cuerpo.columnconfigure(0, weight=5, uniform="c")
        cuerpo.columnconfigure(2, weight=6, uniform="c")
        cuerpo.rowconfigure(0, weight=1)
        self._panel_estaciones(cuerpo).grid(row=0, column=0, sticky="nsew")
        tk.Frame(cuerpo, bg=LINE, width=1).grid(row=0, column=1, sticky="ns", pady=s(18))
        self._panel_derecho(cuerpo).grid(row=0, column=2, sticky="nsew")
        nb.add(cuerpo, text="Descargar")

        mapa = ttk.Frame(nb, style="Surf.TFrame")
        self._panel_mapa(mapa).pack(fill="both", expand=True)
        nb.add(mapa, text="Ubicación")

        analizar = ttk.Frame(nb, style="Surf.TFrame")
        self._panel_analisis(analizar).pack(fill="both", expand=True)
        nb.add(analizar, text="Analizar")

        # --- barra de acción + registro
        pie = ttk.Frame(self, style="Bar.TFrame", padding=(s(24), s(12)))
        pie.grid(row=2, column=0, sticky="ew")
        pie.columnconfigure(1, weight=1)
        acciones = ttk.Frame(pie, style="Bar.TFrame")
        acciones.grid(row=0, column=0)
        self.btn_desc = ttk.Button(acciones, text="Descargar", style="Primary.TButton", command=self._descargar,
                                   image=self._icono("descargar", "#FFFFFF"), compound="left", state="disabled")
        self.btn_desc.pack(side="left")
        self.btn_cola = ttk.Button(acciones, text="Agregar a la cola", style="Ghost.TButton", command=self._encolar,
                                   image=self._icono("cola_mas", BLUE), compound="left", state="disabled")
        self.btn_cola.pack(side="left", padx=(s(8), 0))
        self.bar = ttk.Progressbar(pie, mode="indeterminate", style="GP.Horizontal.TProgressbar")
        self.bar.grid(row=0, column=1, sticky="ew", padx=s(16))
        self.btn_abrir = ttk.Button(pie, text="Abrir carpeta", style="Ghost.TButton", command=self._abrir_carpeta,
                                    image=self._icono("carpeta", BLUE), compound="left")
        self.btn_abrir.grid(row=0, column=3)
        self.btn_pend = ttk.Button(pie, text="Pendientes", style="Ghost.TButton", command=self._dialogo_pendientes,
                                   image=self._icono("pendientes", BLUE), compound="left")
        self.btn_pend.grid(row=0, column=2, padx=(0, s(8)))
        self.btn_pend.grid_remove()
        # panel de avance (solo visible en descargas de varios meses)
        self.panel = tk.Frame(pie, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        self.panel.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(s(10), 0))
        self.panel.columnconfigure(0, weight=1)
        self.lbl_prog = tk.Label(self.panel, text="", anchor="w", bg=SURF, fg=INK, font=(self.f_body, 11, "bold"))
        self.lbl_prog.grid(row=0, column=0, sticky="ew", padx=s(12), pady=(s(8), 0))
        self.btn_pausa = ttk.Button(self.panel, text="Pausar", style="Ghost.TButton", command=self._alternar_pausa,
                                   image=self._icono("pausa", BLUE), compound="left")
        self.btn_pausa.grid(row=0, column=1, padx=s(12), pady=(s(8), 0))
        self.mapa = tk.Canvas(self.panel, bg=SURF, highlightthickness=0, height=s(20))
        self.mapa.grid(row=1, column=0, columnspan=2, sticky="ew", padx=s(12), pady=s(6))
        self.mapa.bind("<Configure>", lambda e: self._dibujar())
        self.lbl_stats = tk.Label(self.panel, text="", anchor="w", justify="left", bg=SURF, fg=SOFT, font=(self.f_body, 9))
        self.lbl_stats.grid(row=2, column=0, columnspan=2, sticky="ew", padx=s(12), pady=(0, s(8)))
        self.cola_cv = tk.Canvas(self.panel, bg=SURF, highlightthickness=0, height=s(42))
        self.cola_cv.grid(row=3, column=0, columnspan=2, sticky="ew", padx=s(12), pady=(0, s(10)))
        self.cola_cv.grid_remove()
        self.panel.grid_remove()

        self.reg = reg = ttk.Frame(self, style="Bar.TFrame", padding=(s(24), 0, s(24), s(14)))
        reg.grid(row=3, column=0, sticky="ew")
        reg.columnconfigure(0, weight=1)
        self.txt = tk.Text(reg, height=5, state="disabled", wrap="word", bg=SURF, fg=INK, relief="flat",
                           font=(self.f_body, 9), padx=s(10), pady=s(6), highlightthickness=1,
                           highlightbackground=LINE, highlightcolor=LINE)
        sb = ttk.Scrollbar(reg, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.grid(row=0, column=0, sticky="ew")
        sb.grid(row=0, column=1, sticky="ns")
        self.txt.tag_configure("WARNING", foreground=AMBER)
        self.txt.tag_configure("ERROR", foreground=RED)
        self.txt.tag_configure("OK", foreground="#1B7F3B")
        self.txt.tag_configure("hora", foreground=SOFT)

    def _panel_estaciones(self, parent):
        s = self._s
        p = ttk.Frame(parent, style="Surf.TFrame", padding=(s(24), s(20), s(18), s(16)))
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1)
        top = ttk.Frame(p, style="Surf.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, text="Estación", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        self.lbl_cuenta = ttk.Label(top, text="Cargando...", style="Count.TLabel")
        self.lbl_cuenta.grid(row=0, column=1, sticky="e")
        self.btn_lista = ttk.Button(top, text="Actualizar listado", style="Chip.TButton",
                                    command=self._actualizar_estaciones,
                                    image=self._icono("refrescar", INK, self._s(13)), compound="left")
        self.btn_lista.grid(row=0, column=2, sticky="e", padx=(self._s(10), 0))

        self.var_buscar = tk.StringVar()
        self.e_buscar = ttk.Entry(p, textvariable=self.var_buscar, style="Search.TEntry", state="disabled")
        self.e_buscar.grid(row=1, column=0, sticky="ew", pady=(s(10), s(8)))
        self.e_buscar.bind("<FocusIn>", self._buscar_foco)
        self.e_buscar.bind("<FocusOut>", self._buscar_sin_foco)
        self.e_buscar.bind("<KeyRelease>", self._buscar_tecla)
        self.e_buscar.bind("<Down>", self._buscar_abajo)
        self.e_buscar.bind("<Return>", self._buscar_enter)
        self.e_buscar.bind("<Escape>", lambda e: self._buscar_limpiar())
        self._poner_ayuda()

        caja = ttk.Frame(p, style="Surf.TFrame")
        caja.grid(row=2, column=0, sticky="nsew")
        caja.columnconfigure(0, weight=1)
        caja.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(caja, columns=("marca", "codigo", "nombre", "estado"), show="headings", selectmode="browse",
                                 style="Tree.Treeview")
        self.tree.heading("marca", text="", anchor="center")
        self.tree.column("marca", width=s(34), stretch=False, anchor="center")
        self.tree.heading("codigo", text="Código", anchor="w")
        self.tree.heading("nombre", text="Nombre", anchor="w")
        self.tree.column("codigo", width=s(105), stretch=False, anchor="w")
        self.tree.column("nombre", width=s(260), anchor="w")
        self.tree.heading("estado", text="", anchor="center")
        self.tree.column("estado", width=s(30), stretch=False, anchor="center")
        self.tree.tag_configure("con", foreground="#1B7F3B")      # parámetros ya guardados en el equipo
        self.tree.tag_configure("sin", foreground=SOFT)
        self._guardadas = set()
        self.after(1500, self._vigilar_guardadas)
        sb = ttk.Scrollbar(caja, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._seleccion_arbol)
        self.tree.bind("<Button-1>", self._clic_arbol)
        self.tree.bind("<space>", self._espacio_arbol)
        self.lbl_vacio = ttk.Label(p, text="", style="Soft.TLabel", wraplength=s(380), justify="left")
        self.lbl_vacio.grid(row=3, column=0, sticky="w", pady=(s(6), 0))
        cesta = ttk.Frame(p, style="Surf.TFrame")
        cesta.grid(row=4, column=0, sticky="ew", pady=(s(8), 0))
        cesta.columnconfigure(0, weight=1)
        self.lbl_marcadas = ttk.Label(cesta, text="", style="Count.TLabel")
        self.lbl_marcadas.grid(row=0, column=0, sticky="w")
        self.btn_marcar = ttk.Button(cesta, text="Marcar las visibles", style="Chip.TButton",
                                     command=self._marcar_visibles)
        self.btn_marcar.grid(row=0, column=1, padx=(s(8), 0))
        self.btn_limpiar = ttk.Button(cesta, text="Limpiar", style="Chip.TButton", command=self._limpiar_marcas)
        self.btn_limpiar.grid(row=0, column=2, padx=(s(6), 0))
        self._texto_marcadas()
        return p

    def _panel_derecho(self, parent):
        s = self._s
        p = ttk.Frame(parent, style="Surf.TFrame", padding=(s(22), s(20), s(24), s(16)))
        p.columnconfigure(0, weight=1)
        p.rowconfigure(2, weight=1, minsize=s(150))

        # parámetros
        top = ttk.Frame(p, style="Surf.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, text="Parámetros", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        self.lbl_sel = ttk.Label(top, text="", style="Count.TLabel")
        self.lbl_sel.grid(row=0, column=1, sticky="e")
        fila_est = ttk.Frame(p, style="Surf.TFrame")
        fila_est.grid(row=1, column=0, sticky="ew", pady=(s(4), s(8)))
        fila_est.columnconfigure(0, weight=1)
        self.lbl_est = ttk.Label(fila_est, text="Elige una estación de la lista para ver sus parámetros.",
                                 style="Soft.TLabel", wraplength=s(330), justify="left")
        self.lbl_est.grid(row=0, column=0, sticky="w")
        self.btn_par = ttk.Button(fila_est, text="Actualizar", style="Chip.TButton", state="disabled",
                                  command=self._actualizar_parametros,
                                  image=self._icono("refrescar", INK, self._s(13)), compound="left")
        self.btn_par.grid(row=0, column=1, sticky="ne", padx=(s(10), 0))

        zona = ttk.Frame(p, style="Surf.TFrame")
        zona.grid(row=2, column=0, sticky="nsew")
        zona.columnconfigure(0, weight=1)
        zona.rowconfigure(1, weight=1)
        self.var_todos = tk.BooleanVar(value=False)
        self.chk_todos = ttk.Checkbutton(zona, text="Seleccionar todos", variable=self.var_todos,
                                         style="All.TCheckbutton", command=self._toggle_todos, state="disabled")
        self.chk_todos.grid(row=0, column=0, sticky="w")
        tk.Frame(zona, bg=LINE, height=1).grid(row=0, column=0, columnspan=2, sticky="sew")
        self.cv = tk.Canvas(zona, bg=SURF, highlightthickness=0, bd=0, height=s(120))
        self.sb_cv = ttk.Scrollbar(zona, command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb_cv.set)
        self.cv.grid(row=1, column=0, sticky="nsew", pady=(s(4), 0))
        self.sb_cv.grid(row=1, column=1, sticky="ns", pady=(s(4), 0))
        self.inner = ttk.Frame(self.cv, style="Surf.TFrame")
        self._win = self.cv.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self._win, width=e.width))
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", self._rueda))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))
        # varias estaciones: árbol estación -> parámetros, con casillas en ambos niveles
        self.arbol = ttk.Treeview(zona, show="tree", selectmode="none", style="Tree.Treeview")
        self.arbol.column("#0", stretch=True)
        self.arbol.tag_configure("est", font=(self.f_body, 10, "bold"))
        self.sb_arbol = ttk.Scrollbar(zona, command=self.arbol.yview)
        self.arbol.configure(yscrollcommand=self.sb_arbol.set)
        self.arbol.bind("<Button-1>", self._clic_param)
        self.mb_nombre = ttk.Menubutton(zona, text="Marcar un parámetro en todas ▾", style="Chip.TButton")
        self.menu_nombre = tk.Menu(self.mb_nombre, tearoff=False)
        self.mb_nombre.configure(menu=self.menu_nombre)
        self.mb_nombre.grid(row=0, column=0, sticky="e")
        self.mb_nombre.grid_remove()

        # periodo (tarjeta con el mismo borde de 1 px que usa el panel de avance, para delimitarla con claridad)
        tarj_per = tk.Frame(p, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        tarj_per.grid(row=3, column=0, sticky="ew", pady=(s(10), s(8)))
        tarj_per.columnconfigure(0, weight=1)
        cab_per = ttk.Frame(tarj_per, style="Surf.TFrame")
        cab_per.grid(row=0, column=0, sticky="ew", padx=s(14), pady=(s(8), s(4)))
        cab_per.columnconfigure(0, weight=1)
        ttk.Label(cab_per, text="Periodo", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        chips = ttk.Frame(cab_per, style="Surf.TFrame")
        chips.grid(row=0, column=1, sticky="e")
        for txt, dias in (("7 días", 7), ("30 días", 30), ("1 año", 365)):
            ttk.Button(chips, text=txt, style="Chip.TButton",
                       command=lambda d=dias: self._rango(d)).pack(side="left", padx=(s(6), 0))
        fila = ttk.Frame(tarj_per, style="Surf.TFrame")
        fila.grid(row=1, column=0, sticky="ew", padx=s(14), pady=(0, s(10)))
        hoy = date.today()
        ttk.Label(fila, text="Desde", style="Surf.TLabel").grid(row=0, column=0, padx=(0, s(6)))
        self.e_desde = self._fecha(fila, hoy - timedelta(days=7))
        self.e_desde.grid(row=0, column=1)
        ttk.Label(fila, text="Hasta", style="Surf.TLabel").grid(row=0, column=2, padx=(s(16), s(6)))
        self.e_hasta = self._fecha(fila, hoy)
        self.e_hasta.grid(row=0, column=3)

        # salida (misma tarjeta visual que "Periodo", para que ambas secciones se lean como un mismo grupo)
        tarj_sal = tk.Frame(p, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        tarj_sal.grid(row=4, column=0, sticky="ew")
        tarj_sal.columnconfigure(0, weight=1)
        ttk.Label(tarj_sal, text="Guardar en", style="H2.TLabel").grid(
            row=0, column=0, sticky="w", padx=s(14), pady=(s(8), s(4)))
        sal = ttk.Frame(tarj_sal, style="Surf.TFrame")
        sal.grid(row=1, column=0, sticky="ew", padx=s(14))
        sal.columnconfigure(0, weight=1)
        self.var_dir = tk.StringVar(value=str(config.DEFAULT_OUTPUT_DIR))
        ttk.Entry(sal, textvariable=self.var_dir).grid(row=0, column=0, sticky="ew")
        ttk.Button(sal, text="Examinar", style="Ghost.TButton", command=self._examinar,
                  image=self._icono("carpeta", BLUE), compound="left").grid(row=0, column=1, padx=(s(8), 0))
        fm = ttk.Frame(tarj_sal, style="Surf.TFrame")
        fm.grid(row=2, column=0, sticky="w", padx=s(14), pady=(s(6), s(2)))
        self.var_xlsx = tk.BooleanVar(value=True)
        self.var_csv = tk.BooleanVar(value=True)
        ttk.Checkbutton(fm, text="Excel (.xlsx)", variable=self.var_xlsx, style="Param.TCheckbutton").pack(side="left")
        ttk.Checkbutton(fm, text="CSV", variable=self.var_csv, style="Param.TCheckbutton").pack(
            side="left", padx=(s(12), 0))
        self._fila_s3(tarj_sal)
        return p

    def _rueda(self, e):
        if self.inner.winfo_reqheight() > self.cv.winfo_height():
            self.cv.yview_scroll(int(-e.delta / 120), "units")

    def _fecha(self, parent, valor):
        if DateEntry is not None:
            e = DateEntry(parent, width=11, date_pattern="dd/mm/yyyy", locale="es_CL", state="readonly",
                         background=BLUE, foreground="#FFFFFF", bordercolor=LINE, headersbackground=BG,
                         selectbackground=BLUE, normalbackground=SURF, weekendbackground=SURF,
                         othermonthbackground=BG, othermonthwebackground=BG)
            e.set_date(valor)
            # Con el tema "clam" (a diferencia del tema nativo de Windows), un ttk.Button sí toma el foco
            # de teclado al hacer clic. Eso dispara un <FocusOut> en el calendario desplegable y tkcalendar,
            # sin un "grab" propio, lo cierra de inmediato: el mes cambiaba por dentro pero el calendario ya
            # estaba oculto, así que parecía que los botones "<"/">" de mes y año no hacían nada. Quitarles
            # el foco evita el cierre sin tocar el resto del tema.
            for boton in (e._calendar._l_month, e._calendar._r_month, e._calendar._l_year, e._calendar._r_year):
                boton.configure(takefocus=0)
            return e
        var = tk.StringVar(value=valor.strftime(FMT))
        e = ttk.Entry(parent, width=12, textvariable=var)
        e.var = var
        return e

    def _poner_fecha(self, w, d):
        if DateEntry is not None and isinstance(w, DateEntry):
            w.set_date(d)
        else:
            w.var.set(d.strftime(FMT))

    def _leer_fecha(self, w, nombre):
        try:
            if DateEntry is not None and isinstance(w, DateEntry):
                return w.get_date()
            return datetime.strptime(w.var.get().strip(), FMT).date()
        except ValueError:
            raise ValueError(f"La fecha '{nombre}' no es válida. Use el formato dd/mm/aaaa.")

    def _rango(self, dias):
        hoy = date.today()
        self._poner_fecha(self.e_hasta, hoy)
        self._poner_fecha(self.e_desde, hoy - timedelta(days=dias))

    # ----------------------------------------------------------- utilidades
    def _log(self, texto, nivel="INFO"):
        self.txt.configure(state="normal")
        self.txt.insert("end", f"{datetime.now():%H:%M:%S}  ", "hora")
        self.txt.insert("end", f"{texto}\n", nivel)
        self.txt.see("end")
        self.txt.configure(state="disabled")

    @property
    def busy(self):
        return self._tareas > 0

    _descargando = False
    _cancelar = None
    _pausa = None
    _bloques = ()
    _estado = ()
    _tick_id = None
    _job = None
    _dlg = None
    _cola_activa = False
    _cola_hechos = ()

    def _enviar(self, fn):
        self._tareas += 1
        self._refrescar()
        self.pool.submit(fn)

    def _terminar_tarea(self):
        self._tareas = max(0, self._tareas - 1)
        self._refrescar()

    def _conteo(self):
        """(parámetros marcados, parámetros disponibles); en modo varias, sumando todas las estaciones."""
        if self.multi:
            return (sum(len(v) for v in self.sel_multi.values()), sum(len(v) for v in self.par_multi.values()))
        return sum(v.get() for v in self.vars), len(self.vars)

    def _refrescar(self):
        """Habilita o bloquea controles según el estado y actualiza el texto del botón."""
        n, total = self._conteo()
        self.lbl_sel.configure(text=f"{n} de {total} seleccionados" if total else "")
        self.var_todos.set(total > 0 and n == total)
        lista = total > 0
        self.chk_todos.configure(state="normal" if lista and not self.busy else "disabled")
        for w in self.inner.winfo_children():
            w.configure(state="disabled" if self.busy else "normal")
        self.btn_lista.configure(state="disabled" if self.busy or not self.stations else "normal")
        self.btn_par.configure(state="normal" if self.station is not None and not self.busy else "disabled")
        etiqueta = f"{len(self.multi)} estaciones, " if self.multi else ""
        puede = lista and n > 0 and not self.busy
        self.btn_cola.configure(state="normal" if puede else "disabled")
        if self._descargando:
            self.btn_desc.configure(state="normal", text="Cancelar", image=self._icono("cancelar", "#FFFFFF"))
        else:
            self.btn_desc.configure(
                state="normal" if puede else "disabled", image=self._icono("descargar", "#FFFFFF"),
                text="Descargar" if n == 0 else f"Descargar {etiqueta}{n} parámetro{'s' if n != 1 else ''}")
        if self._descargando:
            pass                                   # la barra la maneja el avance por bloques
        elif self.busy:
            self.bar.configure(mode="indeterminate")
            self.bar.start(12)
        else:
            self.bar.stop()
            self.bar.configure(mode="determinate", value=0)

    def _examinar(self):
        d = filedialog.askdirectory(initialdir=self.var_dir.get() or str(Path.home()))
        if d:
            self.var_dir.set(d)

    def _abrir_carpeta(self):
        d = Path(self.var_dir.get())
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(d)

    def _get_client(self):
        if self.client is None:
            self.client = SniaClient()
        return self.client

    # ------------------------------------------------- 1) lista de estaciones
    def _iniciar(self):
        """Arranca con el listado guardado (sin conectarse). Solo si no existe lo pide al SNIA."""
        guardado = self.cat.estaciones()
        if guardado:
            self._recibir_estaciones(*guardado)
            self._log(f"Listado guardado cargado: {_miles(len(guardado[0]))} estaciones "
                      f"({catalog.formato_fecha(guardado[1])}). No se consultó el SNIA.")
            self._refrescar()
        else:
            self._cargar_estaciones()

    def _actualizar_estaciones(self):
        self._log("Actualizando el listado de estaciones desde el SNIA...")
        self._cargar_estaciones()

    def _cargar_estaciones(self):
        self.e_buscar.configure(state="disabled")
        self.lbl_cuenta.configure(text="Cargando...")
        self.lbl_vacio.configure(text="Conectando con el SNIA...")

        def tarea():
            try:
                lista = self._get_client().list_stations()
                try:
                    fecha = self.cat.guardar_estaciones(lista)
                except OSError as e:
                    self.q.put(("log", "WARNING", f"No se pudo guardar el listado en el equipo: {e}"))
                    fecha = datetime.now().isoformat(timespec="seconds")
                self.q.put(("stations", lista, fecha))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error_lista", f"No se pudo cargar la lista de estaciones: {e}"))
        self._enviar(tarea)

    def _actualizar_info(self):
        if self.tree.get_children():
            self.lbl_vacio.configure(text=self._info_catalogo())

    def _info_catalogo(self):
        n = len(self.cat.con_parametros() & set(self.stations))
        return (f"Listado del {catalog.formato_fecha(self.fecha_est)}. "
                f"Parámetros guardados: {_miles(n)} de {_miles(len(self.stations))}.")

    def _recibir_estaciones(self, lista, fecha):
        self.stations = {s.codigo: s for s in lista}
        self.norm = {c: _norm(s.texto) for c, s in self.stations.items()}
        self.fecha_est = fecha
        self.e_buscar.configure(state="normal")
        self._filtrar()
        self._filtrar_mapa()

    def _mostrar_estaciones(self, codigos):
        self._silencio = True
        self.tree.delete(*self.tree.get_children())
        for c in codigos:
            st = self.stations[c]
            nombre = st.texto[len(c):].strip() or st.texto
            self.tree.insert("", "end", iid=c, values=(self._casilla(c), c, nombre, self._punto(c)),
                             tags=("con" if c in self._guardadas else "sin",))
        visibles = set(self.tree.get_children())
        if self.station and self.station.codigo in visibles and not self.marcadas:
            self.tree.selection_set(self.station.codigo)
            self.tree.see(self.station.codigo)
        self._silencio = False
        total = len(self.stations)
        self.lbl_cuenta.configure(text=f"{_miles(len(codigos))} de {_miles(total)}" if len(codigos) != total
                                  else f"{_miles(total)} estaciones")
        self.lbl_vacio.configure(
            text=self._info_catalogo() if codigos else "Ninguna estación coincide. Prueba con otro código o nombre.")

    # -- buscador
    def _poner_ayuda(self):
        self._ph = True
        self.var_buscar.set("Buscar por código o nombre, por ejemplo: pupio")
        self.e_buscar.configure(foreground=SOFT)

    def _buscar_foco(self, _e):
        if self._ph:
            self._ph = False
            self.var_buscar.set("")
            self.e_buscar.configure(foreground=INK)

    def _buscar_sin_foco(self, _e):
        if not self.var_buscar.get().strip():
            self._poner_ayuda()

    def _buscar_limpiar(self):
        self._ph = False
        self.var_buscar.set("")
        self._filtrar()

    def _buscar_tecla(self, e):
        if e.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Shift_L", "Shift_R", "Left", "Right"):
            return
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(150, self._filtrar)        # espera a que termines de escribir

    def _filtrar(self):
        self._timer = None
        if not self.stations:
            return
        terminos = [] if self._ph else _norm(self.var_buscar.get()).split()
        codigos = [c for c in self.stations if all(t in self.norm[c] for t in terminos)]
        self._mostrar_estaciones(codigos)

    def _buscar_abajo(self, _e):
        hijos = self.tree.get_children()
        if hijos:
            self.tree.focus_set()
            if not self.tree.selection():
                self.tree.selection_set(hijos[0])
            self.tree.focus(self.tree.selection()[0])
        return "break"

    def _buscar_enter(self, _e):
        if self._timer:
            self.after_cancel(self._timer)
            self._filtrar()
        hijos = self.tree.get_children()
        if hijos:
            self.tree.selection_set(hijos[0])
            self.tree.see(hijos[0])
        return "break"

    def _seleccion_arbol(self, _e):
        if self._silencio or self.marcadas:        # con estaciones marcadas, el panel sigue a las marcadas
            return
        sel = self.tree.selection()
        if sel:
            self.multi = []
            self._elegir_estacion(sel[0])

    # -- estaciones marcadas (la "cesta" para descargar varias o preparar la cola)
    def _punto(self, codigo):
        return "●" if codigo in self._guardadas else "○"

    def _vigilar_guardadas(self):
        """Indicador al final de cada fila: ● verde = parámetros ya guardados; ○ gris = aún no consultados."""
        try:
            actual = set(self.cat.con_parametros())
            if actual != self._guardadas:
                cambiadas = actual ^ self._guardadas
                self._guardadas = actual
                for c in cambiadas:
                    if self.tree.exists(c):
                        self.tree.set(c, "estado", self._punto(c))
                        self.tree.item(c, tags=("con" if c in actual else "sin",))
        finally:
            self.after(1500, self._vigilar_guardadas)

    def _casilla(self, codigo):
        return "☑" if codigo in self.marcadas else "☐"

    def _clic_arbol(self, e):
        if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) == "#1":
            fila = self.tree.identify_row(e.y)
            if fila:
                self._alternar_marca(fila)
            return "break"

    def _espacio_arbol(self, _e):
        sel = self.tree.selection()
        if sel:
            self._alternar_marca(sel[0])
        return "break"

    def _alternar_marca(self, codigo):
        if codigo in self.marcadas:
            del self.marcadas[codigo]
        else:
            self.marcadas[codigo] = None
        self._cambio_marcas()

    def _marcar_visibles(self):
        for c in self.tree.get_children():
            self.marcadas.setdefault(c, None)
        self._cambio_marcas()

    def _limpiar_marcas(self):
        self.marcadas.clear()
        self._cambio_marcas()

    def _texto_marcadas(self):
        n = len(self.marcadas)
        self.lbl_marcadas.configure(
            text=(f"{n} {'estaciones' if n != 1 else 'estación'} marcada{'s' if n != 1 else ''}" if n else
                  "Marca con ☐ las estaciones; se mantienen al cambiar la búsqueda."))
        self.btn_limpiar.configure(state="normal" if n else "disabled")

    def _cambio_marcas(self):
        for c in self.tree.get_children():
            self.tree.set(c, "marca", self._casilla(c))
        self._texto_marcadas()
        if self._multi_id is not None:
            self.after_cancel(self._multi_id)
        self._multi_id = self.after(450, self._aplicar_marcas)     # espera a que termine de marcar

    def _aplicar_marcas(self):
        self._multi_id = None
        codigos = list(self.marcadas)
        if len(codigos) >= 2:
            self._elegir_varias(codigos)
        elif len(codigos) == 1:
            self.multi = []
            self._elegir_estacion(codigos[0])
        else:                                       # sin marcas: el panel queda vacío
            self.multi, self.station = [], None
            self._modo_panel(False)
            self.params, self.vars = [], []
            for w in self.inner.winfo_children():
                w.destroy()
            self._token += 1
            self.lbl_est.configure(text="Elige una estación de la lista para ver sus parámetros.")
            self._refrescar()

    def _elegir_varias(self, codigos):
        """Varias estaciones: se muestran los parámetros por nombre (unión) y, a cada estación, se le piden
        solo los que tenga. Las estaciones sin parámetros guardados se consultan al SNIA (solo esas)."""
        if self.busy:
            self._multi_id = self.after(500, self._aplicar_marcas)
            return
        self.multi = [self.stations[c] for c in codigos if c in self.stations]
        self.station = None
        self.params, self.vars = [], []
        self._modo_panel(True)
        self.par_multi, self.sel_multi = {}, {}
        self.arbol.delete(*self.arbol.get_children())
        for w in self.inner.winfo_children():
            w.destroy()
        self._token += 1
        token = self._token
        faltan = [st for st in self.multi if self.cat.parametros(st.codigo) is None]
        if len(faltan) > 10 and not messagebox.askyesno(
                "Consultar al SNIA",
                f"Para {len(faltan)} de las {len(self.multi)} estaciones elegidas aún no se guardan sus parámetros. "
                "Se consultarán al SNIA una por una (puede tardar). ¿Continuar?"):
            self.multi = []
            self._modo_panel(False)
            self.lbl_est.configure(text="Elige una estación de la lista para ver sus parámetros.")
            self._refrescar()
            return
        if not faltan:
            self._llenar_multi()
            self._refrescar()
            return
        self.lbl_est.configure(text=f"{len(self.multi)} estaciones elegidas\nConsultando parámetros al SNIA "
                                    f"({len(faltan)} por consultar)...")

        def tarea():
            for i, st in enumerate(faltan, start=1):
                if token != self._token:           # cambió la selección: no se sigue consultando
                    break
                try:
                    params = self._get_client().list_parameters(st)
                    self.cat.guardar_parametros(st.codigo, params)
                    self.q.put(("log", "INFO", f"Parámetros guardados: {st.texto} ({i} de {len(faltan)})."))
                except Exception as e:  # noqa: BLE001
                    self.q.put(("log", "WARNING", f"No se pudieron cargar los parámetros de {st.codigo}: {e}"))
            self.q.put(("params_multi", token))
        self._enviar(tarea)

    def _modo_panel(self, varias):
        """Alterna entre la lista simple de parámetros (una estación) y el árbol por estación (varias)."""
        if varias:
            self.cv.grid_remove()
            self.sb_cv.grid_remove()
            self.arbol.grid(row=1, column=0, sticky="nsew", pady=(self._s(4), 0))
            self.sb_arbol.grid(row=1, column=1, sticky="ns", pady=(self._s(4), 0))
            self.mb_nombre.grid()
        else:
            self.arbol.grid_remove()
            self.sb_arbol.grid_remove()
            self.mb_nombre.grid_remove()
            self.cv.grid()
            self.sb_cv.grid()
            self.par_multi, self.sel_multi = {}, {}

    def _llenar_multi(self):
        """Árbol estación -> parámetros: el usuario elige qué parámetro quiere de cada estación."""
        self._modo_panel(True)
        self.par_multi, self.sel_multi = {}, {}
        self.arbol.delete(*self.arbol.get_children())
        self.params, self.vars = [], []
        nombres = {}
        for st in self.multi:
            g = self.cat.parametros(st.codigo)
            ps = list(g[0]) if g else []
            self.par_multi[st.codigo] = ps
            self.sel_multi[st.codigo] = {p.value for p in ps}           # al inicio, todo marcado
            for p in ps:
                nombres.setdefault(p.etiqueta, 0)
                nombres[p.etiqueta] += 1
        total = sum(len(v) for v in self.par_multi.values())
        for st in self.multi:
            self.arbol.insert("", "end", iid=st.codigo, text="", open=total <= 45, tags=("est",))
            for p in self.par_multi[st.codigo]:
                self.arbol.insert(st.codigo, "end", iid=f"{st.codigo}|{p.value}", text="")
        self._glifos_arbol()
        self.menu_nombre.delete(0, "end")
        for et in sorted(nombres, key=str.lower):
            self.menu_nombre.add_command(label=f"{et}   (en {nombres[et]} de {len(self.multi)})",
                                         command=lambda e=et: self._marcar_nombre(e))
        sin = [st.codigo for st in self.multi if not self.par_multi[st.codigo]]
        aviso = f" Sin parámetros: {', '.join(sin[:4])}{'...' if len(sin) > 4 else ''}." if sin else ""
        self.lbl_est.configure(text=f"{len(self.multi)} estaciones marcadas. Elige qué parámetros bajar de cada "
                                    f"una; se guarda un archivo por estación.{aviso}")

    def _glifos_arbol(self):
        for st in self.multi:
            ps, sel = self.par_multi.get(st.codigo, []), self.sel_multi.get(st.codigo, set())
            g = "☐" if not sel else "☑" if len(sel) == len(ps) else "◪"
            cuenta = f"  ({len(sel)}/{len(ps)})" if ps else "  (sin parámetros)"
            self.arbol.item(st.codigo, text=f" {g}  {st.texto}{cuenta}")
            for p in ps:
                self.arbol.item(f"{st.codigo}|{p.value}", text=f" {'☑' if p.value in sel else '☐'}  {p.etiqueta}")
        self._refrescar()

    def _clic_param(self, e):
        if self.busy:
            return "break"
        fila = self.arbol.identify_row(e.y)
        if not fila or "indicator" in self.arbol.identify_element(e.x, e.y):
            return None                                   # la flecha de abrir/cerrar sigue su curso
        if "|" in fila:
            cod, val = fila.split("|", 1)
            self.sel_multi[cod] ^= {val}
        else:
            ps = self.par_multi.get(fila, [])
            if len(self.sel_multi[fila]) == len(ps):
                self.sel_multi[fila] = set()
            else:
                self.sel_multi[fila] = {p.value for p in ps}
        self._glifos_arbol()
        return "break"

    def _marcar_nombre(self, etiqueta):
        """Marca (o, si ya está en todas, desmarca) ese parámetro en todas las estaciones que lo tengan."""
        tienen = [(c, p.value) for c, ps in self.par_multi.items() for p in ps if p.etiqueta == etiqueta]
        todos = all(v in self.sel_multi[c] for c, v in tienen)
        for c, v in tienen:
            (self.sel_multi[c].discard if todos else self.sel_multi[c].add)(v)
        self._glifos_arbol()

    # ---------------------------------------- 2) parámetros (lista dependiente)
    def _actualizar_parametros(self):
        if self.station:
            self._log(f"Actualizando los parámetros de {self.station.codigo} desde el SNIA...")
            self._elegir_estacion(self.station.codigo, forzar=True)

    def _elegir_estacion(self, codigo, forzar=False):
        st = self.stations.get(codigo)
        if st is None or (st == self.station and not forzar):
            return
        self.station = st
        self._modo_panel(False)
        self.params = []
        self.vars = []
        for w in self.inner.winfo_children():
            w.destroy()
        self._token += 1
        token = self._token
        guardado = None if forzar else self.cat.parametros(codigo)
        if guardado:                                   # ya está en el equipo: no se consulta el SNIA
            self._llenar_parametros(*guardado)
            self._refrescar()
            return
        self.lbl_est.configure(text=f"{st.texto}\nConsultando parámetros al SNIA...")

        def tarea():
            try:
                params = self._get_client().list_parameters(st)
                try:
                    fecha = self.cat.guardar_parametros(st.codigo, params)
                except OSError as e:
                    self.q.put(("log", "WARNING", f"No se pudo guardar los parámetros en el equipo: {e}"))
                    fecha = datetime.now().isoformat(timespec="seconds")
                self.q.put(("params", token, params, fecha))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error", f"No se pudieron cargar los parámetros de {st.codigo}: {e}"))
        self._enviar(tarea)

    def _llenar_parametros(self, params, fecha):
        self.params = params
        self.vars = []
        for p in params:
            v = tk.BooleanVar(value=True)
            v.trace_add("write", lambda *_: self._refrescar())
            self.vars.append(v)
            ttk.Checkbutton(self.inner, text=p.etiqueta, variable=v, style="Param.TCheckbutton").pack(
                anchor="w", fill="x")
        self._poner_texto_est(fecha)
        self.cv.yview_moveto(0)

    def _poner_texto_est(self, fecha):
        aviso = " Estación no satelital (DL): sus datos tienen 2 a 3 meses de retraso." if self.station.es_dl else ""
        if not self.params:
            self.lbl_est.configure(text=f"{self.station.texto}\nEl SNIA no muestra parámetros para esta estación.")
            return
        self.lbl_est.configure(text=f"{self.station.texto}\n{len(self.params)} parámetros, guardados el "
                                    f"{catalog.formato_fecha(fecha)}.{aviso}")

    # ------------------------------------------------------------ 3) descarga
    def _validar(self):
        """Lee y valida el formulario. Devuelve (parámetros, desde, hasta, carpeta, excel, csv, s3) o None.
        `s3` es None o {código de estación: nombre en la base} cuando está marcado «Enviar también a S3»."""
        if self.multi:
            sel = [p for c, ps in self.par_multi.items() for p in ps if p.value in self.sel_multi.get(c, ())]
        else:
            sel = [p for p, v in zip(self.params, self.vars) if v.get()]
        try:
            ini = self._leer_fecha(self.e_desde, "Desde")
            fin = self._leer_fecha(self.e_hasta, "Hasta")
        except ValueError as e:
            return self._aviso("Revisa las fechas", str(e))
        if not sel:
            return self._aviso("Falta elegir parámetros", "Marca al menos un parámetro.")
        if ini > fin:
            return self._aviso("Revisa las fechas", "La fecha 'Desde' no puede ser posterior a 'Hasta'.")
        carpeta, excel, csv = self.var_dir.get().strip(), self.var_xlsx.get(), self.var_csv.get()
        s3 = None
        if self.var_s3.get():
            if not s3envio.cargar_config().completa:
                self._dialogo_s3()
            if not s3envio.cargar_config().completa:
                return self._aviso("Falta configurar S3", "Completa la configuración de S3 (botón «Configurar S3») "
                                                          "o desmarca «Enviar también a S3».")
            if not self.multi and not s3envio.se_guarda_en_bd(sel):
                return self._aviso("Nada que enviar a S3", "Ninguno de los parámetros marcados se guarda en la base "
                                   "de datos: solo se envían nivel, temperatura del agua, caudal, conductividad y pH."
                                   "\n\nMarca alguno de ellos o desmarca «Enviar también a S3».")
            s3 = self._s3_nombres(self.multi if self.multi else [self.station])
            if s3 is None:
                return None
        if not (excel or csv or s3):
            return self._aviso("Falta elegir el formato", "Marca Excel, CSV, S3 o varios.")
        if not carpeta:
            return self._aviso("Falta la carpeta", "Indica dónde guardar los archivos.")
        return sel, ini, fin, carpeta, excel, csv, s3

    def _trabajos_multi(self, datos):
        """Un trabajo por estación elegida, con los parámetros marcados que cada una tenga."""
        _sel, ini, fin, carpeta, excel, csv, s3 = datos
        trabajos = []
        for st in self.multi:
            propios = [p for p in self.par_multi.get(st.codigo, []) if p.value in self.sel_multi.get(st.codigo, ())]
            if not propios:
                self._log(f"{st.texto}: sin parámetros elegidos; se omite.", "INFO")
                continue
            try:
                trabajos.append(jobs.Trabajo.nuevo(st, propios, ini, fin, carpeta, excel, csv,
                                                   s3=self._s3_de(s3, st)))
            except OSError as e:
                messagebox.showerror("No se pudo agregar", f"No se pudo guardar el trabajo de {st.codigo}: {e}")
                break
        return trabajos

    def _encolar(self):
        """Deja la descarga en la cola (sin iniciarla) para elegir otra estación y lanzar todo junto después."""
        datos = self._validar()
        if datos is None:
            return
        if self.multi:
            t = self._trabajos_multi(datos)
            if t:
                self._log(f"En cola: {len(t)} estaciones. Se inician desde «Pendientes» con «Iniciar cola».", "OK")
                self._actualizar_pend()
                self._limpiar_marcas()                 # queda lista la cesta para preparar otra tanda
            return
        sel, ini, fin, carpeta, excel, csv, s3 = datos
        try:
            t = jobs.Trabajo.nuevo(self.station, sel, ini, fin, carpeta, excel, csv, s3=self._s3_de(s3, self.station))
        except OSError as e:
            return messagebox.showerror("No se pudo agregar", f"No se pudo guardar el trabajo: {e}")
        self._log(f"En cola: {self.station.texto}, del {ini:%d/%m/%Y} al {fin:%d/%m/%Y} ({t.total} "
                  f"bloque{'s' if t.total != 1 else ''}). Se inicia desde «Pendientes» con «Iniciar cola».", "OK")
        self._actualizar_pend()

    def _descargar(self):
        if self._descargando:                      # el botón hace de "Cancelar" mientras se descarga
            if messagebox.askyesno("Cancelar descarga", "¿Detener la descarga?\nSe guardará lo ya descargado "
                                                         "y el trabajo quedará en «Pendientes» para "
                                                         "continuarlo más tarde."):
                self._cola_activa = False
                self._cancelar.set()
                self.btn_desc.configure(state="disabled", text="Cancelando...")
            return
        datos = self._validar()
        if datos is None:
            return
        if self.multi:
            return self._descargar_varias(datos)
        sel, ini, fin, carpeta, excel, csv, s3 = datos
        st = self.station
        s3_st = self._s3_de(s3, st)
        n_bloques = len(blocks.bloques(ini, fin))
        if n_bloques > 12:
            minutos = max(1, round(n_bloques * 8 * ((len(sel) - 1) // config.MAX_PARAMS_PER_QUERY + 1) / 60))
            if not messagebox.askyesno(
                    "Periodo largo",
                    f"El periodo se descargará en {n_bloques} bloques mensuales y puede tardar unos {minutos} "
                    "minutos (según el SNIA). Podrás ver el avance y cancelar en cualquier momento; todo se "
                    "unirá en un solo archivo.\n\n¿Continuar?"):
                return
        job = None
        if n_bloques > 1:                          # se guarda mes a mes para poder reanudar si se cierra la app
            try:
                job = jobs.Trabajo.nuevo(st, sel, ini, fin, carpeta, excel, csv, s3=s3_st)
            except OSError as e:
                self._log(f"No se pudo preparar el guardado para reanudar ({e}); la descarga sigue sin esa opción.",
                          "WARNING")
        self._lanzar(st, sel, ini, fin, carpeta, excel, csv, job, s3=s3_st)

    def _descargar_varias(self, datos):
        """Crea un trabajo por estación y los descarga uno tras otro (un archivo por estación)."""
        n_bloques = len(blocks.bloques(datos[1], datos[2]))
        if not messagebox.askyesno(
                "Varias estaciones",
                f"Se descargarán {len(self.multi)} estaciones, una tras otra ({n_bloques} bloque"
                f"{'s' if n_bloques != 1 else ''} mensual{'es' if n_bloques != 1 else ''} cada una), y se "
                "guardará un archivo por estación. Podrás pausar o cancelar; lo descargado queda en «Pendientes».\n\n"
                "¿Continuar?"):
            return
        nuevos = self._trabajos_multi(datos)
        if not nuevos:
            return messagebox.showwarning("Nada que descargar", "Ninguna estación tiene los parámetros marcados.")
        propios = {t.id for t in nuevos}
        self._cola_activa = True
        self._cola_hechos = {t.id for t in self._pendientes() if t.id not in propios}   # no toca otros pendientes
        self._armar_lote(nuevos)
        self._log(f"Descargando {len(nuevos)} estaciones, una tras otra.", "OK")
        self._actualizar_pend()
        self._siguiente_cola()

    def _lanzar(self, st, sel, ini, fin, carpeta, excel, csv, job=None, s3=None):
        """Inicia la descarga; si `job` ya trae meses guardados, los salta y sigue desde el primero que falta.
        `s3` ({"nombre_bd": ...}) pide enviar también al bucket; si hay `job`, se toma de lo guardado en él."""
        s3 = s3 or (job.meta.get("s3") if job is not None else None)
        f_ini, f_fin = ini.strftime(FMT), fin.strftime(FMT)
        n_bloques = len(blocks.bloques(ini, fin))
        self._job = job
        self._log(("Reanudando" if job is not None and job.hechos else "Descargando")
                  + f" {st.texto}: {len(sel)} parámetro(s), del {f_ini} al {f_fin}"
                  + (f" en {n_bloques} bloques mensuales" if n_bloques > 1 else "")
                  + (f" ({job.hechos} ya descargados)" if job is not None and job.hechos else ""))
        self._cancelar = threading.Event()
        self._pausa = threading.Event()
        cancelar, pausa = self._cancelar, self._pausa
        self._t_inicio = time.time()
        self._filas_acum = 0
        self._t_pausa_ini, self._pausado_total, self._t_bloque, self._seg = None, 0.0, None, []
        self._pausando = False
        self._lote_activo(job)
        if n_bloques > 1 or len(self._lote) > 1:
            self._descargando = True
            self._bloques = blocks.bloques(ini, fin)
            self._estado = ["pend"] * n_bloques
            self.bar.stop()
            self.bar.configure(mode="determinate", maximum=1000, value=0)
            self.btn_pausa.configure(text="Pausar", image=self._icono("pausa", BLUE))
            self.lbl_prog.configure(text="Preparando la descarga..." if not (job and job.hechos) else
                                    f"Reanudando: {job.hechos} de {n_bloques} meses ya descargados")
            self.lbl_stats.configure(text="")
            self.panel.grid()
            self.reg.grid_remove()          # el panel de avance ocupa su lugar
            self._dibujar()
            self._tick()

        def tarea():
            try:
                def al_abrir_estacion(frescos):
                    """El SNIA entrega aquí los parámetros vigentes de la estación: se aprovechan para el catálogo."""
                    antes = self.cat.parametros(st.codigo)
                    cambio = antes is not None and [p.value for p in antes[0]] != [p.value for p in frescos]
                    try:
                        fecha = self.cat.guardar_parametros(st.codigo, frescos)
                    except OSError:
                        return
                    self.q.put(("params_ok", st.codigo, fecha, cambio))

                def al_bloque(fase, i, total, et, filas, seg):
                    self.q.put(("bloque", fase, i, total, et, filas, seg))

                res = blocks.descargar(
                    self._get_client(), st, sel, ini, fin, on_bloque=al_bloque, cancelado=cancelar.is_set, pausado=pausa.is_set, job=job,
                    on_parametros=al_abrir_estacion,
                    on_query=lambda n, t: self.q.put(("log", "INFO", f"Consulta {n} de {t}...")))
                if job is not None and job.conservar and res.cancelado:
                    return                         # se cerró la aplicación: todo queda guardado para reanudar
                if res.df is None or res.df.empty:
                    if res.fallidos:
                        raise ScrapeError(res.fallidos[0][1])
                    if res.cancelado:
                        if job is not None:
                            job.eliminar()
                        self.q.put(("done", [], 0, ["Descarga cancelada: no alcanzó a descargarse ningún mes."]))
                        return
                    raise ScrapeError("El SNIA no tiene mediciones de esos parámetros en el periodo pedido.")
                avisos, notas = [], []
                hasta = res.hasta if res.cancelado else fin
                if res.cancelado:
                    avisos.append(f"Descarga cancelada: se guardó hasta el {res.hasta.strftime(FMT)}.")
                    notas.append(f"Descarga cancelada; datos solo hasta el {res.hasta.strftime(FMT)}.")
                if res.sin_datos and res.total > 1:
                    avisos.append(f"Sin mediciones en {len(res.sin_datos)} mes(es): {', '.join(res.sin_datos[:6])}"
                                  + ("..." if len(res.sin_datos) > 6 else "") + ".")
                    notas.append("Meses sin mediciones: " + ", ".join(res.sin_datos) + ".")
                if res.fallidos:
                    lista = ", ".join(e for e, _ in res.fallidos)
                    avisos.append(f"No se pudieron descargar {len(res.fallidos)} mes(es): {lista}. "
                                  + ("Podrás reintentarlos desde «Pendientes»." if job is not None
                                     else "Vuelve a pedir ese periodo para completarlos."))
                    notas.append("Meses que fallaron y NO están en el archivo: " + lista + ".")
                self.q.put(("log", "INFO", "Guardando archivos..."))
                archivos, filas = exporter.save(res.df, st, sel, f_ini, hasta.strftime(FMT), carpeta, excel=excel,
                                                csv=csv, notas=" ".join(notas) or None)
                if s3 and res.cancelado:
                    avisos.append("No se envió a S3 porque cancelaste; se enviará al completar el trabajo.")
                elif s3:
                    try:
                        self.q.put(("log", "INFO", "Enviando a S3..."))
                        env = s3envio.enviar_df(
                            res.df, s3["nombre_bd"], carpeta, cancelado=cancelar.is_set,
                            on_estado=lambda t: self.q.put(("estado", t)))
                        nivel, texto = s3envio.resumen(env)
                        self.q.put(("log", nivel, texto))
                        archivos = list(archivos) + env.copias
                    except s3envio.EnvioError as e:
                        avisos.append(f"No se pudo enviar a S3: {e} Lo descargado quedó guardado en tu equipo.")
                    except Exception as e:  # noqa: BLE001 - un fallo del envío no debe perder lo ya descargado
                        avisos.append(f"No se pudo enviar a S3 ({type(e).__name__}: {e}). "
                                      "Lo descargado quedó guardado en tu equipo.")
                if job is not None:
                    if res.cancelado or res.fallidos:
                        avisos.append("El trabajo quedó en «Pendientes»: reanúdalo para completar lo que falta.")
                    else:
                        job.eliminar()             # terminó completo y el archivo final ya está guardado
                self.q.put(("done", archivos, filas, avisos))
            except (ScrapeError, OSError, ValueError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error", f"Error inesperado: {type(e).__name__}: {e}"))
        self._enviar(tarea)

    def _toggle_todos(self):
        marcar = self.var_todos.get()
        if self.multi:
            for c, ps in self.par_multi.items():
                self.sel_multi[c] = {p.value for p in ps} if marcar else set()
            return self._glifos_arbol()
        for v in self.vars:
            v.set(marcar)

    # ------------------------------------------------------- cola de mensajes
    def _poll(self):
        try:
            while True:
                self._atender(self.q.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _atender(self, msg):
        tipo = msg[0]
        if tipo == "log":
            self._log(msg[2], msg[1])
        elif tipo == "estado":                   # avance del envío a S3 (el registro está oculto durante la descarga)
            if self._descargando:
                self._titulo(msg[1])
        elif tipo == "stations":
            self._terminar_tarea()
            self._recibir_estaciones(msg[1], msg[2])
            self._log(f"Listado actualizado: {_miles(len(msg[1]))} estaciones.", "OK")
        elif tipo == "params":
            self._terminar_tarea()
            if msg[1] == self._token:          # si ya cambiaste de estación, se descarta
                self._llenar_parametros(msg[2], msg[3])
                self._refrescar()
                self._actualizar_info()
        elif tipo == "params_multi":
            self._terminar_tarea()
            if msg[1] == self._token and self.multi:
                self._llenar_multi()
                self._refrescar()
        elif tipo == "params_ok":
            _, codigo, fecha, cambio = msg
            if cambio:
                self._log(f"Los parámetros de {codigo} cambiaron en el SNIA: el catálogo quedó actualizado. "
                          "Vuelve a elegir la estación para ver la lista nueva.", "WARNING")
            elif self.station and self.station.codigo == codigo:
                self._poner_texto_est(fecha)
            self._actualizar_info()
        elif tipo == "bloque":
            self._avance(*msg[1:])
        elif tipo == "done":
            self._lote_cerrar(tipo)
            self._fin_descarga()
            self._terminar_tarea()
            for a in msg[3]:
                self._log(a, "WARNING")
            for a in msg[1]:
                self._log(f"Guardado: {a}", "OK")
            if msg[1]:
                self._log(f"Listo: {_miles(msg[2])} filas.", "OK")
            self._siguiente_cola()
        elif tipo in ("mapa_coord", "mapa_error", "tesela"):
            self._mapa_resultado(msg)
        elif tipo in ("analisis_ok", "analisis_error"):
            self._analisis_resultado(msg)
        elif tipo in ("error", "error_lista"):
            self._lote_cerrar("error")
            self._fin_descarga()
            self._terminar_tarea()
            self._log(msg[1], "ERROR")
            if tipo == "error_lista":
                self.lbl_cuenta.configure(text="Sin conexión")
                self.lbl_vacio.configure(text="No se pudo cargar la lista. Revisa tu conexión e inténtalo de nuevo.")
                if messagebox.askretrycancel("No se pudo cargar la lista", msg[1]):
                    self._cargar_estaciones()
            else:
                if self.station and not self.params:
                    self.lbl_est.configure(text=f"{self.station.texto}\nNo se pudieron cargar los parámetros. "
                                                "Pulsa Actualizar para reintentar.")
                if not self._cola_activa:          # con la cola en marcha solo se registra y se sigue
                    messagebox.showerror("No se pudo completar", msg[1])
            if tipo == "error":
                self._siguiente_cola()

    def _avance(self, fase, i, total, et, filas, seg):
        """Muestra qué periodo se descarga y cómo va el trabajo (solo en descargas de varios bloques)."""
        if (total == 1 and len(self._lote) < 2) or not self._descargando:
            return
        if fase == "inicio":
            self._estado[i - 1] = "act"
            self._t_bloque = time.time()
            self._titulo(f"Descargando {et}")
        elif fase == "pausa":
            self._t_pausa_ini = time.time()
            self._pausando = False
            self._titulo(f"En pausa: continúa desde {et}", AMBER)
            self._log(f"Descarga en pausa ({i - 1} de {total} meses listos). Pulsa Reanudar para seguir.", "WARNING")
        elif fase == "reanuda":
            if self._t_pausa_ini:
                self._pausado_total += time.time() - self._t_pausa_ini
            self._t_pausa_ini = None
            self._log("Descarga reanudada.", "OK")
        elif fase == "previo":                             # mes ya guardado en una sesión anterior
            self._estado[i - 1] = "ok" if filas else "vacio"
            self._filas_acum += filas or 0
        else:                                              # fin del bloque
            self._t_bloque = None
            self._seg.append(seg)
            self._estado[i - 1] = "fallo" if filas is None else "ok" if filas else "vacio"
            if filas:
                self._filas_acum += filas
            self._log(f"{et}: " + ("falló" if filas is None else f"{_miles(filas)} filas" if filas
                                   else "sin mediciones") + f" ({seg:.0f} s)", "WARNING" if filas is None else "INFO")
            if self._pausando and i < total:
                self._titulo(f"Pausando... termina {self._bloques[i][0]:%m/%Y}", AMBER)
        self._dibujar()

    def _titulo(self, texto, color=INK):
        self.lbl_prog.configure(text=self._prefijo_cola() + texto, fg=color)

    def _alternar_pausa(self):
        """Pausar: el mes en curso termina y la descarga espera. Reanudar: sigue con el mes siguiente."""
        if not self._descargando or self._pausa is None:
            return
        if self._pausa.is_set():
            self._pausa.clear()
            self._pausando = False
            self.btn_pausa.configure(text="Pausar", image=self._icono("pausa", BLUE))
            hechos = sum(1 for e in self._estado if e in ("ok", "vacio", "fallo"))
            self._titulo("Descargando..." if hechos < len(self._estado) else "Finalizando...")
        else:
            self._pausa.set()
            self._pausando = True
            self.btn_pausa.configure(text="Reanudar", image=self._icono("reproducir", BLUE))
            act = next((self._bloques[k] for k, e in enumerate(self._estado) if e == "act"), None)
            self._titulo("Pausando... termina el mes en curso" if act else "Pausando...", AMBER)

    @staticmethod
    def _dur(seg):
        seg = int(max(0, seg))
        return f"{seg} s" if seg < 60 else f"{seg // 60} min {seg % 60:02d} s"

    def _tick(self):
        """Refresca cada 0,3 s: barra continua (estimada dentro del mes en curso), tiempos y mapa de meses."""
        if not self._descargando:
            return
        ahora = time.time()
        pausado = self._t_pausa_ini is not None
        activo = (self._t_pausa_ini or ahora) - self._t_inicio - self._pausado_total
        total = len(self._estado)
        hechos = sum(1 for e in self._estado if e in ("ok", "vacio", "fallo"))
        prom = sum(self._seg) / len(self._seg) if self._seg else 15.0
        frac = 0.0 if pausado or self._t_bloque is None else min(0.95, (ahora - self._t_bloque) / prom)
        self.bar.configure(value=1000 * (hechos + frac) / total)
        pct = int(100 * (hechos + frac) / total)
        txt = f"{pct} %  ·  {hechos} de {total} meses  ·  {_miles(self._filas_acum)} filas  ·  " \
              f"transcurrido {self._dur(activo)}"
        if self._seg and hechos < total:
            txt += f"  ·  faltan ~{self._dur(prom * (total - hechos - frac))}"
        extra = self._stats_cola()
        self.lbl_stats.configure(text=txt + (f"\n{extra}" if extra else ""))
        self._dibujar()
        self._tick_id = self.after(300, self._tick)

    def _dibujar(self):
        """Mapa de meses: gris = pendiente, azul parpadeante = en curso, verde = listo, claro = sin mediciones,
        rojo = falló, ámbar = en pausa."""
        self._dibujar_cola()
        c, bl = self.mapa, self._bloques
        c.delete("all")
        if not bl or not self._descargando:
            return
        s = self._s
        y0 = bl[0][0].year
        filas = bl[-1][0].year - y0 + 1
        ch = s(16) if filas <= 3 else s(8)
        gap, izq = s(3), s(40)
        cw = (max(c.winfo_width(), 320) - izq) / 12 - gap
        c.configure(height=filas * (ch + gap))
        pulso = int(time.time() * 2) % 2
        pausado = self._t_pausa_ini is not None
        colores = {"pend": LINE, "ok": GREEN, "vacio": "#B8C4CA", "fallo": RED,
                   "act": "#E0A030" if pausado or self._pausando else (BLUE if pulso else "#7CC4F2")}
        for i, (d, _h) in enumerate(bl):
            x, y = izq + (d.month - 1) * (cw + gap), (d.year - y0) * (ch + gap)
            est = self._estado[i]
            c.create_rectangle(x, y, x + cw, y + ch, fill=colores[est], outline="")
            if ch >= s(14):
                c.create_text(x + cw / 2, y + ch / 2, text=blocks.MESES[d.month - 1][:3], font=(self.f_body, 7),
                              fill=SOFT if est == "pend" else "#FFFFFF")
        for r in range(filas):
            c.create_text(0, r * (ch + gap) + ch / 2, text=str(y0 + r), anchor="w", fill=SOFT,
                          font=(self.f_body, 8))

    def _fin_descarga(self):
        if self._descargando:
            self._descargando = False
            if self._tick_id:
                self.after_cancel(self._tick_id)
                self._tick_id = None
            self.panel.grid_remove()
            self.cola_cv.grid_remove()
            self.reg.grid()
            self._titulo("")
            self.bar.configure(maximum=100, value=0)
        if not self._cola_activa:
            self._lote = []
        self._job = None
        self._actualizar_pend()
        self._refrescar()

    def _cerrar(self):
        if self._descargando and self._job is not None:
            if not messagebox.askyesno("Cerrar", "Hay una descarga en curso. Si cierras ahora, lo ya descargado "
                                                 "queda guardado y podrás reanudarla al abrir de nuevo.\n\n"
                                                 "¿Cerrar?"):
                return
            self._job.conservar = True
        self._cola_activa = False
        if self._cancelar:
            self._cancelar.set()
        try:
            if self.client:
                self.client.close()
        finally:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self._pool_mapa.shutdown(wait=False, cancel_futures=True)
            self.destroy()


def main():
    App().mainloop()
