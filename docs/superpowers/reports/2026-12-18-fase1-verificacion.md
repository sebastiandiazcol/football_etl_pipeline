# Fase 1 NBA/NHL — informe de verificación (2026-12-18)

## Descarga real

| Comando | Resultado |
|---|---|
| `tools/sport_backfill.py --sport nba --team 1311 --last 5` | 5 partidos descargados, 36 peticiones, 1,5 min, sin bloqueos |
| `tools/sport_backfill.py --sport nhl --team 6420 --last 5` | 5 partidos descargados, 16 peticiones, 0,6 min, sin bloqueos |

## Revisión a mano contra una fuente independiente

NBA: Charlotte Hornets 109 – 86 Los Angeles Clippers (16/12/2026), comparado con el box score de ESPN.

| Dato | Gold | ESPN | Coincide |
|---|---|---|---|
| Marcador final | 109 – 86 | 109 – 86 | Sí |
| Cuartos Hornets | 35, 13, 32, 29 | 35, 13, 32, 29 | Sí |
| Cuartos Clippers | 27, 20, 16, 23 | 27, 20, 16, 23 | Sí |
| Hornets TC / triples / TL | 39/85, 15/37, 16/19 | 39-85, 15-37, 16-19 | Sí |
| Hornets reb. of. / def. / pérdidas | 16 / 42 / 15 | 16 / 42 / 15 | Sí |
| Clippers TC / triples / TL | 30/86, 12/38, 14/21 | 30-86, 12-38, 14-21 | Sí |
| Brandon Miller: minutos | 31:43 (1903 s) | 32 (redondeado) | Sí |
| Brandon Miller: pts / reb / ast / triples | 23 / 13 / 6 / 1-9 | 23 / 13 / 6 / 1-9 | Sí |

NHL: Philadelphia Flyers 4 – 2 New York Rangers (16/12/2026), comparado con api-web.nhle.com (box score y resumen).

| Dato | Gold | NHL.com | Coincide |
|---|---|---|---|
| Marcador final | 4 – 2 | 4 – 2 | Sí |
| Goles por período Flyers / Rangers | 2-1-1 / 0-0-2 | 2-1-1 / 0-0-2 | Sí |
| Tiros a puerta Flyers / Rangers | 30 / 27 | 30 / 27 | Sí |
| Goles en superioridad Flyers / Rangers | 1 / 2 | 1 / 2 | Sí |
| Goles con igualdad numérica Flyers | 3 | 3 | Sí |
| Joseph Woll: atajadas, % y minutos | 25 de 27, .926, 60:00 | 25/27, .926, 60:00 | Sí |
| Dylan Garand: minutos (portero retirado 2:11) | 57:49 → `goalie_pulled_s` 131 | 57:49 | Sí |

## Recorrido de la app con datos reales (AppTest contra la API)

| Paso | Resultado |
|---|---|
| Inicio | Botones Fútbol, Baloncesto, Hockey; sin errores |
| Baloncesto | 12 partidos NBA del día |
| Partido NBA (Wizards vs Knicks) | Tarjeta, tabla de bajas con hora de consulta, últimos partidos |
| Descargar datos (5 por equipo) | «7 partidos nuevos, 2 ya estaban, 0 sin datos completos»; tablas con Pace, ORtg, DRtg |
| Inicio → Hockey | 8 partidos NHL del día; partido con bajas |
| Inicio → Fútbol | Cartelera de fútbol de siempre (60 partidos) |

## Pruebas

Suite completa: 444 pruebas en verde (373 de fútbol sin cambios + 71 nuevas).
