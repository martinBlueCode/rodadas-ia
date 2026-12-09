"""App web para ver las rodadas: python -m streamlit run app_rodadas.py

Resumen (km, desnivel, número de rodadas), gráficas interactivas (Plotly) de km
y desnivel con una columna por mes dividida en sus semanas, filtros por mes y
tipo, mapa de rutas y la tabla de las rodadas de la semana que se selecciona con
clic en la gráfica.
"""
import math
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from scripts.rutas_gpx import CARPETA_RUTAS, distancia_km, leer_rutas

RAIZ = Path(__file__).resolve().parent
# Un color por tipo, el mismo en gráficas, mapa y perfil de altura
COLOR_TIPO = {"Cerro": "#F77A02", "Urbana": "#0E8EE3"}
# Línea punteada de las rutas en el mapa (MapLibre `line-dasharray`): guion y espacio se miden en anchos de
# línea, así que con cualquier zoom se ven iguales en pantalla: grosor 3 px, guion de 2 anchos (6 px) y
# espacio de 2 anchos (6 px).
ANCHO_RUTA = 3
GUION_RUTA = [2, 2]
# Mapa base sin carreteras de colores (gris claro u oscuro según el tema), para que resalten las rutas.
# CARTO con datos de OpenStreetMap; no necesita API key.
ESTILO_MAPA = {"light": "carto-positron", "dark": "carto-darkmatter"}
TIPOS = ("Cerro", "Urbana")  # orden de apilado: de abajo hacia arriba
MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")
NOMBRES_MES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
               "Octubre", "Noviembre", "Diciembre")
# Colores de texto, rejilla y fondo según el tema de la app (el fondo de la gráfica es transparente;
# "fondo" solo se usa para el borde que separa los bloques y para el cuadro del hover).
PALETA = {
    "light": dict(texto="#0b0b0b", texto_2="#52514e", grid="#e6e5e1", fondo="#ffffff"),
    "dark": dict(texto="#fafafa", texto_2="#b5b4b0", grid="#31333f", fondo="#0e1117"),
}
GRAFICA_CONFIG = {"displayModeBar": False}

def miles(n):
    """1234 → '1,234'."""
    return f"{n:,.0f}"


def fecha_corta(d, con_año=True):
    """2026-06-14 → '14 jun 2026' (sin depender del idioma del sistema)."""
    texto = f"{d.day} {MESES[d.month - 1].lower()}"
    return f"{texto} {d.year}" if con_año else texto


# ---------------------------------------------------------------- Datos: Supabase o CSV de respaldo
CSV_RODADAS = RAIZ / "datos" / "rodadas.csv"
COLUMNAS = ["fecha", "ruta", "tipo", "km", "desnivel_m", "tiempo", "velocidad_promedio_kmh", "gpx"]
MINUTOS_CACHE_SUPABASE = 5


def conexion_supabase(secretos):
    """(url, clave) de la sección [connections.supabase] de secrets.toml (nombres SUPABASE_URL y
    SUPABASE_KEY, o url y key), o None si no está."""
    grupo = secretos.get("connections", {}).get("supabase", {})
    url = grupo.get("SUPABASE_URL") or grupo.get("url")
    clave = grupo.get("SUPABASE_KEY") or grupo.get("key")
    return (url, clave) if url and clave else None


@st.cache_data(ttl=MINUTOS_CACHE_SUPABASE * 60, show_spinner="Cargando rodadas…")
def leer_supabase(url, clave):
    """(tabla `rodadas` de Supabase, None) o (None, motivo). El fallo también se guarda en caché, para que
    cada clic no vuelva a esperar a un servidor caído. El motivo nunca incluye la URL ni la clave."""
    try:
        from supabase import ClientOptions, create_client

        cliente = create_client(url, clave, options=ClientOptions(postgrest_client_timeout=10))
        filas = cliente.table("rodadas").select(",".join(COLUMNAS)).order("fecha").execute().data
        if not filas:
            return None, "la tabla rodadas está vacía o no permite leerla"
        df = pd.DataFrame(filas, columns=COLUMNAS)
        df["fecha"] = pd.to_datetime(df["fecha"])
        return df.astype({"km": float, "desnivel_m": int, "velocidad_promedio_kmh": float}), None
    except Exception as error:  # sin internet, clave o URL mal escritas, tabla inexistente…
        return None, f"error {getattr(error, 'code', None) or type(error).__name__}"


@st.cache_data
def leer_csv(modificado):
    """El CSV de respaldo. `modificado` renueva el caché cada vez que el archivo cambie."""
    return pd.read_csv(CSV_RODADAS, parse_dates=["fecha"])


def datos_de_rodadas(hoy):
    """(rodadas, de dónde salieron, aviso). Se leen de Supabase si secrets.toml trae la conexión; sin
    secrets.toml, del CSV. Si hay conexión pero falla, también del CSV, con un aviso."""
    try:
        secretos = st.secrets.to_dict()
    except FileNotFoundError:  # no hay secrets.toml
        secretos = None
    aviso = None
    if secretos is not None:
        conexion = conexion_supabase(secretos)
        if conexion is None:
            aviso = "secrets.toml no tiene [connections.supabase] con SUPABASE_URL y SUPABASE_KEY"
        else:
            df, aviso = leer_supabase(*conexion)
            if df is not None and (df["fecha"] <= hoy).any():
                return df, "Supabase", None
            aviso = aviso or "Supabase no tiene rodadas hasta hoy"
    return leer_csv(CSV_RODADAS.stat().st_mtime), "archivo CSV (respaldo)", aviso


def leer_rodadas(hoy):
    """(rodadas hasta `hoy` inclusive, origen, aviso). Regla: nunca hay rodadas después de hoy, así que
    las de fecha futura se ignoran vengan de donde vengan (la tabla y el CSV no se tocan)."""
    df, origen, aviso = datos_de_rodadas(hoy)
    df = df[df["fecha"] <= hoy]
    df = df.sort_values("fecha").reset_index(drop=True)
    df["mes"] = df["fecha"].dt.month
    df["semana"] = df["fecha"] - pd.to_timedelta(df["fecha"].dt.weekday, unit="D")  # lunes
    df["periodo"] = df["fecha"].dt.to_period("M")
    # Semana dentro del mes: la 1ª es la que contiene el día 1 (aunque empiece en el mes anterior)
    dia1 = df["fecha"] - pd.to_timedelta(df["fecha"].dt.day - 1, unit="D")
    df["sem_mes"] = (df["semana"] - (dia1 - pd.to_timedelta(dia1.dt.weekday, unit="D"))).dt.days // 7 + 1
    return df, origen, aviso


def tema_actual():
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except AttributeError:
        return "light"


def es_celular():
    """True si la visita llega desde un celular (su navegador se identifica con "Mobi")."""
    return "Mobi" in (st.context.headers.get("User-Agent") or "")


DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def semana_del_mes(lunes, mes_inicio):
    """('1ª semana', 'Del lun 2 al dom 8 nov') de la semana que empieza en `lunes`, contada dentro del mes
    que empieza en `mes_inicio`. La 1ª semana es la que contiene el día 1 aunque empiece en el mes
    anterior (p. ej. lun 26 oct–dom 1 nov es la 1ª de noviembre); el rango se recorta al mes, porque
    con el filtro de mes solo cuentan sus días."""
    lunes, mes_inicio = pd.Timestamp(lunes), pd.Timestamp(mes_inicio)
    numero = (lunes - (mes_inicio - pd.Timedelta(days=mes_inicio.weekday()))).days // 7 + 1
    desde = max(lunes, mes_inicio)
    hasta = min(lunes + pd.Timedelta(days=6), mes_inicio + pd.offsets.MonthEnd(0))
    mes = MESES[mes_inicio.month - 1].lower()
    rango = (f"{DIAS[desde.weekday()].capitalize()} {desde.day} {mes}" if desde == hasta else
             f"Del {DIAS[desde.weekday()]} {desde.day} al {DIAS[hasta.weekday()]} {hasta.day} {mes}")
    return f"{numero}ª semana", rango


COTA_Y = 30  # px bajo el eje X a los que va la línea de cotas con el nombre del mes


def cotas_de_mes(fig, tramos, p, corto=False):
    """Debajo del eje X, bajo cada columna, una línea con cotas |—— Noviembre ——| que dice de qué mes es.
    `tramos` = [(x0, x1, número de mes)]. Las líneas van en píxeles bajo el eje (ysizemode="pixel") para
    que no dependan de la altura de la gráfica; el nombre es una anotación con fondo que corta la línea."""
    comun = dict(xref="x", yref="paper", yanchor=0, ysizemode="pixel", layer="above",
                 line=dict(color=p["texto_2"], width=1.2))
    for x0, x1, mes in tramos:
        fig.add_shape(type="line", x0=x0, x1=x1, y0=-COTA_Y, y1=-COTA_Y, **comun)
        for x in (x0, x1):
            fig.add_shape(type="line", x0=x, x1=x, y0=-COTA_Y + 7, y1=-COTA_Y - 7, **comun)
        fig.add_annotation(x=(x0 + x1) / 2, y=0, yref="paper", yshift=-COTA_Y, yanchor="middle", showarrow=False,
                           text=f"<b>{(MESES if corto else NOMBRES_MES)[mes - 1]}</b>", bgcolor=p["fondo"],
                           borderpad=3, font=dict(size=12 if corto else 13, color=p["texto"]))


def secciones(df, columna):
    """Una fila por (mes, semana del mes, tipo): total de `columna`, número de rodadas, km y desnivel."""
    return (df.groupby(["periodo", "sem_mes", "tipo"], observed=True)
              .agg(valor=(columna, "sum"), rodadas=("fecha", "size"), km=("km", "sum"),
                   desnivel=("desnivel_m", "sum"))
              .reset_index())


def clave_semana(periodo, k):
    """'2026-11|2' = 2ª semana de noviembre: identifica la sección al seleccionarla con clic."""
    return f"{periodo}|{k}"


def describir_semana(clave):
    """'2026-11|2' → ('2ª semana de noviembre', 'Del lun 2 al dom 8 nov')."""
    texto_periodo, k = clave.split("|")
    periodo = pd.Period(texto_periodo, freq="M")
    inicio = periodo.start_time
    lunes = inicio - pd.Timedelta(days=inicio.weekday()) + pd.Timedelta(weeks=int(k) - 1)
    texto, dias = semana_del_mes(lunes, inicio)
    return f"{texto} de {NOMBRES_MES[periodo.month - 1].lower()}", dias


def grafica_mensual(df, columna, unidad):
    """Una columna por mes; dentro, una sección por semana del mes ("1ª semana" abajo, la que contiene el
    día 1), partida en Cerro (abajo, naranja) y Urbana (arriba, azul). Si una semana cae en dos meses,
    cada mes se queda con sus días. Las semanas se separan con una franja del color de fondo y llevan su
    número a la derecha.

    Las partes de color se dibujan con `base` explícita (barmode="overlay") y no reciben el mouse. Encima
    de cada semana va una barra transparente (una sola traza) que lleva el hover de toda la semana y el
    clic: al seleccionarla, las demás semanas se aclaran con un velo (unselected.marker.color) y la elegida
    queda completa con sus colores, sin cambiar la figura.
    Cambiar la figura según la selección (p. ej. dibujar un marco) hace que Streamlit la borre."""
    p = PALETA[tema_actual()]
    oscuro = tema_actual() == "dark"
    sec = secciones(df, columna)
    periodos = sorted(df["periodo"].unique())
    n = len(periodos)
    pocos = n <= 6
    # En un celular no caben más de 4 meses con todo: totales en vertical, sin números de semana y meses cortos
    compacta = es_celular() and n > 4
    holgura = 1.25 if compacta else 1.1  # aire sobre la columna más alta para su total
    ancho = 0.55 if pocos else 0.7 if compacta else 0.6

    # Partes de cada semana, apiladas a mano: Cerro abajo y Urbana arriba dentro de cada semana
    piezas = {t: dict(x=[], y=[], base=[]) for t in TIPOS}
    semanas = []  # (columna, clave, desde, hasta, líneas del hover)
    for i, per in enumerate(periodos):
        base = 0.0
        de_mes = sec[sec["periodo"] == per]
        for k in sorted(de_mes["sem_mes"].unique()):
            desde, lineas = base, []
            for t in TIPOS:
                f = de_mes[(de_mes["sem_mes"] == k) & (de_mes["tipo"] == t)]
                if f.empty:
                    continue
                f = f.iloc[0]
                piezas[t]["x"].append(i)
                piezas[t]["y"].append(float(f["valor"]))
                piezas[t]["base"].append(base)
                base += float(f["valor"])
                rodadas_t = int(f["rodadas"])
                lineas.append(f"{t}: {rodadas_t} rodada{'s' * (rodadas_t != 1)} · {f['km']:.1f} km · "
                              f"{miles(f['desnivel'])} m")
            semanas.append((i, clave_semana(per, int(k)), desde, base, lineas))

    fig = go.Figure()
    # Leyenda: "Rodadas ▮ URBANA ▮ CERRO". Trazas vacías solo para la leyenda.
    for t in [t for t in ("Urbana", "Cerro") if t in set(df["tipo"])]:
        fig.add_trace(go.Bar(x=[None], y=[None], name=t.upper(), marker=dict(color=COLOR_TIPO[t]),
                             hoverinfo="skip"))
    fijo = dict(selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)))
    for t in TIPOS:
        if piezas[t]["x"]:
            fig.add_trace(go.Bar(x=piezas[t]["x"], y=piezas[t]["y"], base=piezas[t]["base"], width=ancho,
                                 showlegend=False, hoverinfo="skip",
                                 marker=dict(color=COLOR_TIPO[t], line=dict(color=p["fondo"], width=0.6)),
                                 **fijo))
    datos = []
    for i, clave, desde, hasta, lineas in semanas:
        nombre, dias = describir_semana(clave)
        datos.append([f"<b>{nombre.capitalize()}</b><br>{dias}<br>" + "<br>".join(lineas)
                      + f"<br><b>Total: {miles(hasta - desde)} {unidad}</b>", clave])
    fig.add_trace(go.Bar(
        x=[s[0] for s in semanas], y=[s[3] - s[2] for s in semanas], base=[s[2] for s in semanas],
        width=ancho, customdata=datos, showlegend=False, hovertemplate="%{customdata[0]}<extra></extra>",
        marker=dict(color="rgba(0,0,0,0)", line=dict(width=0)),
        # Con una selección, las semanas NO elegidas se cubren con un velo del color de fondo (se aclaran) y
        # las elegidas quedan con sus colores; sin selección, la barra es transparente.
        selected=dict(marker=dict(color="rgba(0,0,0,0)")),
        unselected=dict(marker=dict(color="rgba(14,17,23,0.65)" if oscuro else "rgba(255,255,255,0.65)",
                                    opacity=1)),
    ))

    # Total arriba de cada columna, con unidades
    totales = [float(df.loc[df["periodo"] == per, columna].sum()) for per in periodos]
    tope = max(totales)
    for i, total in enumerate(totales):
        fig.add_annotation(x=i, y=total, text=f"{miles(total)} {unidad}", showarrow=False, yanchor="bottom",
                           yshift=3, textangle=-90 if compacta else 0,
                           font=dict(size=10 if compacta else 13 if pocos else 11, color=p["texto_2"]))

    # Franja que separa las semanas y número de semana a la derecha (si la sección mide al menos 13 px)
    px_por_unidad = 395 / (tope * holgura)  # alto aproximado del área de la gráfica en px / rango del eje Y
    for i, clave, desde, hasta, _ in semanas:
        if hasta < totales[i] - 1e-9:
            fig.add_shape(type="line", x0=i - ancho / 2, x1=i + ancho / 2, y0=hasta, y1=hasta,
                          line=dict(color=p["fondo"], width=4), layer="above")
        if not compacta and (hasta - desde) * px_por_unidad >= 13:
            fig.add_annotation(x=i + ancho / 2, y=(desde + hasta) / 2, xanchor="left", xshift=4, showarrow=False,
                               text=f"{clave.split('|')[1]}ª", font=dict(size=12 if pocos else 10,
                                                                          color=p["texto_2"]))

    if compacta:
        for i, per in enumerate(periodos):
            fig.add_annotation(x=i, y=0, yref="paper", yshift=-14, showarrow=False, text=MESES[per.month - 1],
                               font=dict(size=9, color=p["texto"]))
    else:
        cotas_de_mes(fig, [(i - ancho / 2, i + ancho / 2, per.month) for i, per in enumerate(periodos)], p,
                     corto=not pocos)
    fig.update_layout(
        barmode="overlay", bargap=0, height=490,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=p["texto_2"], size=12),
        margin=dict(l=36 if compacta else 70, r=4 if compacta else 10, t=40, b=COTA_Y + 25),
        # Leyenda no clicable: las partes van apiladas a mano y ocultar un tipo dejaría huecos
        legend=dict(orientation="h", x=1, xanchor="right", y=1.0, yanchor="bottom",
                    title=dict(text="<b>Rodadas</b>", side="left", font=dict(color=p["texto"], size=12)),
                    font=dict(size=11, color=p["texto_2"]), itemclick=False, itemdoubleclick=False,
                    traceorder="normal", bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=p["fondo"], bordercolor=p["grid"], font=dict(color=p["texto"], size=12)),
        xaxis=dict(tickvals=[], range=[-0.6, n - 0.4], showgrid=False, showline=True, linecolor=p["grid"],
                   ticks="", fixedrange=True),
        yaxis=dict(title=dict(text="" if compacta else unidad), tickformat="~s" if compacta else ",.0f",
                   range=[0, tope * holgura], automargin=True,
                   showgrid=True, gridcolor=p["grid"], zeroline=False, showline=False, fixedrange=True),
    )
    return fig


# ---------------------------------------------------------------- Mapa de rutas
@st.cache_data
def rutas_gpx(modificados):
    """Rutas de datos/rutas/*.gpx (km y desnivel calculados del GPX). `modificados` renueva el caché
    cuando cambia algún archivo."""
    return leer_rutas()


def mapa_rutas(rutas, rodadas, alto=620):
    """Mapa (CARTO, datos de OpenStreetMap, sin API key) con la ruta de cada rodada de `rodadas` (ya
    filtradas por mes y tipo) en línea punteada; hover con su fecha, nombre, distancia y desnivel.
    Devuelve None si ninguna de esas rodadas tiene su GPX.

    Las trazas Scattermap no tienen línea punteada, así que el mapa va en dos partes:
      - una capa de MapLibre por tipo (`map.layers`, GeoJSON con una línea por ruta) con `line.dash`: el
        guion y el espacio se miden en anchos de línea en la pantalla, así que grosor, largo del guion y
        espaciado no cambian con el zoom;
      - una traza Scattermap transparente por ruta, solo para el hover (su texto va fijo en el
        hovertemplate, así no se repite en cada punto y la figura pesa menos).
    """
    tema = tema_actual()
    p = PALETA[tema]
    por_archivo = {r["archivo"]: r for r in rutas}
    visibles = [(f, por_archivo[g]) for f, g in zip(rodadas["fecha"], rodadas["gpx"]) if g in por_archivo]
    if not visibles:
        return None
    # Para dibujar basta un punto cada ~200 m (el GPX trae uno cada ~100 m)
    trazos = [[(round(pt[0], 5), round(pt[1], 5)) for pt in r["puntos"][::2]] for _, r in visibles]
    # Centro y zoom para que quepan todas las rutas visibles (Mercator aproximado; MapLibre usa teselas
    # de 512 px: con zoom z el mundo mide 512·2^z px)
    lats = [pt[0] for t in trazos for pt in t]
    lons = [pt[1] for t in trazos for pt in t]
    centro_lat, centro_lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
    z_lon = math.log2((330 if es_celular() else 900) * 360 / (512 * max(max(lons) - min(lons), 0.01)))
    z_lat = math.log2((alto - 60) * 360 / (512 * max(max(lats) - min(lats), 0.01) / math.cos(math.radians(centro_lat))))
    zoom = max(7, min(14, min(z_lon, z_lat) - 0.2))
    fig = go.Figure()
    capas = []
    # Urbana abajo y Cerro encima. Cada tipo: una capa punteada en su color más intenso (sin importar los
    # km) para que no se confunda con las calles, y una leyenda "Rodadas ▮ URBANA ▮ CERRO" con una traza
    # vacía (línea gruesa = rectángulo de color).
    for t in ("Urbana", "Cerro"):
        del_tipo = [(f, r, trazo) for (f, r), trazo in zip(visibles, trazos) if r["tipo"] == t]
        if not del_tipo:
            continue
        fig.add_trace(go.Scattermap(lat=[None], lon=[None], mode="lines", name=t.upper(), legendgroup=t,
                                    line=dict(color=COLOR_TIPO[t], width=10), hoverinfo="skip"))
        capas.append(dict(
            sourcetype="geojson", type="line", color=COLOR_TIPO[t], line=dict(width=ANCHO_RUTA, dash=GUION_RUTA),
            source={"type": "Feature", "properties": {}, "geometry": {
                "type": "MultiLineString", "coordinates": [[[lon, lat] for lat, lon in trazo] for _, _, trazo in del_tipo]}},
        ))
        fig.add_traces([go.Scattermap(
            lat=[pt[0] for pt in trazo], lon=[pt[1] for pt in trazo], mode="lines",
            name=r["nombre"], legendgroup=t, showlegend=False,
            line=dict(color="rgba(0,0,0,0)", width=ANCHO_RUTA),
            hovertemplate=f"Fecha: {fecha_corta(f)}<br><b>{r['nombre']}</b><br>Distancia: {r['km']:.1f} km"
                          f"<br>Desnivel: {miles(r['desnivel_m'])} m<extra></extra>",
            hoverlabel=dict(bordercolor=COLOR_TIPO[t]),
        ) for f, r, trazo in del_tipo])
    fig.update_layout(
        height=alto, margin=dict(l=0, r=0, t=40, b=0), paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color=p["texto_2"], size=12),
        map=dict(style=ESTILO_MAPA[tema], center=dict(lat=centro_lat, lon=centro_lon), zoom=zoom, layers=capas),
        # Las capas no se pueden ocultar desde la leyenda, así que aquí la leyenda no es clicable
        # (para ver un solo tipo se usa el filtro Tipo de la barra lateral).
        legend=dict(orientation="h", x=1, xanchor="right", y=1.0, yanchor="bottom",
                    title=dict(text="<b>Rodadas</b>", side="left", font=dict(color=p["texto"], size=12)),
                    font=dict(size=11, color=p["texto_2"]), itemclick=False, itemdoubleclick=False,
                    bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=p["fondo"], bordercolor=p["grid"], font=dict(color=p["texto"], size=12)),
    )
    return fig


def tabla_rodadas(df):
    """Tabla con los datos de cada rodada de las semanas seleccionadas."""
    st.dataframe(
        pd.DataFrame({
            "Fecha": df["fecha"].dt.strftime("%Y-%m-%d"),
            "Ruta": df["ruta"],
            "Tipo": df["tipo"],
            "Km": df["km"],
            "Desnivel (m)": df["desnivel_m"],
            "Tiempo": df["tiempo"],
            "Velocidad (km/h)": df["velocidad_promedio_kmh"],
        }),
        hide_index=True,
        width="stretch",
        # Todas las celdas alineadas a la izquierda (los números irían a la derecha por defecto)
        column_config={
            "Fecha": st.column_config.TextColumn(alignment="left"),
            "Ruta": st.column_config.TextColumn(alignment="left"),
            "Tipo": st.column_config.TextColumn(alignment="left"),
            "Km": st.column_config.NumberColumn(alignment="left", format="%.1f"),
            "Desnivel (m)": st.column_config.NumberColumn(alignment="left"),
            "Tiempo": st.column_config.TextColumn(alignment="left"),
            "Velocidad (km/h)": st.column_config.NumberColumn(alignment="left", format="%.1f"),
        },
    )


# ---------------------------------------------------------------- Una rodada y logros
ICONO_TIPO = {"Urbana": "🔵", "Cerro": "🟠"}  # mismos colores que en las gráficas y el mapa
META_ANUAL_KM = 14000      # meta de distancia del año
ALTURA_EVEREST_M = 8849


def horas_en_bici(df):
    return pd.to_timedelta(df["tiempo"]).sum().total_seconds() / 3600


def duracion(horas):
    """4.983 → '4 h 59 min'."""
    h, m = divmod(round(horas * 60), 60)
    return f"{h} h {m:02d} min"


def perfil_altura(ruta):
    """Perfil de altura de una ruta: km recorridos contra altitud, con el color de su tipo."""
    p = PALETA[tema_actual()]
    puntos = ruta["puntos"]
    km = [0.0]
    for a, b in zip(puntos, puntos[1:]):
        km.append(km[-1] + distancia_km(a, b))
    alturas = [pt[2] for pt in puntos]
    color = COLOR_TIPO[ruta["tipo"]]
    # El eje abarca al menos 300 m, para que una ruta plana no parezca montañosa
    piso = min(alturas) - 30
    techo = max(max(alturas) + 30, piso + 300)
    fig = go.Figure(go.Scatter(
        x=km, y=alturas, mode="lines", line=dict(color=color, width=2), fill="tozeroy",
        fillcolor="rgba({},{},{},0.25)".format(*(int(color[i:i + 2], 16) for i in (1, 3, 5))),
        hovertemplate="Km %{x:.1f}<br>Altitud: %{y:,.0f} m<extra></extra>",
    ))
    fig.update_layout(
        height=280, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(color=p["texto_2"], size=12), showlegend=False,
        hoverlabel=dict(bgcolor=p["fondo"], bordercolor=color, font=dict(color=p["texto"], size=12)),
        xaxis=dict(title="km recorridos", range=[0, km[-1]], showgrid=False, fixedrange=True, automargin=True),
        yaxis=dict(title="altitud (m)", range=[piso, techo], tickformat=",.0f", gridcolor=p["grid"],
                   zeroline=False, fixedrange=True, automargin=True),
    )
    return fig


def detalle_rodada(df, rutas):
    """Una rodada a elegir (de las filtradas): sus datos, su mapa, su perfil de altura y su GPX."""
    opciones = df.sort_values("fecha", ascending=False).set_index("gpx", drop=False)

    def etiqueta(g):
        r = opciones.loc[g]
        return f"{fecha_corta(r['fecha'])} · {ICONO_TIPO[r['tipo']]} {r['ruta']} · {r['km']:.1f} km"

    gpx = st.selectbox("Elige una rodada (puedes escribir para buscarla)", list(opciones.index),
                       format_func=etiqueta)
    rodada = opciones.loc[gpx]
    st.subheader(rodada["ruta"])
    st.caption(f"{fecha_corta(rodada['fecha'])} · {ICONO_TIPO[rodada['tipo']]} {rodada['tipo']}")
    datos = st.container(horizontal=True, gap="medium")
    for nombre, valor in (("Distancia", f"{rodada['km']:.1f} km"),
                          ("Desnivel", f"{miles(rodada['desnivel_m'])} m"),
                          ("Tiempo", duracion(horas_en_bici(df[df["gpx"] == gpx]))),
                          ("Velocidad promedio", f"{rodada['velocidad_promedio_kmh']:.1f} km/h")):
        datos.metric(nombre, valor, width="content")

    ruta = next((r for r in rutas if r["archivo"] == gpx), None)
    if ruta is None:
        st.info("Esta rodada no tiene su ruta en datos/rutas/.")
        return
    mapa = mapa_rutas(rutas, df[df["gpx"] == gpx], alto=460)
    lat, lon = ruta["puntos"][0][:2]
    mapa.add_trace(go.Scattermap(lat=[lat], lon=[lon], mode="markers", showlegend=False,
                                 marker=dict(size=14, color=PALETA[tema_actual()]["texto"]),
                                 hovertemplate=f"Salida y llegada: {ruta['salida']}<extra></extra>"))
    st.plotly_chart(mapa, theme=None, width="stretch", key="mapa_rodada",
                    config={"displayModeBar": False, "scrollZoom": True})
    st.caption("El punto marca la salida y la llegada. Mapa © colaboradores de OpenStreetMap © CARTO.")
    st.markdown("**Perfil de altura**")
    st.plotly_chart(perfil_altura(ruta), theme=None, width="stretch", key="perfil_rodada", config=GRAFICA_CONFIG)
    st.download_button("⬇️ Descargar la ruta (GPX)", data=(CARPETA_RUTAS / gpx).read_bytes(),
                       file_name=f"rodada_{gpx}", mime="application/gpx+xml", on_click="ignore")


def racha_mas_larga(fechas, paso_dias):
    """Cuántas fechas seguidas, separadas exactamente `paso_dias`, hay como máximo."""
    f = pd.Series(sorted(set(fechas)))
    grupos = (f.diff() != pd.Timedelta(days=paso_dias)).cumsum()
    return int(grupos.value_counts().max())


def logros(filtradas, rodadas, hoy):
    """Récords (de las rodadas filtradas) y meta, rachas y Everest (de todo el año)."""
    st.subheader("Récords")
    st.caption("De los meses y tipos elegidos en los filtros.")
    records = (("📏 La más larga", "km", lambda v: f"{v:.1f} km"),
               ("⛰️ La de más desnivel", "desnivel_m", lambda v: f"{miles(v)} m"),
               ("⚡ La más rápida", "velocidad_promedio_kmh", lambda v: f"{v:.1f} km/h"))
    for col, (nombre, columna, formato) in zip(st.columns(3), records):
        r = filtradas.sort_values([columna, "fecha"]).iloc[-1]  # en empate, la más reciente
        col.metric(nombre, formato(r[columna]))
        col.caption(f"{fecha_corta(r['fecha'])} · {ICONO_TIPO[r['tipo']]} {r['ruta']}")

    st.subheader(f"Meta del año: {miles(META_ANUAL_KM)} km")
    km = rodadas["km"].sum()
    st.progress(min(km / META_ANUAL_KM, 1.0))
    dias = max((pd.Timestamp(year=2026, month=12, day=31) - hoy).days, 0)
    if km >= META_ANUAL_KM:
        st.success(f"¡Meta cumplida! {miles(km)} km recorridos.", icon="🎉")
    else:
        st.caption(f"{miles(km)} km recorridos ({int(km / META_ANUAL_KM * 100)} %) · faltan "
                   f"{miles(META_ANUAL_KM - km)} km y quedan {dias} días del año.")

    st.subheader("Constancia y altura")
    st.caption("De todo el año, sin importar los filtros.")
    c1, c2, c3 = st.columns(3)
    c1.metric("📅 Semanas seguidas rodando", f"{racha_mas_larga(rodadas['semana'], 7)}")
    c2.metric("🔥 Más días seguidos", f"{racha_mas_larga(rodadas['fecha'], 1)}")
    c3.metric("🏔️ Veces el Everest", f"{rodadas['desnivel_m'].sum() / ALTURA_EVEREST_M:.1f}")
    c3.caption(f"Desnivel acumulado entre {miles(ALTURA_EVEREST_M)} m")


# ---------------------------------------------------------------- Acerca de esta app
# Regla de CLAUDE.md: cada vez que cambie la app (secciones, datos o reglas), actualizar este texto.
# Está pensado para alguien que la ve por primera vez (p. ej. un reclutador): lenguaje sencillo y corto.
@st.dialog("Acerca de esta app", width="large")
def acerca_de(rodadas, rutas):
    n_cerro = int((rodadas["tipo"] == "Cerro").sum())
    texto_rutas = (
        "- **Cada rodada tiene su propia ruta real**, guardada como archivo GPX (ninguna se repite): sale de "
        "algún punto de Coyoacán, pasa por 1 a 3 destinos elegidos al azar (zonas de montaña en las de cerro, "
        "de la ciudad en las urbanas) y regresa. Se trazó por calles con OSRM y su altitud viene de un modelo "
        "de elevación (AWS Terrain Tiles). Los km y el desnivel de cada rodada salen de su ruta.\n"
        if rutas else "")
    st.markdown(f"""
### 🚴 ¿Qué es?
Un tablero interactivo para explorar un año de rodadas en bicicleta por la Ciudad de México:
**cuánto, cuándo y por dónde** se rodó. Se puede filtrar, ver gráficas interactivas y un mapa.

### 📊 Los datos
- **{len(rodadas)} rodadas** del {fecha_corta(rodadas['fecha'].min())} al {fecha_corta(rodadas['fecha'].max())}
  ({n_cerro} subidas a cerro y {len(rodadas) - n_cerro} urbanas): **{miles(rodadas['km'].sum())} km** y
  **{miles(rodadas['desnivel_m'].sum())} m** de desnivel en total.
- Son **datos de ejemplo** hechos por un generador que cumple reglas realistas: de 3 a 7 rodadas por
  semana (máximo una por día), al menos una subida al cerro cada semana y rodadas de 35 a 100 km.
  Nunca se muestran rodadas con fecha posterior a hoy.
- **Los datos viven en Supabase**, una base de datos PostgreSQL en la nube donde los visitantes solo
  pueden leer; si no está disponible, la app usa una copia en un archivo CSV. Abajo de los filtros dice
  cuál se está usando.
{texto_rutas}- Cada fila tiene: fecha, ruta, tipo (Cerro o Urbana), km, desnivel, tiempo, velocidad promedio y el
  archivo GPX de su ruta.

### 🧭 Cómo usarla (1 minuto)
1. **Filtros** (barra lateral izquierda; en celular se abre con **»**): al entrar se ve todo el año, con
   rodadas 🔵 Urbanas y 🟠 de Cerro. Haz clic en los botones de los meses para quitarlos o sumarlos
   (*Deseleccionar todos* sirve para empezar de cero y elegir solo los que quieras) y en Urbana o Cerro
   para elegir el tipo; todo se actualiza al instante.
2. **Pestañas** *Km por mes*, *Desnivel por mes* y *Mapa*: pasa el mouse sobre una semana o una
   ruta para ver su detalle. **Haz clic en una semana** de una columna (Shift + clic para sumar más)
   y abajo aparece la tabla con sus rodadas; doble clic en un espacio vacío de la gráfica quita la
   selección.
3. **Una rodada:** elige cualquiera para ver su mapa y su perfil de altura, y descarga su ruta (GPX)
   para usarla en un ciclocomputador o en apps de ciclismo.
4. **Logros:** récords, avance de la meta del año y rachas.

### 👀 Qué muestra
- **Resumen:** distancia total, desnivel total, número de rodadas, horas en bici y velocidad promedio.
- **Una rodada:** sus datos, su recorrido, su perfil de altura y la descarga del GPX.
- **Logros:** la rodada más larga, la de más desnivel y la más rápida (según los filtros); la meta de
  {miles(META_ANUAL_KM)} km, las rachas y cuántas veces la altura del Everest se ha subido (todo el año).
- **Gráficas por mes:** una columna por mes, dividida en sus semanas (1ª abajo, numeradas a la
  derecha); cada semana se parte en cerro (naranja) y urbana (azul). Debajo de cada columna dice de qué
  mes es. En celular la gráfica se simplifica: totales en vertical y sin los números de semana.
- **Mapa:** las rutas de un mes a la vez (se elige arriba del mapa, entre los meses filtrados), en línea
  punteada (naranja = cerro, azul = urbana) sobre un mapa gris para que resalten. Al pasar el mouse
  muestra su fecha, nombre, distancia y desnivel.
- **Semana seleccionada:** tabla con fecha, ruta, tipo, km, desnivel, tiempo y velocidad de cada
  rodada de las semanas que elegiste en la gráfica, con sus días y totales.

### 🛠️ Cómo está hecha
La hice con **Claude Code**, el asistente de programación de Anthropic. Los datos viven en **Supabase** y
está publicada en **Streamlit Cloud**.

Python · pandas · Streamlit · Plotly (gráficas interactivas y mapa) · una ruta GPX por rodada, trazada con
OSRM y con altitud de AWS Terrain Tiles · reglas de los datos validadas automáticamente.
""")


# ---------------------------------------------------------------- la app
st.set_page_config(page_title="Mis rodadas", page_icon="🚴", layout="wide")


def estilo_pestanas():
    """Las pestañas (Km por mes, Desnivel por mes, Mapa) van en una barra de fondo, con letra más
    grande y la pestaña activa resaltada como un botón, para que no pasen desapercibidas. Los colores
    siguen el tema claro u oscuro de la app. Selectores de Streamlit 1.67 (pestañas de react-aria:
    [role=tablist] y [data-testid=stTab]); si se actualiza Streamlit y la barra desaparece, revisarlos."""
    p = PALETA[tema_actual()]
    st.markdown(f"""<style>
    [data-testid="stTabs"] [role="tablist"] {{
        gap: 4px; padding: 6px !important; border-radius: 12px; flex-wrap: wrap; background: {p["grid"]};
        border: none !important; box-shadow: none !important; margin-bottom: 8px;
    }}
    [data-testid="stTabs"] [data-testid="stTab"] {{
        height: auto !important; padding: 10px 14px !important; border-radius: 8px; background: transparent;
        border: none !important;
    }}
    [data-testid="stTabs"] [data-testid="stTab"] p {{
        font-size: 1.1rem !important; font-weight: 600; color: {p["texto_2"]};
    }}
    [data-testid="stTabs"] [data-testid="stTab"]:hover p {{ color: {p["texto"]}; }}
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] {{
        background: {p["fondo"]}; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18);
    }}
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] p {{ color: {p["texto"]}; }}
    [data-testid="stTabs"] .react-aria-SelectionIndicator {{ display: none; }}
    @media (max-width: 640px) {{
        [data-testid="stTabs"] [role="tablist"] {{ gap: 2px; padding: 4px !important; }}
        [data-testid="stTabs"] [data-testid="stTab"] {{ padding: 8px 6px !important; }}
        [data-testid="stTabs"] [data-testid="stTab"] p {{ font-size: 0.85rem !important; }}
    }}
    </style>""", unsafe_allow_html=True)


estilo_pestanas()
# "Hoy" es el de la Ciudad de México: el servidor de Streamlit Cloud usa otra zona horaria
hoy = pd.Timestamp.now(tz="America/Mexico_City").tz_localize(None).normalize()
rodadas, origen, aviso = leer_rodadas(hoy)

st.sidebar.header("Filtros")
# Meses: 12 botones (st.pills) que se seleccionan y deseleccionan con un clic, uno o varios, y un botón
# que selecciona o deselecciona todos. Empieza con todo el año.
TODOS_LOS_MESES = list(range(1, 13))


def alternar_meses():
    """Botón "Seleccionar todos" / "Deseleccionar todos" (callback: corre antes de dibujar los botones)."""
    s = st.session_state
    s.meses = [] if len(s.meses) == len(TODOS_LOS_MESES) else list(TODOS_LOS_MESES)


st.session_state.setdefault("meses", list(TODOS_LOS_MESES))
meses_elegidos = st.sidebar.pills("Mes", TODOS_LOS_MESES, selection_mode="multi", key="meses",
                                  format_func=lambda m: MESES[m - 1], width="stretch",
                                  help="Clic en un mes para elegirlo o quitarlo; puedes elegir varios.")
todos = len(meses_elegidos) == len(TODOS_LOS_MESES)
st.sidebar.button("Deseleccionar todos" if todos else "Seleccionar todos", on_click=alternar_meses,
                  width="stretch")
tipos_elegidos =st.sidebar.pills("Tipo", ["Urbana", "Cerro"], selection_mode="multi", default=["Urbana", "Cerro"],
                                  format_func=lambda t: f"{ICONO_TIPO[t]} {t}", width="stretch")
st.sidebar.caption(f"Datos: {origen}" + (f" · {aviso}." if aviso else ""))

filtradas = rodadas[rodadas["mes"].isin(meses_elegidos) & rodadas["tipo"].isin(tipos_elegidos)]

rutas = rutas_gpx(tuple((a.name, a.stat().st_mtime) for a in sorted(CARPETA_RUTAS.glob("*.gpx"))))
c_titulo, c_acerca = st.columns([7, 3], vertical_alignment="center")
c_titulo.title("🚴 Mis rodadas 2026")
if c_acerca.button("ℹ️ Acerca de esta app", width="stretch"):
    acerca_de(rodadas, rutas)
st.caption(f"Rodadas hasta hoy, {fecha_corta(hoy)}.")
if not meses_elegidos:
    st.info("Elige al menos un mes en los filtros de la izquierda (o pulsa «Seleccionar todos»).")
    st.stop()
if filtradas.empty:
    st.info("No hay rodadas con estos filtros.")
    st.stop()

# Resumen: las cifras van en fila y pasan al siguiente renglón si no caben (en celular, de dos en dos)
horas = horas_en_bici(filtradas)
resumen = st.container(horizontal=True, gap="medium")
for nombre, valor in (("Distancia total", f"{miles(filtradas['km'].sum())} km"),
                      ("Desnivel total", f"{miles(filtradas['desnivel_m'].sum())} m"),
                      ("Rodadas", f"{len(filtradas)}"),
                      ("Horas en bici", f"{miles(horas)} h"),
                      ("Velocidad promedio", f"{filtradas['km'].sum() / horas:.1f} km/h")):  # km totales / horas
    resumen.metric(nombre, valor, width="content")

# Gráficas por mes, con una sección por semana (interactivas: pasa el mouse sobre una semana).
tab_km, tab_desnivel, tab_mapa, tab_rodada, tab_logros = st.tabs(
    ["📏 Km por mes", "⛰️ Desnivel por mes", "🗺️ Mapa", "🔍 Una rodada", "🏆 Logros"])
with tab_rodada:
    detalle_rodada(filtradas, rutas)
with tab_logros:
    logros(filtradas, rodadas, hoy)
with tab_mapa:
    if not rutas:
        st.info("Todavía no hay rutas en datos/rutas/. Genéralas con `python scripts/generar_rutas.py`.")
    else:
        # El mapa muestra UN mes a la vez (con cientos de rutas juntas no se distingue nada y el navegador se
        # traba). Se elige entre los meses filtrados; empieza en el más reciente.
        mes_mapa = st.selectbox("Mes que se ve en el mapa", sorted(filtradas["mes"].unique(), reverse=True),
                                format_func=lambda m: NOMBRES_MES[m - 1])
        del_mes = filtradas[filtradas["mes"] == mes_mapa]
        mapa = mapa_rutas(rutas, del_mes)
        if mapa is None:
            st.info("Ninguna rodada de estos filtros tiene su ruta en datos/rutas/.")
        else:
            st.plotly_chart(mapa, theme=None, width="stretch", config={"displayModeBar": False, "scrollZoom": True})
            n_rutas = int(del_mes["gpx"].isin({r["archivo"] for r in rutas}).sum())
            st.caption(f"{n_rutas} ruta{'s' if n_rutas != 1 else ''} de {NOMBRES_MES[mes_mapa - 1].lower()}: cada "
                       "rodada tiene la suya, real por calles, con destinos al azar y salida en la alcaldía "
                       "Coyoacán. Pasa el mouse sobre una para ver su fecha, nombre, distancia y desnivel. "
                       "Mapa © colaboradores de OpenStreetMap © CARTO.")
# Clic en una semana (la barra transparente que la cubre) la selecciona y Shift + clic suma más.
# st.plotly_chart devuelve los puntos elegidos con su customdata (customdata[1] = clave "2026-11|2").
# Solo selection_mode="points": con "box" o dragmode="select", Streamlit pone clickmode="event" y el clic
# deja de seleccionar.
seleccion = set()
for tab, columna, unidad, titulo in ((tab_km, "km", "km", "Kilómetros por mes"),
                                     (tab_desnivel, "desnivel_m", "m", "Desnivel por mes")):
    with tab:
        # Título y explicación como texto de la página: se ajustan solos al ancho de la pantalla
        n_meses = filtradas["periodo"].nunique()
        st.subheader(titulo)
        st.caption(f"{n_meses} mes{'es' * (n_meses != 1)} · {miles(filtradas[columna].sum())} {unidad} en total · "
                   f"{len(filtradas)} rodada{'s' * (len(filtradas) != 1)}")
        st.caption("*Cada sección es una semana del mes (1ª abajo)*")
        evento = st.plotly_chart(grafica_mensual(filtradas, columna, unidad),
                                 theme=None, width="stretch", config=GRAFICA_CONFIG, key=f"grafica_{columna}",
                                 on_select="rerun", selection_mode="points")
        seleccion |= {pt["customdata"][1] for pt in evento.selection.points
                      if len(pt.get("customdata") or []) > 1}
# Rodadas de las semanas seleccionadas en las gráficas (solo las que siguen visibles con los filtros)
claves = filtradas["periodo"].astype(str) + "|" + filtradas["sem_mes"].astype(str)
elegidas = filtradas[claves.isin(seleccion)]
if elegidas.empty:
    st.caption("👆 En las gráficas de km o desnivel, haz clic en una semana (una sección de la columna) para ver "
               "sus rodadas (Shift + clic para sumar más semanas).")
else:
    semanas_elegidas = sorted(set(claves[claves.isin(seleccion)]),
                              key=lambda c: (c.split("|")[0], int(c.split("|")[1])))
    if len(semanas_elegidas) == 1:
        nombre, dias = describir_semana(semanas_elegidas[0])
        st.subheader(nombre.capitalize())
        detalle = f"{dias} · "
    else:
        st.subheader(f"{len(semanas_elegidas)} semanas seleccionadas")
        detalle = ", ".join(describir_semana(c)[0] for c in semanas_elegidas) + " · "
    st.caption(f"{detalle}{len(elegidas)} rodada{'s' * (len(elegidas) != 1)} · {miles(elegidas['km'].sum())} km · "
               f"{miles(elegidas['desnivel_m'].sum())} m de desnivel. Doble clic en un espacio vacío de la "
               "gráfica quita la selección.")
    tabla_rodadas(elegidas)
