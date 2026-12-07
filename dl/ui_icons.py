"""Íconos de los botones: se dibujan con PIL (mismo método que las casillas en ui_theme), así escalan con
el DPI de la pantalla y se pintan del color exacto que pida cada estilo de botón (blanco en Primary.TButton,
azul en Ghost.TButton, tinta en Chip.TButton), sin depender de ningún archivo de imagen externo."""
from PIL import Image, ImageDraw, ImageTk

SS = 4          # supersampling: se dibuja 4x más grande y se reduce, para que los bordes salgan suaves


def _refrescar(d, S, c):
    g = max(1, int(S * 0.11))
    caja = (S * 0.16, S * 0.16, S * 0.84, S * 0.84)
    d.arc(caja, start=15, end=300, fill=c, width=g)
    px, py = S * 0.80, S * 0.195
    d.polygon([(px, py), (px - S * 0.22, py - S * 0.02), (px - S * 0.07, py + S * 0.20)], fill=c)


def _carpeta(d, S, c):
    g = max(1, int(S * 0.10))
    x0, y0, x1, y1 = S * 0.12, S * 0.30, S * 0.88, S * 0.82
    d.rectangle((x0, y0 - S * 0.12, x0 + S * 0.34, y0), fill=c)
    d.rectangle((x0, y0, x1, y1), outline=c, width=g)


def _descargar(d, S, c):
    g = max(1, int(S * 0.11))
    cx = S * 0.5
    d.line((cx, S * 0.14, cx, S * 0.58), fill=c, width=g)
    d.polygon([(S * 0.26, S * 0.50), (S * 0.74, S * 0.50), (cx, S * 0.78)], fill=c)
    d.line((S * 0.16, S * 0.88, S * 0.84, S * 0.88), fill=c, width=g)


def _cancelar(d, S, c):
    g = max(1, int(S * 0.12))
    m = S * 0.22
    d.line((m, m, S - m, S - m), fill=c, width=g)
    d.line((S - m, m, m, S - m), fill=c, width=g)


def _cola_mas(d, S, c):
    g = max(1, int(S * 0.09))
    for y, largo in ((0.24, 0.56), (0.46, 0.56), (0.68, 0.34)):
        d.line((S * 0.12, S * y, S * (0.12 + largo), S * y), fill=c, width=g)
    cx, cy, r = S * 0.76, S * 0.68, S * 0.16
    d.line((cx - r, cy, cx + r, cy), fill=c, width=g)
    d.line((cx, cy - r, cx, cy + r), fill=c, width=g)


def _pendientes(d, S, c):
    g = max(1, int(S * 0.10))
    d.ellipse((S * 0.14, S * 0.14, S * 0.86, S * 0.86), outline=c, width=g)
    cx, cy = S * 0.5, S * 0.5
    d.line((cx, cy, cx, S * 0.28), fill=c, width=g)
    d.line((cx, cy, S * 0.68, cy), fill=c, width=g)


def _pausa(d, S, c):
    w = S * 0.16
    d.rectangle((S * 0.26, S * 0.18, S * 0.26 + w, S * 0.82), fill=c)
    d.rectangle((S * 0.58, S * 0.18, S * 0.58 + w, S * 0.82), fill=c)


def _reproducir(d, S, c):
    d.polygon([(S * 0.28, S * 0.16), (S * 0.28, S * 0.84), (S * 0.82, S * 0.5)], fill=c)


def _arriba(d, S, c):
    g = max(1, int(S * 0.12))
    cx = S * 0.5
    d.line((cx, S * 0.80, cx, S * 0.28), fill=c, width=g)
    d.polygon([(cx, S * 0.14), (S * 0.28, S * 0.42), (S * 0.72, S * 0.42)], fill=c)


def _abajo(d, S, c):
    g = max(1, int(S * 0.12))
    cx = S * 0.5
    d.line((cx, S * 0.20, cx, S * 0.72), fill=c, width=g)
    d.polygon([(cx, S * 0.86), (S * 0.28, S * 0.58), (S * 0.72, S * 0.58)], fill=c)


def _archivo(d, S, c):
    g = max(1, int(S * 0.09))
    x0, y0, x1, y1 = S * 0.22, S * 0.12, S * 0.78, S * 0.88
    d.rectangle((x0, y0, x1, y1), outline=c, width=g)
    for y in (0.34, 0.5, 0.66):
        d.line((x0 + S * 0.12, S * y, x1 - S * 0.12, S * y), fill=c, width=max(1, g - 1))


def _papelera(d, S, c):
    g = max(1, int(S * 0.09))
    d.line((S * 0.20, S * 0.28, S * 0.80, S * 0.28), fill=c, width=g)
    d.rectangle((S * 0.30, S * 0.28, S * 0.70, S * 0.86), outline=c, width=g)
    d.line((S * 0.40, S * 0.14, S * 0.60, S * 0.14), fill=c, width=g)
    for x in (0.42, 0.5, 0.58):
        d.line((S * x, S * 0.38, S * x, S * 0.76), fill=c, width=max(1, g - 1))


def _mas(d, S, c):
    g = max(1, int(S * 0.13))
    d.line((S * 0.5, S * 0.18, S * 0.5, S * 0.82), fill=c, width=g)
    d.line((S * 0.18, S * 0.5, S * 0.82, S * 0.5), fill=c, width=g)


def _menos(d, S, c):
    g = max(1, int(S * 0.13))
    d.line((S * 0.18, S * 0.5, S * 0.82, S * 0.5), fill=c, width=g)


def _objetivo(d, S, c):
    g = max(1, int(S * 0.09))
    d.ellipse((S * 0.16, S * 0.16, S * 0.84, S * 0.84), outline=c, width=g)
    d.ellipse((S * 0.42, S * 0.42, S * 0.58, S * 0.58), fill=c)
    for x0, y0, x1, y1 in ((0.46, 0.02, 0.54, 0.14), (0.46, 0.86, 0.54, 0.98),
                          (0.02, 0.46, 0.14, 0.54), (0.86, 0.46, 0.98, 0.54)):
        d.rectangle((S * x0, S * y0, S * x1, S * y1), fill=c)


def _marcador(d, S, c):
    """Pin de mapa: la punta queda exactamente en el borde inferior del cuadrado (para anclarlo con
    anchor='s' sobre el punto geográfico exacto)."""
    r = S * 0.24
    cx, base = S * 0.5, S * 0.98
    d.polygon([(cx - r, base - 2.1 * r), (cx + r, base - 2.1 * r), (cx, base)], fill=c)
    d.ellipse((cx - r, base - 4.1 * r, cx + r, base - 2.1 * r), fill=c, outline="white", width=max(1, int(S * 0.025)))
    pr = r * 0.4
    d.ellipse((cx - pr, base - 3.1 * r - pr, cx + pr, base - 3.1 * r + pr), fill="white")


DIBUJOS = {
    "refrescar": _refrescar,
    "carpeta": _carpeta,
    "descargar": _descargar,
    "cancelar": _cancelar,
    "cola_mas": _cola_mas,
    "pendientes": _pendientes,
    "pausa": _pausa,
    "reproducir": _reproducir,
    "arriba": _arriba,
    "abajo": _abajo,
    "archivo": _archivo,
    "papelera": _papelera,
    "mas": _mas,
    "menos": _menos,
    "objetivo": _objetivo,
    "marcador": _marcador,
}


def crear(nombre, tam, color):
    """Ícono `nombre` de `tam` px (ya escalado con la pantalla), pintado de `color`."""
    S = tam * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    DIBUJOS[nombre](ImageDraw.Draw(im), S, color)
    return ImageTk.PhotoImage(im.resize((tam, tam), Image.LANCZOS))
