---
name: rodada
description: Busca una rodada en datos/rodadas.csv por fecha o descripción ("la más larga", "13 de septiembre", "la última al Cerro") y crea su ficha en imagen en fichas/rodada_AAAA-MM-DD.png, y la abre. Úsala cuando el usuario pida la ficha, tarjeta o resumen visual de una rodada.
argument-hint: <fecha o descripción, p. ej. "la más larga">
---

# Ficha de una rodada

El usuario pidió la ficha de: **$ARGUMENTS**

Responde en español.

## 1. Encontrar la fecha de la rodada

Lee `datos/rodadas.csv`. Columnas: `fecha, ruta, tipo, km, desnivel_m, tiempo, velocidad_promedio_kmh`.
Hay **máximo una rodada por día**, así que la fecha identifica la rodada.

**Nunca hay rodadas después de hoy** (regla de `CLAUDE.md`): el CSV trae fechas futuras, pero **ignora toda fila con fecha posterior a hoy**. Las descripciones ("la más larga", "la última al Cerro"…) se resuelven solo con rodadas hasta hoy. Si el usuario pide una fecha futura, dile que esa fecha todavía no llega y no generes nada (`ficha.py` también la rechaza).

Convierte lo que pidió el usuario en una fecha `AAAA-MM-DD`:

- **Fecha** ("13 de septiembre", "13/09", "2026-09-13"): los datos son de 2026. Si ese día no hay rodada, dilo y ofrece las fechas con rodada más cercanas; no generes nada hasta que elija.
- **Fecha relativa** ("el domingo pasado", "ayer"): calcúlala con la fecha de hoy.
- **Descripción**: elige la fila que cumpla el criterio. Ejemplos:
  - "la más larga" / "la más corta" → máximo / mínimo de `km`.
  - "la de más desnivel" → máximo de `desnivel_m`.
  - "la más rápida" / "la más lenta" → máximo / mínimo de `velocidad_promedio_kmh`.
  - "la que más duró" → máximo de `tiempo`.
  - "la última / primera al Cerro" → `tipo == Cerro`, fecha más reciente / más antigua.
  - "la más larga urbana" → filtra `tipo == Urbana` y luego máximo de `km`.
- Si hay empate, elige la más reciente y menciona el empate.
- Si la descripción es ambigua o vacía, pregunta antes de generar.

## 2. Generar y abrir la ficha

Ejecuta, con la fecha encontrada:

```
python .claude/skills/rodada/ficha.py AAAA-MM-DD
```

El script guarda `fichas/rodada_AAAA-MM-DD.png` y la abre en el visor de Windows. Si sale un error de que la fecha no existe, vuelve al paso 1.

La ficha muestra ruta, fecha, km, desnivel, tiempo, velocidad promedio y si fue URBANA o CERRO, con los colores de `CLAUDE.md`: naranja `#FCB55F`→`#F77A02` para Cerro y azul `#91CFF8`→`#0E8EE3` para Urbana. El tono depende de los km de la rodada comparada con todas las de su tipo hasta hoy (más claro = menos km). No cambies esos colores.

## 3. Responder

En una o dos líneas: qué rodada elegiste y por qué (p. ej. "La más larga: Subida al Cerro del 13 de septiembre, 99.2 km") y la ruta del archivo.
