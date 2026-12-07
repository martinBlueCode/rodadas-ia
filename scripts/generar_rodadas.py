"""Genera datos/rodadas.csv con rodadas de ejemplo del 1 de enero al 31 de diciembre de 2026.

Reglas:
  - De 3 a 7 rodadas por semana (máximo 1 por día).
  - Cada rodada tiene la misma probabilidad de ser Cerro o Urbana (50/50).
  - Al menos 1 subida al Cerro por semana.
  - Cada rodada, de Cerro o Urbana, mide entre 35 y 100 km (mismo rango para las dos).
  - Cada rodada tiene su propia ruta GPX, única (datos/rutas/AAAA-MM-DD.gpx, columna gpx): sus km y su
    desnivel son los de su GPX.

Primero arma el calendario (fecha, tipo, km objetivo y velocidad de cada rodada) y después
scripts/generar_rutas.py traza una ruta al azar para cada una (necesita internet; tarda ~20 min).

Uso:  python scripts/generar_rodadas.py            -> datos nuevos cada vez
      python scripts/generar_rodadas.py 42         -> siempre los mismos datos (semilla 42)
(Para conservar las fechas y tipos del CSV actual y solo trazar rutas nuevas: scripts/generar_rutas.py)
"""
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from rutas_gpx import CARPETA_RUTAS, leer_rutas

RAIZ = Path(__file__).resolve().parent.parent  # scripts/ → raíz del proyecto
INICIO = date(2026, 1, 1)
FIN = date(2026, 12, 31)
KM_RODADA = (35, 100)  # mismo rango de km para Cerro y Urbana
RODADAS_SEMANA = (3, 5)
PROB_CERRO = 0.5  # misma probabilidad de Cerro que de Urbana
COLUMNAS = ["fecha", "ruta", "tipo", "km", "desnivel_m", "tiempo", "velocidad_promedio_kmh", "gpx"]


def fila(fecha, ruta, velocidad):
    """Rodada por la `ruta` (dict de rutas_gpx): km y desnivel del GPX; tiempo según la velocidad."""
    km = ruta["km"]
    minutos = round(km / velocidad * 60)
    return {
        "fecha": fecha.isoformat(), "ruta": ruta["nombre"], "tipo": ruta["tipo"], "km": f"{km:.1f}",
        "desnivel_m": ruta["desnivel_m"],
        "tiempo": f"{minutos // 60:02d}:{minutos % 60:02d}:00",
        "velocidad_promedio_kmh": f"{km / (minutos / 60):.1f}",
        "gpx": ruta["archivo"],
    }


def progreso(d):
    """0 al inicio del periodo, 1 al final: sirve para que la velocidad vaya mejorando."""
    return (d - INICIO).days / (FIN - INICIO).days


def velocidad(rng, d, tipo, km):
    if tipo == "Cerro":
        # más km = un poco más lento; con las semanas, más rápido
        return 20 + 2.8 * progreso(d) - 1.2 * (km - KM_RODADA[0]) / (KM_RODADA[1] - KM_RODADA[0]) + rng.uniform(-0.4, 0.4)
    return 23.5 + 3 * progreso(d) + rng.uniform(-1, 1)


def generar(rng):
    """Calendario: fecha, tipo, km objetivo y velocidad de cada rodada (las rutas las traza generar_rutas.py)."""
    calendario = []
    lunes = INICIO - timedelta(days=INICIO.weekday())
    while lunes <= FIN:
        dias = [lunes + timedelta(d) for d in range(7) if INICIO <= lunes + timedelta(d) <= FIN]
        n = rng.randint(RODADAS_SEMANA[0], min(RODADAS_SEMANA[1], len(dias)))
        fechas = rng.sample(dias, n)
        # Cada rodada es Cerro o Urbana con la misma probabilidad,
        # pero cada semana debe tener al menos una subida al Cerro
        n_cerro = max(1, sum(rng.random() < PROB_CERRO for _ in range(n)))
        # El Cerro se hace de preferencia en fin de semana
        fechas.sort(key=lambda d: (d.weekday() < 5, rng.random()))
        for i, d in enumerate(fechas):
            tipo = "Cerro" if i < n_cerro else "Urbana"
            km = rng.uniform(KM_RODADA[0] + 1, KM_RODADA[1] - 1)
            calendario.append(dict(fecha=d, tipo=tipo, km=km, velocidad=velocidad(rng, d, tipo, km)))
        lunes += timedelta(days=7)
    return sorted(calendario, key=lambda c: c["fecha"])


def revisar(rodadas, carpeta=CARPETA_RUTAS):
    """Comprueba las reglas (con los GPX de `carpeta`) y muestra un resumen por semana."""
    fechas = [r["fecha"] for r in rodadas]
    assert len(fechas) == len(set(fechas)), "hay dos rodadas el mismo día"
    fuera = [r for r in rodadas if not KM_RODADA[0] <= float(r["km"]) <= KM_RODADA[1]]
    assert not fuera, f"rodadas fuera de {KM_RODADA} km: {fuera[:3]}"
    # Cada rodada tiene su propio GPX y copia de él sus km, desnivel, nombre y tipo
    archivos = [r["gpx"] for r in rodadas]
    assert len(archivos) == len(set(archivos)), "dos rodadas comparten la misma ruta GPX"
    rutas = {r["archivo"]: r for r in leer_rutas(carpeta)}
    for r in rodadas:
        ruta = rutas.get(r["gpx"])
        assert ruta, f"{r['fecha']}: no existe {carpeta.name}/{r['gpx']}"
        assert (float(r["km"]), int(r["desnivel_m"]), r["ruta"], r["tipo"]) == \
            (ruta["km"], ruta["desnivel_m"], ruta["nombre"], ruta["tipo"]), f"{r['fecha']}: no coincide con {r['gpx']}"
        minutos = sum(int(x) * f for x, f in zip(r["tiempo"].split(":"), (60, 1, 1 / 60)))
        assert abs(float(r["km"]) / (minutos / 60) - float(r["velocidad_promedio_kmh"])) <= 0.06, \
            f"{r['fecha']}: la velocidad no cuadra con km y tiempo"
    for tipo in ("Cerro", "Urbana"):
        kms = [float(r["km"]) for r in rodadas if r["tipo"] == tipo]
        assert min(kms) <= KM_RODADA[0] + 5 and max(kms) >= KM_RODADA[1] - 5, \
            f"{tipo}: falta una rodada corta (35–40 km) o una larga (95–100 km)"
    semanas = defaultdict(list)
    for r in rodadas:
        d = date.fromisoformat(r["fecha"])
        semanas[d - timedelta(days=d.weekday())].append(r)
    for lunes, lista in sorted(semanas.items()):
        cerro = [float(r["km"]) for r in lista if r["tipo"] == "Cerro"]
        assert RODADAS_SEMANA[0] <= len(lista) <= RODADAS_SEMANA[1], f"semana {lunes}: {len(lista)} rodadas"
        assert cerro, f"semana {lunes}: sin Cerro"
        print(f"Semana {lunes:%d %b}: {len(lista)} rodadas, Cerro {len(cerro)} ({', '.join(f'{k:.1f}' for k in cerro)} km)")


if __name__ == "__main__":
    from generar_rutas import crear_rutas  # aquí para evitar la importación circular

    rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else None)
    crear_rutas(generar(rng), rng)  # traza una ruta por rodada, valida y escribe datos/rodadas.csv
