"""Crea una ruta GPX propia y única para cada rodada y actualiza datos/rodadas.csv.

Cada rodada sale de un punto público de la alcaldía Coyoacán, pasa por 1 a 3 destinos elegidos al azar
(puntos al azar dentro de zonas de montaña si es de Cerro, o de la ciudad si es Urbana) y regresa a su
salida. No hay caminos establecidos: ninguna ruta se repite. Los km y el desnivel de la rodada salen de
su GPX (datos/rutas/AAAA-MM-DD.gpx, uno por rodada).

Servicios públicos y gratuitos, sin API key (solo se envían coordenadas):
  - Trazado en bici por calles: OSRM de FOSSGIS (routing.openstreetmap.de, perfil bici). Una consulta
    cada PAUSA_OSRM_S segundos; las respuestas se guardan en %TEMP%/rodadas_osrm.
  - Altitud: mosaicos de elevación "Terrarium" de AWS Terrain Tiles (zoom 12, ~35 m por píxel). Se
    descargan una vez a %TEMP%/rodadas_terreno y la altitud de cada punto se calcula aquí, sin límite
    de consultas.

Reglas que valida antes de reemplazar nada (si alguna falla, no toca datos/):
  - Cada ruta mide entre 35 y 100 km y ningún punto queda a más de 100 km del Zócalo.
  - Cada tipo tiene una rodada corta (35–40 km) y una larga (95–100 km).
  - Las rutas de Cerro suben al menos DESNIVEL_MIN_CERRO metros.
  - Ninguna ruta se repite: cada rodada tiene su propio GPX, su propio trazo y su propio recorrido
    (salida + destinos, que también es su nombre).
  - Todas las reglas de las rodadas (revisar() de generar_rodadas.py).

Uso:  python scripts/generar_rutas.py       -> rutas nuevas al azar para las rodadas del CSV actual
      python scripts/generar_rutas.py 42    -> siempre las mismas rutas (semilla 42)
Conserva fecha, tipo y velocidad de cada rodada; su distancia objetivo son sus km actuales ±15 %.
(generar_rodadas.py también usa crear_rutas() para un calendario nuevo.)
"""
import csv
import hashlib
import json
import math
import random
import shutil
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

from generar_rodadas import COLUMNAS, KM_RODADA, RAIZ, fila, revisar
from rutas_gpx import CARPETA_RUTAS, ZOCALO, distancia_km, leer_ruta, leer_rutas, medir

CSV = RAIZ / "datos" / "rodadas.csv"
RADIO_MAX_KM = 100
PASO_M = 100                 # un punto del trazado cada ~100 m
SUAVIZADO = 9                # media móvil de 9 altitudes (~900 m) para quitar el ruido del modelo
                             # (calibrado: da el mismo desnivel que Open-Meteo en las rutas anteriores)
ZOOM_TERRENO = 12
CARPETA_TERRENO = Path(tempfile.gettempdir()) / "rodadas_terreno"
CARPETA_OSRM = Path(tempfile.gettempdir()) / "rodadas_osrm"
PAUSA_OSRM_S = 1.5           # uso respetuoso del servidor público de OSRM
TOLERANCIA = 0.10            # km aceptados: objetivo ±10 %
DESNIVEL_MIN_CERRO = 300     # m
INTENTOS = 12                # trazados por rodada antes de quedarse con el más cercano al objetivo
CORTA, LARGA = (35.3, 39.8), (95.2, 99.7)  # km de la rodada corta y de la larga que debe tener cada tipo
UA = {"User-Agent": "rodadas-demo/1.0"}

# Salidas: lugares públicos dentro de la alcaldía Coyoacán (nombre corto: nombre completo, (lat, lon))
SALIDAS = {
    "Viveros": ("Viveros de Coyoacán", (19.3555, -99.1715)),
    "CU": ("Ciudad Universitaria", (19.3320, -99.1870)),
    "Estadio Azteca": ("Estadio Azteca", (19.3029, -99.1505)),
    "Huayamilpas": ("Parque Ecológico Huayamilpas", (19.3255, -99.1555)),
    "Jardín Centenario": ("Jardín Centenario", (19.3500, -99.1625)),
    "Anahuacalli": ("Museo Anahuacalli", (19.3233, -99.1438)),
    "CTM Culhuacán": ("CTM Culhuacán", (19.3270, -99.1210)),
}

# Zonas donde caen los destinos al azar: (nombre, (lat, lon) del centro, radio en km).
# OSRM lleva cada punto a la calle o camino más cercano.
ZONAS = {
    "Cerro": [
        ("Cerro de la Estrella", (19.3433, -99.0896), 0.6),
        ("Picacho–Ajusco", (19.2620, -99.2240), 2.0),
        ("San Miguel Ajusco", (19.2180, -99.2010), 1.5),
        ("Xicalco", (19.2450, -99.1820), 1.0),
        ("Topilejo", (19.2000, -99.1420), 1.5),
        ("Parres", (19.1340, -99.1670), 1.5),
        ("Tres Marías", (19.0505, -99.2465), 1.5),
        ("Desierto de los Leones", (19.3130, -99.3105), 1.5),
        ("Los Dinamos", (19.2950, -99.2650), 1.2),
        ("San Bernabé Ocotepec", (19.3060, -99.2480), 1.0),
        ("Cuajimalpa", (19.3570, -99.2990), 1.5),
        ("La Venta", (19.3410, -99.3100), 1.0),
        ("Sierra de Santa Catarina", (19.3150, -99.0250), 1.2),
        ("San Pablo Oztotepec", (19.1880, -99.0730), 1.0),
        ("Milpa Alta", (19.1925, -99.0230), 1.5),
        ("Cerro del Chiquihuite", (19.5400, -99.1300), 0.8),
    ],
    "Urbana": [
        ("Centro Histórico", (19.4326, -99.1332), 1.0),
        ("Bosque de Chapultepec", (19.4200, -99.1860), 1.2),
        ("Polanco", (19.4330, -99.1950), 1.0),
        ("Roma–Condesa", (19.4150, -99.1680), 1.0),
        ("Del Valle", (19.3850, -99.1650), 1.0),
        ("Narvarte", (19.3950, -99.1500), 0.8),
        ("Tlatelolco", (19.4510, -99.1370), 0.8),
        ("Lindavista", (19.4880, -99.1300), 1.0),
        ("Azcapotzalco", (19.4840, -99.1840), 1.2),
        ("Tlalnepantla", (19.5400, -99.1950), 1.2),
        ("Ecatepec", (19.6010, -99.0500), 1.5),
        ("Bosque de Aragón", (19.4590, -99.0700), 1.0),
        ("Iztacalco", (19.3950, -99.0950), 1.0),
        ("Nezahualcóyotl", (19.4000, -99.0150), 1.5),
        ("Iztapalapa", (19.3570, -99.0600), 1.0),
        ("Los Reyes La Paz", (19.3600, -98.9800), 1.0),
        ("Chalco", (19.2630, -98.8970), 1.2),
        ("Tláhuac", (19.2865, -99.0045), 1.2),
        ("Mixquic", (19.2255, -98.9640), 1.0),
        ("Xochimilco", (19.2620, -99.1050), 1.0),
        ("Cuemanco", (19.2840, -99.1040), 0.8),
        ("Coapa", (19.2980, -99.1300), 1.0),
        ("Tlalpan", (19.2900, -99.1680), 0.8),
        ("San Ángel", (19.3460, -99.1920), 0.8),
        ("Texcoco", (19.5130, -98.8820), 1.2),
        ("Chapingo", (19.4930, -98.8840), 0.8),
    ],
}
# Cuánto se alarga el camino por calles frente a la línea recta; se ajusta con cada trazado
FACTOR_INICIAL = {"Cerro": 1.45, "Urbana": 1.3}


# ---------------------------------------------------------------- servicios
def pedir(url, binario=False):
    for intento in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                datos = r.read()
                return datos if binario else json.loads(datos)
        except urllib.error.HTTPError as e:
            if intento == 5 or e.code not in (429, 500, 502, 503, 504):
                raise
            print(f"  HTTP {e.code}; reintento…")
            time.sleep(60 if e.code == 429 else 5 * (intento + 1))
        except OSError:
            if intento == 5:
                raise
            time.sleep(3 + 3 * intento)


def trazar(puntos):
    """Trazado en bici por calles que pasa por `puntos` [(lat, lon)], o None si no hay camino.
    Guarda cada respuesta en CARPETA_OSRM para no volver a pedirla."""
    coords = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in puntos)
    archivo = CARPETA_OSRM / (hashlib.sha1(coords.encode()).hexdigest() + ".json")
    if archivo.exists():
        linea = json.loads(archivo.read_text(encoding="utf-8"))
    else:
        try:
            r = pedir(f"https://routing.openstreetmap.de/routed-bike/route/v1/driving/{coords}"
                      "?overview=full&geometries=geojson")
        except urllib.error.HTTPError as e:
            if e.code != 400:  # 400 = OSRM no encontró camino (p. ej. un punto aislado)
                raise
            r = {}
        time.sleep(PAUSA_OSRM_S)
        linea = r["routes"][0]["geometry"]["coordinates"] if r.get("code") == "Ok" else None
        CARPETA_OSRM.mkdir(parents=True, exist_ok=True)
        archivo.write_text(json.dumps(linea), encoding="utf-8")
    return [(lat, lon) for lon, lat in linea] if linea else None


_teselas = {}


def tesela(x, y):
    """Altitudes en m (matriz de 256×256) de la tesela (x, y) de AWS Terrain Tiles; se descarga una vez."""
    if (x, y) not in _teselas:
        archivo = CARPETA_TERRENO / f"{ZOOM_TERRENO}_{x}_{y}.png"
        if not archivo.exists():
            CARPETA_TERRENO.mkdir(parents=True, exist_ok=True)
            archivo.write_bytes(pedir("https://s3.amazonaws.com/elevation-tiles-prod/terrarium/"
                                      f"{ZOOM_TERRENO}/{x}/{y}.png", binario=True))
        rgb = np.asarray(Image.open(archivo).convert("RGB"), dtype=np.float64)
        _teselas[(x, y)] = rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768  # formato Terrarium
    return _teselas[(x, y)]


def altitud(lat, lon):
    """Altitud en m de un punto (interpolación bilineal entre los 4 píxeles más cercanos)."""
    n = 256 * 2 ** ZOOM_TERRENO
    gx = (lon + 180) / 360 * n - 0.5
    gy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n - 0.5
    x0, y0 = math.floor(gx), math.floor(gy)
    fx, fy = gx - x0, gy - y0

    def px(x, y):
        return tesela(x // 256, y // 256)[y % 256, x % 256]

    return (px(x0, y0) * (1 - fx) * (1 - fy) + px(x0 + 1, y0) * fx * (1 - fy)
            + px(x0, y0 + 1) * (1 - fx) * fy + px(x0 + 1, y0 + 1) * fx * fy)


def altitudes(linea):
    """Altitud de cada punto, suavizada con media móvil para que el ruido del modelo no infle el desnivel."""
    crudas = [altitud(lat, lon) for lat, lon in linea]
    k = SUAVIZADO // 2
    return [statistics.fmean(crudas[max(0, i - k):i + k + 1]) for i in range(len(crudas))]


# ---------------------------------------------------------------- geometría
def remuestrear(linea, paso_km=PASO_M / 1000):
    """Puntos cada `paso_km` a lo largo de la línea (conserva el primero y el último)."""
    salida, resto = [linea[0]], 0.0
    for a, b in zip(linea, linea[1:]):
        d = distancia_km(a, b)
        while resto + d >= paso_km:
            f = (paso_km - resto) / d
            a = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            salida.append(a)
            d, resto = distancia_km(a, b), 0.0
        resto += d
    salida.append(linea[-1])
    return salida


def largo_km(puntos):
    return sum(distancia_km(a, b) for a, b in zip(puntos, puntos[1:]))


def punto_en_zona(rng, zona):
    """Punto al azar (uniforme) dentro del círculo de la zona."""
    _, (lat, lon), radio = zona
    d, a = radio * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
    return (lat + d / 111.32 * math.cos(a), lon + d / (111.32 * math.cos(math.radians(lat))) * math.sin(a))


def proponer(rng, tipo, objetivo, factor, usadas):
    """Salida y 1–3 destinos al azar cuya distancia estimada (línea recta × factor) se acerque al objetivo.
    Descarta los recorridos (salida + destinos, en orden) que ya tiene otra rodada (`usadas`).
    Devuelve (salida, zonas, destinos)."""
    opciones = []
    while len(opciones) < 300:
        salida = rng.choice(list(SALIDAS))
        origen = SALIDAS[salida][1]
        zonas = rng.sample(ZONAS[tipo], rng.choice((1, 2, 2, 3)))
        destinos = [(punto_en_zona(rng, z), z) for z in zonas]
        # Destinos ordenados por ángulo alrededor de la salida: una vuelta que no se cruza
        destinos.sort(key=lambda dz: math.atan2(dz[0][0] - origen[0], dz[0][1] - origen[1]))
        if nombre_ruta(salida, [z for _, z in destinos]) in usadas:
            continue
        estimado = largo_km([origen, *(d for d, _ in destinos), origen]) * factor
        opciones.append((abs(estimado / objetivo - 1), salida, [z for _, z in destinos], [d for d, _ in destinos]))
    cerca = [o for o in opciones if o[0] <= 0.05]
    return (rng.choice(cerca) if cerca else min(opciones, key=lambda o: o[0]))[1:]


# ---------------------------------------------------------------- rutas
def crear_ruta(rng, tipo, objetivo, rango, usadas, factores):
    """Ruta al azar del `tipo` con km dentro de `rango` (o la más cercana al objetivo tras INTENTOS).
    Las rodadas extremas (la corta y la larga de cada tipo) sí deben quedar dentro de su rango.
    Devuelve (salida, zonas, puntos [(lat, lon, ele)])."""
    extrema = rango in (CORTA, LARGA)
    mejor = None
    for intento in range(4 * INTENTOS):
        if intento >= INTENTOS and mejor and not extrema:
            break
        salida, zonas, destinos = proponer(rng, tipo, objetivo, statistics.median(factores[tipo][-25:]), usadas)
        origen = SALIDAS[salida][1]
        traza = trazar([origen, *destinos, origen])
        if not traza:
            continue
        linea = remuestrear(traza)
        km = largo_km(linea)
        factores[tipo].append(km / largo_km([origen, *destinos, origen]))
        if not KM_RODADA[0] + 0.3 <= km <= KM_RODADA[1] - 0.3:
            continue
        if max(distancia_km(ZOCALO, p) for p in linea) > RADIO_MAX_KM:
            continue
        puntos = [(lat, lon, e) for (lat, lon), e in zip(linea, altitudes(linea))]
        if tipo == "Cerro" and medir(puntos)[1] < DESNIVEL_MIN_CERRO:
            continue
        dentro = rango[0] <= km <= rango[1]
        error = 0 if dentro else abs(km / objetivo - 1)
        if mejor is None or error < mejor[0]:
            mejor = (error, salida, zonas, puntos)
        if dentro:
            break
    assert mejor and (mejor[0] == 0 or not extrema), \
        f"no salió una ruta {tipo} de {rango[0]:.0f}–{rango[1]:.0f} km tras {4 * INTENTOS} intentos"
    usadas.add(nombre_ruta(mejor[1], mejor[2]))  # este recorrido ya no se puede repetir
    return mejor[1:]


def nombre_ruta(salida, zonas):
    return " → ".join([salida, *(z[0] for z in zonas)])


def escribir_gpx(archivo, nombre, tipo, salida, puntos):
    ET.register_namespace("", "http://www.topografix.com/GPX/1/1")
    gpx = ET.Element("{http://www.topografix.com/GPX/1/1}gpx", version="1.1", creator="rodadas-ia")
    trk = ET.SubElement(gpx, "trk")
    ET.SubElement(trk, "name").text = nombre
    ET.SubElement(trk, "desc").text = salida
    ET.SubElement(trk, "type").text = tipo
    seg = ET.SubElement(trk, "trkseg")
    for lat, lon, ele in puntos:
        pt = ET.SubElement(seg, "trkpt", lat=f"{lat:.5f}", lon=f"{lon:.5f}")
        ET.SubElement(pt, "ele").text = f"{ele:.1f}"
    ET.indent(gpx)
    ET.ElementTree(gpx).write(archivo, encoding="utf-8", xml_declaration=True)


def crear_rutas(calendario, rng):
    """`calendario`: lista de dicts con fecha (date), tipo, km (objetivo) y velocidad. Crea un GPX único
    por rodada en una carpeta temporal, valida todo y solo entonces reemplaza datos/rutas/ y el CSV."""
    # En cada tipo, la rodada con menos km objetivo será la corta (35–40 km) y la de más, la larga (95–100)
    rangos = [(max(c["km"] * (1 - TOLERANCIA), KM_RODADA[0] + 0.3), min(c["km"] * (1 + TOLERANCIA), KM_RODADA[1] - 0.3))
              for c in calendario]
    for tipo in ("Cerro", "Urbana"):
        del_tipo = [i for i, c in enumerate(calendario) if c["tipo"] == tipo]
        corta, larga = min(del_tipo, key=lambda i: calendario[i]["km"]), max(del_tipo, key=lambda i: calendario[i]["km"])
        calendario[corta]["km"], rangos[corta] = sum(CORTA) / 2, CORTA
        calendario[larga]["km"], rangos[larga] = sum(LARGA) / 2, LARGA

    nueva = CARPETA_RUTAS.parent / "rutas_nuevas"
    shutil.rmtree(nueva, ignore_errors=True)
    nueva.mkdir(parents=True)
    usadas, filas = set(), []
    factores = {t: [f] for t, f in FACTOR_INICIAL.items()}
    inicio = time.time()
    for i, (c, rango) in enumerate(zip(calendario, rangos), 1):
        salida, zonas, puntos = crear_ruta(rng, c["tipo"], c["km"], rango, usadas, factores)
        archivo = nueva / f"{c['fecha'].isoformat()}.gpx"
        escribir_gpx(archivo, nombre_ruta(salida, zonas), c["tipo"], SALIDAS[salida][0], puntos)
        ruta = leer_ruta(archivo)
        filas.append(fila(c["fecha"], ruta, c["velocidad"]))
        print(f"[{i:3}/{len(calendario)}] {c['fecha']} {c['tipo']:6} objetivo {c['km']:5.1f} → {ruta['km']:5.1f} km "
              f"{ruta['desnivel_m']:5,} m  {ruta['nombre']}  ({(time.time() - inicio) / 60:.1f} min)", flush=True)

    filas.sort(key=lambda r: r["fecha"])
    revisar(filas, nueva)  # reglas de las rodadas (falla con assert antes de tocar datos/)
    rutas = leer_rutas(nueva)
    trazos = [tuple(p[:2] for p in r["puntos"]) for r in rutas]
    assert len(set(trazos)) == len(trazos) == len(filas), "hay rutas con el mismo trazo"
    assert len({r["nombre"] for r in rutas}) == len(filas), "hay rutas con el mismo recorrido (salida y destinos)"

    # Todo bien: reemplaza los GPX viejos por los nuevos y escribe el CSV
    for viejo in CARPETA_RUTAS.glob("*.gpx"):
        viejo.unlink()
    CARPETA_RUTAS.mkdir(parents=True, exist_ok=True)
    for gpx in nueva.glob("*.gpx"):
        gpx.replace(CARPETA_RUTAS / gpx.name)
    nueva.rmdir()
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows(filas)
    print(f"\n{len(filas)} rodadas, cada una con su ruta en datos/rutas/ ({(time.time() - inicio) / 60:.1f} min).")
    for tipo in ("Cerro", "Urbana"):
        kms = [float(r["km"]) for r in filas if r["tipo"] == tipo]
        des = [int(r["desnivel_m"]) for r in filas if r["tipo"] == tipo]
        print(f"  {tipo:6}: {len(kms)} rutas, {min(kms):.1f}–{max(kms):.1f} km, desnivel {min(des):,}–{max(des):,} m")


def calendario_actual(rng):
    """Fecha, tipo y velocidad de cada rodada del CSV actual; distancia objetivo = sus km ±15 %
    (reflejada dentro de 35–100 km para no amontonar rodadas en los extremos)."""
    with open(CSV, encoding="utf-8") as f:
        actuales = list(csv.DictReader(f))
    calendario = []
    for r in actuales:
        km = float(r["km"]) * rng.uniform(0.85, 1.15)
        km = 2 * 36 - km if km < 36 else 2 * 99 - km if km > 99 else km
        calendario.append(dict(fecha=date.fromisoformat(r["fecha"]), tipo=r["tipo"], km=km,
                               velocidad=float(r["velocidad_promedio_kmh"])))
    return calendario


if __name__ == "__main__":
    rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else None)
    crear_rutas(calendario_actual(rng), rng)
