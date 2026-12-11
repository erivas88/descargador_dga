"""Casilla «Enviar también a S3» y sus diálogos (claves, bucket y nombre de cada estación en la base).

`S3Mixin` se mezcla en `App` (usa self._s, self.f_body, self.cat, self.station, self.multi, self.var_s3...).
La lógica del envío está en `dl/s3envio.py`; aquí solo la parte visual.
"""
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from . import s3envio
from .ui_theme import BG, GREEN, INK, RED, SOFT


class S3Mixin:
    # ------------------------------------------------------------------ casilla
    def _fila_s3(self, tarj):
        """Casilla en la tarjeta «Guardar en», justo bajo Excel / CSV."""
        s = self._s
        fila = ttk.Frame(tarj, style="Surf.TFrame")
        fila.grid(row=3, column=0, sticky="ew", padx=s(14))
        cfg = s3envio.cargar_config()
        self.var_s3 = tk.BooleanVar(value=cfg.activo and cfg.completa)
        ttk.Checkbutton(fila, text="Enviar también a S3", variable=self.var_s3, style="Param.TCheckbutton",
                        command=self._s3_alternar).pack(side="left")
        ttk.Button(fila, text="Configurar S3", style="Chip.TButton", command=self._dialogo_s3).pack(
            side="left", padx=(s(10), 0))
        ttk.Label(tarj, text="Siempre se guarda en tu carpeta; la copia enviada va en «enviados_s3».",
                  style="Soft.TLabel", wraplength=s(380), justify="left").grid(
            row=4, column=0, sticky="w", padx=s(14), pady=(s(2), s(10)))

    @staticmethod
    def _s3_de(nombres, st):
        """Opción de envío de una estación para guardar en su trabajo: {"nombre_bd": ...} o None."""
        return {"nombre_bd": nombres[st.codigo]} if nombres and st.codigo in nombres else None

    def _aviso(self, titulo, texto):
        """Muestra un aviso y devuelve None (messagebox devuelve 'ok', que se confundiría con un resultado)."""
        messagebox.showwarning(titulo, texto)
        return None

    def _s3_alternar(self):
        cfg = s3envio.cargar_config()
        if self.var_s3.get() and not cfg.completa:
            self._dialogo_s3()
            cfg = s3envio.cargar_config()
            if not cfg.completa:
                self.var_s3.set(False)
        cfg.activo = self.var_s3.get()
        try:
            s3envio.guardar_config(cfg)
        except OSError:
            pass

    def _s3_nombres(self, estaciones):
        """código -> nombre en la base, pidiéndolo (una sola vez) para las estaciones que aún no lo tienen.
        None si el usuario cancela."""
        nombres = s3envio.cargar_nombres()
        faltan = [st for st in estaciones if not nombres.get(st.codigo)]
        if faltan:
            nuevos = self._dialogo_nombres(faltan)
            if nuevos is None:
                return None
            for codigo, nombre in nuevos.items():
                s3envio.guardar_nombre(codigo, nombre)
                nombres[codigo] = nombre
        return {st.codigo: nombres[st.codigo] for st in estaciones}

    # ------------------------------------------------- nombre de cada estación en la base
    def _dialogo_nombres(self, estaciones):
        s = self._s
        dlg = tk.Toplevel(self)
        dlg.title("Nombre en la base de datos")
        dlg.configure(bg=BG)
        dlg.transient(self)
        dlg.resizable(False, False)
        pad = s(20)
        tk.Label(dlg, text="¿Cómo se llama en la base de datos?", bg=BG, fg=INK,
                 font=(self.f_body, 13, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=pad,
                                                      pady=(pad, 0))
        tk.Label(dlg, justify="left", wraplength=s(520), bg=BG, fg=SOFT, font=(self.f_body, 9),
                 text="Debe ser EXACTAMENTE igual al de la tabla «estaciones» (por ejemplo DGA-01 o Rio Cuncumen). "
                      "Si no coincide, la base descarta los datos sin avisar. Se recordará para la próxima vez. "
                      "Si la estación aún no existe en la base, primero hay que darla de alta."
                 ).grid(row=1, column=0, columnspan=2, sticky="w", padx=pad, pady=(s(4), s(10)))
        vars_ = {}
        for i, st in enumerate(estaciones):
            tk.Label(dlg, text=st.texto, bg=BG, fg=INK, font=(self.f_body, 10), wraplength=s(260),
                     justify="left").grid(row=2 + i, column=0, sticky="w", padx=(pad, s(10)), pady=s(4))
            v = tk.StringVar()
            vars_[st.codigo] = v
            ttk.Entry(dlg, textvariable=v, width=26).grid(row=2 + i, column=1, sticky="ew", padx=(0, pad))
        resultado = []

        def aceptar():
            faltan = [c for c, v in vars_.items() if not v.get().strip()]
            if faltan:
                return messagebox.showwarning("Falta el nombre", "Escribe el nombre en la base de cada estación.",
                                              parent=dlg)
            resultado.append({c: v.get().strip() for c, v in vars_.items()})
            dlg.destroy()

        fila = tk.Frame(dlg, bg=BG)
        fila.grid(row=2 + len(estaciones), column=0, columnspan=2, sticky="e", padx=pad, pady=(s(12), pad))
        ttk.Button(fila, text="Cancelar", style="Ghost.TButton", command=dlg.destroy).pack(side="right")
        ttk.Button(fila, text="Guardar y continuar", style="Primary.TButton", command=aceptar).pack(
            side="right", padx=(0, s(8)))
        dlg.grab_set()
        self.wait_window(dlg)
        return resultado[0] if resultado else None

    # ------------------------------------------------------------------ configuración
    def _dialogo_s3(self):
        s = self._s
        cfg = s3envio.cargar_config()
        dlg = tk.Toplevel(self)
        dlg.title("Envío a S3")
        dlg.configure(bg=BG)
        dlg.transient(self)
        dlg.resizable(False, False)
        pad = s(20)
        dlg.columnconfigure(1, weight=1)
        tk.Label(dlg, text="Envío a S3", bg=BG, fg=INK, font=(self.f_body, 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=pad, pady=(pad, 0))
        tk.Label(dlg, justify="left", wraplength=s(560), bg=BG, fg=SOFT, font=(self.f_body, 9),
                 text="Con «Enviar también a S3» marcada, cada descarga se guarda igual en tu carpeta y además se "
                      "sube al bucket; la base de datos lee el archivo sola. Solo se envían nivel, temperatura del "
                      "agua, caudal, conductividad y pH. Reenviar un periodo no duplica datos."
                 ).grid(row=1, column=0, columnspan=2, sticky="w", padx=pad, pady=(s(4), s(10)))

        vars_ = {}
        campos = (("access_key", "Clave de acceso (ID)", cfg.access_key, False),
                  ("secret_key", "Clave secreta", cfg.secret_key, True),
                  ("region", "Región", cfg.region, False),
                  ("bucket", "Bucket", cfg.bucket, False))
        for i, (clave, etiqueta, valor, oculto) in enumerate(campos):
            tk.Label(dlg, text=etiqueta, bg=BG, fg=INK, font=(self.f_body, 10)).grid(
                row=2 + i, column=0, sticky="w", padx=(pad, s(10)), pady=s(4))
            v = tk.StringVar(value=valor)
            vars_[clave] = v
            ttk.Entry(dlg, textvariable=v, width=44, show="•" if oculto else "").grid(
                row=2 + i, column=1, sticky="ew", padx=(0, pad))

        def leer():
            return s3envio.ConfigS3(vars_["access_key"].get().strip(), vars_["secret_key"].get().strip(),
                                    vars_["region"].get().strip() or s3envio.REGION_DEFECTO,
                                    vars_["bucket"].get().strip() or s3envio.BUCKET_DEFECTO,
                                    self.var_s3.get())

        estado = tk.Label(dlg, text="", bg=BG, fg=SOFT, font=(self.f_body, 9), wraplength=s(560), justify="left")
        botones = tk.Frame(dlg, bg=BG)
        botones.grid(row=6, column=0, columnspan=2, sticky="w", padx=pad, pady=(s(8), 0))
        estado.grid(row=7, column=0, columnspan=2, sticky="w", padx=pad, pady=(s(4), 0))

        def importar():
            datos = s3envio.importar_de_dga_snia()
            if datos is None:
                estado.configure(text="No se encontró configuración de la aplicación DGA-SNIA en este equipo.", fg=RED)
                return
            vars_["access_key"].set(datos[0])
            vars_["secret_key"].set(datos[1])
            vars_["region"].set(datos[2])
            estado.configure(text="Claves copiadas de la aplicación DGA-SNIA. Pulsa «Probar conexión» y «Guardar».",
                             fg=GREEN)

        resultado = []

        def probar():
            c = leer()
            estado.configure(text="Probando la conexión...", fg=SOFT)
            resultado.clear()

            def trabajo():
                try:
                    resultado.append((True, s3envio.probar(c)))
                except s3envio.EnvioError as e:
                    resultado.append((False, str(e)))
                except Exception as e:  # noqa: BLE001
                    resultado.append((False, f"{type(e).__name__}: {e}"))

            def esperar():
                if not dlg.winfo_exists():
                    return
                if resultado:
                    ok, texto = resultado[0]
                    estado.configure(text=texto, fg=GREEN if ok else RED)
                else:
                    dlg.after(150, esperar)
            threading.Thread(target=trabajo, daemon=True).start()
            esperar()

        ttk.Button(botones, text="Probar conexión", style="Ghost.TButton", command=probar).pack(side="left")
        if s3envio.importar_de_dga_snia() is not None:
            ttk.Button(botones, text="Copiar claves de DGA-SNIA", style="Ghost.TButton", command=importar).pack(
                side="left", padx=(s(8), 0))

        # nombres en la base
        tk.Frame(dlg, bg="#D9E3E7", height=1).grid(row=8, column=0, columnspan=2, sticky="ew", padx=pad,
                                                   pady=(s(14), s(8)))
        tk.Label(dlg, text="Nombre de cada estación en la base de datos", bg=BG, fg=INK,
                 font=(self.f_body, 11, "bold")).grid(row=9, column=0, columnspan=2, sticky="w", padx=pad)
        tk.Label(dlg, justify="left", wraplength=s(560), bg=BG, fg=SOFT, font=(self.f_body, 9),
                 text="El archivo enviado lleva este nombre, que debe ser igual al de la tabla «estaciones». "
                      "Si una estación no aparece aquí, se te preguntará la primera vez que la envíes."
                 ).grid(row=10, column=0, columnspan=2, sticky="w", padx=pad, pady=(0, s(6)))
        tree = ttk.Treeview(dlg, columns=("cod", "nom", "est"), show="headings", height=5, selectmode="browse")
        for col, tit, ancho in (("cod", "Código SNIA", 100), ("nom", "Nombre en la base", 150),
                                ("est", "Estación", 280)):
            tree.heading(col, text=tit, anchor="w")
            tree.column(col, width=s(ancho), anchor="w")
        tree.grid(row=11, column=0, columnspan=2, sticky="ew", padx=pad)

        def textos():
            try:
                return {st.codigo: st.texto for st in (self.cat.estaciones() or ([],))[0]}
            except Exception:  # noqa: BLE001
                return {}

        def llenar():
            tx = textos()
            tree.delete(*tree.get_children())
            for cod, nom in sorted(s3envio.cargar_nombres().items()):
                tree.insert("", "end", iid=cod, values=(cod, nom, tx.get(cod, "")))

        def editar():
            sel = tree.selection()
            if not sel:
                return
            cod = sel[0]
            nuevo = simpledialog.askstring("Nombre en la base", f"Nombre de {cod} en la base de datos:",
                                           initialvalue=tree.set(cod, "nom"), parent=dlg)
            if nuevo and nuevo.strip():
                s3envio.guardar_nombre(cod, nuevo.strip())
                llenar()
                tree.selection_set(cod)

        def agregar():
            cod = simpledialog.askstring("Agregar estación", "Código SNIA (ej. 04704001-9):", parent=dlg)
            if not cod or not cod.strip():
                return
            cod = cod.strip()
            nom = simpledialog.askstring("Agregar estación", f"Nombre de {cod} en la base de datos:", parent=dlg)
            if nom and nom.strip():
                s3envio.guardar_nombre(cod, nom.strip())
                llenar()
                tree.selection_set(cod)

        fila_n = tk.Frame(dlg, bg=BG)
        fila_n.grid(row=12, column=0, columnspan=2, sticky="w", padx=pad, pady=(s(6), 0))
        ttk.Button(fila_n, text="Editar nombre", style="Chip.TButton", command=editar).pack(side="left")
        ttk.Button(fila_n, text="Agregar estación", style="Chip.TButton", command=agregar).pack(
            side="left", padx=(s(8), 0))
        llenar()

        def guardar():
            c = leer()
            if not c.completa:
                return messagebox.showwarning("Faltan datos", "Completa la clave de acceso, la clave secreta, "
                                              "la región y el bucket.", parent=dlg)
            try:
                s3envio.guardar_config(c)
            except OSError as e:
                return messagebox.showerror("No se pudo guardar", str(e), parent=dlg)
            dlg.destroy()

        pie = tk.Frame(dlg, bg=BG)
        pie.grid(row=13, column=0, columnspan=2, sticky="e", padx=pad, pady=(s(14), pad))
        ttk.Button(pie, text="Cancelar", style="Ghost.TButton", command=dlg.destroy).pack(side="right")
        ttk.Button(pie, text="Guardar", style="Primary.TButton", command=guardar).pack(side="right", padx=(0, s(8)))
        tk.Label(dlg, text="Las claves se guardan en este equipo, en tu carpeta de usuario (AppData).", bg=BG,
                 fg=SOFT, font=(self.f_body, 8)).grid(row=14, column=0, columnspan=2, sticky="w", padx=pad,
                                                      pady=(0, s(10)))
        dlg.grab_set()
        self.wait_window(dlg)
