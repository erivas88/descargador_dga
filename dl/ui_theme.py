"""Paleta de colores y estilos ttk (tema visual de GP Consultores).

`TemaMixin` no guarda estado propio: dibuja a partir de lo que ya puso `App` (self._s, self.f_body,
self.f_title). Se mezcla en `App` solo para mantener `dl/ui.py` enfocado en el flujo de la aplicación.
"""
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from . import ui_icons

# Paleta tomada del logo de GP Consultores (degradé verde -> azul y gris carbón)
BG = "#F2F6F7"        # niebla
SURF = "#FFFFFF"
INK = "#26343B"
SOFT = "#66777F"
LINE = "#D9E3E7"
BLUE = "#0288E4"
BLUE_DK = "#0275C7"
TEAL = "#1FA394"
GREEN = "#3DB54A"
RED = "#C62F3A"
AMBER = "#B26A00"
SEL = "#DCEFFB"       # fila seleccionada
HOVER = "#EAF6F4"

GRADIENT = [(61, 181, 74), (31, 163, 148), (2, 136, 228)]


class TemaMixin:
    def _icono(self, nombre, color, tam=None):
        """Ícono de botón (dibujado con PIL, ver ui_icons). Se cachea por nombre+color+tamaño: Tkinter no
        retiene las PhotoImage por sí solo, así que hay que guardar la referencia en algún lado."""
        if not hasattr(self, "_iconos"):
            self._iconos = {}
        tam = tam or self._s(15)
        clave = (nombre, color, tam)
        if clave not in self._iconos:
            self._iconos[clave] = ui_icons.crear(nombre, tam, color)
        return self._iconos[clave]

    # ------------------------------------------------------------- estilos
    def _estilos(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        b, t = self.f_body, self.f_title
        st.configure(".", background=BG, foreground=INK, font=(b, 10), bordercolor=LINE,
                     focuscolor=BG, troughcolor=LINE)
        st.configure("Surf.TFrame", background=SURF)
        st.configure("Bar.TFrame", background=BG)
        st.configure("H1.TLabel", background=SURF, font=(t, 14, "bold"), foreground=INK)
        st.configure("Sub.TLabel", background=SURF, foreground=SOFT)
        st.configure("H2.TLabel", background=SURF, font=(t, 11, "bold"), foreground=INK)
        st.configure("Soft.TLabel", background=SURF, foreground=SOFT)
        st.configure("Count.TLabel", background=SURF, foreground=SOFT, font=(b, 9))
        st.configure("Surf.TLabel", background=SURF)
        st.configure("Name.TLabel", background=SURF, font=(b, 10, "bold"))
        st.configure("Info.TLabel", background=SURF, foreground=AMBER)
        st.configure("Bar.TLabel", background=BG, foreground=SOFT)

        st.configure("Search.TEntry", fieldbackground=SURF, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                     padding=(self._s(10), self._s(8)), insertcolor=INK)
        st.map("Search.TEntry", bordercolor=[("focus", BLUE)], lightcolor=[("focus", BLUE)],
               darkcolor=[("focus", BLUE)])
        st.configure("TEntry", fieldbackground=SURF, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                     padding=(self._s(8), self._s(6)))
        st.map("TEntry", bordercolor=[("focus", BLUE)], lightcolor=[("focus", BLUE)], darkcolor=[("focus", BLUE)])
        for nombre in ("TCombobox", "DateEntry"):
            st.map(nombre, fieldbackground=[("readonly", SURF)], foreground=[("readonly", INK)],
                   selectbackground=[("readonly", SURF)], selectforeground=[("readonly", INK)])
        st.configure("TCombobox", fieldbackground=SURF, background=SURF, bordercolor=LINE, arrowcolor=SOFT,
                     lightcolor=LINE, darkcolor=LINE, padding=(self._s(6), self._s(5)))

        st.configure("Tree.Treeview", background=SURF, fieldbackground=SURF, foreground=INK,
                     rowheight=self._s(28), borderwidth=0, font=(b, 10))
        st.map("Tree.Treeview", background=[("selected", SEL)], foreground=[("selected", INK)])
        st.configure("Tree.Treeview.Heading", background=SURF, foreground=SOFT, font=(b, 9), relief="flat",
                     borderwidth=0, padding=(self._s(6), self._s(6)))
        st.map("Tree.Treeview.Heading", background=[("active", SURF)])
        st.layout("Tree.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])   # sin borde interno

        self._casillas(st)
        for nombre, fuente in (("Param.TCheckbutton", (b, 10)), ("All.TCheckbutton", (b, 10, "bold"))):
            st.layout(nombre, [("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("GP.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"})]})]})])
            st.configure(nombre, background=SURF, foreground=INK, font=fuente, padding=(self._s(4), self._s(6)))
            st.map(nombre, background=[("active", HOVER)], foreground=[("disabled", SOFT)])

        st.configure("Primary.TButton", background=BLUE, foreground="#FFFFFF", font=(t, 10, "bold"),
                     borderwidth=0, padding=(self._s(22), self._s(11)), focuscolor=BLUE)
        st.map("Primary.TButton", background=[("disabled", "#B9D9F0"), ("pressed", BLUE_DK), ("active", BLUE_DK)],
               foreground=[("disabled", "#FFFFFF")])
        st.configure("Ghost.TButton", background=SURF, foreground=BLUE, font=(b, 10), bordercolor=LINE,
                     padding=(self._s(12), self._s(7)))
        st.map("Ghost.TButton", background=[("active", SEL), ("disabled", SURF)], foreground=[("disabled", SOFT)])
        st.configure("Ghost.TMenubutton", background=SURF, foreground=BLUE, font=(b, 10), bordercolor=LINE,
                     arrowcolor=SOFT, padding=(self._s(12), self._s(7)))
        st.map("Ghost.TMenubutton", background=[("active", SEL)])
        st.configure("Chip.TButton", background=SURF, foreground=INK, font=(b, 9), bordercolor=LINE,
                     padding=(self._s(10), self._s(4)))
        st.map("Chip.TButton", background=[("active", SEL)])
        st.configure("ChipSel.TButton", background=BLUE, foreground="#FFFFFF", font=(b, 9, "bold"),
                     bordercolor=BLUE, padding=(self._s(10), self._s(4)))
        st.map("ChipSel.TButton", background=[("active", BLUE_DK)])
        st.configure("GP.Horizontal.TProgressbar", troughcolor=LINE, background=TEAL, bordercolor=LINE,
                     lightcolor=TEAL, darkcolor=TEAL, thickness=self._s(6))
        st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])      # barra fina, sin flechas
        st.configure("Vertical.TScrollbar", background="#C3D0D6", troughcolor=SURF, bordercolor=SURF,
                     lightcolor="#C3D0D6", darkcolor="#C3D0D6", width=self._s(9), relief="flat")
        st.map("Vertical.TScrollbar", background=[("active", SOFT)], lightcolor=[("active", SOFT)],
               darkcolor=[("active", SOFT)])

        st.configure("Main.TNotebook", background=BG, borderwidth=0, tabmargins=(0, self._s(6), 0, 0))
        st.configure("Main.TNotebook.Tab", background=BG, foreground=SOFT, font=(b, 10),
                     padding=(self._s(18), self._s(9)), borderwidth=0)
        st.map("Main.TNotebook.Tab", background=[("selected", SURF)], foreground=[("selected", INK)])

    def _casillas(self, st):
        """Casillas dibujadas a medida (turquesa del logo): las del tema no escalan con la pantalla."""
        n, hueco, ss = self._s(18), self._s(8), 4

        def dibujar(marcada, deshabilitada):
            im = Image.new("RGBA", ((n + hueco) * ss, n * ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            caja = (0, 0, n * ss - 1, n * ss - 1)
            radio = int(n * ss * 0.24)
            if marcada:
                d.rounded_rectangle(caja, radio, fill="#9ED8D0" if deshabilitada else TEAL)
                pts = [(0.24 * n * ss, 0.53 * n * ss), (0.42 * n * ss, 0.71 * n * ss), (0.77 * n * ss, 0.31 * n * ss)]
                d.line(pts, fill="white", width=int(n * ss * 0.14), joint="curve")
            else:
                d.rounded_rectangle(caja, radio, fill=BG if deshabilitada else "white",
                                    outline="#C3D0D6" if deshabilitada else "#8FA3AC", width=int(ss * 1.6))
            return ImageTk.PhotoImage(im.resize((n + hueco, n), Image.LANCZOS))

        self._img_casillas = {(m, d): dibujar(m, d) for m in (False, True) for d in (False, True)}
        im = self._img_casillas
        st.element_create("GP.indicator", "image", im[(False, False)],
                          ("disabled", "selected", im[(True, True)]), ("disabled", im[(False, True)]),
                          ("selected", im[(True, False)]), sticky="w")

    def _pintar_degrade(self, e):
        self.grad.delete("all")
        w = max(e.width, 1)
        tramos = len(GRADIENT) - 1
        for x in range(0, w, 2):
            pos = x / w * tramos
            i = min(int(pos), tramos - 1)
            f = pos - i
            a, b = GRADIENT[i], GRADIENT[i + 1]
            c = "#%02x%02x%02x" % tuple(int(a[j] + (b[j] - a[j]) * f) for j in range(3))
            self.grad.create_line(x, 0, x, e.height, fill=c, width=2)
