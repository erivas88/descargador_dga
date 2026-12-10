"""Diálogo y lógica de «Pendientes»: trabajos de descarga guardados sin terminar, y la cola que los encadena.

`PendientesMixin` se mezcla en `App` (usa self.q, self._job, self._lanzar, self._log, etc.) solo para que
`dl/ui.py` no cargue también con el detalle de este diálogo.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from . import exporter, jobs
from .scraper import ScrapeError
from .ui_theme import BG, BLUE, INK, SEL, SOFT, SURF

FMT = "%d/%m/%Y"


class PendientesMixin:
    # ------------------------------------------------------------ pendientes
    def _actualizar_pend(self):
        """Muestra el botón «Pendientes (n)» si hay descargas guardadas sin terminar."""
        n = len(self._pendientes())
        if n:
            self.btn_pend.configure(text=f"Pendientes ({n})")
            self.btn_pend.grid()
        else:
            self.btn_pend.grid_remove()
        return n

    def _inicio_pend(self):
        if self._actualizar_pend():
            self._dialogo_pendientes()

    def _pendientes(self):
        """Trabajos guardados sin terminar, menos el que está corriendo ahora."""
        actual = self._job.id if self._job is not None else None
        return [t for t in jobs.pendientes() if t.id != actual]

    def _dialogo_pendientes(self):
        if not self._pendientes():
            return self._actualizar_pend()
        if self._dlg is not None and self._dlg.winfo_exists():
            return self._dlg.lift()
        s = self._s
        dlg = self._dlg = tk.Toplevel(self)
        dlg.title("Descargas pendientes")
        dlg.configure(bg=BG)
        dlg.transient(self)
        dlg.geometry(f"{s(1160)}x{s(420)}")
        dlg.minsize(s(1000), s(320))
        tk.Label(dlg, text="Descargas pendientes y en cola", bg=BG, fg=INK, font=(self.f_body, 14, "bold")).pack(
            anchor="w", padx=s(20), pady=(s(16), 0))
        tk.Label(dlg, text="«Iniciar cola» las descarga una tras otra, en este orden. «Reanudar» sigue solo la "
                           "elegida desde el primer mes que falta, sin repetir lo ya descargado.",
                 bg=BG, fg=SOFT, font=(self.f_body, 9), wraplength=s(880), justify="left").pack(
            anchor="w", padx=s(20))
        est = ttk.Style(dlg)
        est.configure("Pend.Treeview", rowheight=s(30), font=(self.f_body, 10), background=SURF, fieldbackground=SURF)
        est.configure("Pend.Treeview.Heading", font=(self.f_body, 10, "bold"))
        est.map("Pend.Treeview", background=[("selected", SEL)], foreground=[("selected", INK)])
        tree = ttk.Treeview(dlg, columns=("n", "est", "per", "av", "nota"), show="headings", height=7,
                            selectmode="browse", style="Pend.Treeview")
        for col, tit, ancho in (("n", "#", 36), ("est", "Estación", 320), ("per", "Periodo", 190),
                                ("av", "Avance", 110), ("nota", "Estado", 170)):
            tree.heading(col, text=tit, anchor="w")
            tree.column(col, width=s(ancho), anchor="w")
        tree.pack(fill="both", expand=True, padx=s(20), pady=s(12))
        pend = {}

        def llenar(elegir=None):
            lista = self._pendientes()
            pend.clear()
            pend.update({t.id: t for t in lista})
            tree.delete(*tree.get_children())
            for n, t in enumerate(lista, start=1):
                nota = (f"{t.fallidos} mes(es) con error" if t.fallidos
                        else "En cola" if not t.hechos else "Interrumpido o en pausa")
                tree.insert("", "end", iid=t.id, values=(
                    n, t.station().texto, f"{t.ini():%d/%m/%Y} a {t.fin():%d/%m/%Y}",
                    f"{t.hechos} de {t.total} mes{'es' if t.total != 1 else ''}", nota))
            if lista:
                tree.selection_set(elegir if elegir in pend else lista[0].id)
            else:
                dlg.destroy()
            self._actualizar_pend()

        def elegido():
            sel = tree.selection()
            return pend.get(sel[0]) if sel else None

        def reanudar():
            t = elegido()
            if t is not None and self._reanudar(t):
                dlg.destroy()

        def iniciar_cola():
            if self._iniciar_cola():
                dlg.destroy()

        def parcial():
            t = elegido()
            if t is not None and self._generar_parcial(t):
                dlg.destroy()

        def mover(delta):
            t = elegido()
            if t is not None:
                jobs.mover(t.id, delta)
                llenar(t.id)

        def descartar():
            t = elegido()
            if t is None or not messagebox.askyesno(
                    "Descartar", f"¿Descartar esta descarga?\n{t.station().texto}\nSe borrarán los {t.hechos} meses "
                                 "ya descargados que no estén en un archivo.", parent=dlg):
                return
            t.eliminar()
            llenar()

        barra = tk.Frame(dlg, bg=BG)
        barra.pack(fill="x", padx=s(20), pady=(0, s(16)))
        ttk.Button(barra, text="Iniciar cola", style="Primary.TButton", command=iniciar_cola,
                  image=self._icono("reproducir", "#FFFFFF"), compound="left").pack(side="left")
        ttk.Button(barra, text="Reanudar", style="Ghost.TButton", command=reanudar,
                  image=self._icono("reproducir", BLUE), compound="left").pack(side="left", padx=s(8))
        ttk.Button(barra, text="Subir", style="Ghost.TButton", command=lambda: mover(-1),
                  image=self._icono("arriba", BLUE), compound="left").pack(side="left")
        ttk.Button(barra, text="Bajar", style="Ghost.TButton", command=lambda: mover(1),
                  image=self._icono("abajo", BLUE), compound="left").pack(side="left", padx=s(8))
        ttk.Button(barra, text="Archivo con lo descargado", style="Ghost.TButton", command=parcial,
                  image=self._icono("archivo", BLUE), compound="left").pack(side="left")
        ttk.Button(barra, text="Descartar", style="Ghost.TButton", command=descartar,
                  image=self._icono("papelera", BLUE), compound="left").pack(side="left", padx=s(8))
        ttk.Button(barra, text="Cerrar", style="Ghost.TButton", command=dlg.destroy,
                  image=self._icono("cancelar", BLUE), compound="left").pack(side="right")
        llenar()

    def _iniciar_cola(self):
        """Descarga todos los trabajos pendientes, uno tras otro y en el orden de la lista."""
        if self.busy or self._descargando:
            messagebox.showinfo("Hay otra tarea en curso", "Espera a que termine la tarea actual para iniciar la cola.")
            return False
        n = len(self._pendientes())
        if not n:
            return False
        self._cola_activa, self._cola_hechos = True, set()
        self._armar_lote(self._pendientes())
        self._log(f"Cola iniciada: {n} descarga{'s' if n != 1 else ''}.", "OK")
        self._siguiente_cola()
        return True

    def _siguiente_cola(self):
        """Con la cola en marcha, lanza el próximo trabajo (uno con error no se repite en esta pasada)."""
        if not self._cola_activa or self.busy or self._descargando:
            return
        for t in self._pendientes():
            if t.id in self._cola_hechos:
                continue
            self._cola_hechos.add(t.id)
            self._log(f"Cola: {len(self._cola_hechos)} → {t.station().texto}")
            self._lanzar(t.station(), t.parametros(), t.ini(), t.fin(), t.meta["salida"], t.meta["excel"],
                         t.meta["csv"], t)
            return
        self._cola_activa = False
        resumen = self._resumen_lote()
        self._lote = []
        self._log("Cola terminada" + (f": {resumen}." if resumen else "."), "OK")

    def _reanudar(self, job):
        if self.busy or self._descargando:
            messagebox.showinfo("Hay otra tarea en curso", "Espera a que termine la tarea actual para reanudar.")
            return False
        self._lanzar(job.station(), job.parametros(), job.ini(), job.fin(), job.meta["salida"], job.meta["excel"],
                     job.meta["csv"], job)
        return True

    def _generar_parcial(self, job):
        """Guarda un archivo con los meses ya descargados, sin reanudar (el trabajo sigue pendiente)."""
        if self.busy or self._descargando:
            messagebox.showinfo("Hay otra tarea en curso", "Espera a que termine la tarea actual.")
            return False
        st, sel = job.station(), job.parametros()

        def tarea():
            try:
                df, hasta, faltan = job.parcial()
                if df is None or hasta is None:
                    raise ScrapeError("Este trabajo todavía no tiene meses descargados.")
                self.q.put(("log", "INFO", "Guardando archivos..."))
                nota = ("Archivo parcial. Meses que faltan: " + ", ".join(faltan) + ".") if faltan else None
                archivos, filas = exporter.save(df, st, sel, job.ini().strftime(FMT), hasta.strftime(FMT),
                                                job.meta["salida"], excel=job.meta["excel"], csv=job.meta["csv"],
                                                notas=nota)
                self.q.put(("done", archivos, filas, ["Archivo parcial: el trabajo sigue en «Pendientes»."]))
            except (ScrapeError, OSError, ValueError) as e:
                self.q.put(("error", str(e)))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error", f"Error inesperado: {type(e).__name__}: {e}"))
        self._enviar(tarea)
        return True
