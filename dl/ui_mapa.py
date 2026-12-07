"""Pestaña «Ubicación»: elige una estación y muestra un mapa interactivo (arrastrar, zoom, calle/satélite)
centrado en su marcador (ver dl/ubicacion.py para las coordenadas y las teselas).

`MapaMixin` se mezcla en `App` (usa self.stations/self.norm, ya cargados por la pestaña de descarga, y
self._enviar/self.q para la consulta de coordenadas; las teselas usan su propio hilo (`self._pool_mapa`)
para no quedar detrás de una descarga del SNIA en curso)."""
import math
import tkinter as tk
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from PIL import ImageTk

from . import ubicacion
from .ui_theme import LINE, SURF

ANCHO_MAPA, ALTO_MAPA = 560, 380
ZOOM_ESTACION = 14
MARGEN_TESELAS = 2     # teselas de más alrededor de lo visible: margen para poder arrastrar sin recargar


def _norm(texto):
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


class MapaMixin:
    # ------------------------------------------------------------- layout
    def _panel_mapa(self, parent):
        s = self._s
        p = ttk.Frame(parent, style="Surf.TFrame")
        p.columnconfigure(2, weight=1)
        p.rowconfigure(0, weight=1)

        izq = ttk.Frame(p, style="Surf.TFrame", padding=(s(24), s(20), s(18), s(16)))
        izq.grid(row=0, column=0, sticky="nsew")
        izq.columnconfigure(0, weight=1)
        izq.rowconfigure(2, weight=1)
        ttk.Label(izq, text="Estación", style="H2.TLabel").grid(row=0, column=0, sticky="w")
        self.var_buscar_mapa = tk.StringVar()
        e = ttk.Entry(izq, textvariable=self.var_buscar_mapa, style="Search.TEntry", width=32)
        e.grid(row=1, column=0, sticky="ew", pady=(s(10), s(8)))
        e.bind("<KeyRelease>", lambda _e: self._filtrar_mapa())
        self.tree_mapa = ttk.Treeview(izq, columns=("codigo", "nombre"), show="headings",
                                      selectmode="browse", style="Tree.Treeview")
        self.tree_mapa.heading("codigo", text="Código", anchor="w")
        self.tree_mapa.heading("nombre", text="Nombre", anchor="w")
        self.tree_mapa.column("codigo", width=s(95), stretch=False, anchor="w")
        self.tree_mapa.column("nombre", width=s(200), anchor="w")
        sb = ttk.Scrollbar(izq, command=self.tree_mapa.yview)
        self.tree_mapa.configure(yscrollcommand=sb.set)
        self.tree_mapa.grid(row=2, column=0, sticky="nsew")
        sb.grid(row=2, column=1, sticky="ns")
        self.tree_mapa.bind("<<TreeviewSelect>>", self._seleccion_arbol_mapa)

        tk.Frame(p, bg=LINE, width=1).grid(row=0, column=1, sticky="ns", pady=s(18))

        der = ttk.Frame(p, style="Surf.TFrame", padding=(s(22), s(20), s(24), s(16)))
        der.grid(row=0, column=2, sticky="nsew")
        der.columnconfigure(0, weight=1)
        self.lbl_mapa_est = ttk.Label(der, text="Elige una estación de la lista para ver su ubicación.",
                                      style="H2.TLabel", wraplength=s(ANCHO_MAPA))
        self.lbl_mapa_est.grid(row=0, column=0, sticky="w")
        self.lbl_mapa_info = ttk.Label(der, text="", style="Soft.TLabel", wraplength=s(ANCHO_MAPA),
                                       justify="left")
        self.lbl_mapa_info.grid(row=1, column=0, sticky="w", pady=(s(4), s(6)))

        self.tarj_datos = tk.Frame(der, bg=SURF, highlightthickness=1, highlightbackground=LINE)
        self.tarj_datos.grid(row=2, column=0, sticky="ew", pady=(0, s(10)))
        self.tarj_datos.columnconfigure(1, weight=1)
        self.tarj_datos.grid_remove()

        barra = ttk.Frame(der, style="Surf.TFrame")
        barra.grid(row=3, column=0, sticky="ew", pady=(0, s(6)))
        barra.columnconfigure(1, weight=1)
        capas = ttk.Frame(barra, style="Surf.TFrame")
        capas.grid(row=0, column=0, sticky="w")
        self.btn_capa_calle = ttk.Button(capas, text="Calle", style="ChipSel.TButton",
                                         command=lambda: self._cambiar_capa_mapa("calle"))
        self.btn_capa_calle.pack(side="left")
        self.btn_capa_satelite = ttk.Button(capas, text="Satélite", style="Chip.TButton",
                                            command=lambda: self._cambiar_capa_mapa("satelite"))
        self.btn_capa_satelite.pack(side="left", padx=(s(6), 0))
        zoom = ttk.Frame(barra, style="Surf.TFrame")
        zoom.grid(row=0, column=2, sticky="e")
        ttk.Button(zoom, style="Ghost.TButton", image=self._icono("menos", "#0288E4"),
                  command=lambda: self._zoom_mapa(-1)).pack(side="left")
        ttk.Button(zoom, style="Ghost.TButton", image=self._icono("mas", "#0288E4"),
                  command=lambda: self._zoom_mapa(1)).pack(side="left", padx=(s(6), 0))
        ttk.Button(zoom, style="Ghost.TButton", image=self._icono("objetivo", "#0288E4"),
                  command=self._centrar_mapa).pack(side="left", padx=(s(6), 0))

        self.cv_mapa = tk.Canvas(der, width=s(ANCHO_MAPA), height=s(ALTO_MAPA), bg="#E8EDEF",
                                 highlightthickness=1, highlightbackground=LINE, cursor="fleur")
        self.cv_mapa.grid(row=4, column=0, sticky="nw")
        self.cv_mapa.bind("<ButtonPress-1>", self._mapa_bajar)
        self.cv_mapa.bind("<B1-Motion>", self._mapa_arrastrar)
        self.cv_mapa.bind("<ButtonRelease-1>", self._mapa_soltar)
        self.cv_mapa.bind("<MouseWheel>", lambda e: self._zoom_mapa(1 if e.delta > 0 else -1))
        self.cv_mapa.bind("<Button-4>", lambda _e: self._zoom_mapa(1))      # Linux: rueda arriba
        self.cv_mapa.bind("<Button-5>", lambda _e: self._zoom_mapa(-1))     # Linux: rueda abajo

        self.lbl_mapa_fuente = ttk.Label(der, text="", style="Count.TLabel")
        self.lbl_mapa_fuente.grid(row=5, column=0, sticky="e", pady=(s(4), 0))

        self._iniciar_mapa_estado()
        self._actualizar_fuente_mapa()
        self._dibujar_buffer()
        return p

    def _iniciar_mapa_estado(self):
        self._pool_mapa = ThreadPoolExecutor(max_workers=4)
        self._mz = 5
        self._mlat, self._mlon = -33.45, -70.65     # Santiago: vista inicial antes de elegir una estación
        self._mcapa = "calle"
        self._m_marcador = None
        self._m_token = 0
        self._m_fotos = {}
        self._m_foto_marcador = None
        self._m_arrastrando = False

    # ------------------------------------------------------------- buscador
    def _filtrar_mapa(self):
        if not self.stations:
            return
        terminos = _norm(self.var_buscar_mapa.get()).split()
        codigos = [c for c in self.stations if all(t in self.norm[c] for t in terminos)]
        sel_previa = self.tree_mapa.selection()
        self.tree_mapa.delete(*self.tree_mapa.get_children())
        for c in codigos:
            st = self.stations[c]
            nombre = st.texto[len(c):].strip() or st.texto
            self.tree_mapa.insert("", "end", iid=c, values=(c, nombre))
        if sel_previa and sel_previa[0] in codigos:
            self.tree_mapa.selection_set(sel_previa[0])

    def _seleccion_arbol_mapa(self, _e):
        sel = self.tree_mapa.selection()
        if sel:
            self._elegir_estacion_mapa(sel[0])

    # ------------------------------------------------------------- consulta
    def _elegir_estacion_mapa(self, codigo):
        st = self.stations.get(codigo)
        if st is None:
            return
        self._token_mapa = getattr(self, "_token_mapa", 0) + 1
        token = self._token_mapa
        self.lbl_mapa_est.configure(text=st.texto)
        self.lbl_mapa_info.configure(text="Buscando coordenadas en la DGA...")
        self._ocultar_datos()

        def tarea():
            try:
                coord = ubicacion.buscar_coordenadas(codigo)
            except ubicacion.UbicacionError as e:
                self.q.put(("mapa_error", token, str(e)))
                return
            except Exception as e:  # noqa: BLE001
                self.q.put(("mapa_error", token, f"Error inesperado: {type(e).__name__}: {e}"))
                return
            self.q.put(("mapa_coord", token, coord))
        self._enviar(tarea)

    def _mapa_resultado(self, msg):
        """Mensajes de la cola para esta pestaña: 'tesela' (segundo plano propio, no pasa por self.pool)
        y 'mapa_coord'/'mapa_error' (sí pasan por self._enviar, hay que avisar que la tarea terminó)."""
        tipo = msg[0]
        if tipo == "tesela":
            self._colocar_tesela(msg)
            return
        token = msg[1]
        self._terminar_tarea()
        if token != getattr(self, "_token_mapa", None):
            return    # ya se eligió otra estación mientras se consultaba
        if tipo == "mapa_coord":
            coord = msg[2]
            self.lbl_mapa_info.configure(text="")
            self._mostrar_datos_coord(coord)
            self._m_marcador = (coord.lat, coord.lon)
            self._mlat, self._mlon, self._mz = coord.lat, coord.lon, ZOOM_ESTACION
            self._actualizar_fuente_mapa()
            self._dibujar_buffer()
        else:
            self.lbl_mapa_info.configure(text=msg[2])
            self._ocultar_datos()
            self._m_marcador = None
            self._actualizar_fuente_mapa()
            self._dibujar_marcador_canvas()     # solo para quitar el pin anterior, si había uno

    def _actualizar_fuente_mapa(self):
        atribucion = ubicacion.CAPAS[self._mcapa]["atribucion"]
        prefijo = "Coordenadas: DGA (MOP)  ·  " if self._m_marcador else ""
        self.lbl_mapa_fuente.configure(text=f"{prefijo}Mapa: {atribucion}")

    # ------------------------------------------------------------- tarjeta de datos
    def _ocultar_datos(self):
        self.tarj_datos.grid_remove()

    def _mostrar_datos_coord(self, coord):
        s = self._s
        filas = [("Coordenadas", f"Lat {coord.lat:.5f}, Lon {coord.lon:.5f}")]
        if coord.utm_este and coord.utm_norte:
            filas.append(("UTM", f"{coord.utm_este} E / {coord.utm_norte} N  ·  huso {coord.huso}, {coord.datum}"))
        if coord.altitud is not None:
            filas.append(("Altitud", f"{coord.altitud} m s.n.m."))
        if coord.region:
            filas.append(("Región", coord.region))

        for w in self.tarj_datos.winfo_children():
            w.destroy()
        ultimo = len(filas) - 1
        for i, (etiqueta, valor) in enumerate(filas):
            arriba = s(9) if i == 0 else s(3)
            abajo = s(9) if i == ultimo else s(3)
            ttk.Label(self.tarj_datos, text=etiqueta, style="Soft.TLabel").grid(
                row=i, column=0, sticky="nw", padx=(s(14), s(14)), pady=(arriba, abajo))
            ttk.Label(self.tarj_datos, text=valor, style="Name.TLabel", wraplength=s(ANCHO_MAPA - 150),
                     justify="left").grid(row=i, column=1, sticky="w", pady=(arriba, abajo), padx=(0, s(14)))
        self.tarj_datos.grid()

    # ------------------------------------------------------------- mapa: dibujo
    def _dibujar_buffer(self):
        """Arma (en segundo plano) las teselas alrededor del centro actual, con margen para poder
        arrastrar sin recargar en cada pixel, y las va dibujando a medida que llegan."""
        self._m_token += 1
        token = self._m_token
        z = self._mz
        ancho, alto = self._s(ANCHO_MAPA), self._s(ALTO_MAPA)
        xt, yt = ubicacion.deg2tile(self._mlat, self._mlon, z)
        cx, cy = xt * ubicacion.TILE_PX, yt * ubicacion.TILE_PX
        tile_x0 = math.floor((cx - ancho / 2) / ubicacion.TILE_PX) - MARGEN_TESELAS
        tile_y0 = math.floor((cy - alto / 2) / ubicacion.TILE_PX) - MARGEN_TESELAS
        n_x = math.ceil(ancho / ubicacion.TILE_PX) + 1 + 2 * MARGEN_TESELAS
        n_y = math.ceil(alto / ubicacion.TILE_PX) + 1 + 2 * MARGEN_TESELAS
        self._m_origen = (tile_x0 * ubicacion.TILE_PX, tile_y0 * ubicacion.TILE_PX)
        self._m_buf_tiles = (n_x, n_y)
        self._m_buffer_zoom = z

        self.cv_mapa.delete("all")
        self._m_fotos = {}
        buf_w, buf_h = n_x * ubicacion.TILE_PX, n_y * ubicacion.TILE_PX
        self.cv_mapa.configure(scrollregion=(0, 0, buf_w, buf_h))
        self.cv_mapa.create_rectangle(0, 0, buf_w, buf_h, fill="#E8EDEF", outline="")
        vx, vy = cx - self._m_origen[0] - ancho / 2, cy - self._m_origen[1] - alto / 2
        self.cv_mapa.xview_moveto(max(0.0, min(1.0, vx / buf_w)))
        self.cv_mapa.yview_moveto(max(0.0, min(1.0, vy / buf_h)))
        self._dibujar_marcador_canvas()

        capa = self._mcapa

        def cargar_una(i, j, tx, ty):
            if token != self._m_token:
                return
            try:
                im = ubicacion.obtener_tesela(capa, z, tx, ty)
            except ubicacion.UbicacionError:
                im = None
            self.q.put(("tesela", token, i, j, im))

        for i in range(n_x):
            for j in range(n_y):
                self._pool_mapa.submit(cargar_una, i, j, tile_x0 + i, tile_y0 + j)

    def _colocar_tesela(self, msg):
        _, token, i, j, im = msg
        if token != self._m_token or im is None:
            return    # quedó obsoleta (se volvió a dibujar con otro centro/zoom/capa), o falló esa tesela
        foto = ImageTk.PhotoImage(im)
        self._m_fotos[(i, j)] = foto
        self.cv_mapa.create_image(i * ubicacion.TILE_PX, j * ubicacion.TILE_PX, anchor="nw", image=foto)
        self.cv_mapa.tag_raise("marcador")

    def _dibujar_marcador_canvas(self):
        self.cv_mapa.delete("marcador")
        if self._m_marcador is None:
            return
        lat, lon = self._m_marcador
        xt, yt = ubicacion.deg2tile(lat, lon, self._m_buffer_zoom)
        px = xt * ubicacion.TILE_PX - self._m_origen[0]
        py = yt * ubicacion.TILE_PX - self._m_origen[1]
        self._m_foto_marcador = self._icono("marcador", "#C62F3A", self._s(32))
        self.cv_mapa.create_image(px, py, anchor="s", image=self._m_foto_marcador, tags="marcador")

    # ------------------------------------------------------------- mapa: interacción
    def _centro_px_actual(self):
        ancho, alto = self._s(ANCHO_MAPA), self._s(ALTO_MAPA)
        vx, vy = self.cv_mapa.canvasx(0), self.cv_mapa.canvasy(0)
        return self._m_origen[0] + vx + ancho / 2, self._m_origen[1] + vy + alto / 2

    def _sincronizar_centro(self):
        """Antes de hacer zoom o cambiar de capa: por si se arrastró sin llegar a recentrar el búfer,
        toma el centro realmente visible en vez del de la última selección."""
        if not hasattr(self, "_m_origen"):
            return None
        cx, cy = self._centro_px_actual()
        self._mlat, self._mlon = ubicacion.tile2deg(cx / ubicacion.TILE_PX, cy / ubicacion.TILE_PX,
                                                    self._m_buffer_zoom)
        return cx, cy

    def _mapa_bajar(self, e):
        self.cv_mapa.scan_mark(e.x, e.y)
        self._m_arrastrando = False

    def _mapa_arrastrar(self, e):
        self._m_arrastrando = True
        self.cv_mapa.scan_dragto(e.x, e.y, gain=1)

    def _mapa_soltar(self, _e):
        if not self._m_arrastrando:
            return
        self._m_arrastrando = False
        resultado = self._sincronizar_centro()
        if resultado is None:
            return
        cx, cy = resultado
        ox, oy = self._m_origen
        n_x, n_y = self._m_buf_tiles
        margen_px = max(1, MARGEN_TESELAS - 1) * ubicacion.TILE_PX
        cerca_borde = (cx - ox < margen_px or ox + n_x * ubicacion.TILE_PX - cx < margen_px or
                      cy - oy < margen_px or oy + n_y * ubicacion.TILE_PX - cy < margen_px)
        if cerca_borde:
            self._dibujar_buffer()

    def _zoom_mapa(self, delta):
        self._sincronizar_centro()
        tope = ubicacion.CAPAS[self._mcapa]["zoom_max"]
        nuevo = max(ubicacion.ZOOM_MIN, min(tope, self._mz + delta))
        if nuevo == self._mz:
            return
        self._mz = nuevo
        self._dibujar_buffer()

    def _cambiar_capa_mapa(self, capa):
        if capa == self._mcapa:
            return
        self._sincronizar_centro()
        self._mcapa = capa
        self.btn_capa_calle.configure(style="ChipSel.TButton" if capa == "calle" else "Chip.TButton")
        self.btn_capa_satelite.configure(style="ChipSel.TButton" if capa == "satelite" else "Chip.TButton")
        self._actualizar_fuente_mapa()
        self._dibujar_buffer()

    def _centrar_mapa(self):
        if self._m_marcador is None:
            return
        self._mlat, self._mlon = self._m_marcador
        self._mz = ZOOM_ESTACION
        self._dibujar_buffer()
