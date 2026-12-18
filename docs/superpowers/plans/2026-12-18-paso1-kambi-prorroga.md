# Paso 1: cuotas Kambi NBA/NHL y reglas de prórroga — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Leer las cuotas de Kambi (Rushbet y BetPlay, una sola referencia) para NBA y NHL, clasificar cada mercado por alcance (con prórroga, con prórroga y penaltis, 60 minutos/reglamentario, mitad, cuarto, período), quitar el margen, elegir la línea principal y guardar cada consulta con su hora.

**Spec:** mensajes del usuario del 2026-12-18 («DECISIÓN SOBRE EL HISTÓRICO», respuesta «APROBADO, con estas decisiones» punto 7, y «CAMBIO»): conectar Kambi; BetPlay y Rushbet una sola referencia; no exportar un mercado sin saber si incluye prórroga; en NHL separar ganador a 60 minutos de ganador con prórroga; guardar cada consulta con su hora (al exportar); si no hay captura cercana al inicio, «última cuota guardada», nunca «cuota de cierre».

**Hallazgo (respuestas reales del 2026-12-18):** `criterion.englishLabel` trae el alcance como sufijo: «Including Overtime», «Including Overtime and Penalty Shootout», «Regular Time», «Excludes OT», «1st Half», «Quarter 1», «Period 1». Cuotas y líneas en milésimas. Rushbet y BetPlay comparten ids de evento y casi todas las cuotas (NBA 14 de 921 distintas, NHL 49 de 514).

## Global Constraints
- Familias de mercado por deporte en `config/sports/<sport>.toml` `[kambi_markets]`; ventana de «cierre» en `[odds]`.
- Alcance desconocido → el mercado no se exporta ni se guarda.
- Una referencia: probabilidad sin margen = promedio de las casas disponibles; cuota mostrada = la mejor, con su casa.
- Sin red en pruebas (fixtures recortados de las respuestas reales).

## Review Focus
1. Un mercado sin sufijo de alcance reconocido nunca sale.
2. NHL: «Moneyline» (con prórroga y penaltis) y «Match Odds» (60 minutos, 3 vías) quedan separados.
3. Mercados de un solo lado (p. ej. «To score») no se desmarginan.
4. Línea principal: la más pareja, no la primera.
5. Etiqueta de precio: «cierre» solo si la captura está dentro de la ventana antes del inicio.

### Task 1: `sports/odds.py` (parseo, alcance, margen, una referencia, línea principal) + obtención
### Task 2: `sports/odds_store.py` (snapshot con hora, etiqueta de precio) + sección de cuotas en la vista del partido
