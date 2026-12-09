# 🚴 Mis rodadas 2026

App web para explorar un año de rodadas en bicicleta por la Ciudad de México y sus alrededores:
**cuánto, cuándo y por dónde** se rodó.

> **Sobre los datos:** las rodadas son **de ejemplo** (fechas, tiempos y velocidades generados), pero las
> **rutas son reales**: están trazadas por calles y guardadas como archivos GPX. La altitud es una
> estimación a partir de un modelo de elevación del terreno.

## ¿Qué hace?

- **Resumen:** distancia, desnivel, número de rodadas, horas en bici y velocidad promedio.
- **Gráficas por mes:** kilómetros y desnivel, separados por semana y por tipo (Urbana o Cerro).
- **Mapa:** las rutas de un mes.
- **Una rodada:** su recorrido, su perfil de altura y la descarga del GPX.
- **Logros:** récords, meta del año, rachas y cuántas veces se subió la altura del Everest.

## Ver la app

- **Enlace a la app:** _pendiente (capítulo 6)_
- **Capturas:** _pendiente (capítulo 6)_

## Cómo usarla

1. Al abrir se muestra todo el año, con rodadas Urbanas y de Cerro.
2. En los filtros de la izquierda (en celular, botón **»**) elige los meses o el tipo de rodada.
3. Recorre las pestañas. En las gráficas, haz clic en una semana para ver sus rodadas.
4. El botón **ℹ️ Acerca de esta app** explica cada sección.

## Ejecutarla en tu computadora

Con Python 3.12, desde la carpeta del proyecto:

```
pip install -r requirements.txt
python -m streamlit run app_rodadas.py
```

Se abre en <http://localhost:8501>.

## Hecha con

Python, pandas, Streamlit, Plotly y Supabase (base de datos), con Claude Code. Rutas trazadas con OSRM,
altitud de AWS Terrain Tiles y mapa © colaboradores de OpenStreetMap © CARTO.
