"""Servidor MCP de solo lectura sobre datos/rodadas.csv.

Herramientas:
  - resumen_mes(mes)                 km, desnivel y número de rodadas de un mes.
  - mejor_rodada(criterio)           la rodada con más km, más desnivel o más velocidad.
  - buscar_rodadas(tipo, km_minimos) rodadas de un tipo con al menos cierta distancia.

Solo lee el CSV (nunca lo escribe) y, como pide CLAUDE.md, ignora las rodadas con fecha posterior a hoy.
Usa MCPServer del SDK oficial `mcp` 2.x (es el antiguo FastMCP, renombrado en la versión 2).

Uso:  python rodadas_mcp.py          (transporte stdio; lo lanza Claude Code, ver .mcp.json)
"""
import unicodedata
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import pandas as pd
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError  # su mensaje llega al cliente; un ValueError se ocultaría
from mcp.types import ToolAnnotations
from pydantic import Field

CSV = Path(__file__).resolve().parent / "datos" / "rodadas.csv"
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre")
SOLO_LECTURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

servidor = MCPServer(
    name="rodadas",
    instructions=(
        "Datos de ejemplo de rodadas en bicicleta de 2026 en la Ciudad de México (Cerro = subidas a la "
        "montaña, Urbana = por la ciudad). Solo lectura. Nunca hay rodadas después de hoy."
    ),
)


# ---------------------------------------------------------------- lectura del CSV
def leer_rodadas() -> pd.DataFrame:
    """Rodadas hasta hoy (solo lectura: el CSV se abre para leer y nada más)."""
    df = pd.read_csv(CSV, parse_dates=["fecha"])
    return df[df["fecha"].dt.date <= date.today()].sort_values("fecha").reset_index(drop=True)


class Rodada(TypedDict):
    fecha: str
    ruta: str
    tipo: str
    km: float
    desnivel_m: int
    tiempo: str
    velocidad_promedio_kmh: float


def como_rodada(fila: pd.Series) -> Rodada:
    return Rodada(fecha=fila["fecha"].date().isoformat(), ruta=fila["ruta"], tipo=fila["tipo"],
                  km=round(float(fila["km"]), 1), desnivel_m=int(fila["desnivel_m"]), tiempo=fila["tiempo"],
                  velocidad_promedio_kmh=round(float(fila["velocidad_promedio_kmh"]), 1))


def sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.strip().lower()) if unicodedata.category(c) != "Mn")


def numero_de_mes(mes: str) -> int:
    """'10', 'octubre', 'Oct' → 10."""
    texto = sin_acentos(str(mes))
    if texto.isdigit() and 1 <= int(texto) <= 12:
        return int(texto)
    for i, nombre in enumerate(MESES, 1):
        if len(texto) >= 3 and nombre.startswith(texto):
            return i
    raise ToolError(f"Mes no válido: «{mes}». Usa un número del 1 al 12 o el nombre del mes (p. ej. «octubre»).")


# ---------------------------------------------------------------- herramientas
class Totales(TypedDict):
    rodadas: int
    km: float
    desnivel_m: int


class ResumenMes(TypedDict):
    mes: str
    rodadas: int
    km: float
    desnivel_m: int
    por_tipo: dict[str, Totales]
    nota: str


def totales(df: pd.DataFrame) -> Totales:
    return Totales(rodadas=len(df), km=round(float(df["km"].sum()), 1), desnivel_m=int(df["desnivel_m"].sum()))


@servidor.tool(annotations=SOLO_LECTURA)
def resumen_mes(
    mes: Annotated[str, Field(description="Mes de 2026: número del 1 al 12 o nombre en español (p. ej. «10» u «octubre»).")],
) -> ResumenMes:
    """Resumen de un mes de 2026: kilómetros totales, desnivel total (metros subidos) y número de rodadas,
    también separados por tipo (Cerro y Urbana). Solo cuenta rodadas hasta hoy: el mes en curso sale
    parcial y los meses futuros salen en cero."""
    numero = numero_de_mes(mes)
    df = leer_rodadas()
    del_mes = df[df["fecha"].dt.month == numero]
    hoy = date.today()
    if del_mes.empty:
        nota = "Ese mes todavía no llega." if (2026, numero) > (hoy.year, hoy.month) else "No hubo rodadas ese mes."
    elif (2026, numero) == (hoy.year, hoy.month):
        nota = f"Mes en curso: cuenta hasta hoy, {hoy.isoformat()}."
    else:
        nota = "Mes completo."
    return ResumenMes(mes=MESES[numero - 1], **totales(del_mes),
                      por_tipo={t: totales(del_mes[del_mes["tipo"] == t]) for t in ("Cerro", "Urbana")}, nota=nota)


COLUMNA_CRITERIO = {"km": "km", "desnivel": "desnivel_m", "velocidad": "velocidad_promedio_kmh"}


class MejorRodada(TypedDict):
    criterio: str
    rodada: Rodada
    empatadas: int


@servidor.tool(annotations=SOLO_LECTURA)
def mejor_rodada(
    criterio: Annotated[Literal["km", "desnivel", "velocidad"], Field(
        description="Qué se compara: «km» (la más larga), «desnivel» (la que más subió, en metros) o "
                    "«velocidad» (la de mayor velocidad promedio, km/h).")],
) -> MejorRodada:
    """La mejor rodada del año hasta hoy según un criterio: la de más kilómetros, la de más desnivel o la de
    mayor velocidad promedio. Devuelve fecha, ruta, tipo, km, desnivel, tiempo y velocidad. Si hay empate,
    devuelve la más reciente e indica cuántas empataron."""
    columna = COLUMNA_CRITERIO[criterio]
    df = leer_rodadas()
    if df.empty:
        raise ToolError("Todavía no hay rodadas.")
    empate = df[df[columna] == df[columna].max()]
    return MejorRodada(criterio=criterio, rodada=como_rodada(empate.iloc[-1]), empatadas=len(empate))


class Busqueda(TypedDict):
    tipo: str
    km_minimos: float
    encontradas: int
    km_total: float
    desnivel_total_m: int
    rodadas: list[Rodada]


@servidor.tool(annotations=SOLO_LECTURA)
def buscar_rodadas(
    tipo: Annotated[Literal["Cerro", "Urbana", "Todas"], Field(
        description="Tipo de rodada: «Cerro» (subidas a la montaña), «Urbana» (por la ciudad) o «Todas».")] = "Todas",
    km_minimos: Annotated[float, Field(ge=0, le=100, description="Distancia mínima en km (de 0 a 100); 0 = sin mínimo.")] = 0,
) -> Busqueda:
    """Busca las rodadas hasta hoy de un tipo (Cerro, Urbana o Todas) con al menos `km_minimos` kilómetros.
    Devuelve cuántas son, sus km y desnivel totales y la lista de rodadas ordenada por fecha (fecha, ruta,
    tipo, km, desnivel, tiempo y velocidad)."""
    df = leer_rodadas()
    if tipo != "Todas":
        df = df[df["tipo"] == tipo]
    df = df[df["km"] >= km_minimos]
    return Busqueda(tipo=tipo, km_minimos=km_minimos, encontradas=len(df), km_total=round(float(df["km"].sum()), 1),
                    desnivel_total_m=int(df["desnivel_m"].sum()), rodadas=[como_rodada(f) for _, f in df.iterrows()])


if __name__ == "__main__":
    servidor.run()  # stdio
