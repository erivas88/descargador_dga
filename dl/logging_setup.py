"""Logging a archivo y captura de errores no controlados.

El .exe se compila con --windowed (sin consola), así que sin esto un fallo fuera de los try/except del
código (un error de programación, una pantalla que no se pudo construir) no deja ningún rastro: la
aplicación simplemente se cierra o queda colgada y nadie puede saber por qué.
"""
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import config

log = logging.getLogger("dl")


def iniciar():
    """Registra en `config.LOG_FILE` (rotado, no crece sin límite) y agrega los errores no controlados,
    sean del hilo principal o de un hilo de descarga."""
    config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(config.LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    anterior = sys.excepthook

    def _excepthook(tipo, valor, tb):
        log.critical("Error no controlado", exc_info=(tipo, valor, tb))
        anterior(tipo, valor, tb)

    sys.excepthook = _excepthook

    def _thread_hook(args):
        log.critical("Error no controlado en el hilo %s", args.thread.name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = _thread_hook
