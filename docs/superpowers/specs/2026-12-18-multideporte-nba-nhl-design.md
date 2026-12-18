# Multideporte: NBA y NHL — especificación

Fecha: 2026-12-18. Pedido del usuario: ampliar la app de fútbol a baloncesto (NBA) y hockey (NHL) con la misma
calidad, por fases, deteniéndose al final de cada una para aprobación. Este documento guarda (1) el pedido original,
(2) los hallazgos de la Fase 0 y (3) las decisiones tomadas.

## 1. Pedido del usuario (textual en lo esencial)

- Extraer de la API de 365scores TODAS las estadísticas de NBA y NHL, guardarlas en Bronze y hacer Silver y Gold.
- Pantalla de inicio con botones por deporte: Fútbol, Baloncesto, Hockey. Al entrar a cada uno, la interfaz del
  partido del día (cartelera); luego el web scraping de los datos del partido elegido.
- Reglas generales: no inventar endpoints, campos ni datos; dato faltante = nulo, nunca 0; no romper fútbol (sus
  pruebas siguen pasando); claves en variables de entorno; caché, reintentos, respetar límites y términos; todo
  parámetro en un archivo de configuración por deporte; trabajar por fases.
- Fase 1 (arquitectura y datos): núcleo común (cuotas, margen, valor, calibración, informe) y un adaptador por deporte
  (datos, modelo, mercados, reglas de liquidación). Guardar por partido: fecha con zona horaria, temporada, tipo
  (pretemporada, regular, play-in, playoffs), sede, resultado por período, prórroga, estadísticas de equipo y jugador,
  bajas y alineación con hora de consulta. Excluir la pretemporada del modelo. Marcar los playoffs aparte. Identidad de
  jugadores y equipos: ID, tabla de alias y normalización de tildes, apóstrofes y nombres largos; listar en el informe
  todo nombre con cuota que no se pudo cruzar.
- Fases 2A/2B (modelos NBA y NHL), 3 (cuotas y valor), 4 (validación), 5 (dossier), 6 (operación): ver el pedido
  completo en la conversación del 2026-12-18; se especificarán en su propio documento al llegar a cada fase.
- Pruebas obligatorias que tocan la Fase 1: cruce de nombres con tildes, apóstrofes y sufijos (Jr., III); ninguna
  variable usa información posterior al partido; un partido real de cada liga revisado a mano contra la fuente.

## 2. Hallazgos de la Fase 0 (3 partidos NBA + 3 NHL del 2026-12-16)

- 365scores: `sportId` 2 = baloncesto (NBA `competitionId` 103), 4 = hockey (NHL `competitionId` 366).
- `game/?gameId=`: `startTime` con zona, `seasonNum` (NBA 87 = 2026-27, 86 = 2025-26; NHL 118), `stageNum`
  (1 = pretemporada, 2 = temporada regular; play-in y playoffs sin observar todavía), `venue` (nombre y asistencia,
  sin coordenadas), `stages` (NBA `1C..4C`, `OT`; NHL `P1..P3`, `OT`, `Penalti`; siempre `Resultado`), `statusText`
  (`Finalizado`, `En Tiempo Extra`, `Por penaltis`), `members` (id → nombre), `lineups.members` por equipo con
  `statusText` Starting / Substitute / Missing / Doubtful / Management, `injury.reason` y `injury.expectedReturn`, y
  `stats` por jugador. NHL trae `events` (goles con subtipo «Gol de campo» / «Gol de poder», penalizaciones).
  `playByPlay.feedURL` apunta a `sportradarpbp.365scores.com` (orden inverso: el primer mensaje es el último evento).
  `chartEvents` trae coordenadas de tiros.
- `game/stats/?games=`: estadísticas de equipo con `value` en texto («39/85 (45.9%)», «1/6», «.926», «30»).
  `statisticsFilters`: NBA `-1` partido, `16..19` cuartos 1 a 4; NHL solo `-1`.
- Jugador NBA: Minutos («31:43»), Puntos, Rebotes (ofensivos, defensivos), Asistencias, Robos, Bloqueos, Pérdida de
  balón, Tiro de campo, Triples, Tiros Libres («7/22»), FP (faltas), Plus/Minus. Jugador NHL: Goals, Asistencias,
  Puntos, Shots On Goal, Hits, Blocked Shots, Giveaways, Takeaways, Penalty Minutes, Time On Ice; portero: Salvadas,
  Shots Against, Save %, Time On Ice.
- No existe: quintetos (el jugada a jugada NBA no trae cambios), árbitros, xG NHL, líneas NHL (todas «line 1»),
  portero titular antes del partido, portería vacía como dato estructurado, cuotas históricas.
- Listado de partidos por competición: `games/results/?competitions=<id>` devuelve ~18 partidos y `paging.previousPage`
  (`/web/games/?...&competitions=<id>&aftergame=<id>&direction=-1`) para retroceder; `seasonNum` como parámetro se
  ignora. `games/fixtures/?competitions=<id>` da los próximos. `games/allscores/?sports=<id>&startDate&endDate` da la
  cartelera del día.
- Kambi (Rushbet `rsico`, BetPlay `betplay`): `listView/basketball/nba.json`, `listView/ice_hockey/nhl.json`; las dos
  casas devuelven los mismos IDs de evento (mismo proveedor). La etiqueta del mercado dice si incluye prórroga.

## 3. Decisiones (aprobadas por el usuario el 2026-12-18)

- Temporadas a descargar: la actual y la anterior.
- Orden: NBA primero; NHL comparte la Fase 1 (datos) y va segundo en los modelos.
- Portero titular NHL y titulares antes del partido: escenarios (la API no los trae).
- Fútbol no cambia: sigue con sus bases `data/0X_*.db`; los deportes nuevos usan bases propias.
