"""Crea la ficha (PNG) de una rodada de datos/rodadas.csv y la abre.

Uso:
    python ficha.py 2026-09-13              # genera fichas/rodada_2026-09-13.png y la abre
    python ficha.py 2026-09-13 --no-abrir   # solo la genera

Colores (de CLAUDE.md): el tono depende de los km de la rodada comparada contra
todas las de su mismo tipo — más claro = menos km, más oscuro = más km.
"""
import csv
import os
import sys
import time
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from matplotlib.patches import Rectangle

PROYECTO = Path(__file__).resolve().parents[3]  # .claude/skills/rodada/ficha.py → raíz
RANGO_COLOR = {"Cerro": ("#FCB55F", "#F77A02"), "Urbana": ("#91CFF8", "#0E8EE3")}
SUPERFICIE, TEXTO, TEXTO_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e6e5e1"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def tono(tipo, t):
    """t = 0 → color claro (menos km); t = 1 → color oscuro (más km)."""
    claro, oscuro = (to_rgb(c) for c in RANGO_COLOR[tipo])
    return tuple(a + (b - a) * t for a, b in zip(claro, oscuro))


def fecha_larga(d):
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def tiempo_legible(hms):
    h, m, s = (int(x) for x in hms.split(":"))
    texto = f"{h} h {m:02d} min" if h else f"{m} min"
    return texto + (f" {s:02d} s" if s else "")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("Uso: python ficha.py AAAA-MM-DD [--no-abrir]")
    fecha = args[0]

    # Regla de CLAUDE.md: nunca hay rodadas después de hoy; las de fecha futura se ignoran.
    hoy = date.today().isoformat()
    if fecha > hoy:
        sys.exit(f"El {fecha} todavía no llega (hoy es {hoy}): nunca hay rodadas después de hoy.")
    with open(PROYECTO / "datos" / "rodadas.csv", encoding="utf-8") as f:
        filas = [r for r in csv.DictReader(f) if r["fecha"] <= hoy]
    encontradas = [r for r in filas if r["fecha"] == fecha]
    if not encontradas:
        fechas = [x["fecha"] for x in filas]
        sys.exit(f"No hay rodada el {fecha}. Fechas disponibles: "
                 f"{min(fechas)} a {max(fechas)} (no todos los días).")
    r = encontradas[0]  # máximo una rodada por día

    tipo, km = r["tipo"], float(r["km"])
    mismas = [float(x["km"]) for x in filas if x["tipo"] == tipo]
    lo, hi = min(mismas), max(mismas)
    t = (km - lo) / (hi - lo) if hi > lo else 1.0
    color = tono(tipo, t)

    fig = plt.figure(figsize=(8, 4.6), dpi=200)
    fig.patch.set_facecolor(SUPERFICIE)
    ft = fig.transFigure

    # Banda superior con el color de la rodada
    fig.add_artist(Rectangle((0, 0.86), 1, 0.14, transform=ft, facecolor=color, edgecolor="none"))
    fig.text(0.05, 0.93, "CERRO" if tipo == "Cerro" else "URBANA",
             va="center", fontsize=12, fontweight="bold", color=TEXTO)
    fig.text(0.95, 0.93, "FICHA DE RODADA", va="center", ha="right", fontsize=9, color=TEXTO)

    # Ruta y fecha
    fig.text(0.05, 0.73, r["ruta"], fontsize=22, fontweight="bold", color=TEXTO, va="center")
    fig.text(0.05, 0.635, fecha_larga(date.fromisoformat(fecha)).capitalize(),
             fontsize=11, color=TEXTO_2, va="center")

    # Datos: cuatro columnas
    datos = [
        (f"{km:.1f} km", "DISTANCIA"),
        (f"{float(r['desnivel_m']):,.0f} m", "DESNIVEL"),
        (tiempo_legible(r["tiempo"]), "TIEMPO"),
        (f"{float(r['velocidad_promedio_kmh']):.1f} km/h", "VELOCIDAD PROMEDIO"),
    ]
    ancho = 0.9 / len(datos)
    for i, (valor, etiqueta) in enumerate(datos):
        x = 0.05 + i * ancho
        if i:
            fig.add_artist(plt.Line2D([x - 0.02, x - 0.02], [0.33, 0.51], transform=ft,
                                      color=GRID, linewidth=1))
        fig.text(x, 0.45, valor, fontsize=17, fontweight="bold", color=TEXTO, va="center")
        fig.text(x, 0.365, etiqueta, fontsize=8, color=TEXTO_2, va="center")

    # Dónde queda esta rodada dentro del rango de su tipo (el mismo degradado de las gráficas)
    n = len(mismas)
    grupo = f"las {n} subidas al Cerro" if tipo == "Cerro" else f"las {n} rodadas urbanas"
    fig.text(0.05, 0.225, f"Distancia comparada con {grupo}", fontsize=8.5, color=TEXTO_2, va="center")
    x0, x1, y0, alto, pasos = 0.05, 0.95, 0.12, 0.05, 120
    for j in range(pasos):
        fig.add_artist(Rectangle((x0 + (x1 - x0) * j / pasos, y0), (x1 - x0) / pasos + 0.001, alto,
                                 transform=ft, facecolor=tono(tipo, j / (pasos - 1)), edgecolor="none"))
    xm = x0 + (x1 - x0) * t
    fig.add_artist(plt.Line2D([xm, xm], [y0 - 0.015, y0 + alto + 0.015], transform=ft,
                              color=SUPERFICIE, linewidth=5, solid_capstyle="butt"))
    fig.add_artist(plt.Line2D([xm, xm], [y0 - 0.015, y0 + alto + 0.015], transform=ft,
                              color=TEXTO, linewidth=2, solid_capstyle="butt"))
    fig.text(x0, 0.075, f"{lo:.1f} km", fontsize=8, color=TEXTO_2, va="center", ha="left")
    fig.text(x1, 0.075, f"{hi:.1f} km", fontsize=8, color=TEXTO_2, va="center", ha="right")

    carpeta = PROYECTO / "fichas"
    carpeta.mkdir(exist_ok=True)
    salida = carpeta / f"rodada_{fecha}.png"
    # El visor de imágenes de Windows a veces bloquea el archivo un momento; reintenta antes de fallar.
    for intento in range(5):
        try:
            fig.savefig(salida, facecolor=SUPERFICIE)
            break
        except OSError:
            if intento == 4:
                raise
            time.sleep(1)
    print(f"Guardado: {salida}")
    print(f"{r['ruta']} · {tipo} · {km:.1f} km · {r['desnivel_m']} m · {r['tiempo']} · "
          f"{r['velocidad_promedio_kmh']} km/h")

    if "--no-abrir" not in sys.argv:
        os.startfile(salida)


if __name__ == "__main__":
    main()
