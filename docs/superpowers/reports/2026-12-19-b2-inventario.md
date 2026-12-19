# B2 — inventario de datos nuevos (fútbol)

Revisado el 19/12/2026 con los 543 partidos guardados en Bronze (detalle `general_and_stats_all_periods` de 365Scores).

| Dato pedido | ¿Existe? | De dónde sale |
|---|---|---|
| xG sin penaltis | Sí, se calcula | `chartEvents`: un remate por fila con `xg`. Penalti = subtipo 9 (xG fijo 0,79; coincide con 122 goles de penalti de los eventos). Gol en contra = subtipo 10, sin xG. 498 de 543 partidos traen remates (14 116). |
| xG por tiro | Sí, se calcula | xG / remates (con y sin penaltis). |
| % de tiros en el área | Sí | Gold: `shots_inside_box_*` / `total_shots_*`. |
| Ocasiones claras | Sí | Gold: `big_chances_*` (también por mitad). |
| Goles, xG, tiros, a puerta y córners por mitad | Sí, salvo xG | Gold tiene goles, tiros, a puerta y córners por mitad; el xG por mitad sale de `chartEvents` (estado 6 = 1T, 8 = 2T). |
| Lo mismo ganando, empatando y perdiendo | En parte | Goles, xG, tiros y tiros a puerta: sí (minuto de cada remate frente al marcador de los eventos de gol). **Córners: no**; la API no da el minuto de cada córner, solo el total por mitad. |
| Faltas cometidas y recibidas, tarjetas | Sí | Gold (equipo y jugador). Tarjetas con el aviso «revisar» ya hecho. |
| Jugadores: fecha, rival, sede, titular, minutos, remates, a puerta, xG, faltas, tarjetas | Sí | Gold `fact_player_match` (`is_starter`, `minutes_played`, `xg`, `xgot`...). |
| Jugadores: banda | Sí | Alineación: `formation.name` («Delantero Izquierdo», «Defensa Lateral Derecho»...). Sin dato en ~10 % de titulares. |
| Jugadores: aciertos por línea | Sí | Ya existe (observado del jugador). |
| Partido: descanso | Sí | Ya existe. |
| Partido: próximo partido | Sí, se calcula | Calendario del equipo (`games/results` por equipo; ya se usa). |
| Partido: posición en la tabla | Por verificar | El detalle trae `hasStandings` y `standingsName`; el endpoint de la tabla no se usa todavía en la app: hay que comprobarlo con una llamada antes de usarlo. |
| Árbitro con su n | Sí | Ya existe. |
| Cuotas guardadas con hora | Sí | `odds_snapshot` y `odds_raw`. |

Todas las cifras van con su n; si falta un dato, nulo (nunca 0).

## Orden propuesto

1. Remates por fila (`chartEvents`) a Silver/Gold: xG sin penaltis, xG por tiro, xG por mitad.
2. Cifras según el marcador (ganando / empatando / perdiendo): goles, xG, tiros, a puerta.
3. Equipos, a favor y en contra, total, por sede, últimos 5 y 10: tabla en el .md y detalle en el JSON.
4. Jugadores (titulares o con cuota), últimos 10: banda y columnas nuevas.
5. Partido: próximo partido y posición en la tabla (tras verificar el endpoint).
