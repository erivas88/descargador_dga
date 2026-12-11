"""Recorre las estaciones del catálogo y guarda los parámetros de cada una (modo consola).

Uso:
    python actualizar_parametros.py                 # solo las estaciones que aún no tienen parámetros guardados
    python actualizar_parametros.py --todas         # también renueva las ya guardadas (empieza por las más antiguas)
    python actualizar_parametros.py --max 200       # se detiene tras 200 consultas (para repartir en varios días)
    python actualizar_parametros.py --pausa 3       # segundos entre consultas (por defecto 1.5; cortesía al MOP)
    python actualizar_parametros.py --filtro 0100   # solo códigos/nombres que contengan ese texto
    python actualizar_parametros.py --actualizar-listado   # vuelve a leer la lista de estaciones del SNIA primero

Se puede interrumpir con Ctrl+C y continuar después: lo ya guardado se conserva (se vuelca al disco cada 25
estaciones). Códigos de salida: 0 todo bien, 1 hubo estaciones con error, 130 interrumpido.
No abrir al mismo tiempo el Descargador: ambos escriben el mismo catalogo.json.
"""
import argparse
import sys
import time
import unicodedata
from datetime import datetime

from dl import catalog, config
from dl.scraper import ScrapeError, SniaClient

VOLCAR_CADA = 25


def _norm(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _hms(seg):
    seg = int(seg)
    return f"{seg // 3600}:{seg % 3600 // 60:02d}:{seg % 60:02d}"


def main():
    ap = argparse.ArgumentParser(description="Guarda los parámetros de cada estación del SNIA en el catálogo local.")
    ap.add_argument("--todas", action="store_true", help="renovar también las estaciones ya guardadas")
    ap.add_argument("--max", type=int, default=0, help="máximo de consultas en esta corrida (0 = sin límite)")
    ap.add_argument("--pausa", type=float, default=1.5, help="segundos entre consultas (por defecto 1.5)")
    ap.add_argument("--filtro", default="", help="solo estaciones cuyo código o nombre contenga este texto")
    ap.add_argument("--actualizar-listado", action="store_true", help="releer la lista de estaciones del SNIA")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

    cat = catalog.Catalog(config.CATALOG_FILE)
    cliente = SniaClient()
    try:
        guardado = cat.estaciones()
        if a.actualizar_listado or guardado is None:
            print("Leyendo la lista de estaciones del SNIA...")
            cat.guardar_estaciones(cliente.list_stations())
            guardado = cat.estaciones()
        estaciones = guardado[0]

        if a.filtro:
            f = _norm(a.filtro)
            estaciones = [s for s in estaciones if f in _norm(s.texto)]
        fechas = {s.codigo: (cat.parametros(s.codigo) or (None, ""))[1] for s in estaciones}
        pendientes = [s for s in estaciones if not fechas[s.codigo]]
        if a.todas:
            pendientes += sorted((s for s in estaciones if fechas[s.codigo]), key=lambda s: fechas[s.codigo])
        if a.max > 0:
            pendientes = pendientes[:a.max]

        total = len(pendientes)
        print(f"Estaciones en el catálogo: {len(estaciones)} | con parámetros: "
              f"{len(estaciones) - sum(1 for s in estaciones if not fechas[s.codigo])} | a consultar ahora: {total}")
        if not total:
            print("Nada por hacer.")
            return 0

        ok = cambios = 0
        errores, vacias = [], []
        t0 = time.time()
        interrumpido = False
        try:
            for i, st in enumerate(pendientes, start=1):
                try:
                    antes = cat.parametros(st.codigo)
                    params = cliente.list_parameters(st)
                    cat.guardar_parametros(st.codigo, params, volcar=False)
                    ok += 1
                    marca = ""
                    if antes is not None and [p.value for p in antes[0]] != [p.value for p in params]:
                        cambios += 1
                        marca = "  (cambió)"
                    estado = f"{len(params)} parámetros{marca}"
                except ScrapeError as e:
                    if "no muestra parámetros" in str(e):
                        vacias.append(st.codigo)
                        estado = "sin parámetros en el SNIA"
                    else:
                        errores.append(st.codigo)
                        estado = f"ERROR: {e}"
                except Exception as e:  # noqa: BLE001
                    errores.append(st.codigo)
                    estado = f"ERROR: {e}"
                transcurrido = time.time() - t0
                resto = transcurrido / i * (total - i)
                print(f"[{i}/{total}] {st.texto[:60]:<60} {estado} | quedan ~{_hms(resto)}", flush=True)
                if i % VOLCAR_CADA == 0:
                    cat.volcar()
                if i < total:
                    time.sleep(a.pausa)
        except KeyboardInterrupt:
            interrumpido = True
            print("\nInterrumpido: se guarda lo avanzado...")
        finally:
            cat.volcar()

        print(f"\nTerminado {datetime.now():%d/%m/%Y %H:%M} en {_hms(time.time() - t0)}: "
              f"{ok} guardadas, {cambios} con cambios, {len(vacias)} sin parámetros, {len(errores)} con error.")
        if errores:
            print("Con error (reintentar ejecutando de nuevo):", ", ".join(errores))
        if interrumpido:
            return 130
        return 1 if errores else 0
    finally:
        cliente.close()


if __name__ == "__main__":
    sys.exit(main())
