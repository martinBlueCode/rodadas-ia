"""Lee datos/rodadas.csv y genera desnivel_por_mes.png.

Misma idea que grafica_km_mes.py, pero con el desnivel (m). Cada barra es un mes;
dentro de cada tipo (Cerro abajo, Urbana arriba) hay un bloque por rodada.
Su tono va del color claro (menos desnivel) al oscuro (más desnivel), comparado
contra todas las rodadas de su mismo tipo.
"""
import csv
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from matplotlib.offsetbox import AnchoredOffsetbox, DrawingArea, HPacker, TextArea
from matplotlib.patches import Rectangle

RAIZ = Path(__file__).resolve().parent.parent  # scripts/ → raíz del proyecto
# (claro = rodada con menos desnivel, oscuro = rodada con más desnivel)
RANGO_COLOR = {"Cerro": ("#FCB55F", "#F77A02"), "Urbana": ("#91CFF8", "#0E8EE3")}
TIPOS = ("Cerro", "Urbana")  # orden de apilado: de abajo hacia arriba
SUPERFICIE, TEXTO, TEXTO_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e6e5e1"
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")


def tono(tipo, t):
    """t = 0 → color claro (menos desnivel); t = 1 → color oscuro (más desnivel)."""
    claro, oscuro = (to_rgb(c) for c in RANGO_COLOR[tipo])
    return tuple(a + (b - a) * t for a, b in zip(claro, oscuro))


def miles(n):
    """1234 → '1,234'."""
    return f"{n:,.0f}"


# rodadas_mes[tipo][(año, mes)] = lista de desnivel (m) de cada rodada, en orden de fecha.
# Regla de CLAUDE.md: nunca hay rodadas después de hoy, así que las de fecha futura se ignoran.
hoy = date.today()
rodadas_mes = {t: defaultdict(list) for t in TIPOS}
with open(RAIZ / "datos" / "rodadas.csv", encoding="utf-8") as f:
    for fila in sorted(csv.DictReader(f), key=lambda r: r["fecha"]):
        d = date.fromisoformat(fila["fecha"])
        if d > hoy:
            continue
        rodadas_mes[fila["tipo"]][(d.year, d.month)].append(float(fila["desnivel_m"]))

meses = sorted(set().union(*(rodadas_mes[t] for t in TIPOS)))
rango = {}
for t in TIPOS:
    todos = [m for lista in rodadas_mes[t].values() for m in lista]
    rango[t] = (min(todos), max(todos))

fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)
fig.patch.set_facecolor(SUPERFICIE)
ax.set_facecolor(SUPERFICIE)

totales = []
for i, mes in enumerate(meses):
    base = 0.0
    for t in TIPOS:
        lo, hi = rango[t]
        for m in rodadas_mes[t][mes]:
            ax.bar(i, m, width=0.6, bottom=base, color=tono(t, (m - lo) / (hi - lo) if hi > lo else 1),
                   edgecolor=SUPERFICIE, linewidth=1.2)
            base += m
    totales.append(base)

margen = max(totales) * 0.012
for i, total in enumerate(totales):
    ax.text(i, total + margen, f"{miles(total)} m", ha="center", va="bottom", fontsize=9, color=TEXTO_2)

ax.set_xticks(range(len(meses)), [MESES[mes - 1] for _, mes in meses])
ax.set_ylabel("desnivel (m)", color=TEXTO_2)
ax.set_ylim(0, max(totales) * 1.12)
ax.yaxis.set_major_formatter(lambda v, _: miles(v))

n = {t: sum(len(v) for v in rodadas_mes[t].values()) for t in TIPOS}
d_cerro = sum(sum(v) for v in rodadas_mes["Cerro"].values())
ax.set_title("Desnivel por mes", loc="left", fontsize=14, fontweight="bold", color=TEXTO, pad=36)
ax.text(0, 1.065,
        f"{len(meses)} meses · {miles(sum(totales))} m en total · "
        f"{d_cerro / sum(totales):.0%} en {n['Cerro']} subidas al Cerro",
        transform=ax.transAxes, fontsize=9, color=TEXTO_2)
ax.text(0, 1.02, "Cada bloque es una rodada · tono más oscuro = más desnivel",
        transform=ax.transAxes, fontsize=8.5, color=TEXTO_2, style="italic")


# Leyenda: "Rodadas  ▮▮▮ URBANA  ▮▮▮ CERRO" — cada muestra va del tono claro al completo
def entrada(tipo):
    muestra = DrawingArea(30, 16)
    for j, t in enumerate((0, 0.5, 1)):
        muestra.add_artist(Rectangle((j * 10, 0), 10, 16, facecolor=tono(tipo, t), edgecolor="none"))
    texto = TextArea(tipo.upper(), textprops=dict(color=TEXTO_2, fontsize=9))
    return HPacker(children=[muestra, texto], align="center", pad=0, sep=5)


leyenda = HPacker(
    children=[TextArea("Rodadas", textprops=dict(color=TEXTO, fontsize=9, fontweight="bold")),
              entrada("Urbana"), entrada("Cerro")],
    align="center", pad=0, sep=14)
ax.add_artist(AnchoredOffsetbox(loc="lower right", child=leyenda, frameon=False, borderpad=0,
                                bbox_to_anchor=(1, 1.14), bbox_transform=ax.transAxes))

ax.yaxis.grid(True, color=GRID, linewidth=0.8)
ax.set_axisbelow(True)
for lado in ("top", "right", "left"):
    ax.spines[lado].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.tick_params(colors=TEXTO_2, length=0)

fig.tight_layout()
salida = RAIZ / "graficas" / "desnivel_por_mes.png"
salida.parent.mkdir(exist_ok=True)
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
