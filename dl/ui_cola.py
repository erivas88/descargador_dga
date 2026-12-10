"""Tablero de la cola: una ficha por estación que muestra, en el panel de avance, qué está pendiente,
cuál se descarga ahora (con su avance por meses), cuáles terminaron y cuáles quedaron con meses por reintentar.

`ColaMixin` se mezcla en `App`; usa self.cola_cv, self._estado, self._descargando, self.f_body y self._s.
"""
import time

from .ui_theme import AMBER, BLUE, GREEN, LINE, RED, SOFT


def _oscuro(hex_, f=0.72):
    h = hex_.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r * f), int(g * f), int(b * f))


class ColaMixin:
    _lote = []           # una entrada por estación de la tanda en marcha

    # ------------------------------------------------------------- estado de la tanda
    def _armar_lote(self, trabajos):
        """Registra la tanda que se va a descargar (en el orden en que se hará)."""
        self._lote = [{"id": t.id, "codigo": t.station().codigo, "texto": t.station().texto,
                       "estado": "pend", "hechos": t.hechos, "total": t.total, "t0": None, "dur": None}
                      for t in trabajos]

    def _entrada(self, job):
        if job is None:
            return None
        return next((e for e in self._lote if e["id"] == job.id), None)

    def _lote_activo(self, job):
        e = self._entrada(job)
        if e is not None:
            e["estado"], e["t0"] = "act", time.time()

    def _lote_cerrar(self, tipo):
        """Cierra la ficha de la estación que acaba de terminar: ok, parcial (quedan meses) o fallo."""
        e = self._entrada(self._job)
        if e is None or e["estado"] != "act":
            return
        e["dur"] = time.time() - (e["t0"] or time.time())
        if tipo == "error":
            e["estado"] = "fallo"
        elif self._job is not None and self._job.dir.exists():
            e["estado"] = "parcial"
        else:
            e["estado"] = "ok"
            e["hechos"] = e["total"]

    def _resumen_lote(self):
        c = {}
        for e in self._lote:
            c[e["estado"]] = c.get(e["estado"], 0) + 1
        partes = [f"{c['ok']} completa{'s' if c['ok'] != 1 else ''}" if c.get("ok") else "",
                  f"{c['parcial']} con meses pendientes" if c.get("parcial") else "",
                  f"{c['fallo']} con error" if c.get("fallo") else "",
                  f"{c['pend']} sin descargar" if c.get("pend") else ""]
        return ", ".join(p for p in partes if p)

    def _prefijo_cola(self):
        if len(self._lote) < 2:
            return ""
        k = next((i for i, e in enumerate(self._lote, 1) if e["estado"] == "act"), None)
        if k is None:
            return ""
        return f"Cola {k} de {len(self._lote)} · {self._lote[k - 1]['codigo']}  ·  "

    def _stats_cola(self):
        """Texto de avance de la tanda: estaciones listas y tiempo estimado."""
        if len(self._lote) < 2:
            return ""
        n = len(self._lote)
        hechas = [e for e in self._lote if e["estado"] in ("ok", "parcial", "fallo")]
        txt = f"cola: {len(hechas)} de {n} estaciones"
        durs = [e["dur"] for e in hechas if e["dur"]]
        if durs:
            resta = n - len(hechas)
            txt += f"  ·  faltan ~{self._dur(sum(durs) / len(durs) * resta)} para terminarlas todas"
        return txt

    # ------------------------------------------------------------- dibujo
    def _dibujar_cola(self):
        c, lote = self.cola_cv, self._lote
        if len(lote) < 2 or not self._descargando:
            c.grid_remove()
            return
        c.grid()
        c.delete("all")
        s = self._s
        n = len(lote)
        compacto = n > 24
        cw, ch = (s(78), s(24)) if compacto else (s(150), s(42))
        gap = s(6)
        ancho = max(c.winfo_width(), s(400))
        cols = max(1, int((ancho + gap) // (cw + gap)))
        cw = (ancho - gap * (cols - 1)) / cols                # reparte el ancho sobrante
        filas = -(-n // cols)
        c.configure(height=filas * (ch + gap) - gap)
        pulso = int(time.time() * 2) % 2
        pausado = self._t_pausa_ini is not None or self._pausando
        base = {"pend": ("#EEF2F4", SOFT), "ok": (GREEN, "#FFFFFF"), "fallo": (RED, "#FFFFFF"),
                "parcial": (AMBER, "#FFFFFF"),
                "act": ("#E0A030" if pausado else (BLUE if pulso else "#4FA9E6"), "#FFFFFF")}
        for i, e in enumerate(lote):
            x, y = (i % cols) * (cw + gap), (i // cols) * (ch + gap)
            fondo, texto = base[e["estado"]]
            c.create_rectangle(x, y, x + cw, y + ch, fill=fondo, outline=LINE if e["estado"] == "pend" else "")
            if e["estado"] == "act" and self._estado:
                hechos, total = sum(1 for m in self._estado if m in ("ok", "vacio", "fallo")), len(self._estado)
            else:
                hechos, total = e["hechos"], e["total"]
            marca = {"ok": "✓ ", "fallo": "✕ ", "parcial": "! "}.get(e["estado"], "")
            if compacto:
                c.create_text(x + cw / 2, y + ch / 2, text=marca + e["codigo"][:8], fill=texto,
                              font=(self.f_body, 8, "bold"))
            else:
                nombre = e["texto"][len(e["codigo"]):].strip() or e["texto"]
                c.create_text(x + s(8), y + s(10), text=marca + e["codigo"], anchor="w", fill=texto,
                              font=(self.f_body, 9, "bold"))
                c.create_text(x + s(8), y + s(23), text=nombre[:int(cw / s(6.2))], anchor="w", fill=texto,
                              font=(self.f_body, 8))
                if e["estado"] == "act" or (e["estado"] == "pend" and hechos):
                    c.create_text(x + cw - s(8), y + s(10), text=f"{hechos}/{total}", anchor="e", fill=texto,
                                  font=(self.f_body, 8))
                by, bh = y + ch - s(5), s(5)                  # barra de avance de meses, al pie de la ficha
                pista = _oscuro(fondo, 0.8) if e["estado"] != "pend" else "#D8E0E4"
                c.create_rectangle(x, by, x + cw, by + bh, fill=pista, outline="")
                frac = 1.0 if e["estado"] in ("ok", "parcial", "fallo") and total else (hechos / total if total else 0)
                if e["estado"] == "ok":
                    frac = 1.0
                elif e["estado"] in ("parcial", "fallo"):
                    frac = hechos / total if total else 0
                if frac > 0:
                    c.create_rectangle(x, by, x + cw * frac, by + bh, fill="#FFFFFF" if e["estado"] != "pend" else BLUE,
                                       outline="")
