"""Punto de entrada: python descargador.py"""
import ctypes

try:  # interfaz nítida con escalado de pantalla (125 %, 150 %...)
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:  # noqa: BLE001
    pass

from dl.ui import main  # noqa: E402

if __name__ == "__main__":
    main()
