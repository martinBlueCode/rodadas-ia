"""Lectura de las rutas GPX de datos/rutas/ (la usan la app, generar_rodadas.py y generar_rutas.py).

Hay un GPX por rodada (AAAA-MM-DD.gpx). Cada uno tiene una ruta: <trk> con <name> (nombre), <type>
(Cerro o Urbana), <desc> (punto de salida) y sus puntos con altitud <ele>. Los km y el desnivel se
calculan de los puntos, así que el GPX es la única fuente de verdad: la rodada del CSV copia esos valores.
"""
import math
import xml.etree.ElementTree as ET
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_RUTAS = RAIZ / "datos" / "rutas"
GPX_NS = {"g": "http://www.topografix.com/GPX/1/1"}
ZOCALO = (19.4326, -99.1332)


def distancia_km(a, b):
    """Distancia en km entre dos puntos (lat, lon) sobre la Tierra (fórmula de haversine)."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def medir(puntos):
    """(km, desnivel positivo en m) de una lista de puntos (lat, lon, ele)."""
    km = sum(distancia_km(p, q) for p, q in zip(puntos, puntos[1:]))
    desnivel = sum(max(0.0, q[2] - p[2]) for p, q in zip(puntos, puntos[1:]))
    return km, desnivel


def leer_ruta(archivo):
    archivo = Path(archivo)
    trk = ET.parse(archivo).getroot().find("g:trk", GPX_NS)
    puntos = [(float(p.get("lat")), float(p.get("lon")), float(p.findtext("g:ele", "0", GPX_NS)))
              for p in trk.iterfind("g:trkseg/g:trkpt", GPX_NS)]
    km, desnivel = medir(puntos)
    return {
        "archivo": archivo.name,
        "nombre": trk.findtext("g:name", archivo.stem, GPX_NS),
        "tipo": trk.findtext("g:type", "", GPX_NS),
        "salida": trk.findtext("g:desc", "", GPX_NS),
        "puntos": puntos,
        "km": round(km, 1),
        "desnivel_m": int(round(desnivel / 5) * 5),
    }


def leer_rutas(carpeta=CARPETA_RUTAS):
    """Todas las rutas de la carpeta, ordenadas por tipo y km."""
    rutas = [leer_ruta(a) for a in sorted(Path(carpeta).glob("*.gpx"))]
    return sorted(rutas, key=lambda r: (r["tipo"], r["km"]))
